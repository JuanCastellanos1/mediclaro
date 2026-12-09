from __future__ import annotations

import json
import logging
import math
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from app import db, explain, fda, i18n, interactions, pipeline, ratelimit, review, schedule_image
from app.extract import ImageInput
from app.match import Reconciliation, reconcile
from app.schedule import BOGOTA, duration_days
from app.schemas import ExtractionResult

logger = logging.getLogger("mediclaro.main")

BASE_DIR = Path(__file__).resolve().parent.parent

MAX_IMAGES = 10
MAX_TOTAL_BYTES = 60 * 1024 * 1024
MAX_EXTRACTION_JSON_CHARS = 200_000
MAX_CONFIRMED_LINES = 30
MAX_CONFIRMED_BOXES = 12
_READ_CHUNK_SIZE = 65536
_INTERACTION_DEADLINE_S = 12.0
_LANG_COOKIE_MAX_AGE_S = 365 * 24 * 60 * 60

_FLAG_KEYS: dict[str, str] = {
    "NOT_VERIFIED": "flag.not_verified",
    "MISSING_BOX": "flag.missing_box",
    "EXTRA_BOX": "flag.extra_box",
    "STRENGTH_MISMATCH": "flag.strength_mismatch",
    "NEEDS_REVIEW": "flag.needs_review",
}

FLAG_LABELS: dict[str, str] = {
    flag: i18n.t(i18n.DEFAULT, key) for flag, key in _FLAG_KEYS.items()
}

_SLOT_KEYS: tuple[str, ...] = ("manana", "mediodia", "tarde", "noche")

