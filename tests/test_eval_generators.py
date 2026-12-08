from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from app.schemas import PrescriptionLine
from eval import degrade, make_prescriptions, make_split


def test_render_printed_and_handwritten_to_tmp(tmp_path: Path) -> None:
    images_dir = tmp_path / "images"
    truth_dir = tmp_path / "truth"

    printed_case = next(c for c in make_prescriptions.CASES if c["style"] == "printed")
    hand_case = next(c for c in make_prescriptions.CASES if c["style"] == "handwritten")

    expected_line_fields = set(PrescriptionLine.model_fields.keys())

    for case, expected_kind in (
        (printed_case, "rx_printed"),
        (hand_case, "rx_handwritten"),
    ):
        img_path, truth_path = make_prescriptions.render_case(
            case,
            images_dir=images_dir,
            truth_dir=truth_dir,
        )
        assert img_path.exists()
        assert truth_path.exists()

        with Image.open(img_path) as im:
            assert im.size == (
                make_prescriptions.CANVAS_WIDTH,
                make_prescriptions.CANVAS_HEIGHT,
            )

        truth = json.loads(truth_path.read_text(encoding="utf-8"))
        assert truth["image"] == f"{case['id']}.jpg"
        assert truth["kind"] == expected_kind
        assert truth["tier"] == "good"
        assert truth["prescription_image_index"] == 0
        assert len(truth["prescription_lines"]) == len(case["lines"])

        for line in truth["prescription_lines"]:
            assert set(line.keys()) == expected_line_fields


def test_cases_constraints() -> None:
    cases = make_prescriptions.CASES
    assert len(cases) == 14
    printed = [c for c in cases if c["style"] == "printed"]
    hand = [c for c in cases if c["style"] == "handwritten"]
    assert len(printed) == 6
    assert len(hand) == 8
    assert sum(1 for c in hand if c.get("difficulty") == "hard") == 2

    active_ing_count = sum(
        1
        for c in cases
        for line in c["lines"]
        if line["active_ingredient"] is not None
    )
    assert active_ing_count == 3


