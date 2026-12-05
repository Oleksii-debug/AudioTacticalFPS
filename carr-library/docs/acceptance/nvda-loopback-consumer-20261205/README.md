# Exact owned loopback cleanup admission — inactive consumer

Status: **DONE for this finite consumer correction.** This is an inactive control template and its original portable evidence. Final owner artifact admission, producer binding and actual installed NVDA execution remain separate required gates.

## Published identity

- Code commit: `cc0d1a5f9b6eabd77e519c870164fdc23b641a28`.
- Sole parent: `92f750705f0190521e3182e9aa73e8c128400f3c`.
- Root tree: `1aaa72311fab2cb1f6ed9752a4240ceb05456772`.
- Inactive branch: `docs/nvda-loopback-cleanup-consumer-443a133d-20261205`.
- The only changed path is `.github/workflows/resonance-owner-wheel-nvda.yml`, blob `6e44fedb6ff2158aea5c25ecf295cb571c517356`, 57,176 bytes, SHA256 `443a133d973c4eec679bc2da18e938c487ce926b01c07307ef3a79c6d57b9fc6`.
- The second control, `.github/scripts/admit_owner_nvda_wheel.py`, remains byte-identical: SHA256 `c91f4d1503c66dc3f80dec128a2a758e6a9be19c24a88b6e4e2199d613779ec1`.

Both complete remote control files were read back and compared with the reviewed local bytes. `publication-review.json` records that verification. No active consumer or producer ref was moved. All seven producer/cohort bindings remain unbound and `SOURCE_EXPECTATIONS` remains `None`.

## Concrete defect and correction

The accepted native preparation successor `1d6a9190f1b7dcbbec0b37fec18b8b9c6046e6c8` adds a durable Registry64 ownership journal. Successful cleanup legitimately changes its `cleanup` field from `NOT_RUN` to `PASS` and fills `cleanup_verified_absent` with the reverse order of the confirmed owned keys. The previous consumer compared this entire nested journal without allowing those two exact transitions, rejecting a successful cleanup.

The correction changes only `require_cleanup_receipt`. A valid prepared journal is mandatory. It checks the exact hive, Registry64 view, preferred and fallback paths, DWORD name/type/value, absent original configuration, ownership flags, confirmed created-key sequence, no pending mutation, prepared status, and successful readback before the first device install. Both valid parent cases are covered: a newly owned parent plus Cable key, or only a Cable key under an existing parent.

The completed journal must have `cleanup=PASS`, `cleanup_error=None`, and precisely the reverse confirmed-key absence sequence. Only those two permitted transition values are restored in a fresh dictionary for comparison. Canonical JSON comparison preserves every remaining journal field and its JSON type. The original top-level receipt, device, run, attempt, work-directory and executable checks remain. Neither input receipt is modified. Missing journals, incomplete or failed cleanup, foreign or extra keys, wrong order, pending mutations, changed immutable data and Boolean/integer substitutions are refused.

## Actual `RegistryKey.FromHandle` name

The exact native helper returns `RegistryKey.FromHandle(handle, RegistryView.Registry64)`, and its readback records `$key.Name`. That factory does not reconstruct the full path: the .NET constructor initializes the name to an empty string, and the getter returns it. The final validator therefore requires exactly an empty `readback.key`; it also independently requires all of the explicit native hive/path/view/value identity above. It does not accept an arbitrary or fabricated full name.

Primary sources independently inspected by the reviewers:

- [.NET Framework RegistryKey source](https://github.com/microsoft/referencesource/blob/main/mscorlib/microsoft/win32/registrykey.cs), exact reviewed blob `0d1331ed759d19b2661883fc6a214999a93a1321`: constructor delegation/empty-name initialization, `FromHandle` construction, and `Name` getter.
- [Current Microsoft RegistryKey source](https://source.dot.net/Microsoft.Win32.Registry/Microsoft/Win32/RegistryKey.cs.html), same factory and empty-name behavior.

This is a source-based contract review, not a local Windows registry execution. The original native preparation source remains unchanged by this consumer correction.

## Original execution and preservation

All portable executions used isolated CPython 3.11.18 with `-I -B`. No Windows, audio playback, product import qualification, wheel rebuild or native run was launched by this correction.

| Retained check | Actual result | Meaning |
| --- | --- | --- |
| Initial old d67 validator with the added ownership-journal fixture | 31 PASS / 1 FAIL | Reproduces rejection of the legitimate nested cleanup transition; original log retained. |
| Correctly empty `FromHandle` name against the intermediate full-name candidate | 31 PASS / 1 FAIL | Reproduces the independent review finding; candidate and original log retained. |
| Boolean/integer changes against the intermediate ordinary dictionary comparison | 1 test / 7 failing subcases | Proves equality alone could hide changed JSON types; exact candidate and original log retained. |
| Final existing complete 32-case validator module | 32 PASS | All original negative cases and assertions remain. |
| Final focused cleanup-transition module | 7 PASS with finite subcases | Covers both parent shapes, unchanged inputs, missing journals, failed/incomplete transitions, exact reverse ownership, immutable fields, invalid mirrored preparation and JSON type changes. |

The final existing test module changes only setup data to include the real new journal. An exact inverse restores the original file. All eleven explicit original test-method ASTs, all original assertion-call ASTs, the unchanged dynamic refusal factory and its twenty-one-case input table are preserved. No assertion, adverse result or existing case was removed. Intermediate successful candidates are historical evidence only and are not the published final workflow.

`final-execution.json` binds the final commands, test bytes, extracted validator bytes and original log hashes. `preparation-review.json` records the fixture and workflow inverses. `structure-review.json` confirms that the only changed Python node is the cleanup function, every other node is identical, and all eight embedded Python bodies compile. The complete original workflow is recovered byte-for-byte by reversing that one function. PowerShell, all owner/wheel/B/I/installed gates, complete source selection, actual speech, endpoint binding, ten-packet/nonzero requirements, 180-second/64-MiB capture limits and owned shutdown remain unchanged.

The root independently accepted the complete final diff and negative cases. The separate 39 original admission-helper checks were not repeated because that helper and every calling admission input are unchanged by this delta.

## Reproduction

Run the retained scripts with a Python 3.11 environment containing PyYAML for structural checks:

```text
python -I -B validation/test_installed_pcm_consumer_validator.py
python -I -B validation/test_loopback_cleanup_transition.py
python -I -B verify_cleanup_transition.py
```

`prepare_cleanup_transition.py` also records how the final files were derived from the exact previous controls and fixture; its original external paths identify the retained workspace inputs. The archive contains copies of those inputs, generated files, exact patch and all red/green logs, so no remote rebuild is required to inspect the correction.

## Remaining delivery boundary

The final consumer is still exactly two controls to be bound directly above the admitted successful owner. This proof does not admit an owner artifact or convert original native failures to success. The existing native executor owns run `47524579786` on exact `1d6a9190f1b7dcbbec0b37fec18b8b9c6046e6c8`; its actual terminal reader/research/PCM/cleanup evidence is admitted separately. No screenshots or private engine metadata are included.
