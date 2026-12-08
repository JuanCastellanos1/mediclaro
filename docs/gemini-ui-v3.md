# G13 — UI v3: a real mobile app, in Spanish and English (run 2 of 2)

juan (2026-12-08, after v2): "It is still not good … look for good mobile app design … add an english mode".
v2 read as a printed form. v3 must read as a polished native-feeling mobile app while keeping the MediClaro
identity: ink + cobalt + stamp red, highlighter yellow for "check this", a glyph+ring per medicine,
Bricolage Grotesque headings, IBM Plex Mono for doses and times.

## References (researched 2026-12-08)
- **Apple Health → Medications** (support.apple.com/105064): a "Log" of today grouped by time; each
  medicine has its own shape and colours; one tap marks Taken; a completion state.
- **Medisafe** (Timeline view, medisafe.com release notes; App Store screenshots): a vertical day timeline
  of white cards, time on the right, a persistent primary action at the bottom.
- **Scan-to-fill apps** (SnapRx, Cadence, Pill Reminder Kit on the App Store): photograph the label →
  confirm the extracted fields → schedule; privacy line next to the camera ("photos are read, then
  discarded"); optional fields tucked away so the main path stays short.
- **Medicine-reminder case study** (bootcamp.uxdesign.cc): today split Morning / Mid-day / Night; card =
  picture + name + bold dose + instruction; large tap targets for users over 50.
- **Health-app onboarding** (uxdesign.cc "Onboarding for mobile health apps"): show the value first, one
  primary action per screen, a short how-it-works.

## Tokens (top of static/styles.css; replace the v2 tokens)
| Token | Value | Use |
|---|---|---|
| --bg | #EFECE6 | app background (warm grey) |
| --surface | #FFFFFF | cards |
| --ink | #1B1B1A | text |
| --muted | #5F5B52 | secondary text (AA on white and on --bg) |
| --line | #E4DFD5 | card borders, dividers |
| --cobalt | #1F3FBF | primary buttons, links, focus ring, current step |
| --cobalt-tint | #E9EDFB | selected/secondary fills |
| --red | #C2261B, --red-tint #FBEAE8 | SEVERE / NO VERIFICADO / errors |
| --amber-tint | #FFF5CC, --highlighter #F2D63A | "Revisar" chips and fields to check |
| --green | #1F7A4D, --green-tint #E6F3EC | taken / all done / VERIFICADO |
Radius: cards 18px, buttons 14px, chips 999px. Shadow (cards only): `0 1px 2px rgba(27,27,26,.06),
0 6px 20px rgba(27,27,26,.05)`. Spacing 4/8 scale (`--s-1`…`--s-8`). Side margins 20px.
Type: h1 Bricolage 800 28–32px (max 2 lines), h2 Bricolage 700 20px, body 16–17px/1.5
(`"Instrument Sans", system-ui`), labels 13px, doses/times Plex Mono 600.
Still AVOID: colour gradients (except none), glassmorphism, emoji icons, sparkle/robot "AI" icons, stock
photos, browser-default controls.

## App shell (every template)
- `body` background `--bg`. `.app` = max-width 440px, centred; on ≥ 600px viewports the app sits in a
  phone-like frame (white-ish surface, radius 28px, the card shadow, margin 32px auto) — no ruled paper.
- **Top bar** (`header.app-bar`): left a small logo mark (inline SVG: cobalt ring with a pill glyph) +
  "MediClaro" (Bricolage 700, 18px). Right: the language switch — a segmented control `ES | EN`, 2 links,
  44px tall, current one filled cobalt with white text, `aria-current="true"`, `lang` attribute on each
  link, link `href="/?lang=en"` / `"/?lang=es"`. Show the switch on the home, limit and error pages only
  (results pages are POST responses; switching there would lose the scan). On other pages show the current
  language code as a small muted chip.
- **Progress** (replace `templates/_steps.html` macro, same name and signature `steps(current)`): four thin
  pill segments (6px tall, radius 999px; done = cobalt, current = cobalt, upcoming = --line) and a caption
  under them: `t("steps.caption", n=current, name=…)` → "Paso 2 de 4 · Revisar" / "Step 2 of 4 · Review".
  Keep for tests, inside the macro: each step as an element with class `steps-item` and the current one
  `steps-item steps-item--current" aria-current="step"`, containing `<span …>{{ n }}</span>` (the number in a
  span; may be visually hidden). Use a list without native markers (`list-style: none`) and no `<ol>` auto
  numbering — v2 showed "1. 1 …" double numbers; that must not happen anywhere.
- **Footer**: small muted text `t("footer.disclaimer")` ("Información, no consejo médico." / "Information,
  not medical advice.") and, on results pages, a link "Nueva fórmula"/"New prescription".
- **Sticky action bar** on ≤ 600px: the screen's primary action in `.action-bar`, `position: sticky;
  bottom: 0`, background `--bg` with 90% opacity-free solid colour, top border `--line`, padding 12px 20px +
  `env(safe-area-inset-bottom)`. Content must not be hidden behind it at the end of the page.
- **Buttons** (audit every template, including limite.html, resultado.html, the back button, the
  "Ver alertas" banner button, the calendar/print forms — no browser-default button may remain):
  `.btn-primary`: full width, min-height 52px, cobalt, white text, radius 14px, Bricolage 700 17px, an
  inline SVG icon before the text (camera / check / download / arrow). `.btn-secondary`: full width,
  52px, white surface, 1.5px cobalt border, cobalt text. `.btn-ghost`: text button, cobalt, 44px tall.
  Disabled: --line background, --muted text, `cursor: not-allowed`. Focus: 3px cobalt ring, 2px offset.
  Every interactive element ≥ 44×44px.

## Screens
### Home (`index.html`, `inicio.js`)
1. Hero card: h1 `t("home.title")` — ES must contain "Tome una foto" (test): "Tome una foto de su fórmula y de
   las cajas"; EN "Take a photo of your prescription and your pill boxes". One-line subtitle
   `t("home.subtitle")` ("Le damos un horario claro y revisamos las combinaciones peligrosas." / "We turn it
   into a clear schedule and check for risky combinations."). The existing illustration, smaller
   (max-height 120px), inside the card on the right or under the text. No dead whitespace.
2. Upload: two large tappable dropzone cards ("Fórmula" / "Prescription", "Cajas" / "Pill boxes") with an
   icon, title and a one-line hint. After a file is chosen, show thumbnails inside the card
   (`URL.createObjectURL`, max 4 thumbs + "+N"), a green check and "1 foto" / "3 fotos" ("1 photo"/"3 photos").
   Keep the inputs (`name="formula"`, `name="cajas"`, ids `input-formula`, `input-cajas`), feedback ids, and
   the form `#upload-form` POST /analizar.
3. Primary `Leer fórmula` / "Read prescription" (`#submit-button`) in the sticky action bar.
4. Secondary card-button for the example (keep `#example-form` POST /ejemplo; ES text must contain "Probar con
   un ejemplo"): title "Probar con un ejemplo" / "Try an example", line "Fórmula ficticia con warfarina +
   ibuprofeno" / "Fictional prescription with warfarin + ibuprofen", chevron on the right. Remove the lone
   "o" divider.
5. "Cómo funciona" / "How it works": 3 compact cards (icon + title + one line), stacked on phones, no `<ol>`
   numbers: Foto → Revisar → Horario y alertas (EN: Photo → Review → Schedule and alerts).
6. Privacy: a small muted card with a lock icon and a short text (ES/EN) — same meaning as today's paper strip
   (photos are not stored; they are sent to Google Gemini's free tier, which may use them to improve its
   services; use test prescriptions or cover your name and ID).
7. Reading state (`inicio.js`): when either form is submitted, show the existing reading panel as a card with
   the photo thumbnail (if any), a thin indeterminate progress bar (no animation under reduced motion) and the
   log lines, translated (the page can read `document.documentElement.lang`; put the log strings in
   `data-*` attributes rendered from `t()` so JS has no hard-coded Spanish).

### Revisar (`revisar.html`, `revisar.js`)
One white card per medicine: header = glyph/pill art, name (Bricolage 700 18px), status badge
("VERIFICADO INVIMA" green-tint / "NO VERIFICADO" red-tint, text + colour). Flags as small chips. Fields to
check first: amber-tint panel with a highlighter chip "Revisar"/"Check", the AVISO text, the input (52px,
radius 12px, 1.5px border, cobalt on focus) and the "Está correcto"/"This is correct" checkbox (custom 24px
box, 44px row). Other fields in a 2-column grid of label (13px muted) + value (Plex Mono). Sticky action bar:
"Faltan N por revisar"/"N left to check" (ES text exactly "Faltan N por revisar") and the `Confirmar` /
"Confirm" button (ES text "Confirmar"), disabled until N = 0 (keep the JS behaviour and ids).

### Horario (`horario.html`, `horario.js`)
- Alert banner card (red-tint, red left bar, icon) with the existing text/form; its button styled.
- "Pastillero de hoy" / "Today's pillbox" (ES text must stay "Pastillero de hoy") + progress "0 de N tomas"
  / "0 of N doses" with a thin cobalt bar.
- Time groups as cards: header row = drawn icon + "Mañana"/"Morning" + time chip; rows inside: pill art 40px,
  name 16px semibold, dose 13px muted (Plex Mono), tags as chips, time right-aligned (Plex Mono), and a 28px
  round check on the far right. The row is the existing `button.dose-toggle` (`aria-pressed`), ≥ 64px tall;
  keep `.pastillero`, `.slot-section`, `.dose-toggle`, `.dose-time`, `#taken-count`, `#all-done`.
  Taken = green check, row muted, a small "TOMADA"/"TAKEN" chip; all-done card green-tint.
- "Solo si lo necesita"/"Only if needed" card. Review note card.
- Save card: `Descargar mi horario`/"Download my schedule" primary (sticky on phones), "Versión para imprimir
  (A4)"/"Print version (A4)", "Agregar al calendario (.ics)"/"Add to calendar (.ics)" and "Ver alertas (paso 4)"
  / "See alerts (step 4)" as secondary buttons. Keep all forms, hidden inputs and `#download-phone-form`.
- "Su fórmula confirmada (N medicamentos)" `<details>` card with a proper chevron.

### Alertas (`alertas.html`)
Quiet white cards. Each: a severity badge (text + colour + icon, never colour alone) "GRAVE"/"SEVERE",
"MODERADA"/"MODERATE", "LEVE"/"MINOR"; the two medicines with their glyphs; the plain explanation; the FDA
quote `<details>` ("Según la etiqueta oficial (FDA, EE. UU.):" / "According to the official label (FDA,
US):", "Ver texto original (inglés)" / "Show original text", "Ver la etiqueta en DailyMed" / "View the label
on DailyMed"); source line "DDInter 2.0"; closing "Pregúntele a su farmacéutico…" in the user's language.
No duplicated severity heading above each card (group headings are fine if not repeated in the card).
`Terminar`/"Done" primary.

### Limit, result/error pages (`limite.html`, `resultado.html`)
Same shell, a centred card with an icon, title, text and a primary button back home. All text via `t()`.

## i18n rules for templates
- Every visible string comes from `t("key")`; add the keys to BOTH `es` and `en` in `app/i18n.py` (this run
  may edit that file; keep existing keys). `<html lang="{{ lang }}">`. `<title>` translated.
- Medicine names, doses, frequencies stay as read from the fórmula (they are data).
- The ES text of strings that tests assert must stay identical (search tests for `in response.text`).
- Add to `tests/test_i18n.py`: a test that scans `templates/*.html` for `t("…")` / `t('…')` keys and asserts
  each exists in both languages; a test that `GET /?lang=en` renders `<html lang="en">` and "Take a photo".

## Done when
pytest green; screenshots at 390×844 and 1440 of home ES/EN, upload with thumbnails, Revisar, Horario,
Alertas pass Claude's review: app-like cards, no default buttons, no double numbering, nothing under the
sticky bar, AA contrast, 44px targets.
