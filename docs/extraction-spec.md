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

API (switched 2026-12-08 at juan's request: Gemini API FREE tier, no paid keys; checked against the google-genai docs):
- SDK `google-genai`; `client = genai.Client()` reads `GEMINI_API_KEY` (load `mediclaro/.env` with python-dotenv; .env is gitignored).
- Model: free-tier multimodal Flash, default `gemini-3.5-flash` then `gemini-3.8-flash`, `gemini-3.7-flash` (3.8/3.7 were 503 all night on 2026-12-08); originally planned `gemini-3.8-flash` (confirm with `client.models.list()`; overridable via env `MEDICLARO_MODEL`). Comparison row in the eval: the current Gemini 3.5 Flash-Lite ID. Never Gemini 4 Carbon/Argon or 3.1 Pro Preview (paid, limit 0 on free tier).
- **Update 2026-12-08 (after the eval):** demo order is now `gemini-3.5-flash-lite` → `gemini-3.6-flash` → `gemini-3.8-flash` → `gemini-3.1-flash-lite` (see `app/extract.py`); EVAL numbers are for Flash Lite.
- Call: `client.models.generate_content(model=..., contents=[types.Part.from_bytes(data=..., mime_type=...) for each image] + ["Imagen 0..N"], config=types.GenerateContentConfig(system_instruction=<prompt above>, response_mime_type="application/json", response_schema=ExtractionResult))`. Validate with `ExtractionResult.model_validate_json(response.text)` (do not trust `response.parsed` blindly).
- Errors: `google.genai.errors.APIError` (`e.code`). On 429/503 retry with exponential backoff (2, 4, 8, 16 s, max 4 tries); free tier is roughly 10 RPM. If the primary model still fails with 503, try the fallback chain `gemini-3.7-flash`, then `gemini-3.5-flash` (all free tier; verified in `models.list()` on 2026-12-08, when 3.8 Flash returned 503 high demand). Record which model answered.
- If the response is blocked (no text, or `candidates[0].finish_reason` is SAFETY/RECITATION/PROHIBITED_CONTENT, or `prompt_feedback.block_reason` set) or fails validation: user sees "No pudimos leer esta imagen, intente de nuevo" and the code logs the reason.
- Privacy: free-tier inputs may be used by Google to improve products. Use only synthetic prescriptions and juan's own pill-box photos; never real patient data. Images are never stored by MediClaro.

## 3. Explanation call (call 2)

Same client/model as section 2 (`system_instruction` + `response_schema` = list of the output objects).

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

**Pre-parse field repair (code, before the parser; found in the G3 live run on 2026-12-08):** the model sometimes puts a morning-noon-night pattern in `dose` (e.g. dose "1-0-1", frequency null). If `frequency.value` is null and `dose.value` matches `^\s*\d+(\s*-\s*\d+){2,3}\s*$`, parse the dose as the frequency, set dose to "1 unidad por toma" and mark the line NEEDS_REVIEW so the user confirms it. If `instructions` repeats the whole line, the parser still uses only `frequency`. "si hay dolor" / "si es necesario" / "PRN" anywhere in frequency or instructions → not scheduled at fixed times; show it as "Solo si lo necesita" with its maximum (e.g. "máximo cada 8 horas") and NEEDS_REVIEW.

## 5b. Source data as found (2026-12-08)

**INVIMA CUM** (`https://www.datos.gov.co/resource/i7cb-raxc.json` / `.csv`, Socrata): 156,281 rows. One row per active ingredient per CUM presentation (a combo product has several rows with the same `expediente` + `consecutivocum`). Columns: expediente, producto, titular, registrosanitario, fechaexpedicion, fechavencimiento, estadoregistro, expedientecum, consecutivocum, cantidadcum, descripcioncomercial, estadocum, fechaactivo, fechainactivo, muestramedica, unidad, atc, descripcionatc, viaadministracion, concentracion, principioactivo, unidadmedida, cantidad, unidadreferencia, formafarmaceutica, nombrerol, tiporol, modalidad, ium. Note the CUM includes inactive presentations (`estadocum` = Inactivo); keep them but prefer Activo when matching. Strength = `cantidad` + `unidadmedida`; `principioactivo` is upper case and may carry the salt ("TRIMEBUTINA MALEATO"); `atc` gives the bridge to DDInter. Optional columns are absent from a JSON row when empty, so use the CSV export or `$select` to get a stable header.

**OTC list** (`xzwx-qpja`): 997 rows, columns principioactivo, formafarmaceutica.

**DDInter 2.0** bulk files: `https://ddinter2.scbdd.com/static/media/download/ddinter_downloads_code_<L>.csv` for L in A B C D G H J L M N P R S V (the download page only links 8 of them, but all 14 return 200). Columns: `DDInterID_A, Drug_A, DDInterID_B, Drug_B, Level`. Levels: Major, Moderate, Minor, Unknown. The same pair appears in several letter files: dedupe on the unordered ID pair. Drug names are English INN ("Warfarin", "Ibuprofen"). License CC BY-NC-SA 4.0: credit DDInter on the Alertas screen.

**Gap and decision (2026-12-08):** the bulk CSVs have NO description or management text, only the level. Fetching per-pair descriptions from the DDInter website was attempted and is not allowed in this build (automated access to the site's internal endpoints was blocked), so **G8 does not use an AI explanation call.** Alerts are deterministic: for each pair found in the `ddinter` table, show the level as GRAVE (Major) / MODERADA (Moderate) / LEVE (Minor) with fixed, reviewed Spanish text per level, the two medicine names as the user sees them, the source "DDInter 2.0 (CC BY-NC-SA 4.0)", and always "Pregúntele a su farmacéutico o médico antes de cambiar algo." Unknown level → listed as "sin clasificar" without an alert card. Section 3 (call 2) is kept on file in case a licensed description source is added later; it must never run without source descriptions.

**Update (juan's card answer, 2026-12-08): "Severity + openFDA label text".** The deterministic alert above stays as the base and the fallback. Enrichment, per alerted pair: query the openFDA drug label API (`https://api.fda.gov/drug/label.json`, public, no key, only the generic drug name is sent) for drug A by `openfda.generic_name`; take `drug_interactions` (fallback `warnings`, `precautions`); keep only sentences naming drug B or an alias/class of it (code keyword match); cache in SQLite. Then ONE Gemini call per run (counts toward the rotating quota) with those quoted English sentences per pair_id → per pair `{pair_id, que_pasa (1-2 plain Spanish sentences, usted, only from the quote), que_hacer (always: ask pharmacist/doctor)}`, section 3 rules apply. Post-check: pair_ids exactly match the input; reject any output naming a drug outside its pair; on any failure show the base alert. UI: "Según la etiqueta oficial (FDA, EE. UU.)", link to the DailyMed label (set_id) and a "ver texto original" toggle with the English quote. Build after G7.

## 6. Interaction test cases (must all alert)

| Pair | Expected | Real DDInter level |
|---|---|---|
| warfarina + ibuprofeno | Major | Major |
| enalapril + espironolactona | Major or Moderate | Major |
| sertralina + tramadol | Major | Major |
| simvastatina + claritromicina | Major | Major |
| metformina + losartán | none or Minor (negative control) | Unknown (row exists, level not graded): show no alert card for Unknown, list it only as "sin clasificar" |

Real levels checked 2026-12-08 against the loaded DB (234,981 deduplicated pairs, 1,971 drugs; levels Moderate 143,748 / Unknown 42,415 / Major 39,082 / Minor 9,736). DDInter IDs are ordered as strings (id_a < id_b) in the `ddinter` table: lookups must order the pair the same way.

**openFDA probe (2026-12-08, one request, generic name only):** `search=openfda.generic_name:"warfarin"&limit=1` → 78 labels; fields include `drug_interactions`, `drug_interactions_table`, `warnings_and_cautions` (newer PLR labels use this, not `warnings`/`precautions`), `set_id`, `openfda.generic_name` (upper case, with salt: "WARFARIN SODIUM"). Interaction text is often flattened tables ("Table 3: Drugs that Can Increase the Risk of Bleeding … NSAIDs …"), so sentence splitting must cap quote length (≤ 400 chars, cut around the match) and match drug B by name AND by class keywords (e.g. ibuprofen → "NSAID", "nonsteroidal anti-inflammatory"). DailyMed link: `https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid=<set_id>`.
