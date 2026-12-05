# Final assistant/indexing routes: actual Windows source admission

## DONE — 568 unique cases on exact df697 product bytes

[Original Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47568852451/job/145826767488) completed successfully on `windows-2022`, Python **3.11.9**, pytest **9.0.2**.

The original artifact attests diagnostic control **`251b0758cecdff799e7921a1883e8ed8621ca38e`**, tree **`d9411a44d0225323bd9db2a100c1b86678d3d463`**. Its sole parent is accepted receiver **`df697458bb960b8977c3b995e2df5270b8b117dd`**, tree **`69dcd20e69ada5f19d1f834724063b47a9e8a813`**.

Independent Git-tree readback verifies that both commits have the same complete `carr-library` subtree, **`cfe656eee3bcbe0468dda11d5fd4399960eab77f`**. The control changes only one workflow file by adding ten affected complete modules. Product bytes, dependency policy, strict outcomes, deadlines, loopback isolation and the existing owner controls retain their original scope.

## Primary execution reconciliation

| Actual Windows selection | Whole modules | Passed | Failed / skipped |
| --- | ---: | ---: | ---: |
| Offline source contracts | 23 | 548 | 0 / 0 |
| Explicit numeric-loopback fixture | 1 | 20 | 0 / 0 |
| Total | **24** | **568** | **0 / 0** |

Both original logs end with successful strict suite footers. Every strict pytest exit code is zero. Parsing the original ZIP members independently yields **568 distinct executed node IDs**, with no duplicate ID across the two logs. The number of individual PASS IDs equals the strict receipt for **each** of the 24 complete modules.

The language subset is **57** cases: catalog32 + UI14 + boundary11. The later three late-cancellation cases and UI17 belong to their separate combined-source qualification.

### Why the first simple regex found 565

Three short IDs in `tests/test_res06_effect_handoff.py` have alignment padding between `PASSED` and the progress bracket:

- `test_defaults`
- `test_master_target`
- `test_cancel_at_entry`

A regex that required exactly one space after `PASSED` omitted these three lines. Accepting horizontal whitespace recovers all 568 IDs. No missing execution or carriage-return parameter name was involved.

The byte-preserving parser operates on each ZIP member's UTF-8 text with:

```python
r"^(tests/[^\r\n]+?)[ \t]+PASSED[ \t]+\[[ \t]*\d+%\]\r?$"
```

`node-id-reconciliation.json` retains all ordered IDs, the parser expression, all strict suite rows, per-module count agreement and the three padded IDs. This is analysis of original execution records; no test was rerun for admission.

## Original evidence and hashes

The original artifact was reused without another download or repacking:

- Artifact ID **15955597065**.
- Original file: `original-artifact.zip`, **15,468 bytes**.
- SHA-256: `94588be3739f752105e8bf7748aa5953a18600cfc4adebf3c64fd63f3391e1b7`.
- All **five** members pass CRC validation.
- Original `tested-commit.txt` and `tested-tree.txt` match the control identity above.

Its members are the original offline and loopback stdout, dependency inventory and the two tested-source identity files. `artifact-member-manifest.json` records each member's exact size, CRC32 and SHA-256.

A fresh complete GitHub API job log is also preserved as `windows-job-145826767488-api.log`: **182074 bytes**, SHA-256 `853b1d721180a9cbace676a3966dcbd684be08389ddda9e6a735f05607b6adda`. UTF-8 BOM and original line endings are retained. The earlier LF-normalized working copy is not used as primary evidence. The original ZIP remains the primary byte-exact archive.

`admission.json`, `source-binding.json` and `workflow-metadata.json` retain the derived acceptance, exact Git identity comparison and observed GitHub status. `SHA256SUMS` binds all retained files.

## Distinct source executions and remaining acceptance

This Windows568 result is tied to df697 product bytes and control251b. The prior exact-df Linux358 result and the separately executed merged-`5fe2441` Linux358 result keep their own source identities. Their overlapping cases are **not summed** with Windows568.

At this admission readback, Linux sibling job `145826767694` remained queued. Installed execution, native GUI/NVDA, physical devices, model quality and subsequent final-product compositions retain their separate acceptance status. This source job supplies no installed or blanket later-product PASS.

This evidence-only branch changes no runtime or workflow, creates no owner control and starts no CI.
