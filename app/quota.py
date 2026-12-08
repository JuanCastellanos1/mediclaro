from __future__ import annotations

import json
import os
import tempfile
import threading
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

QUOTA_PATH = Path(__file__).resolve().parent.parent / "data" / "quota.json"
DAILY_LIMIT = int(os.environ.get("MEDICLARO_DAILY_LIMIT") or "20")

_PST = timezone(timedelta(hours=-8))
_PDT = timezone(timedelta(hours=-7))


def _nth_sunday(year: int, month: int, n: int) -> date:
    first = date(year, month, 1)
    days_until_sunday = (6 - first.weekday()) % 7
    return first + timedelta(days=days_until_sunday + 7 * (n - 1))


def quota_day(now: datetime | None = None) -> str:
    """Return the current YYYY-MM-DD date in America/Los_Angeles without tzdata.

    Pacific Time is UTC-8 (PST), or UTC-7 (PDT) from the second Sunday of March
    at 02:00 local standard time (10:00 UTC) until the first Sunday of November
    at 02:00 local daylight time (09:00 UTC). Naive datetimes are treated as UTC.
    """
    if now is None:
        utc_now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        utc_now = now.replace(tzinfo=timezone.utc)
    else:
        utc_now = now.astimezone(timezone.utc)

    year = utc_now.year
    dst_start_day = _nth_sunday(year, 3, 2)
    dst_end_day = _nth_sunday(year, 11, 1)
    dst_start_utc = datetime(
        year, 3, dst_start_day.day, 10, 0, tzinfo=timezone.utc
    )
    dst_end_utc = datetime(
        year, 11, dst_end_day.day, 9, 0, tzinfo=timezone.utc
    )

    tz = _PDT if dst_start_utc <= utc_now < dst_end_utc else _PST
    return utc_now.astimezone(tz).date().isoformat()


class QuotaTracker:
    """Thread-safe daily per-model quota tracker backed by an atomic JSON file."""

    def __init__(
        self,
        path: str | os.PathLike[str] = QUOTA_PATH,
        limit: int = DAILY_LIMIT,
        *,
        day_fn: Callable[[], str] | None = None,
    ) -> None:
        self.path = Path(path)
        self.limit = int(limit)
        self._day_fn = day_fn
        self._lock = threading.Lock()
        self._state: dict[str, Any] = self._load_unlocked()

    def _current_day(self) -> str:
        if self._day_fn is not None:
            return self._day_fn()
        return quota_day()

    @staticmethod
    def _fresh_state(day: str) -> dict[str, Any]:
        return {"day": day, "used": {}, "exhausted": {}}

    def _load_unlocked(self) -> dict[str, Any]:
        today = self._current_day()
        if not self.path.exists():
            return self._fresh_state(today)
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, ValueError, TypeError):
            return self._fresh_state(today)

        if not isinstance(data, dict) or data.get("day") != today:
            return self._fresh_state(today)

        raw_used = data.get("used", {})
        raw_exhausted = data.get("exhausted", {})
        if not isinstance(raw_used, dict) or not isinstance(raw_exhausted, dict):
            return self._fresh_state(today)

        try:
            used = {str(k): int(v) for k, v in raw_used.items()}
            exhausted = {str(k): True for k, v in raw_exhausted.items() if v}
        except (ValueError, TypeError):
            return self._fresh_state(today)

        return {"day": today, "used": used, "exhausted": exhausted}

    def _ensure_today_unlocked(self) -> None:
        # Re-read every time: the web server and eval.py may run at once
        # and must share one count.
        self._state = self._load_unlocked()

    def _save_unlocked(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._state, ensure_ascii=False, indent=2)
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as fh:
                tmp_path = fh.name
                fh.write(payload)
                fh.flush()
            os.replace(tmp_path, self.path)
            tmp_path = None
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def used(self, model: str) -> int:
        with self._lock:
            self._ensure_today_unlocked()
            return int(self._state["used"].get(model, 0))

    def remaining(self, model: str) -> int:
        with self._lock:
            self._ensure_today_unlocked()
            if self._state["exhausted"].get(model):
                return 0
            return max(0, self.limit - int(self._state["used"].get(model, 0)))

    def record(self, model: str) -> int:
        with self._lock:
            self._ensure_today_unlocked()
            new_count = int(self._state["used"].get(model, 0)) + 1
            self._state["used"][model] = new_count
            self._save_unlocked()
            return new_count

    def mark_exhausted(self, model: str) -> None:
        with self._lock:
            self._ensure_today_unlocked()
            self._state["exhausted"][model] = True
            self._save_unlocked()

    def is_available(self, model: str, reserve: int = 0) -> bool:
        with self._lock:
            self._ensure_today_unlocked()
            if self._state["exhausted"].get(model):
                return False
            rem = max(0, self.limit - int(self._state["used"].get(model, 0)))
            return rem > reserve
