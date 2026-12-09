import io
import json
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
import pytest

from app import db as app_db
from app import explain as app_explain
from app import fda as app_fda
from app import main as app_main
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


def _warfarin_ibuprofen_extraction_dict() -> dict:
    return {
        "prescription_image_index": 0,
        "prescription_lines": [
            {
                "line_no": 1,
                "name_as_written": _fv("Warfarina 5 mg"),
                "active_ingredient": _fv("warfarina"),
                "strength": _fv("5 mg"),
                "form": _fv("tableta"),
                "dose": _fv("1 tableta"),
                "frequency": _fv("cada 24 horas"),
                "duration": _fv("30 días"),
                "instructions": _fv(None),
            },
            {
                "line_no": 2,
                "name_as_written": _fv("Ibuprofeno 400 mg"),
                "active_ingredient": _fv("ibuprofeno"),
                "strength": _fv("400 mg"),
                "form": _fv("tableta"),
                "dose": _fv("1 tableta"),
                "frequency": _fv("cada 8 horas"),
                "duration": _fv("5 días"),
                "instructions": _fv(None),
            },
        ],
        "boxes": [],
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


def _make_tmp_ddinter_db(tmp_path: Path) -> Path:
    db_file = _make_tmp_cum_db(tmp_path)
    conn = app_db.connect(db_file)
    try:
        conn.executescript(
            """
            CREATE TABLE ddinter_drug (
                ddinter_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                name_norm TEXT NOT NULL
            );
            CREATE TABLE ddinter (
                id_a TEXT NOT NULL,
                drug_a TEXT NOT NULL,
                id_b TEXT NOT NULL,
                drug_b TEXT NOT NULL,
                level TEXT NOT NULL,
                drug_a_norm TEXT NOT NULL,
                drug_b_norm TEXT NOT NULL,
                UNIQUE(id_a, id_b)
            );
            INSERT INTO ddinter_drug VALUES
                ('DDInter1951', 'Warfarin', 'warfarin'),
                ('DDInter900', 'Ibuprofen', 'ibuprofen');
            INSERT INTO ddinter VALUES
                ('DDInter1951', 'Warfarin', 'DDInter900', 'Ibuprofen', 'Major',
                 'warfarin', 'ibuprofen');
            """
        )
        conn.commit()
    finally:
        conn.close()
    return db_file


def test_index_returns_200_and_contains_prompt():
    response = client.get("/")
    assert response.status_code == 200
    assert "Tome una foto" in response.text
    assert 'aria-current="step"' in response.text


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


def test_analizar_with_png_returns_200_and_revisar(tmp_path, monkeypatch):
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
    assert "Revisar su fórmula" in response.text
    assert "Losartán 50 mg" in response.text
    assert "Confirmar" in response.text
    assert "Atrás" in response.text
    assert (
        "Faltan 0 por revisar" in response.text
        or "Todo revisado" in response.text
    )


def test_ejemplo_sends_the_bundled_sample_images(tmp_path, monkeypatch):
    db_file = _make_tmp_cum_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    seen: list[int] = []
    expected = ExtractionResult.model_validate(_sample_extraction_dict())

    def fake_extract(images):
        seen.append(len(images))
        return expected, "gemini-fake-flash"

    monkeypatch.setattr(app_pipeline, "extract", fake_extract)

    response = client.post("/ejemplo")
    assert response.status_code == 200
    assert "Revisar su fórmula" in response.text
    assert seen == [len(app_main.EXAMPLE_FILES)]


def test_index_offers_the_example():
    response = client.get("/")
    assert 'action="/ejemplo"' in response.text
    assert "Probar con un ejemplo" in response.text


def test_analizar_empty_lines_shows_empty_state(tmp_path, monkeypatch):
    db_file = _make_tmp_cum_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    empty_extraction = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[],
        boxes=[],
        unusable_images=[],
    )
    monkeypatch.setattr(
        app_pipeline,
        "extract",
        lambda images: (empty_extraction, "gemini-fake-flash"),
    )

    response = client.post(
        "/analizar",
        files={"formula": ("formula.png", _small_png_bytes(), "image/png")},
    )
    assert response.status_code == 200
    assert "No encontramos medicamentos en la foto." in response.text
    assert "Tomar otra foto" in response.text


def test_analizar_low_confidence_frequency_shows_pending_one(tmp_path, monkeypatch):
    db_file = _make_tmp_cum_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    data = _sample_extraction_dict()
    data["prescription_lines"][0]["frequency"] = _fv("c/12?", confidence="low")
    expected = ExtractionResult.model_validate(data)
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
    assert "Revisar su fórmula" in response.text
    assert "Faltan 1 por revisar" in response.text


