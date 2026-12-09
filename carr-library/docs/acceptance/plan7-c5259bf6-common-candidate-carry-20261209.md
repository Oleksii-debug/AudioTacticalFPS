# Plan 7: scoped carry of accepted directions and release routes

Date: 2026-12-09. Reviewed integration commit: `c5259bf6ca20840d974a36c879a3428eff0ff3e4`; full tree: `da4891e8611661166bfc2be3580aaf7ce944f466`; `carr-library/src` tree: `ddb7e911fe220274f34576270ae543b92d2ae3ba`. Its parents compose the reviewed provider work at `dc78974d8bbe4addcb2feb1c12d32b0416c28730` and receiver merge `ebd3f3e30f5ab9e945de3d3c65f168d4c73b1c48`.

## Decision

**Preserve the accepted D03 and D11 entries and both existing DONE release routes when electing this common candidate.** Their original evidence remains attached to its original execution source. The relevant executed behavior is unchanged or is covered by the newer source/native evidence described here. This is a scope carry review; it is not a fresh native run at c525 and does not declare the whole plan complete.

The starting release-control snapshot is `1c4d0a088500595a3c5648688044fcdb742c116b`, with common candidate `5c5e8d0d9b4227ea77c395d55e2741ccd22704c5`. Its `RELEASE.json` accepts D03 and D11, and marks `script_to_restored_scene` and `document_to_restored_citation` DONE. Future candidate election should append the new candidate/source binding and retain those historical entries and evidence URLs, rather than resetting them to pending because unrelated work moved the repository head.

| Accepted scope | Carry conclusion | Evidence boundary |
| --- | --- | --- |
| D03 manual full-episode Studio route | Supported at c525 | Original actual Windows/Linux Piper episode and unchanged executed Studio/render/backup behavior |
| `script_to_restored_scene` | Preserve DONE | Same 48-line episode, cancellation/resume/edit, exact restore, zero-call alternate/replay/restore scope |
| D11 document/search/notebook route | Supported at c525 | Existing capacity evidence plus completed 520-result source proof and newer bilingual native proof |
| `document_to_restored_citation` | Preserve DONE | Original input/root removed, restored citation context/evidence/export checked, actual native source selection and NVDA |
| D15-C ordinary application recovery | Supported separately | c5 EN plus 3829 UK and explicit current receiver compatibility; see [independent review](res12-c5e9cef-3829edd-independent-20261209.md) |

No D06 directed-episode, D10/D16 reading, D14 provider native, D15 model-graph, installer, or complete release claim follows automatically from this table.

## D03: actual episode and exact manual-path preservation

The accepted [run 48269487879](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48269487879) executes source `af0e103ed93f131aa3986f57c5efcac6f68b9872`, with Windows job 148183355076 and Linux job 148183355786. Its actual Piper episode contains eight chapters and 48 lines: cancel after 12, resume the remaining 36, edit one line, and preserve the other 47. Alternate/replay/restore require zero new model calls. Each OS restores 533 files; Windows restores 984,316,690 bytes and Linux 978,912,548 bytes. The artifacts are 16266398064 and 16266417221. The earlier 531-file run 48269387233 is distinct and is not substituted for this accepted receipt.

The prior af0-to-5c carry only introduced saved-book/batch inventory behavior not exercised by manual Studio, with the corresponding #3607 source qualification. The following exact Git blob comparison was repeated from accepted candidate 5c to c525:

| Path below `carr-library/` | Same blob at 5c and c525 |
| --- | --- |
| `scripts/qualify_res03_full_episode.py` | `6ad15513fddf7e9583f45d50643e474d871c10b3` |
| `scripts/res03_import_probe.py` | `89be2d37cf26da546a13938c1ff866ef2e08de59` |
| `src/carr_library/reader/narration_text.py` | `78318e3ab5bb2c8eac730fd524b9eaa460ec4c34` |
| `src/carr_library/audio/production.py` | `27341cfa7d97989cdc44fa68b8bfea1851500713` |
| `src/carr_library/audio/backup.py` | `c3f370d9c75e180e1dd5f9eb33c9c3c7bdf0ac6b` |
| `src/carr_library/library_backup.py` | `6282d4e60485bf6cded42b7fb50a0d9a6cee8516` |
| `src/carr_library/application.py` | `a78a592396383f2109cba9173dd68c7b46dd85ae` |

