# RES-02 — фактична двомовна читалка OmniVoice, 2026-12-06

DONE: окреме приймання зареєстрованого локального голосу OmniVoice CPU AVX2, синтетична англомовна референсна фраза, один профіль, цільові мови en та uk.

- Product base: `e790b57029b2b2f6f97db1a63d2f6e80cf954615`.
- Exact executed source: `2055cf8c3a721f1f3ae2548a1f6e1a3f31db2471`. Three diagnostic additions only, confirmed by the workflow: the probe, previously pinned catalog, and CI-only workflow.
- [Windows 2022 run 47660470906](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47660470906), [job 146116595776](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47660470906/job/146116595776), completed success at 14:31 UTC.
- [Original artifact 15993245180](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47660470906/artifacts/15993245180), 8856 bytes, SHA-256 `5bdb948012cf23ba7448abf7f4ca70200b551237ff6879429d943b0f622640f7`. Independently downloaded: digest matched the job log; ZIP CRC passed, four JSON members, no audio. The archive is the primary receipt, not a released package.
- Runtime digest: `e49a8fac70765600f5c8dc2765c74110ae302061a13ec0db19e62ba9dc061a8a`; adapter `kx47-omnivoice-4`; voice `local-8bc91b685beebf292f1e708fdb099c03:voice` (synthetic diagnostic profile only). LangID 1.1.6 / NumPy 2.3.5. Physical inventory 646 declared catalog codes does NOT mean verified language coverage.
- Native DLL SHA-256 `6b230d7dcdcbcb2cbef01bd340a62d544c4a17a40d91be35be07036db9a15f65`.
- Exact reference catalog blob `08c21639a6fba927c7116e6fdd9af4570adb1bd7`; SHA-256 `0dd1fe85553a32c7b303740065186e64941ea7571ad49c2708ca8c0aaa603a27`. This is a diagnostic input, not a new product-distributed catalog.
- Exact probe blob `01ada6b3d815a7c0e0dc6064048d9aefe34f7861`.

## Observed results

| Scenario | Verdict | Frames |
|---|---|---:|
| Missing voice | PASS; no PCM or cursor advance | — |
| Unsupported language | PASS; no PCM or cursor advance | — |
| Unassigned automatic language | PASS; no PCM or cursor advance | — |
| English, incomplete playback acknowledgment | PASS | 111840 |
| English retry | PASS | 111840 |
| Reopen and automatic Ukrainian route | PASS | 103680 |
| Explicit Ukrainian route | PASS | 103680 |

All four PCM receipts: mono signed 16-bit, 24000 Hz, complete nonzero samples. The English pair has identical digest `60b9b1a1c375ac963846802f8c0beec8f13d345c91ab46254ea2711eb5729d5f`; the Ukrainian pair has identical digest `dbbe91e8684bbba406d2d6ec05dc1e174f06a7f5ee2e4f4051043847a01ebaab`. Four prepared PCM receipts, two distinct hashes; no claim of four independently computed model outputs from equality alone. Import, retained original, exact source spans, bookmark, durable cursor, reopen, invalidated cursor for edited text and end settlement PASS.

## Reproduction and limits

Use the retained probe with the arguments and pinned inputs in [executed-workflow.yml](executed-workflow.yml); the archived workflow is inert documentation. Execution used Python 3.11, Windows 2022 and the actual registered adapter with the two verified public GGUF files and matching AVX2 artifact. It invoked the probe through runpy with explicit source SHA, toolkit, synthetic reference/transcript, FFmpeg and output paths, and the noncommercial diagnostic authorization flag. Do not copy private reference/profile or user data into CI.

The receiving base `5e06d286a7c9d7539a3696e619421f90b8c0aa76` is ahead of the executed product base. GitHub compare listed 34 changed paths (including jobs, extraction and operation admission), so the prior result cannot be called a full acceptance of the receiving tree. The adapter blob and shared Piper probe blob match directly; no fresh inference is claimed on the receiving base. The exact test source and workflow are retained; no models, binaries, catalog or audio are added by this change.

Physical playback, native keyboard, NVDA, installed desktop and SAPI 4 real voice: NOT_RUN in this test. Listening, voice identity quality and acoustic Ukrainian stress: NOT_DECIDED. Distribution: NOT_CLEARED; weights used only for noncommercial diagnostics. The test acknowledges playback explicitly; it does not play to a device. This is a bounded capability acceptance, not RES-02 or final platform completion.
