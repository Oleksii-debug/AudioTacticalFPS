# RES-10 — independent native OCR language order and Slovak glyph qualification, 2026-12-04

Status: **DONE (diagnostic execution); quality FAIL; NOT_RUN (product integration, Windows and human review).**
Base product revision: `33704bd6aa6913c41ca0d1536f3fb1a1b75ceccc`. No application or model installation, private input, OCR replacement, or automatic text correction occurred.

## Reproduction

Linux, Python with Pillow, Tesseract 5.5.0 and combine_tessdata, local traineddata at /usr/share/tesseract-ocr/5/tessdata, DejaVu Sans/Serif and Liberation Sans/Serif fonts. Script paths assume this exact Linux environment; the first script also accepts explicit font and tessdata paths.

```bash
cd carr-library/scripts/qualification/res10
python language_order_probe.py --tessdata /usr/share/tesseract-ocr/5/tessdata --output /tmp/res10-order.json
python slovak_glyph_probe.py
```

Both executed locally with exit 0. First probe: 252 native recognitions in 16.246 seconds, same input hashes for all six language orders, 36 single-language controls and 216 mixed-document cases. Second: 161 installed traineddata files (160 extracted LSTM alphabets, one auxiliary without LSTM), 180 native recognitions in 11.225 seconds. The tests use synthetic text only, four fonts, clean, blurred and low-resolution inputs; no text repair. CER is Unicode NFC/whitespace-normalized character edit distance, not human reading quality.

## Language order

| Order | Runs | Exact text | CER |
|---|---:|---:|---:|
| ukr | 12 | 0 | 6.176% |
| eng | 12 | 12 | 0% |
| slk | 12 | 0 | 1.460% |
| ukr+eng+slk | 36 | 0 | 5.071% |
| ukr+slk+eng | 36 | 0 | 3.591% |
| eng+ukr+slk | 36 | 0 | 5.126% |
| eng+slk+ukr | 36 | 0 | 4.688% |
| slk+ukr+eng | 36 | 0 | 3.783% |
| slk+eng+ukr | 36 | 0 | 3.783% |

Every mixed order missed all 96 expected Ґ/ґ occurrences; the best order here is not a universal language preset recommendation. The single Slovak model missed all 12 occurrences of ĺ. The focused Slovak probe verified that none of the 160 extracted local LSTM symbol sets contains Ĺ, ĺ, Ŕ or ŕ as an NFC-normalized symbol. The local Slovak model and its combinations with Czech and Latin each missed all 240 target occurrences (84 lowercase ĺ, 36 uppercase Ĺ, 84 lowercase ŕ, 36 uppercase Ŕ) with zero false positive target occurrences. This is a new confirmed quality limitation, not a document publication or source-coordinate failure. No universal claim about other releases or external models follows.

## Exact receipts

- Language-order script Git blob: `4b5efff2288c0586694fbda5c96ed20c96b4a95b`, JSON SHA-256 `658bdb7c34be902d43152883752ece78a06abecca72b922c63b5f62f6fe37612`.
- Slovak script Git blob: `ab7a8a007a08226a9bdf19a0f001dda8508c463e`, JSON SHA-256 `c5d2b8184433baacb4ca7f8f41b1e9026feb1ef7baa677b97dd203da44100c5b`.
- Local tested ukr SHA-256 `d59e53e2bded32f4445f124b4b00240fcac7e8044c003ab822ccb94f0b3db59b`; eng `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2`; slk `fbcc400a9c74c6a13d922fcb1211b655d1b165387b675ed75cd2dbd756b974a5`. Installed identities only; exact upstream origin/redistribution of these local bytes is not established by this receipt.
- Full raw outputs and model inventory delivered separately to owner as JSON; no private files in these receipts.