def test_confirmar_without_checkbox_returns_400_and_pending_alert(
    tmp_path, monkeypatch
):
    db_file = _make_tmp_cum_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    data = _sample_extraction_dict()
    data["prescription_lines"][0]["frequency"] = _fv("c/12?", confidence="low")
    extraction = ExtractionResult.model_validate(data)
    extraction_json = json.dumps(
        extraction.model_dump(mode="json"), ensure_ascii=False
    )

    response = client.post(
        "/confirmar",
        data={
            "extraction_json": extraction_json,
            "model_used": "gemini-fake-flash",
            "elapsed_s": "1.2",
            "f-1-frequency": "cada 12 horas",
        },
    )
    assert response.status_code == 400
    assert "Faltan 1 por revisar" in response.text
    assert "cada 12 horas" in response.text


def test_confirmar_with_edit_and_checkbox_returns_200_and_horario(
    tmp_path, monkeypatch
):
    db_file = _make_tmp_cum_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    data = _sample_extraction_dict()
    data["prescription_lines"][0]["frequency"] = _fv("c/12?", confidence="low")
    extraction = ExtractionResult.model_validate(data)
    extraction_json = json.dumps(
        extraction.model_dump(mode="json"), ensure_ascii=False
    )

    response = client.post(
        "/confirmar",
        data={
            "extraction_json": extraction_json,
            "model_used": "gemini-fake-flash",
            "elapsed_s": "1.2",
            "f-1-frequency": "cada 12 horas",
            "ok-1-frequency": "1",
        },
    )
    assert response.status_code == 200
    assert "Descargar mi horario" in response.text
    assert "Pastillero de hoy" in response.text
    assert "08:00" in response.text
    assert "20:00" in response.text
    assert "VERIFICADO INVIMA" in response.text
    assert 'steps-item--current" aria-current="step"' in response.text
    assert ">3</span>" in response.text


def test_confirmar_shows_grave_banner_without_calling_openfda(tmp_path, monkeypatch):
    db_file = _make_tmp_ddinter_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    def should_not_call(*args, **kwargs):
        raise AssertionError("openFDA must not be called on /confirmar")

    monkeypatch.setattr(app_fda, "quotes_for_pair", should_not_call)

    extraction = ExtractionResult.model_validate(_warfarin_ibuprofen_extraction_dict())
    extraction_json = json.dumps(
        extraction.model_dump(mode="json"), ensure_ascii=False
    )

    response = client.post(
        "/confirmar",
        data={
            "extraction_json": extraction_json,
            "model_used": "gemini-fake-flash",
            "elapsed_s": "1.0",
        },
    )
    assert response.status_code == 200
    assert "Descargar mi horario" in response.text
    assert "Hay 1 alerta GRAVE entre sus medicamentos." in response.text
    assert "paso 4" in response.text


def test_alertas_shows_grave_alert_with_fda_explanation(tmp_path, monkeypatch):
    db_file = _make_tmp_ddinter_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    label = app_fda.LabelInfo(
        generic_name="WARFARIN SODIUM",
        set_id="abc-123",
        text="Concomitant use of warfarin with NSAIDs increases bleeding risk.",
    )
    monkeypatch.setattr(
        app_fda,
        "quotes_for_pair",
        lambda drug_a, drug_b, **kwargs: (
            ["Concomitant use of warfarin with NSAIDs increases bleeding risk."],
            label,
        ),
    )
    monkeypatch.setattr(
        app_explain,
        "explain_pairs",
        lambda pairs, report=None, **kwargs: {
            "0": (
                "Tomar Warfarina 5 mg con Ibuprofeno 400 mg puede aumentar el riesgo de sangrado.",
                "Consulte hoy a su médico o farmacéutico.",
            )
        },
    )

    extraction = ExtractionResult.model_validate(_warfarin_ibuprofen_extraction_dict())
    confirmed_json = extraction.model_dump_json()

    response = client.post(
        "/alertas",
        data={
            "confirmed_json": confirmed_json,
            "model_used": "gemini-fake-flash",
            "elapsed_s": "1.0",
        },
    )
    assert response.status_code == 200
    assert "Alertas entre sus medicamentos" in response.text
    assert "GRAVE" in response.text
    assert "DDInter 2.0" in response.text
    assert "Según la etiqueta oficial (FDA, EE. UU.):" in response.text
    assert "Ver la etiqueta en DailyMed" in response.text
    assert "Ver texto original (inglés)" in response.text
    assert "Terminar" in response.text


