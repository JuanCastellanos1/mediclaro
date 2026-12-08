from __future__ import annotations

import io
import json
import sqlite3
import time as time_mod
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, time

from PIL import Image, ImageOps, UnidentifiedImageError

from app import i18n
from app.extract import ExtractionError, ImageInput, error_message_for, extract
from app.match import Reconciliation, reconcile
from app.schedule import DEFAULT_WAKE, Schedule, build_schedule, to_ics
from app.schemas import ExtractionResult, PrescriptionLine

MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_IMAGE_SIDE = 1800
JPEG_QUALITY = 85

ExtractorFn = Callable[[list[ImageInput]], tuple[ExtractionResult, str]]


@dataclass
class RunResult:
    extraction: ExtractionResult | None
    reconciliation: Reconciliation | None
    schedule: Schedule | None
    model_used: str | None
    elapsed_s: float | None
    error_message: str | None = None


def prepare_image(data: bytes, filename: str, lang: str = "es") -> ImageInput:
    """Validate, EXIF-orient, convert to RGB, downscale (<=1800 px), and JPEG-encode in memory."""
    if not data:
        raise ValueError(i18n.t(lang, "error.image_empty", name=filename))
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(i18n.t(lang, "error.image_too_large", name=filename))

    try:
        with Image.open(io.BytesIO(data)) as opened:
            img = ImageOps.exif_transpose(opened)
            if img.mode in ("RGBA", "LA") or (
                img.mode == "P" and "transparency" in img.info
            ):
                rgba = img.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.getchannel("A"))
                img = background
            elif img.mode != "RGB":
                img = img.convert("RGB")

            if max(img.size) > MAX_IMAGE_SIDE:
                img.thumbnail(
                    (MAX_IMAGE_SIDE, MAX_IMAGE_SIDE),
                    Image.Resampling.LANCZOS,
                )

            out = io.BytesIO()
            img.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError(
            i18n.t(lang, "error.image_invalid", name=filename)
        ) from exc

    return ImageInput(data=out.getvalue(), mime_type="image/jpeg")


def finish(
    extraction: ExtractionResult,
    conn: sqlite3.Connection,
    model_used: str | None,
    elapsed_s: float | None,
    wake: time = DEFAULT_WAKE,
    lang: str = "es",
) -> RunResult:
    """Run CUM reconciliation and daily schedule construction on an ExtractionResult."""
    reconciliation = reconcile(conn, extraction)
    schedule = build_schedule(
        [line_res.line for line_res in reconciliation.lines],
        wake=wake,
        lang=lang,
    )
    return RunResult(
        extraction=extraction,
        reconciliation=reconciliation,
        schedule=schedule,
        model_used=model_used,
        elapsed_s=elapsed_s,
        error_message=None,
    )


def run(
    images: list[ImageInput],
    conn: sqlite3.Connection,
    wake: time = DEFAULT_WAKE,
    extractor: ExtractorFn | None = None,
    lang: str = "es",
) -> RunResult:
    """Run extraction, CUM reconciliation, and daily schedule construction."""
    extract_fn = extract if extractor is None else extractor
    started = time_mod.perf_counter()
    try:
        extraction, model_used = extract_fn(images)
    except ExtractionError as err:
        return RunResult(
            extraction=None,
            reconciliation=None,
            schedule=None,
            model_used=None,
            elapsed_s=None,
            error_message=error_message_for(err, lang),
        )

    result = finish(extraction, conn, model_used, None, wake=wake, lang=lang)
    result.elapsed_s = round(time_mod.perf_counter() - started, 2)
    return result


def lines_to_json(lines: list[PrescriptionLine]) -> str:
    """Serialize PrescriptionLine objects to a JSON string for hidden form transport."""
    return json.dumps(
        [line.model_dump(mode="json") for line in lines],
        ensure_ascii=False,
    )


def lines_from_json(s: str, lang: str = "es") -> list[PrescriptionLine]:
    """Deserialize a JSON string back into a list of PrescriptionLine objects."""
    raw = json.loads(s)
    if not isinstance(raw, list):
        raise ValueError(i18n.t(lang, "error.lines_not_list"))
    return [PrescriptionLine.model_validate(item) for item in raw]


def ics_for(
    lines: list[PrescriptionLine],
    start: date,
    wake: time = DEFAULT_WAKE,
    lang: str = "es",
) -> str:
    """Build a schedule and serialize it to iCalendar (.ics) starting at `start`."""
    return to_ics(build_schedule(lines, wake=wake, lang=lang), lines, start, lang=lang)
