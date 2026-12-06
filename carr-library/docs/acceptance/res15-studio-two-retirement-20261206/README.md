# Closed retirement of two obsolete Studio runs

This package preserves one completed operational action and its original evidence. It does not claim product acceptance, current-source PASS, NVDA acceptance or manual listening.

The single activation was **2026-12-06 00:00:54 UTC**, on `ops/retire-obsolete-studio-two-20261205-9e5c`, at [a9b81c3df74d1bc5e7d6d096007c4e437d6e6b7f](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/a9b81c3df74d1bc5e7d6d096007c4e437d6e6b7f). Its sole source parent is `f9217cfcffeeb334183ad1d571b83bb01010f947` and its tree is `597d90d5f500b1fd54235cf1cc24560bf1f28965`.

Authorization and closure: [claim 7447973655](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7447973655), [completion 7448040134](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7448040134).

## Exact scope and terminal outcomes

Only the two specified old Studio groups were retired:

- Run **47573438411**, source `dcccfa5d116e2b3253043dcae5488ddfbdb308f5`, native job **145841278252**, group `carr-audio-dcccfa5d116e2b3253043dcae5488ddfbdb308f5`: **CANCELLED**, native-job completion **2026-12-06 00:01:02 UTC**. The original reader sibling **145841279331** remains **SKIPPED**.
- Run **47573267220**, source `a8fe5cc495925b52521b2b2e8ae4ebbd31cc78ab`, native job **145840740894**, group `carr-audio-a8fe5cc495925b52521b2b2e8ae4ebbd31cc78ab`: **CANCELLED**, native-job completion **2026-12-06 00:01:02 UTC**. The original reader sibling **145840742584** remains **SKIPPED**. Its run-level updated_at is separately **00:01:03 UTC**.

Helper **47585454549** (dccc, job **145879323376**) and helper **47585454514** (a8, job **145879325418**) each completed **SKIPPED**, first run and attempt, no assigned runner, zero steps. Their API job timestamps say started_at **00:01:03** and completed_at **00:01:02**; these internally inconsistent metadata fields are preserved, with no duration inferred.

The protected replacement was **47583231009**, source f9217cfc, group `carr-audio-pr-2227`, recorded pending. The recorded final-source ref remained f9217cfc and owner ref remained `c36269a6d02db726fda0b03150ab6b9961c232fd`. These are historical observations from this operation, not claims about subsequent coordinator elections. Shared-group run **47573504537** was excluded from this operation.

## Controls, reused proof and non-atomic boundary

The two actual controls at a9b81c3 are copied under `materialized-originals/controls/`:

- `.github/workflows/res15-retire-studio-dccc-9e5c.yml`, Git blob `9ad4afb8b5496e29ac60f53bada19bfde62abe95`.
- `.github/workflows/res15-retire-studio-a8-9e5c.yml`, Git blob `88fd59971ca539140dc7bb325146b8c01049e065`.

Both contain the accepted 19-line template: `permissions: {}`, a literal operation-branch push trigger, an always-skipped sole job, and six conditions for the old workflow-level concurrency group. They require the exact repository, push event, exact ref, new-branch zero before value, first attempt and first run; other events use unique inactive groups. The helper jobs did not execute on a runner.

The original preparation status in `proposal.json` is retained unchanged. The recorded independent review accepted the exact two controls and their inherited-trigger exclusion. It does not authorize another activation.

The prior full namespace evidence is durable at [Studio3 evidence commit 621ff0be9075d28d6bc92c350dfb5650263c8056](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/621ff0be9075d28d6bc92c350dfb5650263c8056/carr-library/docs/acceptance/res15-studio-three-retirement-20261205). This archive copies its exact 384-identity report and original 95-file hash manifest, plus the exact historical b7 protection proposal and shared inherited-trigger receipt. Their provenance and hashes are in `materialized-originals/index.json`. The prior archive SHA-256 is `0355df7b8e982e19fb84dd07e6b9f567f54c27f89fb905aabf362fadb0439102`; its remaining original proof members are retained there without re-fetching the namespace.

The copied report's SHA-256 is `6fe6908322d4eb1554da12367ade68d7da312c81e197139e678ff70fa218b469`, with its original **23:47:52 UTC** cutoff. The separate Studio2 review in `operation-summary.json` records examination of all scopes, including excluded prefixes and guarded fallbacks: the two new target groups were singletons, with no foreign/current/job-scope members or ambiguity. Neither target belonged to the b7 keeper/operator/72-target sets. Fresh exact-head snapshots had **16/16** rows; ancestry was **26/28 ahead and zero behind**. The fresh tail through **23:59:35** had 11 complete terminal rows; the immediate tail through **00:00:34** was empty. These bounded snapshots are not an atomic global inventory.

The copied b7 proposal and root68 receipt retain their original scope, dates and branches. They are not relabeled as fresh Studio2 source observations. No additional namespace audit was performed for this archival publication.

The boundary between observations and activation is preserved:

- Initially both native jobs were at step 10.
- The immediate API batch began after the recorded **00:00:34 UTC** clock reading; its dccc job snapshot showed step 12 in progress, while a8 remained at step 10.
- dccc then completed step 12 successfully at **00:00:41**, before the **00:00:54** activation. Its step 13, numeric-loopback translation, was cancelled at **00:00:58**. This is normal progress between snapshot and activation; step 12 was not interrupted.
- a8's step 10 was cancelled at **00:00:58**.
- Artifact upload succeeded for both, and both native jobs completed cancelled at **00:01:02**.