The entire `StudioController` AST is identical between these candidates. Studio's import probe calls `AudioStudioDialog.import_text` and the existing document reader; it does not use the subsequently changed catalog PDF/EPUB ingest or `ConversionService` route. The #3610 assistant checkpoint/template changes are outside the manual episode. Runtime settings add private-voice validation without changing the public Piper branch. Managed book-export changes are outside this fixture. Legacy playlist changes add cancellation queries without replacing the accepted payload or render checkpoint. Newer playback-language/widgets changes are outside the controller path used by the episode.

The later native metadata refactor preserves the existing handle/stream change-time behavior and adds a path API used by assistant artifact checks. It does not alter this accepted manual episode's checkpoint or restore payload. These facts support carrying the existing manual D03 and script route evidence without rerunning the expensive model episode merely because an unrelated UI/assistant change shares the repository.

### New directed evidence exists, with a different source boundary

The post-checkpoint [run 48311528501, job 148329665151](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48311528501/job/148329665151) succeeded. The actual checkout, artifact `source-commit.txt`, and result source are `b240369e96c53d7437d2f0bb5fe87f21dcbf3ad1`. The identifier `a26a351ea3a523288015d045837b0ae4c1fb95a8` occurs in the artifact name/workflow merge identity and is not the executed product source. This attribution was corrected after rereading the primary checkout log and original ZIP. Artifact 16291531742 is 40,951,380 bytes. Its actual Qwen selected-source/manual parity route records 48 lines, cancel 12/resume 36, edit one/preserve 47, zero new calls on alternate/replay/restore, 533 restored files and 972,133,945 bytes, with a final 5,721,021 frames / 238.375875 seconds. The 5,715,840 frames / 238.16 seconds belong to the intermediate resume phase, not the final delivery. The recorded `product-tree.txt` identity is the `carr-library` subtree, not its `src` subtree.

That success is relevant evidence that a directed episode ran after the checkpoint work, but it does not automatically qualify the current directed production implementation. Direct blob comparison with c525 finds different `assistant/llm.py`, `assistant/production.py`, `assistant/service.py`, `assistant/validation.py`, and `audio/production.py`. In particular the executed b240 audio production blob `7b8f12be…` differs from the accepted manual/current blob `27341cfa…`. Planner and native metadata blobs match. The directed result remains tied to the executed b240 source; it is not relabeled as c525 D06 acceptance, and the D03 manual carry does not depend on it.

## D11: newer completed source and native evidence

The release-control next action that still points to pending document runs 48300912489 and 48300930107 is stale. Their relevant outcomes and subsequent corrected native evidence are now available.

### Completed 520-result source route

[Source run 48300912489](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48300912489), Windows job 148292636175 and Linux job 148292636753, succeeds at qualification control `a4be296f8840b54e2ec233b26d9b243cc75d41fb`. Its source attestation binds byte-identical product/test source to `3bf3b1bc724b482482dc8b26993efc850a6bf0f9`.

The route returns 520 exact results: 496 TXT and eight each PDF, DOCX, and EPUB, with 524 total editions including four deliberately separate-scope editions. It performs 497 actual inline TXT imports and 27 isolated document imports. It retains three immutable evidence/notebook items and five byte-identical exports. Both the original input and original library roots are removed before the restored notebook is reopened. All 12 complete literal-search cases pass while the ranked-search guard remains in place. Windows records 122.141 seconds, 2,899,124 restored library bytes and 89,305,088 peak self-RSS; Linux records 40.762 seconds, 2,919,378 bytes and 93,110,272 peak self-RSS.

