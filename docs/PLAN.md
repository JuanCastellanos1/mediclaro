# MediClaro — PLAN

Spanish-first mobile web app. Photo of Colombian prescription (fórmula médica) + pill boxes, then Gemini vision (free tier) extracts JSON, code matches INVIMA CUM + reconciles, user confirms flagged fields, code builds schedule + .ics, DDInter interaction lookup, Gemini explains only DDInter rows.

Stack: Python 3.12, FastAPI, google-genai SDK (Gemini Flash free tier, `response_schema` structured output; no paid keys), SQLite, rapidfuzz, HTMX/plain JS (no build step), `ics`, pytest.

Footer everywhere: "Información, no consejo médico." No chat box. Images are never stored.

Full plan: https://claude.ai/artifact/G5SfwuY2kNe7TqLA4Uso2c

Docs:
- `docs/gemini-tasks.md` — task cards G1–G10 (one Gemini run each; Claude reviews).
- `docs/extraction-spec.md` — data contract, prompts, matching, schedule, interaction tests.
- `docs/DESIGN.md` — visual system and screens.
- `docs/ground-truth-format.md` — eval set format.

Free tier: Google may use inputs to improve products, so only synthetic prescriptions and juan's own box photos.

Rules: Gemini writes the code, Claude plans and reviews. No push/deploy without juan's OK. Never commit API keys or real patient data.
