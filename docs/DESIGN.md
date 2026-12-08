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
