from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal


from app import i18n
from app.schemas import PrescriptionLine

Slot = Literal["manana", "mediodia", "tarde", "noche"]

DEFAULT_WAKE = time(6, 0)
MAX_ICS_DAYS = 30
ICS_EVENT_DURATION = timedelta(minutes=5)
ICS_DESCRIPTION = i18n.t(i18n.DEFAULT, "ics.description")
BOGOTA = timezone(timedelta(hours=-5), "COT")

# Offsets in hours from default wake time (06:00) matching docs/extraction-spec.md section 5.
_EVERY_N_HOURS_OFFSETS: dict[int, tuple[int, ...]] = {
    6: (0, 6, 12, 18),
    8: (0, 8, 16),
    12: (2, 14),
    24: (2,),
}

_NUMBER_WORDS: dict[str, str] = {
    "uno": "1",
    "una": "1",
    "dos": "2",
    "tres": "3",
    "cuatro": "4",
    "cinco": "5",
    "seis": "6",
    "siete": "7",
    "ocho": "8",
    "nueve": "9",
    "diez": "10",
    "once": "11",
    "doce": "12",
    "veinticuatro": "24",
}
_NUMBER_WORD_RE = re.compile(r"\b(" + "|".join(_NUMBER_WORDS) + r")\b")

_REPAIR_DOSE_PATTERN_RE = re.compile(r"^\s*\d+(\s*-\s*\d+){2,3}\s*$")
_DASH_PATTERN_SEARCH_RE = re.compile(
    r"(?<![\w-])\d+(?:\s*-\s*\d+){2,3}(?![\w-])"
)
_EVERY_N_HOURS_SEARCH_RE = re.compile(
    r"\b(?:cada|c\s*/)\s*(\d+)\s*(?:h|hr|hrs|hora|horas)\b"
)
_ONCE_NIGHT_SEARCH_RE = re.compile(
    r"\b(?:1|una)\s+vez\s+(?:al\s+dia|diaria|por\s+dia)[,\s]+(?:en|por)\s+la\s+noche\b"
)
_ONCE_DAILY_SEARCH_RE = re.compile(
    r"\b(?:1|una)\s+vez\s+(?:al\s+dia|diaria|por\s+dia)\b"
)
# Other ways a once-a-day dose is written: "1 al día", "1 tableta diaria", "cada día",
# "todos los días", "diario". Plural "diarias" is left out ("2 tabletas diarias" is ambiguous).
_DAILY_SEARCH_RE = re.compile(
    r"\b(?:1\s+(?:(?:tableta|tab|capsula|comprimido|gragea|sobre)\s+)?"
    r"(?:al\s+dia|diaria|diario|por\s+dia|cada\s+dia)"
    r"|cada\s+dia|todos\s+los\s+dias|diariamente|diaria|diario)\b"
)
_TWICE_DAILY_SEARCH_RE = re.compile(
    r"\b(?:2|dos)\s+veces\s+(?:al\s+dia|diarias|por\s+dia)\b"
)
_THRICE_DAILY_SEARCH_RE = re.compile(
    r"\b(?:3|tres)\s+veces\s+(?:al\s+dia|diarias|por\s+dia)\b"
)
_BEFORE_BED_SEARCH_RE = re.compile(r"\bantes\s+de\s+dormir\b")
_AYUNAS_SEARCH_RE = re.compile(r"\ben\s+ayunas\b")
_NIGHT_QUALIFIER_RE = re.compile(r"\b(?:en|por)\s+las?\s+noches?\b")
_PRN_RE = re.compile(
    r"\b(?:si hay dolor|si es necesario|si (?:lo )?necesita|p\.?\s*r\.?\s*n|a necesidad)\b"
)
_DURATION_RE = re.compile(
    r"^(?:(?:por|durante)\s+)?(\d+|un|una)\s+(dia|dias|semana|semanas|mes|meses)$"
)
_ONGOING_DURATIONS = frozenset(
    {
        "permanente",
        "indefinido",
        "indefinida",
        "continuo",
        "continua",
        "cronico",
        "cronica",
        "de por vida",
    }
)


