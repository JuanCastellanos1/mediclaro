from __future__ import annotations

import io
from datetime import date, time

import pytest
from PIL import Image

from app.db import connect
from app.extract import ExtractionError, ImageInput
from app.pipeline import (
    MAX_IMAGE_BYTES,
    ics_for,
    lines_from_json,
    lines_to_json,
    prepare_image,
    run,
)
from app.schemas import BoxReading, ExtractionResult, FieldValue, PrescriptionLine
from scripts.load_data import load_cum_rows


def _fv(
    value: str | None,
    confidence: str = "high",
    unreadable: bool = False,
) -> FieldValue:
    return FieldValue(value=value, confidence=confidence, unreadable=unreadable)


def _make_png_bytes(width: int, height: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(240, 235, 225)).save(
        buf, format="PNG"
    )
    return buf.getvalue()


def _sample_two_line_extraction() -> ExtractionResult:
    return ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[
            PrescriptionLine(
                line_no=1,
                name_as_written=_fv("Losartán 50 mg"),
                active_ingredient=_fv("losartán potásico"),
                strength=_fv("50 mg"),
                form=_fv("tableta"),
                dose=_fv("1 tableta"),
                frequency=_fv("cada 12 horas"),
                duration=_fv("30 días"),
                instructions=_fv(None),
            ),
            PrescriptionLine(
                line_no=2,
                name_as_written=_fv("Omeprazol 20 mg"),
                active_ingredient=_fv("omeprazol"),
                strength=_fv("20 mg"),
                form=_fv("cápsula"),
                dose=_fv("1 cápsula"),
                frequency=_fv("en ayunas"),
                duration=_fv("15 días"),
                instructions=_fv("en ayunas"),
            ),
        ],
        boxes=[
            BoxReading(
                image_index=1,
                brand_name=_fv("Losartán MK"),
                active_ingredient=_fv("Losartán potásico"),
                strength=_fv("50 mg"),
                form=_fv("tableta"),
                units_per_box=_fv("30 tabletas"),
                registro_sanitario=_fv("INVIMA 2019M-0012345"),
                lab=_fv("Tecnoquímicas"),
            )
        ],
        unusable_images=[],
    )


def _sample_cum_rows() -> list[dict[str, str]]:
    return [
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
        },
        {
            "expediente": "19900002",
            "consecutivocum": "1",
            "producto": "OMEPRAZOL 20 MG CAPSULAS",
            "principioactivo": "OMEPRAZOL",
            "cantidad": "20",
            "unidadmedida": "mg",
            "registrosanitario": "INVIMA 2020M-0098765",
            "estadocum": "Activo",
            "atc": "A02BC01",
        },
    ]


def test_prepare_image_downscales_large_png_to_jpeg():
    raw_png = _make_png_bytes(3000, 2000)
    prepared = prepare_image(raw_png, "formula.png")

    assert prepared.mime_type == "image/jpeg"
    with Image.open(io.BytesIO(prepared.data)) as result_img:
        assert result_img.format == "JPEG"
        assert max(result_img.size) <= 1800
        assert result_img.size == (1800, 1200)


def test_prepare_image_rejects_non_image_bytes():
    with pytest.raises(ValueError):
        prepare_image(b"esto no es una imagen", "nota.txt")


def test_prepare_image_rejects_oversized_file():
    oversized = b"\x00" * (MAX_IMAGE_BYTES + 1)
    with pytest.raises(ValueError):
        prepare_image(oversized, "enorme.jpg")


def test_run_returns_reconciled_schedule_and_doses():
    conn = connect(":memory:")
    try:
        load_cum_rows(conn, _sample_cum_rows())
        extraction = _sample_two_line_extraction()

        def fake_extractor(images: list[ImageInput]) -> tuple[ExtractionResult, str]:
            assert len(images) == 1
            return extraction, "gemini-test-flash"

        img = prepare_image(_make_png_bytes(100, 100), "rx.png")
        res = run([img], conn, wake=time(6, 0), extractor=fake_extractor)

        assert res.error_message is None
        assert res.model_used == "gemini-test-flash"
        assert res.elapsed_s is not None and res.elapsed_s >= 0
        assert res.reconciliation is not None
        assert len(res.reconciliation.lines) == 2
        assert res.reconciliation.lines[0].cum is not None
        assert res.schedule is not None
        assert len(res.schedule.doses) == 3
    finally:
        conn.close()


def test_run_handles_extraction_error():
    conn = connect(":memory:")
    try:
        load_cum_rows(conn, _sample_cum_rows())

        def failing_extractor(images: list[ImageInput]) -> tuple[ExtractionResult, str]:
            raise ExtractionError("blocked_SAFETY")

        img = prepare_image(_make_png_bytes(60, 60), "rx.png")
        res = run([img], conn, extractor=failing_extractor)

        assert res.error_message == "No pudimos leer esta imagen, intente de nuevo"
        assert res.extraction is None
        assert res.reconciliation is None
        assert res.schedule is None
        assert res.model_used is None
    finally:
        conn.close()


def test_lines_json_round_trip():
    lines = _sample_two_line_extraction().prescription_lines
    serialized = lines_to_json(lines)
    restored = lines_from_json(serialized)

    assert len(restored) == 2
    assert restored == lines


def test_ics_for_contains_vevent():
    lines = _sample_two_line_extraction().prescription_lines
    ics_text = ics_for(lines, date(2026, 12, 8))

    assert "BEGIN:VCALENDAR" in ics_text
    assert "BEGIN:VEVENT" in ics_text
    assert "Losartán 50 mg" in ics_text
