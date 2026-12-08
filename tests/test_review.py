from __future__ import annotations

from app.match import LineResult, Reconciliation
from app.review import (
    ReviewItem,
    apply_edits,
    missing_confirmations,
    prepare_lines,
    review_items,
)
from app.schemas import ExtractionResult, FieldValue, PrescriptionLine


def _fv(
    value: str | None,
    confidence: str = "high",
    unreadable: bool = False,
) -> FieldValue:
    return FieldValue(value=value, confidence=confidence, unreadable=unreadable)


def _line(
    line_no: int = 1,
    *,
    name: FieldValue | None = None,
    strength: FieldValue | None = None,
    dose: FieldValue | None = None,
    frequency: FieldValue | None = None,
    duration: FieldValue | None = None,
    instructions: FieldValue | None = None,
) -> PrescriptionLine:
    return PrescriptionLine(
        line_no=line_no,
        name_as_written=name or _fv("Losartán 50 mg"),
        active_ingredient=_fv("losartán"),
        strength=strength or _fv("50 mg"),
        form=_fv("tableta"),
        dose=dose or _fv("1 tableta"),
        frequency=frequency or _fv("cada 12 horas"),
        duration=duration or _fv("30 días"),
        instructions=instructions or _fv(None),
    )


def _extraction(lines: list[PrescriptionLine]) -> ExtractionResult:
    return ExtractionResult(
        prescription_image_index=0,
        prescription_lines=lines,
        boxes=[],
        unusable_images=[],
    )


def _reconciliation(
    lines: list[PrescriptionLine],
    flags_by_line: dict[int, list[str]] | None = None,
) -> Reconciliation:
    flags_map = flags_by_line or {}
    return Reconciliation(
        lines=[
            LineResult(
                line=line,
                box=None,
                cum=None,
                flags=flags_map.get(line.line_no, []),
                ingredient_norm=None,
            )
            for line in lines
        ],
        extra_boxes=[],
        all_boxes=[],
    )


def test_review_items_flags_unreadable_and_low_confidence():
    line = _line(
        1,
        strength=_fv(None, confidence="low", unreadable=True),
        dose=_fv("1 tab", confidence="low", unreadable=False),
    )
    ext = _extraction([line])
    rec = _reconciliation([line])

    items = review_items(ext, rec)

    assert items == [
        ReviewItem(line_no=1, field="strength", reason="ilegible", value=None),
        ReviewItem(line_no=1, field="dose", reason="poca_confianza", value="1 tab"),
    ]


def test_review_items_flags_unrecognized_frequency():
    line = _line(1, frequency=_fv("cuando el médico diga"))
    ext = _extraction([line])
    rec = _reconciliation([line])

    items = review_items(ext, rec)

    assert items == [
        ReviewItem(
            line_no=1,
            field="frequency",
            reason="frecuencia_no_reconocida",
            value="cuando el médico diga",
        )
    ]


def test_review_items_does_not_flag_prn_frequency_or_instructions():
    prn_freq_line = _line(1, frequency=_fv("si hay dolor"))
    prn_instr_line = _line(
        2,
        frequency=_fv(None),
        instructions=_fv("si es necesario para el dolor"),
    )
    ext = _extraction([prn_freq_line, prn_instr_line])
    rec = _reconciliation([prn_freq_line, prn_instr_line])

    items = review_items(ext, rec)

    assert items == []


def test_review_items_flags_strength_mismatch():
    line = _line(1, strength=_fv("100 mg"))
    ext = _extraction([line])
    rec = _reconciliation([line], flags_by_line={1: ["STRENGTH_MISMATCH"]})

    items = review_items(ext, rec)

    assert items == [
        ReviewItem(
            line_no=1,
            field="strength",
            reason="concentracion_no_coincide",
            value="100 mg",
        )
    ]


def test_prepare_lines_and_review_items_repaired_dash_pattern():
    line = _line(
        1,
        dose=_fv("1-0-1"),
        frequency=_fv(None),
    )
    ext = _extraction([line])

    prepared = prepare_lines(ext)
    # Input must not be mutated
    assert ext.prescription_lines[0].dose.value == "1-0-1"
    assert ext.prescription_lines[0].frequency.value is None

    assert prepared.prescription_lines[0].frequency.value == "1-0-1"
    assert prepared.prescription_lines[0].frequency.confidence == "low"
    assert prepared.prescription_lines[0].dose.value == "1 unidad por toma"

    rec = _reconciliation(prepared.prescription_lines)
    items = review_items(prepared, rec)

    assert items == [
        ReviewItem(
            line_no=1,
            field="frequency",
            reason="poca_confianza",
            value="1-0-1",
        )
    ]


def test_apply_edits_updates_fields_without_mutating_input():
    line = _line(
        1,
        frequency=_fv("c/12?", confidence="low"),
        duration=_fv("30 días"),
    )
    ext = _extraction([line])

    long_note = "  tomar   con   agua  " + ("x" * 150)
    updated = apply_edits(
        ext,
        {
            (1, "frequency"): "  cada   12   horas  ",
            (1, "duration"): "   ",
            (1, "instructions"): long_note,
            (1, "unknown_field"): "ignorado",
            (99, "frequency"): "cada 8 horas",
        },
    )

    # Original extraction unchanged
    assert ext.prescription_lines[0].frequency.value == "c/12?"
    assert ext.prescription_lines[0].frequency.confidence == "low"
    assert ext.prescription_lines[0].duration.value == "30 días"
    assert ext.prescription_lines[0].instructions.value is None

    # Updated extraction reflects edits
    new_line = updated.prescription_lines[0]
    assert new_line.frequency == FieldValue(
        value="cada 12 horas", confidence="high", unreadable=False
    )
    assert new_line.duration == FieldValue(
        value=None, confidence="low", unreadable=True
    )
    assert new_line.instructions.value is not None
    assert len(new_line.instructions.value) == 120
    assert new_line.instructions.value.startswith("tomar con agua ")
    assert new_line.instructions.confidence == "high"
    assert new_line.instructions.unreadable is False


def test_missing_confirmations_returns_unconfirmed_items():
    items = [
        ReviewItem(line_no=1, field="strength", reason="ilegible", value=None),
        ReviewItem(
            line_no=1, field="frequency", reason="poca_confianza", value="1-0-1"
        ),
    ]
    missing = missing_confirmations(items, {(1, "strength")})
    assert missing == [items[1]]
    assert missing_confirmations(items, {(1, "strength"), (1, "frequency")}) == []
