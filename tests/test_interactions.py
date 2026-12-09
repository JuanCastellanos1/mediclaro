import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from app.interactions import (
    Medicine,
    explanation_is_grounded,
    find_interactions,
    medicines_from,
    resolve_ddinter,
)
from app.match import BoxResult, CumMatch, LineResult, Reconciliation
from app.schemas import BoxReading, FieldValue, PrescriptionLine


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory = sqlite3.Row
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
                ('DDInter900', 'Ibuprofen', 'ibuprofen'),
                ('DDInter1095', 'Losartan', 'losartan'),
                ('DDInter1164', 'Metformin', 'metformin'),
                ('DDInter14', 'Acetaminophen', 'acetaminophen');
            INSERT INTO ddinter VALUES
                ('DDInter1951', 'Warfarin', 'DDInter900', 'Ibuprofen', 'Major',
                 'warfarin', 'ibuprofen'),
                ('DDInter1095', 'Losartan', 'DDInter1164', 'Metformin', 'Unknown',
                 'losartan', 'metformin');
            """
        )
        yield conn


@pytest.mark.parametrize(
    ("ingredient", "expected"),
    [
        ("IBUPROFENO", [("DDInter900", "Ibuprofen")]),
        ("Ibuprofeno 400 mg", [("DDInter900", "Ibuprofen")]),
        ("LOSARTAN POTASICO", [("DDInter1095", "Losartan")]),
        ("acetaminofén", [("DDInter14", "Acetaminophen")]),
        ("WARFARIN", [("DDInter1951", "Warfarin")]),
        ("xyzzol", []),
        (None, []),
        (
            "Ibuprofeno + acetaminofén + paracetamol",
            [("DDInter900", "Ibuprofen"), ("DDInter14", "Acetaminophen")],
        ),
    ],
)
def test_resolve_ddinter(conn, ingredient, expected):
    assert resolve_ddinter(conn, ingredient) == expected


def test_medicines_from_uses_cum_ingredient_and_includes_only_extra_boxes():
    blank = FieldValue(value=None, confidence="high", unreadable=False)
    brand = FieldValue(value="Nombre en la fórmula", confidence="high", unreadable=False)
    active = FieldValue(value="Ibuprofeno", confidence="high", unreadable=False)
    line = PrescriptionLine(
        line_no=1,
        name_as_written=brand,
        active_ingredient=blank,
        strength=blank,
        form=blank,
        dose=blank,
        frequency=blank,
        duration=blank,
        instructions=blank,
    )
    paired_box = BoxReading(
        image_index=1,
        brand_name=brand,
        active_ingredient=blank,
        strength=blank,
        form=blank,
        units_per_box=blank,
        registro_sanitario=blank,
        lab=blank,
    )
    extra_box = paired_box.model_copy(
        update={"image_index": 2, "brand_name": blank, "active_ingredient": active}
    )
    cum = CumMatch(
        expediente="1",
        consecutivocum="1",
        producto="Marca",
        principioactivo="WARFARINA",
        strength=None,
        registrosanitario="Registro",
        estadocum="Activo",
        atc="",
        method="registro",
        score=100.0,
    )
    extra = BoxResult(extra_box, None, ["EXTRA_BOX"])
    reconciliation = Reconciliation(
        lines=[LineResult(line, paired_box, cum, [], "warfarina")],
        extra_boxes=[extra],
        all_boxes=[BoxResult(paired_box, cum, []), extra],
    )

    assert medicines_from(reconciliation) == [
        Medicine("Nombre en la fórmula", 1, "WARFARINA"),
        Medicine("Ibuprofeno", None, "ibuprofeno"),
    ]


def test_medicines_from_line_without_ingredient_or_cum_uses_reconciled_key():
    """active_ingredient = null and no CUM match: "warfarina 5 mg tableta" must reach
    DDInter as "warfarina", or the SEVERE warfarina + ibuprofeno alert is lost."""
    blank = FieldValue(value=None, confidence="high", unreadable=False)
    name = FieldValue(value="warfarina 5 mg tableta", confidence="high", unreadable=False)
    line = PrescriptionLine(
        line_no=1,
        name_as_written=name,
        active_ingredient=blank,
        strength=blank,
        form=blank,
        dose=blank,
        frequency=blank,
        duration=blank,
        instructions=blank,
    )
    reconciliation = Reconciliation(
        lines=[LineResult(line, None, None, ["MISSING_BOX"], "warfarina")],
        extra_boxes=[],
        all_boxes=[],
    )

    assert medicines_from(reconciliation) == [
        Medicine("warfarina 5 mg tableta", 1, "warfarina"),
    ]


def test_major_alert_preserves_medicine_order(conn):
    ibuprofen = Medicine("Ibuprofeno", 1, "ibuprofeno")
    warfarin = Medicine("Warfarina", 2, "warfarina")
    report = find_interactions(conn, [ibuprofen, warfarin])

    (alert,) = report.alerts
    assert (alert.a, alert.b) == (ibuprofen, warfarin)
    assert (alert.drug_a, alert.drug_b) == ("Ibuprofen", "Warfarin")
    assert alert.level == "Major"
    assert alert.level_es == "GRAVE"
    assert alert.text_es.startswith("DDInter clasifica esta combinación como GRAVE")
    assert report.unclassified == []
    assert report.checked_pairs == 1


def test_unknown_level_is_unclassified(conn):
    metformin = Medicine("Metformina", 1, "metformina")
    losartan = Medicine("Losartán", 2, "losartán")
    report = find_interactions(conn, [metformin, losartan])

    assert report.alerts == []
    (interaction,) = report.unclassified
    assert (interaction.level, interaction.level_es, interaction.text_es) == ("Unknown", None, None)
    assert explanation_is_grounded("Metformin y LOSARTAN.", report)


def test_line_and_box_of_same_drug_are_deduplicated(conn):
    box = Medicine("Ibuprofeno caja", None, "ibuprofeno 400 mg")
    line = Medicine("Ibuprofeno fórmula", 1, "ibuprofeno")
    report = find_interactions(conn, [box, line])

    assert report.alerts == []
    assert report.unclassified == []
    assert report.checked_pairs == 0

    warfarin = Medicine("Warfarina", 2, "warfarina")
    report = find_interactions(conn, [box, line, warfarin])

    (alert,) = report.alerts
    assert alert.a == line
    assert report.checked_pairs == 1


def test_combo_keeps_most_severe_hit_and_reports_missing_identity(conn):
    combo_a = Medicine("Combinación A", 1, "losartán + ibuprofeno")
    combo_b = Medicine("Combinación B", 2, "metformina + warfarina")
    acetaminophen = Medicine("Acetaminofén", 3, "acetaminofén")
    missing = Medicine("Desconocido", 4, "xyzzol")
    report = find_interactions(conn, [combo_a, combo_b, acetaminophen, missing])

    (alert,) = report.alerts
    assert (alert.drug_a, alert.drug_b, alert.level) == ("Ibuprofen", "Warfarin", "Major")
    assert report.unclassified == []
    assert report.not_found == [missing]
    assert report.checked_pairs == 3


def test_explanation_is_grounded_in_reported_drug_names(conn):
    warfarin = Medicine("Warfarina", 1, "warfarina")
    ibuprofen = Medicine("Ibuprofeno", 2, "ibuprofeno")
    report = find_interactions(conn, [warfarin, ibuprofen])

    assert explanation_is_grounded("WARFARIN e ibuprofen.", report)
    assert not explanation_is_grounded("Warfarin, ibuprofen y Metformin.", report)
    assert explanation_is_grounded("Warfarin e ibuprofen. Texto: xMetforminx.", report)


def test_explanation_is_grounded_catches_spanish_names_and_accents(conn):
    warfarin = Medicine("Warfarina", 1, "warfarina")
    ibuprofen = Medicine("Ibuprofeno", 2, "ibuprofeno")
    report = find_interactions(conn, [warfarin, ibuprofen])

    assert explanation_is_grounded(
        "Tomar warfarina con ibuprofeno aumenta el riesgo de sangrado.",
        report,
    )
    assert not explanation_is_grounded(
        "Tomar warfarina con Metformina puede causar problemas.",
        report,
    )
    assert not explanation_is_grounded(
        "Evite combinarlo con Losartán sin consultar.",
        report,
    )
    assert not explanation_is_grounded(
        "También interactúa con ácido acetilsalicílico.",
        report,
    )
    assert explanation_is_grounded(
        "Warfarina e ibuprofeno. Texto inventado: xMetforminax.",
        report,
    )


@pytest.mark.skipif(not Path("data/mediclaro.db").exists(), reason="DDInter database unavailable")
def test_extraction_spec_pairs_in_real_db():
    uri = Path("data/mediclaro.db").resolve().as_uri()
    with closing(sqlite3.connect(f"{uri}?mode=ro&immutable=1", uri=True)) as conn:
        for a, b, expected in [
            ("warfarina", "ibuprofeno", "Major"),
            ("enalapril", "espironolactona", "Major"),
            ("sertralina", "tramadol", "Major"),
            ("simvastatina", "claritromicina", "Major"),
            ("metformina", "losartán", "Unknown"),
        ]:
            report = find_interactions(conn, [Medicine(a, 1, a), Medicine(b, 2, b)])
            expected_alerts = [] if expected == "Unknown" else [expected]
            expected_unclassified = [expected] if expected == "Unknown" else []
            assert [alert.level for alert in report.alerts] == expected_alerts, (a, b)
            assert [item.level for item in report.unclassified] == expected_unclassified, (a, b)


def test_combo_line_reaches_ddinter_component_by_component(conn):
    """A combination read as "losartán, ibuprofeno" (comma, no CUM match) is checked per
    component: the reconciled key splits it, the raw text would not."""
    blank = FieldValue(value=None, confidence="high", unreadable=False)
    line = PrescriptionLine(
        line_no=1,
        name_as_written=FieldValue(value="combo", confidence="high", unreadable=False),
        active_ingredient=FieldValue(
            value="warfarina, losartán", confidence="high", unreadable=False
        ),
        strength=blank,
        form=blank,
        dose=blank,
        frequency=blank,
        duration=blank,
        instructions=blank,
    )
    reconciliation = Reconciliation(
        lines=[LineResult(line, None, None, ["MISSING_BOX"], "warfarina + losartan")],
        extra_boxes=[],
        all_boxes=[],
    )
    (medicine,) = medicines_from(reconciliation)
    assert medicine.ingredient == "warfarina + losartan"
    assert resolve_ddinter(conn, medicine.ingredient) == [
        ("DDInter1951", "Warfarin"),
        ("DDInter1095", "Losartan"),
    ]

    report = find_interactions(conn, [medicine, Medicine("Ibuprofeno", 2, "ibuprofeno")])
    assert [alert.level for alert in report.alerts] == ["Major"]


def test_indapamida_has_a_ddinter_alias():
    from app.interactions import load_aliases

    assert load_aliases()["indapamida"] == "Indapamide"
