from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from app import db, pipeline, review
from app.extract import ImageInput
from app.match import Reconciliation, reconcile
from app.schedule import BOGOTA
from app.schemas import ExtractionResult

BASE_DIR = Path(__file__).resolve().parent.parent

MAX_IMAGES = 10
MAX_TOTAL_BYTES = 60 * 1024 * 1024
MAX_EXTRACTION_JSON_CHARS = 200_000
_READ_CHUNK_SIZE = 65536

FLAG_LABELS: dict[str, str] = {
    "NOT_VERIFIED": "No verificado en INVIMA",
    "MISSING_BOX": "Falta la caja",
    "EXTRA_BOX": "Caja sin fórmula",
    "STRENGTH_MISMATCH": "La concentración no coincide con la caja",
    "NEEDS_REVIEW": "Revise este dato",
}

SLOT_SECTIONS: tuple[tuple[str, str], ...] = (
    ("manana", "Mañana"),
    ("mediodia", "Mediodía"),
    ("tarde", "Tarde"),
    ("noche", "Noche"),
)

_DISPLAY_FIELDS: tuple[str, ...] = (
    "strength",
    "dose",
    "frequency",
    "duration",
    "instructions",
)

_MAX_CADA_RE = re.compile(r"^max_cada_(\d+)h$")
_FORM_FIELD_RE = re.compile(r"^(f|ok)-(\d{1,3})-([a-z_]+)$")

app = FastAPI(title="MediClaro")

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def _format_tag(tag: str) -> str:
    if tag == "ayunas":
        return "en ayunas"
    match = _MAX_CADA_RE.match(tag)
    if match:
        return f"máximo cada {match.group(1)} horas"
    return tag


def _parse_elapsed_s(raw: Any) -> float | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    return val if math.isfinite(val) and val >= 0 else None


async def _read_upload_bounded(
    upload: UploadFile, remaining_bytes: int
) -> tuple[bytes, bool]:
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await upload.read(_READ_CHUNK_SIZE)
        if not chunk:
            break
        size += len(chunk)
        if size > remaining_bytes:
            return b"", True
        chunks.append(chunk)
    return b"".join(chunks), False


def _run_pipeline_sync(prepared_images: list[ImageInput]) -> pipeline.RunResult:
    conn = db.connect()
    try:
        result = pipeline.run(prepared_images, conn)
        if result.error_message is None and result.extraction is not None:
            prepared = review.prepare_lines(result.extraction)
            if prepared != result.extraction:
                result = pipeline.finish(
                    prepared, conn, result.model_used, result.elapsed_s
                )
        return result
    finally:
        conn.close()


def _reconcile_sync(extraction: ExtractionResult) -> Reconciliation:
    conn = db.connect()
    try:
        return reconcile(conn, extraction)
    finally:
        conn.close()


def _finish_pipeline_sync(
    extraction: ExtractionResult,
    model_used: str | None,
    elapsed_s: float | None,
) -> pipeline.RunResult:
    conn = db.connect()
    try:
        return pipeline.finish(extraction, conn, model_used, elapsed_s)
    finally:
        conn.close()


def _line_index_map(reconciliation: Reconciliation | None) -> dict[int, int]:
    if reconciliation is None:
        return {}
    return {
        lr.line.line_no: idx for idx, lr in enumerate(reconciliation.lines)
    }


def _build_revisar_context(
    extraction: ExtractionResult,
    reconciliation: Reconciliation,
    items: list[review.ReviewItem],
    model_used: str | None,
    elapsed_s: float | None,
    *,
    edits: dict[tuple[int, str], str] | None = None,
    confirmed: set[tuple[int, str]] | None = None,
    alert_message: str | None = None,
) -> dict[str, Any]:
    edits_map = edits or {}
    confirmed_set = confirmed or set()
    items_by_key = {(item.line_no, item.field): item for item in items}
    index_map = _line_index_map(reconciliation)
    pending_count = len(review.missing_confirmations(items, confirmed_set))

    entries: list[dict[str, Any]] = []
    for lr in reconciliation.lines:
        line = lr.line
        line_no = line.line_no
        med_label = (
            line.name_as_written.value
            or line.active_ingredient.value
            or f"Línea {line_no}"
        ).strip()

        field_order: list[str] = []
        if (line_no, "name_as_written") in items_by_key:
            field_order.append("name_as_written")
        field_order.extend(_DISPLAY_FIELDS)

        fields: list[dict[str, Any]] = []
        for field_name in field_order:
            fv = getattr(line, field_name)
            key = (line_no, field_name)
            item = items_by_key.get(key)
            needs_review = item is not None

            if key in edits_map:
                input_value = edits_map[key]
            elif fv.unreadable or fv.value is None:
                input_value = ""
            else:
                input_value = fv.value

            fields.append(
                {
                    "name": field_name,
                    "label": review.FIELD_LABELS[field_name],
                    "value": fv.value,
                    "input_value": input_value,
                    "needs_review": needs_review,
                    "reason_text": (
                        review.REASON_MESSAGES.get(item.reason, "")
                        if item is not None
                        else ""
                    ),
                    "checked": key in confirmed_set,
                }
            )

        other_flags = [
            flag
            for flag in lr.flags
            if flag != "NOT_VERIFIED" and flag != "NEEDS_REVIEW"
        ]

        entries.append(
            {
                "line_no": line_no,
                "glyph_index": index_map.get(line_no, 0),
                "med_label": med_label,
                "name_needs_review": (line_no, "name_as_written") in items_by_key,
                "verified": lr.cum is not None,
                "other_flags": other_flags,
                "fields": fields,
            }
        )

    extraction_json = json.dumps(
        extraction.model_dump(mode="json"),
        ensure_ascii=False,
    )

    return {
        "entries": entries,
        "extra_boxes": reconciliation.extra_boxes,
        "flag_labels": FLAG_LABELS,
        "extraction_json": extraction_json,
        "model_used": model_used,
        "elapsed_s": elapsed_s,
        "pending_count": pending_count,
        "alert_message": alert_message,
    }


