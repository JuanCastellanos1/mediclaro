from __future__ import annotations

import time
from types import SimpleNamespace

from app.fda import (
    LabelInfo,
    dailymed_url,
    get_label,
    matching_quotes,
    quotes_for_pair,
)


def _fake_response(payload: dict, status_code: int = 200) -> SimpleNamespace:
    return SimpleNamespace(status_code=status_code, json=lambda: payload)


def test_matching_quotes_direct_and_class_terms():
    text = (
        "General dosing information for adults. "
        "Concomitant use of warfarin with NSAIDs may increase the risk of serious gastrointestinal bleeding. "
        "Another unrelated paragraph about storage at room temperature. "
        "Patients taking ibuprofen should be monitored closely for signs of bleeding. "
        "Nonsteroidal anti-inflammatory agents can also affect platelet function. "
        "Additional mention of NSAIDs in a fourth separate sentence that should exceed the limit of three."
    )

    quotes = matching_quotes(text, "Ibuprofen")
    assert 1 <= len(quotes) <= 3
    assert all(len(q) <= 400 for q in quotes)
    assert any("NSAIDs" in q for q in quotes)
    assert any("ibuprofen" in q.lower() for q in quotes)


def test_matching_quotes_caps_long_flattened_table_and_handles_no_match():
    long_text = ("A" * 350) + " NSAIDs increase bleeding risk " + ("B" * 350)
    quotes = matching_quotes(long_text, "ibuprofen")
    assert len(quotes) == 1
    assert len(quotes[0]) <= 400
    assert "NSAIDs" in quotes[0]

    assert matching_quotes("No relevant interaction text here.", "metformin") == []


def test_get_label_picks_matching_generic_with_salt_and_prefers_drug_interactions(tmp_path):
    cache_file = tmp_path / "cache.db"
    calls: list[dict] = []

    canned = {
        "results": [
            {
                "set_id": "wrong-drug",
                "openfda": {"generic_name": ["ASPIRIN"]},
                "drug_interactions": ["Should not be picked."],
            },
            {
                "set_id": "warfarin-no-di",
                "openfda": {"generic_name": ["WARFARIN SODIUM"]},
                "warnings": ["General warning only."],
            },
            {
                "set_id": "warfarin-with-di",
                "openfda": {"generic_name": ["WARFARIN SODIUM"]},
                "drug_interactions": ["NSAIDs increase the risk of bleeding."],
                "warnings_and_cautions": ["Monitor INR frequently."],
            },
        ]
    }

    def fake_get(url, *, params=None, headers=None, timeout=None):
        calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        return _fake_response(canned)

    info = get_label("Warfarin", cache_path=cache_file, http_get=fake_get)
    assert info is not None
    assert info.generic_name == "WARFARIN SODIUM"
    assert info.set_id == "warfarin-with-di"
    assert "NSAIDs increase the risk of bleeding." in info.text
    assert dailymed_url(info.set_id).endswith("setid=warfarin-with-di")
    assert len(calls) == 1
    assert calls[0]["params"]["search"] == 'openfda.generic_name:"warfarin"'

    # Second call hits SQLite cache without calling http_get again.
    info_cached = get_label("Warfarin", cache_path=cache_file, http_get=fake_get)
    assert info_cached == info
    assert len(calls) == 1


def test_get_label_network_error_returns_none_and_does_not_cache(tmp_path):
    cache_file = tmp_path / "cache.db"
    attempts = 0

    def flaky_get(url, *, params=None, headers=None, timeout=None):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("network down")
        return _fake_response(
            {
                "results": [
                    {
                        "set_id": "set-1",
                        "openfda": {"generic_name": ["WARFARIN SODIUM"]},
                        "drug_interactions": ["Bleeding risk with NSAIDs."],
                    }
                ]
            }
        )

    assert get_label("warfarin", cache_path=cache_file, http_get=flaky_get) is None
    info = get_label("warfarin", cache_path=cache_file, http_get=flaky_get)
    assert info is not None
    assert info.set_id == "set-1"
    assert attempts == 2


def test_get_label_skips_forbidden_chars_and_expired_deadline(tmp_path):
    cache_file = tmp_path / "cache.db"
    called = False

    def should_not_call(*args, **kwargs):
        nonlocal called
        called = True
        return _fake_response({})

    assert get_label("warfarin; DROP TABLE", cache_path=cache_file, http_get=should_not_call) is None
    assert get_label("warfarin/123", cache_path=cache_file, http_get=should_not_call) is None
    assert not called

    expired = time.monotonic() - 1.0
    assert (
        get_label(
            "warfarin",
            cache_path=cache_file,
            http_get=should_not_call,
            deadline=expired,
        )
        is None
    )
    assert not called


def test_quotes_for_pair_falls_back_to_second_drug_label(tmp_path):
    cache_file = tmp_path / "cache.db"

    def fake_get(url, *, params=None, headers=None, timeout=None):
        search = params["search"]
        if '"ibuprofen"' in search:
            return _fake_response(
                {
                    "results": [
                        {
                            "set_id": "ibu-1",
                            "openfda": {"generic_name": ["IBUPROFEN"]},
                            "drug_interactions": [
                                "Anticoagulants such as warfarin have a synergistic effect on bleeding."
                            ],
                        }
                    ]
                }
            )
        return _fake_response({}, status_code=404)

    quotes, label = quotes_for_pair(
        "Warfarin", "Ibuprofen", cache_path=cache_file, http_get=fake_get
    )
    assert label is not None
    assert label.set_id == "ibu-1"
    assert len(quotes) == 1
    assert "warfarin" in quotes[0].lower()


def test_pick_label_prefers_single_ingredient_over_combination():
    from app.fda import _pick_label

    results = [
        {
            "openfda": {"generic_name": ["SITAGLIPTIN AND METFORMIN HYDROCHLORIDE"]},
            "set_id": "combo",
            "drug_interactions": ["Sitagliptin text."],
        },
        {
            "openfda": {"generic_name": ["METFORMIN HYDROCHLORIDE"]},
            "set_id": "single",
            "warnings": ["Metformin text."],
        },
    ]
    assert _pick_label(results, "metformin").set_id == "single"


def test_matching_quotes_skips_drug_name_lists():
    from app.fda import matching_quotes

    table = (
        "Anticoagulants heparin, lepirudin Antiplatelet Agents aspirin, cilostazol, clopidogrel, "
        "dipyridamole, prasugrel, ticlopidine Non-steroidal Anti-Inflammatory Agents celecoxib, "
        "diclofenac, diflunisal, fenoprofen, ibuprofen, indomethacin, ketoprofen, naproxen. "
    )
    prose = "Concomitant use of ibuprofen and warfarin may increase the risk of serious bleeding. "
    assert matching_quotes(table, "ibuprofen") == []
    quotes = matching_quotes(table + "x " * 150 + prose, "ibuprofen")
    assert quotes and all("serious bleeding" in q for q in quotes)
