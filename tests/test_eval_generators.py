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
