from __future__ import annotations

import logging
import re
import sqlite3
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from rapidfuzz import fuzz

from app.db import normalize
from app.schemas import BoxReading, ExtractionResult, FieldValue, PrescriptionLine

logger = logging.getLogger(__name__)

Flag = Literal[
    "NOT_VERIFIED",
    "MISSING_BOX",
    "EXTRA_BOX",
    "STRENGTH_MISMATCH",
    "NEEDS_REVIEW",
]

_FLAG_ORDER: dict[Flag, int] = {
    "NOT_VERIFIED": 0,
    "MISSING_BOX": 1,
    "EXTRA_BOX": 2,
    "STRENGTH_MISMATCH": 3,
    "NEEDS_REVIEW": 4,
}

_STRENGTH_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*([a-zA-Z\u00b5\u03bc%]+(?:\.[a-zA-Z]+)*\.?)?"
)
_RENEWAL_SUFFIX_RE = re.compile(r"-R\d+$")
_FUZZY_SCORE_THRESHOLD = 88.0
_FUZZY_CANDIDATE_LIMIT = 2000

_INGREDIENT_DROP_TOKENS = frozenset(
    {
        "base",
        "anhidra",
        "anhidro",
        "monohidrato",
        "dihidrato",
        "trihidrato",
        "hemihidrato",
        "sesquihidrato",
        "clatrate",
        "micronizado",
        "micronizada",
        "calcica",
        "sodica",
        "potasica",
        "magnesica",
        # Pharmaceutical form words CUM writes inside principioactivo
        # ("OMEPRAZOL 8.5% MICROGRANULOS EQUIVALENTES A OMEPRAZOL BASE").
        "microgranulos",
        "granulos",
        "pellets",
        "micropellets",
    }
)
_PARENTHETICAL_RE = re.compile(r"\([^)]*\)")


def _single_ingredient_key(text: str) -> str:
    # CUM adds notes in parentheses: "IBUPROFENO ( SE AJUSTA DE ACUERDO A POTENCIA)".
    norm = normalize(_PARENTHETICAL_RE.sub(" ", text))
    if not norm:
        return ""
    tokens: list[str] = []
    for tok in norm.split():
        if tok.startswith("equivale"):
            break
        if tok in _INGREDIENT_DROP_TOKENS or tok.isdigit():
            continue
        tokens.append(tok)
    return " ".join(tokens)


# Form and unit words a prescription line name carries ("warfarina 5 mg tableta"). Only used when
# the line has no active ingredient and its key comes from the written name.
_NAME_FORM_TOKENS = frozenset(
    {
        "tableta", "tabletas", "tab", "comprimido", "comprimidos", "capsula", "capsulas", "cap",
        "gragea", "grageas", "jarabe", "suspension", "solucion", "gotas", "ampolla", "ampollas",
        "crema", "unguento", "gel", "parche", "parches", "sobre", "sobres", "polvo", "inyectable",
        "oral", "recubierta", "recubiertas", "blanda", "blandas", "dura", "duras", "liberacion",
        "prolongada", "retardada", "masticable", "masticables", "efervescente", "efervescentes",
        "ml", "mcg", "g", "ui", "x",
    }
)


# Combinations read from a photo come written as "valsartán + indapamida", "losartán/HCTZ",
# "amlodipino, valsartán" or "valsartán e indapamida". CUM text is not split this way: its
# principioactivo uses "/" and " Y " inside single ingredients ("ENOXAPARINA 40 MG/0.4 ML").
_READING_SPLIT_RE = re.compile(r"\+|,|;|/|\s+(?:y|e)\s+", re.IGNORECASE)
_READING_DROP_TOKENS = _NAME_FORM_TOKENS | {"mg"}


def reading_ingredient_key(text: str | None) -> str:
    """ingredient_key for text read from a photo (a name or an active ingredient).

    Splits combinations on + / , ; "y" and "e", drops form and unit words, and lists each
    ingredient once.
    """
    if not text:
        return ""
    parts: list[str] = []
    for raw_part in _READING_SPLIT_RE.split(text):
        kept = [
            tok
            for tok in _single_ingredient_key(raw_part).split()
            if tok not in _READING_DROP_TOKENS
        ]
        part = " ".join(kept)
        if part and part not in parts:
            parts.append(part)
    return " + ".join(parts)


