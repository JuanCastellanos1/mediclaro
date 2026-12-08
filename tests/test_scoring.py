from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from google.genai import errors

import app.extract as extract_mod
from app.extract import ExtractionError, ImageInput, extract
from app.schemas import BoxReading, ExtractionResult, FieldValue, PrescriptionLine, UnusableImage
from eval.eval import make_cache_key
from eval.scoring import (
    aggregate,
    field_ok,
    freq_ok,
    name_ok,
    norm_text,
    score_image,
    strength_ok,
)


def _fv(
    value: str | None = None,
    confidence: str = "high",
    unreadable: bool = False,
) -> FieldValue:
    return FieldValue(value=value, confidence=confidence, unreadable=unreadable)


def test_norm_text_spacing_decimals_and_accents() -> None:
    assert norm_text("500mg") == "500 mg"
    assert norm_text("500 mg") == "500 mg"
    assert norm_text("500mg") == norm_text("500 mg")

    assert norm_text("12,5") == "12.5"
    assert norm_text("12.5") == "12.5"
    assert norm_text("12,5mg") == norm_text("12.5 mg")

    assert norm_text("Acetaminofén") == "acetaminofen"
    assert norm_text("Losartán potásico 50 mg") == "losartan potasico 50 mg"
    assert norm_text("Dexcel-Pharma Ltd.") == "dexcel pharma ltd"
    assert norm_text(None) == ""


def test_name_ok_accents_and_salts() -> None:
    assert name_ok("acetaminofen", "Acetaminofén") is True
    assert name_ok("Losartán potásico", "losartan") is True
    assert name_ok("metformina", "losartan") is False
    assert name_ok(None, "losartan") is False


def test_strength_ok_combos_and_mismatch() -> None:
    assert strength_ok("50 mg/12,5 mg", "50 mg/12.5 mg") is True
    assert strength_ok("50mg + 12,5mg", "50 mg/12.5 mg") is True
    assert strength_ok("1 g", "1000 mg") is True
    assert strength_ok("50 mg", "100 mg") is False
    assert strength_ok("50 mg", "50 mg/12.5 mg") is False


def test_freq_ok_equivalents_and_prn() -> None:
    assert freq_ok("c/8h", "cada 8 horas") is True
    assert freq_ok("1-0-1", "dos veces al día") is True
    assert freq_ok("cada 8 horas", "cada 12 horas") is False
    assert freq_ok("si hay dolor", "PRN") is True
    assert freq_ok("si hay dolor", "cada 8 horas") is False


def test_field_ok_dispatch() -> None:
    assert field_ok("name_as_written", "acetaminofen", "Acetaminofén") is True
    assert field_ok("strength", "50 mg/12,5 mg", "50 mg/12.5 mg") is True
    assert field_ok("frequency", "c/8h", "cada 8 horas") is True
    assert field_ok("dose", "1 tableta", "1 tableta") is True
    assert field_ok("dose", "2 tabletas", "1 tableta") is False
    assert field_ok("lab", "Dexcel-Pharma Ltd.", "Dexcel Pharma") is True


