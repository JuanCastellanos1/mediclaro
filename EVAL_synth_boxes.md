# MediClaro Extraction Evaluation

Generated on **2026-12-08** · Models: `gemini-3.5-flash-lite`

## 1. Pitch table — `gemini-3.5-flash-lite`

### `test` set

| Tier | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | n images |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: |
| good | 100% (8/8) | 100% (8/8) | — | 0 | — | 0 | — | 8 |
| normal | — | — | — | 0 | — | 0 | — | 0 |
| blurred | 100% (8/8) | 100% (8/8) | — | 0 | — | 0 | 0% (0/1) | 8 |
| **Total** | **100% (16/16)** | **100% (16/16)** | **—** | **0** | **—** | **0** | **0% (0/1)** | **16** |

### `dev` set

| Tier | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | n images |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: |
| good | — | — | — | 0 | — | 0 | — | 0 |
| normal | — | — | — | 0 | — | 0 | — | 0 |
| blurred | — | — | — | 0 | — | 0 | — | 0 |

## 2. Model comparison (`test` set)

| Model | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | Mean latency | p90 latency | Requests | Failures | n images |
| --- | --- | --- | --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `gemini-3.5-flash-lite` | 100% (16/16) | 100% (16/16) | — | 0 | — | 0 | 0% (0/1) | 4.85s | 8.83s | 0 | 0 | 16 |

## 3. Per-kind breakdown — `gemini-3.5-flash-lite`

| Kind | Name acc | Strength acc | Frequency acc (rx) | Dose acc (rx) | Unsafe silent errors | Flag recall | Missed | Extra | Unusable det. | CUM match* | n images |
| --- | --- | --- | --- | --- | ---: | --- | ---: | ---: | --- | --- | ---: |
| `rx_printed` | — | — | — | — | 0 | — | 0 | 0 | — | — | 0 |
| `rx_handwritten` | — | — | — | — | 0 | — | 0 | 0 | — | — | 0 |
| `box_clean` | 100% (16/16) | 100% (16/16) | — | — | 0 | 0% (0/1) | 0 | 0 | — | 100% (16/16) | 16 |
| `box_hard` | — | — | — | — | 0 | — | 0 | 0 | — | — | 0 |
| `unusable` | — | — | — | — | 0 | — | 0 | 0 | — | — | 0 |

\* _CUM match caveat: most evaluation box photos are foreign packaging from Wikimedia Commons and are not registered in Colombia's INVIMA CUM database._

## 4. Two failures (`test` set, `gemini-3.5-flash-lite`)

### Failure 1: `syn_box_01_blur.jpg` (`box_clean`, tier `blurred`, silent_wrong=1, flagged_wrong=0, unsafe=0)

![syn_box_01_blur.jpg](eval/images/syn_box_01_blur.jpg)

| field | truth | predicted | confidence |
| --- | --- | --- | --- |
| `box[0].registro_sanitario` | INVIMA 2009M-012779-R1 | 2008M-012779-R1 | medium |

### Failure 2: `syn_box_01.jpg` (`box_clean`, tier `good`, silent_wrong=0, flagged_wrong=0, unsafe=0)

![syn_box_01.jpg](eval/images/syn_box_01.jpg)

| field | truth | predicted | confidence |
| --- | --- | --- | --- |
| `box[0].brand_name` | SATOREN ® H | SATOREN ® H | high |
| `box[0].active_ingredient` | Losartan Potasico | Losartan Potasico | high |
| `box[0].strength` | 50 mg | 50 mg | high |
| `box[0].form` | tabletas | tabletas | high |
| `box[0].units_per_box` | 15 tabletas | Caja x 15 tabletas | high |
| `box[0].registro_sanitario` | INVIMA 2009M-012779-R1 | 2009M-012779-R1 | high |
| `box[0].lab` | LABORATORIOS BUSSIÉ S.A. | LABORATORIOS BUSSIÉ S.A. | high |

## 5. Method notes

- **Dataset composition (16 images total):** sets: `test`=16; tiers: `blurred`=8, `good`=8; kinds: `box_clean`=16.
- **Two levels of error:** the field level (name, strength, frequency, ...) scores what the model read. The schedule level scores what the user would see in the pill organizer after the app's checks: `repair_line`, frequency parsing (including qualifiers in the instructions field), and review flags (`review_items` or `needs_review_lines` on non-PRN lines). A truth line is `schedule_ok` when the predicted dose times, PRN status and name match; `schedule_flagged` when wrong but the user is asked to review it; `schedule_dangerous` when wrong and not flagged, or when the line is missing entirely (the medicine silently disappears). Extra predicted lines that schedule doses without a flag also count as dangerous.
- **Prompt tuning vs. evaluation:** "training" means prompt tuning on the `dev` split only; Gemini is not fine-tuned. The `test` split is held out for reporting.
- **Prescriptions:** synthetic Colombian-style fórmulas generated with fictional patient names and cases.
- **Synthetic boxes:** 16 image(s) in this dataset are synthetic renders of real INVIMA CUM rows (Colombian-style box fronts drawn from public registry data, not photographs; `eval/make_boxes.py`). Reading them measures text extraction on Colombian packaging, and every box is in the registry by construction, so the CUM match rate on them is an upper bound, not field accuracy.
- **Medicine box photos:** sourced from Wikimedia Commons under open licenses (see `eval/SOURCES.csv`). Most boxes are foreign packaging not registered at INVIMA, so CUM match rate reflects foreign-vs-Colombian registry overlap rather than extraction quality alone.
- **Accent-insensitive scoring:** several synthetic handwriting fonts omit Spanish accents, so `norm_text` strips diacritics before comparison.
- **Privacy:** only public Wikimedia Commons photos and synthetic fictional prescriptions are sent to the Gemini free-tier API.
- **Run metadata:** date `2026-12-08`; models evaluated: `gemini-3.5-flash-lite`.
