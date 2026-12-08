from __future__ import annotations

import io
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont

from app import i18n
from app.schedule import Slot, build_schedule
from app.schemas import PrescriptionLine

PAPER = "#F4F1EA"
INK = "#1B1B1A"
MUTED = "#5A564C"
RULE = "#CFC8B8"
COBALT = "#1F3FBF"
STAMP_RED = "#C2261B"

MED_COLORS: tuple[str, ...] = (
    "#1F5C8B",
    "#2F6F4E",
    "#8C4A27",
    "#6B3F7B",
    "#1F6E73",
    "#7A5C1E",
)

_SLOT_KEYS: tuple[Slot, ...] = ("manana", "mediodia", "tarde", "noche")

SLOT_COLUMNS: tuple[tuple[Slot, str], ...] = tuple(
    (slot_key, i18n.t(i18n.DEFAULT, f"png.col.{slot_key}"))
    for slot_key in _SLOT_KEYS
)

_LEVEL_KEY_MAP: dict[str, str] = {
    "MAJOR": "level.major",
    "GRAVE": "level.major",
    "SEVERE": "level.major",
    "MODERATE": "level.moderate",
    "MODERADA": "level.moderate",
    "MINOR": "level.minor",
    "LEVE": "level.minor",
}

BASE_DIR = Path(__file__).resolve().parent.parent
FONTS_DIR = BASE_DIR / "static" / "fonts"

_MAX_CADA_RE = re.compile(r"^max_cada_(\d+)h$")
_COMIDAS_RE = re.compile(r"\b(?:comidas?|alimentos?)\b")


@dataclass(frozen=True)
class DrawnText:
    text: str
    bbox: tuple[int, int, int, int]
    cell: tuple[int, int, int, int]
    role: str
    font_px: int


@dataclass(frozen=True)
class _TextOp:
    text: str
    x: int
    y: int
    bx0: int
    by0: int
    bbox: tuple[int, int, int, int]
    cell: tuple[int, int, int, int]
    role: Literal["display", "mono"]
    font_px: int
    color: str


@dataclass(frozen=True)
class _RowSpec:
    line_no: int
    glyph_index: int
    name: str
    strength: str
    tags: tuple[str, ...]
    slot_entries: dict[Slot, list[tuple[str, str]]]


@dataclass
class ScheduleLayout:
    width: int
    height: int
    dpi: tuple[int, int] | None
    scale_u: float
    margin_x: int
    margin_y: int
    header_rule_y: int
    grid_rect: tuple[int, int, int, int]
    col_xs: tuple[int, ...]
    header_row_bottom: int
    row_ys: list[int]
    row_specs: list[_RowSpec]
    glyph_centers: list[tuple[int, int, int, int]]
    prn_rect: tuple[int, int, int, int] | None
    prn_names: list[str]
    alert_rects: list[tuple[tuple[int, int, int, int], str]]
    alert_rows: list[tuple[str, str, str]]
    footer_rule_y: int
    grid_line_nos: list[int]
    text_boxes: list[DrawnText]
    _text_ops: list[_TextOp]


def _slot_columns(lang: str = "es") -> tuple[tuple[Slot, str], ...]:
    return tuple(
        (slot_key, i18n.t(lang, f"png.col.{slot_key}")) for slot_key in _SLOT_KEYS
    )


def _format_date_line(start: date, lang: str = "es") -> str:
    month_name = i18n.t(lang, f"month.{start.month}")
    return i18n.t(lang, "png.date", day=start.day, month=month_name, year=start.year)


def _normalize_plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.lower()


def _format_tag(tag: str, lang: str = "es") -> str:
    if tag == "ayunas":
        return i18n.t(lang, "tag.ayunas")
    match = _MAX_CADA_RE.match(tag)
    if match:
        return i18n.t(lang, "tag.max_cada", hours=match.group(1))
    return tag


def _mentions_food(instructions: str | None) -> bool:
    if not instructions:
        return False
    return bool(_COMIDAS_RE.search(_normalize_plain(instructions)))


_FORM_WORDS_RE = re.compile(
    r"\s+(?:tabletas?|c[aá]psulas?|comprimidos?|grageas?|jarabe|suspensi[oó]n|"
    r"soluci[oó]n|ampollas?|gotas|crema|tab\.?|caps\.?)\s*$",
    re.IGNORECASE,
)


_TRAILING_STRENGTH_RE = re.compile(
    r"\s+\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|g|ml|mL|ui|UI|%)(?:/\d*\s*m[lL])?\s*$",
    re.IGNORECASE,
)


def _bare_name(name: str) -> str:
    """"ibuprofeno 400 mg tableta" → "ibuprofeno", for the PRN strip and alert lines."""
    short = name
    for _ in range(2):
        short = _FORM_WORDS_RE.sub("", short).strip()
        short = _TRAILING_STRENGTH_RE.sub("", short).strip()
    return short or name


def _short_name(name: str, strength: str) -> str:
    """Drop a trailing strength and dosage form copied into the name ("losartán 50 mg
    tableta" → "losartán"); the strength is printed on its own line under the name."""
    short = name
    for _ in range(2):
        short = _FORM_WORDS_RE.sub("", short).strip()
        if strength and short.lower().endswith(strength.lower()):
            short = short[: -len(strength)].strip()
    return short or name