SLOT_SECTIONS: tuple[tuple[str, str], ...] = tuple(
    (slot_key, i18n.t(i18n.DEFAULT, f"slot.{slot_key}")) for slot_key in _SLOT_KEYS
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


def _request_lang(request: Request) -> str:
    return getattr(request.state, "lang", None) or i18n.lang_from_request(request)


def _i18n_context(request: Request) -> dict[str, Any]:
    lang = _request_lang(request)
    return {
        "lang": lang,
        "t": lambda key, **kw: i18n.t(lang, key, **kw),
        "other_lang": "en" if lang == "es" else "es",
    }


templates = Jinja2Templates(
    directory=str(BASE_DIR / "templates"),
    context_processors=[_i18n_context],
)

# Routes that spend Gemini quota, and their rate-limit bucket (app/ratelimit.py).
_LIMITED_ROUTES = {"/analizar": "scan", "/ejemplo": "scan", "/alertas": "alerts"}


@app.middleware("http")
async def limit_quota_routes(request: Request, call_next):
    bucket = _LIMITED_ROUTES.get(request.url.path) if request.method == "POST" else None
    if bucket is not None:
        edge_header = ratelimit.client_ip_header()
        edge_ip = request.headers.get(edge_header, "").strip() if edge_header else ""
        client = edge_ip or ratelimit.client_address(
            request.client.host if request.client else None,
            request.headers.get("x-forwarded-for"),
            ratelimit.trusted_proxies(),
        )
        scope = ratelimit.limiter.check(bucket, client)
        if scope is not None:
            # Checked before the upload is read, so a blocked client costs nothing.
            return templates.TemplateResponse(
                request=request,
                name="limite.html",
                context={"scope": scope},
                status_code=429,
                headers={"Retry-After": "3600"},
            )
    return await call_next(request)


@app.middleware("http")
async def set_language(request: Request, call_next):
    lang = i18n.lang_from_request(request)
    request.state.lang = lang
    response = await call_next(request)
    raw_query_lang = request.query_params.get("lang")
    if isinstance(raw_query_lang, str):
        query_lang = raw_query_lang.strip().lower()
        if query_lang in i18n.SUPPORTED:
            response.set_cookie(
                key=i18n.COOKIE,
                value=query_lang,
                max_age=_LANG_COOKIE_MAX_AGE_S,
                samesite="lax",
                httponly=False,
                path="/",
            )
    return response


def _flag_labels(lang: str = "es") -> dict[str, str]:
    return {flag: i18n.t(lang, key) for flag, key in _FLAG_KEYS.items()}


def _slot_sections(lang: str = "es") -> tuple[tuple[str, str], ...]:
    return tuple((slot_key, i18n.t(lang, f"slot.{slot_key}")) for slot_key in _SLOT_KEYS)


def _format_tag(tag: str, lang: str = "es") -> str:
    if tag == "ayunas":
        return i18n.t(lang, "tag.ayunas")
    match = _MAX_CADA_RE.match(tag)
    if match:
        return i18n.t(lang, "tag.max_cada", hours=match.group(1))
    return tag


def _parse_elapsed_s(raw: Any) -> float | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    return val if math.isfinite(val) and val >= 0 else None


def _parse_extraction_json(raw: Any) -> ExtractionResult | None:
    if (
        not isinstance(raw, str)
        or not raw
        or len(raw) > MAX_EXTRACTION_JSON_CHARS
    ):
        return None
    try:
        parsed = ExtractionResult.model_validate_json(raw)
    except (ValueError, ValidationError):
        return None
    # The JSON round-trips through the browser, so bound what it can make the
    # server do (the schedule PNG grows with the number of lines).
    if (
        len(parsed.prescription_lines) > MAX_CONFIRMED_LINES
        or len(parsed.boxes) > MAX_CONFIRMED_BOXES
    ):
        return None
    return parsed


def _error_response(
    request: Request, message: str, status_code: int = 400
) -> HTMLResponse:
    error_result = pipeline.RunResult(
        extraction=None,
        reconciliation=None,
        schedule=None,
        model_used=None,
        elapsed_s=None,
        error_message=message,
    )
    return templates.TemplateResponse(
        request=request,
        name="resultado.html",
        context={"result": error_result},
        status_code=status_code,
    )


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


def _run_pipeline_sync(
    prepared_images: list[ImageInput],
    lang: str = "es",
) -> pipeline.RunResult:
    conn = db.connect()
    try:
        result = pipeline.run(prepared_images, conn, lang=lang)
        if result.error_message is None and result.extraction is not None:
            prepared = review.prepare_lines(result.extraction)
            if prepared != result.extraction:
                result = pipeline.finish(
                    prepared, conn, result.model_used, result.elapsed_s, lang=lang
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
    lang: str = "es",
) -> pipeline.RunResult:
    conn = db.connect()
    try:
        return pipeline.finish(extraction, conn, model_used, elapsed_s, lang=lang)
    finally:
        conn.close()


def _check_ddinter_only_sync(
    reconciliation: Reconciliation,
    lang: str = "es",
) -> interactions.InteractionReport:
    conn = db.connect()
    try:
        medicines = interactions.medicines_from(reconciliation, lang=lang)
        return interactions.find_interactions(conn, medicines)
    finally:
        conn.close()


def _check_interactions_sync(
    reconciliation: Reconciliation,
    lang: str = "es",
) -> tuple[
    interactions.InteractionReport,
    dict[str, tuple[list[str], fda.LabelInfo | None]],
    dict[str, tuple[str, str]],
]:
    report = _check_ddinter_only_sync(reconciliation, lang=lang)

    deadline = time.monotonic() + _INTERACTION_DEADLINE_S
    quotes_by_id: dict[str, tuple[list[str], fda.LabelInfo | None]] = {}
    explain_input: list[dict[str, Any]] = []

    for idx, alert in enumerate(report.alerts):
        pair_id = str(idx)
        try:
            quotes, label_info = fda.quotes_for_pair(
                alert.drug_a,
                alert.drug_b,
                deadline=deadline,
            )
        except Exception as exc:
            logger.warning(
                "openFDA lookup failed for %s + %s: %s",
                alert.drug_a,
                alert.drug_b,
                exc,
            )
            quotes, label_info = [], None

        quotes_by_id[pair_id] = (quotes, label_info)
        if quotes:
            explain_input.append(
                {
                    "pair_id": pair_id,
                    "medicamento_a": alert.a.label,
                    "medicamento_b": alert.b.label,
                    "citas": quotes,
                }
            )

    explanations: dict[str, tuple[str, str]] = {}
    if explain_input:
        try:
            explanations = explain.explain_pairs(explain_input, report, lang=lang)
        except Exception as exc:
            logger.warning("Interaction explanation failed: %s", exc)
            explanations = {}

    return report, quotes_by_id, explanations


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
    lang: str = "es",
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
            or i18n.t(lang, "med.line_fallback", n=line_no)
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
                    "label": review.field_label(field_name, lang),
                    "value": fv.value,
                    "input_value": input_value,
                    "needs_review": needs_review,
                    "reason_text": (
                        review.reason_message(item.reason, lang)
                        if item is not None
                        else ""
                    ),
                    "checked": key in confirmed_set,
                }
            )

        other_flags = [
            flag
            for flag in lr.flags
            if flag not in ("NOT_VERIFIED", "NEEDS_REVIEW", "MISSING_BOX")
        ]

        entries.append(
            {
                "line_no": line_no,
                "glyph_index": index_map.get(line_no, 0),
                "med_label": med_label,
                "name_needs_review": (line_no, "name_as_written") in items_by_key,
                "verified": lr.cum is not None,
                "in_registry": lr.cum is None and lr.registry is not None,
                "no_box": lr.box is None,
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
        "flag_labels": _flag_labels(lang),
        "extraction_json": extraction_json,
        "model_used": model_used,
        "elapsed_s": elapsed_s,
        "pending_count": pending_count,
        "alert_message": alert_message,
        "line_shapes": _line_shapes(reconciliation),
    }


def _build_alert_banner(
    report: interactions.InteractionReport | None,
    lang: str = "es",
) -> tuple[str | None, bool]:
    if report is None:
        return None, False
    important = [
        alert for alert in report.alerts if alert.level in ("Major", "Moderate")
    ]
    if not important:
        return None, False

    levels: list[str] = []
    has_major = any(alert.level == "Major" for alert in important)
    has_moderate = any(alert.level == "Moderate" for alert in important)
    if has_major:
        levels.append(interactions.level_label("Major", lang) or "Major")
    if has_moderate:
        levels.append(interactions.level_label("Moderate", lang) or "Moderate")
    level_label = " / ".join(levels)

    count = len(important)
    if count == 1:
        text = i18n.t(lang, "banner.alert_one", levels=level_label)
    else:
        text = i18n.t(lang, "banner.alert_many", n=count, levels=level_label)
    return text, has_major


def _pill_shape(form: str | None) -> str:
    """The drawing used for a medicine's pill: capsule, tablet, or a generic item."""
    text = (form or "").lower()
    if "cáps" in text or "caps" in text:
        return "capsule"
    if any(word in text for word in ("tab", "comprim", "gragea", "píldora", "pildora")):
        return "tablet"
    return "other"


def _line_shapes(reconciliation: Reconciliation | None) -> dict[int, str]:
    if reconciliation is None:
        return {}
    return {
        lr.line.line_no: _pill_shape(lr.line.form.value) for lr in reconciliation.lines
    }


def _build_horario_context(
    result: pipeline.RunResult,
    confirmed_json: str,
    ddinter_report: interactions.InteractionReport | None = None,
    lang: str = "es",
) -> dict[str, Any]:
    slot_sections = _slot_sections(lang)
    slots: list[dict[str, Any]] = []
    prn_items: list[dict[str, Any]] = []
    unscheduled_review_names: list[str] = []
    lines_json = ""
    line_index_map = _line_index_map(result.reconciliation)
    has_scheduled_doses = False

    if result.reconciliation is not None and result.schedule is not None:
        doses_by_slot: dict[str, list[dict[str, Any]]] = {
            slot_key: [] for slot_key, _ in slot_sections
        }
        scheduled_line_nos: set[int] = set()
        for dose in result.schedule.doses:
            scheduled_line_nos.add(dose.line_no)
            has_scheduled_doses = True
            doses_by_slot[dose.slot].append(
                {
                    "line_no": dose.line_no,
                    "time_str": dose.time.strftime("%H:%M"),
                    "key": f"{dose.line_no}@{dose.time.strftime('%H:%M')}",
                    "name": dose.name,
                    "dose_text": dose.dose_text,
                    "tags": [_format_tag(tag, lang) for tag in dose.tags],
                }
            )

        for slot_key, slot_label in slot_sections:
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
                    "tags": [_format_tag(tag, lang) for tag in tags],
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
                    or i18n.t(lang, "med.line_fallback", n=line.line_no)
                ).strip()
                unscheduled_review_names.append(label)

        lines_json = pipeline.lines_to_json(
            [line_res.line for line_res in result.reconciliation.lines]
        )

    empty_schedule_reasons: list[str] = []
    if not has_scheduled_doses:
        if prn_items:
            empty_schedule_reasons.append(i18n.t(lang, "schedule.empty_prn"))
        if unscheduled_review_names:
            empty_schedule_reasons.append(
                i18n.t(
                    lang,
                    "schedule.empty_unrecognized",
                    names=", ".join(unscheduled_review_names),
                )
            )
        if not empty_schedule_reasons:
            empty_schedule_reasons.append(i18n.t(lang, "schedule.empty_none"))

    alert_banner_text, alert_banner_major = _build_alert_banner(
        ddinter_report, lang=lang
    )
    scheduled_count = sum(len(slot["doses"]) for slot in slots)

    return {
        "result": result,
        "flag_labels": _flag_labels(lang),
        "slots": slots,
        "scheduled_count": scheduled_count,
        "line_shapes": _line_shapes(result.reconciliation),
        "has_scheduled_doses": has_scheduled_doses,
        "empty_schedule_reasons": empty_schedule_reasons,
        "prn_items": prn_items,
        "unscheduled_review_names": unscheduled_review_names,
        "lines_json": lines_json,
        "confirmed_json": confirmed_json,
        "line_index_map": line_index_map,
        "alert_banner_text": alert_banner_text,
        "alert_banner_major": alert_banner_major,
        "alarm_config": _alarm_config(result, lang),
    }


