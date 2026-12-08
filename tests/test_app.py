from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.main import app
from app.schemas import ExtractionResult, FieldValue

client = TestClient(app)


def _fv(value: str | None, confidence: str = "high", unreadable: bool = False) -> dict:
    return {
        "value": value,
        "confidence": confidence,
        "unreadable": unreadable,
    }


def _sample_extraction_dict() -> dict:
    return {
        "prescription_image_index": 0,
        "prescription_lines": [
            {
                "line_no": 1,
                "name_as_written": _fv("Losartán 50 mg"),
                "active_ingredient": _fv("losartán"),
                "strength": _fv("50 mg"),
                "form": _fv("tableta"),
                "dose": _fv("1 tableta"),
                "frequency": _fv("cada 12 horas"),
                "duration": _fv("30 días"),
                "instructions": _fv(None),
            }
        ],
        "boxes": [
            {
                "image_index": 1,
                "brand_name": _fv("Losartán MK"),
                "active_ingredient": _fv("losartán potásico"),
                "strength": _fv("50 mg"),
                "form": _fv("tableta"),
                "units_per_box": _fv("30"),
                "registro_sanitario": _fv("INVIMA 2019M-0012345"),
                "lab": _fv("Tecnoquímicas"),
            }
        ],
        "unusable_images": [],
    }


def test_index_returns_200_and_contains_prompt():
    response = client.get("/")
    assert response.status_code == 200
    assert "Toma una foto" in response.text


def test_health_returns_ok():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_field_value_unreadable_forces_value_none():
    field = FieldValue(value="50 mg", confidence="low", unreadable=True)
    assert field.value is None
    assert field.unreadable is True


def test_extraction_result_valid_dict():
    result = ExtractionResult.model_validate(_sample_extraction_dict())
    assert result.prescription_image_index == 0
    assert len(result.prescription_lines) == 1
    assert result.prescription_lines[0].name_as_written.value == "Losartán 50 mg"
    assert len(result.boxes) == 1
    assert result.boxes[0].registro_sanitario.value == "INVIMA 2019M-0012345"
    assert result.unusable_images == []


def test_extraction_result_missing_required_field_raises():
    data = _sample_extraction_dict()
    del data["unusable_images"]
    with pytest.raises(ValidationError):
        ExtractionResult.model_validate(data)
