# B0DB original PR2493 qualification and exact successor review

These retained runs exercised the immutable original requested 7ca candidate, before observing the author's already completed a4f successor. Both original failures remain failures. No competing source change or successor rerun was performed.

- Baseline754e092cf46b1234550138f5059c68f277756696:341PASS/155FAIL/0SKIP,496unique cases.
- Fixed7ca680c4539a61d08fc1ce64bef88a0c7b1c45de:495PASS/1FAIL/0SKIP,496unique cases. The single failure is the old test's staged/completed error-message mismatch; production correctly refused the wrong digest before publication.
- Every run used existing strict ci_check with the exact15 whole modules, read-only existing Python environment, and pinned local FFmpeg/FluidSynth/OCR prerequisites. All589 materialized source files, including all566 production/bootstrap files, were verified against immutable Git blobs before and after each run. These are bounded source-file snapshots, not Git checkouts.

The original auxiliary line parser used a non-whitespace node-ID pattern. It omitted22 parameterized IDs containing spaces (including one failing baseline case). Its original reports are retained unchanged, and node-parse-correction.json explicitly records the corrected496-case counts. Strict ci_check verdicts and original logs were unaffected.

The already accepted author sourcea4f54c6dac3d3f4c058befce9c77414ae92d3cc6 differs from7ca only in the retained test refusal regex (blobd5e869db406f00197e40b96fa264fa0cc3323d18); all8runtime blobs remain unchanged. I independently read the author's original received-after.xml and source/run metadata at evidencecommitce7886c421ed7b90d386932b395e2c5cf8475751:496unique cases,0failures/errors/skips,exit0, exactsame15module set and identical executed case-ID set. Canonical sorted ASCII-JSON ID hashb058846be644bc1c940ff0718965e221df92942e1450d562dac5bb385af07e90. The author's invocation order/driver differs (one pytest invocation); these facts are recorded rather than relabeling it as the local serialci_check run. Merged1f1dc0784e04361150787cefb8edab34b096024f retains all22 accepted runtime/test postimages.

original-evidence.tar.gz contains19 originals and manifests. Archive bytes301443; SHA256fea6007bb9a7300a0a61feb5199327203ed5fabb51f298131b1bfb89218ff720; Gitblobf5a7c916d4fb02507c88957fe3302d6dfc8814c8. No installed-package, Windows, NVDA or neural inference acceptance is claimed here.
