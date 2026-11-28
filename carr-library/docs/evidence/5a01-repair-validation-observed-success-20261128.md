# Observed repaired source validation: 5a01

## Outcome

The exact frozen source `5a01ebb8933eb0b6795832d50071c2a603b9c155` completed its Windows focused validation successfully. All **37 required modules / 1,129 cases** passed, with **zero failures and zero skips**. The actual collection and execution Counters agree exactly across **650 qualified function keys / 43 owners**. The strict runtime gate and the before/after complete source-and-installed-payload binding steps also succeeded.

The selected scope consists of 35 changed test modules plus two unchanged dependencies: the five-case library-corpus benchmark module and the 83-case supplied-worker bridge. This is a source-regression result for the selected scope; the installed regression run, complete 12-workflow cohort and later V3-21 host additions require separate evidence.

## Exact identities

| Item | Observed identity |
|---|---|
| Source commit | `5a01ebb8933eb0b6795832d50071c2a603b9c155` |
| Source tree | `704ee43261e2133dfc33402de08cb8952b3df7a5` |
| Tracked leaf files | 2201 |
| Run / job / attempt | 46177403179 / 141079113039 / 1 |
| Job start / completion, UTC | 2026-11-28T20:42:03Z / 2026-11-28T20:55:07Z |
| Raw decoded log | 1319284 UTF-8 bytes; SHA256 `d228762fe7b22348ad35c7163f05a44716a1fbf5620eb3986cf27ad608c6c980` |
| Collection JSONL | 103175 UTF-8 bytes; SHA256 `fc06718102ac8ae0bde7a186b859cf57b3b2f214584b9fd9ca1ed0deb82812cd` |
| Collection plan | 63487 bytes; SHA256 `5a190c4e2273ffc4034661f6057da144aa16b7c549fa41630aa9ca0d1e67df49` |
| Nested qualified Counter | SHA256 `7161f86c3257353dfc374531cfa8a7bd5d11a726460101be1b9d2763fdb3d7b8` |
| Artifact | 15280508610; 516877 bytes; `sha256:da2efd538cf9d016fc5cb8627aa6956ee2454ce60927c71afc2b4384ca082dfc` |

## Actual runtime

Source step24 ran from **20:48:42 to 20:54:55 UTC**. Its 37 strict suite receipts report 1,129 passed cases, zero failures, zero skips and zero pytest exits. The aggregate is exactly `Required suites complete: 37; passed=37; failed=0`. Every CASE_START marker parses and its qualified Counter equals the actual collected map. The separate collection step ran from 20:43:45 to 20:43:55 and executed no test bodies.

| Required source module | Passed cases |
|---|---:|
| tests/assistant/test_topic_tools.py | 54 |
| tests/assistant/test_translation_structure.py | 21 |
| tests/assistant/test_typed_local_tools.py | 26 |
| tests/assistant/test_workflow_templates.py | 57 |
| tests/audio/test_audio_signal_measurements.py | 5 |
| tests/audio/test_capture_ownership.py | 24 |
| tests/audio/test_managed_playback_queue.py | 60 |
| tests/audio/test_media_conversion.py | 42 |
| tests/audio/test_native_process_compatibility.py | 20 |
| tests/audio/test_native_sapi.py | 53 |
| tests/audio/test_owned_audio_processes.py | 33 |
| tests/audio/test_playback.py | 42 |
| tests/audio/test_recording_controls.py | 17 |
| tests/audio/test_recording.py | 42 |
| tests/audio/test_windows_process.py | 46 |
| tests/conversion/test_calibre_process_ownership.py | 11 |
| tests/e2e/test_large_pdf_original.py | 6 |
| tests/e2e/test_search_pages_cli.py | 8 |
| tests/e2e/test_source_file.py | 25 |
| tests/e2e/test_streamed_source_import.py | 7 |
| tests/ingest/test_scan_pagination.py | 18 |
| tests/ingest/test_source_profile_compatibility.py | 27 |
| tests/operations/test_resources.py | 68 |
| tests/packaging/test_ci_check.py | 65 |
| tests/packaging/test_library_corpus_benchmark.py | 5 |
| tests/packaging/test_native_launcher.py | 19 |
| tests/search/test_search_pagination.py | 72 |
| tests/search/test_source_pagination.py | 20 |
| tests/spelling/test_component.py | 11 |
| tests/spelling/test_spellcheck.py | 38 |
| tests/storage/test_canonical_common_backup.py | 37 |
| tests/storage/test_recording_backup.py | 13 |
| tests/storage/test_scan_pages_backup.py | 6 |
| tests/test_transcription_job_binding.py | 21 |
| tests/transcription/test_supplied_worker_bridge.py | 83 |
| tests/ui/test_live_playback_controls.py | 8 |
| tests/ui/test_media_conversion.py | 19 |

The previously failing selected backup, spelling, native/process, live-controls and other repaired cases all pass on this source. In particular, Windows process46, CI65, owned audio33, native SAPI53 and Calibre11 pass alongside supplied ASR83 and benchmark5. These outcomes establish no retrospective cause for previously unobserved descendant/process behavior.

The resource module's 68 cases here use the exact 5a01 fixture. The later deterministic resource-clock fixture has its own actual 3e7a result; this proof does not transfer execution between the two blobs.

## Source, payload and archive boundaries

The complete 662-test-file plan matches the exact frozen tree. The collection row sequence equals all 37 required selectors, and every row has zero collection/process errors. The machine-readable proof retains every actual module/class/function multiplicity, all 37 runtime receipts, all 32 API steps and 51 selected immutable source/test bindings.

The before and after producers each print **2,201 tracked files / 498 installed package files**. Their actual receipt SHA256 values are `0252e6ccb4da0298340d9d2057ab6662cbe95d7f86dae5b7aa6403fa0e4fb12d` and `c548f139ae593c4196a924d24d2ac777fb294919048f72867a9d0450a537e127`. This observation reads those complete-producer summaries and their receipt digests; it does not claim independently inspected full archive maps.

The artifact upload SHA256 equals the completed API metadata. **No ZIP was downloaded or inspected.** The focused source result does not activate a new census or qualify the final application cohort, external models, acoustic quality, physical audio or manual accessibility.

The full structured record is [the machine-readable observation](5a01-repair-validation-observed-success-20261128.json).

## Independent verification recipe

1. Fetch completed job `141079113039` and run `46177403179` artifact metadata; compare exact source, attempt, all 32 steps, timestamps, raw UTF-8 bytes/SHA256 and artifact identity.
2. Reconstruct only the actual collection JSONL payload, verify its printed digest, and compare its 37 required rows with the pinned plan and all 662 current test blobs. Preserve collection-only status.
3. Parse CASE_START and strict suite receipts only within source step24. Require the exact 1,129-event qualified Counter, 37 PASS suites, zero failures/skips, the source/run/attempt-bound official step25 report, and the actual before/after binding summaries. Command echoes are not executed receipts.
