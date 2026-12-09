# First P4 ordinary qualification: original FAIL preserved

Source: `9f0bdb81fe39be00d40fde9d22b8bd9d82fdd645`. GitHub Actions run `48414761705`, attempt 1.

The three original workflow artifact ZIPs are stored byte for byte, without repacking. Their intake records bind all 75 members, CRC checks, sizes, SHA256 and Git blobs. `run.json` and `jobs.json` preserve terminal API metadata. The root intake summarizes the original outcome without changing its status.

Both source jobs completed all 35 suites: 1852 passed, zero failed or skipped on each OS. The actual Windows model job completed the model identity, native isolation, tokenizer, ordinary development replay, calibration, legacy and exposed regression steps. Its final pure assessor failed on five quality measurements: v3 topic false-positive rate 6/12; v3 selected 5/12; v4 topic 6/12; v4 selected 9/12; v3 topic p95 2781.2204 ms. Frozen limits remain 0.10 and 2000 ms. All four selected-scope positive recalls were 24/24.

The ordinary 384-query/edition development replay matched its frozen predictions: 88 admitted and 296 rejected, all 36 positive pairs retained. Exactly ordinal 272 changed relative to P3. This is development consistency, not independent quality acceptance.

The independent standard-library audit recomputed 1104 query/mode rows and 5483 comparisons with zero mismatches. It matched all 19 primary JSON reports to the first complete model-job log, all original qualifier hashes, five exact legacy aliases and four paired rankings. Its conclusion is MATCH for arithmetic and provenance while the original quality status remains FAIL.

`independent/` preserves the completed reviewer report and exact reader script, the complete first model-job log and its derivative extracted JSON in a separately labelled derived container, `first-job-audit-inputs.zip`. Its intake binds both uncompressed files. This container is not a replacement or repack of any original workflow artifact. The historical script retains its original local paths. To reproduce it elsewhere, provide the extracted original model artifact as BASE, an output directory containing the extracted log JSON as OUT, and exact `carr-library/tests/search/fixtures/` from this source commit as FIX. Configure those three path constants in a separate working copy; do not alter this archived original script. No model or product code is needed.

This is an exposed-regression archive. Fresh cohort count is zero. No production candidate is activated, and neither D12-B nor Plan6 is marked complete by this commit. The prior first P4 development and first b150 failures remain separate immutable evidence.
