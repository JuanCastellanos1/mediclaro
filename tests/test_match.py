from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.db import connect
from app.match import (
    ingredient_key,
    name_key,
    match_box_to_cum,
    parse_strength,
    parse_strengths,
    reading_ingredient_key,
    reconcile,
    same_strength,
)
from app.schemas import (
    BoxReading,
    Confidence,
    ExtractionResult,
    FieldValue,
    PrescriptionLine,
)
from scripts.load_data import EXPECTED_CUM_COLUMNS, load_cum_rows


def _cum_row(**overrides: str) -> dict[str, str]:
    row = {col: "" for col in EXPECTED_CUM_COLUMNS}
    row.update(overrides)
    return row


def _fv(
    value: str | None,
    confidence: Confidence = "high",
    unreadable: bool = False,
) -> FieldValue:
    return FieldValue(
        value=value, confidence=confidence, unreadable=unreadable
    )


def _make_line(
    line_no: int = 1,
    name_as_written: str | None = "LOSARTÁN POTÁSICO",
    active_ingredient: str | None = None,
    strength: str | None = "50 mg",
    form: str | None = "tableta",
    dose: str | None = "1 tableta",
    frequency: str | None = "cada 24 horas",
    duration: str | None = "30 días",
    instructions: str | None = None,
    frequency_fv: FieldValue | None = None,
) -> PrescriptionLine:
    return PrescriptionLine(
        line_no=line_no,
        name_as_written=_fv(name_as_written),
        active_ingredient=_fv(active_ingredient),
        strength=_fv(strength),
        form=_fv(form),
        dose=_fv(dose),
        frequency=frequency_fv if frequency_fv is not None else _fv(frequency),
        duration=_fv(duration),
        instructions=_fv(instructions),
    )


def _make_box(
    image_index: int = 1,
    brand_name: str | None = "Losartán",
    active_ingredient: str | None = "Losartán potásico",
    strength: str | None = "50 mg",
    form: str | None = "tableta",
    units_per_box: str | None = "30 tabletas",
    registro_sanitario: str | None = "INVIMA 2019M-0012345-R1",
    lab: str | None = "Tecnoquímicas",
) -> BoxReading:
    return BoxReading(
        image_index=image_index,
        brand_name=_fv(brand_name),
        active_ingredient=_fv(active_ingredient),
        strength=_fv(strength),
        form=_fv(form),
        units_per_box=_fv(units_per_box),
        registro_sanitario=_fv(registro_sanitario),
        lab=_fv(lab),
    )


@pytest.fixture()
def cum_db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "t.db")
    fixtures = [
        _cum_row(
            expediente="20001001",
            consecutivocum="2",
            producto="LOSARTAN POTASICO 50 MG TABLETAS",
            principioactivo="LOSARTAN POTASICO",
            cantidad="50",
            unidadmedida="mg",
            registrosanitario="INVIMA 2019M-0012345-R1",
            estadocum="Inactivo",
            atc="C09CA01",
        ),
        _cum_row(
            expediente="20001001",
            consecutivocum="1",
            producto="LOSARTAN POTASICO 50 MG TABLETAS",
            principioactivo="LOSARTAN POTASICO",
            cantidad="50",
            unidadmedida="mg",
            registrosanitario="INVIMA 2019M-0012345-R1",
            estadocum="Activo",
            atc="C09CA01",
        ),
        _cum_row(
            expediente="20001002",
            consecutivocum="1",
            producto="LOSARTAN POTASICO 100 MG TABLETAS",
            principioactivo="LOSARTAN POTASICO",
            cantidad="100",
            unidadmedida="mg",
            registrosanitario="INVIMA 2020M-0054321",
            estadocum="Activo",
            atc="C09CA01",
        ),
        _cum_row(
            expediente="20002001",
            consecutivocum="1",
            producto="METFORMINA 850 MG TABLETAS",
            principioactivo="METFORMINA CLORHIDRATO",
            cantidad="850",
            unidadmedida="mg",
            registrosanitario="INVIMA 2018M-0008888",
            estadocum="Activo",
            atc="A10BA02",
        ),
        _cum_row(
            expediente="20003001",
            consecutivocum="1",
            producto="ATORVASTATINA 20 MG TABLETAS",
            principioactivo="ATORVASTATINA CALCICA",
            cantidad="20",
            unidadmedida="mg",
            registrosanitario="INVIMA 2021M-0077777",
            estadocum="Activo",
            atc="C10AA05",
        ),
        _cum_row(
            expediente="20004001",
            consecutivocum="1",
            producto="LOSARTAN + HIDROCLOROTIAZIDA 50/12.5 MG",
            principioactivo="LOSARTAN POTASICO",
            cantidad="50",
            unidadmedida="mg",
            registrosanitario="INVIMA 2022M-0099999",
            estadocum="Activo",
            atc="C09DA01",
        ),
        _cum_row(
            expediente="20004001",
            consecutivocum="1",
            producto="LOSARTAN + HIDROCLOROTIAZIDA 50/12.5 MG",
            principioactivo="HIDROCLOROTIAZIDA",
            cantidad="12.5",
            unidadmedida="mg",
            registrosanitario="INVIMA 2022M-0099999",
            estadocum="Activo",
            atc="C09DA01",
        ),
        _cum_row(
            expediente="20005001",
            consecutivocum="1",
            producto="COZAAR 50 MG TABLETAS",
            principioactivo="LOSARTAN POTASICO",
            cantidad="50",
            unidadmedida="mg",
            registrosanitario="INVIMA 2017M-0011111",
            estadocum="Activo",
            atc="C09CA01",
        ),
    ]
    load_cum_rows(conn, fixtures)
    try:
        yield conn
    finally:
        conn.close()


