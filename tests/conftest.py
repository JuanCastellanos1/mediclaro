from __future__ import annotations

import pytest

from app import extract as extract_mod
from app.quota import QuotaTracker


@pytest.fixture(autouse=True)
def _isolated_quota(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    """Tests must never write the real data/quota.json (it counts real free-tier reads)."""
    path = tmp_path_factory.mktemp("quota") / "quota.json"
    monkeypatch.setattr(extract_mod, "_default_quota", QuotaTracker(path=path))
    yield
