# Hy-MT3 source94 tokenizer-response fixture correction

Status: SOURCE PREPARATION ONLY; no execution, branch publication, model acquisition or native acceptance in this checkpoint.

## Exact observed failure

The original control `019588de049396f48b4eff0aa8101f3d9fc8e7f9` ran on `verification/res09-hymt3-qualification-source-20261204`, run `47360095245`, attempt 1. Root retrieved each terminal primary once. Linux job `145134987439` and Windows job `145134986844` both failed only `HyMT3LoopbackContracts.test_actual_extra_raw_special_and_native_role_refuse_before_completion`, at its two subtests. The other 93 method nodes passed. The native entrance was not published and no model operation ran.

Root-reported exact original primary identities are retained here as review pointers, not re-created log bytes: Linux 1,171,831 bytes / SHA256`0e68986217672a2a48cb0b254c9bfb7764758edd63eb049f53e3b102b31c8e5f`; Windows 1,172,205 bytes / SHA256`4dff543688ea5bd43c2d2718fb8be57043e38baf780c14e165ac206c97a9de97`. Root retains the complete original primaries and all 29 framed originals per OS separately. The failed branch and original source remain untouched. The durable original-failure proof is `15d6cd58704644fc32335174f5e1b9ec105ce6cf` / tree `a009f85da79a5b60b91e99eaf522ba6f62e35543`; it remains a separate evidence lineage and is not copied into the product.

## Sole product-source difference

Product `d5849eb878a165af5b0c29e10a7204253796c6fa`, tree`8c36dba0a83123d72825ad9ae5fbd96689877d42`, is a direct child of `75d4627b800cc0f7119f0f2502f70cd2b807fa20` and changes only `carr-library/tests/loopback/test_hymt3_native_protocol.py`. Its line 389 now reads the actual retained filename `token_without.response.json`, replacing `tokenize.response.json`.

This follows the existing production boundary: `res09_hymt3_runtime_probe.py` blob`1bc046d4e5beb59576167bd408b85988474e05d3` calls `Exchange.call('token_without', '/tokenize', ...)` at line 229; Exchange retains the response as `label + '.response.json'`. The existing earlier refusal test at line 220 already checks `token_without.response.json`. The new test still requires an actual `/tokenize` request, the original returned special ID 128166, and absence of any completion request. Both raw-special and native-EOG subcases remain unchanged.

Old test blob`e75bd105f79b06ff6c27c48a958c30c88cb69762`; corrected blob`cd967c5b4e84d1355fe71605cef577485c9da5c0`, 23,364 bytes / SHA256`c9421fd665cb31ad0383c0957bb8dd1d13d35eb855cf7585edeaae90667ad854`. All 11 methods remain. Production implementations, 17 small originals, corpus 96, exact prompt/recipe/runtime/model/EOM semantics, all file/time/thread/log caps, app source`832bfac916a5b0eb40007cdb0031b9f9670eab10` and existing owner/error behavior are unchanged.

## Source-first control

The control candidate is based on published `019588de049396f48b4eff0aa8101f3d9fc8e7f9` / tree`64ac106f6c8c0d23889bb92c712b8688fa99797f`. The receiver changes only its product commit/tree literals. The source manifest changes only product commit/tree and this test blob. The workflow changes only those product pins, manifest SHA256 and the two literal branch selections. Its complete 94 method inventory, six whole modules, 37 file pins, 16 compiles, 3.11.18/filelock3.29.0 runtime, complete node/settlement/source admissions and native prerequisite gate are unchanged. The receiver ten-method test module is unchanged.

Proposed source literal: `verification/res09-hymt3-qualification-fixture-source-20261204`.

Prospective separate native literal: `verification/res09-hymt3-qualification-fixture-native-20261204`; it stays unpublished until actual 94 on both OS and root review. Mandatory native artifact retention and parent-owned original framing remain intact. All 64 other inherited workflows retain exact original blobs/on blocks and match neither literal; the complete 65-row audit accompanies this preparation.

No source or native result is inferred from this repair. Quality remains NOT_ACCEPTED. The distinct read-only Hy3 original-artifact collector is still in preparation with actual native/artifact pins UNBOUND.