def test_parse_strength_cases() -> None:
    assert parse_strength("50 mg") == (50.0, "mg")
    assert parse_strength("500 mg/5 mL") == (500.0, "mg")
    assert parse_strength("0,5 mg") == (0.5, "mg")
    assert parse_strength("1 g") == (1000.0, "mg")
    assert parse_strength("850MG") == (850.0, "mg")
    assert parse_strength("25 µg") == (25.0, "mcg")
    assert parse_strength("25 microgramos") == (25.0, "mcg")
    assert parse_strength("25 mcg") == (25.0, "mcg")
    assert parse_strength(None) is None
    assert parse_strength("sin concentracion") is None
    assert same_strength(parse_strength("1 g"), (1000.0, "mg")) is True
    assert same_strength((50.0, "mg"), (100.0, "mg")) is False
    assert same_strength(None, (50.0, "mg")) is False


def test_ingredient_key_examples() -> None:
    assert (
        ingredient_key("ATORVASTATINA CALCICA EQUIVALENTE A ATORVASTATINA BASE")
        == "atorvastatina"
    )
    assert (
        ingredient_key(
            "WARFARINA SODICA CLATRATE 5.45 EQUIVALENTES A WARFARINA SODICA"
        )
        == "warfarina"
    )
    assert ingredient_key("Losartán Potásico") == "losartan"
    assert ingredient_key("AMOXICILINA TRIHIDRATO") == "amoxicilina"
    assert (
        ingredient_key("LOSARTAN POTASICO + HIDROCLOROTIAZIDA")
        == "losartan + hidroclorotiazida"
    )
    assert ingredient_key(None) == ""
    assert ingredient_key("") == ""


def test_registro_exact_match(cum_db: sqlite3.Connection) -> None:
    box = _make_box(registro_sanitario="INVIMA 2019M-0012345-R1")
    match = match_box_to_cum(cum_db, box)
    assert match is not None
    assert match.method == "registro"
    assert match.score == 100.0
    assert match.estadocum == "Activo"
    assert match.expediente == "20001001"
    assert match.consecutivocum == "1"
    assert match.strength == (50.0, "mg")


def test_registro_match_without_renewal_suffix(
    cum_db: sqlite3.Connection,
) -> None:
    box = _make_box(registro_sanitario="INVIMA 2019M-0012345")
    match = match_box_to_cum(cum_db, box)
    assert match is not None
    assert match.method == "registro"
    assert match.score == 100.0
    assert match.estadocum == "Activo"
    assert match.registrosanitario == "INVIMA 2019M-0012345-R1"


def test_fuzzy_match_accepted_same_strength(
    cum_db: sqlite3.Connection,
) -> None:
    box = _make_box(
        brand_name="Metformina",
        active_ingredient="Metformina clorhidrato",
        strength="850MG",
        registro_sanitario=None,
    )
    match = match_box_to_cum(cum_db, box)
    assert match is not None
    assert match.method == "fuzzy"
    assert match.score >= 88.0
    assert match.expediente == "20002001"
    assert match.strength == (850.0, "mg")


