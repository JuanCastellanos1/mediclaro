# MediClaro Extraction Evaluation

Generated on **2026-12-08** · Models: `gemini-3.8-flash`, `gemini-3.5-flash-lite`

## 1. Pitch table — `gemini-3.8-flash`

### `test` set

| Tier | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | n images |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: |
| good | — | — | — | 0 | — | 0 | — | 0 |
| normal | — | — | — | 0 | — | 0 | — | 0 |
| blurred | 100% (6/6) | 100% (6/6) | — | 0 | — | 0 | — | 7 |
| **Total** | **100% (6/6)** | **100% (6/6)** | **—** | **0** | **—** | **0** | **—** | **7** |

### `dev` set

| Tier | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | n images |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: |
| good | — | — | — | 0 | — | 0 | — | 0 |
| normal | — | — | — | 0 | — | 0 | — | 0 |
| blurred | — | — | — | 0 | — | 0 | — | 0 |

## 2. Model comparison (`test` set)

| Model | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | Mean latency | p90 latency | Requests | Failures | n images |
| --- | --- | --- | --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `gemini-3.8-flash` | 100% (6/6) | 100% (6/6) | — | 0 | — | 0 | — | 50.29s | 285.67s | 12 | 6 | 7 |
| `gemini-3.5-flash-lite` | 96% (23/24) | 96% (23/24) | 92% (12/13) | 1 | 100% (13/13) | 0 | 83% (5/6) | 8.91s | 23.56s | 0 | 0 | 9 |

## 3. Per-kind breakdown — `gemini-3.8-flash`

| Kind | Name acc | Strength acc | Frequency acc (rx) | Dose acc (rx) | Unsafe silent errors | Flag recall | Missed | Extra | Unusable det. | CUM match* | n images |
| --- | --- | --- | --- | --- | ---: | --- | ---: | ---: | --- | --- | ---: |
| `rx_printed` | — | — | — | — | 0 | — | 0 | 0 | — | — | 2 |
| `rx_handwritten` | — | — | — | — | 0 | — | 0 | 0 | — | — | 0 |
| `box_clean` | — | — | — | — | 0 | — | 0 | 0 | — | — | 3 |
| `box_hard` | 100% (6/6) | 100% (6/6) | — | — | 0 | — | 0 | 0 | — | 0% (0/6) | 2 |
| `unusable` | — | — | — | — | 0 | — | 0 | 0 | — | — | 0 |

\* _CUM match caveat: most evaluation box photos are foreign packaging from Wikimedia Commons and are not registered in Colombia's INVIMA CUM database._

## 4. Two failures (`test` set, `gemini-3.8-flash`)

### Failure 1: `box_08_blur.jpg` (`box_hard`, tier `blurred`, silent_wrong=0, flagged_wrong=0, unsafe=0)

![box_08_blur.jpg](eval/images/box_08_blur.jpg)

| field | truth | predicted | confidence |
| --- | --- | --- | --- |
| `box[0].active_ingredient` | Atorvastatin | Atorvastatin | high |
| `box[0].strength` | 40 mg | 40 mg | high |
| `box[0].form` | Film-Coated Tablets | Film-Coated Tablets | high |
| `box[0].units_per_box` | 28 Calendar Pack | 28 | high |
| `box[0].lab` | TEVA | TEVA | medium |
| `box[1].active_ingredient` | Atorvastatin | Atorvastatin | high |
| `box[1].strength` | 20 mg | 20 mg | high |
| `box[1].form` | Film-coated Tablets | Film-coated Tablets | high |
| `box[1].units_per_box` | 28 Calendar Pack | 28 | high |
| `box[1].lab` | NORTHSTAR | NORTHSTAR | high |
| `box[2].active_ingredient` | Atorvastatin | Atorvastatin | high |
| `box[2].strength` | 10 mg | 10 mg | high |
| `box[2].form` | Film-coated Tablets | Film-coated Tablets | high |
| `box[2].units_per_box` | 28 Calendar Pack | 28 | high |
| `box[2].lab` | NORTHSTAR | NORTHSTAR | high |
| `box[3].active_ingredient` | Atorvastatin | Atorvastatin | high |
| `box[3].strength` | 20 mg | 20 mg | high |
| `box[3].form` | Film-coated Tablets | Film-coated Tablets | high |
| `box[3].units_per_box` | 28 | 28 | high |
| `box[3].lab` | RANBAXY | RANBAXY | high |
| `box[4].active_ingredient` | Atorvastatin | atorvastatin | medium |
| `box[4].strength` | 40 mg | 40 mg | high |
| `box[4].form` | film-coated tablets | film-coated tablets | high |
| `box[5].active_ingredient` | Atorvastatin | Atorvastatin | high |
| `box[5].strength` | 20 mg | 20 mg | high |
| `box[5].form` | Film-Coated Tablets | Film-Coated Tablets | high |
| `box[5].units_per_box` | 28 Calendar Pack | 28 | high |
| `box[5].lab` | TEVA | TEVA | medium |

## 5. Method notes

- **Dataset composition (9 images total):** sets: `test`=9; tiers: `blurred`=9; kinds: `box_clean`=3, `box_hard`=2, `rx_handwritten`=2, `rx_printed`=2.
- **Two levels of error:** the field level (name, strength, frequency, ...) scores what the model read. The schedule level scores what the user would see in the pill organizer after the app's checks: `repair_line`, frequency parsing (including qualifiers in the instructions field), and review flags (`review_items` or `needs_review_lines` on non-PRN lines). A truth line is `schedule_ok` when the predicted dose times, PRN status and name match; `schedule_flagged` when wrong but the user is asked to review it; `schedule_dangerous` when wrong and not flagged, or when the line is missing entirely (the medicine silently disappears). Extra predicted lines that schedule doses without a flag also count as dangerous.
- **Prompt tuning vs. evaluation:** "training" means prompt tuning on the `dev` split only; Gemini is not fine-tuned. The `test` split is held out for reporting.
- **Prescriptions:** synthetic Colombian-style fórmulas generated with fictional patient names and cases.
- **Medicine box photos:** sourced from Wikimedia Commons under open licenses (see `eval/SOURCES.csv`). Most boxes are foreign packaging not registered at INVIMA, so CUM match rate reflects foreign-vs-Colombian registry overlap rather than extraction quality alone.
- **Accent-insensitive scoring:** several synthetic handwriting fonts omit Spanish accents, so `norm_text` strips diacritics before comparison.
- **Privacy:** only public Wikimedia Commons photos and synthetic fictional prescriptions are sent to the Gemini free-tier API.
- **Run metadata:** date `2026-12-08`; models evaluated: `gemini-3.8-flash`, `gemini-3.5-flash-lite`.
