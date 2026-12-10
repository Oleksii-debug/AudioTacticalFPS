# Saved secondary citations: exact-source acceptance

## Accepted scope

PR #3845 preserves authenticated secondary original references when saved
evidence is reopened, searched, displayed and copied. Each reference keeps its
own edition, revision, locator, quotation and metadata. The primary contiguous
span and the identity opened in the notebook remain unchanged. Private notes
from referenced records are not indexed or copied.

The successor also retains the complete saved-reference authority graph from
PR #3841, source `d83fff390f4f130f87cff476cdf2a064ff10b9fd`. Its
`_reference_membership` implementation and 11-case donor test file are unchanged;
cancellation is forwarded at both saved-evidence restoration call sites.

## Source identity

- Tested remote source: `e958d74c7c406c56d0bc6d329beea8667a0e6dfb`.
- Complete Git tree: `122d60f884fa5afe1d944a594854ea57af01a8ae`.
- `carr-library/src` tree: `2b6686add0639b4cef07c1534af36a0f08535bd4`.
- Locally executed commit with the identical complete tree:
  `12007ff4bed87c7717e1586d32140679c4acbcb5`.
- Saved evidence Git blob: `8f141942722b136091dc2be5ccb0db8e9fd5c1e7`.
- Unchanged donor graph test Git blob: `fddc02109fd1613b784886bda27a39a455403a7a`.
- Actual notebook UI SHA-256:
  `a0d5b2bdb384f781c56445d3b8fe196afe285c6a42b66ebc42d020f44ef86315`.

All three changed successor postimages were retrieved from the remote commit
and compared byte-for-byte, including Git blob identities, with the local tree.
This receipt is a documentation-only addition after that source was tested.

## Windows primary evidence

- Run: <https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48500419891>.
- Job `148993095919`, conclusion `success`.
- Artifact `16380122459`,
  `res11-accessibility-providers-e958d74c7c406c56d0bc6d329beea8667a0e6dfb`.
- Original downloaded ZIP: `windows-e958-native-source.zip`, 15,182 bytes.
- ZIP SHA-256: `b843ad4e547023fa089510b51660185210c3010f907b59295edd1782157f39f7`.

The retained ZIP is the unmodified official artifact. Its size, SHA-256, all
nine unique members and CRCs were independently checked. The tested commit and
source subtree match the identities above. The module totals, zero failures,
zero skips, both native reports and their aggregate were independently parsed.

The 14 complete source modules pass 661 cases, with zero failed or skipped
cases. The 14 unittest subtest observations in pytest output are not counted as
additional cases. All donor graph tests are included.

Actual wx 4.2.4 / wxWidgets 3.2.8 notebook controls passed 39 observations in
English and 39 in Ukrainian, including all seven mandatory secondary-reference
checks in each locale. This number includes repeated observations of the same
flow. Real clipboard contents, event processing, source selection, status and
focus were exercised. The original 70-second limit per locale and old native
checks were retained. Discard refusal uses a synthetic confirmation response.

## Linux source reproduction

`linux-e958-source-contracts.txt` records the same 14 complete modules: 661
passed, zero failed/skipped. Pytest 9.0.2 and exact pinned core dependencies were
used, with reportlab 4.4.9 for existing PDF source checks. The application was
loaded from the checkout, not installed. From `carr-library`, run:

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 python -B scripts/ci_check.py --jobs 2 \
  tests/research/test_notebook_search.py \
  tests/ui/test_notebook_search_actions.py \
  tests/reader/test_saved_evidence.py \
  tests/reader/test_saved_reference_graph.py \
  tests/reader/test_span_snapshot.py \
  tests/reader/test_saved_span_compatibility.py \
  tests/research/test_saved_evidence_read_bounds.py \
  tests/research/test_res11_notebook_scope.py \
  tests/research/test_res11_notebook_read_admission.py \
  tests/research/test_res11_notebook_signals.py \
  tests/e2e/test_notebook_research_workflow.py \
  tests/research/test_res11_export_preflight.py \
  tests/research/test_res11_dossier_admission.py \
  tests/research/test_res11_export_roundtrip.py
```

## Limits and remaining work

This acceptance does not claim model inference, answer correctness, semantic
retrieval quality, a packaged installer, physical keyboard operation, actual
NVDA speech or whole-plan completion. Those require their own original gates.
The earlier run on `c0e9ff6da0681e79a265ef46cd34abf75bf52fe8` is historical only;
this receipt uses the fresh successor run after graph reconciliation.

The separate dossier export route still needs to retain each secondary source
as an independent span attached to its citing evidence. It is not accepted by
the notebook search/display/copy scope recorded here.
