> **Historical scope — withdrawn from delivery.** Root withdrew S41287/O8da after the already assigned primary backup defect was confirmed; see [withdrawal coordination](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7446625410) and `delivery-scope-withdrawal.json`. The original freeze and qualification below remain valid historical records. They must not be used as the current delivery gate or to launch an O8da consumer. Original pre-success IDs remain null; later activation is recorded separately.

# Exact final source collection for the existing original-wheel NVDA consumer

Source S: `41287d861d2d4c62085d4d04096d5d8a7d818eef`; root tree `0a806f1d4e50f4eb8e3b696c41e5012473fd82a4`; product tree `ecbe96149fc336aa2e67c309b783d64b66355447`.

## Observed collection

- Product: 366 explicitly selected whole modules, 14,624 unique node IDs, successful collection with no adverse collection reports.
- Retained focused projection: 69 modules and 3,566 actual node IDs; canonical digest `197ec6363bf3a1fd87ec8973af71f0ed434a4722297f9579a3044e26376c98fa`. All original 3,441 focused IDs remain, with the 125 already accepted additions and the same six declared POSIX exceptions.
- Separate external script: one module, 33 actual node IDs.
- All 6,130 tracked source files matched the immutable source tree before and after each collection.

This is collection evidence only. No test execution, Windows acceptance, installed-wheel qualification, producer success, release, or owner/consumer activation is granted by this packet. Producer outcome IDs remain unbound.

## Original records and environment

The successful product originals are under `product-collection-complete-env/` inside `current-collection-originals.zip`. They were produced by the preexisting original collection environment: CPython 3.11.18, pytest 9.0.2, RapidFuzz 3.14.6, NumPy 2.4.6 and Pillow 13.0.0. The independent external collection used CPython 3.12.16 and pytest 9.0.2. No dependencies were installed or modified, and interpreter binary modules were not mixed.

Both failed preparation attempts remain in the archive: the CPython 3.12 environment lacked RapidFuzz; the first CPython 3.11 environment lacked NumPy and therefore generated one collection skip. Neither failed or incomplete record is used as current acceptance. The successful outer wrapper's descriptive `numpy2.3.5` note is a transcription error: the actual import receipt `product-original-env.json` records NumPy 2.4.6. This correction is explicit in the handoff; raw pytest, inventory, and log bytes were not rewritten.

`focused-collection-input.json` is the exact 69-module projection of the successful current full collection, with hashes of its original whole-collection report and log. It is not another executed collection. The unchanged `collection()` validator from published freezer `e456accee1dce2677362585468f1e0cbee9eda66` admitted both current namespace inventories. Its selected helper and consumer workflow templates remain unchanged.

The 40-member archive preserves the exact collector, its limited environment/path configuration diff, complete source map, both failed attempts, both accepted namespace inventories, original stdout, argument arrays, environment records and the retained-ID projection. `collection-evidence-files.json` inventories every original member. Archive SHA256: `4c3076d55d19e69d06af55214773f8e1e9a08ebc52bc026ba18acf07a731ed63` (2,029,402 bytes).

## Actual pre-success freeze and six refusal checks

The unchanged 2a7 qualifier was invoked once with the unchanged 518 freezer. Its sole genuine positive froze O `8da96214219e1639fd8917bb4fbf5cd3923322aa` (tree `e978ba078dc226135f8013f2724637e99a568ea1`), sole control child of the source above, at **2026-12-05 22:18:09.952422 UTC**. The original source-binding receipt is SHA256 `945a6f0cc566086558ac7e1f67b5560bf18412de6963f49d59d8239dc5939c2b`.

**GENUINE_FREEZE_AND_SIX_NEGATIVE_GUARDS_PASS.** The genuine call exited 0. Each of the six deliberate negative copies exited 1 at its intended guard, without creating an accepted output: wrong source, wrong proof hash, wrong producer, wrong production source pin, wrong ordinary allocation, and wrong finite source chain. All original inputs remained byte-identical. No second genuine freeze was executed.

- Frozen JSON: `current-freezer-qualification/positive-source-expectations.json`, SHA256 `c24f6267673f609800981ce54f3bdd695bf5cf201901a13330bcea5fb5be3990`.
- Canonical SOURCE_EXPECTATIONS digest: `180cd6dd71ad7d5e419837b8f3a9c9359f8cb965c1fd456eae10dabf78401918` (distinct from the JSON file hash).
- Original qualification JSON: SHA256 `21d5ab932a279d24beca299bcd77788f16843b8cb89cb02395450c43b32e93ce`.
- Ordinary source/installed allocations: 297/328. Source production: 566 files, including 491 Python files; installed runtime: 489 Python files; wheel payload: 561 files; locked dependencies: 55.
- Complete 39-member freeze archive: `current-freezer-originals.zip`, 1,384,514 bytes, SHA256 `493ff5736ca56ab169164e9efdfa30d0ae6fc70ee39f437e84bcb62159fec3c4`.

The original pre-success JSON and qualification snapshots retain null producer outcome IDs and NOT_RUN activation fields as observed when they were created. Any later activation observation is a separate sidecar; no IDs are backfilled into these original records. A future successful owner must still supply its actual original wheel and original run/job/artifact metadata to the unchanged consumer admission/rendering route. These source-only checks do not grant runtime, installed NVDA, or release acceptance. This evidence branch changes no active producer or consumer ref.