def test_degrade_creates_blur_and_truth(tmp_path: Path) -> None:
    images_dir = tmp_path / "images"
    truth_dir = tmp_path / "truth"

    case = make_prescriptions.CASES[0]
    img_path, _ = make_prescriptions.render_case(
        case,
        images_dir=images_dir,
        truth_dir=truth_dir,
    )

    # Also add an unusable image to verify it gets degraded too
    unusable_img = images_dir / "unusable_01.jpg"
    Image.new("RGB", (400, 300), (120, 140, 160)).save(unusable_img, format="JPEG")
    (truth_dir / "unusable_01.json").write_text(
        json.dumps(
            {
                "image": "unusable_01.jpg",
                "kind": "unusable",
                "tier": "good",
                "difficulty": "normal",
                "prescription_image_index": None,
                "prescription_lines": [],
                "boxes": [],
                "unusable_images": [{"image_index": 0, "reason": "not a prescription"}],
                "expected_cum_expediente": None,
                "notes": "synthetic unusable",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    created, skipped = degrade.degrade_all(images_dir=images_dir, truth_dir=truth_dir)
    assert len(created) == 2
    assert skipped == []

    stem = img_path.stem
    blur_img = images_dir / f"{stem}_blur.jpg"
    blur_truth_path = truth_dir / f"{stem}_blur.json"
    assert blur_img.exists()
    assert blur_truth_path.exists()
    assert (images_dir / "unusable_01_blur.jpg").exists()
    assert (truth_dir / "unusable_01_blur.json").exists()

    blur_truth = json.loads(blur_truth_path.read_text(encoding="utf-8"))
    assert blur_truth["tier"] == "blurred"
    assert blur_truth["image"] == f"{stem}_blur.jpg"
    assert blur_truth["source_image"] == f"{stem}.jpg"
    assert "degraded:" in blur_truth["notes"]

    # Second run without --force skips existing _blur files
    created_again, skipped_again = degrade.degrade_all(
        images_dir=images_dir, truth_dir=truth_dir, force=False
    )
    assert created_again == []
    assert set(skipped_again) == {stem, "unusable_01"}


def test_split_is_stable_and_groups_blur_with_source(tmp_path: Path) -> None:
    truth_dir = tmp_path / "truth"
    truth_dir.mkdir(parents=True)
    split_path = tmp_path / "split.json"

    stems = [
        ("rx_print_01", "rx_printed"),
        ("rx_print_02", "rx_printed"),
        ("rx_print_03", "rx_printed"),
        ("rx_hand_01", "rx_handwritten"),
        ("rx_hand_02", "rx_handwritten"),
        ("box_01", "box_clean"),
    ]
    for stem, kind in stems:
        (truth_dir / f"{stem}.json").write_text(
            json.dumps({"image": f"{stem}.jpg", "kind": kind, "tier": "good"}),
            encoding="utf-8",
        )
        (truth_dir / f"{stem}_blur.json").write_text(
            json.dumps(
                {
                    "image": f"{stem}_blur.jpg",
                    "source_image": f"{stem}.jpg",
                    "kind": kind,
                    "tier": "blurred",
                }
            ),
            encoding="utf-8",
        )

    split1, _ = make_split.write_split(truth_dir=truth_dir, output_path=split_path)
    split2, _ = make_split.build_split(truth_dir=truth_dir)
    assert split1 == split2
    assert json.loads(split_path.read_text(encoding="utf-8")) == split1

    dev_set = set(split1["dev"])
    test_set = set(split1["test"])
    assert dev_set.isdisjoint(test_set)

    # Every source and its _blur must land in the same set
    for stem, _ in stems:
        src_in_dev = f"{stem}.jpg" in dev_set
        blur_in_dev = f"{stem}_blur.jpg" in dev_set
        assert src_in_dev == blur_in_dev

    # Adding a new file must not change any existing assignment
    (truth_dir / "rx_print_99.json").write_text(
        json.dumps({"image": "rx_print_99.jpg", "kind": "rx_printed", "tier": "good"}),
        encoding="utf-8",
    )
    split3, _ = make_split.build_split(truth_dir=truth_dir)
    for img in split1["dev"]:
        assert img in split3["dev"]
    for img in split1["test"]:
        assert img in split3["test"]


# --- synthetic Colombian boxes (eval/make_boxes.py) ---------------------------------

_CUM_COLUMNS = (
    "expediente, consecutivocum, producto, titular, registrosanitario, estadocum, "
    "principioactivo, concentracion, cantidad, unidadmedida, formafarmaceutica, "
    "descripcioncomercial, viaadministracion"
)

_CUM_ROWS = [
    ("1001", "1", "LOSAFARM 50 MG TABLETAS", "LABORATORIOS EJEMPLO S.A.", "INVIMA 2020M-000001-R1",
     "Activo", "LOSARTAN POTASICO", "A", "50", "mg", "TABLETA",
     "CAJA POR 30 TABLETAS EN BLISTER", "ORAL"),
    ("1002", "1", "METFORMAX TABLETAS 850 MG", "FARMA PRUEBA LTDA", "INVIMA 2021M-000002-R1",
     "Activo", "METFORMINA CLORHIDRATO", "A", "850", "mg.", "TABLETA RECUBIERTA",
     "CAJA X 60 TABLETAS EN BLISTER", "ORAL"),
    # not qualifying: inactive
    ("1003", "1", "ATORVAINACTIVO 20 MG", "LAB INACTIVO", "INVIMA 2019M-000003-R1",
     "Inactivo", "ATORVASTATINA", "A", "20", "mg", "TABLETA",
     "CAJA X 30 TABLETAS", "ORAL"),
]


def _make_cum_db(path: Path) -> Path:
    import sqlite3

    conn = sqlite3.connect(path)
    conn.execute(
        f"CREATE TABLE cum ({', '.join(c.strip() + ' TEXT' for c in _CUM_COLUMNS.split(','))})"
    )
    conn.executemany(
        f"INSERT INTO cum ({_CUM_COLUMNS}) VALUES ({', '.join('?' * 13)})", _CUM_ROWS
    )
    conn.commit()
    conn.close()
    return path


def _run_boxes(tmp_path: Path, name: str) -> dict:
    from eval import make_boxes

    root = tmp_path / name
    return make_boxes.generate(
        db_path=_make_cum_db(tmp_path / f"{name}.db"),
        out_dir=root / "images",
        truth_dir=root / "truth",
        split_path=root / "synth_boxes.json",
        ingredients=("LOSARTAN", "METFORMINA", "ATORVASTATINA"),
    ), root


def test_make_boxes_renders_images_and_truth(tmp_path: Path) -> None:
    result, root = _run_boxes(tmp_path, "run")
    assert [r["expediente"] for r in result["rows"]] == ["1001", "1002"]
    assert result["skipped"] == ["ATORVASTATINA"]

    for i, row in enumerate(result["rows"], start=1):
        stem = f"syn_box_{i:02d}"
        for suffix in ("", "_blur"):
            assert (root / "images" / f"{stem}{suffix}.jpg").exists()
            assert (root / "truth" / f"{stem}{suffix}.json").exists()
        with Image.open(root / "images" / f"{stem}.jpg") as img:
            assert img.size == (1400, 900)

        truth = json.loads((root / "truth" / f"{stem}.json").read_text(encoding="utf-8"))
        box = truth["boxes"][0]
        assert truth["synthetic"] is True
        assert truth["kind"] == "box_clean"
        assert truth["tier"] == "good"
        assert box["registro_sanitario"] == row["registrosanitario"]
        assert box["lab"] == row["titular"]
        assert truth["expected_cum_expediente"] == row["expediente"]
        assert truth["notes"] == f"Synthetic box rendered from INVIMA CUM row {row['expediente']}-1"

        blur = json.loads((root / "truth" / f"{stem}_blur.json").read_text(encoding="utf-8"))
        assert blur["tier"] == "blurred"
        assert blur["synthetic"] is True
        assert blur["boxes"] == truth["boxes"]

    first = json.loads((root / "truth" / "syn_box_01.json").read_text(encoding="utf-8"))["boxes"][0]
    assert first["brand_name"] == "LOSAFARM"
    assert first["strength"] == "50 mg"
    assert first["units_per_box"] == "30 tabletas"
    second = json.loads((root / "truth" / "syn_box_02.json").read_text(encoding="utf-8"))["boxes"][0]
    assert second["strength"] == "850 mg"
    assert second["units_per_box"] == "60 tabletas"

    split = json.loads((root / "synth_boxes.json").read_text(encoding="utf-8"))
    assert "synthetic" in split["_note"].lower()
    assert split["test"] == [
        "syn_box_01.jpg", "syn_box_01_blur.jpg", "syn_box_02.jpg", "syn_box_02_blur.jpg",
    ]


def test_make_boxes_is_deterministic(tmp_path: Path) -> None:
    _, a = _run_boxes(tmp_path, "a")
    _, b = _run_boxes(tmp_path, "b")
    for name in ("syn_box_01.jpg", "syn_box_02_blur.jpg"):
        assert (a / "images" / name).read_bytes() == (b / "images" / name).read_bytes()
    assert (a / "truth" / "syn_box_01.json").read_bytes() == (b / "truth" / "syn_box_01.json").read_bytes()


def test_eval_parser_split_file_and_core_are_exclusive() -> None:
    import pytest

    from eval import eval as eval_mod

    parser = eval_mod.build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["--core", "--split-file", "eval/synth_boxes.json", "--model", "m"])
    args = parser.parse_args(["--split-file", "eval/synth_boxes.json", "--model", "m"])
    assert args.split_file == Path("eval/synth_boxes.json")
    assert args.report_path is None
