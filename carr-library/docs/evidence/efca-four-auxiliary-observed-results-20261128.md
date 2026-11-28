# efca: four auxiliary workflows — actual observed results

## Result and immutable scope

All four workflows in this report **completed with failure** on source `efcaeaa77535c9227f04185cf15d175661598fca`, tree `a58d732c7170eadb9ad3d665763a78fd67a64048`, attempt 1. The baseline has **2,176 tracked files**. Passing individual native steps are recorded separately from the failed workflow verdicts.

The accompanying [JSON evidence](efca-four-auxiliary-observed-results-20261128.json) contains complete API step records, exact case Counters where the raw log permits reconstruction, all observed failure identities, native receipts and source bindings, artifact metadata, and the limits of this review.

| Workflow / actual run | Actual result | Later work |
| --- | --- | --- |
| [Audio 46156904693](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46156904693) | 2,892 passed, 52 failed, 7 explicit skips; all 2,951 cases completed | Installed library self-test skipped |
| [Encrypted snapshots 46156904649](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46156904649) | 317 passed, 34 failed; 351 cases reported | Installed 174-case selection and native encrypted transfer skipped |
| [Bibliography 46156904562](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46156904562) | 28 suites: 24 passed, 4 failed; 1,061 passed cases, 5 failed, 0 skipped | Strict workflow failed after its native citation step passed |
| [Native launcher 46156904664](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46156904664) | First module: 16 passed, 1 failed, 2 errors | Second 29-case module, MSVC build and 9-check native launcher probe not run |

## Audio: complete execution and exact failure partition

The audio job ran from **15:07:30 to 15:46:31 UTC**. Source step 10 ran from **15:08:50 to 15:46:27**; pytest reported **2,255.07 seconds (37m35s)**. It finished before the unchanged 40-minute whole-job limit. This is an ordinary test failure, not a timeout.

All **2,951 numbered starts and ends** are contiguous and paired with the actual outcomes. Their full function Counter matches the corrected current collection: **129 modules, 133 class-qualified owners and 1,541 function identities**. The normalized qualified Counter SHA-256 is `e8a26dbc5ce93dd8420a9eedf9830998ff17d6998d44d252d556c431b22ea367`. The longest recorded case span was 80.594 seconds; no 90-second watchdog diagnostic fired. The watchdog is diagnostic-only, and this entrypoint uses one serial pytest call.

The 52 failures are partitioned without assigning unobserved causes:

| Group | Cases | Observed boundary |
| --- | ---: | --- |
| Shared `file_identity` failure | 24 | 21 direct exceptions and 3 assertions that surface the same message |
| Earlier f7a61 fixture corrections | 12 | Media encode alias 1, recording error messages 3, recording stage owner alias 8 |
| Additional native process/playback observations | 11 | Empty process/handle observations, three fake wait-event mismatches, and five descendant-liveness assertions; independent source diagnosis is separate |
| Other current-contract failures | 5 | Topic tool set, reviewed-translation message, external derivative source refusal, denied optional template root, denied optional queue root |

The full 52 traces are retained in JSON. A source-only correction is not represented as a passing rerun.

All **four required Windows cases** actually passed, including actual installed SAPI and retained process-family cancellation boundaries. All three required **1/3/10-hour PCM assembly** cases also passed. Those hours describe generated file duration, not real-time listening.

The seven skips are explicit: two POSIX-only cancellation cases; two unavailable FluidSynth/TimGM6mb fixtures; one non-Windows platform case; one unavailable Windows playback device; and one POSIX ffplay case. Their four modules are absent from both exact strict main selector sets. No selector or gate adjustment is made by this evidence.

## Actual audio native scope

The separate SAPI/Studio smoke reported **16 checks**, two usable and distinct voices, and **11.133 seconds** of measured stereo output. The playback-device probe reported **UNAVAILABLE** because Windows exposed no output device. Physical listening, NVDA and Ukrainian/Slovak voice-quality acceptance remain unperformed.

The three strict r7 native receipts passed with exact raw-label Counters:

| Native family | Checks | Source binding |
| --- | ---: | --- |
| Effects | 151 | Exact oracle fields, installed module set and current probe |
| Clips | 26 | Exact oracle fields, installed module set and current probe |
| Publication metadata | 11 | Exact oracle fields, installed module set and current probe |

Fresh immutable source reads match **12 unique reported installed module hashes and all three probe hashes**. All 27 associated receipt predicates passed. The SAPI smoke itself emits no per-module hash map; its scope is reported separately. One captured human caption contains a replacement character, whose encoding stage was not established.

## Bibliography, snapshots and launcher

Bibliography executed every selected suite. Both the ordinary and class-qualified **1,066-event Counters** match the current collection. All five failures directly report the shared `pending_backup.file_identity` error. Its earlier native citation step produced **108 exact PASS labels**, with five reported installed module hashes freshly matched to current source. Native file pickers, manual NVDA, manual keyboard qualification and installer acceptance were not performed.

Snapshots reported a complete 351-case aggregate. Its failure partition is **29 direct shared errors**, **one injected operation-release OSError whose trace first contains the shared error**, and **four deliberately redacted CLI/UI publication errors**. The hidden causes of those four are not established by the log. This direct pytest invocation emitted no CASE_START stream, and no artifact XML was read; a full 351-function Counter reconstruction is therefore not claimed. The operation-release case does not demonstrate a committed publication before its failure.

Launcher executed all 19 tests in its first module. Two fixtures tried to read an unpublished `ResearchLibrary.exe`; the third mismatch expected a bundled-Python message but received the current incomplete source-identity refusal. The remaining 29 tests and native launcher were not executed. This workflow declares no artifact uploader and the artifact API returned zero artifacts.

## Raw logs and artifact identities

| Workflow | Decoded UTF-8 bytes | SHA-256 |
| --- | ---: | --- |
| Audio | 1,904,454 | `fdc628c8e12aba7030f85df3c7a6a33262a01049ed9586e9578facd4c50cb57b` |
| Snapshots | 186,366 | `73c5dc7c7cd2ba884e5c7d490797b428511147391c47aab95d1d0f8e43af4957` |
| Bibliography | 546,533 | `0abcf45d87450e20e8bdd8ed541219bb4b17eb8828c35f4d10fbd2938a643d82` |
| Launcher | 30,029 | `5768e9c09f9ccf253ac70e6a8a7941d42736809c3f63e8da7555dcbb46e59dd4` |

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Audio 15270296257 | 75,320 | `f0340fb07aa7d5f99162e7ea86e0e5d9d923ca490167c9991b011e11096fc311` |
| Snapshots 15269386543 | 16,558 | `92fbfebb6514aa4dd85649fe8bd02892af675f9a3e24725a885c2c2218178c14` |
| Bibliography 15268463511 | 28,008 | `2a9ddd0429ca45f52b75c0737b366cf7be43990b3546b655fc9d437786d96f67` |

API metadata and uploader IDs, sizes and digests agree. Artifact ZIP bytes were **not downloaded or inspected**.

The [separate keyboard proof](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/cdfe367436e9fb06f863c1253fc3b44ac8ff0334/carr-library/docs/evidence/efca-keyboard-observed-results-20261128.json) records that job's actual success. It does not change any failed verdict above. These records make no release, installer, full-main, or later-source qualification claim.
