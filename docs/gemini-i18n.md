# G12 — English mode, server side (run 1 of 2)

juan (2026-12-08): "add an english mode so the judges can understand". Spanish stays the default.
This run adds the language plumbing and translates every user-facing string produced by **Python**.
Templates are rewritten in run 2 (G13); in this run, templates change only where needed to keep tests green.

## 1. `app/i18n.py` (new)
- `SUPPORTED = ("es", "en")`, `DEFAULT = "es"`, `COOKIE = "mediclaro_lang"`.
- `STRINGS: dict[str, dict[str, str]] = {"es": {...}, "en": {...}}` — flat dotted keys, e.g.
  `"flag.missing_box"`, `"error.too_large"`, `"slot.manana"`, `"png.title"`, `"ics.description"`.
  Same key set in both languages (a test checks this). Values may use `str.format` fields: `{n}`, `{hours}`.
- `def t(lang: str, key: str, **kwargs) -> str` — unknown lang → DEFAULT; missing key → raise KeyError in
  tests (no silent fallback that hides a missing translation).
- `def lang_from_request(request) -> str`: `?lang=` query param if supported, else cookie, else DEFAULT.
- Keep English plain and short (6th-grade level), same meaning as the Spanish; "Información, no consejo
  médico." → "Information, not medical advice."; GRAVE/MODERADA/LEVE → SEVERE/MODERATE/MINOR.

## 2. `app/main.py`
- Middleware (alongside the existing rate-limit one, do not change the rate-limit logic): compute
  `lang = i18n.lang_from_request(request)`, store `request.state.lang = lang`; after `call_next`, if the
  request had a valid `?lang=` param, set the cookie (`max_age` 1 year, `samesite="lax"`, `httponly=False`,
  path "/").
- Jinja globals for run 2: pass a `context_processors=[...]` function to `Jinja2Templates` returning
  `{"lang": request.state.lang (default "es"), "t": lambda key, **kw: i18n.t(lang, key, **kw),
  "other_lang": "en" if lang == "es" else "es"}`. Make sure `limite.html` (rendered inside the middleware)
  also gets them.
- Translate every Python-made user string through `i18n.t(lang, ...)` with `lang` from `request.state.lang`:
  `FLAG_LABELS`, slot labels in `SLOT_SECTIONS`, `_format_tag` output ("máximo cada N horas", "en ayunas",
  "con las comidas", etc.), `Línea N`, `_build_alert_banner` texts (keep the exact Spanish strings the tests
  assert, e.g. "Hay 1 alerta GRAVE entre sus medicamentos."), empty-schedule reasons, upload/size/count
  errors, "No se pudieron leer los datos de la fórmula.", PNG size error, the review texts from
  `app/review.py` (field labels and warnings) — pass `lang` down as a parameter where a helper builds text.
- Pass `lang` to `explain.explain_pairs(..., lang=lang)` (the parameter already exists — do not edit
  `app/explain.py`), to `schedule_image.render_schedule_png(..., lang=lang)`, and to the .ics builder.
- Download filenames: `mi-horario-telefono.png` / `mi-horario-a4.png` stay in Spanish mode; English mode
  uses `my-schedule-phone.png` / `my-schedule-a4.png`. `mediclaro.ics` unchanged.

## 3. Other Python files
- `app/interactions.py`: `LEVEL_ES`, `LEVEL_TEXT_ES`, `PHARMACIST` stay (tests use them); add a
  `def level_label(level, lang)` / `level_text(level, lang)` / `pharmacist(lang)` via i18n, and use them from
  main.py. `Medicine.label` fallback "Línea N" → translated.
- `app/review.py`: field labels ("Concentración", "Dosis", "Frecuencia", "Duración", "Indicaciones") and the
  frequency warning get a `lang` parameter (default "es").
- `app/schedule_image.py`: `render_schedule_png(..., lang: str = "es")`; translate the title
  ("MI HORARIO DE MEDICAMENTOS" / "MY MEDICATION SCHEDULE"), date line ("Desde el 8 de diciembre de 2026" /
  "From December 8, 2026" — write the English month names in i18n, no locale module), column headers
  (MEDICAMENTO, MAÑANA, MEDIODÍA, TARDE, NOCHE → MEDICINE, MORNING, MIDDAY, AFTERNOON, NIGHT), "Solo si lo
  necesita" → "Only if needed", "máximo cada N horas" → "at most every N hours", severity words, the
  pharmacist note, footer lines. Keep the layout and fit logic; English text can be longer — the existing
  fit/wrap functions handle it. Dose text ("1 tableta") and medicine names stay as written on the fórmula.
- `app/schedule.py` / `app/pipeline.py` (.ics): `ICS_DESCRIPTION` and event titles via i18n with a `lang`
  parameter (default "es").
- `app/extract.py`: the daily-quota message (line ~50) via i18n where it reaches the user (keep the Spanish
  constant for existing tests; add the English one and choose by lang at the point it is rendered).
- `app/pipeline.py` image errors ("El archivo '{name}' está vacío." etc.): add a `lang` parameter.
- Do NOT translate: the Gemini extraction prompt and schema (the fórmula is Spanish; extracted values stay as
  written), DDInter/CUM data, FDA quotes.

## 4. Tests (`tests/test_i18n.py`, new)
- Both languages have exactly the same keys; no empty values; `str.format` fields match between languages.
- `GET /?lang=en` → 200, response sets cookie `mediclaro_lang=en`; a following `GET /` with that cookie
  keeps English (check `lang` reaches the template context, e.g. `<html lang="en">` once run 2 lands — for
  now assert the cookie and `request.state.lang` via a tiny test route is NOT allowed; instead assert the
  cookie and that a Python-made string, e.g. the "no files" error on `POST /analizar` with the cookie, is
  English: "Select at least one photo of your prescription or the boxes.").
- `render_schedule_png(..., lang="en")` returns a valid PNG for phone and print.
- .ics in English contains the English description.
- All existing tests stay green unchanged (Spanish default).

## Done when
`pytest` green; `grep` finds no Spanish user-facing literal left in Python outside `app/i18n.py`, the
Gemini prompts/schema, and constants kept only for backward-compatible tests.
