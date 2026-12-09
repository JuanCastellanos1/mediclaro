from __future__ import annotations

import csv
import re
import sqlite3
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations, product
from pathlib import Path

from app import i18n
from app.match import Reconciliation, ingredient_key, reading_ingredient_key

_LEVEL_KEY: dict[str, str] = {
    "Major": "level.major",
    "Moderate": "level.moderate",
    "Minor": "level.minor",
}
_LEVEL_TEXT_KEY: dict[str, str] = {
    "Major": "level_text.major",
    "Moderate": "level_text.moderate",
    "Minor": "level_text.minor",
}

LEVEL_ES = {
    level: i18n.t(i18n.DEFAULT, key) for level, key in _LEVEL_KEY.items()
}
LEVEL_TEXT_ES = {
    level: i18n.t(i18n.DEFAULT, key) for level, key in _LEVEL_TEXT_KEY.items()
}
SOURCE = "DDInter 2.0 (CC BY-NC-SA 4.0)"
PHARMACIST = i18n.t(i18n.DEFAULT, "interactions.pharmacist")

_ALIASES_PATH = str(Path(__file__).resolve().parent.parent / "data" / "aliases.csv")
_LEVEL_PRIORITY = {"Major": 0, "Moderate": 1, "Minor": 2, "Unknown": 3}


def level_label(level: str, lang: str = "es") -> str | None:
    key = _LEVEL_KEY.get(level)
    return i18n.t(lang, key) if key is not None else None


def level_text(level: str, lang: str = "es") -> str | None:
    key = _LEVEL_TEXT_KEY.get(level)
    return i18n.t(lang, key) if key is not None else None


def pharmacist(lang: str = "es") -> str:
    return i18n.t(lang, "interactions.pharmacist")


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


@lru_cache(maxsize=None)
def load_aliases(path: str = _ALIASES_PATH) -> dict[str, str]:
    with open(path, encoding="utf-8-sig", newline="") as aliases_file:
        return {
            row["es_key"]: row["ddinter_name"] for row in csv.DictReader(aliases_file)
        }


def resolve_ddinter(
    conn: sqlite3.Connection, ingredient: str | None
) -> list[tuple[str, str]]:
    key = ingredient_key(ingredient)
    if not key:
        return []

    aliases = load_aliases()
    names_by_id: dict[str, str] = {}
    for part in key.split(" + "):
        alias = aliases.get(part)
        if alias is not None:
            rows = conn.execute(
                "SELECT ddinter_id, name FROM ddinter_drug "
                "WHERE lower(name) = ? ORDER BY ddinter_id",
                (alias.lower(),),
            )
        else:
            rows = conn.execute(
                "SELECT ddinter_id, name FROM ddinter_drug "
                "WHERE name_norm = ? ORDER BY ddinter_id",
                (part,),
            )
        for ddinter_id, name in rows:
            names_by_id.setdefault(ddinter_id, name)
    return list(names_by_id.items())


@dataclass
class Medicine:
    label: str
    line_no: int | None
    ingredient: str | None


def medicines_from(
    reconciliation: Reconciliation,
    lang: str = "es",
) -> list[Medicine]:
    medicines: list[Medicine] = []
    for result in reconciliation.lines:
        line = result.line
        name = line.name_as_written.value
        active = line.active_ingredient.value
        ingredient = (
            result.cum.principioactivo
            if result.cum is not None
            # reconcile's key splits combinations written "a, b" or "a/b" and falls back to
            # the written name when no active ingredient was read
            else result.ingredient_norm or active or name
        )
        medicines.append(
            Medicine(
                label=name or active or i18n.t(lang, "med.line_fallback", n=line.line_no),
                line_no=line.line_no,
                ingredient=ingredient,
            )
        )

    for result in reconciliation.extra_boxes:
        box = result.box
        active = box.active_ingredient.value
        medicines.append(
            Medicine(
                label=(
                    box.brand_name.value
                    or active
                    or i18n.t(lang, "med.box_fallback", n=box.image_index + 1)
                ),
                line_no=None,
                ingredient=(
                    result.cum.principioactivo
                    if result.cum is not None
                    else reading_ingredient_key(active) or active
                ),
            )
        )
    return medicines


