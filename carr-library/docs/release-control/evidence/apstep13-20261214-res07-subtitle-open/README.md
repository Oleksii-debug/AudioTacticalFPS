# APSTEP 13 — subtitle Open authority

Proof archive contains the actual old-data fixture, local positive/negative logs, exact harness prefix and module inventory. SHA identities are in receipt.json. This is bounded source/controller/ordinary saved-file proof, not native installed or acoustic acceptance.

Reproduction in a fresh Linux environment with CPython 3.13.5 and pytest 9.0.2:

1. Download original historical wheel artifact https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49194582904/artifacts/16712115607, verify its archive and wheel hashes in receipt.json, extract the inner wheel to /tmp/res-apstep13/baseline. Copy the extracted wheel to /tmp/res-apstep13/patched.
2. Extract proof.zip into /tmp/res-apstep13; place its old.json at /tmp/res-apstep12/old.json.
3. Obtain the exact source at commit fadf10fa62fa978c69b634f4898deb6853bab947, replacing only patched/carr_library/ui/transcription_subtitle_editor.py; verify its SHA256.
4. Obtain test append from the exact difference between baseline and candidate versions of carr-library/tests/ui/test_transcription_subtitle_editor.py (blob bd09cb82262939c4f2ebda9ab5b20a961bd8acbc). Concatenate harness-prefix.py.txt and that append with its first two LF bytes removed. Verify resulting test_open_regressions.py SHA256 from receipt.json.
5. In /tmp/res-apstep13 execute both variants:

```sh
for v in baseline patched; do
  PYTHONPATH=/tmp/res-apstep13/$v PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q test_open_regressions.py --tb=short > "$v-replay.log" 2>&1
  echo "$v exit=$?"
done
```

Expected 3 PASS / 14 FAIL before and 17 PASS / 0 FAIL after. Preserve negative results. The actual dependency recording run separately produced 17 PASS and all 21 source modules match the PR's non-truncated source tree. No native wx, physical NVDA, actual ASR or whole-direction acceptance inferred. Use existing run 49212020199 before reception; no duplicate gate.