def _build_resultado_context(result: pipeline.RunResult) -> dict[str, Any]:
    slots: list[dict[str, Any]] = []
    prn_items: list[dict[str, Any]] = []
    unscheduled_review_names: list[str] = []
    lines_json = ""
    line_index_map = _line_index_map(result.reconciliation)

    if result.reconciliation is not None and result.schedule is not None:
        doses_by_slot: dict[str, list[dict[str, Any]]] = {
            slot_key: [] for slot_key, _ in SLOT_SECTIONS
        }
        scheduled_line_nos: set[int] = set()
        for dose in result.schedule.doses:
            scheduled_line_nos.add(dose.line_no)
            doses_by_slot[dose.slot].append(
                {
                    "line_no": dose.line_no,
                    "time_str": dose.time.strftime("%H:%M"),
                    "name": dose.name,
                    "dose_text": dose.dose_text,
                    "tags": [_format_tag(tag) for tag in dose.tags],
                }
            )

        for slot_key, slot_label in SLOT_SECTIONS:
            slots.append(
                {
                    "key": slot_key,
                    "label": slot_label,
                    "doses": doses_by_slot[slot_key],
                }
            )

        prn_line_nos: set[int] = set()
        for line_no, name, tags in result.schedule.prn:
            prn_line_nos.add(line_no)
            prn_items.append(
                {
                    "line_no": line_no,
                    "name": name,
                    "tags": [_format_tag(tag) for tag in tags],
                }
            )

        review_set = set(result.schedule.needs_review_lines)
        for line_res in result.reconciliation.lines:
            line = line_res.line
            if (
                line.line_no in review_set
                and line.line_no not in scheduled_line_nos
                and line.line_no not in prn_line_nos
            ):
                label = (
                    line.name_as_written.value
                    or line.active_ingredient.value
                    or f"Línea {line.line_no}"
                ).strip()
                unscheduled_review_names.append(label)

        lines_json = pipeline.lines_to_json(
            [line_res.line for line_res in result.reconciliation.lines]
        )

    return {
        "result": result,
        "flag_labels": FLAG_LABELS,
        "slots": slots,
        "prn_items": prn_items,
        "unscheduled_review_names": unscheduled_review_names,
        "lines_json": lines_json,
        "line_index_map": line_index_map,
    }


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/analizar", response_class=HTMLResponse)
async def analizar(
    request: Request,
    formula: UploadFile | None = File(default=None),
    cajas: list[UploadFile] | None = File(default=None),
):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_TOTAL_BYTES:
                return templates.TemplateResponse(
                    request=request,
                    name="index.html",
                    context={
                        "error_message": (
                            "Las fotos superan el tamaño máximo total de 60 MB."
                        )
                    },
                    status_code=413,
                )
        except ValueError:
            pass

    uploads: list[UploadFile] = []
    if formula is not None:
        uploads.append(formula)
    if cajas:
        uploads.extend(cajas)

    raw_files: list[tuple[str, bytes]] = []
    total_bytes = 0

    for upload in uploads:
        filename = (upload.filename or "").strip()
        remaining = MAX_TOTAL_BYTES - total_bytes
        data, exceeded = await _read_upload_bounded(upload, remaining)
        await upload.close()

        if exceeded:
            return templates.TemplateResponse(
                request=request,
                name="index.html",
                context={
                    "error_message": (
                        "Las fotos superan el tamaño máximo total de 60 MB."
                    )
                },
                status_code=413,
            )

        if not filename and not data:
            continue

        total_bytes += len(data)
        raw_files.append((filename or "imagen", data))

    if not raw_files:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "error_message": (
                    "Seleccione al menos una foto de su fórmula o de las cajas."
                )
            },
            status_code=400,
        )

    if len(raw_files) > MAX_IMAGES:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "error_message": (
                    f"Puede subir como máximo {MAX_IMAGES} fotos por consulta."
                )
            },
            status_code=400,
        )

    prepared_images: list[ImageInput] = []
    for filename, data in raw_files:
        try:
            prepared = await run_in_threadpool(
                pipeline.prepare_image, data, filename
            )
        except ValueError as err:
            return templates.TemplateResponse(
                request=request,
                name="index.html",
                context={"error_message": str(err)},
                status_code=400,
            )
        prepared_images.append(prepared)

    result = await run_in_threadpool(_run_pipeline_sync, prepared_images)
    if (
        result.error_message
        or result.extraction is None
        or result.reconciliation is None
    ):
        context = _build_resultado_context(result)
        return templates.TemplateResponse(
            request=request,
            name="resultado.html",
            context=context,
        )

    items = review.review_items(result.extraction, result.reconciliation)
    context = _build_revisar_context(
        result.extraction,
        result.reconciliation,
        items,
        result.model_used,
        result.elapsed_s,
    )
    return templates.TemplateResponse(
        request=request,
        name="revisar.html",
        context=context,
    )


