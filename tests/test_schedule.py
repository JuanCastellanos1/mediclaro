from __future__ import annotations

from datetime import date, time

import pytest

from app.schedule import (
    ICS_DESCRIPTION,
    build_schedule,
    duration_days,
    parse_frequency,
    repair_line,
    to_ics,
)
from app.schemas import FieldValue, PrescriptionLine


def _fv(
    value: str | None,
    confidence: str = "high",
    unreadable: bool = False,
) -> FieldValue:
    return FieldValue(value=value, confidence=confidence, unreadable=unreadable)


def _make_line(
    line_no: int = 1,
    name: str | None = "LOSARTÁN",
    dose: str | None = "1 tableta",
    frequency: str | None = "cada 12 horas",
    duration: str | None = "30 días",
    instructions: str | None = None,
    strength: str | None = "50 mg",
) -> PrescriptionLine:
    return PrescriptionLine(
        line_no=line_no,
        name_as_written=_fv(name),
        active_ingredient=_fv(None),
        strength=_fv(strength),
        form=_fv("tableta"),
        dose=_fv(dose),
        frequency=_fv(frequency),
        duration=_fv(duration),
        instructions=_fv(instructions),
    )


def _fmt(times: list[time]) -> list[str]:
    return [t.strftime("%H:%M") for t in times]


SPEC_FREQUENCY_CASES: list[tuple[str, list[str]]] = [
    ("cada 8 horas", ["06:00", "14:00", "22:00"]),
    ("c/8h", ["06:00", "14:00", "22:00"]),
    ("cada 12 horas", ["08:00", "20:00"]),
    ("c/12h", ["08:00", "20:00"]),
    ("cada 24 horas", ["08:00"]),
    ("una vez al día", ["08:00"]),
    ("1 vez al día en la noche", ["20:00"]),
    ("dos veces al día", ["08:00", "20:00"]),
    ("tres veces al día", ["07:00", "13:00", "19:00"]),
    ("1-0-1", ["08:00", "20:00"]),
    ("1-1-1", ["07:00", "13:00", "19:00"]),
    ("0-0-1", ["20:00"]),
    ("en ayunas", ["06:00"]),
    ("antes de dormir", ["21:00"]),
    ("cada 6 horas", ["06:00", "12:00", "18:00", "00:00"]),
]


@pytest.mark.parametrize("raw_input,expected", SPEC_FREQUENCY_CASES)
def test_parse_frequency_spec_table(raw_input: str, expected: list[str]) -> None:
    parsed = parse_frequency(raw_input)
    assert _fmt(parsed.times) == expected
    assert parsed.prn is False
    assert parsed.needs_review is False
    assert parsed.reason is None
    if raw_input == "en ayunas":
        assert "ayunas" in parsed.tags
    else:
        assert parsed.tags == []


def test_parse_frequency_wake_shift() -> None:
    parsed_8h = parse_frequency("cada 8 horas", wake=time(7, 0))
    assert _fmt(parsed_8h.times) == ["07:00", "15:00", "23:00"]

    parsed_101 = parse_frequency("1-0-1", wake=time(5, 0))
    assert _fmt(parsed_101.times) == ["07:00", "19:00"]


@pytest.mark.parametrize(
    "variant,expected",
    [
        ("c/ 8 h", ["06:00", "14:00", "22:00"]),
        ("Cada 8 Hrs.", ["06:00", "14:00", "22:00"]),
        ("1 - 1 - 1", ["07:00", "13:00", "19:00"]),
        ("2 veces al día", ["08:00", "20:00"]),
        ("1 vez diaria", ["08:00"]),
        ("3 veces al dia", ["07:00", "13:00", "19:00"]),
        ("1 - 0 - 1", ["08:00", "20:00"]),
    ],
)
def test_parse_frequency_variants(variant: str, expected: list[str]) -> None:
    parsed = parse_frequency(variant)
    assert _fmt(parsed.times) == expected
    assert parsed.needs_review is False
    assert parsed.prn is False


@pytest.mark.parametrize(
    "raw_input,expected",
    [
        ("1 tableta cada 12 horas", ["08:00", "20:00"]),
        ("Tomar 1 cada 8 horas por 5 días", ["06:00", "14:00", "22:00"]),
        ("dos veces al día antes de las comidas", ["08:00", "20:00"]),
        ("cada 8 horas.", ["06:00", "14:00", "22:00"]),
        ("cada ocho horas", ["06:00", "14:00", "22:00"]),
        ("cada doce horas", ["08:00", "20:00"]),
        ("cada seis horas", ["06:00", "12:00", "18:00", "00:00"]),
        ("cada veinticuatro horas", ["08:00"]),
    ],
)
def test_parse_frequency_embedded_phrases_and_number_words(
    raw_input: str, expected: list[str]
) -> None:
    parsed = parse_frequency(raw_input)
    assert _fmt(parsed.times) == expected
    assert parsed.needs_review is False
    assert parsed.prn is False
    assert parsed.reason is None


