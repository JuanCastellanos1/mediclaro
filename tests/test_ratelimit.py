from fastapi.testclient import TestClient

from app import ratelimit
from app.main import app
from app.ratelimit import Limit, RateLimiter, client_address


def test_client_address_ignores_forwarded_for_without_trusted_proxies():
    assert client_address("10.0.0.1", "1.2.3.4", 0) == "10.0.0.1"


def test_client_address_takes_entry_added_by_trusted_proxy_not_client_supplied():
    # The client forged "6.6.6.6"; the proxy appended the real address.
    assert client_address("10.0.0.1", "6.6.6.6, 203.0.113.7", 1) == "203.0.113.7"
    assert client_address("10.0.0.1", "6.6.6.6, 203.0.113.7, 10.0.0.9", 2) == "203.0.113.7"
    # Fewer entries than trusted hops: fall back to the socket address.
    assert client_address("10.0.0.1", "203.0.113.7", 2) == "10.0.0.1"


def test_per_client_window_and_global_cap():
    now = [0.0]
    limiter = RateLimiter({"scan": Limit(per_client=2, global_limit=3, window_s=100)}, clock=lambda: now[0])
    assert limiter.check("scan", "a") is None
    assert limiter.check("scan", "a") is None
    assert limiter.check("scan", "a") == "client"
    assert limiter.check("scan", "b") is None
    assert limiter.check("scan", "c") == "global"
    now[0] = 101.0  # per-client window passed, global (24 h) window not
    assert limiter.check("scan", "a") == "global"


def test_sixth_scan_in_an_hour_gets_the_limit_page(monkeypatch):
    monkeypatch.setattr(
        ratelimit, "limiter", RateLimiter({"scan": Limit(5, 300, 3600), "alerts": Limit(10, 100, 3600)})
    )
    client = TestClient(app)
    for _ in range(5):
        resp = client.post("/analizar")
        assert resp.status_code != 429
    blocked = client.post("/analizar")
    assert blocked.status_code == 429
    assert "Espere un momento" in blocked.text
    assert "Información, no consejo médico." in blocked.text
    assert blocked.headers["retry-after"] == "3600"
    # Other pages are not limited.
    assert client.get("/").status_code == 200


def test_edge_client_ip_header_beats_forged_forwarded_for(monkeypatch):
    monkeypatch.setenv("MEDICLARO_CLIENT_IP_HEADER", "true-client-ip")
    monkeypatch.setattr(
        ratelimit, "limiter", RateLimiter({"scan": Limit(2, 300, 3600), "alerts": Limit(10, 100, 3600)})
    )
    client = TestClient(app)
    codes = [
        client.post("/analizar", headers={"True-Client-IP": "203.0.113.7", "X-Forwarded-For": f"6.6.6.{i}"}).status_code
        for i in range(3)
    ]
    assert codes[:2] != [429, 429] and codes[2] == 429