def _candidate_font_paths(role: Literal["display", "mono"]) -> list[str]:
    paths: list[str] = []
    if FONTS_DIR.is_dir():
        pattern = (
            "BricolageGrotesque-*.ttf"
            if role == "display"
            else "IBMPlexMono-*.ttf"
        )
        for match in sorted(FONTS_DIR.glob(pattern)):
            paths.append(str(match))

    if role == "display":
        paths.extend(
            [
                "C:/Windows/Fonts/bahnschrift.ttf",
                "DejaVuSans-Bold.ttf",
                "DejaVuSans.ttf",
            ]
        )
    else:
        paths.append("C:/Windows/Fonts/consola.ttf")
        # Linux hosts that have IBM Plex Mono; otherwise DejaVu Sans Mono below.
        system_fonts = Path("/usr/share/fonts")
        if system_fonts.is_dir():
            paths.extend(str(m) for m in sorted(system_fonts.rglob("IBMPlexMono-Regular.*")))
        paths.extend(["C:/Windows/Fonts/consolab.ttf", "DejaVuSansMono.ttf"])

    pil_dir = Path(ImageFont.__file__).resolve().parent
    dejavu = "DejaVuSans.ttf" if role == "display" else "DejaVuSansMono.ttf"
    for candidate in (
        pil_dir / dejavu,
        pil_dir / "fonts" / dejavu,
        Path("/usr/share/fonts/truetype/dejavu") / dejavu,
    ):
        paths.append(str(candidate))
    return paths


def _set_weight(font: ImageFont.FreeTypeFont, weight: int) -> None:
    """Pick a weight on a variable font (Bricolage Grotesque ships as one)."""
    try:
        axes = font.get_variation_axes()
        values = []
        for axis in axes:
            name = axis.get("name")
            name = name.decode() if isinstance(name, bytes) else str(name)
            if name.lower() == "weight":
                values.append(max(axis["minimum"], min(axis["maximum"], weight)))
            else:
                values.append(axis.get("default", axis["minimum"]))
        font.set_variation_by_axes(values)
    except (OSError, AttributeError, KeyError):
        pass  # Not variable, or FreeType built without variation support.


@lru_cache(maxsize=256)
def load_font(
    role: Literal["display", "mono"], px: int
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    size = max(8, int(round(px)))
    for candidate in _candidate_font_paths(role):
        try:
            font = ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
        if role == "display" and "Variable" in Path(candidate).name:
            _set_weight(font, 700)
        return font
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _measure(
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont, text: str
) -> tuple[int, int, int, int]:
    if not text:
        return (0, 0, 0, 0)
    bbox = font.getbbox(text)
    return (int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3]))


def _text_width(
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont, text: str
) -> int:
    bx0, _, bx1, _ = _measure(font, text)
    return max(0, bx1 - bx0)


def _text_height(
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont, text: str
) -> int:
    _, by0, _, by1 = _measure(font, text)
    return max(1, by1 - by0)


def _truncate_line(
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    text: str,
    max_width: int,
) -> str:
    if max_width <= 0:
        return ""
    if _text_width(font, text) <= max_width:
        return text
    ellipsis = "…"
    if _text_width(font, ellipsis) > max_width:
        return ""
    trimmed = text.rstrip()
    while trimmed and _text_width(font, trimmed + ellipsis) > max_width:
        trimmed = trimmed[:-1].rstrip()
    return (trimmed + ellipsis) if trimmed else ellipsis


def _wrap_words(
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    text: str,
    max_width: int,
) -> tuple[list[str], bool]:
    words = text.split()
    if not words:
        return ([], True)
    lines: list[str] = []
    current = ""
    all_fit = True
    for word in words:
        candidate = f"{current} {word}".strip() if current else word
        if _text_width(font, candidate) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            if _text_width(font, word) > max_width:
                all_fit = False
            current = word
    if current:
        lines.append(current)
    return (lines, all_fit)


