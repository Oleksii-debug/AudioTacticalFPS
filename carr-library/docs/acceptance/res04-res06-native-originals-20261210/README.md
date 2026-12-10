# D04 and D06 native evidence — 2026-12-10

## D04-B remains open

[Windows run 48502591104](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48502591104) and [original ZIP 16383120465](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48502591104/artifacts/16383120465) at `f694ddc37e13a7ec84042a46f00853646dfa4769` failed. The owned capture endpoint, WinMM index and virtual adapter instance matched exactly. The first actual `waveInOpen` returned 1 before any PCM arrived. A postflight comparison detected a difference in read-only microphone-policy observations; the original qualifier did not preserve its second snapshot. No permission change is attributed to any component. Both players closed and resource reservations were released. The owned loopback registry cleanup passed, but device removal required a reboot (3010), so final cleanup did not pass.

[Diagnostic-only change dad9f59](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/dad9f59f7e63dc8d013cd64f99dafa0c20f6bf8b) preserves both observations and a field diff before the same strict check. Fourteen portable contracts passed locally, including real FFmpeg editing, mixing and export. This does not remedy the native open error or qualify capture. No repeated native run was made in this environment.

The [vendor installation page](https://vb-audio.com/Cable/) calls for reboots in its installer flow. Equivalent readiness after this ephemeral DevCon setup was not established. [Microsoft waveInOpen](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-waveinopen) and [PnPUtil return values](https://learn.microsoft.com/en-us/windows-hardware/drivers/devtest/pnputil-return-values) do not establish the cause of the earlier input failure from the later cleanup result. The next meaningful qualification requires a ready, explicitly supported Windows recording setup and normal microphone authorization. No format, signal, source or cleanup requirement is waived.

## D06: bounded independent review passed

[Run 48501657976](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48501657976) at `f99b4e66fd918c36831285ad04a1ddb5654cf79e` produced [English ZIP 16381556712](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48501657976/artifacts/16381556712) and [Ukrainian ZIP 16381199561](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48501657976/artifacts/16381199561). This is the uninstalled-source director/Studio route, distinct from the separately controlled installed desktop and owner-package runs.

Both native journeys used keyboard automation and eSpeak. Product locales and eSpeak voices were English and Ukrainian respectively; the NVDA UI was English in both. Independent checks reconciled 27 speech assertions per locale to the original synth events and focused product PID; saved/discarded copies and favorite metadata/PCM were rechecked. All 16,777 WASAPI packet digests and all 16,105,920 float samples matched the retained evidence. The endpoint mix alone does not identify the speaking process. There was no production synthesis, model inference, physical keyboard, manual NVDA or listening acceptance.

Adopt this evidence only for the reviewed route. Of 336 imported and supporting source files, 333 were identical on both frozen candidates. The three differences and their out-of-route scope are recorded in the D06 receipt. Do not replace candidate source with the tested branch; that would discard the candidate TXT paragraph-preservation correction. No whole D06, release or product acceptance is asserted.

## Retention

`original-members.json` maps every retained compact original back to the exact archive, byte size, SHA-256 and Git blob. Shared EN/UK members are stored once. Receipts retain measured media and source identities without copying large binary outputs, personal paths or temporary download links. The original Actions artifacts remain subject to their normal expiration.
