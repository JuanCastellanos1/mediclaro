from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai

from app.db import connect as connect_db
from app.extract import (
    DEFAULT_MODEL,
    SYSTEM_PROMPT,
    ExtractionError,
    ImageInput,
    extract,
    guess_mime,
)
from app.match import match_box_to_cum
from app.quota import QuotaTracker
from app.schemas import ExtractionResult
from eval.scoring import aggregate, score_image

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "eval"
IMAGES_DIR = EVAL_DIR / "images"
TRUTH_DIR = EVAL_DIR / "truth"
SPLIT_PATH = EVAL_DIR / "split.json"
CORE_SPLIT_PATH = EVAL_DIR / "core30.json"
CACHE_DIR = EVAL_DIR / "cache"
RESULTS_DIR = EVAL_DIR / "results"
REPORT_PATH = ROOT / "EVAL.md"
LEGACY_REPORT_PATH = ROOT / "EVAL_legacy_schedule.md"
LEGACY_RESULTS_DIR = EVAL_DIR / "results_legacy_schedule"

TIERS_ORDER: tuple[str, ...] = ("good", "normal", "blurred")
KINDS_ORDER: tuple[str, ...] = (
    "rx_printed",
    "rx_handwritten",
    "box_clean",
    "box_hard",
    "unusable",
)

_CACHEABLE_EXACT_ERRORS = frozenset({"invalid_json", "max_tokens", "empty"})


def _is_cacheable_error(error: str | None) -> bool:
    """Return True for success or non-transient errors; False for transient failures."""
    if error is None:
        return True
    if error in _CACHEABLE_EXACT_ERRORS:
        return True
    if error.startswith("finish_") or error.startswith("blocked_"):
        return True
    return False


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)


def make_cache_key(
    image_bytes: bytes,
    system_prompt: str = SYSTEM_PROMPT,
    schema: dict[str, Any] | None = None,
) -> str:
    """Compute a 24-char sha256 cache key from image bytes, prompt, and output schema."""
    if schema is None:
        schema = ExtractionResult.model_json_schema()
    schema_json = json.dumps(schema, sort_keys=True)
    digest = hashlib.sha256()
    digest.update(image_bytes)
    digest.update(system_prompt.encode("utf-8"))
    digest.update(schema_json.encode("utf-8"))
    return digest.hexdigest()[:24]


class _RequestCounter:
    def __init__(self) -> None:
        self.count = 0


class _CountingModelsProxy:
    def __init__(self, models: Any, counter: _RequestCounter) -> None:
        self._models = models
        self._counter = counter

    def generate_content(self, *args: Any, **kwargs: Any) -> Any:
        self._counter.count += 1
        return self._models.generate_content(*args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._models, name)


