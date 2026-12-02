# RES-11 integrated source qualification — 2026-12-02

## Purpose

Bring the completed RES-11 admission, retrieval receipt and source integrity fixes into one application source tree based on assembled commit `ecdeadb24d25ef7d42c1f2215d4950a466dd2afb`. Previously these changes existed on separate review branches. The target is `resonance/res15-assembled-214-245-355d8f8`; unrelated product lanes are preserved.

`donor-manifest.json` records all twelve donor heads, selected file sources, integrated blobs and the three explicit intersections. It is the integration inventory, not a claim that the donors have already been merged or that all product acceptance gates have passed.

## Implementation

- Validate semantic source identities, model adapter outputs, tokens and exact source offsets before presentation or index use.
- Preserve raw source provenance through normalized, sparse presentation and independently verify retrieval rank receipts.
- Reject malformed or excessive notebook, outline, topic tree, literature matrix and evidence export inputs before transfer.
- Bound catalog report and topic discovery work; retain cancellation and Unicode display controls.
- Validate BibTeX cached dependency depth without making unrelated records fail.
- Retain stronger assembled typed export validation while integrating later scope identity checks.

The scope-centering experiment from #668 is not promoted. This integration does not tune model thresholds or claim that a retrieved passage establishes an answer's factual correctness.

## Ordinary workflow fixes found during integrated qualification

- Reference metadata review had bypassed the base editor's newer save/close initialization. Three existing save-path tests reproduced an `AttributeError`. Both editors now share initialization; forced close and queued candidate/completion events cannot touch closed controls. Existing save/retry tests and four close lifecycle cases pass. The native academic probe now exercises candidate selection, actual asynchronous catalog save, reopen/cancel and preservation of original bytes and historical evidence.
- Ukrainian Search Center results now use Ukrainian interface headings, verification status and unknown-edition labels. Original source metadata, quotes, locators, citations and supplied ranking explanations remain unchanged. Actual search/select/copy regressions pass in both interface languages.
- The existing installed bibliography workflow now invokes `ci_check --installed` under isolated Python. Its action-handler fixture follows the active imported package instead of reopening the checkout's source files.
- The initial broad local run exposed oversized automatically generated test names and stale wrappers that omitted the retained-asset cancellation keyword. Compact case IDs retain every boundary input and assertion; forwarding wrappers now preserve the actual call contract. The two corrected suites pass all 19 cases. The native-wx-only export suite is explicitly required on Windows rather than treating its Linux skip as a pass.

## Qualification

Status at the source checkpoint: **IN PROGRESS**. The production integration has received independent source review. Exact integrated local regressions and the new Windows workflow must complete before source integration is marked DONE.

The workflow `.github/workflows/res11-integrated-acceptance.yml` binds every run to its commit, product tree, dependency versions and approved MiniLM bytes. It runs strict source suites, real model evaluations, independent receipt checks, real wx controls from source, and independent Windows/POSIX file admission cases. Neither native helper installs the application in `--source` mode. Default installed-mode checks remain unchanged.

Installed application qualification, manual keyboard interaction, actual NVDA speech, native Word/Zotero acceptance and held-out relevance acceptance remain separate gates. Passing the source workflow cannot mark them DONE.

Final results and disposition of the donor PRs will be recorded here after qualification.
