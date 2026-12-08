from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.quota import QuotaTracker, quota_day


def test_quota_day_pacific_spring_dst_boundary() -> None:
    # 2026-03-08 is the 2nd Sunday of March (DST starts at 02:00 PST = 10:00 UTC).
    assert quota_day(datetime(2026, 3, 8, 7, 59, tzinfo=timezone.utc)) == "2026-03-07"
    assert quota_day(datetime(2026, 3, 8, 8, 0, tzinfo=timezone.utc)) == "2026-03-08"
    assert quota_day(datetime(2026, 3, 8, 10, 30, tzinfo=timezone.utc)) == "2026-03-08"
    # After spring forward (PDT = UTC-7), midnight Pacific is 07:00 UTC.
    assert quota_day(datetime(2026, 3, 9, 6, 59, tzinfo=timezone.utc)) == "2026-03-08"
    assert quota_day(datetime(2026, 3, 9, 7, 0, tzinfo=timezone.utc)) == "2026-03-09"


def test_quota_day_pacific_fall_dst_boundary() -> None:
    # 2026-11-01 is the 1st Sunday of November (DST ends at 02:00 PDT = 09:00 UTC).
    assert quota_day(datetime(2026, 11, 1, 6, 59, tzinfo=timezone.utc)) == "2026-10-31"
    assert quota_day(datetime(2026, 11, 1, 7, 0, tzinfo=timezone.utc)) == "2026-11-01"
    assert quota_day(datetime(2026, 11, 1, 8, 30, tzinfo=timezone.utc)) == "2026-11-01"
    assert quota_day(datetime(2026, 11, 1, 9, 30, tzinfo=timezone.utc)) == "2026-11-01"
    # After fall back (PST = UTC-8), midnight Pacific is 08:00 UTC.
    assert quota_day(datetime(2026, 11, 2, 7, 30, tzinfo=timezone.utc)) == "2026-11-01"
    assert quota_day(datetime(2026, 11, 2, 8, 0, tzinfo=timezone.utc)) == "2026-11-02"


def test_quota_day_naive_treated_as_utc_and_aware_converted() -> None:
    naive = datetime(2026, 7, 15, 6, 30)  # 23:30 PDT on July 14
    assert quota_day(naive) == "2026-07-14"

    # 2026-07-15 09:30+02:00 == 2026-07-15 07:30 UTC == 00:30 PDT on July 15
    aware = datetime(2026, 7, 15, 9, 30, tzinfo=timezone(timedelta(hours=2)))
    assert quota_day(aware) == "2026-07-15"


def test_record_remaining_and_persistence(tmp_path: Path) -> None:
    qpath = tmp_path / "quota.json"
    tracker = QuotaTracker(path=qpath, limit=20, day_fn=lambda: "2026-12-08")

    assert tracker.used("gemini-3.5-flash") == 0
    assert tracker.remaining("gemini-3.5-flash") == 20
    assert tracker.is_available("gemini-3.5-flash") is True

    tracker.record("gemini-3.5-flash")
    tracker.record("gemini-3.5-flash")
    assert tracker.used("gemini-3.5-flash") == 2
    assert tracker.remaining("gemini-3.5-flash") == 18

    # Reload from disk in a fresh instance.
    reloaded = QuotaTracker(path=qpath, limit=20, day_fn=lambda: "2026-12-08")
    assert reloaded.used("gemini-3.5-flash") == 2
    assert reloaded.remaining("gemini-3.5-flash") == 18

    data = json.loads(qpath.read_text(encoding="utf-8"))
    assert data == {
        "day": "2026-12-08",
        "used": {"gemini-3.5-flash": 2},
        "exhausted": {},
    }


def test_resets_automatically_on_new_day(tmp_path: Path) -> None:
    qpath = tmp_path / "quota.json"
    current_day = {"value": "2026-12-08"}
    tracker = QuotaTracker(path=qpath, limit=20, day_fn=lambda: current_day["value"])

    tracker.record("gemini-3.5-flash")
    tracker.mark_exhausted("gemini-3.5-flash-lite")
    assert tracker.used("gemini-3.5-flash") == 1
    assert tracker.is_available("gemini-3.5-flash-lite") is False

    # Advance to next Pacific day on the same tracker instance.
    current_day["value"] = "2026-12-09"
    assert tracker.used("gemini-3.5-flash") == 0
    assert tracker.remaining("gemini-3.5-flash") == 20
    assert tracker.is_available("gemini-3.5-flash-lite") is True

    # A new instance loading yesterday's file also starts fresh.
    reloaded = QuotaTracker(path=qpath, limit=20, day_fn=lambda: "2026-12-09")
    assert reloaded.used("gemini-3.5-flash") == 0
    assert reloaded.is_available("gemini-3.5-flash-lite") is True


