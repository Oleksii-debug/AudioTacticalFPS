# RES-03 — Chapter metadata and MP3 export contract

2026-12-01. Working base: 72e6a5c066e3ed791d8d97134aefd65510379d12. Assembled snapshot (#251): 3ef4cdf933a96303cfb1235af7dd74322a0dbebf. Source changes: fdb4a7ea7907834be5fdc5078a79020874554f18, b252b2923bf7754c27f3e6224530a2f4197398db, 23cbfc906eb421797ac724e9e0d6b20637fbaabc. Regression test Git blob: 5059e6ebcd45eeb17e34d110c76cbd141a46de5c.

## Observed failures and changes

- FFmetadata physical line continuation consumed chapter delimiters when a title ended with a backslash, including a doubled escaped backslash. A bare CR also joined words/lines. The display derivative now normalizes CRLF/CR to LF and appends a space to a terminal backslash. The typed plan and timeline retain exact original titles; there is no NUL insertion or modification of source text.
- Native FFmpeg 7.1.5 wrote malformed ID3v2.4 chapter frame sizes (big-endian instead of syncsafe sizes). A 24-chapter fixture with a long Ukrainian title lost a chapter on readback. The existing encoder adapter now selects ID3v2.3 only for MP3 with chapter metadata; no new encoder or binary production tag writer.
- The current muxer emits one flat CTOC whose child count is a byte. At 256/257/512 chapters the count wrapped to 0/1/0. Validate chaptered MP3 before rendering: at most 255 chapters per file, with M4B, WAV or separate parts explicitly offered. Large editable plans remain supported; no silent output-format substitution. M4B roundtrips passed at 256, 257 and 512 chapters.
- Completed-render metadata revision is separate from the PCM chunk cache keys. Ordinary unaffected non-MP3 exports keep their previous identity. Changed non-MP3 metadata uses revision 1, all chaptered MP3 exports revision 2. Existing files are retained. The metadata document and non-MP3 revision scan honor cancellation.

## Actual executed evidence

Local Linux, Python 3.13, FFmpeg/ffprobe 7.1.5. Synthetic PCM and typed product models, exact selected production/parser/FFmpeg functions, real filesystem and native encoder/probe processes. The isolated fixture substitutes process ownership for Linux and stops the admission test at the source guard; it does not run the entire application.

| Scenario family | Unique cases |
| --- | ---: |
| Native FFmetadata readback (20 titles, four placements, three rates) | 240 |
| Selective metadata revisions | 40 |
| Cancellation in a 24-chapter metadata scan/document | 10 |
| Direct three-chapter MP3 roundtrip | 8 |
| Adapter 24-chapter MP3 and saved-plan roundtrip | 2 |
| MP3 native ID3 and chapter geometry (10 titles, 2 counts, 7 rates) | 140 |
| Flat CTOC boundary | 6 |
| Larger M4B book | 3 |
| Render admission and editable-plan roundtrip | 16 |
| Encoded recipe revisions | 30 |
| Total | 495 |

Each of the base and assembled component fixtures: before 185 passed / 310 failed, after 495 passed / 0 failed. Baseline fixture adapts the previous inlined metadata writer and absence of the new recipe revision; tests asserting the selected ID3 recipe are expected to fail on the old adapter even where its output happened to be readable. Failures are test scenarios, not a count of independent bugs. 990 successful post-fix executions, 495 unique scenarios. The independent direct CLI ID3 probe confirms the actual native defect and wraparound.

The native 24-chapter MP3 outputs preserve all chapter names under the documented display normalization and chapter positions within 1 ms; WAV and metadata source hashes and saved typed plan remain unchanged. Decoded PCM length of a listening copy is not the authoritative WAV timeline (see #453). The change does not promise zero MP3 encoder padding or universal decoder behavior.

## Reproduction and integration

In a complete source checkout with test dependencies and local FFmpeg/ffprobe, run:

    python -m pytest -q tests/audio/test_res03_chapter_metadata.py

Actual local execution used a separately prepared component fixture because direct clone failed DNS. It ran the same test file in three disjoint selections, for each source variant and phase. Do not equate this evidence with full application pytest, native Windows acceptance, listening evaluation, professional voice cloning or NVDA speech. Those remain NOT_RUN here.

When composing into #251, preserve existing clip/subtitle revisions and all resource/cache fixes, including #575. Insert the chapter metadata revision beside the other completed-render revisions, not into the PCM chunk key. Integrate the MP3-only option into the current input-retaining encoder adapter (#426) without dropping the separate gain/export changes (#484, #501). Main and canonical carr-library were not modified. No paid API, final build or installation.
