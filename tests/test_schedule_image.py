import io
from datetime import date

import pytest
from PIL import Image

from app.schedule_image import _layout, load_font, render_schedule_png
from app.schemas import FieldValue, PrescriptionLine


def _fv(value: str | None) -> FieldValue:
    return FieldValue(value=value, confidence="high", unreadable=False)


def _make_line(
    line_no: int,
    name: str,
    strength: str | None = "50 mg",
    dose: str | None = "1 tableta",
    frequency: str | None = "cada 12 horas",
    instructions: str | None = None,
) -> PrescriptionLine:
    return PrescriptionLine(
        line_no=line_no,
        name_as_written=_fv(name),
        active_ingredient=_fv(None),
        strength=_fv(strength),
        form=_fv("tableta"),
        dose=_fv(dose),
        frequency=_fv(frequency),
        duration=_fv("30 días"),
        instructions=_fv(instructions),
    )


def _sample_lines(count: int) -> list[PrescriptionLine]:
    specs = [
        (
            "AMOXICILINA + ÁCIDO CLAVULÁNICO SUSPENSIÓN",
            "875/125 mg",
            "1 tableta",
            "cada 12 horas",
            "con las comidas",
        ),
        ("Omeprazol", "20 mg", "1 cápsula", "1 vez al día en ayunas", None),
        ("Metformina", "850 mg", "1 tableta", "cada 8 horas", "con alimentos"),
        ("Losartán", "50 mg", "1 tableta", "cada 12 horas", None),
        ("Atorvastatina", "20 mg", "1 tableta", "antes de dormir", None),
        ("Enalapril", "10 mg", "1 tableta", "cada 24 horas", None),
        ("Hidroclorotiazida", "25 mg", "1 tableta", "cada 24 horas", None),
        ("Levotiroxina", "50 microgramos", "1 tableta", "en ayunas", None),
        ("Acetaminofén", "500 mg", "1 tableta", "cada 6 horas", None),
    ]
    return [
        _make_line(idx + 1, name, strength, dose, freq, ins)
        for idx, (name, strength, dose, freq, ins) in enumerate(specs[:count])
    ]


@pytest.mark.parametrize("count", [1, 5, 9])
@pytest.mark.parametrize("size", ["phone", "print"])
def test_render_sizes_and_text_bounds(count: int, size: str):
    lines = _sample_lines(count)
    start = date(2026, 12, 8)
    alerts = [("GRAVE", "Warfarina", "Ibuprofeno")] if count >= 5 else []

    layout = _layout(lines, alerts, start, size)
    png_bytes = render_schedule_png(lines, alerts, start, size)

    with Image.open(io.BytesIO(png_bytes)) as img:
        assert img.format == "PNG"
        assert img.size == (layout.width, layout.height)
        if size == "phone":
            assert img.width == 1080
            assert img.height >= 1920
        else:
            assert img.size == (2480, 3508)
            dpi = img.info.get("dpi")
            assert dpi is not None
            assert round(dpi[0]) == 300
            assert round(dpi[1]) == 300

    assert len(layout.grid_line_nos) == count
    assert layout.text_boxes

    for box in layout.text_boxes:
        bx0, by0, bx1, by1 = box.bbox
        cx0, cy0, cx1, cy1 = box.cell
        assert bx0 >= cx0, f"{box.text!r} overflows cell left: {box}"
        assert by0 >= cy0, f"{box.text!r} overflows cell top: {box}"
        assert bx1 <= cx1, f"{box.text!r} overflows cell right: {box}"
        assert by1 <= cy1, f"{box.text!r} overflows cell bottom: {box}"
        assert bx0 >= 0 and by0 >= 0
        assert bx1 <= layout.width and by1 <= layout.height


def test_needs_review_without_doses_and_prn_excluded_from_grid():
    scheduled = _make_line(1, "Losartán", "50 mg", "1 tableta", "cada 12 horas")
    unrecognized = _make_line(
        2, "Medicamento Dudoso", "10 mg", "1 tableta", "según evolución"
    )
    prn = _make_line(
        3,
        "Ibuprofeno",
        "400 mg",
        "1 tableta",
        "si hay dolor cada 6 horas",
    )

    layout = _layout([scheduled, unrecognized, prn], [], date(2026, 12, 8), "phone")

    assert layout.grid_line_nos == [1]
    assert layout.prn_names == ["Ibuprofeno"]
    all_texts = [box.text for box in layout.text_boxes]
    assert any("Solo si lo necesita" in t for t in all_texts)
    assert any("Ibuprofeno" in t and "máximo cada 6 horas" in t for t in all_texts)
    assert not any("Medicamento Dudoso" in t for t in all_texts)


def test_alerts_strip_rendered_when_alerts_given():
    lines = _sample_lines(2)
    alerts = [
        ("GRAVE", "Warfarina", "Ibuprofeno"),
        ("MODERADA", "Enalapril", "Losartán"),
    ]
    layout = _layout(lines, alerts, date(2026, 12, 8), "phone")

    assert len(layout.alert_rows) == 2
    all_texts = " ".join(box.text for box in layout.text_boxes)
    assert "GRAVE" in all_texts
    assert "Warfarina + Ibuprofeno" in all_texts
    assert "MODERADA" in all_texts
    assert "Hable con su farmacéutico sobre estas combinaciones." in all_texts


def test_render_schedule_png_is_deterministic():
    lines = _sample_lines(5)
    alerts = [("GRAVE", "Warfarina", "Ibuprofeno")]
    start = date(2026, 12, 8)

    first = render_schedule_png(lines, alerts, start, "phone")
    second = render_schedule_png(lines, alerts, start, "phone")
    assert first == second


@pytest.mark.parametrize("size", ["phone", "print"])
def test_drawn_font_width_fits_cell(size: str):
    """The width is re-measured with the font that is actually drawn (role + px),
    so a text measured in one face and drawn in another cannot overflow."""
    for count in (1, 3, 9):
        layout = _layout(_sample_lines(count), [], date(2026, 12, 8), size)
        for op in layout._text_ops:
            x0, _, x1, _ = load_font(op.role, op.font_px).getbbox(op.text)
            assert op.x + x1 <= op.cell[2], f"{op.text!r} ({op.role} {op.font_px}px) overflows {op.cell}"


def test_short_name_drops_copied_strength_and_form():
    from app.schedule_image import _short_name

    assert _short_name("losartán 50 mg tableta", "50 mg") == "losartán"
    assert _short_name("Lipitor 20 mg tableta", "20 mg") == "Lipitor"
    assert _short_name("Metformina", "850 mg") == "Metformina"
    assert _short_name("AMOXICILINA + ÁCIDO CLAVULÁNICO SUSPENSIÓN", "875/125 mg") == "AMOXICILINA + ÁCIDO CLAVULÁNICO"
    assert _short_name("50 mg", "50 mg") == "50 mg"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ibuprofeno 400 mg tableta", "ibuprofeno"),
        ("omeprazol 20 mg cápsula", "omeprazol"),
        ("amoxicilina 250 mg/5 mL suspensión", "amoxicilina"),
        ("insulina glargina 100 UI/mL", "insulina glargina"),
        ("warfarina", "warfarina"),
    ],
)
def test_bare_name_drops_strength_and_form(raw, expected):
    from app.schedule_image import _bare_name

    assert _bare_name(raw) == expected