def test_reserve_logic(tmp_path: Path) -> None:
    qpath = tmp_path / "quota.json"
    tracker = QuotaTracker(path=qpath, limit=20, day_fn=lambda: "2026-12-08")

    for _ in range(14):
        tracker.record("gemini-3.5-flash")
    assert tracker.remaining("gemini-3.5-flash") == 6
    assert tracker.is_available("gemini-3.5-flash", reserve=5) is True

    tracker.record("gemini-3.5-flash")
    assert tracker.remaining("gemini-3.5-flash") == 5
    assert tracker.is_available("gemini-3.5-flash", reserve=5) is False
    assert tracker.is_available("gemini-3.5-flash", reserve=0) is True

    for _ in range(5):
        tracker.record("gemini-3.5-flash")
    assert tracker.remaining("gemini-3.5-flash") == 0
    assert tracker.is_available("gemini-3.5-flash", reserve=0) is False


def test_exhausted_flag(tmp_path: Path) -> None:
    qpath = tmp_path / "quota.json"
    tracker = QuotaTracker(path=qpath, limit=20, day_fn=lambda: "2026-12-08")

    tracker.mark_exhausted("gemini-3.5-flash")
    assert tracker.is_available("gemini-3.5-flash") is False
    assert tracker.remaining("gemini-3.5-flash") == 0
    assert tracker.is_available("gemini-3.5-flash-lite") is True

    reloaded = QuotaTracker(path=qpath, limit=20, day_fn=lambda: "2026-12-08")
    assert reloaded.is_available("gemini-3.5-flash") is False


@pytest.mark.parametrize(
    "bad_content",
    [
        "{not valid json",
        "[]",
        '{"day": "2026-12-08", "used": "oops", "exhausted": {}}',
        '{"day": "2026-12-08", "used": {"m": "nan"}, "exhausted": {}}',
    ],
)
def test_corrupt_file_recovery(tmp_path: Path, bad_content: str) -> None:
    qpath = tmp_path / "quota.json"
    qpath.write_text(bad_content, encoding="utf-8")

    tracker = QuotaTracker(path=qpath, limit=20, day_fn=lambda: "2026-12-08")
    assert tracker.used("gemini-3.5-flash") == 0
    assert tracker.remaining("gemini-3.5-flash") == 20
    assert tracker.is_available("gemini-3.5-flash") is True

    tracker.record("gemini-3.5-flash")
    saved = json.loads(qpath.read_text(encoding="utf-8"))
    assert saved["day"] == "2026-12-08"
    assert saved["used"]["gemini-3.5-flash"] == 1


def test_per_model_daily_limits_from_table(tmp_path):
    tracker = QuotaTracker(path=tmp_path / "q.json", day_fn=lambda: "2026-12-08")
    assert tracker.daily_limit("gemini-3.5-flash-lite") == 500
    assert tracker.daily_limit("gemini-3.8-flash") == 20
    assert tracker.daily_limit("gemini-unknown") == 20
    assert tracker.rpm("gemini-3.5-flash-lite") == 15
    assert tracker.remaining("gemini-3.5-flash-lite") == 500


def test_explicit_limit_overrides_table(tmp_path):
    tracker = QuotaTracker(path=tmp_path / "q.json", limit=3, day_fn=lambda: "2026-12-08")
    assert tracker.daily_limit("gemini-3.5-flash-lite") == 3


def test_wait_for_rpm_sleeps_after_limit_in_a_minute(tmp_path):
    now = {"t": 1000.0}
    tracker = QuotaTracker(
        path=tmp_path / "q.json", day_fn=lambda: "2026-12-08", clock=lambda: now["t"]
    )
    sleeps = []
    for _ in range(5):
        assert tracker.wait_for_rpm("gemini-3.8-flash", sleeps.append) == 0
        now["t"] += 1
    waited = tracker.wait_for_rpm("gemini-3.8-flash", sleeps.append)
    assert waited == pytest.approx(55.5)
    assert sleeps == [pytest.approx(55.5)]
    now["t"] += 120
    assert tracker.wait_for_rpm("gemini-3.8-flash", sleeps.append) == 0
