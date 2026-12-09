from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from google.genai import errors

from app import extract
from app.explain import EXPLAIN_TIMEOUT_MS, explain_pairs
from app.interactions import Interaction, InteractionReport, Medicine
from app.quota import QuotaTracker


def _make_response(text: str, finish_reason: str = "STOP") -> SimpleNamespace:
    return SimpleNamespace(
        text=text,
        candidates=[
            SimpleNamespace(finish_reason=SimpleNamespace(name=finish_reason))
        ],
        prompt_feedback=SimpleNamespace(block_reason=None),
    )


def _make_api_error(code: int, message: str = "quota exceeded") -> errors.APIError:
    payload = {
        "error": {
            "code": code,
            "message": message,
            "status": "RESOURCE_EXHAUSTED" if code == 429 else "UNAVAILABLE",
        }
    }
    if code >= 500:
        return errors.ServerError(code, payload)
    return errors.ClientError(code, payload)


class FakeClient:
    def __init__(self, outcomes: list[Any]) -> None:
        self._outcomes = list(outcomes)
        self.called_models: list[str] = []
        self.models = SimpleNamespace(generate_content=self._generate_content)

    def _generate_content(self, *, model: str, contents: Any, config: Any) -> Any:
        self.called_models.append(model)
        self.last_config = config
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _warfarin_ibuprofen_report() -> InteractionReport:
    warfarin = Medicine("Warfarina", 1, "warfarina")
    ibuprofen = Medicine("Ibuprofeno", 2, "ibuprofeno")
    alert = Interaction(
        a=warfarin,
        b=ibuprofen,
        drug_a="Warfarin",
        drug_b="Ibuprofen",
        level="Major",
        level_es="GRAVE",
        text_es="Base text.",
    )
    return InteractionReport(
        alerts=[alert],
        unclassified=[],
        not_found=[],
        checked_pairs=1,
        _drug_names=frozenset({"Warfarin", "Ibuprofen", "Metformin", "Losartan"}),
    )


def _sample_pairs() -> list[dict[str, Any]]:
    return [
        {
            "pair_id": "0",
            "medicamento_a": "Warfarina",
            "medicamento_b": "Ibuprofeno",
            "citas": [
                "Concomitant use of warfarin and NSAIDs increases the risk of serious bleeding."
            ],
        }
    ]


def test_explain_pairs_valid_response(tmp_path):
    quota = QuotaTracker(tmp_path / "quota.json")
    payload = json.dumps(
        [
            {
                "pair_id": "0",
                "que_pasa": "Tomar Warfarina junto con Ibuprofeno puede aumentar el riesgo de sangrado.",
                "que_hacer": "No deje de tomar sus medicamentos; consulte hoy a su médico o farmacéutico.",
            }
        ],
        ensure_ascii=False,
    )
    client = FakeClient([_make_response(payload)])
    result = explain_pairs(
        _sample_pairs(),
        _warfarin_ibuprofen_report(),
        client=client,
        quota=quota,
    )
    assert result == {
        "0": (
            "Tomar Warfarina junto con Ibuprofeno puede aumentar el riesgo de sangrado.",
            "No deje de tomar sus medicamentos; consulte hoy a su médico o farmacéutico.",
        )
    }
    assert len(client.called_models) == 1
    assert quota.used(client.called_models[0]) == 1


def test_explain_pairs_rejects_invented_drug_name_spanish_or_english(tmp_path):
    report = _warfarin_ibuprofen_report()

    for bad_text in (
        "Tomar Warfarina con Metformina aumenta el riesgo de sangrado.",
        "Tomar Warfarina con Metformin aumenta el riesgo de sangrado.",
    ):
        quota = QuotaTracker(tmp_path / f"quota_{hash(bad_text)}.json")
        payload = json.dumps(
            [
                {
                    "pair_id": "0",
                    "que_pasa": bad_text,
                    "que_hacer": "Consulte a su médico o farmacéutico.",
                }
            ],
            ensure_ascii=False,
        )
        client = FakeClient([_make_response(payload)])
        assert explain_pairs(_sample_pairs(), report, client=client, quota=quota) == {}


