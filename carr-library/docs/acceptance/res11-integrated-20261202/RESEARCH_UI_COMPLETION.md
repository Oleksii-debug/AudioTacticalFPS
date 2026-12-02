# RES-11 research interface completion

## User-facing changes

The desktop's selected English or Ukrainian interface language now reaches five
research workflows: saved research search, source comparison, outline export,
catalog quality review and RIS metadata review. Window titles, control names,
filters, status messages, known application diagnostics and button captions use
that language. Comparison and catalog buttons have distinct keyboard mnemonics.

Source titles, authors, edition identifiers, quotations, citations, notes, exact
tags and imported RIS values keep their original text. The field, format,
collection and evidence identifiers passed to application services are unchanged.
Outline exports from the two interface languages retain identical document bytes.
Unknown external diagnostics are preserved instead of being interpreted as a
translation template.

## Source qualification

The implementation is based on `7b375bd61a8b8bbec896a1ed2bbba7ac8005b152`.
Five interface modules change:

- `ui/academic_tools.py`
- `ui/bibliography_import.py`
- `ui/catalog_quality.py`
- `ui/literature_matrix.py`
- `ui/notebook_search.py`

Reconciliation with the concurrent #898 integration also retains two concrete
cancellation fixes: metadata preview now propagates cancellation and timeout
instead of classifying them as unavailable metadata, and notebook search retains
the original exception from a SQLite progress callback. The exact eight real
SQLite regressions and focused parser interruption regressions are included.
Those changes are confined to `catalog/metadata_preview.py` and
`research/notebook_search.py`.

All other application source files, bootstrap, packaging and retrieval evaluators
retain the baseline bytes. The separate workflow
`.github/workflows/res11-research-ui-qualification.yml` requires the exact
baseline's integrated run `46780942655` to have succeeded before qualifying the
seven changed production modules. It records that dependency explicitly; it does
not claim that the baseline's 150 suites were rerun on the interface commit.

Local strict interface qualification completed with **297 passed cases across 11 suites,
zero failures and zero skips**. Before/after hashes confirm the tested source
did not change during that run. The tests use actual application services with
controlled UI objects. They cover both languages, saving/cancellation, exact
selection, source preservation, archived evidence, scopes, tag identity and
language changes between commands. The four focused concurrent-cancellation
suites passed another **322 cases with zero failures or skips**. Their inputs and
assertions are independent of the interface suite count.

The Windows gate requires those 11 suites, four adjacent cancellation/admission
suites, and the actual native Windows comparison/import/catalog, saved research
search and outline dialogs.
The native probe runs separately in English and Ukrainian. Final Windows qualification at `2808908bf8d0a35d723df219068baa4cb21a6b65`
completed successfully in run `46784524695`: **619 cases across 15 suites,
zero failures/skips, and 140 actual native checks in each language**.
Both PRs #900 and #919 are merged into the assembled branch.

## Acceptance boundary

This change completes the named interface paths. It changes no ranking algorithm
or model. Native automated controls, manual keyboard use and actual NVDA speech
remain different evidence categories. Native Word/Zotero interoperability,
independent relevance acceptance and final installed-product qualification are
not certified by this source workflow. The application is neither built nor
installed during these checks.