def test_fuzzy_match_rejected_different_strength(
    cum_db: sqlite3.Connection,
) -> None:
    box = _make_box(
        brand_name="Metformina",
        active_ingredient="Metformina clorhidrato",
        strength="500 mg",
        registro_sanitario=None,
    )
    match = match_box_to_cum(cum_db, box)
    assert match is None


def test_fuzzy_match_tie_break_prefers_brand_then_activo(
    tmp_path: Path,
) -> None:
    conn = connect(tmp_path / "tie.db")
    load_cum_rows(
        conn,
        [
            _cum_row(
                expediente="40001001",
                consecutivocum="1",
                producto="COZAAR 50 MG TABLETAS",
                principioactivo="LOSARTAN POTASICO",
                cantidad="50",
                unidadmedida="mg",
                registrosanitario="INVIMA 2017M-0011111",
                estadocum="Activo",
                atc="C09CA01",
            ),
            _cum_row(
                expediente="40001002",
                consecutivocum="1",
                producto="LOSARTAN 50 MG TABLETAS",
                principioactivo="LOSARTAN POTASICO",
                cantidad="50",
                unidadmedida="mg",
                registrosanitario="INVIMA 2018M-0011112",
                estadocum="Inactivo",
                atc="C09CA01",
            ),
            _cum_row(
                expediente="40001003",
                consecutivocum="1",
                producto="LOSARTAN 50 MG TABLETAS",
                principioactivo="LOSARTAN POTASICO",
                cantidad="50",
                unidadmedida="mg",
                registrosanitario="INVIMA 2019M-0011113",
                estadocum="Activo",
                atc="C09CA01",
            ),
        ],
    )
    try:
        box = _make_box(
            brand_name="Losartán",
            active_ingredient="Losartán",
            strength="50 mg",
            registro_sanitario=None,
        )
        match = match_box_to_cum(conn, box)
        assert match is not None
        assert match.method == "fuzzy"
        assert match.expediente == "40001003"
        assert match.estadocum == "Activo"
    finally:
        conn.close()


def test_unknown_product_not_verified(cum_db: sqlite3.Connection) -> None:
    box = _make_box(
        brand_name="Inventadina",
        active_ingredient="Inventadina",
        strength="10 mg",
        registro_sanitario=None,
    )
    result = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[],
        boxes=[box],
        unusable_images=[],
    )
    rec = reconcile(cum_db, result)
    assert len(rec.all_boxes) == 1
    assert rec.all_boxes[0].cum is None
    assert rec.all_boxes[0].flags == ["NOT_VERIFIED", "EXTRA_BOX"]


def test_line_with_no_box_missing_box(cum_db: sqlite3.Connection) -> None:
    line = _make_line(
        name_as_written="ATORVASTATINA",
        strength="20 mg",
    )
    result = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[line],
        boxes=[],
        unusable_images=[],
    )
    rec = reconcile(cum_db, result)
    assert len(rec.lines) == 1
    assert rec.lines[0].box is None
    assert rec.lines[0].flags == ["MISSING_BOX"]


def test_box_with_no_line_extra_box(cum_db: sqlite3.Connection) -> None:
    box = _make_box(
        brand_name="Atorvastatina",
        active_ingredient="Atorvastatina cálcica",
        strength="20 mg",
        registro_sanitario="INVIMA 2021M-0077777",
    )
    result = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[],
        boxes=[box],
        unusable_images=[],
    )
    rec = reconcile(cum_db, result)
    assert len(rec.extra_boxes) == 1
    assert rec.extra_boxes[0].cum is not None
    assert rec.extra_boxes[0].flags == ["EXTRA_BOX"]


def test_strength_mismatch(cum_db: sqlite3.Connection) -> None:
    line = _make_line(name_as_written="LOSARTÁN POTÁSICO", strength="50 mg")
    box = _make_box(
        brand_name="Losartán",
        active_ingredient="Losartán potásico",
        strength="100 mg",
        registro_sanitario="INVIMA 2020M-0054321",
    )
    result = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[line],
        boxes=[box],
        unusable_images=[],
    )
    rec = reconcile(cum_db, result)
    assert rec.lines[0].box is box
    assert rec.lines[0].flags == ["STRENGTH_MISMATCH"]


