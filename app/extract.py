from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app import i18n
from app.quota import QuotaTracker
from app.schemas import ExtractionResult, FieldValue

logger = logging.getLogger("mediclaro.extract")

SYSTEM_PROMPT = (
    "You transcribe Colombian medical prescriptions (fórmulas médicas) and medicine boxes for a medication-schedule app. "
    "A pharmacist-reviewed pipeline and the patient will check your output, so accuracy of what is WRITTEN matters more than completeness.\n"
    "Rules:\n"
    "- Copy text exactly as written. Do not correct spelling or translate.\n"
    "- Never infer a dose, strength or frequency that is not visible. If a field is partly illegible, set unreadable=true and value=null. A blank is safe; a guess is dangerous.\n"
    "- active_ingredient on a prescription line: only if it is printed or written. Do not add a generic name from your own knowledge.\n"
    "- confidence: high only when every character is clear.\n"
    "- Keep each medicine as its own line; never merge two lines.\n"
    "- One image may be the prescription; the others are boxes or blister packs. If an image is neither, list it in unusable_images.\n"
    "Return only the structured result."
)

# Demo order (decided 2026-12-08 after the eval): 3.5 Flash Lite first. It is
# the model the eval numbers in EVAL.md/README describe, it has 500 requests/day
# and it answered reliably, while 3.8 Flash returned 503 on 6 of 7 eval reads.
# Then 3.6 Flash and 3.8 Flash (20/day each) only if Flash Lite is overloaded.
# "gemini-3.5-flash" is billed against the 3.6 Flash quota, so it is not listed
# separately. Limits live in app/quota.MODEL_LIMITS.
DEFAULT_MODEL = os.environ.get("MEDICLARO_MODEL", "gemini-3.5-flash-lite")
FALLBACK_MODELS = [
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite",
]  # gemini-2.5-flash is listed but returned 404 for this key on 2026-12-08

USER_ERROR_MESSAGE = "No pudimos leer esta imagen, intente de nuevo"
QUOTA_EXHAUSTED_MESSAGE = (
    "Se alcanzó el límite diario gratuito de lecturas. Intente de nuevo mañana."
)
QUOTA_EXHAUSTED_MESSAGE_EN = i18n.t("en", "error.quota_exhausted")

_MAX_IMAGES = 10
_MAX_ATTEMPTS = 4
# An overloaded model (500/503) gets one retry, then the next model is tried:
# every attempt counts against a 20-a-day free quota.
_MAX_ATTEMPTS_OVERLOADED = 2
_RETRY_DELAYS = (2, 4, 8)
_RETRYABLE_CODES = frozenset({429, 500, 503})
_BLOCKED_FINISH_REASONS = frozenset(
    {
        "SAFETY",
        "RECITATION",
        "PROHIBITED_CONTENT",
        "BLOCKLIST",
        "SPII",
        "OTHER",
    }
)
_MIME_BY_SUFFIX = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".heic": "image/heic",
}

_default_quota: QuotaTracker | None = None


def _get_default_quota() -> QuotaTracker:
    global _default_quota
    if _default_quota is None:
        _default_quota = QuotaTracker()
    return _default_quota


class ExtractionError(Exception):
    def __init__(
        self,
        reason: str,
        user_message: str = USER_ERROR_MESSAGE,
    ) -> None:
        self.user_message = user_message
        self.reason = reason
        super().__init__(f"{self.user_message} ({reason})")


def error_message_for(err: ExtractionError, lang: str = "es") -> str:
    """Return the user-facing extraction error message in `lang`."""
    if err.reason == "quota_exhausted" or err.user_message == QUOTA_EXHAUSTED_MESSAGE:
        return i18n.t(lang, "error.quota_exhausted")
    if err.user_message == USER_ERROR_MESSAGE:
        return i18n.t(lang, "error.extract_failed")
    return err.user_message


@dataclass
class ImageInput:
    data: bytes
    mime_type: str


def guess_mime(path: str | os.PathLike[str]) -> str:
    suffix = Path(path).suffix.lower()
    mime = _MIME_BY_SUFFIX.get(suffix)
    if mime is None:
        raise ValueError(f"Unsupported image extension: {suffix or '<none>'}")
    return mime


def build_contents(images: list[ImageInput]) -> list[Any]:
    parts: list[Any] = [
        types.Part.from_bytes(data=img.data, mime_type=img.mime_type)
        for img in images
    ]
    index_lines = "\n".join(f"Imagen {idx}" for idx in range(len(images)))
    parts.append(index_lines)
    return parts


