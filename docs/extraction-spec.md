# Extraction spec

## 1. Data contract: ExtractionResult

Pydantic v2, `app/schemas.py`; all fields required, `null` for missing.

- **FieldValue** = `{value: str | null, confidence: "high" | "medium" | "low", unreadable: bool}`. high = clearly legible; medium = legible but ambiguous; low = guessed from partial strokes. `unreadable=true` means `value` is null.
- **PrescriptionLine:** `line_no` int (order on paper, from 1); `name_as_written` (exact spelling incl. brand); `active_ingredient` (only if printed/written on page, else null); `strength` ("50 mg", "500 mg/5 mL"); `form` (tableta, cápsula, jarabe, inyección); `dose` ("1 tableta"); `frequency` (verbatim: "cada 8 horas", "1-0-1"); `duration` ("30 días", "permanente"); `instructions` ("en ayunas", "con comidas"). All FieldValue except `line_no`.
- **BoxReading:** `image_index` int (0-based); `brand_name`, `active_ingredient`, `strength`, `form`, `units_per_box`, `registro_sanitario` ("INVIMA 2019M-0012345"), `lab` — all FieldValue.
- **ExtractionResult:** `prescription_image_index` int | null; `prescription_lines` list; `boxes` list; `unusable_images` list of `{image_index, reason}`.

## 2. Extraction call

System prompt (use verbatim):

```
You transcribe Colombian medical prescriptions (fórmulas médicas) and medicine boxes for a medication-schedule app. A pharmacist-reviewed pipeline and the patient will check your output, so accuracy of what is WRITTEN matters more than completeness.
Rules:
- Copy text exactly as written. Do not correct spelling or translate.
- Never infer a dose, strength or frequency that is not visible. If a field is partly illegible, set unreadable=true and value=null. A blank is safe; a guess is dangerous.
- active_ingredient on a prescription line: only if it is printed or written. Do not add a generic name from your own knowledge.
- confidence: high only when every character is clear.
- Keep each medicine as its own line; never merge two lines.
- One image may be the prescription; the others are boxes or blister packs. If an image is neither, list it in unusable_images.
Return only the structured result.
```

User message: all images as base64 image blocks, then the text "Imagen 0..N".

API (checked against the Anthropic Python SDK docs on 2026-12-08):
- Model `claude-opus-5-5`; `output_config={"effort": "high"}`. Thinking cannot be disabled on Opus 5.5; do not send `thinking` disabled, `temperature` or `top_p`.
- Structured output: `client.beta.messages.parse(..., output_format=ExtractionResult)` → `response.parsed_output`.
- Server-side fallbacks: `betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"` (beta endpoint, hence `client.beta.messages`).
- `max_tokens=16000`. Client: `anthropic.Anthropic()` (reads ANTHROPIC_API_KEY or an `ant auth login` profile; load `.env` with python-dotenv if present).
- Check `stop_reason` before reading output. If `"refusal"`: user sees "No pudimos leer esta imagen, intente de nuevo" and the code logs `response.stop_details.category`.

## 3. Explanation call (call 2)

System prompt (verbatim):

```
You explain medicine interaction records to a Colombian patient or caregiver in plain Spanish (6th-grade reading level, usted form). You receive ONLY interaction records from the DDInter database. For each record write: que_pasa: 1-2 sentences on what can happen, from the record's description only. que_hacer: one sentence that always sends them to their pharmacist or doctor. Never add an interaction that is not in the input. Never say a combination is safe. Never suggest stopping, changing or adjusting a medicine.
```

Output: list of `{pair_id, que_pasa, que_hacer}`. Post-check in code: every `pair_id` must be in the input set and every input pair appears exactly once; otherwise fall back to raw DDInter text.

## 4. Matching rules (code, no AI)

1. Normalize: lowercase, strip accents, remove "mg", punctuation, salt words (clorhidrato, sódico, potásico, maleato, besilato).
2. Box → CUM: exact `registro_sanitario` match first; else rapidfuzz `token_set_ratio` on brand + ingredient ≥ 88 and same strength.
3. Prescription line → box: same normalized active ingredient (from box or CUM); flag STRENGTH_MISMATCH if strengths differ.
4. Flags: NOT_VERIFIED (no CUM match), MISSING_BOX, EXTRA_BOX, STRENGTH_MISMATCH, NEEDS_REVIEW (any low/unreadable field).
5. Ingredient → DDInter: English INN via `data/aliases.csv` (Spanish → English, top 50 chronic medicines), then DDInter drug name; ATC code as tiebreaker.

## 5. Frequency parser (code, no AI)

Must pass all 15. Default wake 06:00; times shift with wake time; anything else → NEEDS_REVIEW, never a guess.

| Input | Times |
|---|---|
| cada 8 horas | 06:00, 14:00, 22:00 |
| c/8h | same |
| cada 12 horas | 08:00, 20:00 |
| c/12h | same |
| cada 24 horas | 08:00 |
| una vez al día | 08:00 |
| 1 vez al día en la noche | 20:00 |
| dos veces al día | 08:00, 20:00 |
| tres veces al día | 07:00, 13:00, 19:00 |
| 1-0-1 | 08:00, 20:00 |
| 1-1-1 | 07:00, 13:00, 19:00 |
| 0-0-1 | 20:00 |
| en ayunas | 06:00 (tag ayunas) |
| antes de dormir | 21:00 |
| cada 6 horas | 06:00, 12:00, 18:00, 00:00 |

## 6. Interaction test cases (must all alert)

| Pair | Expected | Real DDInter level |
|---|---|---|
| warfarina + ibuprofeno | Major | _pending_ |
| enalapril + espironolactona | Major or Moderate | _pending_ |
| sertralina + tramadol | Major | _pending_ |
| simvastatina + claritromicina | Major | _pending_ |
| metformina + losartán | none or Minor (negative control) | _pending_ |

Confirm against downloaded DDInter rows and record the real levels.