def test_parse_frequency_pattern_with_ayunas_tag() -> None:
    parsed = parse_frequency("una vez al día en ayunas")
    assert _fmt(parsed.times) == ["06:00"]  # fasting = on waking
    assert parsed.tags == ["ayunas"]
    assert parsed.prn is False
    assert parsed.needs_review is False
    assert parsed.reason is None


@pytest.mark.parametrize(
    "raw_input",
    ["cada 24 horas en la noche", "una vez al día por la noche", "1 vez al dia en las noches"],
)
def test_once_daily_night_qualifier(raw_input: str) -> None:
    assert _fmt(parse_frequency(raw_input).times) == ["20:00"]


def test_parse_frequency_ambiguous_multiple_patterns() -> None:
    parsed = parse_frequency("cada 8 horas o cada 12 horas")
    assert parsed.times == []
    assert parsed.prn is False
    assert parsed.needs_review is True
    assert parsed.reason == "ambigua"


@pytest.mark.parametrize(
    "raw_input", ["según indicación médica", "con las comidas", None, ""]
)
def test_parse_frequency_unknown(raw_input: str | None) -> None:
    parsed = parse_frequency(raw_input)
    assert parsed.times == []
    assert parsed.prn is False
    assert parsed.needs_review is True
    assert parsed.reason == "no_reconocida"


def test_parse_frequency_prn() -> None:
    parsed = parse_frequency("cada 8 horas si hay dolor")
    assert parsed.prn is True
    assert parsed.times == []
    assert parsed.needs_review is True
    assert parsed.reason == "solo_si_necesita"
    assert "max_cada_8h" in parsed.tags


def test_repair_line_moves_pattern_from_dose_to_frequency() -> None:
    original = _make_line(line_no=2, dose="1-0-1", frequency=None)
    repaired, needs_review = repair_line(original)

    assert needs_review is True
    assert repaired.frequency.value == "1-0-1"
    assert repaired.dose.value == "1 unidad por toma"
    # Original must remain untouched.
    assert original.frequency.value is None
    assert original.dose.value == "1-0-1"


def test_repair_line_leaves_normal_line_untouched() -> None:
    normal = _make_line(line_no=1, dose="1 tableta", frequency="cada 12 horas")
    result, needs_review = repair_line(normal)

    assert needs_review is False
    assert result is normal
    assert result.dose.value == "1 tableta"
    assert result.frequency.value == "cada 12 horas"


def test_build_schedule_three_lines_slots_and_needs_review() -> None:
    lines = [
        _make_line(
            line_no=1,
            name="AMOXICILINA",
            dose="1 cápsula",
            frequency="cada 6 horas",
            duration="7 días",
        ),
        _make_line(
            line_no=2,
            name="METFORMINA",
            dose="1-1-1",
            frequency=None,
            duration="30 días",
        ),
        _make_line(
            line_no=3,
            name="IBUPROFENO",
            dose="1 tableta",
            frequency="cada 8 horas",
            instructions="si hay dolor",
            duration="5 días",
        ),
    ]

    schedule = build_schedule(lines)

    assert schedule.needs_review_lines == [2, 3]
    assert schedule.prn == [(3, "IBUPROFENO", ["max_cada_8h"])]

    # Doses should be sorted by (time, line_no).
    assert [(d.time.strftime("%H:%M"), d.line_no, d.slot) for d in schedule.doses] == [
        ("00:00", 1, "noche"),
        ("06:00", 1, "manana"),
        ("07:00", 2, "manana"),
        ("12:00", 1, "mediodia"),
        ("13:00", 2, "mediodia"),
        ("18:00", 1, "tarde"),
        ("19:00", 2, "noche"),
    ]


@pytest.mark.parametrize(
    "raw_duration,expected",
    [
        ("30 días", 30),
        ("5 dias", 5),
        ("1 mes", 30),
        ("2 semanas", 14),
        ("permanente", None),
        ("indefinido", None),
        ("continuo", None),
        ("hasta nueva orden", None),
        (None, None),
    ],
)
def test_duration_days(raw_duration: str | None, expected: int | None) -> None:
    assert duration_days(raw_duration) == expected


def test_to_ics_generates_expected_vevents() -> None:
    line = _make_line(
        line_no=1,
        name="LOSARTÁN",
        dose="1 tableta",
        frequency="cada 12 horas",
        duration="5 días",
    )
    schedule = build_schedule([line])
    ics_text = to_ics(schedule, [line], start=date(2026, 12, 8))

    unfolded = _unfold(ics_text)
    # cada 12 horas for 5 days: two daily-repeating events, each with an alarm
    assert ics_text.count("BEGIN:VEVENT") == 2
    assert unfolded.count("RRULE:FREQ=DAILY;COUNT=5") == 2
    assert ics_text.count("BEGIN:VALARM") == 2
    assert unfolded.count("TRIGGER:PT0M") == 2
    assert "Tomar: LOSARTÁN — 1 tableta" in unfolded
    assert ICS_DESCRIPTION.replace(",", r"\,") in unfolded


