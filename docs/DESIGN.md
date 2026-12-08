# DESIGN — "La fórmula y el pastillero"

Must look human-designed, not AI-made.

## References
- ClearRx prescription system (Deborah Adler and Klaus Rosburg, 2004, MoMA): colored ring per item, strict label hierarchy, warning icons.
- The pastillero semanal: the schedule screen IS the organizer, compartments mañana / mediodía / tarde / noche.
- Fórmula médica and pharmacy receipt paper: off-white paper, thin rules, mono label-printer type for doses, rubber-stamp VERIFICADO INVIMA.
- NHS accessibility rules: WCAG AA minimum, never color alone, visible focus, real text.

### What we take from each (researched 2026-12-08)
- **ClearRx** ([MoMA](https://www.moma.org/collection/works/94534), [Wikipedia](https://en.wikipedia.org/wiki/ClearRx), [Drug Topics](https://www.drugtopics.com/view/target-hit-bulls-eye-clearrx-prescription-bottle)): six colored rings tell one household's medicines apart; the drug name sits where you read it first (top), the rest follows. → each medicine row leads with its glyph+ring and the name, dose line second, instructions third. Red means caution and only caution.
- **Patient-safety label guidance** ([NHS SPS, design for safety](https://sps.nhs.uk/articles/understanding-design-for-safety-in-medicines-packaging-and-labels/), [MHRA labelling guidance](https://assets.publishing.service.gov.uk/government/uploads/system/uploads/attachment_data/file/946705/Best_practice_guidance_labelling_and_packaging_of_medicines.pdf), [NHS typography](https://service-manual.nhs.uk/design-system/styles/typography)): a strict information hierarchy, large legible text, no ambiguous abbreviations (write "microgramos", never "µg"; "cada 8 horas", not only "c/8h" in our output).
- **Pill-organizer apps** ([Pill Reminder Kit](https://apps.apple.com/us/app/id6764156276), [PillCase](https://apps.apple.com/fr/app/pillcase/id6447700106?l=en-GB)): the ones that stand out feel like a notebook or a physical pill box, not a clinical dashboard. Most of the category is blue-white cards with rounded shadows: that is exactly what we avoid.

## Visual system
| Token | Value | Use |
|---|---|---|
| paper | #F4F1EA | background |
| ink | #1B1B1A | text, 1px borders |
| rule | #CFC8B8 | thin rules |
| cobalt | #1F3FBF | the one accent (ballpoint) |
| stamp-red | #C2261B | warnings, NO VERIFICADO |
| highlighter | #F2D63A | needs-check marker swipe behind text, not a box fill |

- Each medicine: a color ring from 6 muted pigments PLUS a shape glyph (circle, square, triangle, diamond, hexagon, half-moon), so color is never the only cue.
- Type: Bricolage Grotesque display (fallback Instrument Sans); IBM Plex Mono for dose lines; body 18px minimum, schedule 20px.
- Square corners or 2px radius, 1px ink borders. No shadows, gradients or glass.
- Motion only: stamp press on verify; compartment fill when a dose is taken.

## Screens
1. **Inicio:** one sentence "Toma una foto de la fórmula y de las cajas", two big camera buttons, a paper strip explaining what happens to the photo.
2. **Leyendo:** the photo with a scanning rule, mono lines appearing.
3. **Revisar:** fórmula-style table with glyph+ring, name as written, INVIMA stamp or red NO VERIFICADO, dose in mono; low-confidence fields highlighted with inline editor; Continuar disabled with "Faltan N por revisar".
4. **Pastillero:** weekly organizer grid, tap a compartment to see pills, "Agregar al calendario" downloads .ics.
5. **Alertas:** pharmacy-label cards GRAVE / MODERADA / LEVE plus icon, plain-Spanish explanation, DDInter source, "Pregúntele a su farmacéutico".

Footer everywhere: "Información, no consejo médico."

## AVOID
Purple/blue gradients, sparkle/robot icons, emoji icons, glass cards, rounded-2xl shadow card grids, "Powered by AI" hero, stock doctor photos, Inter-only type, centered hero with three feature cards.

## Round 2 (juan, 2026-12-08): downloadable schedule image + "don't get lost" flow

### References (researched 2026-12-08)
- **AHRQ Pill Card / "My Medicines List"** ([current guide](https://www.ahrq.gov/health-literacy/improve/pharmacy/medicine-list.html), [Spanish version](https://www.ahrq.gov/es/health-literacy/improve/pharmacy/medicine-list.html), [archived pill card guide](https://webarchive.library.unt.edu/web/20120916234217/http://www.ahrq.gov/qual/pillcard/pillcard.htm)): a US public-domain health-literacy tool. One row per medicine, four time-of-day columns with pictures (morning, afternoon, evening, night/bedtime), the amount written in the cell ("½ pill", "1 pill"); "as needed" medicines are left off the grid because they have no fixed time. → our schedule image copies this structure: rows = medicines (glyph + ring + name + strength), columns Mañana / Mediodía / Tarde / Noche with drawn icons, cell = dose text, PRN in a separate strip under the grid.
- **GOV.UK step by step navigation** ([pattern](https://design-system.service.gov.uk/patterns/step-by-step-navigation), [GDS blog](https://gds.blog.gov.uk/2018/10/17/building-a-better-gov-uk-step-by-step/)): numbered steps in a fixed order for a journey with a clear start and end, tested with people with low digital literacy. → a numbered step bar on every screen: 1 Fotos · 2 Revisar · 3 Horario · 4 Alertas; the current step marked by weight + ring, not color alone; one primary button per screen with a plain verb; a visible "Atrás".

### Decisions
- Horario and Alertas become separate screens (one thing per page). The DDInter check (local, instant) still runs when the user confirms, so the Horario screen shows a banner if a GRAVE/MODERADA pair exists ("Hay 1 alerta GRAVE. Véala en el paso 4."), so nobody downloads a schedule without seeing it. openFDA + the Gemini rewrite run only on the Alertas screen.
- The schedule image is drawn by code (Pillow), never by AI: only confirmed, scheduled lines; deterministic for the same input.
