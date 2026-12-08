from __future__ import annotations

from typing import Any

SUPPORTED: tuple[str, ...] = ("es", "en")
DEFAULT: str = "es"
COOKIE: str = "mediclaro_lang"

STRINGS: dict[str, dict[str, str]] = {
    "es": {
        "flag.not_verified": "No verificado en INVIMA",
        "flag.missing_box": "Falta la caja",
        "flag.extra_box": "Caja sin fórmula",
        "flag.strength_mismatch": "La concentración no coincide con la caja",
        "flag.needs_review": "Revise este dato",
        "slot.manana": "Mañana",
        "slot.mediodia": "Mediodía",
        "slot.tarde": "Tarde",
        "slot.noche": "Noche",
        "tag.ayunas": "en ayunas",
        "tag.with_food": "con las comidas",
        "tag.max_cada": "máximo cada {hours} horas",
        "med.line_fallback": "Línea {n}",
        "med.box_fallback": "Caja {n}",
        "banner.alert_one": (
            "Hay 1 alerta {levels} entre sus medicamentos. Véala en el paso 4."
        ),
        "banner.alert_many": (
            "Hay {n} alertas {levels} entre sus medicamentos. Véalas en el paso 4."
        ),
        "schedule.empty_prn": (
            "Los medicamentos marcados como «solo si lo necesita» no tienen hora fija."
        ),
        "schedule.empty_unrecognized": "Falta una frecuencia reconocible en: {names}.",
        "schedule.empty_none": (
            "Ningún medicamento tiene una frecuencia con horas fijas."
        ),
        "upload.default_filename": "imagen",
        "error.too_large": "Las fotos superan el tamaño máximo total de 60 MB.",
        "error.no_files": (
            "Seleccione al menos una foto de su fórmula o de las cajas."
        ),
        "error.too_many_images": (
            "Puede subir como máximo {max_images} fotos por consulta."
        ),
        "error.read_formula": "No se pudieron leer los datos de la fórmula.",
        "error.missing_review": "Faltan {n} por revisar.",
        "error.invalid_size": "El tamaño solicitado no es válido.",
        "error.read_formula_calendar": (
            "No se pudieron leer los datos de la fórmula para generar el calendario."
        ),
        "error.image_empty": "El archivo '{name}' está vacío.",
        "error.image_too_large": "La imagen '{name}' supera el límite de 15 MB.",
        "error.image_invalid": "El archivo '{name}' no es una imagen válida.",
        "error.lines_not_list": (
            "El listado de medicamentos debe ser una lista JSON."
        ),
        "error.extract_failed": "No pudimos leer esta imagen, intente de nuevo",
        "error.quota_exhausted": (
            "Se alcanzó el límite diario gratuito de lecturas. Intente de nuevo mañana."
        ),
        "filename.png_phone": "mi-horario-telefono.png",
        "filename.png_print": "mi-horario-a4.png",
        "level.major": "GRAVE",
        "level.moderate": "MODERADA",
        "level.minor": "LEVE",
        "level_text.major": (
            "DDInter clasifica esta combinación como GRAVE. No deje de tomar ni cambie "
            "ningún medicamento por su cuenta: consulte hoy a su médico o farmacéutico."
        ),
        "level_text.moderate": (
            "DDInter clasifica esta combinación como MODERADA. Pregunte a su médico o "
            "farmacéutico si debe vigilar algo."
        ),
        "level_text.minor": (
            "DDInter clasifica esta combinación como LEVE. Coméntela en su próxima consulta."
        ),
        "interactions.pharmacist": (
            "Pregúntele a su farmacéutico o médico antes de cambiar algo."
        ),
        "review.field.name_as_written": "Medicamento",
        "review.field.strength": "Concentración",
        "review.field.dose": "Dosis",
        "review.field.frequency": "Frecuencia",
        "review.field.duration": "Duración",
        "review.field.instructions": "Indicaciones",
        "review.reason.ilegible": "No se pudo leer",
        "review.reason.poca_confianza": "Lectura dudosa",
        "review.reason.frecuencia_no_reconocida": (
            "No entendimos la frecuencia — escríbala como «cada 8 horas» o «1-0-1»"
        ),
        "review.reason.concentracion_no_coincide": "No coincide con la caja",
        "png.title": "MI HORARIO DE MEDICAMENTOS",
        "png.date": "Desde el {day} de {month} de {year}",
        "png.col.medicine": "MEDICAMENTO",
        "png.col.manana": "MAÑANA",
        "png.col.mediodia": "MEDIODÍA",
        "png.col.tarde": "TARDE",
        "png.col.noche": "NOCHE",
        "png.prn_title": "Solo si lo necesita",
        "png.alerts_note": "Hable con su farmacéutico sobre estas combinaciones.",
        "png.footer_1": "Revise este horario con su farmacéutico.",
        "png.footer_2": "Información, no consejo médico.",
        "png.footer_3": "Hecho con MediClaro",
        "month.1": "enero",
        "month.2": "febrero",
        "month.3": "marzo",
        "month.4": "abril",
        "month.5": "mayo",
        "month.6": "junio",
        "month.7": "julio",
        "month.8": "agosto",
        "month.9": "septiembre",
        "month.10": "octubre",
        "month.11": "noviembre",
        "month.12": "diciembre",
        "ics.description": "MediClaro · Información, no consejo médico.",
        "ics.event_title": "{name} — {dose}",
    },
    "en": {
        "flag.not_verified": "Not verified in INVIMA",
        "flag.missing_box": "Box missing",
        "flag.extra_box": "Box not on prescription",
        "flag.strength_mismatch": "Strength does not match the box",
        "flag.needs_review": "Check this field",
        "slot.manana": "Morning",
        "slot.mediodia": "Midday",
        "slot.tarde": "Afternoon",
        "slot.noche": "Night",
        "tag.ayunas": "on an empty stomach",
        "tag.with_food": "with food",
        "tag.max_cada": "at most every {hours} hours",
        "med.line_fallback": "Line {n}",
        "med.box_fallback": "Box {n}",
        "banner.alert_one": (
            "There is 1 {levels} alert between your medicines. See it in step 4."
        ),
        "banner.alert_many": (
            "There are {n} {levels} alerts between your medicines. See them in step 4."
        ),
        "schedule.empty_prn": (
            'Medicines marked "only if needed" do not have a set time.'
        ),
        "schedule.empty_unrecognized": "No recognized schedule found for: {names}.",
        "schedule.empty_none": "No medicine has a schedule with set times.",
        "upload.default_filename": "image",
        "error.too_large": "The photos exceed the 60 MB total limit.",
        "error.no_files": (
            "Select at least one photo of your prescription or the boxes."
        ),
        "error.too_many_images": (
            "You can upload at most {max_images} photos at a time."
        ),
        "error.read_formula": "We could not read the prescription data.",
        "error.missing_review": "{n} left to review.",
        "error.invalid_size": "The requested size is not valid.",
        "error.read_formula_calendar": (
            "We could not read the prescription data to make the calendar."
        ),
        "error.image_empty": "The file '{name}' is empty.",
        "error.image_too_large": "The image '{name}' exceeds the 15 MB limit.",
        "error.image_invalid": "The file '{name}' is not a valid image.",
        "error.lines_not_list": "The medicine list must be a JSON list.",
        "error.extract_failed": "We could not read this image. Please try again.",
        "error.quota_exhausted": (
            "The free daily reading limit was reached. Please try again tomorrow."
        ),
        "filename.png_phone": "my-schedule-phone.png",
        "filename.png_print": "my-schedule-a4.png",
        "level.major": "SEVERE",
        "level.moderate": "MODERATE",
        "level.minor": "MINOR",
        "level_text.major": (
            "DDInter classifies this combination as SEVERE. Do not stop or change "
            "any medicine on your own: ask your doctor or pharmacist today."
        ),
        "level_text.moderate": (
            "DDInter classifies this combination as MODERATE. Ask your doctor or "
            "pharmacist if you should watch for anything."
        ),
        "level_text.minor": (
            "DDInter classifies this combination as MINOR. Mention it at your next visit."
        ),
        "interactions.pharmacist": (
            "Ask your pharmacist or doctor before changing anything."
        ),
        "review.field.name_as_written": "Medicine",
        "review.field.strength": "Strength",
        "review.field.dose": "Dose",
        "review.field.frequency": "Frequency",
        "review.field.duration": "Duration",
        "review.field.instructions": "Instructions",
        "review.reason.ilegible": "Could not be read",
        "review.reason.poca_confianza": "Uncertain reading",
        "review.reason.frecuencia_no_reconocida": (
            'We could not read the frequency — write it like "cada 8 horas" or "1-0-1"'
        ),
        "review.reason.concentracion_no_coincide": "Does not match the box",
        "png.title": "MY MEDICATION SCHEDULE",
        "png.date": "From {month} {day}, {year}",
        "png.col.medicine": "MEDICINE",
        "png.col.manana": "MORNING",
        "png.col.mediodia": "MIDDAY",
        "png.col.tarde": "AFTERNOON",
        "png.col.noche": "NIGHT",
        "png.prn_title": "Only if needed",
        "png.alerts_note": "Talk to your pharmacist about these combinations.",
        "png.footer_1": "Review this schedule with your pharmacist.",
        "png.footer_2": "Information, not medical advice.",
        "png.footer_3": "Made with MediClaro",
        "month.1": "January",
        "month.2": "February",
        "month.3": "March",
        "month.4": "April",
        "month.5": "May",
        "month.6": "June",
        "month.7": "July",
        "month.8": "August",
        "month.9": "September",
        "month.10": "October",
        "month.11": "November",
        "month.12": "December",
        "ics.description": "MediClaro · Information, not medical advice.",
        "ics.event_title": "{name} — {dose}",
    },
}


def t(lang: str, key: str, **kwargs: Any) -> str:
    """Look up a translated string for `lang` (falling back to DEFAULT for unknown langs).

    Missing keys raise KeyError so untranslated strings are never silently hidden.
    """
    table = STRINGS[lang] if lang in STRINGS else STRINGS[DEFAULT]
    template = table[key]
    return template.format(**kwargs) if kwargs else template


def lang_from_request(request: Any) -> str:
    """Resolve language from `?lang=` query param, then cookie, then DEFAULT."""
    raw_param = request.query_params.get("lang")
    if isinstance(raw_param, str):
        param = raw_param.strip().lower()
        if param in SUPPORTED:
            return param

    raw_cookie = request.cookies.get(COOKIE)
    if isinstance(raw_cookie, str):
        cookie = raw_cookie.strip().lower()
        if cookie in SUPPORTED:
            return cookie

    return DEFAULT
