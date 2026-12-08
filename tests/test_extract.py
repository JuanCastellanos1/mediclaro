from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from google.genai import errors, types as genai_types

import app.extract as extract_mod
from app.extract import (
    ExtractionError,
    ImageInput,
    build_contents,
    extract,
)
from app.schemas import ExtractionResult


def _field(
    value: str | None = None,
    confidence: str = "high",
    unreadable: bool = False,
) -> dict[str, Any]:
    return {
        "value": value,
        "confidence": confidence,
        "unreadable": unreadable,
    }


def _valid_payload(
    *,
    prescription_image_index: int | None = 0,
    dose_field: dict[str, Any] | None = None,
    boxes: list[dict[str, Any]] | None = None,
) -> str:
    if boxes is None:
        boxes = [
            {
                "image_index": 1,
                "brand_name": _field("Losartán MK"),
                "active_ingredient": _field("Losartán potásico"),
                "strength": _field("50 mg"),
                "form": _field("tableta"),
                "units_per_box": _field("30"),
                "registro_sanitario": _field("INVIMA 2019M-0012345"),
                "lab": _field("Tecnoquímicas"),
            }
        ]
    data = {
        "prescription_image_index": prescription_image_index,
        "prescription_lines": [
            {
                "line_no": 1,
                "name_as_written": _field("Losartán 50 mg"),
                "active_ingredient": _field(None, "high", False),
                "strength": _field("50 mg"),
                "form": _field("tableta"),
                "dose": dose_field if dose_field is not None else _field("1 tableta"),
                "frequency": _field("cada 12 horas"),
                "duration": _field("30 días"),
                "instructions": _field("con comidas"),
            }
        ],
        "boxes": boxes,
        "unusable_images": [],
    }
    return json.dumps(data, ensure_ascii=False)


def _make_response(
    text: str | None,
    *,
    finish_reason: str = "STOP",
    block_reason: Any = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        text=text,
        candidates=[
            SimpleNamespace(finish_reason=SimpleNamespace(name=finish_reason))
        ],
        prompt_feedback=SimpleNamespace(block_reason=block_reason),
    )


def _make_api_error(code: int, status: str = "UNAVAILABLE") -> errors.APIError:
    payload = {"error": {"code": code, "message": f"HTTP {code}", "status": status}}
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
        if not self._outcomes:
            raise AssertionError("FakeClient ran out of scripted outcomes")
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _sample_images() -> list[ImageInput]:
    return [
        ImageInput(data=b"\xff\xd8\xffimage0", mime_type="image/jpeg"),
        ImageInput(data=b"\x89PNGimage1", mime_type="image/png"),
    ]


def test_happy_path_returns_extraction_result_and_default_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(extract_mod, "DEFAULT_MODEL", "gemini-3.8-flash")
    client = FakeClient([_make_response(_valid_payload())])
    sleeps: list[float] = []

    result, model_used = extract(_sample_images(), client=client, sleep=sleeps.append)

    assert isinstance(result, ExtractionResult)
    assert model_used == "gemini-3.8-flash"
    assert client.called_models == ["gemini-3.8-flash"]
    assert sleeps == []
    assert result.prescription_image_index == 0
    assert result.prescription_lines[0].name_as_written.value == "Losartán 50 mg"
    assert len(result.boxes) == 1


def test_unreadable_field_with_value_is_forced_to_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(extract_mod, "DEFAULT_MODEL", "gemini-3.8-flash")
    payload = _valid_payload(
        dose_field=_field("2 tabletas", confidence="low", unreadable=True)
    )
    client = FakeClient([_make_response(payload)])

    result, _ = extract(_sample_images(), client=client, sleep=lambda _: None)

    dose = result.prescription_lines[0].dose
    assert dose.unreadable is True
    assert dose.value is None