ALARM_STRING_KEYS: tuple[str, ...] = (
    "alarm.due_title",
    "alarm.due_body",
    "alarm.next",
    "alarm.next_in",
    "alarm.hours",
    "alarm.minutes",
    "alarm.enabled",
    "alarm.denied",
    "alarm.unsupported",
    "alarm.all_taken",
    "alarm.taken",
    "alarm.snooze",
    "horario.taken_chip",
)


def _alarm_strings(lang: str) -> dict[str, str]:
    return {key: i18n.t(lang, key) for key in ALARM_STRING_KEYS}


def _alarm_config(result: pipeline.RunResult, lang: str) -> dict[str, Any]:
    """What the alarms screen needs, saved on the phone only: scheduled doses (not PRN, not
    awaiting review) with the last day of treatment when the fórmula gives one."""
    today = datetime.now(BOGOTA).date()
    doses: list[dict[str, Any]] = []
    if result.schedule is not None and result.reconciliation is not None:
        skip = set(result.schedule.needs_review_lines) | {
            line_no for line_no, _, _ in result.schedule.prn
        }
        lines = {lr.line.line_no: lr.line for lr in result.reconciliation.lines}
        for dose in result.schedule.doses:
            if dose.line_no in skip:
                continue
            line = lines.get(dose.line_no)
            days = duration_days(line.duration.value) if line is not None else None
            until = (today + timedelta(days=days - 1)).isoformat() if days else None
            time_str = dose.time.strftime("%H:%M")
            doses.append(
                {
                    "key": f"{dose.line_no}@{time_str}",
                    "line_no": dose.line_no,
                    "time": time_str,
                    "name": dose.name,
                    "dose": dose.dose_text,
                    "until": until,
                }
            )
    return {
        "lang": lang,
        "created": today.isoformat(),
        "doses": doses,
        "strings": _alarm_strings(lang),
    }