@dataclass
class ParsedFrequency:
    times: list[time]
    tags: list[str] = field(default_factory=list)
    prn: bool = False
    needs_review: bool = False
    reason: str | None = None


@dataclass
class Dose:
    line_no: int
    name: str
    dose_text: str
    time: time
    slot: Slot
    tags: list[str] = field(default_factory=list)


@dataclass
class Schedule:
    doses: list[Dose]
    prn: list[tuple[int, str, list[str]]]
    needs_review_lines: list[int]
    wake: time = DEFAULT_WAKE


def _normalize_text(text: str) -> str:
    """Lowercase, strip accents, collapse whitespace, and strip trailing punctuation."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = stripped.lower()
    collapsed = re.sub(r"\s+", " ", lowered).strip()
    return collapsed.rstrip(".,;:!?").strip()


def _replace_number_words(norm: str) -> str:
    """Replace Spanish number words (uno..doce, veinticuatro) with ASCII digits."""
    return _NUMBER_WORD_RE.sub(lambda m: _NUMBER_WORDS[m.group(1)], norm)


def _shift_times(wake: time, hour_offsets: tuple[int, ...]) -> list[time]:
    """Return wake + offset times ordered chronologically within the day starting from wake."""
    base = datetime.combine(date(2000, 1, 1), wake)
    return [(base + timedelta(hours=h)).time() for h in sorted(hour_offsets)]


def _extract_max_interval_tag(text: str | None) -> str | None:
    if not text:
        return None
    norm = _replace_number_words(_normalize_text(text))
    match = _EVERY_N_HOURS_SEARCH_RE.search(norm)
    if not match:
        return None
    hours = int(match.group(1))
    if hours <= 0:
        return None
    return f"max_cada_{hours}h"


def _has_prn_phrase(text: str | None) -> bool:
    if not text:
        return False
    return bool(_PRN_RE.search(_normalize_text(text)))


def _dash_pattern_offsets(parts: list[int]) -> tuple[int, ...] | None:
    if all(p == 0 for p in parts):
        return None
    if len(parts) == 3:
        morning, noon, night = parts
        offsets: list[int] = []
        if morning > 0:
            offsets.append(1 if noon > 0 else 2)
        if noon > 0:
            offsets.append(7)
        if night > 0:
            offsets.append(13 if noon > 0 else 14)
        return tuple(offsets)
    if len(parts) == 4:
        morning, noon, evening, bedtime = parts
        offsets = []
        if morning > 0:
            offsets.append(1 if noon > 0 else 2)
        if noon > 0:
            offsets.append(7)
        if evening > 0:
            offsets.append(13 if noon > 0 else 14)
        if bedtime > 0:
            offsets.append(15)
        return tuple(offsets)
    return None


def parse_frequency(
    text: str | None,
    wake: time = DEFAULT_WAKE,
    instructions: str | None = None,
) -> ParsedFrequency:
    """Parse a Spanish prescription frequency string into scheduled times or review flags."""
    if not text or not text.strip():
        return ParsedFrequency(
            times=[],
            tags=[],
            prn=False,
            needs_review=True,
            reason="no_reconocida",
        )

    norm = _normalize_text(text)
    if not norm:
        return ParsedFrequency(
            times=[],
            tags=[],
            prn=False,
            needs_review=True,
            reason="no_reconocida",
        )

    norm_nums = _replace_number_words(norm)
    has_ayunas = bool(_AYUNAS_SEARCH_RE.search(norm))

    if _PRN_RE.search(norm):
        tags: list[str] = []
        max_tag = _extract_max_interval_tag(norm_nums)
        if max_tag:
            tags.append(max_tag)
        if has_ayunas:
            tags.append("ayunas")
        return ParsedFrequency(
            times=[],
            tags=tags,
            prn=True,
            needs_review=True,
            reason="solo_si_necesita",
        )

    tags = ["ayunas"] if has_ayunas else []
    used_spans: list[tuple[int, int]] = []
    matched_outcomes: set[tuple[int, ...] | None] = set()

    def _overlaps(start: int, end: int) -> bool:
        return any(s < end and start < e for s, e in used_spans)

    def _record_regex(
        pattern: re.Pattern[str],
        offsets: tuple[int, ...],
    ) -> None:
        for match in pattern.finditer(norm_nums):
            start, end = match.span()
            if _overlaps(start, end):
                continue
            used_spans.append((start, end))
            matched_outcomes.add(offsets)

    for match in _EVERY_N_HOURS_SEARCH_RE.finditer(norm_nums):
        start, end = match.span()
        if _overlaps(start, end):
            continue
        used_spans.append((start, end))
        hours = int(match.group(1))
        matched_outcomes.add(_EVERY_N_HOURS_OFFSETS.get(hours))

    # Match longer phrases before shorter sub-phrases.
    _record_regex(_ONCE_NIGHT_SEARCH_RE, (14,))
    _record_regex(_ONCE_DAILY_SEARCH_RE, (2,))
    _record_regex(_TWICE_DAILY_SEARCH_RE, (2, 14))
    _record_regex(_THRICE_DAILY_SEARCH_RE, (1, 7, 13))
    _record_regex(_BEFORE_BED_SEARCH_RE, (15,))

    for match in _DASH_PATTERN_SEARCH_RE.finditer(norm_nums):
        start, end = match.span()
        if _overlaps(start, end):
            continue
        used_spans.append((start, end))
        parts = [int(p.strip()) for p in match.group(0).split("-")]
        matched_outcomes.add(_dash_pattern_offsets(parts))

    # Looser once-a-day wordings count only when nothing more specific was written:
    # "cada 8 horas, todos los días" is every 8 hours, not also once a day.
    if not matched_outcomes and _DAILY_SEARCH_RE.search(norm_nums):
        matched_outcomes.add((2,))

    if len(matched_outcomes) > 1:
        return ParsedFrequency(
            times=[],
            tags=tags,
            prn=False,
            needs_review=True,
            reason="ambigua",
        )

    if len(matched_outcomes) == 1:
        offsets = next(iter(matched_outcomes))
        # A once-daily dose (offset +2h) takes its time from a qualifier:
        # fasting means on waking; "en/por la noche" means the night slot.
        # The qualifier is also looked for in the instructions: the reader often
        # puts "en la noche" there instead of in the frequency (eval, 2026-12-08).
        if offsets == (2,):
            norm_ins = _normalize_text(instructions) if instructions else ""
            if has_ayunas or _AYUNAS_SEARCH_RE.search(norm_ins):
                offsets = (0,)
                if "ayunas" not in tags:
                    tags.append("ayunas")
            elif _NIGHT_QUALIFIER_RE.search(norm) or _NIGHT_QUALIFIER_RE.search(
                norm_ins
            ):
                offsets = (14,)
        if offsets is not None:
            return ParsedFrequency(
                times=_shift_times(wake, offsets),
                tags=tags,
                prn=False,
                needs_review=False,
                reason=None,
            )
        return ParsedFrequency(
            times=[],
            tags=tags,
            prn=False,
            needs_review=True,
            reason="no_reconocida",
        )

    if has_ayunas:
        return ParsedFrequency(
            times=_shift_times(wake, (0,)),
            tags=tags,
            prn=False,
            needs_review=False,
            reason=None,
        )

    return ParsedFrequency(
        times=[],
        tags=[],
        prn=False,
        needs_review=True,
        reason="no_reconocida",
    )


def repair_line(line: PrescriptionLine) -> tuple[PrescriptionLine, bool]:
    """Repair lines where a morning-noon-night pattern was extracted into dose instead of frequency."""
    freq_missing = line.frequency.value is None or not line.frequency.value.strip()
    dose_val = line.dose.value
    if freq_missing and dose_val is not None and _REPAIR_DOSE_PATTERN_RE.match(dose_val):
        repaired = line.model_copy(deep=True)
        repaired.frequency.value = dose_val.strip()
        repaired.frequency.unreadable = False
        repaired.dose.value = "1 unidad por toma"
        repaired.dose.unreadable = False
        return repaired, True
    return line, False


def _slot_for_time(t: time) -> Slot:
    if 4 <= t.hour <= 10:
        return "manana"
    if 11 <= t.hour <= 14:
        return "mediodia"
    if 15 <= t.hour <= 18:
        return "tarde"
    return "noche"


def build_schedule(
    lines: list[PrescriptionLine],
    wake: time = DEFAULT_WAKE,
    lang: str = "es",
) -> Schedule:
    """Build a daily medication schedule from extracted prescription lines."""
    doses: list[Dose] = []
    prn: list[tuple[int, str, list[str]]] = []
    needs_review_lines: list[int] = []

    for line in lines:
        repaired_line, was_repaired = repair_line(line)
        name = (
            repaired_line.name_as_written.value
            or repaired_line.active_ingredient.value
            or i18n.t(lang, "med.line_fallback", n=repaired_line.line_no)
        ).strip()
        dose_text = (repaired_line.dose.value or "").strip()

        parsed = parse_frequency(
            repaired_line.frequency.value,
            wake=wake,
            instructions=repaired_line.instructions.value,
        )
        instructions_text = repaired_line.instructions.value

        if not parsed.prn and _has_prn_phrase(instructions_text):
            prn_tags = list(parsed.tags)
            max_tag = (
                _extract_max_interval_tag(repaired_line.frequency.value)
                or _extract_max_interval_tag(instructions_text)
            )
            if max_tag and max_tag not in prn_tags:
                prn_tags.append(max_tag)
            parsed = ParsedFrequency(
                times=[],
                tags=prn_tags,
                prn=True,
                needs_review=True,
                reason="solo_si_necesita",
            )
        elif parsed.prn and not any(t.startswith("max_cada_") for t in parsed.tags):
            max_tag = _extract_max_interval_tag(instructions_text)
            if max_tag:
                parsed.tags.append(max_tag)

        if (was_repaired or parsed.needs_review) and (
            repaired_line.line_no not in needs_review_lines
        ):
            needs_review_lines.append(repaired_line.line_no)

        if parsed.prn:
            prn.append((repaired_line.line_no, name, list(parsed.tags)))
        else:
            for dose_time in parsed.times:
                doses.append(
                    Dose(
                        line_no=repaired_line.line_no,
                        name=name,
                        dose_text=dose_text,
                        time=dose_time,
                        slot=_slot_for_time(dose_time),
                        tags=list(parsed.tags),
                    )
                )

    doses.sort(key=lambda d: (d.time, d.line_no))
    return Schedule(
        doses=doses,
        prn=prn,
        needs_review_lines=needs_review_lines,
        wake=wake,
    )


def duration_days(text: str | None) -> int | None:
    """Convert a Spanish duration string into a day count, or None if ongoing/unknown."""
    if not text or not text.strip():
        return None
    norm = _normalize_text(text)
    if not norm or norm in _ONGOING_DURATIONS:
        return None

    match = _DURATION_RE.match(norm)
    if not match:
        return None

    raw_qty, unit = match.group(1), match.group(2)
    qty = 1 if raw_qty in {"un", "una"} else int(raw_qty)
    if qty <= 0:
        return None

    if unit in {"dia", "dias"}:
        return qty
    if unit in {"semana", "semanas"}:
        return qty * 7
    if unit in {"mes", "meses"}:
        return qty * 30
    return None


ICS_TZID = "America/Bogota"
_ICS_VTIMEZONE = (
    "BEGIN:VTIMEZONE",
    f"TZID:{ICS_TZID}",
    "BEGIN:STANDARD",
    "DTSTART:19700101T000000",
    "TZOFFSETFROM:-0500",
    "TZOFFSETTO:-0500",
    "TZNAME:-05",
    "END:STANDARD",
    "END:VTIMEZONE",
)
_ICS_INSTRUCTION_MAX = 60


def _ics_escape(text: str) -> str:
    """Escape a TEXT value (RFC 5545 3.3.11)."""
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _ics_fold(line: str) -> list[str]:
    """Fold a content line at 75 octets without splitting a UTF-8 character."""
    out: list[str] = []
    current = ""
    limit = 75
    for ch in line:
        if len((current + ch).encode("utf-8")) > limit:
            out.append(current)
            current = " " + ch
            limit = 75
        else:
            current += ch
    out.append(current)
    return out


def _ics_item(dose: Dose, line: PrescriptionLine | None, lang: str) -> str:
    text = i18n.t(lang, "ics.event_title", name=dose.name, dose=dose.dose_text).strip()
    text = text.rstrip(" —-").strip() if not dose.dose_text else text
    instructions = (line.instructions.value or "").strip() if line is not None else ""
    if instructions:
        if len(instructions) > _ICS_INSTRUCTION_MAX:
            instructions = instructions[: _ICS_INSTRUCTION_MAX - 1].rstrip() + "…"
        text = f"{text} ({instructions})"
    return text


def to_ics(
    schedule: Schedule,
    lines: list[PrescriptionLine],
    start: date,
    days_default: int = MAX_ICS_DAYS,
    lang: str = "es",
    now: datetime | None = None,
) -> str:
    """Serialize scheduled doses into an iCalendar (.ics) string with an alarm per dose time.

    Doses at the same time and for the same number of days share one daily-repeating event
    (RRULE FREQ=DAILY;COUNT=days) whose VALARM fires at the dose time, so the phone's calendar
    rings even when MediClaro is closed. Times are local Colombia time (TZID America/Bogota,
    UTC-5, no DST). Treatment length comes from the line's duration, else `days_default`,
    capped at MAX_ICS_DAYS. PRN and needs-review lines are skipped until confirmed.
    """
    line_by_no = {line.line_no: line for line in lines}
    skip_lines = set(schedule.needs_review_lines) | {
        line_no for line_no, _, _ in schedule.prn
    }
    description_footer = i18n.t(lang, "ics.description")
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)

    groups: dict[tuple[time, int], list[str]] = {}
    for dose in schedule.doses:
        if dose.line_no in skip_lines:
            continue
        line = line_by_no.get(dose.line_no)
        parsed_days = duration_days(line.duration.value) if line is not None else None
        total_days = min(
            parsed_days if parsed_days is not None else days_default, MAX_ICS_DAYS
        )
        if total_days <= 0:
            continue
        groups.setdefault((dose.time, total_days), []).append(_ics_item(dose, line, lang))

    out: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//MediClaro//Horario//ES",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        *_ICS_VTIMEZONE,
    ]
    for (dose_time, total_days), items in sorted(groups.items()):
        summary = i18n.t(lang, "ics.alarm_text", items=" · ".join(items))
        begin = datetime.combine(start, dose_time)
        end = begin + ICS_EVENT_DURATION
        digest = hashlib.sha1(summary.encode("utf-8")).hexdigest()[:10]
        uid = f"{start:%Y%m%d}-{dose_time:%H%M}-{total_days}-{digest}@mediclaro"
        description = f"{summary}\n{description_footer}"
        out += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}",
            f"DTSTART;TZID={ICS_TZID}:{begin:%Y%m%dT%H%M%S}",
            f"DTEND;TZID={ICS_TZID}:{end:%Y%m%dT%H%M%S}",
            f"RRULE:FREQ=DAILY;COUNT={total_days}",
            f"SUMMARY:{_ics_escape(summary)}",
            f"DESCRIPTION:{_ics_escape(description)}",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            "TRIGGER:PT0M",
            f"DESCRIPTION:{_ics_escape(summary)}",
            "END:VALARM",
            "END:VEVENT",
        ]
    out.append("END:VCALENDAR")
    folded: list[str] = []
    for line in out:
        folded += _ics_fold(line)
    return "\r\n".join(folded) + "\r\n"
