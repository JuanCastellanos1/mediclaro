# MediClaro

**Una foto de la fórmula y de las cajas → un horario que se puede descargar, revisado por usted.**

**Live demo: https://mediclaro.onrender.com** (free plan: the first visit after 15 idle minutes takes about a
minute to wake up). **In English: https://mediclaro.onrender.com/?lang=en** (ES | EN switch at the top of the
home screen). Demo video: https://youtu.be/Oj3wIHdDALU. No photos at hand? Tap "Try an example", or use the fictional images in [`samples/`](samples/README.md).

MediClaro is a Spanish-first mobile web app for Colombian patients and caregivers. You photograph a
prescription (*fórmula médica*) and, if you have them, the medicine boxes you were given (optional).
MediClaro reads them, checks each medicine against Colombia's official drug registry (INVIMA CUM), asks you
to confirm anything it is not sure of, and gives you:

- a daily pill organizer (mañana / mediodía / tarde / noche),
- a **downloadable schedule image** (phone 1080×1920 for the lock screen, A4 at 300 dpi for the fridge),
- **alarms for every dose**: a calendar file (`.ics`) with one daily-repeating event and alarm per dose
  time, which rings on the phone even when it is locked, plus a "Mis alarmas" screen (installable on the
  home screen) with the next dose, today's doses and an in-app alarm with "Ya la tomé" / "Posponer 10 min",
- interaction alerts between your medicines, with the official FDA label text behind each one, explained in
  plain Spanish or English.

> Información, no consejo médico. MediClaro never tells anyone to stop or change a medicine.

## The problem

In Colombia a patient often leaves the EPS pharmacy with a handwritten or printed fórmula plus boxes
whose brand names do not match it ("Losartán 50 mg" on paper, "LIFEBACK 25 mg" in the bag). Older
patients and caregivers have to work out by themselves which box is which, how many times a day, and at
what time. Mistakes here are silent: the wrong strength, a dose that disappears from the routine, or two
medicines that should not be taken together without asking.

## How it works (4 steps)

1. **Fotos** – the fórmula; box photos are optional (up to 6 photos). Without a box, each medicine is
   still looked up in INVIMA by ingredient(s) and strength ("EN INVIMA" or "NO ENCONTRADO EN INVIMA");
   a box photo adds the brand check ("VERIFICADO INVIMA").
2. **Revisar** – every field the AI was unsure of, or that disagrees with the box, is shown for the
   user to correct or confirm. Nothing safety-relevant is scheduled until it is confirmed.
3. **Horario** – the organizer, the next dose, the downloadable image and the alarms (calendar file
   and the "Mis alarmas" screen).
4. **Alertas** – interaction alerts (GRAVE / MODERADA / LEVE) with the FDA label quotes.

## What the AI does, and what it does not

Gemini does **one job: read the photos**. Everything after that is deterministic code that can be tested.

| Step | Who | Why |
| --- | --- | --- |
| Read fórmula + boxes into JSON with a confidence per field | Gemini (vision, structured output) | Handwriting and real packaging need a vision model |
| Match each medicine to INVIMA CUM | Code (rapidfuzz on the official registry) | Must be auditable |
| Reconcile prescription vs. boxes (strength mismatch, missing box) | Code | A model must not decide that 25 mg = 50 mg |
| Parse "cada 12 horas", "1-0-1", "en ayunas", "en la noche" into times | Code | Same input → same schedule |
| Interaction severity | Code, from DDInter 2.0 | No model invents an interaction |
| Plain-Spanish rewrite of the FDA label quote | Gemini (optional, one call) | Post-checked: may only name the medicines given, may not say "es seguro", may not say stop/change; any failure → the plain base alert is shown |
| Schedule image | Code (Pillow) | The image must show exactly what was confirmed |

**Sample input → output** (fictional prescription, abridged):

```json
// Gemini output for one line (fórmula) and one box
{"line_no": 1, "name_as_written": {"value": "Losartán", "confidence": "high"},
 "strength": {"value": "50 mg", "confidence": "high"},
 "frequency": {"value": "cada 12 horas", "confidence": "high"}}
{"brand_name": {"value": "LIFEBACK LOSARTAN 25", "confidence": "high"},
 "strength": {"value": "25 mg", "confidence": "high"},
 "registro_sanitario": {"value": null, "unreadable": true}}
```

What the user then sees: *Losartán · 08:00 y 20:00 · [!] La concentración no coincide con la caja* –
the strength is held for confirmation instead of being scheduled silently.

## Evaluation

Full report: [`EVAL.md`](EVAL.md). Held-out `test` split (20 images: 7 good, 4 normal, 9 blurred),
`gemini-3.5-flash-lite`, free tier – the same model the app calls first:

| Name | Strength | Frequency | Schedule correct (what the user sees) | Dangerous schedule errors | Mean latency |
| --- | --- | --- | --- | --- | --- |
| 98% (51/52) | 98% (51/52) | 93% (27/29) | 100% (29/29) | 0 | 7.8 s |

"Training" here means prompt tuning on the `dev` split only (Gemini is not fine-tuned); the `test` split
is held out. Field accuracy measures what the model read; schedule accuracy measures what the organizer
would show after the app's checks.

**Synthetic Colombian boxes** (8 boxes rendered from real INVIMA CUM rows + blurred copies, labelled
synthetic, reported separately in [`EVAL_synth_boxes.md`](EVAL_synth_boxes.md)), Flash Lite: name 100% (16/16),
strength 100% (16/16), INVIMA CUM match 100% (16/16), mean latency 4.9 s. One wrong field: a blurred
registro sanitario read as 2008M instead of 2009M (medium confidence). The match rate is an upper bound,
since every synthetic box is in the registry by construction.

