# Gemini task cards

Each card = one Gemini run. Give Gemini PLAN.md, DESIGN.md, extraction-spec.md and the card. Claude reviews the diff, runs the "Done when" check, then moves on.

- **G1 Skeleton:** FastAPI app `app/main.py`, `app/schemas.py` (spec section 1), `templates/`, `static/`, `tests/`, `.gitignore` (.env, data/*.db, eval images), `requirements.txt` (fastapi, uvicorn, google-genai, pydantic, rapidfuzz, ics, python-multipart, pytest, httpx). Done when: `uvicorn app.main:app` serves "/" and pytest runs.
- **G2 Data loader:** `scripts/load_data.py` downloads INVIMA CUM (datos.gov.co dataset i7cb-raxc, Socrata CSV export, paginate with $limit/$offset) and OTC list (xzwx-qpja) into SQLite `data/mediclaro.db`; imports DDInter CSVs from `data/ddinter/`. Prints row counts and column names. Done when: counts printed; a query for "losartan" returns CUM rows.
- **G3 First extraction:** `app/extract.py` implementing spec section 2; `scripts/try_extract.py` takes image paths and prints the JSON. Done when: one real or synthetic prescription returns a valid ExtractionResult.
- **G4 Matching + reconciliation:** `app/match.py` per spec section 4, with unit tests using fixture rows. Done when: tests for each flag pass.
- **G5 Schedule + .ics:** `app/schedule.py` per spec section 5 + ics export. Done when: the 15 frequency tests pass.
- **G6 End-to-end page v0:** upload, extract, match, schedule rendered as plain HTML. Done when: one full run in the browser on a phone-sized window.
- **G7 Revisar screen:** confirmation table per DESIGN.md; inline edit; Continuar disabled until no NEEDS_REVIEW remains. Done when: Claude review of screenshots against the DESIGN.md AVOID list passes.
- **G8 Interactions + explanation:** `app/interactions.py` (pairwise DDInter lookup) + call 2 + post-check (spec sections 3 and 6). Done when: section 6 cases pass and a test proves an invented pair is rejected.
- **G9 Visual pass:** Pastillero grid, Alertas cards, Inicio, Leyendo, stamp animation, fonts, glyph+ring identities. Done when: Lighthouse accessibility 95+ and Claude's design review passes.
- **G10 Eval harness:** `eval/eval.py` runs all images in `eval/images/`, compares to `eval/truth/*.json`, writes EVAL.md with metrics (drug name accuracy printed/handwritten, strength+frequency exact match, unsafe silent errors, flag recall, box-to-CUM match, interaction recall, hallucinated interactions, schedule tests, cost and latency) for Gemini 3.8 Flash and Gemini 3.5 Flash-Lite (free tier; respect rate limits). Done when: EVAL.md is generated on the test set.

## Eval set from online photos (juan, 2026-12-08) — moved ahead of G7

- **E1 Synthetic prescriptions:** `eval/make_prescriptions.py` renders ≥12 Colombian-style fórmulas with fictional patients from a seeded list of cases (printed: Arial/Courier from C:/Windows/Fonts; handwritten: the 4 OFL/Apache fonts in `eval/fonts/`), and writes each image's ground truth JSON (docs/ground-truth-format.md + `tier`) straight from the generator input. Done when: images + truth files exist and a sample looks right to Claude.
- **E2 Degraded tier:** `eval/degrade.py` makes "blurred" copies of every original (Gaussian blur, motion blur, rotation 10–25°, low light/contrast, JPEG q=20, partial crop; deterministic per file), reusing the original's truth with `tier: "blurred"`. Done when: one degraded copy per original, truth copied.
- **E3 Split:** `eval/split.json` assigns ~1/3 of originals (and their degraded copies) to `dev` and ~2/3 to `test`, stratified by kind. Only `dev` is used for prompt tuning ("training" = prompt tuning; Gemini is not fine-tuned).
- **G10 Eval harness** (supersedes the card above): `eval/eval.py --set dev|test --model ID`, throttled for free tier, responses cached in `eval/cache/` (key = model + image sha256 + prompt/schema hash) so reruns cost nothing. Metrics per tier and set: drug name accuracy, strength accuracy, frequency accuracy (prescriptions), box→CUM match rate, flag recall (wrong fields that were flagged low/unreadable or NEEDS_REVIEW), unsafe silent errors (wrong + high confidence + not unreadable; target 0), unusable-image detection, mean latency, requests used. Writes EVAL.md with the pitch table (rows good/normal/blurred; columns name acc, strength acc, unsafe silent errors, flag recall) for the primary model vs gemini-3.5-flash-lite, plus 2 failure examples.

Sources: box photos from Wikimedia Commons only (PD/CC0/CC BY/CC BY-SA), listed in `eval/SOURCES.csv`. Only public images and fictional data are sent to the free-tier API.
