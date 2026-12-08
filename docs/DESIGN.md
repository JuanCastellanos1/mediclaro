# DESIGN — "La fórmula y el pastillero"

Must look human-designed, not AI-made.

## References
- ClearRx prescription system (Deborah Adler and Klaus Rosburg, 2004, MoMA): colored ring per item, strict label hierarchy, warning icons.
- The pastillero semanal: the schedule screen IS the organizer, compartments mañana / mediodía / tarde / noche.
- Fórmula médica and pharmacy receipt paper: off-white paper, thin rules, mono label-printer type for doses, rubber-stamp VERIFICADO INVIMA.
- NHS accessibility rules: WCAG AA minimum, never color alone, visible focus, real text.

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