def _build_model_chain(
    model: str | None,
    fallback_models: list[str] | None = None,
) -> list[str]:
    fallbacks = FALLBACK_MODELS if fallback_models is None else fallback_models
    candidates = [model or DEFAULT_MODEL, *fallbacks]
    return list(dict.fromkeys(candidates))


def _is_per_day_429(exc: errors.APIError) -> bool:
    parts = [
        str(exc),
        str(getattr(exc, "message", "") or ""),
        str(getattr(exc, "details", "") or ""),
    ]
    haystack = " ".join(parts)
    lower = haystack.lower()
    return "perday" in lower or "per day" in lower


def _check_response_valid(response: Any, model_used: str) -> str:
    prompt_feedback = getattr(response, "prompt_feedback", None)
    block_reason = (
        getattr(prompt_feedback, "block_reason", None)
        if prompt_feedback is not None
        else None
    )
    if block_reason:
        reason_name = getattr(block_reason, "name", str(block_reason))
        logger.warning(
            "Extraction blocked by prompt_feedback on model=%s reason=%s",
            model_used,
            reason_name,
        )
        raise ExtractionError(reason=f"blocked_{reason_name}")

    candidates = getattr(response, "candidates", None)
    if not candidates:
        logger.warning("Extraction returned no candidates on model=%s", model_used)
        raise ExtractionError(reason="finish_NO_CANDIDATES")

    first_candidate = candidates[0]
    finish_reason = getattr(first_candidate, "finish_reason", None)
    finish_name: str | None = None
    if finish_reason is not None:
        finish_name = getattr(finish_reason, "name", None)
        if finish_name is None and isinstance(finish_reason, str):
            finish_name = finish_reason

    if finish_name in _BLOCKED_FINISH_REASONS:
        logger.warning(
            "Extraction blocked by finish_reason=%s on model=%s",
            finish_name,
            model_used,
        )
        raise ExtractionError(reason=f"finish_{finish_name}")

    if finish_name == "MAX_TOKENS":
        logger.warning("Extraction hit MAX_TOKENS on model=%s", model_used)
        raise ExtractionError(reason="max_tokens")

    try:
        raw_text = getattr(response, "text", None)
    except ValueError:
        raw_text = None

    if not raw_text or not isinstance(raw_text, str) or not raw_text.strip():
        logger.warning("Extraction returned empty text on model=%s", model_used)
        raise ExtractionError(reason="empty")

    return raw_text


# A punctuation mark between two letters ("losart!n", "d?a") means a character was
# not read correctly (seen once in a web run on 2026-12-08). Never trust such a value.
_GARBLED_RE = re.compile(r"[^\W\d_][!?¡¿|\ufffd][^\W\d_]")


def _flag_garbled(field_obj: FieldValue, where: str) -> None:
    if field_obj.value and _GARBLED_RE.search(field_obj.value):
        logger.warning("Garbled characters in %s; marking low confidence", where)
        field_obj.confidence = "low"


def _sanitize_result(result: ExtractionResult, num_images: int) -> ExtractionResult:
    for line in result.prescription_lines:
        for field_name in type(line).model_fields:
            field_obj = getattr(line, field_name)
            if isinstance(field_obj, FieldValue):
                if field_obj.unreadable and field_obj.value is not None:
                    logger.warning(
                        "Clearing value on unreadable prescription field line_no=%s field=%s",
                        line.line_no,
                        field_name,
                    )
                    field_obj.value = None
                _flag_garbled(field_obj, f"line {line.line_no} {field_name}")

    for box in result.boxes:
        for field_name in type(box).model_fields:
            field_obj = getattr(box, field_name)
            if isinstance(field_obj, FieldValue):
                if field_obj.unreadable and field_obj.value is not None:
                    logger.warning(
                        "Clearing value on unreadable box field image_index=%s field=%s",
                        box.image_index,
                        field_name,
                    )
                    field_obj.value = None
                _flag_garbled(field_obj, f"box {box.image_index} {field_name}")

    if result.prescription_image_index is not None and not (
        0 <= result.prescription_image_index < num_images
    ):
        logger.warning(
            "Clearing out-of-range prescription_image_index=%s (num_images=%d)",
            result.prescription_image_index,
            num_images,
        )
        result.prescription_image_index = None

    valid_boxes = []
    for box in result.boxes:
        if 0 <= box.image_index < num_images:
            valid_boxes.append(box)
        else:
            logger.warning(
                "Dropping box with out-of-range image_index=%s (num_images=%d)",
                box.image_index,
                num_images,
            )
    result.boxes = valid_boxes

    return result


