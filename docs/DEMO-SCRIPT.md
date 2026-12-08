# Demo video script (target 2:45)

Phone-width screen recording of the live app (or `uvicorn` locally), plus a few close-ups. Voice-over in
English with Spanish UI on screen; on-screen captions in English. All data shown is fictional
(`eval/images/rx_print_01.jpg`, the synthetic box `syn_box_03.jpg`). Never show a real patient's fórmula.

| Time | Screen | Voice-over |
| --- | --- | --- |
| 0:00–0:15 | A fórmula and two boxes on a table; the brand on the box differs from the name on the paper. | "In Colombia you leave the pharmacy with a prescription and boxes that often don't use the same names. Older patients and caregivers have to work out alone which box is which, how many a day, and when." |
| 0:15–0:25 | MediClaro home, step bar 1 Fotos. | "MediClaro turns one photo of the prescription, plus the boxes, into a schedule you can check and keep." |
| 0:25–0:45 | Take/choose the fórmula photo and one box; tap **Leer fórmula**; the reading panel with the scan line. | "Gemini reads the photos and returns every field with its own confidence. That is the only thing the AI does." |
| 0:45–1:15 | Step 2 Revisar: NO VERIFICADO stamp, "La concentración no coincide con la caja", yellow-marked fields, "Faltan 3 por revisar"; fix one field, tick "Está correcto". | "Then plain code takes over. Each medicine is matched to INVIMA's official registry, and the box is checked against the prescription: here the box says 25 milligrams and the doctor wrote 50. Anything unsure is shown to you, and nothing is scheduled until you confirm it." |
| 1:15–1:40 | Step 3 Horario: alert banner, pastillero grid, tap a dose "✓ tomada". | "Confirmed lines become a daily organizer: morning, noon, afternoon, night. 'Once a day at night' lands at 8 PM; 'only if you need it' stays off the grid." |
| 1:40–1:55 | Tap **Descargar mi horario**; show the phone PNG full-screen; then the A4 version. | "One tap gives you a schedule image for your lock screen, or an A4 page for the fridge, drawn by code from exactly what you confirmed. There's also a calendar file." |
| 1:55–2:20 | Step 4 Alertas: GRAVE card Warfarina + Ibuprofeno, FDA quote, plain-Spanish rewrite, DailyMed link, "Pregúntele a su farmacéutico". | "Interactions come from DDInter, a curated database, not from the model. The model only rewrites the official FDA label text in plain Spanish, and its answer is checked: it may only name your medicines, and it may never say a combination is safe or tell you to stop a medicine." |
| 2:20–2:35 | EVAL.md table (scroll), then the failure case rx_print_01. | "On 20 held-out photos, including blurred ones, it read 98% of names and strengths. More importantly, after the app's checks, the schedule a user sees was right for every line, with zero dangerous errors. Here's a failure it caught, and how we fixed it." |
| 2:35–2:45 | Footer "Información, no consejo médico."; GitHub URL + live URL. | "MediClaro is information, not medical advice: it gets you to your pharmacist with the right questions. Free tier, open source, built for Colombia." |

## Recording notes
- Record at 390×844 (phone) with a visible cursor/tap indicator; zoom into the stamp and the alert card.
- Warm up the Render service first (free plan sleeps after 15 idle minutes) so the recording does not show the wake-up.
- Use 1 scan for the recording; the public demo allows 5 per visitor per hour.
- Keep the Gemini key and the Render dashboard off screen.
