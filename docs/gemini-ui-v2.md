# G11 — UI v2: "La fórmula y el pastillero", polished

juan (2026-12-08): "empower the UI so it is better looking, look for app references online."
Keep the identity in `docs/DESIGN.md` (paper #F4F1EA, ink, cobalt as the one accent, stamp red only for
caution, highlighter yellow for "check this", glyph+ring per medicine, Bricolage Grotesque + IBM Plex Mono,
square corners / 2px radius, 1px ink borders). This round raises craft; it does not change the brand.

## References (researched 2026-12-08)
- **Apple Health → Medications** (support.apple.com/105064): every medicine gets a user-recognisable pill
  shape and its own colours; the day is a "Log" grouped by time, each dose marked Taken; a completion state when
  everything is logged. → pill illustrations in each medicine's colour + glyph; a day log; an all-done state.
- **Medicine-reminder case studies** (bootcamp.uxdesign.cc "Medicine reminder app with a twist";
  uxplanet "Remedi"): today split by time of day, each card = picture + name + bold dose + instruction;
  large tap targets and big type for users over 50; a headline count of what is due.
- **AHRQ Pill Card** and **GOV.UK step by step** (already applied; keep).

## Global (static/styles.css)
1. Tokens first, at the top of `:root`: spacing scale `--s-1:4px --s-2:8px --s-3:12px --s-4:16px --s-5:24px
   --s-6:32px --s-7:48px --s-8:64px`; radius `--r:2px`; motion `--ease: cubic-bezier(.2,.8,.2,1)`. Use them.
2. Layout: `.page` max-width 560px, centred. Above 600px viewport the body shows a faint ruled-paper
   background (thin horizontal `--rule` lines every 32px at low opacity via `repeating-linear-gradient` of
   flat colours — this is a ruled-paper texture, not a colour gradient) and the page itself is a paper sheet:
   `--paper` background, 1px `--rule` border, generous padding. On phones no sheet border.
3. Type: body 18px / 1.55, `h1` clamp(2rem, 7vw, 2.75rem) Bricolage 800 tight tracking (-0.02em),
   `h2` 1.375rem 700. Doses and times always IBM Plex Mono 600.
4. Focus: `:focus-visible` = 3px cobalt outline, 3px offset, on every interactive element.
5. Motion only for: stamp press (scale 1.15→1, rotate -4deg→-2deg, 180ms) and dose check. Wrap all
   animation/transition in `@media (prefers-reduced-motion: no-preference)`.
6. Contrast WCAG AA everywhere (muted text on paper must stay ≥ 4.5:1; #5A564C passes).
7. Sticky primary action on phones (≤ 600px): the screen's one primary button sits in a bar
   `position: sticky; bottom: 0` with paper background and a 1px top rule, safe-area padding
   (`env(safe-area-inset-bottom)`). Index: "Leer fórmula"; Revisar: "Confirmar" + "Faltan N por revisar";
   Horario: "Descargar mi horario".
8. AVOID (hard rule): colour gradients, glassmorphism, drop shadows on cards, emoji as icons, sparkle/robot
   icons, rounded-2xl shadow card grids, centered hero + three feature cards, stock photos.

## templates/_macros.html
Add `pill_art(index, shape, size=56)` next to `med_glyph`: an inline SVG, `aria-hidden="true"`.
- `shape == "capsule"`: a horizontal capsule (two halves split at the middle): left half filled with the
  medicine colour (`currentColor`), right half paper with a 2px ink-ish stroke in currentColor; the medicine's
  glyph (same shape set as `med_glyph`, by `index % 6`) drawn small in paper colour on the coloured half.
- `shape == "tablet"`: a round tablet seen from above: circle filled with a light tint of the colour
  (use `fill="currentColor" fill-opacity=".18"`), 2px stroke currentColor, a score line, and the glyph in
  currentColor at the centre.
- otherwise: the `med_glyph` ring+glyph at the size given.
- The wrapper `<span class="pill-art med-glyph--{{ index % 6 }}">` so it inherits the existing colour classes.

## templates/index.html + static/inicio.js (step 1)
- Hero: keep the H1 text exactly "Tome una foto de la fórmula y de las cajas". Under it, an inline SVG
  illustration (~ 320×170, scales to width): a fórmula sheet slightly rotated (-3deg) with a thin ink border,
  a cobalt header rule, 3 handwritten-looking lines drawn as paths, a small rubber stamp "INVIMA" outline in
  cobalt; to its right two drawn pills (one capsule, one tablet) in two of the medicine pigments. Flat colours,
  1.5–2px strokes, no shadows. `role="img"` + `aria-label="Una fórmula médica y dos pastillas"`.
- "Cómo funciona": an ordered list of 3 numbered steps in a row on ≥ 600px, stacked on phones:
  1 "Foto de la fórmula y las cajas" · 2 "Usted revisa lo que leímos" · 3 "Su horario y las alertas".
  Numbers in Plex Mono inside a 1px ink square (same as the step bar), short line under each.
- The two capture buttons: big tiles (min-height 96px) with a drawn line icon on the left (a sheet icon for
  fórmula, a box icon for cajas; inline SVG, currentColor), kicker + title as now. When a file is chosen the
  tile shows a cobalt check and the file feedback (existing ids `formula-feedback`, `cajas-feedback`).
- Primary submit "Leer fórmula" (keep id `submit-button`), sticky on phones (see Global 7).
- Keep the existing `#example-form` (POST /ejemplo, button text "Probar con un ejemplo", note text) as a
  secondary, text-style button with an arrow → under the main form ("o" divider line before it).
- inicio.js: submitting `#example-form` must also show the existing reading panel (no thumbnail; log lines
  "Leyendo la fórmula de ejemplo…") and disable its button; respect reduced motion like the main form.
  Keep all existing behaviour and ids of the main form.
- Keep the privacy `paper-strip` text exactly.

## templates/horario.html + static/horario.js (step 3) — the "Hoy" view
Context now also has `scheduled_count` (int) and `line_shapes` (dict line_no → "capsule"|"tablet"|"other").
- Order on the page: H1 "Su horario" → alert banner (unchanged text/form) → **Pastillero de hoy** (keep this
  exact heading text) → Solo si lo necesita → Guardar o imprimir → Su fórmula confirmada (moved to the end,
  inside `<details>` with summary "Su fórmula confirmada (N medicamentos)", open by default is NOT needed).
- Under the Pastillero heading: a progress line in Plex Mono: "<span id='taken-count'>0</span> de
  {{ scheduled_count }} tomas hoy" and a thin progress bar (1px ink border, cobalt fill, width updated by JS;
  `role="progressbar"` with aria-valuenow/max).
