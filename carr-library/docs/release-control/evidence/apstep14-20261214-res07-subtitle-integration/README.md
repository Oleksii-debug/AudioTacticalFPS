# APSTEP 14 — exact subtitle integration preparation

Prepared Git composition (not a branch merge): https://github.com/Oleksii-debug/AudioTacticalFPS/commit/c6df5d59071ee2d1a08f89a0cb28d97bc1a9098c
Base: 106930d7c12f8124fadab915d226b5aa086403dd. Seven changed paths only. The two service patches commute and both full test append cohorts and all original tests are preserved. Three existing workflow selectors retained. The candidate must not replace a later product tree blindly.

Evidence: proof.zip contains the four new joint cases, original positive/negative logs and actual loaded module inventory. SHA identities are in receipt.json. This is actual local ordinary package execution with deterministic native/worker observations, not full source/installed/native qualification.

To reproduce, use the historical wheel archive at https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49194582904/artifacts/16712115607 and verify its original SHA256 in receipt.json. Extract the inner wheel into /tmp/res-apstep14/baseline. Copy it to service, ui and combined. Retrieve transcription_subtitles.py (combined source blob 53edebcbb06ba289f0058d0a1be445ce528ae3b0) and ui/transcription_subtitle_editor.py (blob 89775bfac699d46a0629787af8ad8fc19791eea1) from the exact composition; replace service only in service, editor only in ui, both in combined. Verify Git blob identities after copying.

Recover exact historical old.json and conftest.py plus test_open_regressions.py by using the APSTEP13 proof/archive and README, and test_combined_subtitles.py by using APSTEP12 proof. See sibling evidence directories apstep12-20261214-res07-subtitle-composition and apstep13-20261214-res07-subtitle-open. Verify all hashes listed in receipt.json; the Open fixture expects /tmp/res-apstep12/old.json. Extract the new proof.zip into /tmp/res-apstep14. Run the exact cases under CPython 3.13.5, pytest 9.0.2:

```sh
cd /tmp/res-apstep14
for v in baseline service ui combined; do
  PYTHONPATH="$PWD/$v" PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q test_joint_editor_service.py --tb=short > "$v-joint-replay.log" 2>&1
  echo "$v exit=$?"
done
PYTHONPATH="$PWD/combined" OLD_PROJECT="$PWD/old.json" MODULE_REPORT="$PWD/all-service-modules.json" PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q test_combined_subtitles.py test_open_regressions.py test_joint_editor_service.py --tb=short
```

Expected joint matrix (PASS/FAIL): baseline 0/4, service-only 2/2, UI-only 0/4, combined 4/0. Combined all 38/0; known pathlib deprecation warnings remain on Python 3.13.5. No model or physical proof inferred.

Acceptance: consume all three already queued gates at their exact donor SHAs; inspect required jobs and primary outputs, preserve #4184 identical shared RES07 selector, recheck then-current receiver preimages and dependency inventory, and use existing PRs with normal expected-head reception. The composition is a reproducible snapshot only. Product source/installed matrix currently omits the three subtitle suite paths; coordinate additive coverage with #4167, retaining its original selector additions, and first establish actual full source/installed compatibility. Do not mark D07-A/B/C or final release DONE based on this evidence.
