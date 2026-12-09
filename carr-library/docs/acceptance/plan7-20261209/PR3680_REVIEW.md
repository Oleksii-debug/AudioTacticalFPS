# Plan 7 optional audio: independent exact-source acceptance

**Verdict: ACCEPTED for the optional transcription and voice-cloning source/native subset at `dc07cd3ff14b9618ddb87d860fe7a4f6a7105da2`.** This does not mark the original whole Plan 7 DONE and does not qualify a subsequently composed receiver commit. No new audio-subset blocker was found in the retained evidence. The receiver must preserve its newer selected-profile, scoped-library, and native-destruction handoff fixes.

Review date: 2026-12-09. Review was read-only: primary GitHub job logs, exact retained artifacts, exact Git source, and independent local receipt/hash/PCM verification. No CI dispatch, model run, vendor call, remote write, or production-file edit was performed by this review.

## Authoritative identity and retained artifacts

- PR: [#3680](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3680).
- Source: [dc07cd3ff14b9618ddb87d860fe7a4f6a7105da2](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/dc07cd3ff14b9618ddb87d860fe7a4f6a7105da2).
- Parent: `9ca13cf1c785953492957e0bb50de2bbb0ef8d4d`.
- Workflow: [48323630382](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323630382).
- Full Git root tree: `bbdf3a601f61aad1d2672bbbdd28312fe250391f`.
- `carr-library/src` tree: `76c0eca931546d35db8ccec700f66003a5adab9a`.

| Job | Job ID | Artifact ID | ZIP bytes | Verified ZIP SHA256 |
| --- | --- | --- | ---: | --- |
| Windows source | [148372628500](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323630382/job/148372628500) | 16297102694 | 45,300 | `015d12ffd06fe9664657aa8ff65c0cc8941e7167ac577f91ed2042fd8b7f739f` |
| Linux source | [148372627843](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323630382/job/148372627843) | 16295311848 | 43,556 | `9480e3d036b0617366c5ba587da51f83b66b2ad5a44caed8d60b19451e1d1fc4` |
| Native English | [148372628457](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323630382/job/148372628457) | 16294784998 | 3,672,366 | `4b199e2c6395cc120626eb04fab2676d9a9bd88af2b115060999231e11c2702e` |
| Native Ukrainian | [148372628374](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323630382/job/148372628374) | 16295182350 | 3,361,677 | `e0695e87a500291e59adccbb2620a7b3af8aaadd18520f96e82a271f3c3d6fba` |

All four jobs completed successfully. The full ZIP digests and sizes were matched to the GitHub artifact records. Every archive's tested commit and source-tree marker matches the identities above. The source-tree marker describes the `carr-library/src` subtree, not the repository root.

The independent verifier reconstructed the complete dc07 Git tree from its locally available parent plus the 13 exact GitHub changed blobs. It recomputed every changed Git blob SHA1 and both Git tree SHA1 values, without modifying the shared repository. It matched all **554 source-file SHA256 values** in both source inventories and every initial and final loaded product-module hash in each native receipt: **3 initial modules and 282 final modules per locale**. Source jobs also check that the source inventory remains unchanged after execution.

Exact changed-file copies are under `source-files/`; their paths and Git blob identities are in `remote-changes.json`. The executable review is `verify_receipts.py`; its completed all-assertions-PASS output is `verification.json`.

## Source results

| Platform | Required suite groups | Passed test cases | Failed | Skipped | Additional actual native Vault cases |
| --- | ---: | ---: | ---: | ---: | ---: |
| Linux | 24 | 741 | 0 | 0 | Not applicable |
| Windows | 24 | 739 | 0 | 0 | 60 passed; zero failures/skips |

Each platform runs 21 provider/UI/probe groups, two owned HTTP loopback groups, and the platform-appropriate owned-publication group. Windows explicitly marks the two POSIX ctime cases not applicable; they are neither counted as passing nor hidden in the skip count. Linux executes all eight owned-publication cases; Windows executes the six portable cases. Windows Vault material is synthetic only.

Audio-specific coverage includes 55 provider-audio cases, 38 audio-task UI cases, 33 native-probe contract cases, and four actual local HTTP upload cases. The source jobs also retain their broader admission, budget, publication, lifecycle, framing, translation, and profile regression groups. Counts were checked against the actual per-suite PASS records and JUnit results, not inferred solely from green workflow badges.

## Actual native task acceptance

Both locales complete **350 native check records with `failures: []`**, using the source application without installing or building a packaged application. The same two task flows execute in each locale:

| Task phase | Observed behavior in both task types and locales |
| --- | --- |
| Rights No | Actual native permission dialog defaults to No. Enter returns to connections with no request, no connection, and no new ledger operation. NVDA announces the actual permission wording. |
| Output chooser cancel | After explicit rights Yes, native selection of the authored WAV and task parameters, Escape from the actual output chooser returns with no dispatch or operation. |
| Final approval No | The actual final review defaults to No. Enter returns without dispatch or output publication. |
| Explicit final Yes | Native focus and confirmation produce exactly one request and one completed ledger operation. The exact raw JSON result is published; the selected source WAV remains byte-identical. |
| Result | The production result control contains the expected localized notice, has focus, and actual NVDA speech includes the result. Voice cloning explicitly reports that provider verification is required. |

The fixture input is an authored half-second 440 Hz tone: 16,000 Hz, mono PCM16, 8,000 frames, 16,044 WAV bytes. Its independently regenerated SHA256 is `c1efe2ceb04499511f3a336877c00731a855bd3dfe334ea01a32fc2f74334ed7`. It contains no user recording or voice.

**Transcription:** the actual owned HTTP request is multipart POST `/v1/audio/transcriptions`, with the exact selected audio bytes, generic upload filename `sample-001.wav`, model `native-synthetic-asr`, JSON response format, language `uk`, and no credential. The exact output is `{"text":"Synthetic native transcription result."}`, SHA256 `ca3f69152e0b3fa2b8931c300c586dca37a69f8c81c7d4b1b8336d150604fcc4`.

**Voice cloning:** the production profile remains the exact official ElevenLabs profile and endpoint. An explicit test-only transport validates its fingerprint, endpoint, capability, route, fields, credential, and payload, then sends only to the owned numerical-loopback peer. The actual multipart route is `/v1/voices/add`; the selected WAV remains exact. The credential is a synthetic record round-tripped through the actual Windows Credential Vault. The exact output is `{"voice_id":"native-fixture-voice","requires_verification":true}`, SHA256 `ab50734ed5c0b5662ab6d58f1cdfecb66b4e09c05530c56bc7b9436341687acf`. It causes no follow-on speech request or automatic retry.

The HTTP peer independently parses the actual multipart bytes with the email multipart parser, checks exact field inventory and binary audio, and rejects duplicate task requests. The probe's socket audit boundary restricts connections and DNS to its owned numerical-loopback peer. Each locale records exactly two allowed connections, two matching peer requests, and two complete zero-estimated-cost ledger operations with the expected response hashes. The ledger contains no recording, transcript text, sample path, voice name, or credential.

## Actual NVDA, transcript, and render capture

The retained run uses pinned NVDA **2026.3.2 with eSpeak**, with actual process and focused-product identity in the speech event records. Its owned executable SHA256 is `23cadc236ad260d237c3ae3e6f2f3a58fc669f8bde6d9529a680a5a921037871`. Each locale has **14 speech assertions**. Every assertion's embedded events was checked against the retained transcript by sequence and full event equality, including eSpeak, the exact owned NVDA PID, the product PID, and the required text.

| Evidence | English | Ukrainian |
| --- | ---: | ---: |
| Product PID | 5140 | 1736 |
| NVDA PID | 2356 | 2708 |
| Transcript records | 631 | 606 |
| WASAPI PCM frames | 1,975,680 | 2,219,040 |
| Raw PCM bytes | 15,805,440 | 17,752,320 |
| WAV bytes | 15,805,520 | 17,752,400 |
| Nonzero samples | 1,762,912 | 1,549,844 |
| Peak absolute sample | 0.7603836059570312 | 0.8056182861328125 |
| Capture packets | 4,116 | 4,623 |
| Timestamp errors | 0 | 0 |

Both actual render captures are 48 kHz stereo float32 through the selected owned endpoint. The independent verifier parsed the RIFF chunks, matched the exact WAVEFORMAT bytes and format hash, recalculated raw PCM/WAV hashes, verified frame and byte counts, checked that every sample is finite, and recounted nonzero samples and peak amplitude. Both captures close their owned resources. The final transcript event is the observer-stopped marker, bound to the same configured endpoint.

| Content SHA256 | English | Ukrainian |
| --- | --- | --- |
| Transcript | `59702509ea992b43cd960cf8d6b1c733e2642b62cd92201504056ee335a2eff4` | `9771d1f0d624256a10bd176b492c68dfa93a4be433ff2738f5a5188dba812733` |
| Raw captured PCM | `6ca4a095ad7f5a21e82edf4c38e7dc04ef9fc7f0af5ca5985a6b4b659ebb6235` | `661092ad53e499f8b90de8006c2e092998cf69328437c75a1605d2516a8b98d6` |
| Retained WAV | `b1ded2deb8674b9199d5c88f81111b3a99e27d8b61476d04d3589daaf829b016` | `3d1fc0a2f95903dcd0497551f76852676833ee1060312448b7d274b5a3638e3c` |

Common source-bound evidence hashes:

- Native audio probe: `f48d643b4553edc0288972c21b6a40eac578e53aa86551da46f12362b21a5b3a`.
- Windows NVDA support: `de593da4ce40b964220d50d30ea2c6f5d4c1c26e81a7f3dd7157a32fa74dafa6`.
- Connections native helper: `e5ba476ea116a41c1c6ad838f640109474c3e409870d8164d479080adbcd71d4`.
- Observer source and copied NVDA global plugin: `664f75ae6755dbf4e55a97ff593830b1575993af37fbe581f51eaeaef461ccec`.
- Copied PCM observer helper: `d52c5807cf46ca3f76b895a2e77c72e05e3d65f7dc9192f664f0ff9bb9085a81`.

## Cleanup and truthful limits

Both native runs end with actual process exit code 0 and a final complete receipt. NVDA receives WM_QUIT on its owned PID window and exits 0 without forced termination while the native main loop remains alive. The owned Windows Vault record is removed. The local peer stops. The source desktop and progress resources retire, including stopping the progress timer. Final desktop cleanup and audio-device cleanup are PASS.

The desktop receipt observes native HWND retirement; its `wx_destroy_identity_observed` field is false. This is disclosed as the native boundary the audio probe actually establishes, not converted into a claim that the separate receiver's exact source-window identity handoff was exercised.

The accepted scope is controlled transport, consent, publication, native UI, actual NVDA speech, and nonzero render capture. It **does not establish** vendor availability, real ASR accuracy, voice-cloning quality or similarity, vendor verification completion, human hearing/intelligibility, physical keyboard operation, speaker/source attribution from mixed PCM, or packaged/installed application behavior. The final review's No/Yes native focus and dispatch gating are exercised; the native speech assertions do not independently read every field of that final review. Source UI cases cover the immutable review values. No additional inference was promoted into native evidence.

## Receiver composition requirement

The donor's `carr-library/src/carr_library/ui/api_connections.py` still contains its inherited translation handoff `EndModal(); wx.CallAfter(show_translation, frame)`. Copying that entire donor file over the receiver would remove newer selected immutable profile, original library, and actual destruction ordering protections. This is a known inherited composition gap, not a newly found audio delta failure.

Preserve the receiver's #3650 selected-profile/scoped-library work and the parent's `ef960f594…` actual-destruction fix when composing audio changes. Qualify the resulting receiver separately under the existing Plan 7 workflow; this dc07 acceptance cannot be relabeled as evidence for another source commit. Preferences, capabilities, composition, and final merge obligations of the whole plan remain with the parent task.
