# Original artifact from the successful full U run

This packet preserves the exact original artifact of full run 47386082267, attempt 1, integrated job 145226659858, source 43f0305b5c38ac38a56a29ef33a8d68e886538eb. It supplements the already accepted full-run terminal packet at `../public-full-U43-20261204/`.

The read-only reader ran on source 4853b88651409fca352b0dd278003c22dde70bfd as run 47413854800 / job 145324261896. All 11 actual steps succeeded. It downloaded original artifact 15881525658, verified its 4,751,487 bytes and SHA-256 `aece6432e2acec46ee77d2fb65effcebd343cb5e799c2464b5accdd68fd9c57d`, and checked every one of its 467 members (20,589,696 expanded bytes).

`original-u.zip.base64` is a lossless container reconstructed from all 1,547 numbered console chunks. Decode its base64 to recover the complete ZIP, including both workers' original collections, execution records, JUnit, identities, logs and all installer receipts. `all-members.json` gives each original member's size, CRC and SHA-256. An independent local read of the retained ZIP reproduced every member record exactly; `reconstruction.json` records that check.

The 16 files under `selected/` preserve their original bytes, including line endings. Their separately numbered console chunks matched the same members in the reconstructed ZIP. `reader-original.log` and the three API JSON files retain the actual reader originals; `reader-report.json` and `all-members.json` are structured projections of that original console, without replacing it.

A bounded independent read of the original `full-bundle-workflows.xml` found exactly **6,610 testcase elements**, **zero failure, error or skipped elements**, and **271 cases** whose classname ends in `test_res13_job_control_state`. Those 271 are included in 6,610. The XML is 1,094,136 bytes with SHA-256 `99026f5478edba659e4a976efaa0f94f9752a0e17e7aeed6f8f369dc5342f141`; its complete bytes remain in the ZIP. See `junit-readback.json`.

The original worker receipts report A=6,512 and B=98, both completed with settled owned families and unchanged 474-file installed Python identities. The original process used UTF-8 mode 0 / cp1252; both native DLL postfixes and the standard installer report PASS. The six full-bundle seal results remain in the original full-run log; the three intermediate seal receipts and final verifier are also included here.

This is original-evidence readback, with no repeated application tests, models or new qualification gate. The reader's legacy `ORIGINAL_FULL_T_*` console markers are unchanged framing; the guarded provenance and retained result are U/SUCCESS. Earlier failures remain preserved. This packet does not claim private ZIP execution or successful release publication. The reader output artifact's metadata is retained, but that outer wrapper ZIP was not downloaded again.