def test_unreadable_frequency_needs_review(cum_db: sqlite3.Connection) -> None:
    line = _make_line(
        name_as_written="LOSARTÁN POTÁSICO",
        strength="50 mg",
        frequency_fv=_fv(None, confidence="low", unreadable=True),
    )
    box = _make_box(registro_sanitario="INVIMA 2019M-0012345-R1")
    result = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[line],
        boxes=[box],
        unusable_images=[],
    )
    rec = reconcile(cum_db, result)
    assert rec.lines[0].box is box
    assert rec.lines[0].flags == ["NEEDS_REVIEW"]


def test_clean_line_and_box_no_flags(cum_db: sqlite3.Connection) -> None:
    line = _make_line(
        name_as_written="LOSARTÁN POTÁSICO",
        active_ingredient=None,
        strength="50 mg",
        frequency="cada 24 horas",
    )
    box = _make_box(registro_sanitario="INVIMA 2019M-0012345-R1")
    result = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[line],
        boxes=[box],
        unusable_images=[],
    )
    rec = reconcile(cum_db, result)
    assert rec.lines[0].box is box
    assert rec.lines[0].cum is not None
    assert rec.lines[0].flags == []
    assert rec.all_boxes[0].flags == []
    assert rec.extra_boxes == []


def test_combo_box_not_paired_to_plain_line(
    cum_db: sqlite3.Connection,
) -> None:
    line = _make_line(name_as_written="LOSARTÁN POTÁSICO", strength="50 mg")
    combo_box = _make_box(
        brand_name="Losartán + Hidroclorotiazida",
        active_ingredient="Losartán + Hidroclorotiazida",
        strength="50 mg/12.5 mg",
        registro_sanitario="INVIMA 2022M-0099999",
    )
    result = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[line],
        boxes=[combo_box],
        unusable_images=[],
    )
    rec = reconcile(cum_db, result)
    assert rec.lines[0].box is None
    assert rec.lines[0].flags == ["MISSING_BOX"]
    assert len(rec.extra_boxes) == 1
    assert rec.extra_boxes[0].box is combo_box
    assert rec.extra_boxes[0].flags == ["EXTRA_BOX"]


def test_line_ibuprofeno_resolves_to_single_not_combo(tmp_path: Path) -> None:
    conn = connect(tmp_path / "ibu.db")
    load_cum_rows(
        conn,
        [
            _cum_row(
                expediente="30001001",
                consecutivocum="1",
                producto="IBUPROFENO + CAFEINA 400/65 MG",
                principioactivo="IBUPROFENO",
                cantidad="400",
                unidadmedida="mg",
                registrosanitario="INVIMA 2020M-0030001",
                estadocum="Activo",
                atc="M01AE51",
            ),
            _cum_row(
                expediente="30001001",
                consecutivocum="1",
                producto="IBUPROFENO + CAFEINA 400/65 MG",
                principioactivo="CAFEINA ANHIDRA",
                cantidad="65",
                unidadmedida="mg",
                registrosanitario="INVIMA 2020M-0030001",
                estadocum="Activo",
                atc="M01AE51",
            ),
            _cum_row(
                expediente="30001002",
                consecutivocum="1",
                producto="IBUPROFENO 400 MG TABLETAS",
                principioactivo="IBUPROFENO",
                cantidad="400",
                unidadmedida="mg",
                registrosanitario="INVIMA 2020M-0030002",
                estadocum="Activo",
                atc="M01AE01",
            ),
        ],
    )
    try:
        line = _make_line(name_as_written="IBUPROFENO", strength="400 mg")
        result = ExtractionResult(
            prescription_image_index=0,
            prescription_lines=[line],
            boxes=[],
            unusable_images=[],
        )
        rec = reconcile(conn, result)
        assert rec.lines[0].ingredient_norm == "ibuprofeno"
    finally:
        conn.close()


