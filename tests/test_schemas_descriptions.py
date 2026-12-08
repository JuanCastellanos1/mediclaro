from __future__ import annotations

from app.schemas import ExtractionResult, FieldValue


def test_extraction_result_schema_includes_prescription_line_descriptions() -> None:
    schema = ExtractionResult.model_json_schema()
    defs = schema.get("$defs") or schema.get("definitions") or {}
    assert "PrescriptionLine" in defs

    props = defs["PrescriptionLine"]["properties"]
    frequency_desc = props["frequency"].get("description", "")
    instructions_desc = props["instructions"].get("description", "")

    assert "1-0-1" in frequency_desc
    assert "Cant" in instructions_desc


def test_unreadable_field_value_forces_value_to_none() -> None:
    field = FieldValue(value="50 mg", confidence="low", unreadable=True)

    assert field.unreadable is True
    assert field.value is None