def test_to_ics_uses_bogota_timezone_offset() -> None:
    line = _make_line(
        line_no=1,
        name="LOSARTÁN",
        dose="1 tableta",
        frequency="cada 24 horas",
        duration="1 día",
    )
    schedule = build_schedule([line])
    ics_text = to_ics(schedule, [line], start=date(2026, 12, 8))

    assert "BEGIN:VTIMEZONE\r\nTZID:America/Bogota" in ics_text
    assert "TZOFFSETTO:-0500" in ics_text
    assert "DTSTART;TZID=America/Bogota:20261208T080000" in ics_text


def test_to_ics_skips_prn_and_needs_review_lines() -> None:
    lines = [
        _make_line(
            line_no=1,
            name="LOSARTÁN",
            dose="1 tableta",
            frequency="cada 24 horas",
            duration="3 días",
        ),
        _make_line(
            line_no=2,
            name="METFORMINA",
            dose="1-0-1",
            frequency=None,
            duration="3 días",
        ),
        _make_line(
            line_no=3,
            name="IBUPROFENO",
            dose="1 tableta",
            frequency="cada 8 horas si hay dolor",
            duration="3 días",
        ),
    ]
    schedule = build_schedule(lines)
    ics_text = to_ics(schedule, lines, start=date(2026, 12, 8))

    assert ics_text.count("BEGIN:VEVENT") == 1
    assert "RRULE:FREQ=DAILY;COUNT=3" in ics_text
    assert "LOSARTÁN — 1 tableta" in ics_text
    assert "METFORMINA" not in ics_text
    assert "IBUPROFENO" not in ics_text


def _unfold(ics_text: str) -> str:
    return ics_text.replace("\r\n ", "")


def test_to_ics_groups_doses_at_the_same_time_into_one_alarm() -> None:
    lines = [
        _make_line(line_no=1, name="LOSARTÁN", dose="1 tableta",
                   frequency="cada 24 horas", duration="permanente"),
        _make_line(line_no=2, name="METFORMINA", dose="1 tableta",
                   frequency="1 vez al día", duration="permanente"),
    ]
    ics_text = to_ics(build_schedule(lines), lines, start=date(2026, 12, 8))
    unfolded = _unfold(ics_text)

    assert ics_text.count("BEGIN:VEVENT") == 1
    assert "COUNT=30" in unfolded  # no duration in days: 30 days
    assert "SUMMARY:Tomar: LOSARTÁN — 1 tableta · METFORMINA — 1 tableta" in unfolded


def test_to_ics_lines_are_crlf_folded_and_escaped() -> None:
    line = _make_line(
        line_no=1,
        name="ACETAMINOFÉN, JARABE; NIÑOS",
        dose="5 ml",
        frequency="cada 8 horas",
        duration="2 días",
        instructions="después de comer, con abundante agua y sin mezclar con otros jarabes",
    )
    ics_text = to_ics(build_schedule([line]), [line], start=date(2026, 12, 8))

    assert ics_text.endswith("END:VCALENDAR\r\n")
    assert "\n" not in ics_text.replace("\r\n", "")
    for physical in ics_text.split("\r\n"):
        assert len(physical.encode("utf-8")) <= 75
    unfolded = _unfold(ics_text)
    assert r"ACETAMINOFÉN\, JARABE\; NIÑOS" in unfolded
    assert r"(después de comer\, con abundante agua y sin mezclar con otro…)" in unfolded


def test_to_ics_in_english_uses_english_alarm_text() -> None:
    line = _make_line(line_no=1, name="LOSARTAN", dose="1 tablet",
                      frequency="cada 24 horas", duration="1 día")
    ics_text = to_ics(
        build_schedule([line], lang="en"), [line], start=date(2026, 12, 8), lang="en"
    )
    assert "SUMMARY:Take: LOSARTAN — 1 tablet" in _unfold(ics_text)


@pytest.mark.parametrize(
    "instructions,expected,tags",
    [("en la noche", ["20:00"], []), ("en ayunas", ["06:00"], ["ayunas"]), ("con las comidas", ["08:00"], [])],
)
def test_once_daily_takes_qualifier_from_instructions(instructions, expected, tags) -> None:
    parsed = parse_frequency("1 vez al día", instructions=instructions)
    assert _fmt(parsed.times) == expected
    assert parsed.tags == tags


def test_build_schedule_uses_night_from_instructions() -> None:
    line = _make_line(name="Lipitor", frequency="1 vez al día", instructions="en la noche")
    schedule = build_schedule([line])
    assert [d.time.strftime("%H:%M") for d in schedule.doses] == ["20:00"]


@pytest.mark.parametrize(
    "raw_input",
    [
        "1 al día",
        "1 tableta diaria",
        "una diaria",
        "cada día",
        "todos los días",
        "diario",
    ],
)
def test_parse_frequency_other_once_daily_wordings(raw_input: str) -> None:
    parsed = parse_frequency(raw_input)
    assert parsed.times == [time(8, 0)]
    assert parsed.needs_review is False


def test_parse_frequency_daily_wording_does_not_override_an_interval() -> None:
    parsed = parse_frequency("cada 8 horas, todos los días")
    assert parsed.times == parse_frequency("cada 8 horas").times
    assert parsed.needs_review is False
