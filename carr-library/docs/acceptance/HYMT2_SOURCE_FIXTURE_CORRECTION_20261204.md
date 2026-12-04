# Hy-MT2 source62 fixture correction

## Preserved actual failure

The complete failed source-only run 47279667195, attempt 1, is preserved in commit e3ad92f2864488636994c7dce84dc29bab8cc572, tree 4a96a7ec7687b60dc9e73b1fc491896194c5853c, under carr-library/docs/evidence/hy-mt2-prospective-source-20261204/actual-27ff/. The control was 27ff6041fcded5c2310929bd1853da382a20d365 and the selected product was 1e3bb3dd98501d905139c5005cc045183f300c84.

Each platform actually ran all 62 declared methods: 60 PASS, 2 FAIL, no errors and no skips. The same two positive synthetic-response assertions failed. All six receiver oracles, 20 protocol cases, 12 GGUF cases and 14 owner cases passed; both finite HTTP deadline cases also passed. Every original child family settled. Final source admission failed, and the native step was skipped. The 57 preserved evidence files include both complete primary logs, every one of the 50 decoded original files, exact method and source audits, and original API metadata. This correction does not alter those files.

## Narrow correction

Source inspection establishes that the fixture extracted synthetic identifiers from the entire rendered prompt, so its mandatory <|extra_0|> suffix introduced an extra identifier into supposed positive output. The production protocol correctly compares identifiers from the exact source text. The original assertion traces do not themselves include the detailed per-case refusal text; this diagnosis comes from the actual fixture and protocol source.

Product successor 0e5456b0199e8e64eedb83c97972897236907889, tree b55b778923e2859cada77a4cec6e83576188f8f0, is a direct child of 1e3bb3dd98501d905139c5005cc045183f300c84. Exactly one of its 3,652 blobs changes:

| Path | Original Git blob | Corrected Git blob |
| --- | --- | --- |
| carr-library/tests/loopback/test_hymt2_native_protocol.py | 2c0461710b1b47647aeffa22bc58fdbcfa17fc76 | da04d72f4add3e5ff733a1801f68407f91eddd7c |

Before the test-owned server is opened, the fixture binds the exact rendered requests for the unchanged 96 source cases to those original source strings. The existing public-text deadline input is the sole additional binding. The actual /tokenize request must match one of these declarations before /completion derives synthetic identifiers from its source. The existing identifier-refusal/next-case method also exercises explicit extra_0 leakage, requiring refusal and unchanged retained response/output bytes.

All ten loopback method names remain unchanged. All other 3,651 product blobs are exact, including application source tree 1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c, all production protocol/transport/GGUF/ownership helpers, original metadata and runtime inventory, all 96 corpus cases, and every resource limit.

## Source control and trigger scope

This control is based on the preserved failure commit e3ad92f2864488636994c7dce84dc29bab8cc572. Its executable changes are the exact corrected fixture copy and the minimum selected-product pins in the receiver, case manifest and workflow. The workflow also selects the fresh literal source branch verification/res09-hymt2-source-fixture-20261204.

The separate literal native entrance verification/res09-hymt2-native-20261204 remains unpublished. Its same-job Windows and successful-source conditions are unchanged. The full source gate remains six complete receiver oracles plus all 56 product methods, 62 on each platform, with the exact existing CPython, dependency lock, 14-file pre-import compilation, source identities, numeric-loopback policy, per-module 600-second limit, primary evidence framing and final revalidation.

The actual 65-workflow closure is retained in hymt2-fixture-correction-trigger-audit-20261204.json: all 64 inherited path/blob pairs match the previously read complete workflow bytes and event blocks. None receives either declared branch, and none adds a downstream listener. Only the modified receiver admits the fresh source literal; its native phase cannot run there. Root review and publication are separate from this unreferenced preparation.

## Validation limits

The exact product tree, complete corrected fixture and control files were read back from GitHub. The unchanged ten-method list and all 62 manifest IDs were compared, and the below diff was generated from complete original and corrected bytes. No local executor was used; lexical bracket inspection is not Python compilation or execution. The corrected 62-method gate is NOT_RUN. Model acquisition, real GGUF-header admission and complete native96 remain NOT_RUN. Linguistic quality remains NOT_REVIEWED and quality acceptance NOT_ACCEPTED.

## Complete executable differences

