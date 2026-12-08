from __future__ import annotations

import re
from dataclasses import dataclass

from app import i18n
from app.match import Reconciliation
from app.schedule import _has_prn_phrase, parse_frequency, repair_line
from app.schemas import ExtractionResult, FieldValue

SAFETY_FIELDS: tuple[str, ...] = (
    "name_as_written",
    "strength",
    "dose",
    "frequency",
    "duration",
)

EDITABLE_FIELDS: frozenset[str] = frozenset((*SAFETY_FIELDS, "instructions"))

_FIELD_LABEL_KEYS: dict[str, str] = {
    "name_as_written": "review.field.name_as_written",
    "strength": "review.field.strength",
    "dose": "review.field.dose",
    "frequency": "review.field.frequency",
    "duration": "review.field.duration",
    "instructions": "review.field.instructions",
}

_REASON_MESSAGE_KEYS: dict[str, str] = {
    "ilegible": "review.reason.ilegible",
    "poca_confianza": "review.reason.poca_confianza",
    "frecuencia_no_reconocida": "review.reason.frecuencia_no_reconocida",
    "concentracion_no_coincide": "review.reason.concentracion_no_coincide",
}

FIELD_LABELS: dict[str, str] = {
    field: i18n.t(i18n.DEFAULT, key) for field, key in _FIELD_LABEL_KEYS.items()
}

REASON_MESSAGES: dict[str, str] = {
    reason: i18n.t(i18n.DEFAULT, key) for reason, key in _REASON_MESSAGE_KEYS.items()
}

MAX_EDIT_CHARS = 120


def field_label(field_name: str, lang: str = "es") -> str:
    return i18n.t(lang, _FIELD_LABEL_KEYS[field_name])


def field_labels(lang: str = "es") -> dict[str, str]:
    return {field: i18n.t(lang, key) for field, key in _FIELD_LABEL_KEYS.items()}


def reason_message(reason: str, lang: str = "es") -> str:
    key = _REASON_MESSAGE_KEYS.get(reason)
    return i18n.t(lang, key) if key is not None else ""


@dataclass(frozen=True)
class ReviewItem:
    line_no: int
    field: str
    reason: str
    value: str | None


def prepare_lines(extraction: ExtractionResult) -> ExtractionResult:
    """Return a deep copy with prescription lines passed through schedule.repair_line.

    Lines repaired by moving a morning-noon-night pattern from dose to frequency
    are marked with low confidence on frequency so the user confirms the moved value.
    """
    prepared = extraction.model_copy(deep=True)
    repaired_lines = []
    for line in prepared.prescription_lines:
        repaired_line, was_repaired = repair_line(line)
        if was_repaired:
            repaired_line.frequency.confidence = "low"
            repaired_line.frequency.unreadable = False
        repaired_lines.append(repaired_line)
    prepared.prescription_lines = repaired_lines
    return prepared


def review_items(
    extraction: ExtractionResult,
    reconciliation: Reconciliation,
) -> list[ReviewItem]:
    """Identify fields requiring user review, ordered by line_no then SAFETY_FIELDS."""
    prepared = prepare_lines(extraction)
    line_res_by_no = {lr.line.line_no: lr for lr in reconciliation.lines}
    items: list[ReviewItem] = []

    for line in sorted(prepared.prescription_lines, key=lambda item: item.line_no):
        lr = line_res_by_no.get(line.line_no)
        flags = lr.flags if lr is not None else []
        instructions_text = line.instructions.value

        for field_name in SAFETY_FIELDS:
            fv: FieldValue = getattr(line, field_name)
            reason: str | None = None

            if fv.unreadable:
                reason = "ilegible"
            elif fv.confidence == "low":
                reason = "poca_confianza"
            elif field_name == "frequency":
                parsed = parse_frequency(fv.value)
                is_prn = parsed.prn or _has_prn_phrase(instructions_text)
                if parsed.needs_review and not is_prn:
                    reason = "frecuencia_no_reconocida"
            elif field_name == "strength":
                if "STRENGTH_MISMATCH" in flags:
                    reason = "concentracion_no_coincide"

            if reason is not None:
                items.append(
                    ReviewItem(
                        line_no=line.line_no,
                        field=field_name,
                        reason=reason,
                        value=fv.value,
                    )
                )

    return items


def apply_edits(
    extraction: ExtractionResult,
    edits: dict[tuple[int, str], str],
) -> ExtractionResult:
    """Return a new ExtractionResult with user-edited field values applied."""
    updated = extraction.model_copy(deep=True)
    lines_by_no = {line.line_no: line for line in updated.prescription_lines}

    for (line_no, field_name), raw_value in edits.items():
        if field_name not in EDITABLE_FIELDS:
            continue
        line = lines_by_no.get(line_no)
        if line is None:
            continue

        cleaned = re.sub(r"\s+", " ", raw_value).strip()[:MAX_EDIT_CHARS].strip()
        if cleaned:
            new_fv = FieldValue(
                value=cleaned,
                confidence="high",
                unreadable=False,
            )
        else:
            new_fv = FieldValue(
                value=None,
                confidence="low",
                unreadable=True,
            )
        setattr(line, field_name, new_fv)

    return updated


def missing_confirmations(
    items: list[ReviewItem],
    confirmed: set[tuple[int, str]],
) -> list[ReviewItem]:
    """Return the subset of required ReviewItems not present in confirmed."""
    return [
        item for item in items if (item.line_no, item.field) not in confirmed
    ]
