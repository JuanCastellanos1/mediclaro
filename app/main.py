from __future__ import annotations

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

from app import db, pipeline
from app.extract import ImageInput
from app.schedule import BOGOTA

BASE_DIR = Path(__file__).resolve().parent.parent

MAX_IMAGES = 10
MAX_TOTAL_BYTES = 60 * 1024 * 1024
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

_MAX_CADA_RE = re.compile(r"^max_cada_(\d+)h$")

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
        return pipeline.run(prepared_images, conn)
    finally:
        conn.close()


def _build_resultado_context(result: pipeline.RunResult) -> dict[str, Any]:
    slots: list[dict[str, Any]] = []
    prn_items: list[dict[str, Any]] = []
    unscheduled_review_names: list[str] = []
    lines_json = ""

    if result.reconciliation is not None and result.schedule is not None:
        doses_by_slot: dict[str, list[dict[str, Any]]] = {
            slot_key: [] for slot_key, _ in SLOT_SECTIONS
        }
        scheduled_line_nos: set[int] = set()
        for dose in result.schedule.doses:
            scheduled_line_nos.add(dose.line_no)
            doses_by_slot[dose.slot].append(
                {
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
