# RES-11 edition convergence — 3 December 2026

## Completed and integrated

The bounded tasks below are DONE. They do not close the entire RES-11 lane or
the full platform release.

### Export failure preservation

PR [#1335](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1335),
integrated at `e175cfb89f7d703f60f330aa80ad92b1f2a8a632`.

Primary write, flush, fsync, publish and cancellation failures survive secondary
close/unlink failures. Cleanup adds diagnostic notes, closes once, preserves the
original destination, and retains successful publication receipts.

Clean source composition `ea16b42d7513948eadd67827ce1a08c6d484bf6b`:
39 strict source suites, 944 passed, zero failed/skipped. Source subtree
`690664d7cf2a523be91535700c41460cf4c2c136`; export module blob
`80be063b0ac86108a1d0caf322fcb54f5573a5ad`.
Prior exact donor Windows/Linux CI run
[46994155984](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46994155984)
also recorded 944 passes per platform. The 86 focused cases are a subset.

### Exact selected source edition

PR [#1373](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1373),
integrated at `8b1a39fb693148aad0b8c211674a3c26559f8b9e`.

Desktop, CLI, federation and continuation pages preserve an explicit
same-library source edition identity. A changed, foreign or unavailable
selection fails without broadening the results. The bilingual scope control
can be focused and cleared; the action preserves the query. No default
shortcut was introduced, preserving existing custom keyboard profiles.

Exact tested commit `4a3e749d22f7e2da3e3ecf36373ac867ea9d94c6`;
full tree `a0f10d374500c3b6f0d78794967d765cceba7c7a`;
source subtree `eaf3db1952ba2d5974cf14eecabdddd87da6c9c4`.
Local commit `eab96f4f033fe2a8af8404ffcd9d4172c2ae058a` has the same tree.

- [Source CI47002640698](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47002640698):
  Linux and Windows each 46 strict suites, 1122 passed, zero failed/skipped.
  Actual JUnit summaries were inspected for both jobs.
- [Runtime CI47002640779](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47002640779):
  native Windows2022 / CPython3.11.9 / wx4.2.4, 27 checks per locale
  (English and Ukrainian), and 19 actual pinned MiniLM/tokenizer passes.
  Artifact15670881791 preserves runtime evidence.
- Native exercise covers production menu-event handling, actual controls,
  Tab/Shift+Tab, query focus, 100+5 scoped pages, clearing scope and workspace
  reset. Module hashes were checked against the exact published source.
- Linux actual MiniLM/tokenizer suites also passed 19 cases on the identical
  source tree under kernel IPv4/IPv6 network denial.

The 25 UI and 280 focused backend/CLI cases overlap source totals.
Native menu events are not evidence of manual menu traversal or spoken NVDA.

## Bibliographic edition work

The following change preserves publication-edition metadata in academic
references and standard interchange formats, independently of source
`edition_id`. It includes transactional V6 migration and historical
backup/schema validation. Its dedicated native and strict-source workflows
must pass on the combined published commit before acceptance. A recovered
working copy is not itself a test result.

The current updater still rejects unequal data-schema versions. This work
does not establish a managed schema5-to-schema6 update or rollback path.

## Remaining research and platform acceptance

The independent model evaluation remains unchanged: topic recall@5 .9/MRR1;
answer-axis recall1/MRR .5694, with related results returned on 10/12 queries
whose answer is absent. Exact source selection does not solve automatic
answerability. Full installation, manual NVDA, native Word/Zotero and the
remaining platform gates retain their own acceptance requirements.

No application installer was built or installed for these checks.
