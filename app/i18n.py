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
        "ics.alarm_text": "Tomar: {items}",
        "badge.in_invima": "EN INVIMA",
        "note.no_box": "Sin foto de la caja (opcional)",
        "alarm.heading": "Alarmas para cada toma",
        "alarm.intro": "MediClaro puede avisarle a la hora de cada toma.",
        "alarm.calendar_button": "Activar alarmas en el calendario",
        "alarm.calendar_hint": (
            "Suenan aunque el teléfono esté bloqueado: una alarma por hora de toma, "
            "todos los días hasta terminar el tratamiento (máximo 30 días)."
        ),
        "alarm.iphone": "iPhone: abra el archivo y toque «Agregar todo».",
        "alarm.android": "Android: ábralo con Google Calendar y active sus notificaciones.",
        "alarm.app_heading": "Recordatorios en este teléfono",
        "alarm.app_button": "Guardar y abrir mis alarmas",
        "alarm.app_hint": (
            "Guarda el horario solo en este teléfono (no se envía a ningún servidor) y abre "
            "la pantalla de alarmas, que puede instalar en la pantalla de inicio."
        ),
        "alarm.page_title": "Mis alarmas — MediClaro",
        "alarm.page_heading": "Mis alarmas",
        "alarm.empty": "Todavía no hay un horario guardado en este teléfono.",
        "alarm.empty_cta": "Crear mi horario",
        "alarm.today": "Hoy",
        "alarm.enable": "Avisarme en este teléfono",
        "alarm.enabled": "Avisos activos en este teléfono",
        "alarm.disable": "Desactivar avisos",
        "alarm.limit": (
            "Estos avisos solo suenan con MediClaro abierto o instalado. Para que suene con "
            "el teléfono bloqueado, use «Activar alarmas en el calendario»."
        ),
        "alarm.denied": (
            "El navegador no dio permiso para avisos. Use las alarmas del calendario."
        ),
        "alarm.unsupported": (
            "Este navegador no permite avisos. Use las alarmas del calendario."
        ),
        "alarm.install": "Instalar en la pantalla de inicio",
        "alarm.due_title": "Hora de su toma",
        "alarm.due_body": "Tomar: {names}",
        "alarm.taken": "Ya la tomé",
        "alarm.snooze": "Posponer 10 min",
        "alarm.next": "Próxima toma",
        "alarm.next_in": "en {time}",
        "alarm.hours": "h",
        "alarm.minutes": "min",
        "alarm.all_taken": "Todas las tomas de hoy están hechas.",
        "alarm.clear": "Borrar el horario de este teléfono",
        "app.name": "MediClaro",
        "lang.switch_label": "Cambiar idioma",
        "lang.es_label": "Español",
        "lang.en_label": "Inglés",
        "footer.disclaimer": "Información, no consejo médico.",
        "footer.new_prescription": "Nueva fórmula",
        "steps.nav_label": "Progreso",
        "steps.step_1": "Fotos",
        "steps.step_2": "Revisar",
        "steps.step_3": "Horario",
        "steps.step_4": "Alertas",
        "steps.caption": "Paso {n} de 4 · {name}",
        "steps.done_prefix": "Completado: ",
        "home.page_title": "MediClaro — Horario de medicamentos",
        "home.title": "Tome una foto de su fórmula y de las cajas",
        "home.subtitle": "Le damos un horario claro y revisamos las combinaciones peligrosas.",
        "home.illustration_alt": "Una fórmula médica y dos pastillas",
        "home.illustration_label": "FÓRMULA",
        "home.formula_title": "Fórmula",
        "home.formula_hint": "Foto de la receta o fórmula médica",
        "home.cajas_title": "Cajas",
        "home.cajas_hint": "Opcional · ayuda a confirmar la marca y la concentración",
        "home.photo_one": "1 foto",
        "home.photo_many": "{n} fotos",
        "home.submit": "Leer fórmula",
        "home.example_title": "Probar con un ejemplo",
        "home.example_note": "Fórmula ficticia con warfarina + ibuprofeno",
        "home.how_heading": "Cómo funciona",
        "home.how_1_title": "Foto",
        "home.how_1_text": "Tome una foto de su fórmula y de las cajas.",
        "home.how_2_title": "Revisar",
        "home.how_2_text": "Usted confirma lo que leímos antes de programar.",
        "home.how_3_title": "Horario y alertas",
        "home.how_3_text": "Recibe su pastillero diario y las alertas de combinaciones.",
        "home.privacy_label": "Privacidad de sus fotos",
        "home.privacy_text": (
            "MediClaro no guarda sus fotos. Para leerlas se envían a Google Gemini en su "
            "versión gratuita, y Google puede usarlas para mejorar sus servicios. Use fórmulas "
            "de prueba o tape su nombre y documento antes de tomar la foto."
        ),
        "home.reading_label": "Leyendo su fórmula",
        "home.reading_title": "Leyendo su fórmula",
        "home.reading_preview_alt": "Vista previa de la foto enviada",
        "home.reading_step_names": "Leyendo nombres…",
        "home.reading_step_strengths": "Leyendo concentraciones…",
        "home.reading_step_frequencies": "Leyendo frecuencias…",
        "home.reading_step_invima": "Buscando en el registro INVIMA…",
        "home.reading_step_photo": "Leyendo foto {i} de {total}…",
        "home.reading_step_example": "Leyendo la fórmula de ejemplo…",
        "limit.page_title": "Límite de lecturas — MediClaro",
        "limit.global_title": "Límite diario alcanzado",
        "limit.global_body": (
            "Esta demostración usa lecturas gratuitas y por hoy ya se usaron todas. "
            "Vuelva a intentarlo mañana."
        ),
        "limit.user_title": "Espere un momento",
        "limit.user_body": (
            "Ya hizo varias lecturas en la última hora. Para que la demostración alcance "
            "para todos, espere una hora e intente de nuevo."
        ),
        "limit.back_home": "Volver al inicio",
        "result.page_title": "Su fórmula — MediClaro",
        "result.title": "No pudimos leer su fórmula",
        "result.back_home": "Volver al inicio",
        "common.back": "Atrás",
        "badge.verified": "VERIFICADO INVIMA",
        "badge.unverified": "NO VERIFICADO",
        "badge.unverified_not_found": "NO ENCONTRADO EN INVIMA",
        "revisar.page_title": "Revisar su fórmula — MediClaro",
        "revisar.title": "Revisar su fórmula",
        "revisar.lead": (
            "Confirme lo que marcamos en amarillo. Nada se programa sin su confirmación."
        ),
        "revisar.check_chip": "Revisar",
        "revisar.notice_prefix": "AVISO:",
        "revisar.field_of": "{field} de {med}",
        "revisar.confirm_check": "Está correcto",
        "revisar.extra_boxes_heading": "Cajas sin fórmula",
        "revisar.pending_many": "Faltan {n} por revisar",
        "revisar.pending_done": "Todo revisado",
        "revisar.submit": "Confirmar",
        "revisar.empty_label": "Sin medicamentos encontrados",
        "revisar.empty_title": "No encontramos medicamentos en la foto.",
        "revisar.empty_help": (
            "Tome la foto de nuevo con buena luz, de frente y sin sombras."
        ),
        "revisar.empty_cta": "Tomar otra foto",
        "horario.page_title": "Su horario — MediClaro",
        "horario.title": "Su horario",
        "horario.banner_cta": "Ver alertas en el paso 4",
        "horario.pillbox_heading": "Pastillero de hoy",
        "horario.progress_of": " de {total} tomas",
        "horario.progress_label": "Tomas completadas hoy",
        "horario.all_done_stamp": "TODAS LAS TOMAS DE HOY",
        "horario.all_done_text": "Buen trabajo. Mañana empieza de nuevo.",
        "horario.taken_chip": "TOMADA",
        "horario.empty_title": "Todavía no hay tomas programadas.",
        "horario.review_note": (
            "Estos medicamentos no se programaron hasta que usted confirme los datos: {names}."
        ),
        "horario.prn_heading": "Solo si lo necesita",
        "horario.save_heading": "Guardar o imprimir su horario",
        "horario.download_phone": "Descargar mi horario",
        "horario.download_print": "Versión para imprimir (A4)",
        "horario.add_calendar": "Agregar al calendario (.ics)",
        "horario.see_alerts": "Ver alertas (paso 4)",
        "horario.share_title": "Mi horario de medicamentos",
        "horario.confirmed_label": "Su fórmula confirmada",
        "horario.confirmed_summary_one": "Su fórmula confirmada (1 medicamento)",
        "horario.confirmed_summary_many": "Su fórmula confirmada ({n} medicamentos)",
        "horario.confirmed_empty": (
            "No se encontraron líneas de medicamentos en las imágenes."
        ),
        "horario.extra_boxes_heading": "Cajas adicionales",
        "alertas.page_title": "Alertas entre sus medicamentos — MediClaro",
        "alertas.title": "Alertas entre sus medicamentos",
        "alertas.fda_label": "Según la etiqueta oficial (FDA, EE. UU.):",
        "alertas.dailymed_link": "Ver la etiqueta en DailyMed",
        "alertas.original_text": "Ver texto original (inglés)",
        "alertas.source_line": "Fuente de la clasificación: DDInter 2.0 (CC BY-NC-SA 4.0)",
        "alertas.empty": (
            "No encontramos interacciones registradas en DDInter entre estos medicamentos. "
            "Esto no significa que la combinación sea segura: pregúntele a su farmacéutico."
        ),
        "alertas.unclassified_label": "Combinaciones registradas sin clasificar:",
        "alertas.not_found": "No pudimos revisar: {names}.",
        "alertas.unavailable": (
            "No pudimos revisar las interacciones en este momento. Pregúntele a su "
            "farmacéutico antes de combinar estos medicamentos."
        ),
        "alertas.done": "Terminar",
    },
    "en": {
        "flag.not_verified": "Not verified in INVIMA",
        "flag.missing_box": "Box missing",
        "flag.extra_box": "Box not on prescription",
        "flag.strength_mismatch": "Strength does not match the box",
        "flag.needs_review": "Check this field",
        "slot.manana": "Morning",
        "slot.mediodia": "Midday",
        "slot.tarde": "Evening",
        "slot.noche": "Night",
        "tag.ayunas": "empty stomach",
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
        "png.col.tarde": "EVENING",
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
        "ics.alarm_text": "Take: {items}",
        "badge.in_invima": "IN INVIMA",
        "note.no_box": "No box photo (optional)",
        "alarm.heading": "Alarms for every dose",
        "alarm.intro": "MediClaro can remind you at the time of every dose.",
        "alarm.calendar_button": "Turn on calendar alarms",
        "alarm.calendar_hint": (
            "They ring even with the phone locked: one alarm per dose time, every day until "
            "the treatment ends (30 days at most)."
        ),
        "alarm.iphone": "iPhone: open the file and tap “Add All”.",
        "alarm.android": "Android: open it with Google Calendar and turn on its notifications.",
        "alarm.app_heading": "Reminders on this phone",
        "alarm.app_button": "Save and open my alarms",
        "alarm.app_hint": (
            "Saves the schedule on this phone only (it is not sent to any server) and opens "
            "the alarms screen, which you can install on your home screen."
        ),
        "alarm.page_title": "My alarms — MediClaro",
        "alarm.page_heading": "My alarms",
        "alarm.empty": "There is no schedule saved on this phone yet.",
        "alarm.empty_cta": "Create my schedule",
        "alarm.today": "Today",
        "alarm.enable": "Remind me on this phone",
        "alarm.enabled": "Reminders on for this phone",
        "alarm.disable": "Turn off reminders",
        "alarm.limit": (
            "These reminders only ring while MediClaro is open or installed. To ring with the "
            "phone locked, use “Turn on calendar alarms”."
        ),
        "alarm.denied": "The browser did not allow reminders. Use the calendar alarms.",
        "alarm.unsupported": "This browser does not support reminders. Use the calendar alarms.",
        "alarm.install": "Install on home screen",
        "alarm.due_title": "Time for your dose",
        "alarm.due_body": "Take: {names}",
        "alarm.taken": "Taken",
        "alarm.snooze": "Snooze 10 min",
        "alarm.next": "Next dose",
        "alarm.next_in": "in {time}",
        "alarm.hours": "h",
        "alarm.minutes": "min",
        "alarm.all_taken": "All of today's doses are done.",
        "alarm.clear": "Delete the schedule from this phone",
        "app.name": "MediClaro",
        "lang.switch_label": "Switch language",
        "lang.es_label": "Spanish",
        "lang.en_label": "English",
        "footer.disclaimer": "Information, not medical advice.",
        "footer.new_prescription": "New prescription",
        "steps.nav_label": "Progress",
        "steps.step_1": "Photos",
        "steps.step_2": "Review",
        "steps.step_3": "Schedule",
        "steps.step_4": "Alerts",
        "steps.caption": "Step {n} of 4 · {name}",
        "steps.done_prefix": "Completed: ",
        "home.page_title": "MediClaro — Medication schedule",
        "home.title": "Take a photo of your prescription and your pill boxes",
        "home.subtitle": "We turn it into a clear schedule and check for risky combinations.",
        "home.illustration_alt": "A medical prescription and two pills",
        "home.illustration_label": "RX",
        "home.formula_title": "Prescription",
        "home.formula_hint": "Photo of your prescription",
        "home.cajas_title": "Pill boxes",
        "home.cajas_hint": "Optional · helps confirm the brand and strength",
        "home.photo_one": "1 photo",
        "home.photo_many": "{n} photos",
        "home.submit": "Read prescription",
        "home.example_title": "Try an example",
        "home.example_note": "Fictional prescription with warfarin + ibuprofen",
        "home.how_heading": "How it works",
        "home.how_1_title": "Photo",
        "home.how_1_text": "Take a photo of your prescription and pill boxes.",
        "home.how_2_title": "Review",
        "home.how_2_text": "You confirm what we read before anything is scheduled.",
        "home.how_3_title": "Schedule and alerts",
        "home.how_3_text": "Get your daily pillbox and interaction alerts.",
        "home.privacy_label": "Photo privacy",
        "home.privacy_text": (
            "MediClaro does not store your photos. To read them, they are sent to Google "
            "Gemini's free tier, which Google may use to improve its services. Use test "
            "prescriptions or cover your name and ID before taking the photo."
        ),
        "home.reading_label": "Reading your prescription",
        "home.reading_title": "Reading your prescription",
        "home.reading_preview_alt": "Preview of the uploaded photo",
        "home.reading_step_names": "Reading names…",
        "home.reading_step_strengths": "Reading strengths…",
        "home.reading_step_frequencies": "Reading schedules…",
        "home.reading_step_invima": "Checking the INVIMA registry…",
        "home.reading_step_photo": "Reading photo {i} of {total}…",
        "home.reading_step_example": "Reading the sample prescription…",
        "limit.page_title": "Reading limit — MediClaro",
        "limit.global_title": "Daily limit reached",
        "limit.global_body": (
            "This demo uses free readings and today's quota has been reached. "
            "Please try again tomorrow."
        ),
        "limit.user_title": "Please wait a moment",
        "limit.user_body": (
            "You have already run several readings in the last hour. To keep the demo "
            "available for everyone, please wait an hour and try again."
        ),
        "limit.back_home": "Back to home",
        "result.page_title": "Your prescription — MediClaro",
        "result.title": "We could not read your prescription",
        "result.back_home": "Back to home",
        "common.back": "Back",
        "badge.verified": "VERIFIED INVIMA",
        "badge.unverified": "NOT VERIFIED",
        "badge.unverified_not_found": "NOT FOUND IN INVIMA",
        "revisar.page_title": "Review your prescription — MediClaro",
        "revisar.title": "Review your prescription",
        "revisar.lead": (
            "Confirm what is highlighted in yellow. Nothing is scheduled without your confirmation."
        ),
        "revisar.check_chip": "Check",
        "revisar.notice_prefix": "NOTICE:",
        "revisar.field_of": "{field} for {med}",
        "revisar.confirm_check": "This is correct",
        "revisar.extra_boxes_heading": "Boxes not on prescription",
        "revisar.pending_many": "{n} left to check",
        "revisar.pending_done": "All checked",
        "revisar.submit": "Confirm",
        "revisar.empty_label": "No medicines found",
        "revisar.empty_title": "We did not find any medicines in the photo.",
        "revisar.empty_help": (
            "Take the photo again in good light, straight on and without shadows."
        ),
        "revisar.empty_cta": "Take another photo",
        "horario.page_title": "Your schedule — MediClaro",
        "horario.title": "Your schedule",
        "horario.banner_cta": "See alerts in step 4",
        "horario.pillbox_heading": "Today's pillbox",
        "horario.progress_of": " of {total} doses",
        "horario.progress_label": "Doses taken today",
        "horario.all_done_stamp": "ALL DOSES FOR TODAY",
        "horario.all_done_text": "Well done. Tomorrow starts fresh.",
        "horario.taken_chip": "TAKEN",
        "horario.empty_title": "No scheduled doses yet.",
        "horario.review_note": (
            "These medicines were not scheduled until you confirm the details: {names}."
        ),
        "horario.prn_heading": "Only if needed",
        "horario.save_heading": "Save or print your schedule",
        "horario.download_phone": "Download my schedule",
        "horario.download_print": "Print version (A4)",
        "horario.add_calendar": "Add to calendar (.ics)",
        "horario.see_alerts": "See alerts (step 4)",
        "horario.share_title": "My medication schedule",
        "horario.confirmed_label": "Your confirmed prescription",
        "horario.confirmed_summary_one": "Your confirmed prescription (1 medicine)",
        "horario.confirmed_summary_many": "Your confirmed prescription ({n} medicines)",
        "horario.confirmed_empty": (
            "No medicine lines were found in the images."
        ),
        "horario.extra_boxes_heading": "Additional boxes",
        "alertas.page_title": "Alerts between your medicines — MediClaro",
        "alertas.title": "Alerts between your medicines",
        "alertas.fda_label": "According to the official label (FDA, US):",
        "alertas.dailymed_link": "View the label on DailyMed",
        "alertas.original_text": "Show original text",
        "alertas.source_line": "Classification source: DDInter 2.0 (CC BY-NC-SA 4.0)",
        "alertas.empty": (
            "We found no recorded interactions in DDInter between these medicines. "
            "This does not mean the combination is safe: ask your pharmacist."
        ),
        "alertas.unclassified_label": "Recorded combinations without a classification:",
        "alertas.not_found": "We could not check: {names}.",
        "alertas.unavailable": (
            "We could not check interactions right now. Ask your pharmacist before "
            "combining these medicines."
        ),
        "alertas.done": "Done",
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