### carr-library/tests/loopback/test_hymt2_native_protocol.py

```diff
--- a/carr-library/tests/loopback/test_hymt2_native_protocol.py
+++ b/carr-library/tests/loopback/test_hymt2_native_protocol.py
@@ -65,6 +65,9 @@
             if body['add_special'] is not False or body['parse_special'] is not True:
                 raise AssertionError('The caller changed native tokenization controls.')
             self.server.current_prompt = body['content']
+            if self.server.current_prompt not in self.server.source_bindings:
+                raise AssertionError('The fixture received an undeclared rendered source.')
+            self.server.current_source = self.server.source_bindings[self.server.current_prompt]
             ids = list(IDS)
             if self.server.mode == 'duplicate-bos':
                 ids.insert(0, 127958)
@@ -72,10 +75,12 @@
                 ids[1] = 127967
             value = {'tokens': ids}
         elif self.path == '/completion':
-            identifiers = list(wire.identifiers(self.server.current_prompt).elements())
+            identifiers = list(wire.identifiers(self.server.current_source).elements())
             output = 'Synthetic fixture output. ' + ' '.join(identifiers)
             if self.server.mode == 'wrong-id':
                 output = 'Synthetic fixture lost the identifier.'
+            elif self.server.mode == 'leaked-control-id':
+                output += ' extra_0'
             settings = dict(wire.SAMPLING, max_tokens=wire.MAX_OUTPUT_TOKENS,
                             ignore_eos=False, stream=False, stop=[])
             value = {'index': 0, 'content': output, 'model': wire.FAMILY,
@@ -102,8 +107,16 @@
 
 @contextmanager
 def server(mode='ordinary'):
+    # Bind the actual rendered request to its explicit original source. Prompt
+    # instructions and wrapper markers must not supply synthetic identifiers.
+    source_bindings = {
+        wire.prompt(row['source'], row['source_language'], row['target_language']): row['source']
+        for row in subject.inventory(ROOT / 'scripts')
+    }
+    source_bindings[wire.prompt('public', 'en', 'uk')] = 'public'
     native = HTTPServer(('127.0.0.1', 0), FixtureHandler)
     native.mode, native.records = mode, []
+    native.source_bindings = source_bindings
     thread = Thread(target=native.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
     started = False
     try:
@@ -174,6 +187,17 @@
                                           lambda destination: subject.Exchange(origin, destination))
             self.assertIs(next_result['response_admitted'], True)
             self.assertEqual(len(native.records), 4)
+            native.mode = 'leaked-control-id'
+            leaked = subject.one_case(rows[0], folder / 'control-marker', META,
+                                      lambda destination: subject.Exchange(origin, destination))
+            self.assertIs(leaked['response_admitted'], False)
+            self.assertIn('exact source identifier', leaked['refusal'])
+            self.assertTrue(leaked['derivative'].endswith(' extra_0'))
+            original = (folder / 'control-marker/completion.response.json').read_bytes()
+            self.assertEqual(wire.decode(original)['content'], leaked['derivative'])
+            self.assertEqual((folder / 'control-marker/output.txt').read_bytes(),
+                             leaked['derivative'].encode('utf-8'))
+            self.assertEqual(len(native.records), 6)
 
     def test_actual_ambiguous_tokenizer_refuses_before_any_completion(self):
         with TemporaryDirectory() as temporary, server('duplicate-bos') as (native, origin):
```

### carr-library/scripts/qualify_res09_hymt2_receiver.py

```diff
--- a/carr-library/scripts/qualify_res09_hymt2_receiver.py
+++ b/carr-library/scripts/qualify_res09_hymt2_receiver.py
@@ -26,8 +26,8 @@
 
 CONTROL = Path(__file__).resolve().parents[2]
 MANIFEST = CONTROL / 'carr-library/tests/res09_hymt2_prospective_cases.json'
-PRODUCT = '1e3bb3dd98501d905139c5005cc045183f300c84'
-PRODUCT_TREE = 'dd58729da01a5435d9aa1f7545218291e930d41a'
+PRODUCT = '0e5456b0199e8e64eedb83c97972897236907889'
+PRODUCT_TREE = 'b55b778923e2859cada77a4cec6e83576188f8f0'
 SOURCE_TREE = '1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c'
 BOOTSTRAP_TREE = 'f0122ae5349f55ccf39137ca85961e230bfc2212'
 CI_BLOB = '6b501eec6e4fcfbf6113af484135e428bf517878'
```

