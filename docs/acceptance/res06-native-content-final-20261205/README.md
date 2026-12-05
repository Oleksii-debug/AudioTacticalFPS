# RES06 native artifact content authority — accepted source scope

Reviewed product source: `6bc7d26ba361dc32223f0aab80c1cccc01a47ed1`, sole parent `70fb26ae2cac8bca0a3583f19dc70c360cf1db37`, tree `558191f93f35418b42ceee529460539da3ec8fbb`. Local `13c7cb2294ed870d8cf77f6992d8cba6044e3786` has exactly the same tree. Only three source/test paths differ from the parent:

- `carr-library/src/carr_library/assistant/service.py`
- `carr-library/tests/assistant/test_res06_artifact_receipts.py`
- `carr-library/tests/assistant/test_res06_cross_receipt.py`

## Corrected boundary

The actual owner995 failure showed that the final callback could change artifact bytes after the digest had returned without the final metadata checks rejecting them. Native numeric ChangeTime values were not retained, so this packet makes no claim about measured timestamp values. A deterministic equal-metadata regression demonstrates why metadata alone cannot authorize final acceptance.

The service now holds the existing Windows write-excluding reader before the first byte-budget stat and through initial hashing. It releases that reader before the final external callback, then compares a second bounded digest with the original checksum. The final pass admits only the original size plus one EOF probe and uses the existing pure Stop query for deadline, durable pause/cancel and direct Event cancellation. It does not invoke an arbitrary observer after the final content boundary. At most two payload readers are held during initial admission and one during the final pass; handles are not retained across the inventory. The additional content pass remains interruptible at the existing 1 MiB read boundary.

The first native attempt, source1dea/control05c8, correctly refused writes but exposed two Windows error representations: `os.replace` returned WinError5, while `Path.write_bytes` returned CRT EACCES without a `winerror`. The four original RuntimeError/ValueError assertions rejected those still-raw permission errors. The final correction normalizes only those observed errors from `regular_file(path)` while the read authority is already acquired. It chains the original error and preserves pre-open ACL failures, other error codes, original Stop priority, cleanup errors and final-content PermissionErrors. Existing WinError32/33 handling is unchanged. Both test files are byte-identical to source1dea; no assertion, case ID or skip policy was weakened.

The original failed native attempt is retained as **103 PASS / 4 FAIL / 0 SKIP**, including all four primary failure traces. The separate review-only error checks retain their actual **15 PASS / 2 FAIL → 17 PASS** originals and exercise the nonmatching, pre-open, POSIX, Stop, cleanup and final-content boundaries.

## Actual Windows proof

[Run47543024322](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47543024322), attempt1, job145745324881, Windows2022 / CPython3.11.9, completed successfully with all nine job steps successful.

| Complete selected module | Actual final result |
| --- | ---: |
| Artifact receipts | 71 PASS, 0 FAIL, 0 SKIP |
| Cross-receipt preservation | 17 PASS, 0 FAIL, 0 SKIP |
| Execution deadline | 9 PASS, 0 FAIL, 0 SKIP |
| Resume control ownership | 10 PASS, 0 FAIL, 0 SKIP |
| Total | **107 PASS, 0 FAIL, 0 SKIP** |

The red phase uses exact original owner995 runtime bytes. Only the complete mutation-test function is taken from the final test file; the other original helper/test bytes and all 71 case IDs remain unchanged. This explicit inverse-verified overlay avoids passing the new pure-Stop helper API to the old runtime. Its actual native result is **70 PASS / 1 expected FAIL / 0 SKIP**, at the frozen-metadata pre-open mutation. The complete final 71-node file then passes, including the final equal-metadata checksum and pure-Stop regressions.

Original artifact15942845102 is **55,989 B**, 15 members, SHA256 `2bcb8d53fcd364340457b0d1494084219eb59dd1e862374cfa6eecd1f0c3e51d`. Admission checked original API source/run/attempt/job identity, digest and size, all member CRCs, raw outcome lines and strict-driver counts, all original owner995 71 IDs, all 570 baseline Git-file hashes, the explicit one-function overlay, three source pins and source-only import origins. Root independently admitted the original native result and exact control graph; both hash-bound review records are included.

Qualification control `f5b4815c0dcba4f12559cbe314f4022dee60a2c4` is a sole child of the reviewed source and changes only `.github/workflows/res06-composed-source.yml`. Compared with the failed05c8 control, only the actual source SHA and service content SHA were substituted. The byte inverse preserves every runner, dependency, driver, selector, fixture, fetch-depth and deadline byte. The qualification workflow is not part of final product-source intake.

## Retained evidence and limits

`native-content-authority-proof.zip` contains 45 members: both unmodified original native artifact ZIPs, original run/jobs/artifact API responses and decoded job logs, code and exact pin reviews, red/green originals, the finite access-error checks, the final qualification recipe and independent native admissions. `proof-members.json` records every bundled input hash. `evidence-index.json` binds the outer archive bytes and SHA256.

The original owner995 failure remains durably available in [its immutable packet](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/8be47a10f6354d3912ecce31217b1731b1607371/docs/acceptance/final-owner-995d-failure-20261205). The earlier successful native43fb proof and subsequent owner995/05c8 failures remain historical facts; this packet provides the actual corrected successor proof.

This closes the exact native **source** content-authority scope. It does not establish a successful final owner build, installed-wheel owner acceptance, NVDA consumer, private join or product delivery. No models were executed. Only the dedicated native qualification branch was activated; canonical owner, PR, consumer and private refs were not moved by this proof.

The separate `reviewed-source-delta.admitted.json` is root’s final three-path source admission, SHA256 `35f41c52dd90ac3e824b90ebb816ce4d35e09bf5a79a6d43714863eeb438b0fe`. It was added after the evidence archive was sealed; the original 45-member archive remains unchanged.
