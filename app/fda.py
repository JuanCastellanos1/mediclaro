from __future__ import annotations

import logging
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger("mediclaro.fda")

LABEL_URL = "https://api.fda.gov/drug/label.json"
CACHE_PATH = Path(__file__).resolve().parent.parent / "data" / "cache.db"
USER_AGENT = "MediClaro/0.1"
REQUEST_TIMEOUT_S = 4.0
CACHE_TTL = timedelta(days=30)

_VALID_NAME_RE = re.compile(r"^[a-z0-9 -]+$")
_SECTION_FIELDS: tuple[str, ...] = (
    "drug_interactions",
    "warnings_and_cautions",
    "warnings",
    "precautions",
)

CLASS_TERMS: dict[str, list[str]] = {
    "ibuprofen": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"],
    "naproxen": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"],
    "diclofenac": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"],
    "meloxicam": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"],
    "celecoxib": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"],
    "acetylsalicylic acid": [
        "nsaid",
        "nsaids",
        "nonsteroidal anti-inflammatory",
        "aspirin",
        "salicylates",
        "salicylate",
    ],
    "warfarin": ["anticoagulant", "anticoagulants", "coumarin"],
    "rivaroxaban": ["anticoagulant", "anticoagulants"],
    "apixaban": ["anticoagulant", "anticoagulants"],
    "clopidogrel": ["antiplatelet", "antiplatelets"],
    "sertraline": [
        "ssri",
        "ssris",
        "serotonergic",
        "selective serotonin reuptake inhibitor",
    ],
    "fluoxetine": [
        "ssri",
        "ssris",
        "serotonergic",
        "selective serotonin reuptake inhibitor",
    ],
    "escitalopram": [
        "ssri",
        "ssris",
        "serotonergic",
        "selective serotonin reuptake inhibitor",
    ],
    "tramadol": ["opioid", "opioids", "serotonergic"],
    "codeine": ["opioid", "opioids"],
    "morphine": ["opioid", "opioids"],
    "clarithromycin": [
        "macrolide",
        "macrolides",
        "cyp3a4 inhibitor",
        "strong cyp3a4 inhibitors",
    ],
    "azithromycin": [
        "macrolide",
        "macrolides",
        "cyp3a4 inhibitor",
        "strong cyp3a4 inhibitors",
    ],
    "simvastatin": ["statin", "statins", "hmg-coa reductase"],
    "atorvastatin": ["statin", "statins", "hmg-coa reductase"],
    "lovastatin": ["statin", "statins", "hmg-coa reductase"],
    "rosuvastatin": ["statin", "statins", "hmg-coa reductase"],
    "enalapril": ["ace inhibitor", "ace inhibitors"],
    "captopril": ["ace inhibitor", "ace inhibitors"],
    "losartan": ["angiotensin receptor blocker", "arb", "arbs"],
    "valsartan": ["angiotensin receptor blocker", "arb", "arbs"],
    "spironolactone": [
        "potassium-sparing diuretic",
        "potassium-sparing diuretics",
        "potassium sparing",
    ],
    "furosemide": ["loop diuretic", "loop diuretics"],
    "hydrochlorothiazide": ["thiazide", "thiazides", "diuretic", "diuretics"],
    "metformin": ["biguanide"],
    "omeprazole": ["proton pump inhibitor", "ppi", "ppis"],
    "esomeprazole": ["proton pump inhibitor", "ppi", "ppis"],
    "ciprofloxacin": ["fluoroquinolone", "fluoroquinolones"],
    "levofloxacin": ["fluoroquinolone", "fluoroquinolones"],
    "fluconazole": ["azole antifungal", "cyp2c9 inhibitor", "cyp3a4 inhibitor"],
    "prednisolone": ["corticosteroid", "corticosteroids"],
    "prednisone": ["corticosteroid", "corticosteroids"],
    "dexamethasone": ["corticosteroid", "corticosteroids"],
    "metoprolol": ["beta-blocker", "beta-blockers", "beta blocker"],
    "carvedilol": ["beta-blocker", "beta-blockers", "beta blocker"],
    "propranolol": ["beta-blocker", "beta-blockers", "beta blocker"],
    "amlodipine": ["calcium channel blocker", "calcium channel blockers"],
    "nifedipine": ["calcium channel blocker", "calcium channel blockers"],
    "verapamil": ["calcium channel blocker", "calcium channel blockers"],
    "clonazepam": ["benzodiazepine", "benzodiazepines"],
    "alprazolam": ["benzodiazepine", "benzodiazepines"],
    "lorazepam": ["benzodiazepine", "benzodiazepines"],
}


@dataclass
class LabelInfo:
    generic_name: str
    set_id: str
    text: str