def test_atorvastatina_line_pairs_with_equivalente_cum_box(
    tmp_path: Path,
) -> None:
    conn = connect(tmp_path / "atorva.db")
    load_cum_rows(
        conn,
        [
            _cum_row(
                expediente="30002001",
                consecutivocum="1",
                producto="ATORVASTATINA 20 MG TABLETAS",
                principioactivo=(
                    "ATORVASTATINA CALCICA EQUIVALENTE A ATORVASTATINA BASE"
                ),
                cantidad="20",
                unidadmedida="mg",
                registrosanitario="INVIMA 2021M-0088888",
                estadocum="Activo",
                atc="C10AA05",
            ),
        ],
    )
    try:
        line = _make_line(name_as_written="ATORVASTATINA", strength="20 mg")
        box = _make_box(
            brand_name="Atorvastatina",
            active_ingredient="Atorvastatina cálcica",
            strength="20 mg",
            registro_sanitario="INVIMA 2021M-0088888",
        )
        result = ExtractionResult(
            prescription_image_index=0,
            prescription_lines=[line],
            boxes=[box],
            unusable_images=[],
        )
        rec = reconcile(conn, result)
        assert rec.lines[0].box is box
        assert rec.lines[0].cum is not None
        assert "MISSING_BOX" not in rec.lines[0].flags
        assert rec.lines[0].flags == []
        assert rec.lines[0].ingredient_norm == "atorvastatina"
    finally:
        conn.close()


def test_brand_name_line_resolves_to_active_ingredient(tmp_path: Path) -> None:
    conn = connect(tmp_path / "brand.db")
    load_cum_rows(
        conn,
        [
            _cum_row(
                expediente="30003001",
                consecutivocum="1",
                producto="LIPITOR 20 MG",
                principioactivo="ATORVASTATINA CALCICA",
                cantidad="20",
                unidadmedida="mg",
                registrosanitario="INVIMA 2020M-0066666",
                estadocum="Activo",
                atc="C10AA05",
            ),
        ],
    )
    try:
        line = _make_line(
            name_as_written="LIPITOR",
            active_ingredient=None,
            strength="20 mg",
        )
        result = ExtractionResult(
            prescription_image_index=0,
            prescription_lines=[line],
            boxes=[],
            unusable_images=[],
        )
        rec = reconcile(conn, result)
        assert rec.lines[0].ingredient_norm == "atorvastatina"
    finally:
        conn.close()


@pytest.mark.parametrize(
    ("cum_text", "expected"),
    [
        ("IBUPROFENO ( SE AJUSTA DE ACUERDO A POTENCIA)", "ibuprofeno"),
        ("OMEPRAZOL 8.5% MICROGRANULOS EQUIVALENTES A OMEPRAZOL BASE", "omeprazol"),
        ("LOSARTAN POTASICO", "losartan"),
    ],
)
def test_ingredient_key_drops_cum_notes_and_form_words(cum_text, expected):
    assert ingredient_key(cum_text) == expected


def test_brand_lookup_with_many_combo_rows_uses_bounded_queries(
    tmp_path: Path,
) -> None:
    """A line with no active ingredient falls back to its name; when that name matches
    many combination products, the combo check must not run one query per candidate row
    (that made POST /confirmar hang for over a minute on the real INVIMA table)."""
    rows = []
    for i in range(120):
        for principio in ("ZZMIXINA", "CAFEINA"):
            rows.append(
                _cum_row(
                    expediente=f"4{i:07d}",
                    consecutivocum="1",
                    producto=f"ZZMIX FORTE {i}",
                    principioactivo=principio,
                    estadocum="Activo",
                )
            )
    conn = connect(tmp_path / "combo.db")
    load_cum_rows(conn, rows)
    try:
        line = _make_line(name_as_written="ZZMIX", active_ingredient=None)
        result = ExtractionResult(
            prescription_image_index=0,
            prescription_lines=[line],
            boxes=[],
            unusable_images=[],
        )
        statements: list[str] = []
        conn.set_trace_callback(statements.append)
        rec = reconcile(conn, result)
        conn.set_trace_callback(None)
        assert rec.lines[0].ingredient_norm == "zzmix"  # every candidate is a combo
        cum_queries = [s for s in statements if "FROM cum" in s]
        assert len(cum_queries) <= 5, f"{len(cum_queries)} CUM queries for one line"
    finally:
        conn.close()


def test_load_cum_rows_indexes_presentation_lookup(tmp_path: Path) -> None:
    conn = connect(tmp_path / "idx.db")
    load_cum_rows(conn, [_cum_row(expediente="1", consecutivocum="1")])
    try:
        plan = " ".join(
            str(tuple(r))
            for r in conn.execute(
                "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM cum "
                "WHERE expediente = ? AND consecutivocum = ?",
                ("1", "1"),
            )
        )
        assert "USING" in plan and "INDEX" in plan, plan
    finally:
        conn.close()