def test_alertas_shows_base_alert_when_explain_returns_empty(tmp_path, monkeypatch):
    db_file = _make_tmp_ddinter_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    label = app_fda.LabelInfo(
        generic_name="WARFARIN SODIUM",
        set_id="abc-123",
        text="Concomitant use of warfarin with NSAIDs increases bleeding risk.",
    )
    monkeypatch.setattr(
        app_fda,
        "quotes_for_pair",
        lambda drug_a, drug_b, **kwargs: (
            ["Concomitant use of warfarin with NSAIDs increases bleeding risk."],
            label,
        ),
    )
    monkeypatch.setattr(
        app_explain,
        "explain_pairs",
        lambda pairs, report=None, **kwargs: {},
    )

    extraction = ExtractionResult.model_validate(_warfarin_ibuprofen_extraction_dict())
    confirmed_json = extraction.model_dump_json()

    response = client.post(
        "/alertas",
        data={
            "confirmed_json": confirmed_json,
            "model_used": "gemini-fake-flash",
            "elapsed_s": "1.0",
        },
    )
    assert response.status_code == 200
    assert "Alertas entre sus medicamentos" in response.text
    assert "GRAVE" in response.text
    assert "DDInter clasifica esta combinación como GRAVE" in response.text
    assert "Según la etiqueta oficial" not in response.text


def test_alertas_shows_base_alert_when_openfda_raises(tmp_path, monkeypatch):
    db_file = _make_tmp_ddinter_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    def boom(drug_a, drug_b, **kwargs):
        raise RuntimeError("openFDA unreachable")

    monkeypatch.setattr(app_fda, "quotes_for_pair", boom)

    extraction = ExtractionResult.model_validate(_warfarin_ibuprofen_extraction_dict())
    confirmed_json = extraction.model_dump_json()

    response = client.post(
        "/alertas",
        data={
            "confirmed_json": confirmed_json,
            "model_used": "gemini-fake-flash",
            "elapsed_s": "1.0",
        },
    )
    assert response.status_code == 200
    assert "Alertas entre sus medicamentos" in response.text
    assert "GRAVE" in response.text
    assert "DDInter clasifica esta combinación como GRAVE" in response.text


def test_alertas_rejects_oversized_or_invalid_confirmed_json():
    bad_json_resp = client.post(
        "/alertas",
        data={"confirmed_json": "{not valid json"},
    )
    assert bad_json_resp.status_code == 400
    assert "No se pudieron leer los datos de la fórmula." in bad_json_resp.text

    oversized_resp = client.post(
        "/alertas",
        data={"confirmed_json": "x" * 200_001},
    )
    assert oversized_resp.status_code == 400
    assert "No se pudieron leer los datos de la fórmula." in oversized_resp.text


def test_confirmar_rejects_oversized_or_invalid_extraction_json():
    bad_json_resp = client.post(
        "/confirmar",
        data={"extraction_json": "{not valid json"},
    )
    assert bad_json_resp.status_code == 400
    assert "No se pudieron leer los datos de la fórmula." in bad_json_resp.text

    oversized_resp = client.post(
        "/confirmar",
        data={"extraction_json": "x" * 200_001},
    )
    assert oversized_resp.status_code == 400
    assert "No se pudieron leer los datos de la fórmula." in oversized_resp.text


def test_horario_png_returns_phone_and_print_images(tmp_path, monkeypatch):
    db_file = _make_tmp_ddinter_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))

    extraction = ExtractionResult.model_validate(_warfarin_ibuprofen_extraction_dict())
    confirmed_json = extraction.model_dump_json()

    phone_resp = client.post(
        "/horario.png",
        data={"confirmed_json": confirmed_json, "size": "phone"},
    )
    assert phone_resp.status_code == 200
    assert phone_resp.headers["content-type"].startswith("image/png")
    assert 'filename="mi-horario-telefono.png"' in phone_resp.headers["content-disposition"]
    with Image.open(io.BytesIO(phone_resp.content)) as img:
        assert img.width == 1080
        assert img.height >= 1920

    print_resp = client.post(
        "/horario.png",
        data={"confirmed_json": confirmed_json, "size": "print"},
    )
    assert print_resp.status_code == 200
    assert print_resp.headers["content-type"].startswith("image/png")
    assert 'filename="mi-horario-a4.png"' in print_resp.headers["content-disposition"]
    with Image.open(io.BytesIO(print_resp.content)) as img:
        assert img.size == (2480, 3508)