The exact original response bodies preserve all completed, cancelled and skipped steps. No completed phase is relabeled failed or incomplete.

## Original ZIPs and one finite log review

Both original ZIPs are retained unchanged, with the original member and CRC manifest. Neither was downloaded again or reconstructed:

- Artifact **15960311445**, `original-artifacts/studio-dccc-original.zip`: **92,535 bytes**, **31 members**, SHA-256 `497ab1b7f728d9cc9c3838cad1e9f900aa5e8008f97a6dee1037ea706bdf6594`.
- Artifact **15960440791**, `original-artifacts/studio-a8-original.zip`: **73,258 bytes**, **15 members**, SHA-256 `9351c144b7538f6f2c79d73a68f4154955a497fb4cee2eb8bda6b640cbafaa9d`.

One independent, read-only review of the existing **46 members** found no recorded test FAIL, FAILED, ERROR, XPASS, traceback or actionable pre-cancel runtime failure. No tests were executed. Existing current-source planning-handler corrections remain outside this archive's scope.

For **dccc / run 47573438411 / artifact 15960311445**:

- `strict-recording-controls.txt` completes **81 modules**, sum **2,207 passed, 0 failed, 0 skipped**, with the final footer. SHA-256: `92f669a2ef9f719ad968c32a20e26cc83a3f6e9b15399282bd0347da9f8b3f64`.
- `receipt-installed.txt` completes `tests/assistant/test_backup_receipt.py`, **30 passed**. SHA-256: `05cbaad45b3bad7736dbd29a6efee4f8e0266a68291109f9391b32c442f9931a`.
- The native MP3 log completes **3 modules / 784 passed**. SHA-256: `130ea1276b893be45a40f54a7866bd8fbb87a523e490faaefdcf988a3ef6ad94`.
- `local-translation-http.txt` is **71 bytes**, containing only the RUN line for `tests/loopback/test_translation_local_adapter.py`. It has no case result or PASS/FAIL footer: **UNKNOWN**. SHA-256: `95fb1859cf921a0e35e56e6eb6e8820bfcfa5e10dcb9b9c8883e01951f63a452`.

For **a8 / run 47573267220 / artifact 15960440791**:

- `strict-recording-controls.txt` has **65 completed module receipts**, sum **2,008 passed, 0 failed, 0 skipped**. The last completed module is `tests/audio/test_managed_playback_queue.py` with 56 passed. The log ends with RUN `tests/storage/test_legacy_playlist_backup.py`, with no result for that module or final completion footer. SHA-256: `fa5ae6727815f838a153757e472de9df67edf9a3ab0be9aad0ae92f94635b456`.
- The native MP3 log completes **3 modules / 784 passed**. SHA-256: `5e01c88fb72e3847f4c5457627f6347a542048cab10b486f675e66d50cb0a9cc`.

These counts are sums of recorded module receipts, not an asserted unique-case total for the whole workflow. Both overall runs remain cancelled. Interrupted or unreported phases are not marked PASS or FAIL. KeyboardInterrupt text appears within passed test identifiers or duration entries, not an actual interrupt traceback.

Both `native-playback.txt` files report **UNAVAILABLE**, because the Windows runner has no audio output; SHA-256 `3270d446e1ca4d0c3faff5799a764a5980b105d01cb1c99120a9007a7485999d`. Manual listening and human NVDA acceptance remain **NOT_RUN**. Old-source phase results do not establish current product acceptance.

## Archive and verification

`original-operation.zip.base64` is standard Base64 with one trailing LF. It decodes to **58 members / 5,277,263 uncompressed bytes**: all **7 original files**, **44 exact UTF-8 response-body materializations**, **2 exact controls**, **4 reused proof copies**, and **1 provenance index**. The original transport remains intact, and no newline or formatting was added to the materialized response strings.

- Decoded ZIP: **728,281 bytes**, SHA-256 `96b50dd18ae17d8137c1b0c7b2c52853ed6d1f9dab9deb596af9ac4d7bf10af0`.
- Encoded file: **971,045 bytes**, SHA-256 `ed02be073ef920deaddfe1e6f3780f36c5cf41be3c9c4a1cb1a5c777e8ae4cf0`.
- `archive-manifest.json` records every member's size and SHA-256.

To decode and verify:

```python
from pathlib import Path
import base64, hashlib

encoded = Path("original-operation.zip.base64").read_bytes()
assert hashlib.sha256(encoded).hexdigest() == "ed02be073ef920deaddfe1e6f3780f36c5cf41be3c9c4a1cb1a5c777e8ae4cf0"
archive = base64.b64decode(encoded)
assert hashlib.sha256(archive).hexdigest() == "96b50dd18ae17d8137c1b0c7b2c52853ed6d1f9dab9deb596af9ac4d7bf10af0"
Path("original-operation.zip").write_bytes(archive)
```

The evidence commit has sole parent a9b81c3 and adds only three files in this acceptance directory on `evidence/res15-studio-two-retirement-9e5c-20261206`. It does not move the operation, source, owner or consumer refs, alter controls, add targets, rerun tests or activate a workflow. This two-target operation is closed.

