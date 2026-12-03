# Failed derived-manifest comparison: bounded original operands

The original Windows run 47172615836, job 144489796317, control cdddecf0b177e6104974d38269598bad18f2f108 remains FAILURE. All six complete source modules passed 157 cases with zero failures or skips. The original public executable was independently observed as NotSigned. The first copied-EXE native resource update returned, but the existing helper refused its exact post-update manifest tuple. No second copy, engine execution or Unicode model qualification occurred.

The original primary is 180947 UTF-8 bytes with SHA256 c7e3bf47f000b43a91ce9ccf1133e28bc6dc2ca257b4d950a5fb076d9a09863c. Delivery retains the original source/worker receipts. Its original error does not identify which tuple operand differed: the tuple contains both the resource codepage and the full planned manifest bytes. Neither a codepage change nor an XML-byte change has yet been observed.

## Exact source-only diagnostic

The existing exact tuple comparison is unchanged. Only after that guard actually raises, the helper reports the already-read original, planned and derived manifest operands: fixed resource type/name/language, all codepages, byte counts, SHA256 hashes, and independent codepage/manifest-byte equality flags. It then prints the complete inert original bytes in numbered base64 chunks with each chunk's own length and SHA256. Each primary frame is at most 16 KiB; each manifest retains the existing 64 KiB maximum. At most 33 data chunks are possible for the three manifests.

This observer makes no filesystem or native API calls, retries no update handle, does not alter XML, and cannot return a successful derivation. An uncertain EndUpdateResource failure occurs before this boundary and still stops without touching the unaccepted target. Observation/output errors and interruption remain secondary to the original ValueError. Successful verification is silent.

The existing exact-resource test method now distinguishes actual synthetic PE codepage-only and byte-only failures, reconstructs all three byte streams, rejects version/language changes as before, proves the 64 KiB frame bound and preserves the first refusal when output fails or is interrupted. The complete 18-method helper module, nine-method controller module and all 157 selected source cases remain unchanged in count.

No new parse, source execution, native observation or Unicode acceptance is claimed by this source candidate. Existing workflow, upstream archive/model/runtime pins and all acceptance conditions remain unchanged. The next diagnostic run is still a strict failure until the original operands support a separately reviewed correction.

The controller's fixed HELPER_BLOB is rebound from the exact prior helper 52fc37ca41db4cce8cf90a2f1fc138ade081b709 to this reviewed observer 28ea0b5bb047352d6da245e5a0cc577948884b9a. This single literal is required before the unchanged source gate; no identity rule or other controller byte changes.