def name_key(text: str | None) -> str:
    """ingredient_key for a written medicine name, without form and unit words."""
    return reading_ingredient_key(text)


def ingredient_key(text: str | None) -> str:
    """Compute a canonical active-ingredient key, preserving ' + ' for combos."""
    if not text:
        return ""
    parts = [
        part_key
        for raw_part in text.split("+")
        if (part_key := _single_ingredient_key(raw_part))
    ]
    return " + ".join(parts)


def _order_flags(flags: Iterable[Flag]) -> list[Flag]:
    return sorted(set(flags), key=lambda flag: _FLAG_ORDER[flag])


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _normalize_unit_and_value(value: float, raw_unit: str) -> tuple[float, str]:
    cleaned = raw_unit.strip().lower()
    cleaned = cleaned.replace("\u00b5", "u").replace("\u03bc", "u")
    decomposed = unicodedata.normalize("NFKD", cleaned)
    unit = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    unit_no_dots = unit.replace(".", "").strip()

    if unit_no_dots in {"g", "gr", "gramo", "gramos"}:
        return (value * 1000.0, "mg")
    if unit_no_dots in {"mg", "miligramo", "miligramos"}:
        return (value, "mg")
    if unit_no_dots in {"mcg", "ug", "microgramo", "microgramos"}:
        return (value, "mcg")
    if unit_no_dots in {"ml", "mililitro", "mililitros"}:
        return (value, "ml")
    if unit_no_dots in {"ui", "iu"}:
        return (value, "ui")
    return (value, unit_no_dots)


def parse_strength(text: str | None) -> tuple[float, str] | None:
    """Parse the first amount+unit from a strength string and normalize its unit."""
    if not text:
        return None
    match = _STRENGTH_RE.search(text)
    if not match:
        return None
    raw_num = match.group(1).replace(",", ".")
    try:
        value = float(raw_num)
    except ValueError:
        return None
    raw_unit = match.group(2) or ""
    return _normalize_unit_and_value(value, raw_unit)


def parse_strengths(text: str | None) -> list[tuple[float, str]]:
    """Every amount in a strength string, for combinations ("160 mg + 2,5 mg", "160/2.5 mg").

    An amount written without a unit takes the unit of the next amount that has one, or else
    of the previous one ("160/2.5 mg" -> 160 mg and 2.5 mg).
    """
    if not text:
        return []
    raw: list[tuple[float, str]] = []
    for match in _STRENGTH_RE.finditer(text):
        try:
            value = float(match.group(1).replace(",", "."))
        except ValueError:
            continue
        unit = (match.group(2) or "").strip()
        # "100 mg/5 ml" is one strength per volume, not two ingredients.
        if text[: match.start()].rstrip().endswith("/") and unit.lower().rstrip(".") in {
            "ml", "l", "g", "gr",
        }:
            continue
        raw.append((value, unit))
    units = [unit for _, unit in raw]
    for i, unit in enumerate(units):
        if not unit:
            later = next((u for u in units[i + 1 :] if u), "")
            earlier = next((u for u in reversed(units[:i]) if u), "")
            units[i] = later or earlier
    return [_normalize_unit_and_value(value, unit) for (value, _), unit in zip(raw, units)]


def same_strength_set(
    a: list[tuple[float, str]], b: list[tuple[float, str]]
) -> bool:
    """True when two lists of strengths hold the same amounts, in any order."""
    if len(a) != len(b):
        return False
    remaining = list(b)
    for strength in a:
        hit = next((s for s in remaining if same_strength(strength, s)), None)
        if hit is None:
            return False
        remaining.remove(hit)
    return True


