# Actual Hy-MT2 source62 failure — original evidence

Run 47279667195, attempt 1, selected immutable control 27ff6041fcded5c2310929bd1853da382a20d365 and product 1e3bb3dd98501d905139c5005cc045183f300c84. Linux job 144861889812 and Windows job 144861890126 both completed with FAILURE.

Both platforms actually ran every declared method: 62 total, 60 PASS, 2 FAIL, 0 errors and 0 skips. All six receiver oracles, the 20 protocol cases, the 12 GGUF cases and the 14 owner cases passed. The ten-method numeric-loopback module had eight passes and the same two failures: test_identifier_refusal_retains_original_response_and_next_case and test_real_http_all_96_cases_keep_raw_requests_outputs_and_no_references. Both the finite absolute-deadline method and the late-data/EOF method passed. All five child families per platform positively settled. Final source admission correctly failed, and the native workflow step was skipped.

Each original primary log is preserved in full, including its initial BOM and platform newline bytes. Linux: 716,163 bytes, SHA256 fffc748180bbdf82d8aab6ad5d1e6208f5dd1be273d7ea28db0abd9df30913f1. Windows: 716,393 bytes, SHA256 0c293b85a55ed29e3d0c2c15395dba048413f70a35ddbdb32e7b1aad75fe9670.

For each platform, every one of 141 source frames was strictly decoded: 91 canonical chunks of 6 KiB or less and 25 complete original files. Every announced byte count and SHA256 matched, every path was unique and expected, and every decoded original round-tripped through UTF-8 byte for byte. The retained originals include all five child JSONs, all ten stdout/stderr logs, all five process receipts, and the identity, oracles, common, loopback and final phase receipts.

Independent validation matched all 62 actual method IDs and their statuses to the exact manifest and original verbose unittest stderr; checked all original log hashes and positive owner settlement; verified unchanged source, control and compiled identities before and after; and fetched and matched all 18 compiled-input blobs and all 23 imported application file blobs plus the one committed namespace path. The failing loopback module does not reach its runtime_after record; its final source identity is nevertheless retained and equal. The original optional artifact metadata is retained, but no artifact ZIP download is claimed or needed to recover these 25 originals.

## Concrete diagnosis and limit

The original failing assertions say response_admitted was False for a supposedly positive synthetic reply. They do not retain the detailed per-case refusal text from the temporary HTTP fixture files. Source inspection establishes the fixture error: FixtureHandler applies wire.identifiers to the entire rendered prompt, including the mandatory <|extra_0|> wrapper. That produces an extra identifier extra_0 in every ordinary synthetic output. The unchanged production guard compares exact identifiers from source_text only and correctly refuses the contaminated fixture output.

The planned correction is confined to the test fixture: bind each rendered request to its supplied original source before deriving synthetic output identifiers, and add an explicit leaked-extra_0 negative path inside the existing complete ten-method module. No protocol or admission relaxation, corpus change, deadline change or unchanged rerun is justified. All production and native implementation files remain unchanged by this evidence commit.

Source gate acceptance remains FAIL. Model acquisition, actual GGUF-header admission, native96 and installed-product behavior are NOT_RUN. Linguistic quality is NOT_REVIEWED and quality acceptance remains NOT_ACCEPTED. These originals must remain unchanged through any later correction.