### Two failure cases (from `EVAL.md`)

1. **"1 vez al día en la noche" read as "1 vez al día"** (`rx_print_01.jpg`, high confidence). The model
   moved "en la noche" into the instructions field. At field level this is an unsafe silent error. The
   scheduler now also reads night / ayunas qualifiers from the instructions, so the organizer shows
   20:00 (correct). Caveat: this fix was found on a `test` image, so that image no longer counts as
   fully held out.
2. **The same line on the blurred copy** (`rx_print_01_blur.jpg`): same error, same outcome. Flag recall on
   the test set is 71% (5/7): two wrong fields were returned with high confidence and not flagged,
   which is why the Revisar step always shows the full confirmed fórmula, not only the flagged fields.

## Stack

FastAPI + Jinja2 (server-rendered, works without JavaScript) · SQLite · `google-genai` · Pillow ·
rapidfuzz · `ics` · httpx · pytest. Model chain: `gemini-3.5-flash-lite` (the evaluated model, 500
requests/day) → `gemini-3.6-flash` → `gemini-3.8-flash` → `gemini-3.1-flash-lite`, with a per-model quota
tracker for the free tier (requests per minute and per day). The larger models are only a fallback: a
planned 3.8 Flash comparison on the 9 blurred test images was dropped because 3.8 Flash answered "overloaded"
(503) on 6 of 7 reads on 2026-12-08 ([`EVAL_blurred_test9.md`](EVAL_blurred_test9.md)), so no accuracy claim is made for it.

## Data and licenses

| Data | Use | License |
| --- | --- | --- |
| INVIMA *Código Único de Medicamentos* (CUM), datos.gov.co | Registry match, synthetic boxes | CC BY-SA 4.0 (dataset metadata, `i7cb-raxc`) |
| DDInter 2.0 | Interaction severity | CC BY-NC-SA 4.0 (non-commercial) |
| openFDA drug labels | Interaction quotes, DailyMed links | US government open data (open.fda.gov terms) |
| Box photos for the eval | Wikimedia Commons | Per file in `eval/SOURCES.csv` (CC BY-SA, CC BY, CC0, public domain) |
| Prescriptions for the eval | Synthetic, fictional patients | Made for this project |
| Fonts | Bricolage Grotesque, IBM Plex Mono (web via Google Fonts; bundled in `static/fonts/` for the schedule image, from github.com/google/fonts, with their `OFL-*.txt`) | SIL Open Font License 1.1 |

**Code license:** MIT ([`LICENSE`](LICENSE)); it covers the code only. Data keep their own licenses.
DDInter 2.0 is licensed for **non-commercial** use, so any commercial use of the interaction feature needs
a different source. The Wikimedia Commons authors and licenses for each evaluation photo are listed in
[`eval/SOURCES.csv`](eval/SOURCES.csv); the photos themselves are not in this repository.

## Run it

Hosted demo: https://mediclaro.onrender.com – runs on Render's free plan (see [`DEPLOY.md`](DEPLOY.md)). The free service sleeps after 15 minutes
without visits, so the first page load after a pause can take about a minute; after that it is fast.

Locally:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m scripts.load_data
.venv\Scripts\uvicorn app.main:app --reload
```

Put a free Gemini API key (https://aistudio.google.com/apikey) in `.env` as `GEMINI_API_KEY=...`
(gitignored). Tests: `.venv\Scripts\python -m pytest -q`.

## Privacy

MediClaro does not store photos. It uses the Gemini API **free tier**, where Google may use submitted
content to improve its products – so try it with fictional prescriptions and your own boxes, never real
patient data. All evaluation images are public or synthetic.

## Limitations

- Not a medical device. Alerts are information to take to a pharmacist, not advice.
- Interactions are only found for medicines with a Spanish→DDInter alias (87 today); others are listed
  as "sin clasificar", never as safe.
- Few openly licensed photos of Colombian packaging exist; the box eval uses foreign Commons photos plus
  synthetic boxes, so real-world CUM match rates are still unmeasured.
- The free tier allows ~20 requests/day on the larger Flash models; the app falls back to Flash Lite.
- The plain-language rewrite of FDA text depends on the free-tier quota; it has an 8 s timeout and the app
  shows the base alert when it fails or times out.
- Alarms: the calendar file is the reliable path (it rings with the phone locked; Google Calendar may apply
  its own default reminder instead of the file's alarm). The "Mis alarmas" screen only rings while it is
  open or installed and running; there is no server push (the free Render plan sleeps). The schedule for
  that screen is stored only in the phone's browser (localStorage).
- Without a box photo, "EN INVIMA" means a registered product with that ingredient and strength exists,
  not that the user's box is that product.

## How this was built (AI-assistance disclosure)

Code was written mostly by Google Gemini (via a builder agent that returns whole files, which are then
validated and applied inside the project folder). Claude planned the work, wrote the specs, reviewed
every diff, fixed review findings and ran the evaluation. A Sonnet worker agent did some routine tasks
(eval generators, synthetic boxes). The demo video ([`video/`](video/README.md)) was produced by Claude with
Playwright (recording the live site), edge-tts (voice-over) and ffmpeg (editing, captions). Design references:
AHRQ Pill Card / My Medicines List, the GOV.UK step-by-step pattern, and mobile medication apps (Apple Health
Medications, Medisafe) for the today-by-time screens (see `docs/DESIGN.md`, `docs/gemini-ui-v3.md`).

**Team:** Juan Castellanos (solo): product owner, direction, testing, submission. AI assistants: Gemini
(code), Claude (planning, review, evaluation, demo video). Built during the event (Dec 7-10, 2026);
pre-existing: only the open-source libraries and public datasets listed above.

Tests: 296 (`.venv\Scripts\python -m pytest -q`).