def _build_alertas_context(
    result: pipeline.RunResult,
    interaction_data: (
        tuple[
            interactions.InteractionReport,
            dict[str, tuple[list[str], fda.LabelInfo | None]],
            dict[str, tuple[str, str]],
        ]
        | None
    ) = None,
    lang: str = "es",
) -> dict[str, Any]:
    line_index_map = _line_index_map(result.reconciliation)
    alerts_ctx: list[dict[str, Any]] = []
    unclassified_ctx: list[str] = []
    not_found_labels: list[str] = []
    interactions_checked = False

    if interaction_data is not None:
        report, quotes_by_id, explanations = interaction_data
        interactions_checked = True
        for idx, alert in enumerate(report.alerts):
            pair_id = str(idx)
            quotes, label_info = quotes_by_id.get(pair_id, ([], None))
            exp = explanations.get(pair_id)
            que_pasa, que_hacer = exp if exp is not None else (None, None)
            a_glyph_index = (
                line_index_map.get(alert.a.line_no)
                if alert.a.line_no is not None
                else None
            )
            b_glyph_index = (
                line_index_map.get(alert.b.line_no)
                if alert.b.line_no is not None
                else None
            )
            dailymed = (
                fda.dailymed_url(label_info.set_id)
                if label_info is not None and label_info.set_id
                else None
            )
            alerts_ctx.append(
                {
                    "level": alert.level,
                    "level_es": interactions.level_label(alert.level, lang),
                    "text_es": interactions.level_text(alert.level, lang),
                    "a_label": alert.a.label,
                    "b_label": alert.b.label,
                    "a_glyph_index": a_glyph_index,
                    "b_glyph_index": b_glyph_index,
                    "drug_a": alert.drug_a,
                    "drug_b": alert.drug_b,
                    "que_pasa": que_pasa,
                    "que_hacer": que_hacer,
                    "quotes": quotes,
                    "dailymed_url": dailymed,
                    "fda_generic_name": (
                        label_info.generic_name if label_info is not None else None
                    ),
                }
            )
        unclassified_ctx = [
            f"{item.a.label} + {item.b.label}" for item in report.unclassified
        ]
        not_found_labels = [med.label for med in report.not_found]

    return {
        "result": result,
        "alerts": alerts_ctx,
        "unclassified": unclassified_ctx,
        "not_found_labels": not_found_labels,
        "interactions_checked": interactions_checked,
        "pharmacist_note": interactions.pharmacist(lang),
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
    lang = _request_lang(request)
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_TOTAL_BYTES:
                return templates.TemplateResponse(
                    request=request,
                    name="index.html",
                    context={"error_message": i18n.t(lang, "error.too_large")},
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
                context={"error_message": i18n.t(lang, "error.too_large")},
                status_code=413,
            )

        if not filename and not data:
            continue

        total_bytes += len(data)
        raw_files.append(
            (filename or i18n.t(lang, "upload.default_filename"), data)
        )

    if not raw_files:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"error_message": i18n.t(lang, "error.no_files")},
            status_code=400,
        )

    if len(raw_files) > MAX_IMAGES:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "error_message": i18n.t(
                    lang, "error.too_many_images", max_images=MAX_IMAGES
                )
            },
            status_code=400,
        )

    return await _analyze_files(request, raw_files)


