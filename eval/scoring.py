from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from typing import Any

from rapidfuzz import fuzz

from app.match import (
    LineResult,
    Reconciliation,
    ingredient_key,
    parse_strength,
    same_strength,
)
from app.review import review_items
from app.schedule import build_schedule, parse_frequency
from app.schemas import BoxReading, ExtractionResult, FieldValue, PrescriptionLine

RX_FIELDS: tuple[str, ...] = (
    "name_as_written",
    "active_ingredient",
    "strength",
    "form",
    "dose",
    "frequency",
    "duration",
    "instructions",
)

BOX_FIELDS: tuple[str, ...] = (
    "brand_name",
    "active_ingredient",
    "strength",
    "form",
    "units_per_box",
    "registro_sanitario",
    "lab",
)

SAFETY_FIELDS: frozenset[str] = frozenset(
    {
        "name_as_written",
        "brand_name",
        "active_ingredient",
        "strength",
        "dose",
        "frequency",
    }
)

_NAME_FIELDS: frozenset[str] = frozenset(
    {"name_as_written", "brand_name", "active_ingredient"}
)

_FUZZY_TEXT_FIELDS: frozenset[str] = frozenset(
    {"lab", "brand", "brand_name", "form", "instructions", "units_per_box"}
)

_DECIMAL_COMMA_RE = re.compile(r"(?<=\d),(?=\d)")
_DIGIT_LETTER_RE = re.compile(r"(?<=\d)(?=[^\W\d_])")
_LETTER_DIGIT_RE = re.compile(r"(?<=[^\W\d_])(?=\d)")
_STRENGTH_SPLIT_RE = re.compile(r"[/+]")


_INT_RE = re.compile(r"\d+")
_REGISTRO_PREFIX_RE = re.compile(
    r"^(?:(?:reg(?:istro)?|san(?:itario)?|r|s|invima|no|n)\s+)+"
)


def _first_int(s: str) -> int | None:
    m = _INT_RE.search(s)
    return int(m.group()) if m else None


def _registro_core(s: str) -> str:
    return _REGISTRO_PREFIX_RE.sub("", norm_text(s)).replace(" ", "")


def norm_text(s: str | None) -> str:
    """Normalize text for eval scoring without removing salt words or 'mg'."""
    if not s:
        return ""
    decomposed = unicodedata.normalize("NFKD", s.lower())
    without_accents = "".join(
        ch for ch in decomposed if not unicodedata.combining(ch)
    )
    text = _DECIMAL_COMMA_RE.sub(".", without_accents)

    chars: list[str] = []
    n = len(text)
    for idx, ch in enumerate(text):
        if ch.isalnum() or ch.isspace():
            chars.append(ch)
        elif (
            ch == "."
            and idx > 0
            and idx + 1 < n
            and text[idx - 1].isdigit()
            and text[idx + 1].isdigit()
        ):
            chars.append(".")
        else:
            chars.append(" ")
    cleaned = "".join(chars)
    cleaned = _DIGIT_LETTER_RE.sub(" ", cleaned)
    cleaned = _LETTER_DIGIT_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())


def name_ok(pred: str | None, truth: str | None) -> bool:
    """Return True if two medicine/ingredient names match via fuzzy token-set or ingredient_key."""
    if pred is None or truth is None:
        return False
    np = norm_text(pred)
    nt = norm_text(truth)
    if not np or not nt:
        return False
    if fuzz.token_set_ratio(np, nt) >= 90:
        return True
    kp = ingredient_key(pred)
    kt = ingredient_key(truth)
    return bool(kp and kt and kp == kt)


def strength_ok(pred: str | None, truth: str | None) -> bool:
    """Return True if every strength component (split on '/' and '+') matches."""
    if pred is None or truth is None:
        return False
    np = norm_text(pred)
    nt = norm_text(truth)
    if not np or not nt:
        return False

    pred_parts = [p.strip() for p in _STRENGTH_SPLIT_RE.split(pred) if p.strip()]
    truth_parts = [p.strip() for p in _STRENGTH_SPLIT_RE.split(truth) if p.strip()]
    pred_parsed = [parse_strength(p) for p in pred_parts]
    truth_parsed = [parse_strength(p) for p in truth_parts]

    if (
        pred_parsed
        and truth_parsed
        and all(p is not None for p in pred_parsed)
        and all(t is not None for t in truth_parsed)
    ):
        if len(pred_parsed) != len(truth_parsed):
            return False
        return all(same_strength(a, b) for a, b in zip(pred_parsed, truth_parsed))

    return np == nt


