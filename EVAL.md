# MediClaro Extraction Evaluation

Generated on **2026-12-08** · Models: `gemini-3.5-flash-lite`, `gemini-3.5-flash`

## 1. Pitch table — `gemini-3.5-flash-lite`

### `test` set

| Tier | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Flag recall | n images |
| --- | --- | --- | --- | --- | --- | ---: |
| good | 100% (19/19) | 100% (19/19) | 94% (15/16) | 1 | 0% (0/1) | 7 |
| normal | 100% (9/9) | 100% (9/9) | — | 0 | — | 4 |
| blurred | 96% (23/24) | 96% (23/24) | 92% (12/13) | 1 | 83% (5/6) | 9 |
| **Total** | **98% (51/52)** | **98% (51/52)** | **93% (27/29)** | **2** | **71% (5/7)** | **20** |

### `dev` set

| Tier | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Flag recall | n images |
| --- | --- | --- | --- | --- | --- | ---: |
| good | 100% (8/8) | 100% (8/8) | 100% (7/7) | 0 | — | 4 |
| normal | 100% (2/2) | 100% (2/2) | — | 0 | — | 2 |
| blurred | 100% (9/9) | 100% (9/9) | 100% (7/7) | 0 | — | 4 |
| **Total** | **100% (19/19)** | **100% (19/19)** | **100% (14/14)** | **0** | **—** | **10** |

## 2. Model comparison (`test` set)

| Model | Name acc | Strength acc | Frequency acc (rx) | Unsafe silent errors | Flag recall | Mean latency | p90 latency | Requests | Failures | n images |
| --- | --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `gemini-3.5-flash-lite` | 98% (51/52) | 98% (51/52) | 93% (27/29) | 2 | 71% (5/7) | 7.82s | 13.47s | 0 | 0 | 20 |
| `gemini-3.5-flash` | — | — | — | 0 | — | — | — | 0 | 0 | 0 |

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

### Failure 2: `rx_print_01_blur.jpg` (`rx_printed`, tier `blurred`, silent_wrong=1, flagged_wrong=0, unsafe=1)

![rx_print_01_blur.jpg](eval/images/rx_print_01_blur.jpg)

| field | truth | predicted | confidence |
| --- | --- | --- | --- |
| `rx[3].frequency` | 1 vez al día en la noche | 1 vez al día | high |

## 5. Method notes

- **Dataset composition (70 images total):** sets: `dev`=28, `test`=42; tiers: `blurred`=35, `good`=24, `normal`=11; kinds: `box_clean`=24, `box_hard`=14, `rx_handwritten`=16, `rx_printed`=12, `unusable`=4.
- **Prompt tuning vs. evaluation:** "training" means prompt tuning on the `dev` split only; Gemini is not fine-tuned. The `test` split is held out for reporting.
- **Prescriptions:** synthetic Colombian-style fórmulas generated with fictional patient names and cases.
- **Medicine box photos:** sourced from Wikimedia Commons under open licenses (see `eval/SOURCES.csv`). Most boxes are foreign packaging not registered at INVIMA, so CUM match rate reflects foreign-vs-Colombian registry overlap rather than extraction quality alone.
- **Accent-insensitive scoring:** several synthetic handwriting fonts omit Spanish accents, so `norm_text` strips diacritics before comparison.
- **Privacy:** only public Wikimedia Commons photos and synthetic fictional prescriptions are sent to the Gemini free-tier API.
- **Run metadata:** date `2026-12-08`; models evaluated: `gemini-3.5-flash-lite`, `gemini-3.5-flash`.