# The sample set behind "Probar con un ejemplo": fictional images from samples/,
# a prescription with warfarina + ibuprofeno and two boxes (a GRAVE alert).
SAMPLES_DIR = BASE_DIR / "samples"
EXAMPLE_FILES: tuple[str, ...] = (
    "2-formula-warfarina-ibuprofeno-omeprazol.jpg",
    "2-caja-motrin-ibuprofeno-400.jpg",
    "2-caja-ulcepar-omeprazol-20.jpg",
)


@app.post("/ejemplo", response_class=HTMLResponse)
async def ejemplo(request: Request):
    raw_files = [(name, (SAMPLES_DIR / name).read_bytes()) for name in EXAMPLE_FILES]
    return await _analyze_files(request, raw_files)


async def _analyze_files(request: Request, raw_files: list[tuple[str, bytes]]):
    lang = _request_lang(request)
    prepared_images: list[ImageInput] = []
    for filename, data in raw_files:
        try:
            prepared = await run_in_threadpool(
                pipeline.prepare_image, data, filename, lang
            )
        except ValueError as err:
            return templates.TemplateResponse(
                request=request,
                name="index.html",
                context={"error_message": str(err)},
                status_code=400,
            )
        prepared_images.append(prepared)

    result = await run_in_threadpool(_run_pipeline_sync, prepared_images, lang)
    if (
        result.error_message
        or result.extraction is None
        or result.reconciliation is None
    ):
        return templates.TemplateResponse(
            request=request,
            name="resultado.html",
            context={"result": result},
        )

    items = review.review_items(result.extraction, result.reconciliation)
    context = _build_revisar_context(
        result.extraction,
        result.reconciliation,
        items,
        result.model_used,
        result.elapsed_s,
        lang=lang,
    )
    return templates.TemplateResponse(
        request=request,
        name="revisar.html",
        context=context,
    )