- Replace the 2×2 grid with a vertical day log: one section per slot that has doses (skip empty slots
  entirely instead of showing "Vacío"; if a slot is empty do not render it). Section header: slot name in
  Bricolage 700 + a time chip (Plex Mono, 1px ink border, e.g. "08:00") + a small drawn sun/moon icon
  (inline SVG line icons: sunrise for Mañana, sun for Mediodía, sunset for Tarde, moon for Noche).
- Each dose is a card row (1px rule border, paper background, 2px radius, min-height 88px, whole row is
  the existing `button.dose-toggle` with `aria-pressed`): left `pill_art(index, line_shapes.get(line_no))`
  56px; middle name (Bricolage 700, 1.25rem), dose text in Plex Mono 600, tags as small chips
  (1px rule border, e.g. "con las comidas"); right a 40px square check box. Keep the `.pastillero` class on
  the wrapper and `.dose-toggle`, `.slot-section`, `dose-time` (show time on the row in Plex Mono) so tests
  and JS keep working. Times "08:00", "20:00" must appear in the HTML.
- Taken state (JS): the check box fills ink with a paper ✓ (drawn SVG, not emoji), a red-ink-free cobalt
  "TOMADA" rubber stamp label appears rotated -2deg with the stamp animation, the row text turns muted.
  Update `#taken-count` and the progress bar. When all are taken show `#all-done` (hidden by default): a
  stamp-style block "TODAS LAS TOMAS DE HOY" + "Buen trabajo. Mañana empieza de nuevo." (`role="status"`).
- PRN section: same row style but not toggleable, with pill art, the note "(máximo cada 8 horas)" etc. kept.
- Guardar: "Descargar mi horario" primary (sticky on phones), the other three as secondary buttons in a
  2-column grid on ≥ 600px. Keep every form, hidden input, action and id exactly (`download-phone-form`).
- Confirmed list rows: use `pill_art` 40px instead of the plain glyph; keep stamps VERIFICADO INVIMA /
  NO VERIFICADO and flag lists.

## templates/revisar.html + static/revisar.js (step 2)
- Each medicine is a card (1px ink border, 2px radius, paper): header row = number "01" mono, `pill_art` (context has `line_shapes`, line_no → shape)
  (shape from the line's form if available in context, else glyph) and name; stamp under the name.
- Confirmed (not-to-check) fields: a 2-column definition grid (label small muted, value Plex Mono), so a card
  is short. Fields to check stay first, full width, with the highlighter swipe behind the label, the cobalt
  left rule, the AVISO line and the "Está correcto" checkbox (keep names/ids the JS and tests use).
- Bottom: sticky bar on phones with "Faltan N por revisar" (keep exact text) and the "Confirmar" button.

## templates/alertas.html (step 4)
- Group by severity with section headings "GRAVE", "MODERADA", "LEVE" (keep the words), each alert a
  pharmacy-label card: top band in ink with the severity word in Plex Mono caps and a drawn warning icon
  (triangle for GRAVE in stamp red outline, circle-! for MODERADA, i for LEVE), then the two medicines with
  their `med_glyph`, the plain-Spanish text, the FDA quote details (keep all texts: "Según la etiqueta
  oficial (FDA, EE. UU.):", "Ver la etiqueta en DailyMed", "Ver texto original (inglés)", "DDInter 2.0",
  "Terminar"), and "Pregúntele a su farmacéutico" as a closing line.

## Do not change
- Any Python file, any route, form action, input `name`, hidden input, or element id used by JS/tests.
- Visible strings the tests assert (search `tests/test_app.py` for `in response.text`).
- The step bar macro (`_steps.html`) and the footer text "Información, no consejo médico.".
- Fonts stay loaded from Google Fonts as now (no new network origins, no new JS libraries).

## Done when
`pytest` passes; screenshots at 390/768/1440 px pass Claude's review against this card and DESIGN.md AVOID.
