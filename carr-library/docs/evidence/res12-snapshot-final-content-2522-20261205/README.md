# RES-12 audio snapshot final content verification — #2522

Source candidate: `e7e490a145d6aa199e3db7ff7f15bea5c03c861e`; root tree `1e1fc8172f73ec4a8cbd8bdacceaf16b559f354f`.
Baseline: `41287d861d2d4c62085d4d04096d5d8a7d818eef`; root tree `0a806f1d4e50f4eb8e3b696c41e5012473fd82a4`.
Exactly four source/test postimages are recorded in candidate-postimages.json and independently read back through the GitHub commit API.

## Original observed defect and corrected proof

The original unchanged-source run contains two actual failed cases, both the original fixture's required `DID NOT RAISE ValueError`. Actual 512-byte asset/cache content changes from SHA256 `33fb60ff1dcf01344f1c86dcbed4c6b0aea15f0c7ece37430f7070c598c0afc0` to `241b615e0f910daa558178eb9df0f8407a2d81e3ce57f027237563a5ae8ed449`; the ordinary identity and explicitly controlled native stamp remain equal. The actual published ZIP has valid CRC and old content.

The fixed run contains **2 PASS**, using the same original #2506 callback body (fixture blob `8674e164efef58f2c37a70160ddb2d2de9923700`) and all original required rejection, source preservation, no-target/no-stage, retry and archive assertions. Its final observation is after the successful retry, so target_exists=true and current-source bytes correctly match the archive.

baseline.* are the original files. The fixed wrapper changes observation labels/source provenance only; it retains the exact fixture and assertions.

## Source and Stop preservation

The final source inventory and every copied digest are verified after ZIP close/readback and the last mutation-capable observer. Existing bounded sha256_file limits each file read to its admitted size plus EOF sentinel and owns only one source reader at a time. Existing _cancellation_queries preserves ordinary Event callers and explicit pure content_cancelled queries through the final inventory, reads and no-replace publication. Audio Studio passes its actual Event.is_set.

Existing snapshot IDs: **24 retained**, including native3. Two portable stable-stamp cases and one actual final-digest Stop/no-publication/retry case are added: **27 total**. The six old performance IDs now require exactly one copy plus one final content pass, preserving the bounded IO contract honestly. Existing UI tests verify real Event identity and toggling reaches the service.

Root and catalog independently reviewed the exact four file blobs and approved them. Catalog verified the original native callback AST and all prior test IDs; it did not rerun tests.

## Qualification status at this checkpoint

- Original unchanged baseline: 2 FAIL.
- Fixed original proof: 2 PASS, 0 FAIL/ERROR/SKIP.
- Whole affected modules: RUNNING; not yet claimed PASS.
- Initial affected-whole.* run ended at collection because the sparse checkout omitted existing tests.storage.backup_compat_fixture. No product case ran in that attempt. These originals remain preserved. The existing storage fixture path was restored and exactly the same 22 modules are being run under affected-whole-complete.
- Native Windows, installed package, physical keyboard and NVDA for this candidate: NOT_RUN. The existing #2506 author keeps its separate native diagnostic.

No owner controls, workflows, producer refs or allocation changes are included. This inactive evidence branch is not an execution or release route.