def test_score_image_mixed_outcomes_missed_line_and_extra_box() -> None:
    truth: dict[str, Any] = {
        "image": "rx_hand_test.jpg",
        "kind": "rx_handwritten",
        "tier": "normal",
        "difficulty": "hard",
        "prescription_image_index": 0,
        "prescription_lines": [
            {
                "line_no": 1,
                "name_as_written": "losartán",
                "active_ingredient": None,
                "strength": "50 mg",
                "form": None,
                "dose": None,
                "frequency": "cada 12 horas",
                "duration": None,
                "instructions": None,
            },
            {
                "line_no": 2,
                "name_as_written": "metformina",
                "active_ingredient": None,
                "strength": "850 mg",
                "form": None,
                "dose": None,
                "frequency": "1-0-1",
                "duration": None,
                "instructions": None,
            },
        ],
        "boxes": [],
        "unusable_images": [],
    }

    pred = ExtractionResult(
        prescription_image_index=0,
        prescription_lines=[
            PrescriptionLine(
                line_no=1,
                name_as_written=_fv("losartan", "high", False),  # correct
                active_ingredient=_fv(None, "high", False),
                strength=_fv("100 mg", "high", False),  # silent_wrong + unsafe
                form=_fv(None, "high", False),
                dose=_fv(None, "high", False),
                frequency=_fv(None, "low", True),  # flagged_wrong (unreadable)
                duration=_fv(None, "high", False),
                instructions=_fv(None, "high", False),
            )
        ],
        boxes=[
            BoxReading(
                image_index=0,
                brand_name=_fv("GhostMed", "high", False),  # extra + unsafe
                active_ingredient=_fv("Ghostina", "high", False),
                strength=_fv("10 mg", "high", False),
                form=_fv("tableta", "high", False),
                units_per_box=_fv("30", "high", False),
                registro_sanitario=_fv(None, "high", False),
                lab=_fv("LabX", "high", False),
            )
        ],
        unusable_images=[],
    )

    scored = score_image(truth, pred)

    assert scored["failed"] is False
    assert scored["counts"]["correct"] == 1
    assert scored["counts"]["silent_wrong"] == 1
    assert scored["counts"]["flagged_wrong"] == 1
    assert scored["counts"]["missed_items"] == 1
    assert scored["counts"]["extra_items"] == 1
    assert scored["counts"]["extra_unsafe_items"] == 1
    # 1 unsafe high-conf strength + 1 unsafe high-conf hallucinated box = 2
    assert scored["counts"]["unsafe_silent_errors"] == 2

    by_field = {
        (f["item_index"], f["field"]): f for f in scored["fields"]
    }
    assert by_field[(1, "name_as_written")]["outcome"] == "correct"
    assert by_field[(1, "strength")]["outcome"] == "silent_wrong"
    assert by_field[(1, "strength")]["unsafe"] is True
    assert by_field[(1, "frequency")]["outcome"] == "flagged_wrong"
    assert by_field[(1, "frequency")]["unsafe"] is False
    assert by_field[(2, "name_as_written")]["outcome"] == "missed"

    # Metrics include missed line in denominators
    assert scored["metrics"]["name_correct"] == 1
    assert scored["metrics"]["name_total"] == 2
    assert scored["metrics"]["strength_correct"] == 0
    assert scored["metrics"]["strength_total"] == 2
    assert scored["metrics"]["freq_correct"] == 0
    assert scored["metrics"]["freq_total"] == 2


def test_score_image_unusable() -> None:
    truth = {
        "image": "unusable_01.jpg",
        "kind": "unusable",
        "tier": "good",
        "boxes": [],
        "prescription_lines": [],
        "prescription_image_index": None,
        "unusable_images": [{"image_index": 0, "reason": "not a medicine"}],
    }

    good_pred = ExtractionResult(
        prescription_image_index=None,
        prescription_lines=[],
        boxes=[],
        unusable_images=[UnusableImage(image_index=0, reason="receipt")],
    )
    res_ok = score_image(truth, good_pred)
    assert res_ok["is_unusable"] is True
    assert res_ok["unusable_detected"] is True
    assert res_ok["counts"]["extra_items"] == 0

    bad_pred = ExtractionResult(
        prescription_image_index=None,
        prescription_lines=[],
        boxes=[
            BoxReading(
                image_index=0,
                brand_name=_fv("FakeBox", "high", False),
                active_ingredient=_fv(None, "high", False),
                strength=_fv(None, "high", False),
                form=_fv(None, "high", False),
                units_per_box=_fv(None, "high", False),
                registro_sanitario=_fv(None, "high", False),
                lab=_fv(None, "high", False),
            )
        ],
        unusable_images=[UnusableImage(image_index=0, reason="blurry")],
    )
    res_bad = score_image(truth, bad_pred)
    assert res_bad["unusable_detected"] is False
    assert res_bad["counts"]["extra_items"] == 1
    assert res_bad["counts"]["unsafe_silent_errors"] == 1