def _fit_text(
    text: str,
    role: Literal["display", "mono"],
    start_px: int,
    min_px: int,
    max_width: int,
    max_lines: int,
) -> tuple[list[str], ImageFont.FreeTypeFont | ImageFont.ImageFont, int]:
    cleaned = " ".join(text.split())
    if not cleaned:
        font = load_font(role, max(8, start_px))
        return ([], font, max(8, start_px))

    hi = max(8, int(round(start_px)))
    lo = max(8, min(hi, int(round(min_px))))
    step = max(1, (hi - lo) // 8) if hi > lo else 1

    px = hi
    while True:
        font = load_font(role, px)
        wrapped, all_fit = _wrap_words(font, cleaned, max_width)
        if all_fit and len(wrapped) <= max_lines:
            return (wrapped, font, px)
        if px <= lo:
            break
        px = max(lo, px - step)

    font = load_font(role, lo)
    wrapped, _ = _wrap_words(font, cleaned, max_width)
    if len(wrapped) > max_lines:
        kept = wrapped[: max_lines - 1]
        tail = " ".join(wrapped[max_lines - 1 :])
        kept.append(_truncate_line(font, tail, max_width))
        wrapped = kept
    final_lines = [
        _truncate_line(font, ln, max_width) for ln in wrapped[:max_lines]
    ]
    return ([ln for ln in final_lines if ln], font, lo)


def _build_row_specs(
    lines: list[PrescriptionLine],
    lang: str = "es",
) -> tuple[list[_RowSpec], list[tuple[str, list[str]]]]:
    schedule = build_schedule(lines, lang=lang)
    doses_by_line: dict[int, list] = {}
    for dose in schedule.doses:
        doses_by_line.setdefault(dose.line_no, []).append(dose)

    rows: list[_RowSpec] = []
    for idx, line in enumerate(lines):
        line_doses = doses_by_line.get(line.line_no)
        if not line_doses:
            continue

        name = (
            line.name_as_written.value
            or line.active_ingredient.value
            or i18n.t(lang, "med.line_fallback", n=line.line_no)
        ).strip()
        strength = (line.strength.value or "").strip()
        name = _short_name(name, strength)

        tags: list[str] = []
        if any("ayunas" in d.tags for d in line_doses):
            tags.append(i18n.t(lang, "tag.ayunas"))
        if _mentions_food(line.instructions.value):
            tags.append(i18n.t(lang, "tag.with_food"))

        slot_entries: dict[Slot, list[tuple[str, str]]] = {
            slot_key: [] for slot_key in _SLOT_KEYS
        }
        for dose in line_doses:
            slot_entries[dose.slot].append(
                (dose.dose_text.strip(), dose.time.strftime("%H:%M"))
            )

        rows.append(
            _RowSpec(
                line_no=line.line_no,
                glyph_index=idx,
                name=name,
                strength=strength,
                tags=tuple(tags),
                slot_entries=slot_entries,
            )
        )

    prn_items: list[tuple[str, list[str]]] = []
    for _, name, raw_tags in schedule.prn:
        formatted = [_format_tag(t, lang) for t in raw_tags]
        prn_items.append((_bare_name(name), formatted))

    return rows, prn_items


def _measure_block_height(
    lines: list[str],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    line_gap: int,
) -> int:
    if not lines:
        return 0
    total = 0
    for idx, ln in enumerate(lines):
        total += _text_height(font, ln)
        if idx > 0:
            total += line_gap
    return total


def _layout_pass(
    rows: list[_RowSpec],
    prn_items: list[tuple[str, list[str]]],
    alerts: list[tuple[str, str, str]],
    start: date,
    size: Literal["phone", "print"],
    compact: float,
    lang: str = "es",
) -> tuple[ScheduleLayout, int]:
    slot_columns = _slot_columns(lang)
    if size == "phone":
        width = 1080
        base_height = 1920
        dpi = None
    else:
        width = 2480
        base_height = 3508
        dpi = (300, 300)

    u = width / 1080.0
    s = u * compact

    margin_x = max(12, round(24 * u))
    margin_y = max(16, round(32 * s))
    inner_w = width - 2 * margin_x

    # Column geometry: left medicine column + 4 equal time-of-day columns.
    med_col_w = round(inner_w * 0.33)
    slot_col_w = (inner_w - med_col_w) // 4
    med_col_w = inner_w - 4 * slot_col_w
    col_xs = (
        margin_x,
        margin_x + med_col_w,
        margin_x + med_col_w + slot_col_w,
        margin_x + med_col_w + 2 * slot_col_w,
        margin_x + med_col_w + 3 * slot_col_w,
        margin_x + inner_w,
    )

    # Typography sizes (on phone: names >= 44, cells >= 40, footer >= 32;
    # long names shrink down to min 34px).
    if size == "phone":
        name_px = max(44, round(44 * compact))
        name_min_px = 34
        cell_px = max(40, round(40 * compact))
        cell_min_px = 34
        footer_px = max(32, round(32 * compact))
        kicker_px = max(28, round(30 * compact))
        date_px = max(36, round(40 * compact))
        col_hdr_px = max(22, round(24 * compact))
        strength_px = max(26, round(28 * compact))
        tag_px = max(24, round(26 * compact))
        strip_title_px = max(30, round(32 * compact))
        strip_body_px = max(28, round(30 * compact))
    else:
        name_px = max(28, round(44 * s))
        name_min_px = max(22, round(34 * s))
        cell_px = max(26, round(40 * s))
        cell_min_px = max(22, round(34 * s))
        footer_px = max(22, round(32 * s))
        kicker_px = max(20, round(30 * s))
        date_px = max(26, round(40 * s))
        col_hdr_px = max(18, round(24 * s))
        strength_px = max(20, round(28 * s))
        tag_px = max(18, round(26 * s))
        strip_title_px = max(22, round(32 * s))
        strip_body_px = max(20, round(30 * s))

    line_gap = max(4, round(6 * s))
    block_gap = max(6, round(10 * s))
    cell_pad_x = max(6, round(8 * u))
    cell_pad_y = max(8, round(12 * s))
    section_gap = max(12, round(18 * s))

    text_ops: list[_TextOp] = []
    text_boxes: list[DrawnText] = []

    def add_text(
        text: str,
        x: int,
        y: int,
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
        role: Literal["display", "mono"],
        font_px: int,
        color: str,
        cell: tuple[int, int, int, int],
    ) -> int:
        bx0, by0, bx1, by1 = _measure(font, text)
        tw = max(0, bx1 - bx0)
        th = max(1, by1 - by0)
        cx0, cy0, cx1, cy1 = cell
        px_x = max(cx0, min(x, cx1 - tw))
        px_y = max(cy0, min(y, cy1 - th))
        bbox = (px_x, px_y, px_x + tw, px_y + th)
        text_ops.append(
            _TextOp(
                text=text,
                x=px_x - bx0,
                y=px_y - by0,
                bx0=bx0,
                by0=by0,
                bbox=bbox,
                cell=cell,
                role=role,
                font_px=font_px,
                color=color,
            )
        )
        text_boxes.append(
            DrawnText(
                text=text,
                bbox=bbox,
                cell=cell,
                role=role,
                font_px=font_px,
            )
        )
        return th

    # 1. Header
    y = margin_y
    header_cell_top = y
    kicker_lines, kicker_font, kicker_used = _fit_text(
        i18n.t(lang, "png.title"),
        "mono",
        kicker_px,
        max(16, kicker_px - 8),
        inner_w,
        1,
    )
    date_str = _format_date_line(start, lang)
    date_lines, date_font, date_used = _fit_text(
        date_str, "display", date_px, max(20, date_px - 10), inner_w, 1
    )
    header_h = (
        _measure_block_height(kicker_lines, kicker_font, line_gap)
        + block_gap
        + _measure_block_height(date_lines, date_font, line_gap)
    )
    header_cell = (margin_x, header_cell_top, margin_x + inner_w, header_cell_top + header_h + 2)
    cy = header_cell_top
    for ln in kicker_lines:
        cy += add_text(ln, margin_x, cy, kicker_font, "mono", kicker_used, MUTED, header_cell)
        cy += line_gap
    cy = cy - line_gap + block_gap
    for ln in date_lines:
        cy += add_text(ln, margin_x, cy, date_font, "display", date_used, INK, header_cell)

    header_rule_y = header_cell_top + header_h + max(10, round(14 * s))
    y = header_rule_y + max(12, round(16 * s))

    # 2. Grid header row (icons + slot columns)
    grid_top = y
    icon_band_h = max(32, round(46 * s))
    hdr_label_h = 0
    col_hdr_layouts: list[tuple[list[str], ImageFont.FreeTypeFont | ImageFont.ImageFont, int]] = []
    for _, label in slot_columns:
        lns, fnt, fpx = _fit_text(
            label, "mono", col_hdr_px, max(14, col_hdr_px - 8), slot_col_w - 2 * cell_pad_x, 1
        )
        col_hdr_layouts.append((lns, fnt, fpx))
        hdr_label_h = max(hdr_label_h, _measure_block_height(lns, fnt, line_gap))

    med_hdr_lines, med_hdr_font, med_hdr_px = _fit_text(
        i18n.t(lang, "png.col.medicine"),
        "mono",
        col_hdr_px,
        max(14, col_hdr_px - 8),
        med_col_w - 2 * cell_pad_x,
        1,
    )
    hdr_label_h = max(hdr_label_h, _measure_block_height(med_hdr_lines, med_hdr_font, line_gap))
    header_row_h = cell_pad_y + icon_band_h + max(4, round(6 * s)) + hdr_label_h + cell_pad_y
    header_row_bottom = grid_top + header_row_h

    med_hdr_cell = (col_xs[0], grid_top, col_xs[1], header_row_bottom)
    for ln in med_hdr_lines:
        th = _text_height(med_hdr_font, ln)
        add_text(
            ln,
            col_xs[0] + cell_pad_x,
            header_row_bottom - cell_pad_y - th,
            med_hdr_font,
            "mono",
            med_hdr_px,
            INK,
            med_hdr_cell,
        )

    for idx, (lns, fnt, fpx) in enumerate(col_hdr_layouts):
        cx0 = col_xs[idx + 1]
        cx1 = col_xs[idx + 2]
        hdr_cell = (cx0, grid_top, cx1, header_row_bottom)
        for ln in lns:
            tw = _text_width(fnt, ln)
            th = _text_height(fnt, ln)
            tx = cx0 + (cx1 - cx0 - tw) // 2
            ty = header_row_bottom - cell_pad_y - th
            add_text(ln, tx, ty, fnt, "mono", fpx, INK, hdr_cell)

    # 3. Medicine rows
    glyph_r = max(12, round(18 * s))
    glyph_gap = max(8, round(10 * u))
    med_text_left_offset = cell_pad_x + 2 * glyph_r + glyph_gap
    med_text_max_w = max(40, med_col_w - med_text_left_offset - cell_pad_x)
    slot_text_max_w = max(40, slot_col_w - 2 * cell_pad_x)

    row_ys: list[int] = [header_row_bottom]
    glyph_centers: list[tuple[int, int, int, int]] = []
    cur_y = header_row_bottom

    for row in rows:
        name_lines, name_font, name_used = _fit_text(
            row.name, "display", name_px, name_min_px, med_text_max_w, 2
        )
        strength_lines, strength_font, strength_used = _fit_text(
            row.strength, "mono", strength_px, max(16, strength_px - 8), med_text_max_w, 1
        )
        tag_blocks: list[tuple[list[str], ImageFont.FreeTypeFont | ImageFont.ImageFont, int]] = []
        for tag in row.tags:
            tlns, tfnt, tpx = _fit_text(
                tag, "mono", tag_px, max(14, tag_px - 8), med_text_max_w, 1
            )
            if tlns:
                tag_blocks.append((tlns, tfnt, tpx))

        left_h = _measure_block_height(name_lines, name_font, line_gap)
        if strength_lines:
            left_h += max(4, round(5 * s)) + _measure_block_height(
                strength_lines, strength_font, line_gap
            )
        for tlns, tfnt, _ in tag_blocks:
            left_h += max(3, round(4 * s)) + _measure_block_height(tlns, tfnt, line_gap)
        left_h = max(left_h, 2 * glyph_r)

        slot_prepared: dict[
            Slot,
            list[
                tuple[
                    list[str],
                    ImageFont.FreeTypeFont | ImageFont.ImageFont,
                    int,
                    list[str],
                    ImageFont.FreeTypeFont | ImageFont.ImageFont,
                    int,
                ]
            ],
        ] = {}
        max_slot_h = 0
        for slot_key, _ in slot_columns:
            entries = row.slot_entries[slot_key]
            prep_entries = []
            slot_h = 0
            for e_idx, (dose_txt, time_txt) in enumerate(entries):
                # Dose in the display face: it is narrower than mono, so
                # "1 tableta" fits on one line in a quarter-width column.
                dlns, dfnt, dpx = _fit_text(
                    dose_txt, "display", cell_px, cell_min_px, slot_text_max_w, 2
                )
                tlns, tfnt, tpx = _fit_text(
                    time_txt, "mono", cell_px, cell_min_px, slot_text_max_w, 1
                )
                prep_entries.append((dlns, dfnt, dpx, tlns, tfnt, tpx))
                entry_h = _measure_block_height(dlns, dfnt, line_gap)
                if dlns and tlns:
                    entry_h += max(3, round(4 * s))
                entry_h += _measure_block_height(tlns, tfnt, line_gap)
                if e_idx > 0:
                    slot_h += block_gap
                slot_h += entry_h
            slot_prepared[slot_key] = prep_entries
            max_slot_h = max(max_slot_h, slot_h)

        min_row_h = max(round(108 * s), max(left_h, max_slot_h) + 2 * cell_pad_y)
        row_bottom = cur_y + min_row_h
        row_ys.append(row_bottom)

        # Left cell placement
        left_cell = (col_xs[0], cur_y, col_xs[1], row_bottom)
        glyph_cx = col_xs[0] + cell_pad_x + glyph_r
        glyph_cy = cur_y + cell_pad_y + glyph_r
        glyph_centers.append((glyph_cx, glyph_cy, glyph_r, row.glyph_index))

        ty = cur_y + cell_pad_y
        tx = col_xs[0] + med_text_left_offset
        for idx_ln, ln in enumerate(name_lines):
            if idx_ln > 0:
                ty += line_gap
            ty += add_text(ln, tx, ty, name_font, "display", name_used, INK, left_cell)
        if strength_lines:
            ty += max(4, round(5 * s))
            for ln in strength_lines:
                ty += add_text(
                    ln, tx, ty, strength_font, "mono", strength_used, MUTED, left_cell
                )
        for tlns, tfnt, tpx in tag_blocks:
            ty += max(3, round(4 * s))
            for ln in tlns:
                ty += add_text(ln, tx, ty, tfnt, "mono", tpx, COBALT, left_cell)

        # Slot cells placement
        for s_idx, (slot_key, _) in enumerate(slot_columns):
            cx0 = col_xs[s_idx + 1]
            cx1 = col_xs[s_idx + 2]
            slot_cell = (cx0, cur_y, cx1, row_bottom)
            prep_entries = slot_prepared[slot_key]
            if not prep_entries:
                continue

            total_slot_h = 0
            for e_idx, (dlns, dfnt, _, tlns, tfnt, _) in enumerate(prep_entries):
                eh = _measure_block_height(dlns, dfnt, line_gap)
                if dlns and tlns:
                    eh += max(3, round(4 * s))
                eh += _measure_block_height(tlns, tfnt, line_gap)
                if e_idx > 0:
                    total_slot_h += block_gap
                total_slot_h += eh

            sy = cur_y + max(cell_pad_y, (min_row_h - total_slot_h) // 2)
            for e_idx, (dlns, dfnt, dpx, tlns, tfnt, tpx) in enumerate(prep_entries):
                if e_idx > 0:
                    sy += block_gap
                for l_idx, ln in enumerate(dlns):
                    if l_idx > 0:
                        sy += line_gap
                    tw = _text_width(dfnt, ln)
                    lx = cx0 + (cx1 - cx0 - tw) // 2
                    sy += add_text(ln, lx, sy, dfnt, "display", dpx, INK, slot_cell)
                if dlns and tlns:
                    sy += max(3, round(4 * s))
                for ln in tlns:
                    tw = _text_width(tfnt, ln)
                    lx = cx0 + (cx1 - cx0 - tw) // 2
                    sy += add_text(ln, lx, sy, tfnt, "mono", tpx, MUTED, slot_cell)

        cur_y = row_bottom

    grid_bottom = cur_y
    grid_rect = (margin_x, grid_top, margin_x + inner_w, grid_bottom)
    y = grid_bottom + section_gap

    # 4. PRN strip
    prn_rect: tuple[int, int, int, int] | None = None
    prn_names: list[str] = []
    if prn_items:
        strip_pad_x = max(10, round(14 * u))
        strip_pad_y = max(8, round(12 * s))
        strip_inner_w = inner_w - 2 * strip_pad_x

        prn_title_lines, prn_title_font, prn_title_px = _fit_text(
            i18n.t(lang, "png.prn_title"),
            "display",
            strip_title_px,
            max(18, strip_title_px - 8),
            strip_inner_w,
            1,
        )
        prn_item_layouts: list[tuple[list[str], ImageFont.FreeTypeFont | ImageFont.ImageFont, int]] = []
        prn_body_h = 0
        for name, tags in prn_items:
            prn_names.append(name)
            item_text = f"{name} — {', '.join(tags)}" if tags else name
            ilns, ifnt, ipx = _fit_text(
                item_text,
                "mono",
                strip_body_px,
                max(16, strip_body_px - 8),
                strip_inner_w,
                2,
            )
            prn_item_layouts.append((ilns, ifnt, ipx))
            prn_body_h += _measure_block_height(ilns, ifnt, line_gap) + max(4, round(6 * s))

        prn_h = (
            strip_pad_y
            + _measure_block_height(prn_title_lines, prn_title_font, line_gap)
            + max(6, round(8 * s))
            + prn_body_h
            + strip_pad_y
        )
        prn_rect = (margin_x, y, margin_x + inner_w, y + prn_h)
        py = y + strip_pad_y
        for ln in prn_title_lines:
            py += add_text(
                ln,
                margin_x + strip_pad_x,
                py,
                prn_title_font,
                "display",
                prn_title_px,
                INK,
                prn_rect,
            )
        py += max(6, round(8 * s))
        for ilns, ifnt, ipx in prn_item_layouts:
            for idx_ln, ln in enumerate(ilns):
                if idx_ln > 0:
                    py += line_gap
                py += add_text(
                    ln,
                    margin_x + strip_pad_x,
                    py,
                    ifnt,
                    "mono",
                    ipx,
                    INK,
                    prn_rect,
                )
            py += max(4, round(6 * s))
        y = prn_rect[3] + section_gap

    # 5. Alerts strip
    alert_rects: list[tuple[tuple[int, int, int, int], str]] = []
    if alerts:
        alert_pad_x = max(10, round(14 * u))
        alert_pad_y = max(8, round(10 * s))
        alert_inner_w = inner_w - 2 * alert_pad_x
        for raw_level, label_a, label_b in alerts:
            raw_up = raw_level.strip().upper()
            level_key = _LEVEL_KEY_MAP.get(raw_up)
            level_up = i18n.t(lang, level_key) if level_key is not None else raw_up
            is_major = level_key == "level.major"
            prefix = "!!" if is_major else "!"
            text_line = f"{prefix} {level_up}  {_bare_name(label_a)} + {_bare_name(label_b)}"
            alns, afnt, apx = _fit_text(
                text_line,
                "mono",
                strip_body_px,
                max(16, strip_body_px - 8),
                alert_inner_w,
                2,
            )
            ah = (
                alert_pad_y
                + _measure_block_height(alns, afnt, line_gap)
                + alert_pad_y
            )
            arect = (margin_x, y, margin_x + inner_w, y + ah)
            alert_rects.append((arect, level_up))
            fg = PAPER if is_major else INK
            ay = y + alert_pad_y
            for idx_ln, ln in enumerate(alns):
                if idx_ln > 0:
                    ay += line_gap
                ay += add_text(
                    ln,
                    margin_x + alert_pad_x,
                    ay,
                    afnt,
                    "mono",
                    apx,
                    fg,
                    arect,
                )
            y = arect[3] + max(6, round(8 * s))

        note_text = i18n.t(lang, "png.alerts_note")
        nlns, nfnt, npx = _fit_text(
            note_text, "mono", strip_body_px, max(16, strip_body_px - 8), inner_w, 2
        )
        nh = _measure_block_height(nlns, nfnt, line_gap)
        note_cell = (margin_x, y, margin_x + inner_w, y + nh + 2)
        ny = y
        for idx_ln, ln in enumerate(nlns):
            if idx_ln > 0:
                ny += line_gap
            ny += add_text(ln, margin_x, ny, nfnt, "mono", npx, INK, note_cell)
        y = note_cell[3] + section_gap

    # 6. Footer
    footer_lines_raw = (
        i18n.t(lang, "png.footer_1"),
        i18n.t(lang, "png.footer_2"),
        i18n.t(lang, "png.footer_3"),
    )
    footer_prepared: list[tuple[list[str], ImageFont.FreeTypeFont | ImageFont.ImageFont, int]] = []
    footer_h = 0
    for f_idx, raw in enumerate(footer_lines_raw):
        flns, ffnt, fpx = _fit_text(
            raw, "mono", footer_px, max(16, footer_px - 6), inner_w, 2
        )
        footer_prepared.append((flns, ffnt, fpx))
        if f_idx > 0:
            footer_h += max(4, round(6 * s))
        footer_h += _measure_block_height(flns, ffnt, line_gap)

    min_footer_rule_y = y
    needed_total_h = min_footer_rule_y + max(10, round(14 * s)) + footer_h + margin_y
    if size == "phone":
        final_height = max(base_height, needed_total_h)
    else:
        final_height = base_height

    footer_rule_y = max(
        min_footer_rule_y,
        final_height - margin_y - footer_h - max(10, round(14 * s)),
    )
    fy = footer_rule_y + max(10, round(14 * s))
    footer_cell = (margin_x, fy, margin_x + inner_w, final_height - margin_y + 2)
    for f_idx, (flns, ffnt, fpx) in enumerate(footer_prepared):
        if f_idx > 0:
            fy += max(4, round(6 * s))
        color = INK if f_idx == 0 else MUTED
        for idx_ln, ln in enumerate(flns):
            if idx_ln > 0:
                fy += line_gap
            fy += add_text(ln, margin_x, fy, ffnt, "mono", fpx, color, footer_cell)

    layout = ScheduleLayout(
        width=width,
        height=final_height,
        dpi=dpi,
        scale_u=u,
        margin_x=margin_x,
        margin_y=margin_y,
        header_rule_y=header_rule_y,
        grid_rect=grid_rect,
        col_xs=col_xs,
        header_row_bottom=header_row_bottom,
        row_ys=row_ys,
        row_specs=rows,
        glyph_centers=glyph_centers,
        prn_rect=prn_rect,
        prn_names=prn_names,
        alert_rects=alert_rects,
        alert_rows=list(alerts),
        footer_rule_y=footer_rule_y,
        grid_line_nos=[r.line_no for r in rows],
        text_boxes=text_boxes,
        _text_ops=text_ops,
    )
    return layout, needed_total_h


def _layout(
    lines: list[PrescriptionLine],
    alerts: list[tuple[str, str, str]],
    start: date,
    size: Literal["phone", "print"],
    lang: str = "es",
) -> ScheduleLayout:
    rows, prn_items = _build_row_specs(lines, lang=lang)
    target_h = 1920 if size == "phone" else 3508
    min_compact = 0.72 if size == "phone" else 0.55

    compact = 1.0
    layout, needed_h = _layout_pass(
        rows, prn_items, alerts, start, size, compact, lang=lang
    )
    if needed_h <= target_h:
        # Short schedules: grow the type so the card fills the page instead
        # of leaving the bottom half empty (easier to read on a lock screen
        # or a fridge door). Stop at the largest size that still fits.
        grow = compact
        while grow < 1.6:
            grow = round(grow + 0.1, 3)
            bigger, bigger_h = _layout_pass(
                rows, prn_items, alerts, start, size, grow, lang=lang
            )
            if bigger_h > round(target_h * 0.9):
                break
            layout = bigger
        return layout
    while needed_h > target_h and compact > min_compact:
        compact = max(min_compact, round(compact - 0.06, 3))
        layout, needed_h = _layout_pass(
            rows, prn_items, alerts, start, size, compact, lang=lang
        )
        if compact == min_compact:
            break
    return layout


def _draw_slot_icon(
    draw: ImageDraw.ImageDraw,
    slot: Slot,
    cx: int,
    cy: int,
    radius: int,
    stroke: int,
) -> None:
    r = max(8, radius)
    w = max(2, stroke)

    if slot == "manana":
        # Sunrise: half circle on a horizon line with 3 rays
        hy = cy + r // 3
        draw.line([(cx - r, hy), (cx + r, hy)], fill=INK, width=w)
        sr = max(4, round(r * 0.52))
        draw.pieslice(
            [cx - sr, hy - sr, cx + sr, hy + sr],
            start=180,
            end=360,
            fill=INK,
        )
        ray_in = sr + max(2, round(r * 0.16))
        ray_out = r
        for deg in (-135, -90, -45):
            rad = math.radians(deg)
            x0 = cx + round(math.cos(rad) * ray_in)
            y0 = hy + round(math.sin(rad) * ray_in)
            x1 = cx + round(math.cos(rad) * ray_out)
            y1 = hy + round(math.sin(rad) * ray_out)
            draw.line([(x0, y0), (x1, y1)], fill=INK, width=w)
    elif slot == "mediodia":
        # Sun: circle + 8 rays
        sr = max(4, round(r * 0.44))
        draw.ellipse([cx - sr, cy - sr, cx + sr, cy + sr], fill=INK)
        ray_in = sr + max(2, round(r * 0.18))
        ray_out = r
        for k in range(8):
            rad = math.radians(k * 45)
            x0 = cx + round(math.cos(rad) * ray_in)
            y0 = cy + round(math.sin(rad) * ray_in)
            x1 = cx + round(math.cos(rad) * ray_out)
            y1 = cy + round(math.sin(rad) * ray_out)
            draw.line([(x0, y0), (x1, y1)], fill=INK, width=w)
    elif slot == "tarde":
        # Sunset: half circle under a horizon line plus 2 short rays
        hy = cy - r // 6
        draw.line([(cx - r, hy), (cx + r, hy)], fill=INK, width=w)
        sr = max(4, round(r * 0.52))
        draw.pieslice(
            [cx - sr, hy - sr, cx + sr, hy + sr],
            start=0,
            end=180,
            fill=INK,
        )
        ray_in = max(3, round(r * 0.35))
        ray_out = round(r * 0.78)
        for deg in (-135, -45):
            rad = math.radians(deg)
            x0 = cx + round(math.cos(rad) * ray_in)
            y0 = hy + round(math.sin(rad) * ray_in)
            x1 = cx + round(math.cos(rad) * ray_out)
            y1 = hy + round(math.sin(rad) * ray_out)
            draw.line([(x0, y0), (x1, y1)], fill=INK, width=w)
    else:
        # Moon: crescent made of two circles
        mr = max(6, round(r * 0.78))
        draw.ellipse([cx - mr, cy - mr, cx + mr, cy + mr], fill=INK)
        cut_r = max(4, round(mr * 0.82))
        cut_cx = cx + round(mr * 0.44)
        cut_cy = cy - round(mr * 0.16)
        draw.ellipse(
            [cut_cx - cut_r, cut_cy - cut_r, cut_cx + cut_r, cut_cy + cut_r],
            fill=PAPER,
        )


def _draw_med_glyph(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    radius: int,
    glyph_index: int,
    stroke: int,
) -> None:
    idx = glyph_index % 6
    color = MED_COLORS[idx]
    r = max(8, radius)
    w = max(2, stroke)

    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=w)

    ir = max(3, round(r * 0.44))
    if idx == 0:
        draw.ellipse([cx - ir, cy - ir, cx + ir, cy + ir], fill=color)
    elif idx == 1:
        draw.rectangle([cx - ir, cy - ir, cx + ir, cy + ir], fill=color)
    elif idx == 2:
        pts = [
            (cx, cy - ir),
            (cx + ir, cy + ir),
            (cx - ir, cy + ir),
        ]
        draw.polygon(pts, fill=color)
    elif idx == 3:
        pts = [
            (cx, cy - ir - 1),
            (cx + ir + 1, cy),
            (cx, cy + ir + 1),
            (cx - ir - 1, cy),
        ]
        draw.polygon(pts, fill=color)
    elif idx == 4:
        pts = []
        for k in range(6):
            rad = math.radians(k * 60 - 90)
            pts.append((cx + round(math.cos(rad) * ir), cy + round(math.sin(rad) * ir)))
        draw.polygon(pts, fill=color)
    else:
        cr = max(4, round(r * 0.48))
        draw.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=color)
        cut_r = max(3, round(cr * 0.8))
        cut_cx = cx + round(cr * 0.42)
        draw.ellipse(
            [cut_cx - cut_r, cy - cut_r, cut_cx + cut_r, cy + cut_r],
            fill=PAPER,
        )


