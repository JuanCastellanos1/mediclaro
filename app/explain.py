from __future__ import annotations

import json
import logging
import re
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, TypeAdapter

from app import extract, interactions
from app.interactions import InteractionReport
from app.quota import QuotaTracker

logger = logging.getLogger("mediclaro.explain")

SYSTEM_PROMPT = (
    "You explain medicine interaction records to a Colombian patient or caregiver in plain Spanish "
    "(6th-grade reading level, usted form). "
    "You receive ONLY quoted sentences from official US drug labels (FDA) about one pair of medicines each. "
    "For each record write: que_pasa: 1-2 sentences on what can happen, from the quoted text only. "
    "que_hacer: one sentence that always sends them to their pharmacist or doctor. "
    "Never add an interaction that is not in the input. "
    "Never say a combination is safe. "
    "Never suggest stopping, changing or adjusting a medicine. "
    "Use the Spanish medicine names given in the input. Mention no other medicine. "
    "Write correct Spanish spelling with all accents (tildes) and ñ, e.g. médico, farmacéutico, combinación."
)

SYSTEM_PROMPT_EN = (
    "You explain medicine interaction records to a patient or caregiver in plain English "
    "(6th-grade reading level). "
    "You receive ONLY quoted sentences from official US drug labels (FDA) about one pair of medicines each. "
    "Write the JSON fields que_pasa and que_hacer in English: "
    "que_pasa: 1-2 sentences on what can happen, from the quoted text only. "
    "que_hacer: one sentence that always sends them to their pharmacist or doctor. "
    "Never add an interaction that is not in the input. "
    "Never say a combination is safe. "
    "Never suggest stopping, changing or adjusting a medicine. "
    "Use the medicine names exactly as given in the input (they may be Spanish). Mention no other medicine."
)

_RETRYABLE_CODES = frozenset({429, 500, 503})
_MAX_TEXT_LEN = 400
# Hard cap on one rewrite call. On timeout explain_pairs returns {} and step 4 shows the
# fixed per-severity text, so a slow Gemini answer never holds the Alerts page.
EXPLAIN_TIMEOUT_MS = 8000

_SAFETY_CLAIM_RE = re.compile(
    r"\b(?:es\s+segur[oa]|son\s+segur[oa]s|sin\s+riesgo|no\s+hay\s+riesgo|combinacion\s+segura)\b"
)
_STOP_OR_CHANGE_RE = re.compile(
    r"(?<!\b(?:no|ni)\s)\b(?:deje\s+de\s+tomar|dejar\s+de\s+tomar|suspenda|suspender|"
    r"cambie\s+la\s+dosis|cambiar\s+la\s+dosis|aumente|disminuya)\b"
)


# English counterparts of the two guards above, applied to every explanation.
_SAFETY_CLAIM_EN_RE = re.compile(
    r"\b(?:(?:is|are|it's|its)\s+(?:completely\s+|perfectly\s+)?safe|safe\s+to\s+(?:take|use|combine)|"
    r"no\s+risk|without\s+(?:any\s+)?risk|safe\s+combination|harmless)\b"
)
_STOP_OR_CHANGE_EN_RE = re.compile(
    r"(?<!\bnot\s)(?<!n't\s)(?<!\bnever\s)\b(?:stop\s+taking|stop\s+using|discontinue|"
    r"skip\s+(?:a|the|your)?\s*dose|(?:change|increase|decrease|reduce|lower|raise|adjust)\s+"
    r"(?:the\s+|your\s+)?dos(?:e|age|ing)|(?:change|increase|decrease|reduce|lower|raise|adjust)\s+"
    r"(?:the\s+|your\s+)?(?:dose|dosage)\s+of)\b"
)


class PairExplanation(BaseModel):
    pair_id: str
    que_pasa: str
    que_hacer: str


_EXPLANATION_LIST_ADAPTER = TypeAdapter(list[PairExplanation])