def dailymed_url(set_id: str) -> str:
    return f"https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={set_id}"


def _clean_generic_name(name: str | None) -> str | None:
    if not name or not isinstance(name, str):
        return None
    cleaned = name.replace('"', "").replace("'", "").strip().lower()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned or not _VALID_NAME_RE.match(cleaned):
        return None
    return cleaned


def _open_cache(cache_path: Path | str) -> sqlite3.Connection:
    if str(cache_path) != ":memory:":
        Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(cache_path)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS fda_label (
            name TEXT PRIMARY KEY,
            fetched_at TEXT,
            found INTEGER,
            generic_name TEXT,
            set_id TEXT,
            text TEXT
        )
        """
    )
    return conn


def _cache_get(
    cache_path: Path | str, clean_name: str
) -> tuple[bool, LabelInfo | None]:
    with closing(_open_cache(cache_path)) as conn:
        row = conn.execute(
            "SELECT fetched_at, found, generic_name, set_id, text "
            "FROM fda_label WHERE name = ?",
            (clean_name,),
        ).fetchone()
    if row is None:
        return False, None
    try:
        fetched_at = datetime.fromisoformat(row["fetched_at"])
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False, None
    if datetime.now(timezone.utc) - fetched_at >= CACHE_TTL:
        return False, None
    if not row["found"]:
        return True, None
    return True, LabelInfo(
        generic_name=row["generic_name"] or "",
        set_id=row["set_id"] or "",
        text=row["text"] or "",
    )


def _cache_put(
    cache_path: Path | str, clean_name: str, info: LabelInfo | None
) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    with closing(_open_cache(cache_path)) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO fda_label
                (name, fetched_at, found, generic_name, set_id, text)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                clean_name,
                now_iso,
                1 if info is not None else 0,
                info.generic_name if info is not None else None,
                info.set_id if info is not None else None,
                info.text if info is not None else None,
            ),
        )
        conn.commit()


def _join_section(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return " ".join(
            part.strip() for part in value if isinstance(part, str) and part.strip()
        )
    return ""


_COMBO_RE = re.compile(r"\band\b|,|/|\+", re.IGNORECASE)


def _pick_label(results: list[dict[str, Any]], clean_name: str) -> LabelInfo | None:
    """Pick the best label for one drug.

    A combination product's label (e.g. "SITAGLIPTIN AND METFORMIN") also talks
    about the other ingredient, so single-ingredient labels always win; among
    those, a label with a drug_interactions section wins.
    """
    name_re = re.compile(rf"(?<!\w){re.escape(clean_name)}(?!\w)", re.IGNORECASE)
    best: tuple[tuple[int, int], LabelInfo] | None = None

    for item in results:
        if not isinstance(item, dict):
            continue
        openfda = item.get("openfda")
        if not isinstance(openfda, dict):
            continue
        generics = openfda.get("generic_name")
        if not isinstance(generics, list):
            continue

        matched_generic: str | None = None
        for generic in generics:
            if isinstance(generic, str) and name_re.search(generic):
                matched_generic = generic.strip()
                break
        if matched_generic is None:
            continue

        section_parts: list[str] = []
        has_drug_interactions = False
        for field_name in _SECTION_FIELDS:
            joined = _join_section(item.get(field_name))
            if joined:
                if field_name == "drug_interactions":
                    has_drug_interactions = True
                section_parts.append(joined)

        full_text = " ".join(section_parts).strip()
        if not full_text:
            continue

        candidate = LabelInfo(
            generic_name=matched_generic,
            set_id=str(item.get("set_id") or "").strip(),
            text=full_text,
        )
        rank = (
            1 if _COMBO_RE.search(matched_generic) else 0,
            0 if has_drug_interactions else 1,
        )
        if best is None or rank < best[0]:
            best = (rank, candidate)

    return best[1] if best is not None else None


def get_label(
    name: str,
    *,
    cache_path: Path | str = CACHE_PATH,
    http_get: Callable[..., Any] | None = None,
    deadline: float | None = None,
) -> LabelInfo | None:
    """Look up an openFDA drug label by English generic name with 30-day SQLite caching."""
    clean_name = _clean_generic_name(name)
    if clean_name is None:
        return None

    try:
        hit, cached = _cache_get(cache_path, clean_name)
        if hit:
            return cached
    except Exception as exc:
        logger.warning("openFDA cache read failed for %s: %s", clean_name, exc)

    if deadline is not None and time.monotonic() >= deadline:
        logger.info("Skipping openFDA fetch for %s: deadline passed", clean_name)
        return None

    getter = http_get if http_get is not None else httpx.get
    try:
        response = getter(
            LABEL_URL,
            params={
                "search": f'openfda.generic_name:"{clean_name}"',
                "limit": 5,
            },
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT_S,
        )
    except Exception as exc:
        logger.warning("openFDA request failed for %s: %s", clean_name, exc)
        return None

    try:
        status_code = getattr(response, "status_code", 200)
        if status_code == 404:
            try:
                _cache_put(cache_path, clean_name, None)
            except Exception as exc:
                logger.warning("openFDA cache write failed for %s: %s", clean_name, exc)
            return None
        if status_code != 200:
            logger.warning(
                "openFDA returned status %s for %s", status_code, clean_name
            )
            return None

        payload = response.json()
        results = payload.get("results") if isinstance(payload, dict) else None
        info = _pick_label(results, clean_name) if isinstance(results, list) else None
    except Exception as exc:
        logger.warning("openFDA response parsing failed for %s: %s", clean_name, exc)
        return None

    try:
        _cache_put(cache_path, clean_name, info)
    except Exception as exc:
        logger.warning("openFDA cache write failed for %s: %s", clean_name, exc)

    return info


def _is_name_list(snippet: str) -> bool:
    """True for comma-separated name lists (label tables), e.g. 'aspirin, cilostazol, clopidogrel, ...'."""
    parts = [part.strip() for part in snippet.split(",") if part.strip()]
    if len(parts) < 6:
        return False
    words = sum(len(part.split()) for part in parts)
    return words / len(parts) <= 2.5


def matching_quotes(label_text: str, other_name: str) -> list[str]:
    """Extract up to 3 deduplicated <=400-char windows mentioning other_name or its class."""
    collapsed = re.sub(r"\s+", " ", label_text or "").strip()
    if not collapsed or not other_name or not other_name.strip():
        return []

    base_term = other_name.strip()
    raw_terms = [base_term, *CLASS_TERMS.get(base_term.lower(), [])]
    terms: list[str] = []
    seen_terms: set[str] = set()
    for term in raw_terms:
        key = term.lower()
        if key and key not in seen_terms:
            seen_terms.add(key)
            terms.append(term)

    matches: list[tuple[int, int]] = []
    for term in terms:
        pattern = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
        for match in pattern.finditer(collapsed):
            matches.append((match.start(), match.end()))

    if not matches:
        return []

    matches.sort(key=lambda span: (span[0], span[1]))

    quotes: list[str] = []
    accepted_spans: list[tuple[int, int]] = []
    text_len = len(collapsed)

    for m_start, m_end in matches:
        left_limit = max(0, m_start - 200)
        prev_sep = collapsed.rfind(". ", left_limit, m_start)
        win_start = prev_sep + 2 if prev_sep != -1 else left_limit

        right_limit = min(text_len, m_end + 200)
        next_sep = collapsed.find(". ", m_end, right_limit)
        if next_sep != -1:
            win_end = next_sep + 1
        elif right_limit == text_len:
            win_end = text_len
        else:
            win_end = right_limit

        if win_end - win_start > 400:
            center = (m_start + m_end) // 2
            win_start = max(0, center - 200)
            win_end = min(text_len, win_start + 400)
            if win_end - win_start > 400:
                win_start = max(0, win_end - 400)

        if any(
            win_start < prev_end and win_end > prev_start
            for prev_start, prev_end in accepted_spans
        ):
            continue

        snippet = collapsed[win_start:win_end].strip()
        if not snippet:
            continue
        if len(snippet) > 400:
            snippet = snippet[:400].rstrip()
        if _is_name_list(snippet):
            # A table cell of drug names says nothing a patient can act on,
            # and its rewrite comes out vague: skip it.
            continue

        accepted_spans.append((win_start, win_end))
        quotes.append(snippet)
        if len(quotes) >= 3:
            break

    return quotes


def quotes_for_pair(
    drug_a: str,
    drug_b: str,
    *,
    cache_path: Path | str = CACHE_PATH,
    http_get: Callable[..., Any] | None = None,
    deadline: float | None = None,
) -> tuple[list[str], LabelInfo | None]:
    """Try label of drug_a matching drug_b, then label of drug_b matching drug_a."""
    label_a = get_label(
        drug_a, cache_path=cache_path, http_get=http_get, deadline=deadline
    )
    if label_a is not None:
        quotes = matching_quotes(label_a.text, drug_b)
        if quotes:
            return quotes, label_a

    label_b = get_label(
        drug_b, cache_path=cache_path, http_get=http_get, deadline=deadline
    )
    if label_b is not None:
        quotes = matching_quotes(label_b.text, drug_a)
        if quotes:
            return quotes, label_b

    return [], None