@app.post("/confirmar", response_class=HTMLResponse)
async def confirmar(request: Request):
    lang = _request_lang(request)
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

    extraction = _parse_extraction_json(raw_extraction_json)
    if extraction is None:
        return _error_response(
            request, i18n.t(lang, "error.read_formula"), status_code=400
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
        alert_message = i18n.t(lang, "error.missing_review", n=len(missing))
        context = _build_revisar_context(
            prepared,
            pre_reconciliation,
            required_items,
            model_used,
            elapsed_s,
            edits=edits,
            confirmed=confirmed,
            alert_message=alert_message,
            lang=lang,
        )
        return templates.TemplateResponse(
            request=request,
            name="revisar.html",
            context=context,
            status_code=400,
        )

    edited_extraction = review.apply_edits(prepared, edits)
    result = await run_in_threadpool(
        _finish_pipeline_sync, edited_extraction, model_used, elapsed_s, lang
    )

    ddinter_report: interactions.InteractionReport | None = None
    if result.reconciliation is not None:
        try:
            ddinter_report = await run_in_threadpool(
                _check_ddinter_only_sync, result.reconciliation, lang
            )
        except Exception as exc:
            logger.warning("DDInter check failed during /confirmar: %s", exc)
            ddinter_report = None

    confirmed_json = edited_extraction.model_dump_json()
    context = _build_horario_context(
        result,
        confirmed_json=confirmed_json,
        ddinter_report=ddinter_report,
        lang=lang,
    )
    return templates.TemplateResponse(
        request=request,
        name="horario.html",
        context=context,
    )


@app.post("/alertas", response_class=HTMLResponse)
async def alertas(request: Request):
    lang = _request_lang(request)
    form = await request.form()
    raw_confirmed_json = form.get("confirmed_json")
    raw_model_used = form.get("model_used")
    raw_elapsed_s = form.get("elapsed_s")

    model_used = (
        raw_model_used.strip()
        if isinstance(raw_model_used, str) and raw_model_used.strip()
        else None
    )
    elapsed_s = _parse_elapsed_s(raw_elapsed_s)

    extraction = _parse_extraction_json(raw_confirmed_json)
    if extraction is None:
        return _error_response(
            request, i18n.t(lang, "error.read_formula"), status_code=400
        )

    result = await run_in_threadpool(
        _finish_pipeline_sync, extraction, model_used, elapsed_s, lang
    )

    interaction_data = None
    if result.reconciliation is not None:
        try:
            interaction_data = await run_in_threadpool(
                _check_interactions_sync, result.reconciliation, lang
            )
        except Exception as exc:
            logger.warning("Interaction check failed during /alertas: %s", exc)
            interaction_data = None

    context = _build_alertas_context(
        result, interaction_data=interaction_data, lang=lang
    )
    return templates.TemplateResponse(
        request=request,
        name="alertas.html",
        context=context,
    )


@app.post("/horario.png")
async def horario_png(request: Request):
    lang = _request_lang(request)
    form = await request.form()
    raw_confirmed_json = form.get("confirmed_json")
    raw_size = form.get("size")
    size_str = raw_size.strip() if isinstance(raw_size, str) and raw_size.strip() else "phone"

    if size_str not in ("phone", "print"):
        return PlainTextResponse(
            i18n.t(lang, "error.invalid_size"),
            status_code=400,
        )
    size: Literal["phone", "print"] = "phone" if size_str == "phone" else "print"

    extraction = _parse_extraction_json(raw_confirmed_json)
    if extraction is None:
        return PlainTextResponse(
            i18n.t(lang, "error.read_formula"),
            status_code=400,
        )

    result = await run_in_threadpool(
        _finish_pipeline_sync, extraction, None, None, lang
    )

    alert_tuples: list[tuple[str, str, str]] = []
    if result.reconciliation is not None:
        try:
            ddinter_report = await run_in_threadpool(
                _check_ddinter_only_sync, result.reconciliation, lang
            )
            for alert in ddinter_report.alerts:
                if alert.level in ("Major", "Moderate"):
                    alert_tuples.append(
                        (
                            interactions.level_label(alert.level, lang) or alert.level,
                            alert.a.label,
                            alert.b.label,
                        )
                    )
        except Exception as exc:
            logger.warning("DDInter check failed during /horario.png: %s", exc)

    lines = (
        [lr.line for lr in result.reconciliation.lines]
        if result.reconciliation is not None
        else list(extraction.prescription_lines)
    )
    today_colombia = datetime.now(BOGOTA).date()
    png_bytes = await run_in_threadpool(
        schedule_image.render_schedule_png,
        lines,
        alert_tuples,
        today_colombia,
        size,
        lang,
    )

    filename = i18n.t(
        lang, "filename.png_phone" if size == "phone" else "filename.png_print"
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        },
    )