class CountingClient:
    """Thin proxy around genai.Client that counts generate_content requests."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self._counter = _RequestCounter()
        self.models = _CountingModelsProxy(client.models, self._counter)

    @property
    def requests(self) -> int:
        return self._counter.count

    def reset_requests(self) -> int:
        prev = self._counter.count
        self._counter.count = 0
        return prev

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


def _load_split(split_path: Path = SPLIT_PATH) -> dict[str, Any]:
    return json.loads(split_path.read_text(encoding="utf-8"))


def _load_truth(filename: str, truth_dir: Path = TRUTH_DIR) -> dict[str, Any]:
    stem = Path(filename).stem
    path = truth_dir / f"{stem}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("image", filename)
    return data


def _open_cum_db() -> sqlite3.Connection | None:
    try:
        conn = connect_db()
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='cum'"
        ).fetchone()
        if row is None:
            conn.close()
            return None
        return conn
    except sqlite3.Error:
        return None


def _match_boxes_cum(
    conn: sqlite3.Connection | None,
    pred: ExtractionResult | None,
) -> tuple[int, int, list[dict[str, Any]]]:
    if pred is None or not pred.boxes:
        return 0, 0, []
    matched = 0
    details: list[dict[str, Any]] = []
    for idx, box in enumerate(pred.boxes):
        cum = None
        if conn is not None:
            try:
                cum = match_box_to_cum(conn, box)
            except sqlite3.Error:
                cum = None
        is_matched = cum is not None
        if is_matched:
            matched += 1
        details.append(
            {
                "box_index": idx,
                "matched": is_matched,
                "expediente": cum.expediente if cum is not None else None,
                "method": cum.method if cum is not None else None,
            }
        )
    return matched, len(pred.boxes), details


def _build_client() -> CountingClient:
    load_dotenv(ROOT / ".env")
    return CountingClient(genai.Client())


def run_model_on_set(
    *,
    model: str,
    split_set: str,
    items: list[tuple[str, str]],
    sleep_s: float,
    allow_fallback: bool,
    quota: QuotaTracker | None = None,
    reserve: int = 5,
    cache_dir: Path = CACHE_DIR,
    results_dir: Path = RESULTS_DIR,
    images_dir: Path = IMAGES_DIR,
    truth_dir: Path = TRUTH_DIR,
    schedule_use_instructions: bool = True,
    results_stem: str | None = None,
) -> list[dict[str, Any]]:
    """Run (or replay from cache) one model on a list of (set_name, filename) items."""
    safe_model = _safe_name(model)
    model_cache_dir = cache_dir / safe_model
    model_cache_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    suffix = f"__{_safe_name(results_stem)}" if results_stem else ""
    out_path = results_dir / f"{safe_model}__{split_set}{suffix}.jsonl"
    out_path.write_text("", encoding="utf-8")  # one run = one file; rows appended as they finish

    tracker = quota if quota is not None else QuotaTracker()
    schema = ExtractionResult.model_json_schema()
    fallback_models = None if allow_fallback else []

    client: CountingClient | None = None
    cum_conn = _open_cum_db()
    rows: list[dict[str, Any]] = []
    made_uncached_call = False
    total = len(items)

    try:
        for idx, (item_set, filename) in enumerate(items, start=1):
            img_path = images_dir / filename
            img_bytes = img_path.read_bytes()
            truth = _load_truth(filename, truth_dir=truth_dir)

            key = make_cache_key(img_bytes, SYSTEM_PROMPT, schema)
            cache_path = model_cache_dir / f"{key}.json"

            cached: dict[str, Any] | None = None
            if cache_path.exists():
                try:
                    candidate = json.loads(cache_path.read_text(encoding="utf-8"))
                    if isinstance(candidate, dict) and _is_cacheable_error(
                        candidate.get("error")
                    ):
                        cached = candidate
                except (OSError, ValueError):
                    cached = None

            if cached is not None:
                pred = (
                    ExtractionResult.model_validate(cached["result"])
                    if cached.get("result") is not None
                    else None
                )
                error = cached.get("error")
                model_used = cached.get("model_used") or model
                latency_s = float(cached.get("latency_s") or 0.0)
                requests_used = 0
                status = "cached ok" if error is None else f"cached error:{error}"
            else:
                if not allow_fallback and not tracker.is_available(model, reserve):
                    print(
                        f"quota reached for {model}, resume tomorrow",
                        flush=True,
                    )
                    break

                if made_uncached_call and sleep_s > 0:
                    time.sleep(sleep_s)
                if client is None:
                    client = _build_client()
                client.reset_requests()

                image_input = ImageInput(
                    data=img_bytes, mime_type=guess_mime(img_path)
                )
                t0 = time.perf_counter()
                pred = None
                error = None
                model_used = model
                quota_hit = False
                try:
                    pred, model_used = extract(
                        [image_input],
                        client=client,
                        model=model,
                        fallback_models=fallback_models,
                        quota=tracker,
                        reserve=reserve,
                    )
                except ExtractionError as exc:
                    if exc.reason == "quota_exhausted":
                        quota_hit = True
                    else:
                        error = exc.reason
                except Exception as exc:  # pragma: no cover - defensive
                    error = f"unexpected_{type(exc).__name__}"
                latency_s = round(time.perf_counter() - t0, 3)
                requests_used = client.reset_requests()
                made_uncached_call = True

                if quota_hit:
                    print(
                        f"quota reached for {model}, resume tomorrow",
                        flush=True,
                    )
                    break

                if _is_cacheable_error(error):
                    cache_payload = {
                        "result": (
                            pred.model_dump(mode="json")
                            if pred is not None
                            else None
                        ),
                        "error": error,
                        "model_used": model_used,
                        "latency_s": latency_s,
                        "requests": requests_used,
                    }
                    cache_path.write_text(
                        json.dumps(cache_payload, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                status = "ok" if error is None else f"error:{error}"

            row = score_image(
                truth,
                pred,
                error=error,
                schedule_use_instructions=schedule_use_instructions,
            )
            cum_matched, cum_total, cum_details = _match_boxes_cum(cum_conn, pred)
            row["set"] = item_set
            row["model"] = model
            row["model_used"] = model_used
            row["latency_s"] = latency_s
            row["requests"] = requests_used
            row["cached"] = requests_used == 0
            row["cum_matched"] = cum_matched
            row["cum_total"] = cum_total
            row["cum_details"] = cum_details
            rows.append(row)

            with out_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                fh.flush()

            print(
                f"[{idx}/{total}] {filename} {model_used} {latency_s:.2f}s {status}",
                flush=True,
            )
    finally:
        if cum_conn is not None:
            cum_conn.close()

    return rows


def _fmt_pct(num: int, den: int) -> str:
    if den <= 0:
        return "—"
    pct = round(100 * num / den)
    return f"{pct}% ({num}/{den})"


def _fmt_latency(val: float | None) -> str:
    if val is None:
        return "—"
    return f"{val:.2f}s"


def _md_escape(val: Any) -> str:
    if val is None:
        return "*null*"
    text = str(val).replace("\n", " ").replace("|", "\\|")
    return text


def _load_all_results(
    results_dir: Path = RESULTS_DIR, split_stem: str | None = None
) -> dict[str, list[dict[str, Any]]]:
    """Load eval/results/*.jsonl files, deduplicating by (model, set, image).

    Files are named ``<model>__<set>.jsonl`` (main runs) or
    ``<model>__<set>__<stem>.jsonl`` (--split-file runs). With ``split_stem`` None only
    the main files are read; with a stem only that stem's files are read, so the two
    kinds never mix in one report.
    """
    if not results_dir.exists():
        return {}
    if split_stem:
        wanted = f"__{_safe_name(split_stem)}"
        candidates = [p for p in results_dir.glob("*.jsonl") if p.stem.endswith(wanted)]
    else:
        candidates = [p for p in results_dir.glob("*.jsonl") if p.stem.count("__") < 2]
    files = sorted(candidates, key=lambda p: p.stat().st_mtime)
    dedup: dict[tuple[str, str, str], dict[str, Any]] = {}
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            model = str(row.get("model") or path.stem.split("__", 1)[0])
            split_set = str(row.get("set") or "unknown")
            image = str(row.get("image") or "")
            row["model"] = model
            row["set"] = split_set
            dedup[(model, split_set, image)] = row

    by_model: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in dedup.values():
        by_model[row["model"]].append(row)
    for model in by_model:
        by_model[model].sort(key=lambda r: (str(r.get("set")), str(r.get("image"))))
    return dict(by_model)


def _dataset_composition(
    split_path: Path = SPLIT_PATH, truth_dir: Path = TRUTH_DIR
) -> dict[str, Any]:
    if not split_path.exists():
        return {"total": 0, "by_set": {}, "by_kind": {}, "by_tier": {}, "synthetic": 0}
    split = _load_split(split_path)
    by_set: Counter[str] = Counter()
    by_kind: Counter[str] = Counter()
    by_tier: Counter[str] = Counter()
    synthetic = 0
    for split_name, filenames in split.items():
        if split_name.startswith("_") or not isinstance(filenames, list):
            continue
        by_set[split_name] += len(filenames)
        for fn in filenames:
            try:
                truth = _load_truth(fn, truth_dir=truth_dir)
            except FileNotFoundError:
                continue
            by_kind[str(truth.get("kind", "unknown"))] += 1
            by_tier[str(truth.get("tier", "unknown"))] += 1
            if truth.get("synthetic") is True:
                synthetic += 1
    return {
        "total": sum(by_set.values()),
        "by_set": dict(by_set),
        "by_kind": dict(by_kind),
        "by_tier": dict(by_tier),
        "synthetic": synthetic,
    }


def _pitch_table_lines(agg: dict[str, Any], split_set: str) -> list[str]:
    lines = [
        "| Tier | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | n images |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | ---: |",
    ]
    tier_map = agg.get("by_set_tier", {}).get(split_set, {})
    for tier in TIERS_ORDER:
        m = tier_map.get(tier)
        if not m:
            lines.append(f"| {tier} | — | — | — | 0 | — | 0 | — | 0 |")
            continue
        lines.append(
            f"| {tier} "
            f"| {_fmt_pct(m['name_correct'], m['name_total'])} "
            f"| {_fmt_pct(m['strength_correct'], m['strength_total'])} "
            f"| {_fmt_pct(m['freq_correct'], m['freq_total'])} "
            f"| {m['unsafe_silent_errors']} "
            f"| {_fmt_pct(m['sched_ok'], m['sched_lines'])} "
            f"| {m['sched_dangerous']} "
            f"| {_fmt_pct(m['flag_recall_num'], m['flag_recall_den'])} "
            f"| {m['n_images']} |"
        )
    total_m = agg.get("by_set", {}).get(split_set)
    if total_m:
        lines.append(
            f"| **Total** "
            f"| **{_fmt_pct(total_m['name_correct'], total_m['name_total'])}** "
            f"| **{_fmt_pct(total_m['strength_correct'], total_m['strength_total'])}** "
            f"| **{_fmt_pct(total_m['freq_correct'], total_m['freq_total'])}** "
            f"| **{total_m['unsafe_silent_errors']}** "
            f"| **{_fmt_pct(total_m['sched_ok'], total_m['sched_lines'])}** "
            f"| **{total_m['sched_dangerous']}** "
            f"| **{_fmt_pct(total_m['flag_recall_num'], total_m['flag_recall_den'])}** "
            f"| **{total_m['n_images']}** |"
        )
    return lines


def _fmt_sched(times: list[str] | None, prn: bool | None) -> str:
    if prn:
        return "PRN"
    return ", ".join(times) if times else "—"


def _pick_two_failures(test_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    non_failed = [r for r in test_rows if not r.get("failed")]
    with_silent = [
        r for r in non_failed if r.get("counts", {}).get("silent_wrong", 0) > 0
    ]
    if with_silent:
        ranked = sorted(
            with_silent,
            key=lambda r: (
                r.get("counts", {}).get("silent_wrong", 0),
                r.get("counts", {}).get("unsafe_silent_errors", 0),
                r.get("counts", {}).get("flagged_wrong", 0),
            ),
            reverse=True,
        )
        if len(ranked) >= 2:
            return ranked[:2]
        picked_ids = {r.get("image") for r in ranked}
        rest = sorted(
            [r for r in non_failed if r.get("image") not in picked_ids],
            key=lambda r: (
                r.get("counts", {}).get("flagged_wrong", 0),
                r.get("counts", {}).get("missed_items", 0),
            ),
            reverse=True,
        )
        return (ranked + rest)[:2]

    ranked = sorted(
        non_failed,
        key=lambda r: (
            r.get("counts", {}).get("flagged_wrong", 0),
            r.get("counts", {}).get("missed_items", 0),
        ),
        reverse=True,
    )
    return ranked[:2]


def generate_report(
    *,
    primary_model: str | None = None,
    results_dir: Path = RESULTS_DIR,
    report_path: Path = REPORT_PATH,
    split_path: Path = SPLIT_PATH,
    truth_dir: Path = TRUTH_DIR,
    legacy_schedule: bool = False,
    split_stem: str | None = None,
) -> str:
    """Build EVAL.md from all result JSONL files present in eval/results/."""
    by_model = _load_all_results(results_dir, split_stem=split_stem)
    models = sorted(by_model.keys())
    if primary_model and primary_model in by_model:
        head_model = primary_model
    elif DEFAULT_MODEL in by_model:
        head_model = DEFAULT_MODEL
    elif models:
        head_model = models[0]
    else:
        head_model = primary_model or DEFAULT_MODEL

    ordered_models = (
        [head_model] + [m for m in models if m != head_model]
        if head_model in by_model
        else models
    )

    aggs = {m: aggregate(by_model[m]) for m in ordered_models}
    lines: list[str] = [
        "# MediClaro Extraction Evaluation",
        "",
        f"Generated on **{date.today().isoformat()}** · Models: "
        + (", ".join(f"`{m}`" for m in ordered_models) if ordered_models else "none"),
        "",
    ]
    if legacy_schedule:
        lines.extend(
            [
                "> **Legacy scheduler run:** schedule-level columns were computed with the instructions field "
                "blanked, reproducing the scheduler before commit 339faf5. Field-level columns are unchanged.",
                "",
            ]
        )

    # (a) Headline pitch table for primary model, separately for dev and test.
    lines.append(f"## 1. Pitch table — `{head_model}`")
    lines.append("")
    if head_model in aggs:
        for split_set in ("test", "dev"):
            lines.append(f"### `{split_set}` set")
            lines.append("")
            lines.extend(_pitch_table_lines(aggs[head_model], split_set))
            lines.append("")
    else:
        lines.append("_No result files found yet._")
        lines.append("")

    # (b) Model comparison table (all models, test set).
    lines.append("## 2. Model comparison (`test` set)")
    lines.append("")
    lines.append(
        "| Model | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | Mean latency | p90 latency | Requests | Failures | n images |"
    )
    lines.append(
        "| --- | --- | --- | --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |"
    )
    for m_name in ordered_models:
        m = aggs[m_name].get("by_set", {}).get("test")
        if not m:
            lines.append(f"| `{m_name}` | — | — | — | 0 | — | 0 | — | — | — | 0 | 0 | 0 |")
            continue
        lines.append(
            f"| `{m_name}` "
            f"| {_fmt_pct(m['name_correct'], m['name_total'])} "
            f"| {_fmt_pct(m['strength_correct'], m['strength_total'])} "
            f"| {_fmt_pct(m['freq_correct'], m['freq_total'])} "
            f"| {m['unsafe_silent_errors']} "
            f"| {_fmt_pct(m['sched_ok'], m['sched_lines'])} "
            f"| {m['sched_dangerous']} "
            f"| {_fmt_pct(m['flag_recall_num'], m['flag_recall_den'])} "
            f"| {_fmt_latency(m['mean_latency_s'])} "
            f"| {_fmt_latency(m['p90_latency_s'])} "
            f"| {m['requests']} "
            f"| {m['failures']} "
            f"| {m['n_images']} |"
        )
    lines.append("")

    # (c) Per-kind table (primary model, test set if present else all rows).
    lines.append(f"## 3. Per-kind breakdown — `{head_model}`")
    lines.append("")
    if head_model in by_model:
        head_rows = by_model[head_model]
        test_rows = [r for r in head_rows if r.get("set") == "test"]
        kind_source = test_rows if test_rows else head_rows
        kind_agg = aggregate(kind_source)["by_kind"]
        lines.append(
            "| Kind | Name acc | Strength acc | Frequency acc (rx) | Dose acc (rx) | Unsafe silent errors | Flag recall | Missed | Extra | Unusable det. | CUM match* | n images |"
        )
        lines.append(
            "| --- | --- | --- | --- | --- | ---: | --- | ---: | ---: | --- | --- | ---: |"
        )
        for kind in KINDS_ORDER:
            m = kind_agg.get(kind)
            if not m:
                lines.append(
                    f"| `{kind}` | — | — | — | — | 0 | — | 0 | 0 | — | — | 0 |"
                )
                continue
            lines.append(
                f"| `{kind}` "
                f"| {_fmt_pct(m['name_correct'], m['name_total'])} "
                f"| {_fmt_pct(m['strength_correct'], m['strength_total'])} "
                f"| {_fmt_pct(m['freq_correct'], m['freq_total'])} "
                f"| {_fmt_pct(m['dose_correct'], m['dose_total'])} "
                f"| {m['unsafe_silent_errors']} "
                f"| {_fmt_pct(m['flag_recall_num'], m['flag_recall_den'])} "
                f"| {m['missed_items']} "
                f"| {m['extra_items']} "
                f"| {_fmt_pct(m['unusable_detected'], m['unusable_total'])} "
                f"| {_fmt_pct(m['cum_matched'], m['cum_total'])} "
                f"| {m['n_images']} |"
            )
        lines.append("")
        lines.append(
            "\\* _CUM match caveat: most evaluation box photos are foreign packaging from Wikimedia Commons and are not registered in Colombia's INVIMA CUM database._"
        )
        lines.append("")

    # (d) Two failures section.
    lines.append(f"## 4. Two failures (`test` set, `{head_model}`)")
    lines.append("")
    head_test_rows = [
        r for r in by_model.get(head_model, []) if r.get("set") == "test"
    ]
    failures = _pick_two_failures(head_test_rows)
    if not failures:
        lines.append("_No test-set results available to inspect failures._")
        lines.append("")
    else:
        for idx, row in enumerate(failures, start=1):
            img_name = row.get("image") or "unknown.jpg"
            cnts = row.get("counts", {})
            lines.append(
                f"### Failure {idx}: `{img_name}` "
                f"(`{row.get('kind')}`, tier `{row.get('tier')}`, "
                f"silent_wrong={cnts.get('silent_wrong', 0)}, "
                f"flagged_wrong={cnts.get('flagged_wrong', 0)}, "
                f"unsafe={cnts.get('unsafe_silent_errors', 0)})"
            )
            lines.append("")
            lines.append(f"![{img_name}](eval/images/{img_name})")
            lines.append("")
            lines.append("| field | truth | predicted | confidence |")
            lines.append("| --- | --- | --- | --- |")
            non_correct = [
                f for f in row.get("fields", []) if f.get("outcome") != "correct"
            ]
            shown = non_correct if non_correct else row.get("fields", [])
            if shown:
                for f in shown:
                    label = f"{f['item_type']}[{f['item_index']}].{f['field']}"
                    conf = f.get("confidence") or "—"
                    if f.get("unreadable"):
                        conf = f"{conf} (unreadable)"
                    lines.append(
                        f"| `{label}` "
                        f"| {_md_escape(f.get('truth'))} "
                        f"| {_md_escape(f.get('predicted'))} "
                        f"| {conf} |"
                    )
            else:
                lines.append("| — | — | — | — |")
            lines.append("")
            details = row.get("schedule_details") or []
            if details:
                lines.append("Schedule outcome (what the organizer would show):")
                lines.append("")
                lines.append(
                    "| line | truth times | predicted times | flagged | outcome |"
                )
                lines.append("| --- | --- | --- | --- | --- |")
                for d in details:
                    lines.append(
                        f"| {d.get('line_no')} {_md_escape(d.get('name') or d.get('pred_name'))} "
                        f"| {_fmt_sched(d.get('truth_times'), d.get('truth_prn'))} "
                        f"| {'*missing*' if d.get('missing') else _fmt_sched(d.get('pred_times'), d.get('pred_prn'))} "
                        f"| {'yes' if d.get('flagged') else 'no'} "
                        f"| `{d.get('outcome')}` |"
                    )
                lines.append("")

    # (e) Method notes.
    comp = _dataset_composition(split_path=split_path, truth_dir=truth_dir)
    lines.append("## 5. Method notes")
    lines.append("")
    lines.append(
        f"- **Dataset composition ({comp['total']} images total):** "
        f"sets: {', '.join(f'`{k}`={v}' for k, v in sorted(comp['by_set'].items()))}; "
        f"tiers: {', '.join(f'`{k}`={v}' for k, v in sorted(comp['by_tier'].items()))}; "
        f"kinds: {', '.join(f'`{k}`={v}' for k, v in sorted(comp['by_kind'].items()))}."
    )
    lines.append(
        "- **Two levels of error:** the field level (name, strength, frequency, ...) scores what the model read. "
        "The schedule level scores what the user would see in the pill organizer after the app's checks: "
        "`repair_line`, frequency parsing (including qualifiers in the instructions field), and review flags "
        "(`review_items` or `needs_review_lines` on non-PRN lines). A truth line is `schedule_ok` when the predicted dose times, "
        "PRN status and name match; `schedule_flagged` when wrong but the user is asked to review it; "
        "`schedule_dangerous` when wrong and not flagged, or when the line is missing entirely (the medicine silently "
        "disappears). Extra predicted lines that schedule doses without a flag also count as dangerous."
    )
    lines.append(
        "- **Models:** the app calls `gemini-3.5-flash-lite` first, so its numbers describe what the demo does. "
        "A `gemini-3.8-flash` comparison on the 9 blurred test images was planned and dropped: on 2026-12-08 the "
        "free tier answered 503 (overloaded) on 6 of 7 reads (see `EVAL_blurred_test9.md`). Other model rows are "
        "partial runs and make no accuracy claim."
    )
    lines.append(
        "- **Prompt tuning vs. evaluation:** \"training\" means prompt tuning on the `dev` split only; Gemini is not fine-tuned. The `test` split is held out for reporting."
    )
    lines.append(
        "- **Prescriptions:** synthetic Colombian-style fórmulas generated with fictional patient names and cases."
    )
    if comp.get("synthetic"):
        lines.append(
            f"- **Synthetic boxes:** {comp['synthetic']} image(s) in this dataset are synthetic renders of real "
            "INVIMA CUM rows (Colombian-style box fronts drawn from public registry data, not photographs; "
            "`eval/make_boxes.py`). Reading them measures text extraction on Colombian packaging, and every box "
            "is in the registry by construction, so the CUM match rate on them is an upper bound, not field accuracy."
        )
    lines.append(
        "- **Medicine box photos:** sourced from Wikimedia Commons under open licenses (see `eval/SOURCES.csv`). Most boxes are foreign packaging not registered at INVIMA, so CUM match rate reflects foreign-vs-Colombian registry overlap rather than extraction quality alone."
    )
    lines.append(
        "- **Accent-insensitive scoring:** several synthetic handwriting fonts omit Spanish accents, so `norm_text` strips diacritics before comparison."
    )
    lines.append(
        "- **Privacy:** only public Wikimedia Commons photos and synthetic fictional prescriptions are sent to the Gemini free-tier API."
    )
    lines.append(
        f"- **Run metadata:** date `{date.today().isoformat()}`; models evaluated: "
        + (", ".join(f"`{m}`" for m in ordered_models) if ordered_models else "none")
        + "."
    )
    lines.append("")

    report_text = "\n".join(lines)
    report_path.write_text(report_text, encoding="utf-8")
    return report_text


def _print_summary(model: str, split_set: str, rows: list[dict[str, Any]]) -> None:
    agg = aggregate(rows)["overall"]
    print(
        f"\nSummary [{model} / {split_set}] "
        f"n={agg['n_images']} failures={agg['failures']} "
        f"name={_fmt_pct(agg['name_correct'], agg['name_total'])} "
        f"strength={_fmt_pct(agg['strength_correct'], agg['strength_total'])} "
        f"freq={_fmt_pct(agg['freq_correct'], agg['freq_total'])} "
        f"unsafe={agg['unsafe_silent_errors']} "
        f"sched_ok={_fmt_pct(agg['sched_ok'], agg['sched_lines'])} "
        f"sched_dangerous={agg['sched_dangerous']} "
        f"flag_recall={_fmt_pct(agg['flag_recall_num'], agg['flag_recall_den'])} "
        f"mean_lat={_fmt_latency(agg['mean_latency_s'])} "
        f"p90_lat={_fmt_latency(agg['p90_latency_s'])} "
        f"requests={agg['requests']}",
        flush=True,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="MediClaro extraction evaluation harness."
    )
    parser.add_argument(
        "--set",
        dest="split_set",
        choices=["dev", "test", "all"],
        default=None,
        help="Dataset split to evaluate (default: dev; test with --split-file).",
    )
    split_group = parser.add_mutually_exclusive_group()
    split_group.add_argument(
        "--core",
        action="store_true",
        help="Restrict evaluation to the 30-image core set (eval/core30.json).",
    )
    split_group.add_argument(
        "--split-file",
        dest="split_file",
        type=Path,
        default=None,
        help="Evaluate the items of this split JSON (core30.json shape), e.g. eval/synth_boxes.json.",
    )
    parser.add_argument(
        "--report-path",
        dest="report_path",
        type=Path,
        default=None,
        help="Where to write the report (default: EVAL.md; EVAL_<stem>.md with --split-file).",
    )
    parser.add_argument(
        "--model",
        dest="models",
        action="extend",
        nargs="+",
        help="Model ID(s) to evaluate. May be repeated.",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=6.0,
        help="Seconds to sleep between uncached API calls (default: 6).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of images to evaluate per model.",
    )
    parser.add_argument(
        "--reserve",
        type=int,
        default=5,
        help="Keep at least this many daily requests free per model for the live demo (default: 5).",
    )
    fb_group = parser.add_mutually_exclusive_group()
    fb_group.add_argument(
        "--no-fallback",
        dest="allow_fallback",
        action="store_false",
        help="Measure each model alone without fallback chain (default).",
    )
    fb_group.add_argument(
        "--allow-fallback",
        dest="allow_fallback",
        action="store_true",
        help="Allow app.extract.FALLBACK_MODELS fallback chain.",
    )
    parser.set_defaults(allow_fallback=False)
    parser.add_argument(
        "--report",
        action="store_true",
        help="Generate EVAL.md from all result files in eval/results/.",
    )
    parser.add_argument(
        "--schedule-legacy",
        action="store_true",
        help=(
            "Compute the predicted schedule without the instructions field (scheduler before 339faf5); "
            "writes EVAL_legacy_schedule.md and eval/results_legacy_schedule/ instead of EVAL.md."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    models: list[str] = args.models or []
    legacy = bool(args.schedule_legacy)
    out_results = LEGACY_RESULTS_DIR if legacy else RESULTS_DIR
    split_file: Path | None = args.split_file
    split_stem = split_file.stem if split_file is not None else None
    if args.report_path is not None:
        out_report = args.report_path
    elif legacy:
        out_report = LEGACY_REPORT_PATH
    elif split_stem:
        out_report = ROOT / f"EVAL_{split_stem}.md"  # never overwrite the main EVAL.md by accident
    else:
        out_report = REPORT_PATH
    split_set = args.split_set or ("test" if split_file is not None else "dev")
    report_split_path = split_file if split_file is not None else SPLIT_PATH

    if not models:
        if args.report:
            generate_report(
                results_dir=out_results,
                report_path=out_report,
                legacy_schedule=legacy,
                split_path=report_split_path,
                split_stem=split_stem,
            )
            print(f"Wrote {out_report}", flush=True)
            return 0
        raise SystemExit("Pass at least one --model ID (or --report to rebuild EVAL.md).")

    if split_file is not None:
        split_path = split_file
    else:
        split_path = CORE_SPLIT_PATH if args.core else SPLIT_PATH
    split = _load_split(split_path)
    if split_set == "all":
        items = [("dev", fn) for fn in split.get("dev", [])] + [
            ("test", fn) for fn in split.get("test", [])
        ]
    else:
        items = [(split_set, fn) for fn in split.get(split_set, [])]

    if args.limit is not None:
        items = items[: max(0, args.limit)]

    quota = QuotaTracker()
    for model in models:
        rows = run_model_on_set(
            model=model,
            split_set=split_set,
            items=items,
            sleep_s=args.sleep,
            allow_fallback=args.allow_fallback,
            quota=quota,
            reserve=args.reserve,
            results_dir=out_results,
            schedule_use_instructions=not legacy,
            results_stem=split_stem,
        )
        _print_summary(model, split_set, rows)

    generate_report(
        primary_model=models[0],
        results_dir=out_results,
        report_path=out_report,
        legacy_schedule=legacy,
        split_path=report_split_path,
        split_stem=split_stem,
    )
    print(f"Wrote {out_report}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
