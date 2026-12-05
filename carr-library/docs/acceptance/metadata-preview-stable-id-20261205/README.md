# Stable encrypted metadata-preview case identity

Code-only copying donor: `f7ebf12214d1cd17eb882babf5a56bc774e15bba`, sole parent merged `ad61c449258815dae18585184d6a70a7418cc18e`. Receive only `carr-library/tests/catalog/test_metadata_preview.py`, blob `df4715fb0246577d36071f3eaa1459a5a88cb382`. The original file blob `f9f567bda41d6e62590cf2493f48105b7e6931de` is identical in ad61 and composed3afa.

Exactly one line adds `ids=[None, None, "encrypted-pdf", None]` to the existing parametrization. The encrypted PDF generation still runs unchanged. Removing that keyword restores the entire original AST; the exact text inverse restores original bytes. All20 assertions and all22 cases remain, with21 other case IDs unchanged.

Two actual collect-only runs against the corrected module on immutable composed source `3afa7a7ea4db8ea015590be599d39d602ff6db24` each produced the identical22-case inventory. The two encrypted synthetic payload SHA256 values differ, confirming that payload generation remains fresh. The22-ID canonical SHA256 is `8e817714350e7b29ae34c6101d685389b5e99072d88a8a99a108ffd7047f91fc`. All546 other extracted source/configuration/test inputs remained exact3afa bytes.

The original two observed unstable IDs and the corrected stable ID are retained verbatim in `qualification.json` inside the archive, together with both original corrected collection logs/JSON, the actual collector, patch, source inventory and public code readback. The original observation came from unchanged3afa130-module inventory receipts; this module is outside the protected69 and the current33-module native-preflight selection.

Scope: collection identity only. Test bodies, full suites and native Windows were not executed here. The publicad61 copying parent does not inherit composed3afa qualification. The existing final-source author must receive the one-line correction and recollect the actual final complete source; no ID is filtered, normalized or removed from the acceptance inventory. No production source, original assertion, owner control, active producer ref or CI dispatch was changed.