def test_line_without_ingredient_uses_name_without_form_words(
    cum_db: sqlite3.Connection,
) -> None:
    """Gemini sometimes returns active_ingredient = null; the written name
    "ibuprofeno 400 mg tableta" must still pair with the ibuprofeno box."""
    line = _make_line(
        name_as_written="ibuprofeno 400 mg tableta",
        active_ingredient=None,
        strength="400 mg",
    )
    box = _make_box(
        brand_name="Motrin",
        active_ingredient="Ibuprofeno",
        strength="400 mg",
        registro_sanitario="",
    )
    result = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[line],
        boxes=[box],
        unusable_images=[],
    )
    rec = reconcile(cum_db, result)
    assert rec.lines[0].ingredient_norm == "ibuprofeno"
    assert rec.lines[0].box is box
    assert "MISSING_BOX" not in rec.lines[0].flags


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("warfarina 5 mg tableta", "warfarina"),
        ("omeprazol 20 mg cápsula", "omeprazol"),
        ("LIPITOR", "lipitor"),
        ("losartán + hidroclorotiazida 50/12.5 mg tabletas", "losartan + hidroclorotiazida"),
    ],
)
def test_name_key_drops_form_words(name: str, expected: str) -> None:
    assert name_key(name) == expected


# --- Combination products (valsartán + indapamida, losartán + HCTZ, ...) -----------------

_COMBOS = [
    # expediente, producto, registro, [(principio, cantidad)], estado
    ("40001001", "CARDIK - IN 160/2.5", "INVIMA 2023M-0018125-R1",
     [("VALSARTAN", "160"), ("INDAPAMIDA", "2.5")], "Activo"),
    ("40001002", "CARDIK 160", "INVIMA 2023M-0018120-R1", [("VALSARTAN", "160")], "Activo"),
    ("40001003", "LOSARTAN + HIDROCLOROTIAZIDA 50/12.5 MG", "INVIMA 2021M-0011111",
     [("LOSARTAN POTASICO", "50"), ("HIDROCLOROTIAZIDA", "12.5")], "Activo"),
    ("40001004", "VALSARTAN HIDROCLOROTIAZIDA 160/12.5", "INVIMA 2021M-0022222",
     [("VALSARTAN", "160"), ("HIDROCLOROTIAZIDA", "12.5")], "Activo"),
    ("40001005", "AMLODIPINO VALSARTAN 5/160", "INVIMA 2021M-0033333",
     [("AMLODIPINO BESILATO", "5"), ("VALSARTAN", "160")], "Activo"),
    ("40001006", "LOSARTAN 50 MG", "INVIMA 2021M-0044444", [("LOSARTAN POTASICO", "50")], "Activo"),
]


@pytest.fixture()
def combo_db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "combo.db")
    rows = []
    for expediente, producto, registro, parts, estado in _COMBOS:
        for principio, cantidad in parts:
            rows.append(
                _cum_row(
                    expediente=expediente,
                    consecutivocum="1",
                    producto=producto,
                    principioactivo=principio,
                    cantidad=cantidad,
                    unidadmedida="mg",
                    registrosanitario=registro,
                    estadocum=estado,
                )
            )
    load_cum_rows(conn, rows)
    yield conn
    conn.close()


def _combo_result(line: PrescriptionLine, boxes: list[BoxReading]) -> ExtractionResult:
    return ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[line],
        boxes=boxes,
        unusable_images=[],
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Valsartán + Indapamida", "valsartan + indapamida"),
        ("valsartán, indapamida", "valsartan + indapamida"),
        ("Losartán/Hidroclorotiazida", "losartan + hidroclorotiazida"),
        ("valsartán e indapamida", "valsartan + indapamida"),
        ("amlodipino y valsartán", "amlodipino + valsartan"),
        ("valsartan + indapamida tableta recubierta", "valsartan + indapamida"),
        ("Losartán potásico", "losartan"),
    ],
)
def test_reading_ingredient_key_splits_combinations(text: str, expected: str) -> None:
    assert reading_ingredient_key(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("160 mg + 2,5 mg", [(160.0, "mg"), (2.5, "mg")]),
        ("160/2.5 mg", [(160.0, "mg"), (2.5, "mg")]),
        ("50 mg/12.5 mg", [(50.0, "mg"), (12.5, "mg")]),
        ("100 mg/5 ml", [(100.0, "mg")]),
        ("500 mg", [(500.0, "mg")]),
        (None, []),
    ],
)
def test_parse_strengths_reads_every_amount(text, expected) -> None:
    assert parse_strengths(text) == expected