### carr-library/tests/res09_hymt2_prospective_cases.json

```diff
--- a/carr-library/tests/res09_hymt2_prospective_cases.json
+++ b/carr-library/tests/res09_hymt2_prospective_cases.json
@@ -1,8 +1,8 @@
 {
   "schema": "res09-hymt2-prospective-source/1",
   "product": {
-    "commit": "1e3bb3dd98501d905139c5005cc045183f300c84",
-    "tree": "dd58729da01a5435d9aa1f7545218291e930d41a",
+    "commit": "0e5456b0199e8e64eedb83c97972897236907889",
+    "tree": "b55b778923e2859cada77a4cec6e83576188f8f0",
     "source_tree": "1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c",
     "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
     "ci_check_blob": "6b501eec6e4fcfbf6113af484135e428bf517878"
@@ -129,7 +129,7 @@
     "carr-library/tests/packaging/test_res09_hymt2_protocol.py": "5335ccf12c06a230e88e599cf29061ee41fc5f5a",
     "carr-library/tests/packaging/test_res09_hymt2_gguf.py": "1b44d6c06a8c163a1c1401b1612baa9b9e826cfd",
     "carr-library/tests/packaging/test_res09_hymt2_source_qualification.py": "070e351176c56bcf14375353b04c9a4b142116cc",
-    "carr-library/tests/loopback/test_hymt2_native_protocol.py": "2c0461710b1b47647aeffa22bc58fdbcfa17fc76",
+    "carr-library/tests/loopback/test_hymt2_native_protocol.py": "da04d72f4add3e5ff733a1801f68407f91eddd7c",
     "carr-library/packaging/setup_local_model.py": "4368425132eb7ac37d9b7e6fd3889ea1f71b1982",
     "carr-library/scripts/ci_check.py": "6b501eec6e4fcfbf6113af484135e428bf517878",
     "carr-library/scripts/res09_quality_cases.py": "38e65befbed5872258cb8a0da12fa882f98d9a25",
```

### .github/workflows/res09-hymt2-source.yml

```diff
--- a/.github/workflows/res09-hymt2-source.yml
+++ b/.github/workflows/res09-hymt2-source.yml
@@ -2,7 +2,7 @@
 on:
   push:
     branches:
-      - verification/res09-hymt2-source-20261204
+      - verification/res09-hymt2-source-fixture-20261204
       - verification/res09-hymt2-native-20261204
 permissions:
   contents: read
@@ -29,7 +29,7 @@
       run:
         shell: pwsh
     env:
-      PRODUCT_SHA: '1e3bb3dd98501d905139c5005cc045183f300c84'
+      PRODUCT_SHA: '0e5456b0199e8e64eedb83c97972897236907889'
       PYTHONDONTWRITEBYTECODE: '1'
       PYTHONUTF8: '1'
       OMP_NUM_THREADS: '1'
@@ -49,7 +49,7 @@
           persist-credentials: false
       - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
         with:
-          ref: '1e3bb3dd98501d905139c5005cc045183f300c84'
+          ref: '0e5456b0199e8e64eedb83c97972897236907889'
           path: product
           persist-credentials: false
       - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0
@@ -62,7 +62,7 @@
           $ErrorActionPreference = 'Stop'
           if ((git -C control rev-parse HEAD).Trim() -ne $env:GITHUB_SHA) { throw 'Control source identity mismatch.' }
           if ((git -C product rev-parse HEAD).Trim() -ne $env:PRODUCT_SHA) { throw 'Product source identity mismatch.' }
-          if ((git -C product rev-parse 'HEAD^{tree}').Trim() -ne 'dd58729da01a5435d9aa1f7545218291e930d41a') { throw 'Product tree mismatch.' }
+          if ((git -C product rev-parse 'HEAD^{tree}').Trim() -ne 'b55b778923e2859cada77a4cec6e83576188f8f0') { throw 'Product tree mismatch.' }
           foreach ($source in @('product', 'control')) {
             $dirty = git -C $source status --porcelain=v1 --untracked-files=all --ignored=matching -- carr-library/src carr-library/bootstrap carr-library/packaging carr-library/scripts carr-library/tests carr-library/pyproject.toml
             if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Executable source inventory changed before preparation.' }
```
