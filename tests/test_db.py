from __future__ import annotations

from app.db import connect, normalize, search_cum
from scripts.load_data import load_cum_rows, load_ddinter_rows


def test_normalize_examples() -> None:
    assert normalize("Losartán Potásico 50 mg") == "losartan 50"
    assert normalize("METFORMINA CLORHIDRATO") == "metformina"
    assert normalize("Ácido Acetilsalicílico") == "acido acetilsalicilico"


def test_normalize_edge_cases() -> None:
    assert normalize("") == ""
    assert normalize(None) == ""
    assert normalize("  Amlodipino   Besilato, 5 mg  ") == "amlodipino 5"
    assert normalize("Trimebutina Maleato (200 mg)") == "trimebutina 200"


def test_search_cum_activo_first() -> None:
    conn = connect(":memory:")
    try:
        fake_rows = [
            {
                "producto": "LOSARTAN MK 50 MG",
                "principioactivo": "LOSARTAN POTASICO",
                "cantidad": "50",
                "unidadmedida": "mg",
                "registrosanitario": "INVIMA 2015M-0001111",
                "estadocum": "Inactivo",
                "atc": "C09CA01",
            },
            {
                "producto": "COZAAR 50 MG TABLETAS",
                "principioactivo": "LOSARTÁN POTÁSICO",
                "cantidad": "50",
                "unidadmedida": "mg",
                "registrosanitario": "invima 2020M-0002222",
                "estadocum": "Activo",
                "atc": "C09CA01",
            },
            {
                "producto": "GLUCOPHAGE 850 MG",
                "principioactivo": "METFORMINA CLORHIDRATO",
                "cantidad": "850",
                "unidadmedida": "mg",
                "registrosanitario": "INVIMA 2019M-0003333",
                "estadocum": "Activo",
                "atc": "A10BA02",
            },
        ]
        inserted = load_cum_rows(conn, fake_rows)
        assert inserted == 3

        results = search_cum(conn, "losartan")
        assert len(results) == 2
        assert results[0]["estadocum"] == "Activo"
        assert results[0]["producto"] == "COZAAR 50 MG TABLETAS"
        assert results[0]["registro_norm"] == "INVIMA2020M-0002222"
        assert results[1]["estadocum"] == "Inactivo"
        assert results[1]["producto"] == "LOSARTAN MK 50 MG"
    finally:
        conn.close()


def test_load_ddinter_deduplicates_unordered_pairs() -> None:
    conn = connect(":memory:")
    try:
        fake_rows = [
            {
                "DDInterID_A": "DDInter100",
                "Drug_A": "Warfarin",
                "DDInterID_B": "DDInter200",
                "Drug_B": "Ibuprofen",
                "Level": "Major",
            },
            {
                "DDInterID_A": "DDInter200",
                "Drug_A": "Ibuprofen",
                "DDInterID_B": "DDInter100",
                "Drug_B": "Warfarin",
                "Level": "Major",
            },
        ]
        pair_count, drug_count = load_ddinter_rows(conn, fake_rows)
        assert pair_count == 1
        assert drug_count == 2

        row = conn.execute("SELECT * FROM ddinter").fetchone()
        assert row["id_a"] == "DDInter100"
        assert row["id_b"] == "DDInter200"
        assert row["drug_a_norm"] == "warfarin"
        assert row["drug_b_norm"] == "ibuprofen"
    finally:
        conn.close()
