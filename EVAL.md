# MediClaro Extraction Evaluation

Generated on **2026-12-08** · Models: `gemini-3.5-flash-lite`, `gemini-3.5-flash`

## 1. Pitch table — `gemini-3.5-flash-lite`

### `test` set

| Tier | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | n images |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: |
| good | 100% (19/19) | 100% (19/19) | 94% (15/16) | 1 | 100% (16/16) | 0 | 0% (0/1) | 7 |
| normal | 100% (9/9) | 100% (9/9) | — | 0 | — | 0 | — | 4 |
| blurred | 96% (23/24) | 96% (23/24) | 92% (12/13) | 1 | 100% (13/13) | 0 | 83% (5/6) | 9 |
| **Total** | **98% (51/52)** | **98% (51/52)** | **93% (27/29)** | **2** | **100% (29/29)** | **0** | **71% (5/7)** | **20** |

### `dev` set

| Tier | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | n images |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: |
| good | 100% (8/8) | 100% (8/8) | 100% (7/7) | 0 | 100% (7/7) | 0 | — | 4 |
| normal | 100% (2/2) | 100% (2/2) | — | 0 | — | 0 | — | 2 |
| blurred | 100% (9/9) | 100% (9/9) | 100% (7/7) | 0 | 100% (7/7) | 0 | — | 4 |
| **Total** | **100% (19/19)** | **100% (19/19)** | **100% (14/14)** | **0** | **100% (14/14)** | **0** | **—** | **10** |

## 2. Model comparison (`test` set)

| Model | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Schedule correct (rx lines) | Dangerous schedule errors | Flag recall | Mean latency | p90 latency | Requests | Failures | n images |
| --- | --- | --- | --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `gemini-3.5-flash-lite` | 98% (51/52) | 98% (51/52) | 93% (27/29) | 2 | 100% (29/29) | 0 | 71% (5/7) | 7.82s | 13.47s | 0 | 0 | 20 |
| `gemini-3.5-flash` | — | — | — | — | — | — | — | — | — | 0 | 0 | 0 |

_`gemini-3.5-flash`: no completed run (free-tier quota); the row makes no accuracy claim._

## 3. Per-kind breakdown — `gemini-3.5-flash-lite`

| Kind | Name acc | Strength acc | Frequency acc (rx) | Dose acc (rx) | Unsafe silent errors | Flag recall | Missed | Extra | Unusable det. | CUM match* | n images |
| --- | --- | --- | --- | --- | ---: | --- | ---: | ---: | --- | --- | ---: |
| `rx_printed` | 100% (14/14) | 100% (14/14) | 86% (12/14) | 100% (14/14) | 2 | 0% (0/2) | 0 | 0 | — | — | 4 |
| `rx_handwritten` | 100% (15/15) | 100% (15/15) | 100% (15/15) | 100% (15/15) | 0 | — | 0 | 0 | — | — | 5 |
| `box_clean` | 100% (9/9) | 100% (9/9) | — | — | 0 | 100% (3/3) | 0 | 0 | — | 0% (0/9) | 7 |
| `box_hard` | 93% (13/14) | 93% (13/14) | — | — | 0 | 100% (2/2) | 1 | 0 | — | 0% (0/13) | 4 |
| `unusable` | — | — | — | — | 0 | — | 0 | 0 | — | — | 0 |

\* _CUM match caveat: most evaluation box photos are foreign packaging from Wikimedia Commons and are not registered in Colombia's INVIMA CUM database._

## 4. Two failures (`test` set, `gemini-3.5-flash-lite`)

### Failure 1: `rx_print_01.jpg` (`rx_printed`, tier `good`, silent_wrong=1, flagged_wrong=0, unsafe=1)

![rx_print_01.jpg](eval/images/rx_print_01.jpg)

| field | truth | predicted | confidence |
| --- | --- | --- | --- |
| `rx[3].frequency` | 1 vez al día en la noche | 1 vez al día | high |

Schedule outcome (what the organizer would show):

| line | truth times | predicted times | flagged | outcome |
| --- | --- | --- | --- | --- |
| 1 losartán | 08:00 | 08:00 | no | `schedule_ok` |
| 2 metformina | 08:00, 20:00 | 08:00, 20:00 | no | `schedule_ok` |
| 3 Lipitor | 20:00 | 20:00 | no | `schedule_ok` |

### Failure 2: `rx_print_01_blur.jpg` (`rx_printed`, tier `blurred`, silent_wrong=1, flagged_wrong=0, unsafe=1)

![rx_print_01_blur.jpg](eval/images/rx_print_01_blur.jpg)

| field | truth | predicted | confidence |
| --- | --- | --- | --- |
| `rx[3].frequency` | 1 vez al día en la noche | 1 vez al día | high |

Schedule outcome (what the organizer would show):

| line | truth times | predicted times | flagged | outcome |
| --- | --- | --- | --- | --- |
| 1 losartán | 08:00 | 08:00 | no | `schedule_ok` |
| 2 metformina | 08:00, 20:00 | 08:00, 20:00 | no | `schedule_ok` |
| 3 Lipitor | 20:00 | 20:00 | no | `schedule_ok` |

## 5. Method notes

- **Dataset composition (70 images total):** sets: `dev`=28, `test`=42; tiers: `blurred`=35, `good`=24, `normal`=11; kinds: `box_clean`=24, `box_hard`=14, `rx_handwritten`=16, `rx_printed`=12, `unusable`=4.
- **Two levels of error:** the field level (name, strength, frequency, ...) scores what the model read. The schedule level scores what the user would see in the pill organizer after the app's checks: `repair_line`, frequency parsing (including qualifiers in the instructions field), and review flags (`review_items` or `needs_review_lines` on non-PRN lines). A truth line is `schedule_ok` when the predicted dose times, PRN status and name match; `schedule_flagged` when wrong but the user is asked to review it; `schedule_dangerous` when wrong and not flagged, or when the line is missing entirely (the medicine silently disappears). Extra predicted lines that schedule doses without a flag also count as dangerous.
- **Models:** the app calls `gemini-3.5-flash-lite` first, so its numbers describe what the demo does. A `gemini-3.8-flash` comparison on the 9 blurred test images was planned and dropped: on 2026-12-08 the free tier answered 503 (overloaded) on 6 of 7 reads (see `EVAL_blurred_test9.md`). Other model rows are partial runs and make no accuracy claim.
- **Prompt tuning vs. evaluation:** "training" means prompt tuning on the `dev` split only; Gemini is not fine-tuned. The `test` split is held out for reporting.
- **Prescriptions:** synthetic Colombian-style fórmulas generated with fictional patient names and cases.
- **Medicine box photos:** sourced from Wikimedia Commons under open licenses (see `eval/SOURCES.csv`). Most boxes are foreign packaging not registered at INVIMA, so CUM match rate reflects foreign-vs-Colombian registry overlap rather than extraction quality alone.
- **Accent-insensitive scoring:** several synthetic handwriting fonts omit Spanish accents, so `norm_text` strips diacritics before comparison.
- **Privacy:** only public Wikimedia Commons photos and synthetic fictional prescriptions are sent to the Gemini free-tier API.
- **Run metadata:** date `2026-12-08`; models evaluated: `gemini-3.5-flash-lite`, `gemini-3.5-flash`.
