from __future__ import annotations

import io
import re
import string
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import extract, i18n, interactions, pipeline, ratelimit, review
from app.main import app
from app.ratelimit import Limit, RateLimiter
from app.schedule import build_schedule, to_ics
from app.schedule_image import _layout, render_schedule_png
from app.schemas import ExtractionResult, FieldValue, PrescriptionLine


def _fv(value: str | None) -> FieldValue:
    return FieldValue(value=value, confidence="high", unreadable=False)


def _sample_lines() -> list[PrescriptionLine]:
    return [
        PrescriptionLine(
            line_no=1,
            name_as_written=_fv("Losartán"),
            active_ingredient=_fv("losartán"),
            strength=_fv("50 mg"),
            form=_fv("tableta"),
            dose=_fv("1 tableta"),
            frequency=_fv("cada 12 horas"),
            duration=_fv("5 días"),
            instructions=_fv("con las comidas"),
        ),
        PrescriptionLine(
            line_no=2,
            name_as_written=_fv("Ibuprofeno"),
            active_ingredient=_fv("ibuprofeno"),
            strength=_fv("400 mg"),
            form=_fv("tableta"),
            dose=_fv("1 tableta"),
            frequency=_fv("si hay dolor cada 6 horas"),
            duration=_fv("5 días"),
            instructions=_fv(None),
        ),
    ]


def _format_fields(text: str) -> set[str]:
    return {
        field_name
        for _, field_name, _, _ in string.Formatter().parse(text)
        if field_name is not None
    }


def test_strings_keys_values_and_format_fields_match():
    assert set(i18n.STRINGS.keys()) == set(i18n.SUPPORTED)
    es = i18n.STRINGS["es"]
    en = i18n.STRINGS["en"]

    assert set(es.keys()) == set(en.keys())
    for key in es:
        assert es[key].strip(), f"Empty Spanish string for {key}"
        assert en[key].strip(), f"Empty English string for {key}"
        assert _format_fields(es[key]) == _format_fields(en[key]), (
            f"Format fields mismatch for {key}: {es[key]!r} vs {en[key]!r}"
        )


def test_t_unknown_lang_falls_back_to_default_and_missing_key_raises():
    assert i18n.t("fr", "png.title") == i18n.t(i18n.DEFAULT, "png.title")
    with pytest.raises(KeyError):
        i18n.t("en", "nonexistent.key")


def test_lang_query_sets_cookie_and_persists_english_errors(monkeypatch):
    monkeypatch.setattr(
        ratelimit,
        "limiter",
        RateLimiter(
            {
                "scan": Limit(10, 300, 3600),
                "alerts": Limit(10, 100, 3600),
            }
        ),
    )
    client = TestClient(app)

    resp = client.get("/?lang=en")
    assert resp.status_code == 200
    assert resp.cookies.get(i18n.COOKIE) == "en"

    # Follow-up request without ?lang= keeps English via cookie.
    no_files = client.post("/analizar")
    assert no_files.status_code == 400
    assert (
        "Select at least one photo of your prescription or the boxes."
        in no_files.text
    )


@pytest.mark.parametrize("size", ["phone", "print"])
def test_render_schedule_png_english(size: str):
    lines = _sample_lines()
    start = date(2026, 12, 8)
    alerts = [("Major", "Warfarina", "Ibuprofeno")]

    layout = _layout(lines, alerts, start, size, lang="en")
    png_bytes = render_schedule_png(lines, alerts, start, size, lang="en")

    with Image.open(io.BytesIO(png_bytes)) as img:
        assert img.format == "PNG"
        assert img.size == (layout.width, layout.height)

    all_texts = " ".join(box.text for box in layout.text_boxes)
    assert "MY MEDICATION SCHEDULE" in all_texts
    assert "From December 8, 2026" in all_texts
    assert "MEDICINE" in all_texts
    assert "MORNING" in all_texts
    assert "Only if needed" in all_texts
    assert "at most every 6 hours" in all_texts
    assert "SEVERE" in all_texts
    assert "Talk to your pharmacist about these combinations." in all_texts
    assert "Information, not medical advice." in all_texts
    assert "Made with MediClaro" in all_texts