@dataclass
class Interaction:
    a: Medicine
    b: Medicine
    drug_a: str
    drug_b: str
    level: str
    level_es: str | None
    text_es: str | None


@dataclass
class InteractionReport:
    alerts: list[Interaction]
    unclassified: list[Interaction]
    not_found: list[Medicine]
    checked_pairs: int
    _drug_names: frozenset[str] = field(
        default_factory=frozenset, repr=False, compare=False, kw_only=True
    )


def _strongest_interaction(
    conn: sqlite3.Connection,
    a: Medicine,
    drugs_a: list[tuple[str, str]],
    b: Medicine,
    drugs_b: list[tuple[str, str]],
) -> Interaction | None:
    strongest: Interaction | None = None
    for (id_a, drug_a), (id_b, drug_b) in product(drugs_a, drugs_b):
        if id_a == id_b:
            continue
        row = conn.execute(
            "SELECT level FROM ddinter WHERE id_a = ? AND id_b = ?",
            sorted((id_a, id_b)),
        ).fetchone()
        if row is None:
            continue
        level = row[0]
        if strongest is None or _LEVEL_PRIORITY[level] < _LEVEL_PRIORITY[strongest.level]:
            strongest = Interaction(
                a, b, drug_a, drug_b, level, LEVEL_ES.get(level), LEVEL_TEXT_ES.get(level)
            )
    return strongest


def find_interactions(
    conn: sqlite3.Connection, medicines: Iterable[Medicine]
) -> InteractionReport:
    """Check each distinct pair of resolved medicines and keep its strongest DDInter hit."""
    resolved: dict[frozenset[str], tuple[Medicine, list[tuple[str, str]]]] = {}
    not_found: list[Medicine] = []
    for medicine in medicines:
        drugs = resolve_ddinter(conn, medicine.ingredient)
        if not drugs:
            not_found.append(medicine)
            continue
        ids = frozenset(drug_id for drug_id, _ in drugs)
        previous = resolved.get(ids)
        if previous is None or (previous[0].line_no is None and medicine.line_no is not None):
            resolved[ids] = (medicine, drugs)

    alerts: list[Interaction] = []
    unclassified: list[Interaction] = []
    checked_pairs = 0
    for (a, drugs_a), (b, drugs_b) in combinations(resolved.values(), 2):
        checked_pairs += 1
        interaction = _strongest_interaction(conn, a, drugs_a, b, drugs_b)
        if interaction is None:
            continue
        if interaction.level == "Unknown":
            unclassified.append(interaction)
        else:
            alerts.append(interaction)

    alerts.sort(key=lambda alert: (_LEVEL_PRIORITY[alert.level], alert.a.label, alert.b.label))
    # Keep the whole catalog so the guard can detect drugs absent from the input medicines.
    drug_names = frozenset(name for (name,) in conn.execute("SELECT name FROM ddinter_drug"))
    return InteractionReport(
        alerts, unclassified, not_found, checked_pairs, _drug_names=drug_names
    )


def explanation_is_grounded(text: str, report: InteractionReport) -> bool:
    """Reject DDInter English and Spanish alias drug names absent from the reported pairs."""
    norm_text = _strip_accents(text).casefold()
    allowed_names = {
        _strip_accents(name).casefold()
        for pair in (*report.alerts, *report.unclassified)
        for name in (pair.drug_a, pair.drug_b)
    }

    forbidden_names: set[str] = set()
    for name in report._drug_names:
        if not name:
            continue
        norm_name = _strip_accents(name).casefold()
        if norm_name not in allowed_names:
            forbidden_names.add(norm_name)

    for es_key, ddinter_name in load_aliases().items():
        if not es_key or not ddinter_name:
            continue
        if _strip_accents(ddinter_name).casefold() not in allowed_names:
            forbidden_names.add(_strip_accents(es_key).casefold())

    return not any(
        re.search(rf"(?<!\w){re.escape(name)}(?!\w)", norm_text)
        for name in forbidden_names
    )