def extract(
    images: list[ImageInput],
    client: genai.Client | None = None,
    model: str | None = None,
    sleep: Callable[[float], None] = time.sleep,
    fallback_models: list[str] | None = None,
    quota: QuotaTracker | None = None,
    reserve: int = 0,
) -> tuple[ExtractionResult, str]:
    if not images or len(images) > _MAX_IMAGES:
        raise ValueError(
            f"Expected between 1 and {_MAX_IMAGES} images, got {len(images)}"
        )

    tracker = quota if quota is not None else _get_default_quota()
    model_chain = _build_model_chain(model, fallback_models=fallback_models)

    if not any(tracker.is_available(m, reserve) for m in model_chain):
        logger.warning(
            "No models available within daily quota (models=%s reserve=%d)",
            model_chain,
            reserve,
        )
        raise ExtractionError(
            reason="quota_exhausted",
            user_message=QUOTA_EXHAUSTED_MESSAGE,
        )

    if client is None:
        env_path = Path(__file__).resolve().parent.parent / ".env"
        load_dotenv(env_path)
        client = genai.Client()

    contents = build_contents(images)
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        response_schema=ExtractionResult,
    )

    response: Any = None
    model_used: str | None = None
    last_code: int | None = None
    last_exc: Exception | None = None
    tried_any = False

    for current_model in model_chain:
        if not tracker.is_available(current_model, reserve):
            logger.info(
                "Skipping model=%s due to quota (remaining=%d reserve=%d)",
                current_model,
                tracker.remaining(current_model),
                reserve,
            )
            continue

        for attempt in range(1, _MAX_ATTEMPTS + 1):
            if not tracker.is_available(current_model, reserve):
                logger.info(
                    "Stopping retries on model=%s due to quota (remaining=%d reserve=%d)",
                    current_model,
                    tracker.remaining(current_model),
                    reserve,
                )
                break

            tried_any = True
            tracker.wait_for_rpm(current_model, sleep)
            logger.info(
                "Calling Gemini extraction model=%s attempt=%d/%d images=%d",
                current_model,
                attempt,
                _MAX_ATTEMPTS,
                len(images),
            )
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
                    "Gemini APIError model=%s attempt=%d/%d code=%s",
                    current_model,
                    attempt,
                    _MAX_ATTEMPTS,
                    code,
                )
                if code == 429 and _is_per_day_429(exc):
                    tracker.mark_exhausted(current_model)
                    last_exc = exc
                    logger.warning(
                        "Daily quota exhausted on model=%s; moving to next model",
                        current_model,
                    )
                    break

                if code in _RETRYABLE_CODES:
                    last_code = code
                    last_exc = exc
                    max_attempts = (
                        _MAX_ATTEMPTS if code == 429 else _MAX_ATTEMPTS_OVERLOADED
                    )
                    if attempt < max_attempts and tracker.is_available(
                        current_model, reserve
                    ):
                        delay = _RETRY_DELAYS[attempt - 1]
                        sleep(delay)
                        continue
                    logger.warning(
                        "Exhausted %d attempts on model=%s with code=%s; trying next fallback",
                        attempt,
                        current_model,
                        code,
                    )
                    break

                logger.error(
                    "Non-retryable Gemini APIError model=%s code=%s",
                    current_model,
                    code,
                )
                raise ExtractionError(reason=f"api_error_{code}") from exc

        if model_used is not None:
            break

    if model_used is None or response is None:
        if not tried_any or last_code is None:
            logger.error("All models exhausted daily quota")
            raise ExtractionError(
                reason="quota_exhausted",
                user_message=QUOTA_EXHAUSTED_MESSAGE,
            ) from last_exc
        if last_code == 429:
            logger.error("All models rate-limited across fallback chain")
            raise ExtractionError(reason="rate_limited") from last_exc
        reason = f"api_error_{last_code}"
        logger.error("All models failed extraction reason=%s", reason)
        raise ExtractionError(reason=reason) from last_exc

    raw_text = _check_response_valid(response, model_used)

    try:
        result = ExtractionResult.model_validate_json(raw_text)
    except ValidationError as exc:
        logger.warning(
            "Extraction JSON validation failed on model=%s: %s",
            model_used,
            exc,
        )
        raise ExtractionError(reason="invalid_json") from exc

    result = _sanitize_result(result, len(images))
    logger.info("Extraction succeeded with model=%s", model_used)
    return result, model_used
