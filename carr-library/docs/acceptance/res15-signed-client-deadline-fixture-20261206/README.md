# Signed-client deadline fixture: original evidence and accepted correction

This package preserves the single original current-f921 Windows failure and the two completed local whole-module executions used for [source PR2555](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2555). It is an evidence-only child of source commit **c346ed5e60f29b858017bc7f2c16b17cae248831**; it does not change the tested source, selectors, workflows or producer controls.

## Exact source and correction

- Base source: **f9217cfcffeeb334183ad1d571b83bb01010f947**, root tree **2818afbbbae786ccfe74806a87159ea213df5cd1**.
- Source-only candidate: **c346ed5e60f29b858017bc7f2c16b17cae248831**, sole parent f9217cfc, tested root tree **0484a8dfcc802f413df9be7f2c2919e4801fcc61**.
- Sole modified path: `carr-library/tests/security/test_independent_review_boundaries.py`, **+7/-4**, blob **0b2a6b987947d7c9b43de8af03082cc69c1084e3 → 529ba909201701dd2eba89225b987bd092c21a06**.
- Candidate file SHA-256: **273935609be221b1707b00964eb6bca09271c5d67e914c2c5ae130d765890b2d**.
- Coordination: [claim7448270138](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7448270138).

The deadline variant alone replaces the `refresh` module's `time` binding with a test-local monotonic proxy. Time stays fixed until the real `BarrierAnchor.load()` event is observed, then advances by0.07 seconds before the barrier is released. The shared standard-library clock and threading/pytest wait clocks are unchanged. The close variant uses the original clock.

All five case IDs, test names/decorators and ten assertion ASTs are preserved. The real barrier, existing wait bounds, finally-release, join, close cleanup, not-running assertion, anchor sequence1 and exact original-envelope assertion remain. The patch has an exact byte inverse.

Production `refresh.py` remains **0deaf234c3e591c4eda9f809025ce51e1f84103a**; `entitlements.py` remains **3d6b136c4d18e58bbd3e53baf0e9d45ac4a50224**. Every other tracked source file is unchanged.

## Original Windows result remains a failure

Run **47583231062**, attempt1, Windows job **145874303587**, head **f9217cfcffeeb334183ad1d571b83bb01010f947** completed the signed-client selection with **11 modules:10 passing /1 failing**, sum **232 PASS /1 FAIL /0 SKIP**.

The sole failed case was:

`tests/security/test_independent_review_boundaries.py::test_renewal_cannot_advance_anchor_after_stop_during_local_acceptance[deadline]`

It failed at test line100, `assert entered.wait(1)`, before its protected-state assertions. The five-case module had **4 PASS /1 FAIL /0 SKIP**. Native desktop installation, Credential Manager and installed signed-status/permission-review workflow steps6–8 were skipped after the failure; those are not skipped cases in the completed suite. The Linux sibling145874303362 retains its separate success metadata.

The original log was captured once. Its **112873 bytes**, UTF-8 BOM,1043CRLF and terminal newline are retained unchanged; SHA-256 **f36165f5d436cb030c8ddab76a4a038163cbced7daa9551c74151a56020fde31**. Primary exact-run/job responses and the capture receipt are included. No artifact download or native rerun was performed.

The source uses a real50ms monotonic deadline before schedule save, transport and local acceptance. Safe expiry can occur before the test's required entry event. The original does not record which pre-entry branch actually ran, and it does not demonstrate anchor advancement or a runtime safety defect. This distinct fixture failure is separate from the planning PR2544 and attestation PR2545 corrections.

## Actual local qualification

The unchanged strict driver **31dc0af937c946d2cca84ba129e4897b1713968d** ran the whole existing module in source mode on Linux CPython3.12.16, using:

`python -B scripts/ci_check.py --jobs 2 tests/security/test_independent_review_boundaries.py`

Actual results:

- **Baseline:5 PASS /0 FAIL /0 ERROR /0 SKIP, exit0**, elapsed0.624502897seconds.
- **Fixed:5 PASS /0 FAIL /0 ERROR /0 SKIP, exit0**, elapsed0.571945667seconds.

The Linux baseline passed. It is not rewritten as4/1 or substituted for the original Windows result. The fixed local result is not a new Windows, installed or full-product PASS.

Both runs contain the same five unique ordered JUnit identities. All6130 tracked inputs are byte-identical before/after each execution. The only difference between the two input maps is the one fixture. Complete stdout, stderr, environment, both input maps, original JUnit, case rows and execution receipts are retained for each run. A passive external read-only descriptor retained the original XML after the driver's normal cleanup; there were no driver hooks or policy changes.

Candidate receipt SHA-256: **a42ec88cbeb71b24c092bd3a01455a0a169eac76824e3dedca1e1bfb9ea4c15a**.

- Baseline execution receipt: **dc56657d658a123ff0791f6ab9ec1f061b2182cfaa288cb69d47e2ffdc4b5fee**.
- Fixed execution receipt: **427e1a59ef69b4c18f38800ff45e9b5b02ed2c50e80b5a85c48bbc318ddfe353**.
- Baseline JUnit: **3813cfcb03335b0dbe5edb90fa82b2881b6ae82853e21e60b580b2d51c96fa34**.
- Fixed JUnit: **9c46d93068ffa12c1d78f0837e9da2d280a44276966c5e538e3973568e963cb6**.

The assigned independent reviewer accepted the exact source semantics and independently parsed both original XMLs, logs, receipts, hashes and all input maps without rerunning tests. Its collaboration-message provenance is retained in `fixture-qualification/independent-review.json`. The original candidate receipt and initial publication response retain their historical pre-publication/review status fields unchanged.

## Archive contents and integrity

The archive has **38 members /9098990 uncompressed bytes**. It contains original failure metadata/log, exact relevant source snapshots, the finite diagnosis, original qualification evidence, candidate/diff, execution harness and source publication/readback responses. The entire source checkout is not duplicated; complete input identities and their immutable Git source are recorded.

`original-evidence.zip.base64` is standard Base64 with one trailingLF:

- Decoded ZIP: **2174813 bytes**, SHA-256 **78b25077c1cdbdef747f9733953d2039504a87bdc2371cd232633996e0daf2fa**.
- Encoded file: **2899753 bytes**, SHA-256 **1c4d93231387c59b01aa1227044238673d580e2c503246f03ec963c3c2f72ad8**.

`archive-manifest.json` records every member's exact length and SHA-256. To decode and verify:

```python
from pathlib import Path
import base64, hashlib

encoded = Path("original-evidence.zip.base64").read_bytes()
assert hashlib.sha256(encoded).hexdigest() == "1c4d93231387c59b01aa1227044238673d580e2c503246f03ec963c3c2f72ad8"
archive = base64.b64decode(encoded)
assert hashlib.sha256(archive).hexdigest() == "78b25077c1cdbdef747f9733953d2039504a87bdc2371cd232633996e0daf2fa"
Path("original-evidence.zip").write_bytes(archive)
```

This optional archival publication follows the ready source handoff. It adds no receiving gate, source correction, qualification, selected case, workflow activation or target, and does not advance source/owner/consumer refs.
