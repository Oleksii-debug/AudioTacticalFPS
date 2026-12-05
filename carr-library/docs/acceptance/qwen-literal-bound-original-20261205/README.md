# Exact source-literal receipt correction: original evidence

This documentation-only child preserves the original failing d082 source and installed numeric-loopback logs, their original input/phase receipts, the complete corrected Qwen48 log, exact command/result, unchanged test-node inventory, source composition review and one-file patch.

## Actual source identities

Original source: `d0823c64fc7b2f548c4b455673d7ecc723c46aaa`, tree `e500e0b5382c29838313ccf065859c027cd87b0a`. The local qualified donor is `e80336951c429c93bfb178425d79bdb32ed4073c`, tree `12864279f5831ce10d8a28e9916f0b746d37475b`, sole parent d082. Its sole change is the exact already accepted ad61 hunk in `carr-library/src/carr_library/assistant/translation_state.py`.

The [public copying donor 362dc72a](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/362dc72a1a8cb5315783a5c12fd35b5fa15dc1ef) instead has sole parent public fd94 and tree `1cd7197b8811fd7586241737fa69d057c5016fba`. The original validator blob is identical in fd94 and d082; the new blob is `94a97332eac4d52358aa718d05a40cda9e2a9c9e`. Its different surrounding public tree is a copying route, not independently qualified product code.

## Results and retained guards

The original Qwen module produced 44 PASS / 4 FAIL in both source and installed qualification. All four failed inputs contain a 200001-character exact whitespace literal with no provider call. The original complete product scopes remain 11288 PASS / 4 FAIL / 0 SKIP and are not rewritten.

With the one-file receiving hunk, the unchanged strict numeric-loopback checker completed all 48 existing Qwen cases: 48 PASS / 0 FAIL / 0 SKIP, 29.43 seconds. Every test byte and case ID is unchanged; among 2563 checked staged files, only this hunk differs. The provider cap remains 200000. Literal receipts are bounded by their validated source chunk and still must equal it exactly; approval/request/content hashes, newer schema7, cached fingerprints and global output/storage limits remain unchanged. No input trimming, splitting, retries or budget changes were introduced.

Fixed installed and Windows execution are NOT_RUN; full-product acceptance is NOT_GRANTED. The existing final-source author must receive the exact hunk and qualify its actual final source.

## Archive verification

Base64-decode `original-evidence.tar.gz.base64`, verify the decoded length/SHA256 in `manifest.json`, then open the gzip-compressed tar. The manifest binds every complete original member. No filtered trace replaces an original log.