def test_503_four_times_falls_back_to_next_model_with_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(extract_mod, "DEFAULT_MODEL", "gemini-3.8-flash")
    client = FakeClient(
        [
            _make_api_error(503),
            _make_api_error(503),
            _make_api_error(503),
            _make_api_error(503),
            _make_response(_valid_payload()),
        ]
    )
    sleeps: list[float] = []

    result, model_used = extract(_sample_images(), client=client, sleep=sleeps.append)

    assert isinstance(result, ExtractionResult)
    assert model_used == "gemini-3.7-flash"
    assert sleeps == [2, 4, 8]
    assert client.called_models == [
        "gemini-3.8-flash",
        "gemini-3.8-flash",
        "gemini-3.8-flash",
        "gemini-3.8-flash",
        "gemini-3.7-flash",
    ]


def test_finish_reason_safety_raises_extraction_error() -> None:
    client = FakeClient([_make_response(_valid_payload(), finish_reason="SAFETY")])

    with pytest.raises(ExtractionError) as exc_info:
        extract(_sample_images(), client=client, sleep=lambda _: None)

    assert exc_info.value.user_message == "No pudimos leer esta imagen, intente de nuevo"
    assert exc_info.value.reason == "finish_SAFETY"


def test_malformed_json_raises_invalid_json_error() -> None:
    client = FakeClient([_make_response("{not valid json")])

    with pytest.raises(ExtractionError) as exc_info:
        extract(_sample_images(), client=client, sleep=lambda _: None)

    assert exc_info.value.reason == "invalid_json"
    assert exc_info.value.user_message == "No pudimos leer esta imagen, intente de nuevo"


def test_build_contents_puts_image_parts_first_and_ends_with_index_text() -> None:
    images = _sample_images()
    contents = build_contents(images)

    assert len(contents) == 3
    assert isinstance(contents[0], genai_types.Part)
    assert isinstance(contents[1], genai_types.Part)
    assert contents[0].inline_data.data == images[0].data
    assert contents[0].inline_data.mime_type == "image/jpeg"
    assert contents[1].inline_data.data == images[1].data
    assert contents[1].inline_data.mime_type == "image/png"
    assert contents[-1] == "Imagen 0\nImagen 1"


def test_out_of_range_box_image_index_is_dropped() -> None:
    payload = _valid_payload(
        boxes=[
            {
                "image_index": 1,
                "brand_name": _field("Valid Box"),
                "active_ingredient": _field("Losartán"),
                "strength": _field("50 mg"),
                "form": _field("tableta"),
                "units_per_box": _field("30"),
                "registro_sanitario": _field("INVIMA 2019M-0012345"),
                "lab": _field("MK"),
            },
            {
                "image_index": 5,
                "brand_name": _field("Ghost Box"),
                "active_ingredient": _field("Metformina"),
                "strength": _field("850 mg"),
                "form": _field("tableta"),
                "units_per_box": _field("30"),
                "registro_sanitario": _field("INVIMA 2020M-0099999"),
                "lab": _field("Genfar"),
            },
        ]
    )
    client = FakeClient([_make_response(payload)])

    result, _ = extract(_sample_images(), client=client, sleep=lambda _: None)

    assert len(result.boxes) == 1
    assert result.boxes[0].image_index == 1
    assert result.boxes[0].brand_name.value == "Valid Box"


def test_persistent_429_raises_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract_mod, "DEFAULT_MODEL", "gemini-3.8-flash")
    client = FakeClient(
        [
            _make_api_error(429, status="RESOURCE_EXHAUSTED"),
            _make_api_error(429, status="RESOURCE_EXHAUSTED"),
            _make_api_error(429, status="RESOURCE_EXHAUSTED"),
            _make_api_error(429, status="RESOURCE_EXHAUSTED"),
        ]
    )
    sleeps: list[float] = []

    with pytest.raises(ExtractionError) as exc_info:
        extract(_sample_images(), client=client, sleep=sleeps.append)

    assert exc_info.value.reason == "rate_limited"
    assert exc_info.value.user_message == "No pudimos leer esta imagen, intente de nuevo"
    assert sleeps == [2, 4, 8]
    assert client.called_models == ["gemini-3.8-flash"] * 4