def freq_ok(pred: str | None, truth: str | None) -> bool:
    """Return True if parsed schedule times match, both are PRN, or normalized text matches."""
    if pred is None or truth is None:
        return False
    np = norm_text(pred)
    nt = norm_text(truth)
    if not np or not nt:
        return False

    pp = parse_frequency(pred)
    pt = parse_frequency(truth)
    if pp.prn and pt.prn:
        return True
    if pp.times and pt.times:
        return pp.times == pt.times
    return np == nt


def field_ok(field: str, pred: str | None, truth: str | None) -> bool:
    """Dispatch field comparison by field name."""
    if pred is None or truth is None:
        return False
    if field in _NAME_FIELDS:
        return name_ok(pred, truth)
    if field == "strength":
        return strength_ok(pred, truth)
    if field == "frequency":
        return freq_ok(pred, truth)

    if field == "units_per_box":
        # "Caja x 15" and "15 tabletas" state the same count.
        cp, ct = _first_int(pred), _first_int(truth)
        if cp is not None and ct is not None:
            return cp == ct
    if field == "registro_sanitario":
        # The "INVIMA" / "Reg. San." prefix is a label, not part of the number;
        # every remaining character must still match exactly.
        return bool(_registro_core(pred)) and _registro_core(pred) == _registro_core(truth)

    np = norm_text(pred)
    nt = norm_text(truth)
    if not np or not nt:
        return False
    if field in _FUZZY_TEXT_FIELDS:
        return np == nt or fuzz.token_set_ratio(np, nt) >= 90
    return np == nt


def _is_high_conf_present(fv: FieldValue | None) -> bool:
    if fv is None:
        return False
    return bool(
        fv.value is not None
        and fv.value.strip()
        and not fv.unreadable
        and fv.confidence == "high"
    )