@pytest.mark.parametrize(
    ("brand", "active", "strength", "expected_producto"),
    [
        ("Cardik-IN", "Valsartán + Indapamida", "160 mg / 2.5 mg", "CARDIK - IN 160/2.5"),
        ("Cardik-IN", "Valsartan Indapamida", "160/2,5 mg", "CARDIK - IN 160/2.5"),
        ("Genérico", "Losartán, Hidroclorotiazida", "50/12.5 mg",
         "LOSARTAN + HIDROCLOROTIAZIDA 50/12.5 MG"),
        ("Genérico", "Valsartán + Hidroclorotiazida", "160 mg + 12.5 mg",
         "VALSARTAN HIDROCLOROTIAZIDA 160/12.5"),
        ("Genérico", "Amlodipino/Valsartán", "5 mg/160 mg", "AMLODIPINO VALSARTAN 5/160"),
    ],
)
def test_combo_box_matches_whole_presentation(
    combo_db: sqlite3.Connection, brand, active, strength, expected_producto
) -> None:
    box = _make_box(
        brand_name=brand, active_ingredient=active, strength=strength, registro_sanitario=None
    )
    cum = match_box_to_cum(combo_db, box)
    assert cum is not None
    assert cum.producto == expected_producto
    assert len(cum.strengths) == 2


def test_combo_box_never_matches_single_ingredient_product(
    combo_db: sqlite3.Connection,
) -> None:
    # The old fuzzy path paired this box with "CARDIK 160" (valsartán alone).
    box = _make_box(
        brand_name="CARDIK - IN 160/2.5",
        active_ingredient="Valsartán + Indapamida",
        strength="160 mg / 1.5 mg",
        registro_sanitario=None,
    )
    assert match_box_to_cum(combo_db, box) is None


def test_combo_line_with_box_is_verified_and_unflagged(combo_db: sqlite3.Connection) -> None:
    line = _make_line(
        name_as_written="valsartan + indapamida tableta recubierta",
        active_ingredient=None,
        strength="160 mg + 2.5 mg",
        frequency="1 al día",
    )
    box = _make_box(
        brand_name="Cardik-IN",
        active_ingredient="valsartán + indapamida",
        strength="160/2.5 mg",
        registro_sanitario=None,
    )
    rec = reconcile(combo_db, _combo_result(line, [box]))
    assert rec.lines[0].cum is not None
    assert rec.lines[0].flags == []
    assert rec.lines[0].ingredient_norm == "valsartan + indapamida"


def test_combo_line_naming_one_amount_is_not_a_mismatch(combo_db: sqlite3.Connection) -> None:
    line = _make_line(
        name_as_written="Losartán/Hidroclorotiazida",
        active_ingredient="losartán potásico, hidroclorotiazida",
        strength="50 mg",
    )
    box = _make_box(
        brand_name="Genérico",
        active_ingredient="Losartán + Hidroclorotiazida",
        strength=None,
        registro_sanitario="INVIMA 2021M-0011111",
    )
    rec = reconcile(combo_db, _combo_result(line, [box]))
    assert rec.lines[0].cum is not None
    assert "STRENGTH_MISMATCH" not in rec.lines[0].flags


def test_combo_line_strength_mismatch_compares_every_amount(
    combo_db: sqlite3.Connection,
) -> None:
    line = _make_line(
        name_as_written="valsartán + hidroclorotiazida",
        active_ingredient="valsartán + hidroclorotiazida",
        strength="160 mg + 25 mg",
    )
    box = _make_box(
        brand_name="Genérico",
        active_ingredient="Valsartán + Hidroclorotiazida",
        strength="160/12.5 mg",
        registro_sanitario=None,
    )
    rec = reconcile(combo_db, _combo_result(line, [box]))
    assert "STRENGTH_MISMATCH" in rec.lines[0].flags


def test_combo_line_without_box_is_missing_box_only(combo_db: sqlite3.Connection) -> None:
    line = _make_line(
        name_as_written="valsartan + indapamida tableta recubierta",
        active_ingredient="valsartán, indapamida",
        strength="160 mg + 2.5 mg",
    )
    rec = reconcile(combo_db, _combo_result(line, []))
    assert rec.lines[0].flags == ["MISSING_BOX"]
    assert rec.lines[0].ingredient_norm == "valsartan + indapamida"
