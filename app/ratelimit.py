"""Per-client and global request limits for the routes that spend Gemini quota.

The public demo runs on the Gemini free tier. Without a limit, one visitor (or
a script) could use up the day's reads in minutes. The limits are in memory:
a restart clears them, which is acceptable for a demo; Google's own daily
quota still applies on top (see app/quota.py).

Client address: behind a reverse proxy (Hugging Face Spaces, Render) every
request comes from the proxy, so the address is taken from X-Forwarded-For.
Only the entries added by trusted proxies are believed: with
MEDICLARO_TRUSTED_PROXIES=N the client is the N-th address from the right.
The left part of the header is written by the client and can be forged, so it
is never used. With 0 (the default, local runs) the socket address is used.
MEDICLARO_CLIENT_IP_HEADER names an edge header (e.g. true-client-ip on Render)
that takes precedence when present.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Limit:
    per_client: int
    global_limit: int
    window_s: float


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


# Scans read photos (one Gemini call each, sometimes a retry); alert pages make
# at most one Gemini call. Global limits stay under Flash Lite's 500 reads/day.
LIMITS: dict[str, Limit] = {
    "scan": Limit(
        per_client=_env_int("MEDICLARO_SCANS_PER_HOUR", 5),
        global_limit=_env_int("MEDICLARO_SCANS_PER_DAY", 300),
        window_s=3600.0,
    ),
    "alerts": Limit(
        per_client=_env_int("MEDICLARO_ALERTS_PER_HOUR", 10),
        global_limit=_env_int("MEDICLARO_ALERTS_PER_DAY", 100),
        window_s=3600.0,
    ),
}
_GLOBAL_WINDOW_S = 24 * 3600.0
_MAX_TRACKED_CLIENTS = 10_000


def trusted_proxies() -> int:
    return _env_int("MEDICLARO_TRUSTED_PROXIES", 0)


def client_ip_header() -> str | None:
    """A header set by the platform's edge that holds the real client address.

    On Render, Cloudflare sits in front of every service and sets True-Client-IP;
    Render's own proxy appends to a client-supplied X-Forwarded-For instead of
    replacing it, so that header can be forged there.
    """
    value = os.environ.get("MEDICLARO_CLIENT_IP_HEADER", "").strip().lower()
    return value or None


def client_address(peer: str | None, forwarded_for: str | None, hops: int) -> str:
    """Return the client address, believing only the last `hops` X-Forwarded-For entries."""
    if hops > 0 and forwarded_for:
        entries = [part.strip() for part in forwarded_for.split(",") if part.strip()]
        if len(entries) >= hops:
            return entries[-hops]
    return peer or "unknown"


class RateLimiter:
    def __init__(self, limits: dict[str, Limit], clock: Callable[[], float] = time.monotonic):
        self._limits = limits
        self._clock = clock
        self._lock = threading.Lock()
        self._per_client: dict[tuple[str, str], deque[float]] = {}
        self._global: dict[str, deque[float]] = {name: deque() for name in limits}

    @staticmethod
    def _trim(stamps: deque[float], cutoff: float) -> None:
        while stamps and stamps[0] <= cutoff:
            stamps.popleft()

    def check(self, bucket: str, client: str) -> str | None:
        """Record one request. Return None if allowed, else "client" or "global"."""
        limit = self._limits[bucket]
        now = self._clock()
        with self._lock:
            global_stamps = self._global[bucket]
            self._trim(global_stamps, now - _GLOBAL_WINDOW_S)
            if limit.global_limit and len(global_stamps) >= limit.global_limit:
                return "global"

            key = (bucket, client)
            stamps = self._per_client.get(key)
            if stamps is None:
                if len(self._per_client) >= _MAX_TRACKED_CLIENTS:
                    self._evict_idle(now)
                stamps = self._per_client.setdefault(key, deque())
            self._trim(stamps, now - limit.window_s)
            if limit.per_client and len(stamps) >= limit.per_client:
                return "client"

            stamps.append(now)
            global_stamps.append(now)
            return None

    def _evict_idle(self, now: float) -> None:
        for key in list(self._per_client):
            stamps = self._per_client[key]
            self._trim(stamps, now - self._limits[key[0]].window_s)
            if not stamps:
                del self._per_client[key]
        if len(self._per_client) >= _MAX_TRACKED_CLIENTS:
            # Still full of active clients: drop the oldest entry.
            oldest = min(self._per_client, key=lambda k: self._per_client[k][-1])
            del self._per_client[oldest]

    def reset(self) -> None:
        with self._lock:
            self._per_client.clear()
            for stamps in self._global.values():
                stamps.clear()


limiter = RateLimiter(LIMITS)
