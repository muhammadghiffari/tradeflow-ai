---
license: apache-2.0
base_model: allenai/olmOCR-2-7B-1025
library_name: peft
language: [en]
tags: [document-extraction, bill-of-lading, packing-list, invoice, qlora]
---

> Draft. Not uploaded. The owner decides (steps in `docs/HUMAN.md`).

# olm-ocr-cipl-v2

A LoRA adapter for `allenai/olmOCR-2-7B-1025`. It reads one page of a **typed** bill of lading, packing list or commercial invoice and answers with one JSON object. It replaces `olm-ocr-cipl-v1`, which was worse than the base model and should not be used.

## Results
Fields right, exact match after normalising, no credit for a part of a value. All documents are fictional.

| Set | Documents | Base model | v2 |
|---|---|---|---|
| `dev`, typed, made by a program | 60 | 567/660 (85.9%) | **642/660 (97.3%)** |
| `dev`, documents with every field right | 60 | 12 | 44 |
| `dev`, values made up for an empty field | 60 | 21 | 1 |
| `smoke`, typed, from another program | 6 | 60/66 | 61/66 |
| Handwritten forms | 5 | 44/55 | 43/55 |

The first four rows can be calculated again from the saved answers: `eval/results/2026-12-25-2945713-saved.json`. The raw answers of the handwritten test were not kept in the repository; those numbers are from `finetune/HASIL-V2.md`.

## Limits
- **It does not help with handwriting.** Use the base model, and let a person check every value.
- No real document was tested. A final test on at least 20 documents labelled by hand is still open.
- `dev` comes from the same program as the training data, with other layouts, label words and company names. 24 of its 60 documents were also used to choose the checkpoint, so its score can be a little too good.
- `smoke` has 6 documents. One field more is not evidence of an improvement.
- 8 of the 18 mistakes on `dev` are another number taken as the B/L, invoice or NIB number (Booking No., PO No.). The base model makes the same 8.
- Of the 6 fields that v2 got wrong and the base model right on `dev`, 5 are misread and 1 is empty.
- Never use an answer without a check. TradeFlow checks every value with plain code and shows doubtful ones to a person.

## Training
- Method: QLoRA, 4-bit NF4, rank 16, alpha 32, dropout 0.05, learning rate 1e-4, 1.5 epochs, 75 steps, accumulation 8, one T4 GPU
- Data: 400 fictional documents from `finetune/make_data.py`, seed 7. No real carrier document and no handwriting
- Loss on 24 `dev` documents: 0.1210 before, 0.00768 at step 50 (this checkpoint), 0.0077 at step 75
- The run stopped after step 65 and went on from checkpoint 60

## Use
Picture first, longest edge 1288 pixels, then the exact prompt of `finetune/schema.py`. Another prompt or size was not tested.