def _align_rx_lines(
    truth_lines: list[dict[str, Any]],
    pred_lines: list[PrescriptionLine],
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    candidates: list[tuple[tuple[float, float, float], int, int]] = []
    for t_idx, t_line in enumerate(truth_lines):
        t_name = t_line.get("name_as_written")
        t_strength = t_line.get("strength")
        t_line_no = t_line.get("line_no")
        for p_idx, p_line in enumerate(pred_lines):
            p_name = p_line.name_as_written.value
            if t_name and p_name and name_ok(p_name, t_name):
                sim = float(fuzz.token_set_ratio(norm_text(p_name), norm_text(t_name)))
                str_bonus = (
                    1.0
                    if t_strength
                    and p_line.strength.value
                    and strength_ok(p_line.strength.value, t_strength)
                    else 0.0
                )
                no_bonus = 1.0 if p_line.line_no == t_line_no else 0.0
                candidates.append(((sim, str_bonus, no_bonus), t_idx, p_idx))

    candidates.sort(key=lambda item: item[0], reverse=True)
    matched_t: set[int] = set()
    matched_p: set[int] = set()
    pairs: list[tuple[int, int]] = []

    for _, t_idx, p_idx in candidates:
        if t_idx in matched_t or p_idx in matched_p:
            continue
        matched_t.add(t_idx)
        matched_p.add(p_idx)
        pairs.append((t_idx, p_idx))

    # Fallback by line_no for remaining unmatched lines.
    for t_idx, t_line in enumerate(truth_lines):
        if t_idx in matched_t:
            continue
        t_line_no = t_line.get("line_no")
        if t_line_no is None:
            continue
        for p_idx, p_line in enumerate(pred_lines):
            if p_idx in matched_p:
                continue
            if p_line.line_no == t_line_no:
                matched_t.add(t_idx)
                matched_p.add(p_idx)
                pairs.append((t_idx, p_idx))
                break

    pairs.sort(key=lambda pair: pair[0])
    missed = [idx for idx in range(len(truth_lines)) if idx not in matched_t]
    extra = [idx for idx in range(len(pred_lines)) if idx not in matched_p]
    return pairs, missed, extra


def _box_match_score(
    t_box: dict[str, Any], p_box: BoxReading
) -> tuple[float, float] | None:
    t_brand = t_box.get("brand_name")
    t_ing = t_box.get("active_ingredient")
    p_brand = p_box.brand_name.value
    p_ing = p_box.active_ingredient.value

    scores: list[float] = []
    if t_brand:
        if p_brand and name_ok(p_brand, t_brand):
            scores.append(
                float(fuzz.token_set_ratio(norm_text(p_brand), norm_text(t_brand)))
            )
        if t_ing and p_ing and name_ok(p_ing, t_ing):
            scores.append(
                float(fuzz.token_set_ratio(norm_text(p_ing), norm_text(t_ing)))
            )
    elif t_ing:
        if p_ing and name_ok(p_ing, t_ing):
            scores.append(
                float(fuzz.token_set_ratio(norm_text(p_ing), norm_text(t_ing)))
            )
        if p_brand and name_ok(p_brand, t_ing):
            scores.append(
                float(fuzz.token_set_ratio(norm_text(p_brand), norm_text(t_ing)))
            )

    if not scores:
        return None

    t_strength = t_box.get("strength")
    str_bonus = (
        1.0
        if t_strength
        and p_box.strength.value
        and strength_ok(p_box.strength.value, t_strength)
        else 0.0
    )
    return (max(scores), str_bonus)


def _align_boxes(
    truth_boxes: list[dict[str, Any]],
    pred_boxes: list[BoxReading],
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    candidates: list[tuple[tuple[float, float], int, int]] = []
    for t_idx, t_box in enumerate(truth_boxes):
        for p_idx, p_box in enumerate(pred_boxes):
            score = _box_match_score(t_box, p_box)
            if score is not None:
                candidates.append((score, t_idx, p_idx))

    candidates.sort(key=lambda item: item[0], reverse=True)
    matched_t: set[int] = set()
    matched_p: set[int] = set()
    pairs: list[tuple[int, int]] = []

    for _, t_idx, p_idx in candidates:
        if t_idx in matched_t or p_idx in matched_p:
            continue
        matched_t.add(t_idx)
        matched_p.add(p_idx)
        pairs.append((t_idx, p_idx))

    pairs.sort(key=lambda pair: pair[0])
    missed = [idx for idx in range(len(truth_boxes)) if idx not in matched_t]
    extra = [idx for idx in range(len(pred_boxes)) if idx not in matched_p]
    return pairs, missed, extra


def _score_field(
    *,
    item_type: str,
    item_index: int,
    field: str,
    truth_val: str,
    pred_field: FieldValue,
) -> dict[str, Any]:
    pred_val = pred_field.value
    conf = pred_field.confidence
    unreadable = pred_field.unreadable

    if (
        pred_val is not None
        and pred_val.strip()
        and not unreadable
        and field_ok(field, pred_val, truth_val)
    ):
        outcome = "correct"
    elif unreadable or conf == "low" or pred_val is None or not pred_val.strip():
        outcome = "flagged_wrong"
    else:
        outcome = "silent_wrong"

    unsafe = (
        outcome == "silent_wrong"
        and conf == "high"
        and field in SAFETY_FIELDS
    )

    return {
        "item_type": item_type,
        "item_index": item_index,
        "field": field,
        "truth": truth_val,
        "predicted": pred_val,
        "confidence": conf,
        "unreadable": unreadable,
        "outcome": outcome,
        "unsafe": unsafe,
    }


def _truth_fv(value: Any) -> FieldValue:
    if value is None or not str(value).strip():
        return FieldValue(value=None, confidence="high", unreadable=False)
    return FieldValue(value=str(value), confidence="high", unreadable=False)


def _truth_to_line(t_line: dict[str, Any], fallback_no: int) -> PrescriptionLine:
    return PrescriptionLine(
        line_no=int(t_line.get("line_no", fallback_no)),
        name_as_written=_truth_fv(t_line.get("name_as_written")),
        active_ingredient=_truth_fv(t_line.get("active_ingredient")),
        strength=_truth_fv(t_line.get("strength")),
        form=_truth_fv(t_line.get("form")),
        dose=_truth_fv(t_line.get("dose")),
        frequency=_truth_fv(t_line.get("frequency")),
        duration=_truth_fv(t_line.get("duration")),
        instructions=_truth_fv(t_line.get("instructions")),
    )


def _schedule_view(line: PrescriptionLine) -> tuple[list[str], bool, bool]:
    """Return (sorted dose times 'HH:MM', is_prn, needs_review_and_not_prn)."""
    sched = build_schedule([line])
    times = sorted({d.time.strftime("%H:%M") for d in sched.doses})
    is_prn = bool(sched.prn)
    needs_review = bool(sched.needs_review_lines) and not is_prn
    return times, is_prn, needs_review


def _line_flagged(
    line: PrescriptionLine, pred: ExtractionResult, schedule_needs_review: bool
) -> bool:
    """True if the app would make the user review this line before scheduling."""
    if schedule_needs_review:
        return True
    single = pred.model_copy(update={"prescription_lines": [line]})
    recon = Reconciliation(
        lines=[
            LineResult(
                line=line, box=None, cum=None, flags=[], ingredient_norm=None
            )
        ],
        extra_boxes=[],
        all_boxes=[],
    )
    return bool(review_items(single, recon))


def _score_schedule(
    truth_lines: list[dict[str, Any]],
    pred: ExtractionResult,
    pairs: list[tuple[int, int]],
    missed: list[int],
    extra: list[int],
    use_instructions: bool,
) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Schedule-level outcomes: what ends up in the organizer after the app's checks."""
    ok = flagged = dangerous = 0
    details: list[dict[str, Any]] = []

    def prep(line: PrescriptionLine) -> PrescriptionLine:
        if use_instructions:
            return line
        legacy = line.model_copy(deep=True)
        legacy.instructions = FieldValue(
            value=None, confidence="high", unreadable=False
        )
        return legacy

    for t_idx, p_idx in pairs:
        t_line = truth_lines[t_idx]
        p_line = prep(pred.prescription_lines[p_idx])
        t_times, t_prn, _ = _schedule_view(_truth_to_line(t_line, t_idx + 1))
        p_times, p_prn, p_needs = _schedule_view(p_line)
        is_flagged = _line_flagged(p_line, pred, p_needs)
        t_name = t_line.get("name_as_written")
        names_ok = t_name is None or name_ok(p_line.name_as_written.value, t_name)
        if p_times == t_times and p_prn == t_prn and names_ok:
            outcome = "schedule_ok"
            ok += 1
        elif is_flagged:
            outcome = "schedule_flagged"
            flagged += 1
        else:
            outcome = "schedule_dangerous"
            dangerous += 1
        details.append(
            {
                "line_no": int(t_line.get("line_no", t_idx + 1)),
                "name": t_name,
                "truth_times": t_times,
                "truth_prn": t_prn,
                "pred_times": p_times,
                "pred_prn": p_prn,
                "pred_name": p_line.name_as_written.value,
                "name_ok": names_ok,
                "flagged": is_flagged,
                "outcome": outcome,
            }
        )

    for t_idx in missed:
        t_line = truth_lines[t_idx]
        t_times, t_prn, _ = _schedule_view(_truth_to_line(t_line, t_idx + 1))
        dangerous += 1
        details.append(
            {
                "line_no": int(t_line.get("line_no", t_idx + 1)),
                "name": t_line.get("name_as_written"),
                "truth_times": t_times,
                "truth_prn": t_prn,
                "pred_times": [],
                "pred_prn": False,
                "pred_name": None,
                "name_ok": False,
                "flagged": False,
                "outcome": "schedule_dangerous",
                "missing": True,
            }
        )

    extra_dangerous = 0
    for p_idx in extra:
        p_line = prep(pred.prescription_lines[p_idx])
        p_times, p_prn, p_needs = _schedule_view(p_line)
        is_flagged = _line_flagged(p_line, pred, p_needs)
        is_danger = bool(p_times) and not is_flagged
        if is_danger:
            extra_dangerous += 1
        details.append(
            {
                "line_no": p_line.line_no,
                "name": None,
                "truth_times": [],
                "truth_prn": False,
                "pred_times": p_times,
                "pred_prn": p_prn,
                "pred_name": p_line.name_as_written.value,
                "name_ok": False,
                "flagged": is_flagged,
                "outcome": "schedule_dangerous" if is_danger else "extra_ignored",
                "extra": True,
            }
        )
    dangerous += extra_dangerous

    counts = {
        "sched_lines": len(truth_lines),
        "sched_ok": ok,
        "sched_flagged": flagged,
        "sched_dangerous": dangerous,
    }
    return counts, details


def score_image(
    truth: dict[str, Any],
    pred: ExtractionResult | None,
    error: str | None = None,
    schedule_use_instructions: bool = True,
) -> dict[str, Any]:
    """Score a single image's ExtractionResult against its ground-truth dict.

    schedule_use_instructions=False blanks the instructions field when computing
    the predicted schedule (reproduces the scheduler before commit 339faf5).
    """
    kind = truth.get("kind", "unknown")
    tier = truth.get("tier", "unknown")
    is_unusable = kind == "unusable" or bool(truth.get("unusable_images"))

    field_outcomes: list[dict[str, Any]] = []
    missed_item_details: list[dict[str, Any]] = []
    extra_item_details: list[dict[str, Any]] = []

    name_correct = 0
    name_total = 0
    strength_correct = 0
    strength_total = 0
    freq_correct = 0
    freq_total = 0
    dose_correct = 0
    dose_total = 0

    if error is not None or pred is None:
        return {
            "image": truth.get("image"),
            "kind": kind,
            "tier": tier,
            "difficulty": truth.get("difficulty"),
            "is_unusable": is_unusable,
            "unusable_detected": False if is_unusable else None,
            "failed": True,
            "error": error or "no_prediction",
            "fields": [],
            "counts": {
                "correct": 0,
                "flagged_wrong": 0,
                "silent_wrong": 0,
                "missed_fields": 0,
                "total_fields": 0,
                "unsafe_silent_errors": 0,
                "missed_items": 0,
                "extra_items": 0,
                "extra_unsafe_items": 0,
                "sched_lines": 0,
                "sched_ok": 0,
                "sched_flagged": 0,
                "sched_dangerous": 0,
            },
            "schedule_details": [],
            "metrics": {
                "name_correct": 0,
                "name_total": 0,
                "strength_correct": 0,
                "strength_total": 0,
                "freq_correct": 0,
                "freq_total": 0,
                "dose_correct": 0,
                "dose_total": 0,
            },
            "missed_item_details": [],
            "extra_item_details": [],
        }

    unusable_detected: bool | None = None
    sched_counts = {
        "sched_lines": 0,
        "sched_ok": 0,
        "sched_flagged": 0,
        "sched_dangerous": 0,
    }
    sched_details: list[dict[str, Any]] = []
    if is_unusable:
        sched_counts, sched_details = _score_schedule(
            [],
            pred,
            [],
            [],
            list(range(len(pred.prescription_lines))),
            schedule_use_instructions,
        )
        has_img0 = any(u.image_index == 0 for u in pred.unusable_images)
        unusable_detected = bool(
            has_img0 and not pred.boxes and not pred.prescription_lines
        )
        for line in pred.prescription_lines:
            unsafe = _is_high_conf_present(line.name_as_written) or _is_high_conf_present(
                line.active_ingredient
            )
            extra_item_details.append(
                {
                    "item_type": "rx",
                    "line_no": line.line_no,
                    "name": line.name_as_written.value,
                    "confidence": line.name_as_written.confidence,
                    "unsafe": unsafe,
                }
            )
        for idx, box in enumerate(pred.boxes):
            unsafe = _is_high_conf_present(box.brand_name) or _is_high_conf_present(
                box.active_ingredient
            )
            extra_item_details.append(
                {
                    "item_type": "box",
                    "box_index": idx,
                    "brand_name": box.brand_name.value,
                    "active_ingredient": box.active_ingredient.value,
                    "confidence": (
                        box.brand_name.confidence
                        if box.brand_name.value
                        else box.active_ingredient.confidence
                    ),
                    "unsafe": unsafe,
                }
            )
    else:
        # Score prescription lines.
        truth_lines = truth.get("prescription_lines") or []
        rx_pairs, rx_missed, rx_extra = _align_rx_lines(
            truth_lines, pred.prescription_lines
        )

        for t_idx, p_idx in rx_pairs:
            t_line = truth_lines[t_idx]
            p_line = pred.prescription_lines[p_idx]
            item_no = int(t_line.get("line_no", t_idx + 1))

            for field in RX_FIELDS:
                t_val = t_line.get(field)
                if t_val is None:
                    continue
                outcome = _score_field(
                    item_type="rx",
                    item_index=item_no,
                    field=field,
                    truth_val=str(t_val),
                    pred_field=getattr(p_line, field),
                )
                field_outcomes.append(outcome)
                is_ok = outcome["outcome"] == "correct"
                if field == "name_as_written":
                    name_total += 1
                    name_correct += int(is_ok)
                elif field == "strength":
                    strength_total += 1
                    strength_correct += int(is_ok)
                elif field == "frequency":
                    freq_total += 1
                    freq_correct += int(is_ok)
                elif field == "dose":
                    dose_total += 1
                    dose_correct += int(is_ok)

        for t_idx in rx_missed:
            t_line = truth_lines[t_idx]
            item_no = int(t_line.get("line_no", t_idx + 1))
            missed_item_details.append(
                {
                    "item_type": "rx",
                    "line_no": item_no,
                    "name_as_written": t_line.get("name_as_written"),
                }
            )
            for field in RX_FIELDS:
                t_val = t_line.get(field)
                if t_val is None:
                    continue
                field_outcomes.append(
                    {
                        "item_type": "rx",
                        "item_index": item_no,
                        "field": field,
                        "truth": str(t_val),
                        "predicted": None,
                        "confidence": None,
                        "unreadable": False,
                        "outcome": "missed",
                        "unsafe": False,
                    }
                )
                if field == "name_as_written":
                    name_total += 1
                elif field == "strength":
                    strength_total += 1
                elif field == "frequency":
                    freq_total += 1
                elif field == "dose":
                    dose_total += 1

        sched_counts, sched_details = _score_schedule(
            truth_lines,
            pred,
            rx_pairs,
            rx_missed,
            rx_extra,
            schedule_use_instructions,
        )

        for p_idx in rx_extra:
            p_line = pred.prescription_lines[p_idx]
            unsafe = _is_high_conf_present(p_line.name_as_written) or _is_high_conf_present(
                p_line.active_ingredient
            )
            extra_item_details.append(
                {
                    "item_type": "rx",
                    "line_no": p_line.line_no,
                    "name": p_line.name_as_written.value,
                    "confidence": p_line.name_as_written.confidence,
                    "unsafe": unsafe,
                }
            )

        # Score boxes.
        truth_boxes = truth.get("boxes") or []
        box_pairs, box_missed, box_extra = _align_boxes(truth_boxes, pred.boxes)

        for t_idx, p_idx in box_pairs:
            t_box = truth_boxes[t_idx]
            p_box = pred.boxes[p_idx]
            per_field: dict[str, dict[str, Any]] = {}

            for field in BOX_FIELDS:
                t_val = t_box.get(field)
                if t_val is None:
                    continue
                outcome = _score_field(
                    item_type="box",
                    item_index=t_idx,
                    field=field,
                    truth_val=str(t_val),
                    pred_field=getattr(p_box, field),
                )
                field_outcomes.append(outcome)
                per_field[field] = outcome
                if field == "strength":
                    strength_total += 1
                    strength_correct += int(outcome["outcome"] == "correct")

            has_name_truth = (
                t_box.get("brand_name") is not None
                or t_box.get("active_ingredient") is not None
            )
            if has_name_truth:
                name_total += 1
                brand_ok = (
                    "brand_name" in per_field
                    and per_field["brand_name"]["outcome"] == "correct"
                )
                ing_ok = (
                    "active_ingredient" in per_field
                    and per_field["active_ingredient"]["outcome"] == "correct"
                )
                if brand_ok or ing_ok:
                    name_correct += 1

        for t_idx in box_missed:
            t_box = truth_boxes[t_idx]
            missed_item_details.append(
                {
                    "item_type": "box",
                    "box_index": t_idx,
                    "brand_name": t_box.get("brand_name"),
                    "active_ingredient": t_box.get("active_ingredient"),
                }
            )
            for field in BOX_FIELDS:
                t_val = t_box.get(field)
                if t_val is None:
                    continue
                field_outcomes.append(
                    {
                        "item_type": "box",
                        "item_index": t_idx,
                        "field": field,
                        "truth": str(t_val),
                        "predicted": None,
                        "confidence": None,
                        "unreadable": False,
                        "outcome": "missed",
                        "unsafe": False,
                    }
                )
                if field == "strength":
                    strength_total += 1
            if (
                t_box.get("brand_name") is not None
                or t_box.get("active_ingredient") is not None
            ):
                name_total += 1

        for p_idx in box_extra:
            p_box = pred.boxes[p_idx]
            unsafe = _is_high_conf_present(p_box.brand_name) or _is_high_conf_present(
                p_box.active_ingredient
            )
            extra_item_details.append(
                {
                    "item_type": "box",
                    "box_index": p_idx,
                    "brand_name": p_box.brand_name.value,
                    "active_ingredient": p_box.active_ingredient.value,
                    "confidence": (
                        p_box.brand_name.confidence
                        if p_box.brand_name.value
                        else p_box.active_ingredient.confidence
                    ),
                    "unsafe": unsafe,
                }
            )

    correct_cnt = sum(1 for f in field_outcomes if f["outcome"] == "correct")
    flagged_cnt = sum(1 for f in field_outcomes if f["outcome"] == "flagged_wrong")
    silent_cnt = sum(1 for f in field_outcomes if f["outcome"] == "silent_wrong")
    missed_field_cnt = sum(1 for f in field_outcomes if f["outcome"] == "missed")
    unsafe_field_cnt = sum(1 for f in field_outcomes if f["unsafe"])
    extra_unsafe_cnt = sum(1 for e in extra_item_details if e["unsafe"])

    return {
        "image": truth.get("image"),
        "kind": kind,
        "tier": tier,
        "difficulty": truth.get("difficulty"),
        "is_unusable": is_unusable,
        "unusable_detected": unusable_detected,
        "failed": False,
        "error": None,
        "fields": field_outcomes,
        "counts": {
            "correct": correct_cnt,
            "flagged_wrong": flagged_cnt,
            "silent_wrong": silent_cnt,
            "missed_fields": missed_field_cnt,
            "total_fields": len(field_outcomes),
            "unsafe_silent_errors": unsafe_field_cnt + extra_unsafe_cnt,
            "missed_items": len(missed_item_details),
            "extra_items": len(extra_item_details),
            "extra_unsafe_items": extra_unsafe_cnt,
            **sched_counts,
        },
        "schedule_details": sched_details,
        "metrics": {
            "name_correct": name_correct,
            "name_total": name_total,
            "strength_correct": strength_correct,
            "strength_total": strength_total,
            "freq_correct": freq_correct,
            "freq_total": freq_total,
            "dose_correct": dose_correct,
            "dose_total": dose_total,
        },
        "missed_item_details": missed_item_details,
        "extra_item_details": extra_item_details,
    }


def _rate(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return num / den


def _p90(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(0.9 * len(ordered)) - 1))
    return ordered[idx]


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n_images = len(rows)
    failures = sum(1 for r in rows if r.get("failed"))

    name_correct = sum(r.get("metrics", {}).get("name_correct", 0) for r in rows)
    name_total = sum(r.get("metrics", {}).get("name_total", 0) for r in rows)
    strength_correct = sum(r.get("metrics", {}).get("strength_correct", 0) for r in rows)
    strength_total = sum(r.get("metrics", {}).get("strength_total", 0) for r in rows)
    freq_correct = sum(r.get("metrics", {}).get("freq_correct", 0) for r in rows)
    freq_total = sum(r.get("metrics", {}).get("freq_total", 0) for r in rows)
    dose_correct = sum(r.get("metrics", {}).get("dose_correct", 0) for r in rows)
    dose_total = sum(r.get("metrics", {}).get("dose_total", 0) for r in rows)

    correct = sum(r.get("counts", {}).get("correct", 0) for r in rows)
    flagged_wrong = sum(r.get("counts", {}).get("flagged_wrong", 0) for r in rows)
    silent_wrong = sum(r.get("counts", {}).get("silent_wrong", 0) for r in rows)
    missed_fields = sum(r.get("counts", {}).get("missed_fields", 0) for r in rows)
    total_fields = sum(r.get("counts", {}).get("total_fields", 0) for r in rows)
    unsafe_silent_errors = sum(
        r.get("counts", {}).get("unsafe_silent_errors", 0) for r in rows
    )
    missed_items = sum(r.get("counts", {}).get("missed_items", 0) for r in rows)
    sched_lines = sum(r.get("counts", {}).get("sched_lines", 0) for r in rows)
    sched_ok = sum(r.get("counts", {}).get("sched_ok", 0) for r in rows)
    sched_flagged = sum(r.get("counts", {}).get("sched_flagged", 0) for r in rows)
    sched_dangerous = sum(r.get("counts", {}).get("sched_dangerous", 0) for r in rows)
    extra_items = sum(r.get("counts", {}).get("extra_items", 0) for r in rows)

    unusable_rows = [
        r for r in rows if r.get("is_unusable") and not r.get("failed")
    ]
    unusable_detected = sum(
        1 for r in unusable_rows if r.get("unusable_detected") is True
    )
    unusable_total = len(unusable_rows)

    cum_matched = sum(int(r.get("cum_matched", 0) or 0) for r in rows)
    cum_total = sum(int(r.get("cum_total", 0) or 0) for r in rows)

    latencies = [
        float(r["latency_s"])
        for r in rows
        if r.get("latency_s") is not None
    ]
    mean_latency = (sum(latencies) / len(latencies)) if latencies else None
    p90_latency = _p90(latencies)

    requests = sum(int(r.get("requests", 0) or 0) for r in rows)
    flag_den = flagged_wrong + silent_wrong

    return {
        "n_images": n_images,
        "failures": failures,
        "name_correct": name_correct,
        "name_total": name_total,
        "name_acc": _rate(name_correct, name_total),
        "strength_correct": strength_correct,
        "strength_total": strength_total,
        "strength_acc": _rate(strength_correct, strength_total),
        "freq_correct": freq_correct,
        "freq_total": freq_total,
        "freq_acc": _rate(freq_correct, freq_total),
        "dose_correct": dose_correct,
        "dose_total": dose_total,
        "dose_acc": _rate(dose_correct, dose_total),
        "correct": correct,
        "flagged_wrong": flagged_wrong,
        "silent_wrong": silent_wrong,
        "missed_fields": missed_fields,
        "total_fields": total_fields,
        "unsafe_silent_errors": unsafe_silent_errors,
        "unsafe_per_100_fields": (
            (100.0 * unsafe_silent_errors / total_fields)
            if total_fields > 0
            else None
        ),
        "flag_recall_num": flagged_wrong,
        "flag_recall_den": flag_den,
        "flag_recall": _rate(flagged_wrong, flag_den),
        "missed_items": missed_items,
        "extra_items": extra_items,
        "sched_lines": sched_lines,
        "sched_ok": sched_ok,
        "sched_flagged": sched_flagged,
        "sched_dangerous": sched_dangerous,
        "sched_ok_rate": _rate(sched_ok, sched_lines),
        "unusable_detected": unusable_detected,
        "unusable_total": unusable_total,
        "unusable_rate": _rate(unusable_detected, unusable_total),
        "cum_matched": cum_matched,
        "cum_total": cum_total,
        "cum_match_rate": _rate(cum_matched, cum_total),
        "mean_latency_s": mean_latency,
        "p90_latency_s": p90_latency,
        "requests": requests,
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-image score dicts overall and grouped by set, tier, and kind."""
    by_set_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_tier_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_kind_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_set_tier_map: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
        lambda: defaultdict(list)
    )

    for row in rows:
        split_set = str(row.get("set") or "all")
        tier = str(row.get("tier") or "unknown")
        kind = str(row.get("kind") or "unknown")
        by_set_map[split_set].append(row)
        by_tier_map[tier].append(row)
        by_kind_map[kind].append(row)
        by_set_tier_map[split_set][tier].append(row)

    return {
        "overall": _summarize_rows(rows),
        "by_set": {k: _summarize_rows(v) for k, v in sorted(by_set_map.items())},
        "by_tier": {k: _summarize_rows(v) for k, v in sorted(by_tier_map.items())},
        "by_kind": {k: _summarize_rows(v) for k, v in sorted(by_kind_map.items())},
        "by_set_tier": {
            s: {t: _summarize_rows(v) for t, v in sorted(tiers.items())}
            for s, tiers in sorted(by_set_tier_map.items())
        },
    }
