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