@app.post("/confirmar", response_class=HTMLResponse)
async def confirmar(request: Request):
    form = await request.form()
    raw_extraction_json = form.get("extraction_json")
    raw_model_used = form.get("model_used")
    raw_elapsed_s = form.get("elapsed_s")

    model_used = (
        raw_model_used.strip()
        if isinstance(raw_model_used, str) and raw_model_used.strip()
        else None
    )
    elapsed_s = _parse_elapsed_s(raw_elapsed_s)

    if (
        not isinstance(raw_extraction_json, str)
        or not raw_extraction_json
        or len(raw_extraction_json) > MAX_EXTRACTION_JSON_CHARS
    ):
        error_result = pipeline.RunResult(
            extraction=None,
            reconciliation=None,
            schedule=None,
            model_used=None,
            elapsed_s=None,
            error_message="No se pudieron leer los datos de la fórmula.",
        )
        return templates.TemplateResponse(
            request=request,
            name="resultado.html",
            context=_build_resultado_context(error_result),
            status_code=400,
        )

    try:
        extraction = ExtractionResult.model_validate_json(raw_extraction_json)
    except (ValueError, ValidationError):
        error_result = pipeline.RunResult(
            extraction=None,
            reconciliation=None,
            schedule=None,
            model_used=None,
            elapsed_s=None,
            error_message="No se pudieron leer los datos de la fórmula.",
        )
        return templates.TemplateResponse(
            request=request,
            name="resultado.html",
            context=_build_resultado_context(error_result),
            status_code=400,
        )

    edits: dict[tuple[int, str], str] = {}
    confirmed: set[tuple[int, str]] = set()
    for key, val in form.multi_items():
        if not isinstance(val, str):
            continue
        match = _FORM_FIELD_RE.match(key)
        if not match:
            continue
        prefix, line_no_str, field_name = match.groups()
        line_no = int(line_no_str)
        if prefix == "f":
            edits[(line_no, field_name)] = val
        elif prefix == "ok" and val:
            confirmed.add((line_no, field_name))

    prepared = review.prepare_lines(extraction)
    pre_reconciliation = await run_in_threadpool(_reconcile_sync, prepared)
    required_items = review.review_items(prepared, pre_reconciliation)
    missing = review.missing_confirmations(required_items, confirmed)

    if missing:
        alert_message = f"Faltan {len(missing)} por revisar."
        context = _build_revisar_context(
            prepared,
            pre_reconciliation,
            required_items,
            model_used,
            elapsed_s,
            edits=edits,
            confirmed=confirmed,
            alert_message=alert_message,
        )
        return templates.TemplateResponse(
            request=request,
            name="revisar.html",
            context=context,
            status_code=400,
        )

    edited_extraction = review.apply_edits(prepared, edits)
    result = await run_in_threadpool(
        _finish_pipeline_sync, edited_extraction, model_used, elapsed_s
    )
    context = _build_resultado_context(result)
    return templates.TemplateResponse(
        request=request,
        name="resultado.html",
        context=context,
    )


@app.post("/calendario.ics")
async def calendario_ics(lines_json: str = Form(...)):
    try:
        lines = pipeline.lines_from_json(lines_json)
    except (ValueError, ValidationError):
        return PlainTextResponse(
            "No se pudieron leer los datos de la fórmula para generar el calendario.",
            status_code=400,
        )

    today_colombia = datetime.now(BOGOTA).date()
    ics_content = pipeline.ics_for(lines, today_colombia)
    return Response(
        content=ics_content,
        media_type="text/calendar",
        headers={
            "Content-Disposition": 'attachment; filename="mediclaro.ics"'
        },
    )
