# Installed Hy-MT3 long-document flow: actual Windows PASS

The complete ordinary EN↔UK translation flow passed on a fresh source-built Windows installation in [run 47211456501, job 144629650850](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47211456501/job/144629650850). The actual application source is `7244551aecb0d0bb32792c63ffa5f1738a0d3a4c`, tree `0c6388b7b069b8ae7b3dc1cf812ad5dcd5a988d0`; the control commit is `c886e7021527d247d87379931fcc353375005c1e`. All 17 recorded job steps succeeded.

This evidence covers the actual installed `TranslationService`, its saved jobs, pause/reopen/resume, the unchanged full original document fixtures, real Hy-MT3 inference and six saved export files for each direction. It is a complementary public source-built installation. It does not claim that Hy-MT3 ran inside a received private delivery ZIP.

## Observed results

| Check | Actual result |
|---|---|
| EN→UK source | 7,337 characters; SHA256 `4641459518e2842cb59755106fed8c81fecce1fedebfe375a15b445e12dbd8d9` |
| UK→EN source | 6,854 characters; SHA256 `996e2f879d67db9f404412ce66810ebb91bc5d1f6f827971d3a78ea779c9ec60` |
| Application requests | 18 EN→UK + 27 UK→EN = 45 completed POST requests |
| Native requests | 136 completed: one properties request and 45 each of template, tokenization and completion |
| Completion admission | All 45 reached EOS without truncation; exact native output equals the delivered application text |
| Request size | At most 510 UTF-8 bytes EN→UK and 507 bytes UK→EN |
| Longest request | 187.844 seconds; unchanged 600-second request limit |
| Pause and resume | One accepted provider receipt before each pause; actual reopen/resume and completed-job no-repeat assertions passed |
| Saved files | `original.txt`, `translated.txt`, `bilingual.txt`, `structured-translation.json`, `structured-bilingual.html`, `translation.narration.json`, each direction; provenance retained separately |
| Installed identity | 456 application + 15 bootstrap Python files = 471 exact installed files; imports resolved from the fresh `.venv` |
| Source and payload integrity | Four identical complete 3,767-file source snapshots; original acquisition and bundle inventories unchanged |
| Cleanup | Native handle settled, owned families quiescent, bridge stopped; all 29 owned firewall rules removed and original profiles restored |

The ordinary service command took 4,515.343 seconds (about 75 minutes). The direction receipts report 2,678.343 seconds EN→UK and 1,813.297 seconds UK→EN. These are observed times on this hosted two-CPU machine, not performance promises. The native process retained its configured two-CPU affinity, one-process Job and 12-GiB memory cap. The cap is not a measured peak-memory value. The existing 10-GiB available-RAM admission, disk admission, model pins, sampling, request deadline and 6,600-second whole-service deadline remained in force.

## Original evidence and independent checks

[`acceptance.json`](acceptance.json) records the bounded outcome. [`independent-positive-readback.json`](independent-positive-readback.json) and [`root-review.json`](root-review.json) record separate readbacks of the actual originals. The root review has immutable Git blob `cec3246fe736d5048d9268326f7017e5c0cccf07`.

The original Actions artifact is ID `15784387022`, 1,494,498 bytes, SHA256 `ca8debf1100a32821381b64a5ddf71731f58f1a22175b773d5925debc4d5533d`. Its 413 regular UTF-8 members expand to 5,309,903 bytes. Every member CRC, length and SHA256 was checked; the 412-member producer retention inventory and the separate retention file were preserved. The original full job log is retained as [`original-job.log`](original-job.log), 77,265 bytes, SHA256 `e25e28f98b163792fbca6d92cb704a37aaa4f471a10a22be55f86fdf881c674b`.

All 413 originals are retained losslessly in nine `originals/texts-*.jsonl` containers. Identical content is stored once with every original path listed; all four complete source snapshot names are preserved. [`original-texts-index.json`](original-texts-index.json) binds every path, byte length and SHA256. JSON escaping preserves original CRLF/LF and Unicode bytes. [`reconstruction.json`](reconstruction.json) records byte-for-byte reconstruction against the actual ZIP. No original is summarized, normalized or discarded by this representation.

The standalone reader performs no imports from the application, network access, extraction, HTML rendering or model work:

```text
python -I -B verify_originals.py
python -I -B verify_originals.py --zip original-artifact.zip
```

The local archive reader initially refused the two successful `.html` exports because its failure-artifact suffix list omitted HTML. The already executed producer explicitly retained HTML. The initial refusal, old reader, corrected reader and one-line suffix diff are preserved. This alignment changed only local readback; it changed no product code, job, request or acceptance assertion, and caused no model rerun.

## Failure closure and compatibility

The initial `c60` failure and observed `25c` failure remain on proof commit `72acb1358f72c0397cfe4680bfbea9b0b413a89b`. The observed old request was 4,498 characters and reached the unchanged 600-second native bound while the owned server remained alive. New jobs for the exact Hy family use saved schema 6 and deterministic pieces of at most 512 UTF-8 bytes, preserving boundary whitespace as literal pieces. Historical schema-4 boundaries and other provider behavior remain unchanged. The full long-document fixtures were retained. The dual-OS compatibility gate independently passed all 220 cases per OS before this positive run; no old failure is relabeled as success.

[`source-parity/PARITY.md`](source-parity/PARITY.md) and its [`verified-inputs.json`](source-parity/verified-inputs.json) compare the actual public install controls with the private build inputs. They share the same builder, 55 base dependency pins, SBOM, physical CPython 3.11.18 archive, installer, Hy helper, bridge and model lock. The private payload intentionally adds optional components absent from this minimal public bundle.

The complete source-map addenda establish applicability to `a6e0e74c8ad73bd01f7e9d48de7d7933f6bee333` and then `501fd6ebb2c8c5c6132e22a2c8a554326dfcd550` (tree `762020e5935c17460b2f0484e16ec56d39b9cb23`). All 525 application source files, 22 bootstrap files, 130 packaging files and all 12 shared inputs remain byte-identical to the actual tested source. The later changes concern tests and documentation; the final shipped guide text can differ. Actual execution remains attributed to `724455`, and neither outer archive equality nor private-ZIP Hy execution is claimed.

## Language-quality scope

This is operational acceptance, not a new linguistic-quality verdict. The 96-case model corpus was not repeated. The existing scoped machine-translation decision `ac3e611c5c7724fa7bf70bc2ee59289e78cbc2c1` retains its known errors and editorial-review guidance. Names, ambiguous words and terminology still need comparison with the retained original before publication. Autonomous or certified translation is not claimed. Generic API-probe fields that do not attest weights or server egress are preserved exactly; the independent outer held-file, native-owner and firewall evidence is recorded separately.