def render_schedule_png(
    lines: list[PrescriptionLine],
    alerts: list[tuple[str, str, str]],
    start: date,
    size: Literal["phone", "print"],
    lang: str = "es",
) -> bytes:
    """Render a deterministic AHRQ-style pill card PNG for phone (1080x1920) or A4 print."""
    layout = _layout(lines, alerts, start, size, lang=lang)
    img = Image.new("RGB", (layout.width, layout.height), PAPER)
    draw = ImageDraw.Draw(img)

    u = layout.scale_u
    thick = max(3, round(4 * u))
    border = max(2, round(2 * u))
    thin = max(1, round(1.5 * u))

    # Header thick rule
    draw.line(
        [
            (layout.margin_x, layout.header_rule_y),
            (layout.width - layout.margin_x, layout.header_rule_y),
        ],
        fill=INK,
        width=thick,
    )

    # Grid outer border & internal lines
    gx0, gy0, gx1, gy1 = layout.grid_rect
    draw.rectangle([gx0, gy0, gx1, gy1], outline=INK, width=border)
    draw.line(
        [(gx0, layout.header_row_bottom), (gx1, layout.header_row_bottom)],
        fill=INK,
        width=border,
    )
    for col_x in layout.col_xs[1:-1]:
        draw.line([(col_x, gy0), (col_x, gy1)], fill=RULE, width=thin)
    for row_y in layout.row_ys[1:-1]:
        draw.line([(gx0, row_y), (gx1, row_y)], fill=RULE, width=thin)

    # Column header icons
    icon_r = max(12, round(18 * u))
    icon_cy = gy0 + max(18, round(28 * u))
    for idx, slot_key in enumerate(_SLOT_KEYS):
        cx = (layout.col_xs[idx + 1] + layout.col_xs[idx + 2]) // 2
        _draw_slot_icon(draw, slot_key, cx, icon_cy, icon_r, border)

    # Medicine glyphs
    for cx, cy, r, glyph_idx in layout.glyph_centers:
        _draw_med_glyph(draw, cx, cy, r, glyph_idx, border)

    # PRN strip border
    if layout.prn_rect is not None:
        px0, py0, px1, py1 = layout.prn_rect
        draw.rectangle([px0, py0, px1, py1], outline=INK, width=border)
        draw.rectangle(
            [px0, py0, px0 + max(4, round(5 * u)), py1],
            fill=INK,
        )

    # Alerts strip boxes
    for arect, level_up in layout.alert_rects:
        ax0, ay0, ax1, ay1 = arect
        if _LEVEL_KEY_MAP.get(level_up.strip().upper()) == "level.major":
            draw.rectangle([ax0, ay0, ax1, ay1], fill=STAMP_RED, outline=INK, width=border)
        else:
            draw.rectangle([ax0, ay0, ax1, ay1], fill=PAPER, outline=INK, width=border)
            draw.rectangle(
                [ax0, ay0, ax0 + max(5, round(6 * u)), ay1],
                fill=STAMP_RED,
            )

    # Footer rule
    draw.line(
        [
            (layout.margin_x, layout.footer_rule_y),
            (layout.width - layout.margin_x, layout.footer_rule_y),
        ],
        fill=RULE,
        width=thin,
    )

    # All text operations
    for op in layout._text_ops:
        font = load_font(op.role, op.font_px)
        draw.text((op.x, op.y), op.text, fill=op.color, font=font)

    buf = io.BytesIO()
    save_kwargs: dict[str, object] = {"format": "PNG", "optimize": False}
    if layout.dpi is not None:
        save_kwargs["dpi"] = layout.dpi
    img.save(buf, **save_kwargs)
    return buf.getvalue()