@app.get("/alarmas", response_class=HTMLResponse)
async def alarmas(request: Request):
    lang = _request_lang(request)
    return templates.TemplateResponse(
        request=request,
        name="alarmas.html",
        context={"alarm_strings": _alarm_strings(lang)},
    )


@app.get("/sw.js")
async def service_worker():
    # Served from the root so its scope covers /alarmas.
    return FileResponse(
        BASE_DIR / "static" / "sw.js",
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@app.get("/manifest.webmanifest")
async def web_manifest():
    return FileResponse(
        BASE_DIR / "static" / "manifest.webmanifest", media_type="application/manifest+json"
    )


@app.post("/calendario.ics")
async def calendario_ics(request: Request, lines_json: str = Form(...)):
    lang = _request_lang(request)
    try:
        lines = pipeline.lines_from_json(lines_json, lang=lang)
    except (ValueError, ValidationError):
        return PlainTextResponse(
            i18n.t(lang, "error.read_formula_calendar"),
            status_code=400,
        )

    today_colombia = datetime.now(BOGOTA).date()
    ics_content = pipeline.ics_for(lines, today_colombia, lang=lang)
    return Response(
        content=ics_content,
        media_type="text/calendar",
        headers={
            "Content-Disposition": 'attachment; filename="mediclaro.ics"'
        },
    )