def test_ics_in_english_contains_english_description():
    lines = _sample_lines()
    start = date(2026, 12, 8)
    schedule = build_schedule(lines, lang="en")

    ics_text = to_ics(schedule, lines, start, lang="en")
    assert "BEGIN:VEVENT" in ics_text
    assert "MediClaro · Information\\, not medical advice." in _unfold(ics_text)

    via_pipeline = pipeline.ics_for(lines, start, lang="en")
    assert "MediClaro · Information\\, not medical advice." in _unfold(via_pipeline)


def _unfold(ics_text: str) -> str:
    return ics_text.replace("\r\n ", "")


def test_english_download_filenames_and_ics_endpoint():
    lines = _sample_lines()
    extraction = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=lines,
        boxes=[],
        unusable_images=[],
    )
    confirmed_json = extraction.model_dump_json()

    client = TestClient(app)
    client.get("/?lang=en")

    phone_resp = client.post(
        "/horario.png",
        data={"confirmed_json": confirmed_json, "size": "phone"},
    )
    assert phone_resp.status_code == 200
    assert (
        'filename="my-schedule-phone.png"'
        in phone_resp.headers["content-disposition"]
    )

    print_resp = client.post(
        "/horario.png",
        data={"confirmed_json": confirmed_json, "size": "print"},
    )
    assert print_resp.status_code == 200
    assert (
        'filename="my-schedule-a4.png"'
        in print_resp.headers["content-disposition"]
    )

    ics_resp = client.post(
        "/calendario.ics",
        data={"lines_json": pipeline.lines_to_json(lines)},
    )
    assert ics_resp.status_code == 200
    assert 'filename="mediclaro.ics"' in ics_resp.headers["content-disposition"]
    assert "MediClaro · Information\\, not medical advice." in _unfold(ics_resp.text)


def test_english_helpers_in_interactions_review_pipeline_and_extract():
    assert interactions.level_label("Major", "en") == "SEVERE"
    assert interactions.level_label("Moderate", "en") == "MODERATE"
    assert interactions.level_label("Minor", "en") == "MINOR"
    assert "SEVERE" in (interactions.level_text("Major", "en") or "")
    assert "pharmacist" in interactions.pharmacist("en").lower()

    assert review.field_label("strength", "en") == "Strength"
    assert "cada 8 horas" in review.reason_message("frecuencia_no_reconocida", "en")

    with pytest.raises(ValueError, match="is empty"):
        pipeline.prepare_image(b"", "empty.jpg", lang="en")

    quota_err = extract.ExtractionError(
        reason="quota_exhausted",
        user_message=extract.QUOTA_EXHAUSTED_MESSAGE,
    )
    assert (
        extract.error_message_for(quota_err, "en")
        == extract.QUOTA_EXHAUSTED_MESSAGE_EN
    )


def test_all_template_t_keys_exist_in_both_languages():
    templates_dir = Path(__file__).resolve().parent.parent / "templates"
    pattern = re.compile(r"""\bt\(\s*(?:"([^"]+)"|'([^']+)')""")
    found_keys: set[str] = set()

    for template_path in sorted(templates_dir.glob("*.html")):
        content = template_path.read_text(encoding="utf-8")
        for match in pattern.finditer(content):
            key = match.group(1) or match.group(2)
            found_keys.add(key)
            assert key in i18n.STRINGS["es"], (
                f"Missing 'es' key {key!r} referenced in {template_path.name}"
            )
            assert key in i18n.STRINGS["en"], (
                f"Missing 'en' key {key!r} referenced in {template_path.name}"
            )

    assert found_keys, "Expected at least one t() key across templates/*.html"


def test_index_english_renders_html_lang_and_take_a_photo():
    client = TestClient(app)
    response = client.get("/?lang=en")
    assert response.status_code == 200
    assert '<html lang="en">' in response.text
    assert "Take a photo" in response.text
