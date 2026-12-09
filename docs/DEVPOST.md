# Devpost write-up

**Name:** MediClaro
**Tagline:** One photo of a Colombian prescription and your pill boxes → a schedule you verified, a printable
pill card, and interaction alerts in plain Spanish or English.

**Links:** GitHub https://github.com/JuanCastellanos1/mediclaro · Live demo: https://mediclaro.onrender.com (English: https://mediclaro.onrender.com/?lang=en; "Try an example" runs a fictional prescription; free plan: the first visit after 15 idle minutes takes about a minute) ·
Video: https://youtu.be/Oj3wIHdDALU

**Team:** Juan Castellanos (solo): product owner, direction, testing, submission. AI assistants: Gemini (code),
Claude (planning, review, evaluation, demo video).

**Built during the event (Dec 7-10, 2026).** Pre-existing: only the open-source libraries and public datasets
listed below.

## Inspiration
In Colombia, patients leave the EPS pharmacy with a handwritten or printed *fórmula médica* and boxes whose
brand names rarely match it ("Losartán 50 mg" on paper, "LIFEBACK 25 mg" in the bag). Older patients and
caregivers work out on their own which box is which, how many times a day, and at what time. Mistakes there
are silent: a wrong strength, a dose that drops out of the routine, two medicines that should not be taken
together without asking.

## What it does
Four steps on a phone, in Spanish or English:
1. **Fotos** – the fórmula; box photos are optional. Without a box, every medicine is still looked up in
   INVIMA by ingredient(s) and strength; a box adds the brand check.
2. **Revisar** – every field the AI was unsure of, or that disagrees with the box or with INVIMA's registry, is
   marked; nothing safety-relevant is scheduled until the user confirms it.
3. **Horario** – a pill organizer (mañana / mediodía / tarde / noche) with the next dose, a downloadable
   pill-card image (phone lock screen or A4 for the fridge) and **alarms for every dose**: a calendar file
   with one daily-repeating alarm per dose time (rings with the phone locked) and a "Mis alarmas" screen,
   installable on the home screen, with "Ya la tomé" / "Posponer 10 min".
4. **Alertas** – interaction alerts (GRAVE / MODERADA / LEVE) with the official FDA label text behind each one,
   rewritten in plain Spanish (or English).

## How we built it
- **AI where it is needed, code everywhere else.** Gemini (free tier, structured output) reads the photos into
  JSON with a confidence per field. Matching to INVIMA's CUM registry, prescription-vs-box reconciliation,
  frequency parsing, interaction severity (DDInter 2.0) and the schedule image are deterministic, tested code.
- A second, optional Gemini call rewrites FDA label quotes in plain Spanish or English (8 s timeout). Its output is post-checked: it may
  only name the user's medicines, may not call a combination safe, and may not say to stop or change a medicine;
  any failure falls back to the plain alert.
- FastAPI + Jinja2 (server-rendered, works without JavaScript), SQLite, Pillow, rapidfuzz, 296 pytest tests.
- Free-tier engineering: per-model quota tracking, model fallback, per-visitor rate limits on the public demo.
- Design: AHRQ's public-domain Pill Card for the schedule image; GOV.UK's step-by-step pattern for the flow;
  mobile medication apps (Apple Health Medications, Medisafe) for the today-by-time-of-day screens.
- **AI assistance:** most code was written by Google Gemini through a builder agent that returns whole files;
  Claude planned, wrote specs, reviewed every diff, fixed review findings and ran the evaluation. The demo
  video was produced by Claude with Playwright (screen recording of the live site), edge-tts (voice-over) and
  ffmpeg (editing, captions).

## Evaluation
Held-out test split, 20 images (7 good, 4 normal, 9 blurred), Gemini 3.5 Flash Lite – the model the app calls
first:

| Name | Strength | Frequency | Schedule correct (what the user sees) | Dangerous schedule errors | Mean latency |
| --- | --- | --- | --- | --- | --- |
| 98% | 98% | 93% | 100% (29/29) | 0 | 7.8 s |

Plus 16 synthetic Colombian boxes rendered from real INVIMA rows (reported separately): names and strengths
100%, registry match 16/16 (an upper bound by construction). Full report and two failure cases in `EVAL.md`.

## Challenges
- **Field accuracy is not safety.** The model once moved "en la noche" into the instructions field: a wrong
  field read with high confidence. We added a schedule-level metric (what the organizer would show) and made
  the scheduler read time qualifiers from the instructions too. The image that exposed it was a test image,
  and we say so.
- **Free-tier limits.** The larger Flash models returned "overloaded" on most reads during evaluation, so the
  app uses Flash Lite first and reports numbers for that model only.
- Few openly licensed photos of Colombian packaging exist, so we generated labelled synthetic boxes from the
  public registry instead of using photos we had no right to.

- **A real scan exposed a hang.** When Gemini skipped the active ingredient, the name fallback matched ~200
  registry products and checked each with its own query: Confirm took over two minutes on Render. One grouped
  query plus an index brought it to about 3 s, and the same fix restored the lost box pairing and the SEVERE
  alert (regression tests included).

## Accomplishments
Zero dangerous schedule errors on the held-out set; an alert feature that never invents an interaction; a
printable pill card a pharmacist can check at a glance.

## What we learned
Put the model at the one step only a model can do, and measure what the user actually sees, not only what the
model read.

## What's next
Pharmacist review mode, more Spanish→DDInter aliases (87 today), a real-photo Colombian box set collected with
consent, voice read-out of the schedule, and server push for the in-app alarms (today they ring while the
screen is open or installed; the calendar alarms are the locked-phone path).

## Built with
python, fastapi, jinja2, sqlite, gemini-api, pillow, rapidfuzz, openfda, ddinter, invima-cum, render

## Data and licenses
INVIMA CUM (datos.gov.co, CC BY-SA 4.0) · DDInter 2.0 (CC BY-NC-SA 4.0, non-commercial) · openFDA drug labels ·
Wikimedia Commons photos for the evaluation (per-file licenses in `eval/SOURCES.csv`) · code MIT.

_Información, no consejo médico._
