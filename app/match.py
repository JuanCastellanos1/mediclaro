from __future__ import annotations

import logging
import re
import sqlite3
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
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


def name_key(text: str | None) -> str:
    """ingredient_key for a written medicine name, without form and unit words."""
    parts = []
    for part in ingredient_key(text).split(" + "):
        kept = [tok for tok in part.split() if tok not in _NAME_FORM_TOKENS]
        if kept:
            parts.append(" ".join(kept))
    return " + ".join(parts)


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
    method: Literal["registro", "fuzzy"]
    score: float


@dataclass
class LineResult:
    line: PrescriptionLine
    box: BoxReading | None
    cum: CumMatch | None
    flags: list[Flag]
    ingredient_norm: str | None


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


def _combined_principio(conn: sqlite3.Connection, row: sqlite3.Row) -> str:
    """Return all active ingredients for the CUM presentation (handles combos)."""
    expediente = _row_str(row, "expediente").strip()
    consecutivo = _row_str(row, "consecutivocum").strip()
    fallback = _row_str(row, "principioactivo").strip()
    if not expediente:
        return fallback

    rows = conn.execute(
        """
        SELECT principioactivo
        FROM cum
        WHERE expediente = ? AND consecutivocum = ?
        """,
        (expediente, consecutivo),
    ).fetchall()

    seen: set[str] = set()
    parts: list[str] = []
    for r in rows:
        val = _row_str(r, "principioactivo").strip()
        key = ingredient_key(val) or normalize(val)
        if val and key not in seen:
            seen.add(key)
            parts.append(val)
    return " + ".join(parts) if parts else fallback


def _build_cum_match(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    method: Literal["registro", "fuzzy"],
    score: float,
) -> CumMatch:
    return CumMatch(
        expediente=_row_str(row, "expediente"),
        consecutivocum=_row_str(row, "consecutivocum"),
        producto=_row_str(row, "producto"),
        principioactivo=_combined_principio(conn, row),
        strength=strength_from_cum(row),
        registrosanitario=_row_str(row, "registrosanitario"),
        estadocum=_row_str(row, "estadocum"),
        atc=_row_str(row, "atc"),
        method=method,
        score=score,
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


def match_box_to_cum(
    conn: sqlite3.Connection, box: BoxReading
) -> CumMatch | None:
    """Match a BoxReading to an INVIMA CUM row by registro sanitario or fuzzy fallback."""
    reg_match = _match_by_registro(conn, box)
    if reg_match is not None:
        return reg_match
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
    key = ingredient_key(box.active_ingredient.value)
    if key:
        return key
    return ingredient_key(box.brand_name.value)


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
        raw_key = ingredient_key(line.active_ingredient.value)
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

            line_strength = parse_strength(line.strength.value)
            box_strength = parse_strength(paired_box.strength.value)
            if box_strength is None and paired_cum is not None:
                box_strength = paired_cum.strength
            if (
                line_strength is not None
                and box_strength is not None
                and not same_strength(line_strength, box_strength)
            ):
                line_flags.append("STRENGTH_MISMATCH")

        if _line_needs_review(line):
            line_flags.append("NEEDS_REVIEW")

        line_results.append(
            LineResult(
                line=line,
                box=paired_box,
                cum=paired_cum,
                flags=_order_flags(line_flags),
                ingredient_norm=line_key or None,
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
