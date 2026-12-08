# Ground-truth format

One JSON per image in `eval/truth/`, same name as the image. Same shape as ExtractionResult but each field is the correct string (or null), plus:
- `kind`: rx_printed, rx_handwritten, box_clean, box_hard
- `difficulty`: normal, hard
- `expected_cum_expediente`
- `notes`

Names: rx_print_01..10, rx_hand_01..10 (09 and 10 hard), box_01..05 clean, box_06..10 hard. Fictional patient names only.

Unsafe silent error = wrong value AND confidence high AND unreadable false.