def test_horario_png_rejects_bad_size_and_invalid_json():
    extraction = ExtractionResult.model_validate(_sample_extraction_dict())
    confirmed_json = extraction.model_dump_json()

    bad_size = client.post(
        "/horario.png",
        data={"confirmed_json": confirmed_json, "size": "poster"},
    )
    assert bad_size.status_code == 400

    bad_json = client.post(
        "/horario.png",
        data={"confirmed_json": "{invalid", "size": "phone"},
    )
    assert bad_json.status_code == 400

    oversized = client.post(
        "/horario.png",
        data={"confirmed_json": "x" * 200_001, "size": "phone"},
    )
    assert oversized.status_code == 400


def test_calendario_ics_returns_text_calendar():
    result = ExtractionResult.model_validate(_sample_extraction_dict())
    lines_json = app_pipeline.lines_to_json(result.prescription_lines)

    response = client.post("/calendario.ics", data={"lines_json": lines_json})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    assert 'filename="mediclaro.ics"' in response.headers["content-disposition"]
    assert "BEGIN:VEVENT" in response.text


def test_horario_png_rejects_too_many_lines():
    data = _sample_extraction_dict()
    first = data["prescription_lines"][0]
    data["prescription_lines"] = [dict(first, line_no=i + 1) for i in range(31)]
    confirmed_json = ExtractionResult.model_validate(data).model_dump_json()
    resp = client.post("/horario.png", data={"confirmed_json": confirmed_json, "size": "phone"})
    assert resp.status_code == 400


def _post_analizar(tmp_path, monkeypatch, data):
    db_file = _make_tmp_cum_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))
    extraction = ExtractionResult.model_validate(data)
    monkeypatch.setattr(app_pipeline, "extract", lambda images: (extraction, "gemini-fake-flash"))
    return client.post(
        "/analizar",
        files={"formula": ("formula.png", _small_png_bytes(), "image/png")},
    )


def test_formula_without_box_is_checked_in_invima_and_box_is_a_quiet_note(
    tmp_path, monkeypatch
):
    data = _sample_extraction_dict()
    data["boxes"] = []
    response = _post_analizar(tmp_path, monkeypatch, data)

    assert response.status_code == 200
    assert "EN INVIMA" in response.text  # losartán 50 mg exists in the registry
    assert "NO ENCONTRADO EN INVIMA" not in response.text
    assert "Sin foto de la caja (opcional)" in response.text
    assert "Falta la caja" not in response.text


@pytest.mark.parametrize("with_box", [False, True])
def test_medicine_absent_from_invima_says_not_found(tmp_path, monkeypatch, with_box):
    data = _sample_extraction_dict()
    data["prescription_lines"][0]["name_as_written"]["value"] = "Xyzzolina 10 mg"
    data["prescription_lines"][0]["active_ingredient"]["value"] = "xyzzolina"
    if with_box:
        box = data["boxes"][0]
        box["brand_name"]["value"] = "Xyzzolina"
        box["active_ingredient"]["value"] = "xyzzolina"
        box["registro_sanitario"]["value"] = None
    else:
        data["boxes"] = []
    response = _post_analizar(tmp_path, monkeypatch, data)

    assert response.status_code == 200
    assert "NO ENCONTRADO EN INVIMA" in response.text
    assert ("Sin foto de la caja (opcional)" in response.text) is (not with_box)


def test_horario_has_alarm_section_config_and_dose_keys(tmp_path, monkeypatch):
    db_file = _make_tmp_cum_db(tmp_path)
    original_connect = app_db.connect
    monkeypatch.setattr(app_db, "connect", lambda: original_connect(db_file))
    data = _sample_extraction_dict()
    data["boxes"] = []
    extraction_json = json.dumps(
        ExtractionResult.model_validate(data).model_dump(mode="json"), ensure_ascii=False
    )

    response = client.post("/confirmar", data={"extraction_json": extraction_json})
    assert response.status_code == 200
    text = response.text
    assert "Activar alarmas en el calendario" in text
    assert 'id="alarm-config"' in text
    assert 'data-dose-key="1@' in text
    assert 'rel="manifest"' in text

    config_raw = text.split('id="alarm-config">', 1)[1].split("</script>", 1)[0]
    config = json.loads(config_raw)
    assert config["lang"] == "es"
    assert config["doses"] and config["doses"][0]["key"].startswith("1@")
    assert config["strings"]["alarm.due_body"] == "Tomar: {names}"


def test_alarmas_page_service_worker_and_manifest_are_served():
    page = client.get("/alarmas?lang=en")
    assert page.status_code == 200
    assert "My alarms" in page.text
    assert 'id="alarm-strings"' in page.text

    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert sw.headers["service-worker-allowed"] == "/"
    assert "javascript" in sw.headers["content-type"]

    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    body = manifest.json()
    assert body["start_url"] == "/alarmas"
    for icon in body["icons"]:
        assert client.get(icon["src"]).status_code == 200