def strength_from_cum(
    row: Mapping[str, Any] | sqlite3.Row,
) -> tuple[float, str] | None:
    """Build a normalized (amount, unit) tuple from a CUM row."""
    keys = set(row.keys())
    if "cantidad" not in keys:
        return None
    cantidad = row["cantidad"]
    if cantidad is None:
        return None
    cantidad_str = str(cantidad).strip()
    if not cantidad_str:
        return None
    unidad = row["unidadmedida"] if "unidadmedida" in keys else ""
    unidad_str = "" if unidad is None else str(unidad).strip()
    if not unidad_str:
        return None
    return parse_strength(f"{cantidad_str} {unidad_str}")


def same_strength(
    a: tuple[float, str] | None,
    b: tuple[float, str] | None,
) -> bool:
    """Return True when both strengths exist, have equal units, and match within tolerance."""
    if a is None or b is None:
        return False
    a_val, a_unit = a
    b_val, b_unit = b
    if a_unit != b_unit:
        return False
    return abs(a_val - b_val) <= 1e-6 * max(1.0, a_val)


@dataclass
class CumMatch:
    expediente: str
    consecutivocum: str
    producto: str
    principioactivo: str
    strength: tuple[float, str] | None
    registrosanitario: str
    estadocum: str
    atc: str
    method: Literal["registro", "fuzzy", "ingrediente"]
    score: float
    # One per active ingredient of the presentation; a single item for one-ingredient products.
    strengths: list[tuple[float, str]] = field(default_factory=list)


@dataclass
class LineResult:
    line: PrescriptionLine
    box: BoxReading | None
    cum: CumMatch | None
    flags: list[Flag]
    ingredient_norm: str | None
    # Found in INVIMA by ingredient(s) and strength when no box was matched: the medicine is
    # registered in Colombia, but no box photo confirmed the brand.
    registry: CumMatch | None = None


@dataclass
class BoxResult:
    box: BoxReading
    cum: CumMatch | None
    flags: list[Flag]


@dataclass
class Reconciliation:
    lines: list[LineResult]
    extra_boxes: list[BoxResult]
    all_boxes: list[BoxResult]


def _row_str(row: sqlite3.Row, col: str) -> str:
    val = row[col]
    return "" if val is None else str(val)


def _presentation(
    conn: sqlite3.Connection, row: sqlite3.Row
) -> tuple[str, list[tuple[float, str]]]:
    """All active ingredients of the row's CUM presentation and one strength per ingredient.

    A combination has one CUM row per ingredient under the same (expediente, consecutivocum).
    """
    expediente = _row_str(row, "expediente").strip()
    consecutivo = _row_str(row, "consecutivocum").strip()
    fallback = _row_str(row, "principioactivo").strip()
    own_strength = strength_from_cum(row)
    fallback_strengths = [own_strength] if own_strength is not None else []
    if not expediente:
        return fallback, fallback_strengths

    rows = conn.execute(
        """
        SELECT principioactivo, cantidad, unidadmedida
        FROM cum
        WHERE expediente = ? AND consecutivocum = ?
        """,
        (expediente, consecutivo),
    ).fetchall()

    seen: set[str] = set()
    parts: list[str] = []
    strengths: list[tuple[float, str]] = []
    for r in rows:
        val = _row_str(r, "principioactivo").strip()
        key = ingredient_key(val) or normalize(val)
        if val and key not in seen:
            seen.add(key)
            parts.append(val)
            strength = strength_from_cum(r)
            if strength is not None:
                strengths.append(strength)
    if not parts:
        return fallback, fallback_strengths
    return " + ".join(parts), strengths


def _build_cum_match(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    method: Literal["registro", "fuzzy", "ingrediente"],
    score: float,
) -> CumMatch:
    principioactivo, strengths = _presentation(conn, row)
    return CumMatch(
        expediente=_row_str(row, "expediente"),
        consecutivocum=_row_str(row, "consecutivocum"),
        producto=_row_str(row, "producto"),
        principioactivo=principioactivo,
        strength=strength_from_cum(row),
        registrosanitario=_row_str(row, "registrosanitario"),
        estadocum=_row_str(row, "estadocum"),
        atc=_row_str(row, "atc"),
        method=method,
        score=score,
        strengths=strengths,
    )


