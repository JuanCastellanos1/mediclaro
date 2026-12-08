import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
import pytest

from app import db as app_db
from app import pipeline as app_pipeline
from app.main import app
from app.schemas import ExtractionResult, FieldValue
from scripts.load_data import load_cum_rows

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


def _small_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(244, 241, 234)).save(buf, format="PNG")
    return buf.getvalue()


def _make_tmp_cum_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "mediclaro_test.db"
    conn = app_db.connect(db_file)
    try:
        load_cum_rows(
            conn,
            [
                {
                    "expediente": "19900001",
                    "consecutivocum": "1",
                    "producto": "LOSARTAN MK 50 MG TABLETAS",
                    "principioactivo": "LOSARTAN POTASICO",
                    "cantidad": "50",
                    "unidadmedida": "mg",
                    "registrosanitario": "INVIMA 2019M-0012345",
                    "estadocum": "Activo",
                    "atc": "C09CA01",
                }
            ],
        )
    finally:
        conn.close()
    return db_file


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


def test_analizar_with_no_files_returns_400():
    response = client.post("/analizar")
    assert response.status_code == 400
    assert "Seleccione al menos una foto" in response.text


def test_analizar_with_png_returns_200_and_pastillero(tmp_path, monkeypatch):
    db_file = _make_tmp_cum_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    expected = ExtractionResult.model_validate(_sample_extraction_dict())
    monkeypatch.setattr(
        app_pipeline,
        "extract",
        lambda images: (expected, "gemini-fake-flash"),
    )

    response = client.post(
        "/analizar",
        files={"formula": ("formula.png", _small_png_bytes(), "image/png")},
    )
    assert response.status_code == 200
    assert "Pastillero" in response.text
    assert "Verificado INVIMA" in response.text
    assert "Losartán 50 mg" in response.text


def test_calendario_ics_returns_text_calendar():
    result = ExtractionResult.model_validate(_sample_extraction_dict())
    lines_json = app_pipeline.lines_to_json(result.prescription_lines)

    response = client.post("/calendario.ics", data={"lines_json": lines_json})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    assert 'filename="mediclaro.ics"' in response.headers["content-disposition"]
    assert "BEGIN:VEVENT" in response.text