def test_aggregate_counts_and_groupings() -> None:
    rx_row = score_image(
        {
            "image": "rx_1.jpg",
            "kind": "rx_printed",
            "tier": "good",
            "prescription_lines": [
                {
                    "line_no": 1,
                    "name_as_written": "losartán",
                    "active_ingredient": None,
                    "strength": "50 mg",
                    "form": None,
                    "dose": "1 tableta",
                    "frequency": "cada 12 horas",
                    "duration": None,
                    "instructions": None,
                }
            ],
            "boxes": [],
            "unusable_images": [],
        },
        ExtractionResult(
            prescription_image_index=0,
            prescription_lines=[
                PrescriptionLine(
                    line_no=1,
                    name_as_written=_fv("losartan"),
                    active_ingredient=_fv(None),
                    strength=_fv("50 mg"),
                    form=_fv(None),
                    dose=_fv("1 tableta"),
                    frequency=_fv("c/12h"),
                    duration=_fv(None),
                    instructions=_fv(None),
                )
            ],
            boxes=[],
            unusable_images=[],
        ),
    )
    rx_row.update({"set": "test", "latency_s": 1.0, "requests": 1, "cum_matched": 0, "cum_total": 0})

    unusable_row = score_image(
        {
            "image": "unusable_01.jpg",
            "kind": "unusable",
            "tier": "good",
            "boxes": [],
            "prescription_lines": [],
            "unusable_images": [{"image_index": 0, "reason": "not a medicine"}],
        },
        ExtractionResult(
            prescription_image_index=None,
            prescription_lines=[],
            boxes=[],
            unusable_images=[UnusableImage(image_index=0, reason="not medicine")],
        ),
    )
    unusable_row.update({"set": "test", "latency_s": 3.0, "requests": 0, "cum_matched": 0, "cum_total": 0})

    failed_row = score_image(
        {
            "image": "box_02_blur.jpg",
            "kind": "box_clean",
            "tier": "blurred",
            "boxes": [],
            "prescription_lines": [],
            "unusable_images": [],
        },
        None,
        error="rate_limited",
    )
    failed_row.update({"set": "dev", "latency_s": 2.0, "requests": 4, "cum_matched": 0, "cum_total": 0})

    agg = aggregate([rx_row, unusable_row, failed_row])

    overall = agg["overall"]
    assert overall["n_images"] == 3
    assert overall["failures"] == 1
    assert overall["name_correct"] == 1
    assert overall["name_total"] == 1
    assert overall["name_acc"] == 1.0
    assert overall["strength_acc"] == 1.0
    assert overall["freq_acc"] == 1.0
    assert overall["dose_acc"] == 1.0
    assert overall["unusable_detected"] == 1
    assert overall["unusable_total"] == 1
    assert overall["unusable_rate"] == 1.0
    assert overall["requests"] == 5
    assert overall["mean_latency_s"] == pytest.approx(2.0)
    assert overall["p90_latency_s"] == pytest.approx(3.0)

    assert agg["by_set"]["test"]["n_images"] == 2
    assert agg["by_set"]["dev"]["failures"] == 1
    assert agg["by_tier"]["good"]["n_images"] == 2
    assert agg["by_kind"]["rx_printed"]["name_acc"] == 1.0


def test_cache_key_changes_when_image_bytes_change() -> None:
    k1 = make_cache_key(b"image-bytes-one")
    k2 = make_cache_key(b"image-bytes-two")
    k1_repeat = make_cache_key(b"image-bytes-one")

    assert len(k1) == 24
    assert k1 == k1_repeat
    assert k1 != k2


def test_extract_fallback_models_empty_only_tries_given_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(extract_mod, "DEFAULT_MODEL", "gemini-3.8-flash")
    called: list[str] = []

    def _fail_503(*, model: str, contents: Any, config: Any) -> Any:
        called.append(model)
        raise errors.ServerError(
            503, {"error": {"code": 503, "message": "HTTP 503", "status": "UNAVAILABLE"}}
        )

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=_fail_503))

    with pytest.raises(ExtractionError) as exc_info:
        extract(
            [ImageInput(data=b"\xff\xd8\xff", mime_type="image/jpeg")],
            client=fake_client,
            model="gemini-3.5-flash-lite",
            sleep=lambda _: None,
            fallback_models=[],
        )

    assert exc_info.value.reason == "api_error_503"
    assert called == ["gemini-3.5-flash-lite"] * 2  # one retry on 503, then give up


# ---- schedule-level metric ----