def _match_by_registro(
    conn: sqlite3.Connection, box: BoxReading
) -> CumMatch | None:
    raw_reg = box.registro_sanitario.value
    if not raw_reg or not raw_reg.strip():
        return None

    key = re.sub(r"\s+", "", raw_reg.upper())
    if not key:
        return None
    base_key = _RENEWAL_SUFFIX_RE.sub("", key)

    rows = conn.execute(
        """
        SELECT *
        FROM cum
        WHERE registro_norm = ? OR registro_norm LIKE ? ESCAPE '\\'
        """,
        (key, f"{_escape_like(base_key)}%"),
    ).fetchall()
    if not rows:
        logger.debug("No CUM match by registro_sanitario=%s", raw_reg)
        return None

    box_ing_norm = ingredient_key(
        box.active_ingredient.value or box.brand_name.value
    )
    box_strength = parse_strength(box.strength.value)

    def _rank(row: sqlite3.Row) -> tuple[int, float, int, int]:
        is_activo = 1 if _row_str(row, "estadocum").strip() == "Activo" else 0
        principio_key = ingredient_key(_row_str(row, "principio_norm"))
        ing_score = (
            float(fuzz.token_set_ratio(box_ing_norm, principio_key))
            if box_ing_norm and principio_key
            else 0.0
        )
        strength_ok = (
            1 if same_strength(box_strength, strength_from_cum(row)) else 0
        )
        exact_reg = 1 if _row_str(row, "registro_norm") == key else 0
        return (is_activo, ing_score, strength_ok, exact_reg)

    best_row = max(rows, key=_rank)
    logger.debug(
        "Matched box %s by registro=%s -> expediente=%s (%s)",
        box.image_index,
        raw_reg,
        _row_str(best_row, "expediente"),
        _row_str(best_row, "estadocum"),
    )
    return _build_cum_match(conn, best_row, method="registro", score=100.0)


def _first_significant_token(box: BoxReading) -> str | None:
    for candidate in (box.active_ingredient.value, box.brand_name.value):
        norm = normalize(candidate)
        for token in norm.split():
            if len(token) >= 4:
                return token
    return None


def _match_by_fuzzy(
    conn: sqlite3.Connection, box: BoxReading
) -> CumMatch | None:
    box_strength = parse_strength(box.strength.value)
    if box_strength is None:
        logger.debug(
            "Skipping fuzzy CUM match for box %s: unparseable strength=%r",
            box.image_index,
            box.strength.value,
        )
        return None

    token = _first_significant_token(box)
    if not token:
        return None

    brand = box.brand_name.value or ""
    ingredient = box.active_ingredient.value or ""
    box_query = normalize(f"{brand} {ingredient}")
    if not box_query:
        return None

    brand_tokens = normalize(brand).split()
    brand_first_token = brand_tokens[0] if brand_tokens else ""

    pattern = f"%{_escape_like(token)}%"
    candidates = conn.execute(
        """
        SELECT *
        FROM cum
        WHERE principio_norm LIKE ? ESCAPE '\\' OR producto_norm LIKE ? ESCAPE '\\'
        ORDER BY CASE WHEN estadocum = 'Activo' THEN 0 ELSE 1 END
        LIMIT ?
        """,
        (pattern, pattern, _FUZZY_CANDIDATE_LIMIT),
    ).fetchall()

    best_row: sqlite3.Row | None = None
    best_rank: tuple[float, int, int] = (-1.0, -1, -1)

    for row in candidates:
        row_strength = strength_from_cum(row)
        if not same_strength(box_strength, row_strength):
            continue
        cand_text = normalize(
            f"{_row_str(row, 'producto')} {_row_str(row, 'principioactivo')}"
        )
        if not cand_text:
            continue
        score = float(fuzz.token_set_ratio(box_query, cand_text))
        if score < _FUZZY_SCORE_THRESHOLD:
            continue
        producto_norm = _row_str(row, "producto_norm")
        brand_match = (
            1
            if brand_first_token and brand_first_token in producto_norm
            else 0
        )
        is_activo = 1 if _row_str(row, "estadocum").strip() == "Activo" else 0
        rank = (score, brand_match, is_activo)
        if rank > best_rank:
            best_rank = rank
            best_row = row

    if best_row is None:
        logger.debug(
            "No fuzzy CUM match for box %s (query=%r, strength=%s)",
            box.image_index,
            box_query,
            box_strength,
        )
        return None

    logger.debug(
        "Matched box %s by fuzzy (score=%.1f) -> expediente=%s",
        box.image_index,
        best_rank[0],
        _row_str(best_row, "expediente"),
    )
    return _build_cum_match(
        conn, best_row, method="fuzzy", score=best_rank[0]
    )