The probe's legacy `source_sha=6d7cf160…` field is not its current checkout identity. Use the `source-before.json` control SHA, base source, runtime tree and unchanged-source attestation, together with the actual job checkout. This review does not promote that stale embedded constant into a new candidate receipt.

### Newer bilingual native document proof

[Native run 48307434164](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48307434164) at exact `af373b552292c595a254757322851abfb332c55f` succeeds in UK job 148315441309 and EN job 148315441649. The artifacts are 16287751323 and 16285674882. Each locale supplies 439 strict source cases and 46 actual native checks, including owned NVDA/eSpeak and WASAPI observations. The 520-result corpus preserves all original bytes and archive bytes, with note, quote, context, copy, and scope preserved.

Its product source tree is `1e57b6401f52a38a05c2e0d157e79298666a5bbb`, the same as the a2d receiver. The qualification helper is merged into 802. Deterministic fixture edition IDs put the requested source after the initial 500 results, requiring real Alt+P navigation, an empty first-page match, and one focused result under the same 20-second deadline. There is no direct handler injection or relaxed timeout. The earlier run 48300930107 had EN PASS and a UK source-focus timeout; that UK failure remains preserved. The later af373 run supplies the actual missing native proof.

The subsequent #3643 changes to advanced search, topic panel, and workspace shell are covered by [run 48308345134](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48308345134), source `6720aef06ce4cf45380b79f74081b700ac65287d`, Windows job 148318565083 and Linux job 148318564687. Both pass 306 source cases. Windows additionally passes 11 actual keyboard cases: seven topic and four query-locale cases. The change concerns localized labels, retained approved scope/draft, stale archive rows and accessibility ordering; it does not replace research storage or the literal query engine. It was merged as `41a9afa34…` before 802.

The canonical import qualification under #3614, exact `346a7963ef170f2f29bc951ad7c276745086c844`, [run 48290516557](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48290516557), already passed 376 strict cases in 12 suites on each OS. The later 520-result route exercises those imported documents. Historical D11 capacity evidence for 56/1,032/5,000 inputs and 50/1,026/4,994 completed editions remains attached to its own sources and unchanged algorithms. The 520-result successor is not described as a new 5,000-edition performance measurement.

## Changes after 802 and why they do not erase these acceptances

The final receiver adds 11 production paths after 802; provider integration adds four more. The complete 15-path set was inspected. Application lifecycle, library backup, research storage/evidence/export, literal pagination, original-source context, quote, and copy implementations used by the accepted routes remain unchanged after 802.

| Change group | Material behavior | Effect on carried scope |
| --- | --- | --- |
| Assistant models, planner, validation, service and scheduling | Detached reviewed plan snapshot; mutation digest refusal; bounded library-search pages; retained artifact content/metadata verification; cancellation plumbing | Does not execute in manual Studio or the ordinary D11 citation route. D15-C completed-search fixture and restored authority refusal are reviewed separately. |
| Native file metadata | Factors the same handle change-time checks and adds path metadata inspection | Existing stream ownership semantics retained; new artifact-verification API is not the manual episode or citation route. |
| Assistant dialog | Supplies the stop predicate to running schedule/resume work | Saved-job selection, original permission display, and restored refusal callbacks unchanged. |
| Live reading, playback controls, reader labels/desk | Voice, focus, accessible names, modal revalidation | Accepted citation fixture does not launch these reading/playback operations. Their separate native acceptance is not inferred. |
| Providers and API/translation UI | Strict explicit completion reason where present, omitted-field compatibility, exact immutable profile selection, library-bound deferred dialog handoff, export publication checks | Carried D03/D11/recovery routes do not execute provider/translation requests or profile export. Provider acceptance remains separately owned. |