def test_explain_pairs_rejects_missing_or_extra_pair_id(tmp_path):
    report = _warfarin_ibuprofen_report()

    missing_payload = json.dumps([], ensure_ascii=False)
    extra_payload = json.dumps(
        [
            {
                "pair_id": "0",
                "que_pasa": "Warfarina e Ibuprofeno aumentan el riesgo de sangrado.",
                "que_hacer": "Consulte a su médico o farmacéutico.",
            },
            {
                "pair_id": "99",
                "que_pasa": "Extra.",
                "que_hacer": "Consulte a su médico.",
            },
        ],
        ensure_ascii=False,
    )

    for idx, payload in enumerate((missing_payload, extra_payload)):
        quota = QuotaTracker(tmp_path / f"quota_{idx}.json")
        client = FakeClient([_make_response(payload)])
        assert explain_pairs(_sample_pairs(), report, client=client, quota=quota) == {}


def test_explain_pairs_rejects_stop_taking_and_safety_claims(tmp_path):
    report = _warfarin_ibuprofen_report()

    bad_cases = [
        (
            "Warfarina e Ibuprofeno aumentan el sangrado.",
            "Deje de tomar el Ibuprofeno y hable con su médico.",
        ),
        (
            "Es seguro combinar Warfarina e Ibuprofeno en dosis bajas.",
            "Consulte a su farmacéutico.",
        ),
    ]
    for idx, (que_pasa, que_hacer) in enumerate(bad_cases):
        quota = QuotaTracker(tmp_path / f"quota_bad_{idx}.json")
        payload = json.dumps(
            [{"pair_id": "0", "que_pasa": que_pasa, "que_hacer": que_hacer}],
            ensure_ascii=False,
        )
        client = FakeClient([_make_response(payload)])
        assert explain_pairs(_sample_pairs(), report, client=client, quota=quota) == {}


def test_explain_pairs_marks_all_models_exhausted_on_per_day_429(tmp_path):
    quota = QuotaTracker(tmp_path / "quota.json")
    model_chain = extract._build_model_chain(None)
    outcomes = [
        _make_api_error(429, "Quota exceeded for GenerateRequestsPerDayPerProjectPerModel")
        for _ in model_chain
    ]
    client = FakeClient(outcomes)

    result = explain_pairs(
        _sample_pairs(),
        _warfarin_ibuprofen_report(),
        client=client,
        quota=quota,
    )
    assert result == {}
    assert client.called_models == model_chain
    for model_name in model_chain:
        assert not quota.is_available(model_name, 0)


def test_explain_pairs_skips_when_no_quotes(tmp_path):
    quota = QuotaTracker(tmp_path / "quota.json")
    client = FakeClient([])
    pairs = [
        {
            "pair_id": "0",
            "medicamento_a": "Warfarina",
            "medicamento_b": "Ibuprofeno",
            "citas": [],
        }
    ]
    assert explain_pairs(pairs, _warfarin_ibuprofen_report(), client=client, quota=quota) == {}
    assert client.called_models == []


import pytest  # noqa: E402

from app.explain import _passes_safety_rules  # noqa: E402


@pytest.mark.parametrize(
    "text",
    [
        "This combination is safe.",
        "It is safe to take them together.",
        "There is no risk.",
        "Stop taking warfarin.",
        "You should discontinue ibuprofen.",
        "Lower your dose of warfarin.",
        "Change the dosage before taking both.",
    ],
)
def test_english_guard_rejects_safety_claims_and_dose_changes(text):
    assert not _passes_safety_rules(text)


@pytest.mark.parametrize(
    "text",
    [
        "Taking them together can raise the risk of bleeding.",
        "Do not stop taking any medicine on your own; ask your pharmacist today.",
        "Never change your dose without asking your doctor.",
        "Ask your pharmacist or doctor about this combination.",
    ],
)
def test_english_guard_allows_plain_warnings(text):
    assert _passes_safety_rules(text)


def test_explain_pairs_sets_request_timeout(tmp_path):
    quota = QuotaTracker(tmp_path / "quota.json")
    client = FakeClient([_make_response("[]")])
    explain_pairs(_sample_pairs(), _warfarin_ibuprofen_report(), client=client, quota=quota)
    assert client.last_config.http_options.timeout == EXPLAIN_TIMEOUT_MS <= 8000


def test_explain_pairs_timeout_falls_back_to_base_alerts(tmp_path):
    quota = QuotaTracker(tmp_path / "quota.json")
    client = FakeClient([TimeoutError("read timed out")])
    assert explain_pairs(_sample_pairs(), _warfarin_ibuprofen_report(), client=client, quota=quota) == {}