def _normalize_for_guard(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip().casefold()


def _passes_safety_rules(text: str) -> bool:
    norm = _normalize_for_guard(text)
    if _SAFETY_CLAIM_RE.search(norm):
        return False
    if _STOP_OR_CHANGE_RE.search(norm):
        return False
    if _SAFETY_CLAIM_EN_RE.search(norm) or _STOP_OR_CHANGE_EN_RE.search(norm):
        return False
    return True


def _validate_explanations(
    parsed: list[PairExplanation],
    expected_ids: list[str],
    report: InteractionReport | None,
) -> dict[str, tuple[str, str]]:
    if len(parsed) != len(expected_ids):
        logger.warning(
            "Explanation count mismatch: expected=%d got=%d",
            len(expected_ids),
            len(parsed),
        )
        return {}

    expected_set = set(expected_ids)
    result: dict[str, tuple[str, str]] = {}

    for item in parsed:
        if item.pair_id not in expected_set or item.pair_id in result:
            logger.warning("Unexpected or duplicate pair_id=%r in explanation", item.pair_id)
            return {}

        que_pasa = item.que_pasa.strip()
        que_hacer = item.que_hacer.strip()
        if (
            not que_pasa
            or not que_hacer
            or len(que_pasa) > _MAX_TEXT_LEN
            or len(que_hacer) > _MAX_TEXT_LEN
        ):
            logger.warning("Explanation text empty or too long for pair_id=%r", item.pair_id)
            return {}

        combined = f"{que_pasa} {que_hacer}"
        if report is not None and not interactions.explanation_is_grounded(combined, report):
            logger.warning("Ungrounded drug name in explanation for pair_id=%r", item.pair_id)
            return {}

        if not _passes_safety_rules(que_pasa) or not _passes_safety_rules(que_hacer):
            logger.warning("Safety rule violation in explanation for pair_id=%r", item.pair_id)
            return {}

        result[item.pair_id] = (que_pasa, que_hacer)

    if set(result.keys()) != expected_set:
        return {}
    return result


def explain_pairs(
    pairs: Sequence[dict[str, Any]],
    report: InteractionReport | None = None,
    *,
    client: genai.Client | None = None,
    quota: QuotaTracker | None = None,
    lang: str = "es",
) -> dict[str, tuple[str, str]]:
    """Explain openFDA interaction quotes in plain Spanish (or English, lang="en") with one call."""
    try:
        active_pairs: list[dict[str, Any]] = []
        for pair in pairs:
            citas = [str(q).strip() for q in (pair.get("citas") or []) if str(q).strip()]
            if not citas:
                continue
            active_pairs.append(
                {
                    "pair_id": str(pair["pair_id"]),
                    "medicamento_a": str(pair["medicamento_a"]),
                    "medicamento_b": str(pair["medicamento_b"]),
                    "citas": citas,
                }
            )

        if not active_pairs:
            return {}

        tracker = quota if quota is not None else extract._get_default_quota()
        model_chain = extract._build_model_chain(None)

        if not any(tracker.is_available(model_name, 0) for model_name in model_chain):
            logger.warning("No models available within daily quota for interaction explanation")
            return {}

        if client is None:
            env_path = Path(__file__).resolve().parent.parent / ".env"
            load_dotenv(env_path)
            client = genai.Client()

        contents = json.dumps(active_pairs, ensure_ascii=False)
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT_EN if lang == "en" else SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=list[PairExplanation],
            http_options=types.HttpOptions(timeout=EXPLAIN_TIMEOUT_MS),
        )

        response: Any = None
        model_used: str | None = None

        for current_model in model_chain:
            if not tracker.is_available(current_model, 0):
                continue

            logger.info(
                "Calling Gemini explanation model=%s pairs=%d",
                current_model,
                len(active_pairs),
            )
            tracker.wait_for_rpm(current_model)
            try:
                response = client.models.generate_content(
                    model=current_model,
                    contents=contents,
                    config=config,
                )
                tracker.record(current_model)
                model_used = current_model
                break
            except errors.APIError as exc:
                tracker.record(current_model)
                code = getattr(exc, "code", None)
                logger.warning(
                    "Gemini explanation APIError model=%s code=%s",
                    current_model,
                    code,
                )
                if code == 429 and extract._is_per_day_429(exc):
                    tracker.mark_exhausted(current_model)
                    continue
                if code in _RETRYABLE_CODES:
                    continue
                return {}

        if model_used is None or response is None:
            return {}

        raw_text = extract._check_response_valid(response, model_used)
        parsed = _EXPLANATION_LIST_ADAPTER.validate_json(raw_text)
        expected_ids = [item["pair_id"] for item in active_pairs]
        return _validate_explanations(parsed, expected_ids, report)
    except Exception as exc:
        logger.warning("Interaction explanation failed; falling back to base alerts: %s", exc)
        return {}