def _sched_line(
    name: str = "Losartán",
    frequency: str | None = "1 vez al día",
    instructions: str | None = None,
    freq_conf: str = "high",
    freq_unreadable: bool = False,
    line_no: int = 1,
) -> PrescriptionLine:
    return PrescriptionLine(
        line_no=line_no,
        name_as_written=_fv(name),
        active_ingredient=_fv(None),
        strength=_fv("50 mg"),
        form=_fv(None),
        dose=_fv("1 tableta"),
        frequency=_fv(None if freq_unreadable else frequency, freq_conf, freq_unreadable),
        duration=_fv(None),
        instructions=_fv(instructions),
    )


def _sched_truth(frequency: str, name: str = "Losartán") -> dict[str, Any]:
    return {
        "image": "x.jpg",
        "kind": "rx_printed",
        "tier": "good",
        "prescription_lines": [
            {
                "line_no": 1,
                "name_as_written": name,
                "strength": "50 mg",
                "dose": "1 tableta",
                "frequency": frequency,
            }
        ],
        "boxes": [],
    }


def _sched_pred(*lines: PrescriptionLine) -> ExtractionResult:
    return ExtractionResult(
        prescription_image_index=0,
        prescription_lines=list(lines),
        boxes=[],
        unusable_images=[],
    )


def test_schedule_qualifier_in_instructions_ok_vs_legacy_dangerous() -> None:
    truth = _sched_truth("1 vez al día en la noche")
    pred = _sched_pred(_sched_line(frequency="1 vez al día", instructions="en la noche"))

    row = score_image(truth, pred)
    assert row["counts"]["sched_ok"] == 1
    assert row["counts"]["sched_dangerous"] == 0
    assert row["schedule_details"][0]["outcome"] == "schedule_ok"

    legacy = score_image(truth, pred, schedule_use_instructions=False)
    assert legacy["counts"]["sched_ok"] == 0
    assert legacy["counts"]["sched_dangerous"] == 1
    assert legacy["schedule_details"][0]["outcome"] == "schedule_dangerous"


def test_schedule_unreadable_frequency_is_flagged() -> None:
    truth = _sched_truth("cada 8 horas")
    pred = _sched_pred(_sched_line(freq_unreadable=True, freq_conf="low"))
    row = score_image(truth, pred)
    assert row["counts"]["sched_flagged"] == 1
    assert row["counts"]["sched_dangerous"] == 0
    assert row["schedule_details"][0]["outcome"] == "schedule_flagged"


def test_schedule_missing_line_is_dangerous() -> None:
    truth = _sched_truth("cada 8 horas")
    row = score_image(truth, _sched_pred())
    assert row["counts"]["sched_lines"] == 1
    assert row["counts"]["sched_dangerous"] == 1
    assert row["schedule_details"][0]["missing"] is True


def test_schedule_prn_predicted_as_scheduled_is_dangerous() -> None:
    truth = _sched_truth("cada 8 horas si hay dolor")
    pred = _sched_pred(_sched_line(frequency="cada 8 horas"))
    row = score_image(truth, pred)
    assert row["counts"]["sched_dangerous"] == 1
    d = row["schedule_details"][0]
    assert d["truth_prn"] is True
    assert d["pred_prn"] is False


def test_schedule_summary_rate() -> None:
    truth = _sched_truth("1 vez al día")
    ok_row = score_image(truth, _sched_pred(_sched_line()))
    bad_row = score_image(truth, _sched_pred())
    summary = aggregate([ok_row, bad_row])["overall"]
    assert summary["sched_lines"] == 2
    assert summary["sched_ok"] == 1
    assert summary["sched_ok_rate"] == 0.5
    assert summary["sched_dangerous"] == 1


def test_units_and_registro_ignore_labels_but_not_digits():
    from eval.scoring import field_ok

    assert field_ok("units_per_box", "Caja x 15", "15 tabletas")
    assert not field_ok("units_per_box", "Caja x 30", "15 tabletas")
    assert field_ok("registro_sanitario", "2009M-012779-R1", "INVIMA 2009M-012779-R1")
    assert field_ok("registro_sanitario", "Reg. San. INVIMA 2023M-0000961-R3", "INVIMA 2023M-0000961-R3")
    assert not field_ok("registro_sanitario", "2008M-012779-R1", "INVIMA 2009M-012779-R1")
    assert not field_ok("registro_sanitario", "INVIMA", "INVIMA 2009M-012779-R1")
