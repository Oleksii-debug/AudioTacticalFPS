# Addendum: current f921 Reader failure and received fixture correction

The original Windows RES02 run [47583231071](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47583231071),
attempt 1, job `145872253118`, remains **FAILURE** at exact source
`f9217cfcffeeb334183ad1d571b83bb01010f947`. Its retained original artifact is
`15960977700`: 171,797 bytes, SHA256
`e3d64d388d866e1376f47ba77751f32db1f60254eacb043f912372b2ebc7afda`.

The unchanged diagnosis confirms that the integrity cohort completed 16 modules
with 15 passing and one rejected, and the reader cohort completed 56 modules
with 55 passing and the same module rejected. Both failures are exclusively the
same 256 shifted-offset fixture IDs. They match the already qualified baseline;
they are not 512 distinct failures. No additional adverse module, case, or skip
was found. Other successful source/native outcomes retain their f921 identity.

The one-keyword correction in [PR2545](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2545),
fixture blob `05080ec153b7458ad17c659a51556246d72b09f5`, was received at merge
`e6779df021e53c6b85315e7c269cf039ed415663` and is present in the selected combined
source [8ad6aaa133e2c3659032ac4ddb28f17471a8119f](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/8ad6aaa133e2c3659032ac4ddb28f17471a8119f).
The included independent source review verifies its exact three-fixture
receiving ancestry and preserved production/control inputs. The previously
retained local whole-module qualification remains 1,403 PASS with unchanged
assertions and case IDs; this addendum makes no new Windows or product PASS claim.

## Exact retained files

| File | SHA256 |
|---|---|
| `original-evidence.zip` | `e3d64d388d866e1376f47ba77751f32db1f60254eacb043f912372b2ebc7afda` |
| `diagnosis.json` | `ca66f1c541f4c495a4981a2832e32c999f215006825915c50da39076c4775605` |
| `independent-selected-source-review.json` | `7e911a4faca62135a29102fa24f035e8be81f7836df2f02105cdab20d09fba28` |

This evidence branch still contains historical f921 source plus documentation
only. The preceding 27-member archive and every prior file remain byte-identical.
The addendum adds four evidence files, with no test execution, download, capture,
source/ref advance, collector, owner activation, or new receiving gate.