def _parts_match(box_parts: list[str], cum_parts: list[str]) -> bool:
    """Each box ingredient pairs with a different CUM ingredient of the same presentation.

    A box part matches when its words are all in the CUM ingredient ("amlodipino" in
    "amlodipino besilato").
    """
    if len(box_parts) != len(cum_parts):
        return False
    remaining = list(cum_parts)
    for part in box_parts:
        tokens = set(part.split())
        # Whole words only: a spelling-distance match paired "omeprazol" with "esomeprazol".
        hit = next((c for c in remaining if tokens <= set(c.split())), None)
        if hit is None:
            return False
        remaining.remove(hit)
    return True


def _box_combo_parts(box: BoxReading) -> list[str]:
    key = reading_ingredient_key(box.active_ingredient.value)
    return [p for p in key.split(" + ") if p] if key else []


def _presentation_groups(
    conn: sqlite3.Connection, token: str, *, by_product_name: bool = True
) -> dict[tuple[str, str], list[sqlite3.Row]]:
    """CUM rows grouped by presentation (expediente, consecutivocum) for products whose
    ingredient (or, with by_product_name, name) contains `token`.

    No DISTINCT in SQL: with the presentation index SQLite walks it in order and the scan took
    ~2 s instead of ~0.2 s. Duplicates are dropped here instead.
    """
    pattern = f"%{_escape_like(token)}%"
    if by_product_name:
        where = "principio_norm LIKE ? ESCAPE '\\' OR producto_norm LIKE ? ESCAPE '\\'"
        params: tuple[object, ...] = (pattern, pattern, 2 * _FUZZY_CANDIDATE_LIMIT)
    else:
        where = "principio_norm LIKE ? ESCAPE '\\'"
        params = (pattern, 2 * _FUZZY_CANDIDATE_LIMIT)
    candidates = conn.execute(
        f"SELECT expediente, consecutivocum FROM cum WHERE {where} LIMIT ?", params
    ).fetchall()
    keys = {
        (_row_str(r, "expediente").strip(), _row_str(r, "consecutivocum").strip())
        for r in candidates
    }
    expedientes = sorted({e for e, _ in keys} - {""})

    groups: dict[tuple[str, str], list[sqlite3.Row]] = {}
    for start in range(0, len(expedientes), 500):  # SQLite variable limit
        chunk = expedientes[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for r in conn.execute(f"SELECT * FROM cum WHERE expediente IN ({marks})", chunk):
            key = (_row_str(r, "expediente").strip(), _row_str(r, "consecutivocum").strip())
            if key in keys:
                groups.setdefault(key, []).append(r)
    return groups


def _parts_and_strengths(
    rows: list[sqlite3.Row],
) -> tuple[list[str], list[tuple[float, str]]]:
    parts: list[str] = []
    strengths: list[tuple[float, str]] = []
    for r in rows:
        part = ingredient_key(_row_str(r, "principioactivo"))
        if part and part not in parts:
            parts.append(part)
            strength = strength_from_cum(r)
            if strength is not None:
                strengths.append(strength)
    return parts, strengths


def find_registered_product(
    conn: sqlite3.Connection,
    key: str,
    strengths: list[tuple[float, str]],
) -> CumMatch | None:
    """An INVIMA presentation with the line's ingredient(s) and strength(s), without a box.

    Answers "is this medicine, at this strength, registered in Colombia?" when no box photo
    was given or the box could not be matched. Strengths are compared when the line has
    them; a line that names one amount of a combination matches if that amount is in it.
    """
    parts = [p for p in key.split(" + ") if p] if key else []
    if not parts:
        return None
    tokens = sorted((t for t in parts[0].split() if len(t) >= 4), key=len, reverse=True)
    if not tokens:
        return None

    best_row: sqlite3.Row | None = None
    best_rank: tuple[int, int] = (-1, -1)
    for rows in _presentation_groups(conn, tokens[0], by_product_name=False).values():
        cum_parts, cum_strengths = _parts_and_strengths(rows)
        if not _parts_match(parts, cum_parts):
            continue
        if strengths:
            if len(strengths) == 1:
                if not any(same_strength(strengths[0], s) for s in cum_strengths):
                    continue
            elif not same_strength_set(strengths, cum_strengths):
                continue
        is_activo = 1 if any(_row_str(r, "estadocum").strip() == "Activo" for r in rows) else 0
        is_vigente = (
            1
            if any(
                "estadoregistro" in r.keys() and _row_str(r, "estadoregistro").strip() == "Vigente"
                for r in rows
            )
            else 0
        )
        rank = (is_activo, is_vigente)
        if rank > best_rank:
            best_rank = rank
            best_row = rows[0]
            if rank == (1, 1):
                break
    if best_row is None:
        return None
    return _build_cum_match(conn, best_row, method="ingrediente", score=100.0)


def _match_combo(
    conn: sqlite3.Connection,
    box: BoxReading,
    box_parts: list[str],
    box_strengths: list[tuple[float, str]],
) -> CumMatch | None:
    """Match a combination box to a CUM presentation with the same ingredients and strengths.

    Single-ingredient matching would pair "CARDIK-IN 160/2.5" (valsartán + indapamida) with
    "CARDIK 160" (valsartán alone), so a combination is only matched as a whole presentation.
    """
    brand_norm = normalize(box.brand_name.value or "")
    search_tokens = [
        tok for tok in (box_parts[0].split() if box_parts else brand_norm.split()) if len(tok) >= 4
    ][:1]
    if not search_tokens:
        return None
    groups = _presentation_groups(conn, search_tokens[0])

    best_row: sqlite3.Row | None = None
    best_rank: tuple[float, int] = (-1.0, -1)
    for rows in groups.values():
        cum_parts, cum_strengths = _parts_and_strengths(rows)
        if len(cum_parts) < 2:
            continue
        if box_parts and not _parts_match(box_parts, cum_parts):
            continue
        if box_strengths and not same_strength_set(box_strengths, cum_strengths):
            continue
        if not box_strengths and len(box_parts) != len(cum_parts):
            continue
        brand_score = (
            float(fuzz.token_set_ratio(brand_norm, _row_str(rows[0], "producto_norm")))
            if brand_norm
            else 0.0
        )
        # Without readable ingredients or without strengths, only the brand name ties the
        # box to one presentation: require it to be close.
        if (not box_parts or not box_strengths) and brand_score < _FUZZY_SCORE_THRESHOLD:
            continue
        is_activo = 1 if any(_row_str(r, "estadocum").strip() == "Activo" for r in rows) else 0
        rank = (brand_score, is_activo)
        if rank > best_rank:
            best_rank = rank
            best_row = rows[0]

    if best_row is None:
        logger.debug("No combination CUM match for box %s", box.image_index)
        return None
    return _build_cum_match(conn, best_row, method="fuzzy", score=max(best_rank[0], 0.0))


def match_box_to_cum(
    conn: sqlite3.Connection, box: BoxReading
) -> CumMatch | None:
    """Match a BoxReading to an INVIMA CUM row by registro sanitario or fuzzy fallback.

    A box that reads as a combination (two or more ingredients or strengths) is matched as a
    whole CUM presentation and never falls back to a single-ingredient product.
    """
    reg_match = _match_by_registro(conn, box)
    if reg_match is not None:
        return reg_match
    box_parts = _box_combo_parts(box)
    box_strengths = parse_strengths(box.strength.value)
    if len(box_parts) >= 2 or len(box_strengths) >= 2:
        return _match_combo(conn, box, box_parts if len(box_parts) >= 2 else [], box_strengths)
    return _match_by_fuzzy(conn, box)


def _token_set(norm_text: str | None) -> frozenset[str]:
    if not norm_text:
        return frozenset()
    return frozenset(norm_text.split())


def _box_ingredient_key(box: BoxReading, cum: CumMatch | None) -> str:
    if cum is not None:
        key = ingredient_key(cum.principioactivo)
        if key:
            return key
    key = reading_ingredient_key(box.active_ingredient.value)
    if key:
        return key
    return reading_ingredient_key(box.brand_name.value)


def _combo_presentations(
    conn: sqlite3.Connection, rows: list[sqlite3.Row]
) -> set[tuple[str, str]]:
    """(expediente, consecutivocum) pairs among rows that list more than one active ingredient.

    One grouped query for all candidates: a query per row made POST /confirmar take over a
    minute when a line had no active ingredient and its name matched ~200 CUM products.
    """
    expedientes = sorted(
        {_row_str(r, "expediente").strip() for r in rows} - {""}
    )
    combos: set[tuple[str, str]] = set()
    for start in range(0, len(expedientes), 500):  # SQLite variable limit
        chunk = expedientes[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for r in conn.execute(
            f"""
            SELECT TRIM(expediente) AS e, TRIM(consecutivocum) AS c
            FROM cum
            WHERE expediente IN ({marks})
            GROUP BY expediente, consecutivocum
            HAVING COUNT(*) > 1
            """,
            chunk,
        ):
            combos.add((_row_str(r, "e"), _row_str(r, "c")))
    return combos


def _resolve_line_key_via_cum(
    conn: sqlite3.Connection, key: str
) -> str | None:
    if not key or " + " in key:
        return key or None

    prefix = f"{_escape_like(key)}%"
    principio_rows = conn.execute(
        """
        SELECT DISTINCT principio_norm
        FROM cum
        WHERE principio_norm LIKE ? ESCAPE '\\'
        LIMIT 200
        """,
        (prefix,),
    ).fetchall()
    for r in principio_rows:
        if ingredient_key(_row_str(r, "principio_norm")) == key:
            return key

    brand_rows = conn.execute(
        """
        SELECT expediente, consecutivocum, principioactivo
        FROM cum
        WHERE producto_norm LIKE ? ESCAPE '\\'
        ORDER BY CASE WHEN estadocum = 'Activo' THEN 0 ELSE 1 END
        LIMIT 200
        """,
        (prefix,),
    ).fetchall()
    combos = _combo_presentations(conn, brand_rows)
    for row in brand_rows:
        expediente = _row_str(row, "expediente").strip()
        consecutivo = _row_str(row, "consecutivocum").strip()
        if (expediente, consecutivo) in combos:
            continue
        resolved = ingredient_key(_row_str(row, "principioactivo"))
        if resolved:
            return resolved
    return key


def _needs_review_field(field: FieldValue) -> bool:
    return field.unreadable or field.confidence == "low"


def _line_needs_review(line: PrescriptionLine) -> bool:
    all_fields = (
        line.name_as_written,
        line.active_ingredient,
        line.strength,
        line.form,
        line.dose,
        line.frequency,
        line.duration,
        line.instructions,
    )
    if any(_needs_review_field(f) for f in all_fields):
        return True
    required_fields = (line.name_as_written, line.strength, line.frequency)
    return any(
        f.value is None or not f.value.strip() for f in required_fields
    )


def _box_needs_review(box: BoxReading) -> bool:
    checked_fields = (
        box.brand_name,
        box.active_ingredient,
        box.strength,
        box.registro_sanitario,
    )
    return any(_needs_review_field(f) for f in checked_fields)


def _strengths_disagree(
    line: PrescriptionLine, box: BoxReading, cum: CumMatch | None
) -> bool:
    """True when the prescription and the box (or its CUM presentation) give different strengths.

    Combinations compare every amount; a prescription that names only one amount of a
    combination ("valsartán/indapamida 160 mg") disagrees only if that amount is not on the box.
    """
    line_strengths = parse_strengths(line.strength.value)
    box_strengths = parse_strengths(box.strength.value)
    if not box_strengths and cum is not None:
        box_strengths = cum.strengths or ([cum.strength] if cum.strength else [])
    if not line_strengths or not box_strengths:
        return False
    if len(line_strengths) == 1 and len(box_strengths) == 1:
        return not same_strength(line_strengths[0], box_strengths[0])
    if len(line_strengths) == 1:
        return not any(same_strength(line_strengths[0], s) for s in box_strengths)
    return not same_strength_set(line_strengths, box_strengths)


def reconcile(
    conn: sqlite3.Connection, result: ExtractionResult
) -> Reconciliation:
    """Match all boxes to CUM and reconcile them against prescription lines."""
    all_boxes: list[BoxResult] = []
    box_keys: list[str] = []

    for box in result.boxes:
        cum = match_box_to_cum(conn, box)
        flags: list[Flag] = []
        if cum is None:
            flags.append("NOT_VERIFIED")
        if _box_needs_review(box):
            flags.append("NEEDS_REVIEW")
        all_boxes.append(
            BoxResult(box=box, cum=cum, flags=_order_flags(flags))
        )
        box_keys.append(_box_ingredient_key(box, cum))

    used_box_indices: set[int] = set()

    def _find_unused_box(target_key: str) -> int | None:
        target_tokens = _token_set(target_key)
        if not target_tokens:
            return None
        for idx, b_key in enumerate(box_keys):
            if idx in used_box_indices:
                continue
            if _token_set(b_key) == target_tokens:
                return idx
        return None

    line_results: list[LineResult] = []
    for line in result.prescription_lines:
        raw_key = reading_ingredient_key(line.active_ingredient.value)
        if not raw_key and line.name_as_written.value:
            raw_key = name_key(line.name_as_written.value)
        line_key = raw_key
        matched_idx = _find_unused_box(line_key)

        if matched_idx is None and line_key:
            cum_key = _resolve_line_key_via_cum(conn, line_key)
            if cum_key:
                line_key = cum_key
                matched_idx = _find_unused_box(line_key)

        line_flags: list[Flag] = []
        paired_box: BoxReading | None = None
        paired_cum: CumMatch | None = None

        if matched_idx is None:
            line_flags.append("MISSING_BOX")
        else:
            used_box_indices.add(matched_idx)
            box_res = all_boxes[matched_idx]
            paired_box = box_res.box
            paired_cum = box_res.cum

            if paired_cum is None:
                line_flags.append("NOT_VERIFIED")

            if _strengths_disagree(line, paired_box, paired_cum):
                line_flags.append("STRENGTH_MISMATCH")

        if _line_needs_review(line):
            line_flags.append("NEEDS_REVIEW")

        registry = (
            find_registered_product(conn, line_key, parse_strengths(line.strength.value))
            if paired_cum is None and line_key
            else None
        )

        line_results.append(
            LineResult(
                line=line,
                box=paired_box,
                cum=paired_cum,
                flags=_order_flags(line_flags),
                ingredient_norm=line_key or None,
                registry=registry,
            )
        )

    extra_boxes: list[BoxResult] = []
    for idx, box_res in enumerate(all_boxes):
        if idx not in used_box_indices:
            box_res.flags = _order_flags([*box_res.flags, "EXTRA_BOX"])
            extra_boxes.append(box_res)

    logger.info(
        "Reconciled %d lines and %d boxes (%d extra boxes)",
        len(line_results),
        len(all_boxes),
        len(extra_boxes),
    )
    return Reconciliation(
        lines=line_results,
        extra_boxes=extra_boxes,
        all_boxes=all_boxes,
    )