The assistant receiver merge is `2c9e5140d5c421027d0516c273dbcfcdcb2580d4` from #3653. Its exact d3fe3dd0 source has [run 48310885872](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48310885872): 30 strict suites, 676 cases per OS, zero failures or skips, in Windows job 148327412994 and Linux job 148327413275. These primary logs were independently consumed. The existing audio renderer ABI is retained.

For application recovery specifically, `AssistantService._load`, `get`, `_report`, and `resume` have identical ASTs between 802 and c525. The relocated saved permission is rejected before execution. The integration owner's exact c525 logs were independently consumed: 248 strict source cases in eight suites, including all ten application-recovery source contracts, and 78 loopback cases, with zero failures or skips. This review did not rerun them. The independent [D15-C report](res12-c5e9cef-3829edd-independent-20261209.md) additionally checks both primary artifacts, all phase/PCM hashes, actor/focus evidence and cleanup, and retains the concrete latest EN destination-selection failure.

The local integration receipts have the following SHA-256 values:

| Receipt | SHA-256 |
| --- | --- |
| `provider-receiver-compose-source.log` | `322a7da7a384273675390394daa03855128d34de1e64d5031f10e0b401a723fc` |
| `provider-receiver-compose-loopback.log` | `9710e5cbcf4861bd92460b72fefd63a3d2b79562585e788cd73e25f4f06ab4dd` |
| `provider-receiver-compose-evidence.json` | `ab887f6d3edc48fe5f9bdde40db1d40b2a1941a01ba8a550aa16b0f18ba6834e` |

## Candidate election and remaining boundaries

The final election should keep the prior D03/D11 acceptance and both route DONE entries, append c525's exact source/tree and this scoped compatibility review, and retain each original execution SHA and run/artifact link. Replace the stale pending-document next action with the completed source/native evidence above. Do not overwrite any historical failed run with a successful sibling or later execution.

The exact successor `795201de1673f0d7463d19fcfbd35c117e781139`, parent c525, is also covered by this scoped carry. Its product source tree is `0e50c9a427aad2f6f861a3e01a7d9ed796dec653`. Its independently read diff changes exactly two files: API dialog modal handoff ordering and the corresponding localized tests. The selected-profile callback is retained until outer `ShowModal` has returned and the API dialog has been destroyed, then queued, while preserving the original library and immutable profile guards. The changed API route is outside the accepted D03/D11/recovery paths.

The owner's `provider-modal-order-source.log` reports 45 locale and 32 lifecycle cases passing; SHA-256 is `17652fe8074d5c53aa058180a4ded2d2a1bcbcd97100608daee18c67a7ca48a2`. The old-code comparison has two actual failures of the deterministic modal-drain regression case; `provider-modal-order-old-source.log` SHA-256 is `23841d4b62d9fcacff6ed7f4dbb3d481c8aadc8b56049df80ef90bd89e175188`. Both logs were independently read. These results establish the source modal-order correction and preserve this carry; they do not prove the cause of an earlier native hang or complete the separate provider native acceptance.

The receiver subsequently advances to `72069b923…` with separate CSL-date/academic-library changes. This report deliberately does not extend D11 evidence to those new production paths. Elect the exact qualified c525/795 lineage according to the plan's compatible-baseline rule, retain the newer receiver work in its own lineage, and review any additional product delta before broadening this carry.

No additional unchanged model/native run is required solely for the scope carry established here. A material change to the manual Studio render/backup path, citation/notebook/restore semantics, or restored permission authority would require new targeted evidence. The separate current provider native gate and all other remaining Plan 7 directions retain their own required checks. A current directed-Qwen acceptance cannot be substituted by the b240 episode because its executed production blobs differ from the c525 target reviewed here. The later exact e437 shared-render bridge is reviewed separately in `plan7-20261209/D03_D15C_CARRY_REVIEW.md`. Final build, installation, physical hearing and physical power-loss qualification remain outside this report.

This document changes no release-control state. It supplies the evidence and exact limits needed for the owner to elect one common candidate without discarding already accepted work or promoting an unexecuted scope.
