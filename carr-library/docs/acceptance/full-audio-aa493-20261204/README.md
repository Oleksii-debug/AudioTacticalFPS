# Full audio run 47413931307: original failure evidence

This checkpoint preserves the actual failed run for product `c129687442a6b8a66c39ea6dbd03af1ddd0949f4`, using carrier `aa49339ef8113bab62ce2de001f78c3b69ada8b4` and attempt 1. The complete collection contained 25,483 cases. All eight partitions finished: 24,878 passed, 10 failed, and 595 were skipped. No test was retried or relabeled.

The ten failures consist of seven extracted final-review closures that lacked the new captured `model_selection` binding, two request-construction spies that did not accept the existing `audio_selection` keyword, and one local-deadline fixture that still expected refusal after 301 seconds. Their original node IDs, complete tracebacks, session records and pytest summaries are in `index.json` and the unmodified logs. These observations do not claim that a corrected fixture has executed.

The collector and partition 4 succeeded. The other seven partitions failed. The final union job rejected missing acceptance records from the failed partitions; it did not produce an accepted union qualification. The overall run remains FAILURE.

## Retained material

- `logs/` contains all ten complete original job logs, 19,864,131 bytes in total. Every stored log was re-read and checked against its original byte length and SHA-256.
- `originals/` contains all 29 complete inline base64 record paths, representing 21 unique Git blobs. Each was decoded without normalization and checked against the original announced length and SHA-256, then re-read from Git.
- `metadata/` contains the original REST run, attempt-job and artifact responses. All ten artifact identities remain explicit in the index. Artifact ZIP contents were not downloaded for this checkpoint.
- `index.json` records the original collection authority, full per-part retention declarations, actual sessions and counts, exact failed IDs and traces, and the absence of a successful final union.

The separate c129 producer continues unchanged as a historical run. Root has superseded it with a pending test-only correction; this evidence does not make c129 eligible for a new native consumer or publication. No production source, test assertion, selection, timeout, artifact or running ref was changed by this archival work.
