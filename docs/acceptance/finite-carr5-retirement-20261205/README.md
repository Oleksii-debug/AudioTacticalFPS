# Finite CARR Windows retirement: five obsolete runs

The single authorized activation retired exactly five explicitly reviewed obsolete CARR Windows runs. At the original API readback on 2026-12-05 22:54:55 UTC, all five runs were completed/cancelled; all 15 jobs were cancelled with runner ID 0 and zero steps. Their terminal update time was 22:53:34 UTC. Cancellation provides no application test or product PASS evidence.

## Exact operation

- Repository: Oleksii-debug/AudioTacticalFPS.
- Activation commit: 33d2a4f39ef5fad37be10a19e751a4888b31abff; sole parent 3ab869303fd54aeeb56b6e8ebc4d39d9502bf49a.
- Activation branch: evidence/retire-finite-carr5-20261205. It was absent before the one branch creation.
- Exact workflow blob: f633426624b1172b98bc6c280cbabaa4ac3006b5.
- Exact YAML SHA-256: c52d690df53324aebc5cf08d1c974bd278944d249309aad837ba7da18df63a46.
- Operation run: [47579408306](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47579408306), still queued at the outcome readback. Its record jobs are not the retirement evidence.
- Exactly five public sole-group membership GETs, one activation, no rerun, no additional target. Independent review is retained unchanged.

| Retired run | Superseded source | Terminal result |
| --- | --- | --- |
| [47577305150](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47577305150) | f4c09b76724ea8da53909b18112311938c4cdea5 | cancelled |
| [47574731142](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47574731142) | 41287d861d2d4c62085d4d04096d5d8a7d818eef | cancelled |
| [47577829265](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47577829265) | 19f8696cfde1d7a396ce3fbb521eeed25a72feb9 | cancelled |
| [47574629630](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47574629630) | fc57908e408d77ae2bdd476b203c1a52a0e214ab | cancelled |
| [47574599146](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47574599146) | 267a714deb0e7a519f411ccb3de1e6466c85415d | cancelled |

## Keeper observations and explicit limit

Current aacc keeper [47578124931](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47578124931), source aaccdd5f63ea6331143737bdf7e7168035bfd9b9, remained queued with three unassigned jobs and zero steps. Both it and selected J keeper were queued at immediate preactivation.

Selected J keeper [47577949895](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47577949895), source 778a0cd02f88cef91cb90a52d81a541222edda52, was separately observed completed/cancelled, updated at 22:53:42 UTC. Its three jobs were cancelled without a runner or steps. Its SHA, group and run ID are absent from this five-target matrix. Attribution is unknown. This packet does not claim that J remained live or that this operation caused its cancellation. The observation was promptly reported to the coordinating owner.

Original finite227 a732, protected3045, previous retired18, sibling8, source-component diagnostics, owner and consumer/native routes were outside the five-target matrix. The exact exclusions and strict ancestry proofs are retained in proposal.json. This operation changed no product or final-owner source or controls.

## Evidence interpretation

proposal.json records the actual old workflow blob 3711bc23d59b8a4321622d208648bf757837a757, strict ancestry, exact groups, initial complete jobs and historical exclusions. immediate-preactivation.json records actual fresh queued/unassigned/zero-step target jobs, exact current aacc source, both live keepers, branch absence and exact workflow identity. activation.json intentionally retains its original pending-readback phase; terminal-outcomes.json supplies the subsequent actual result.

Each original public group response contained exactly one expected member. Its group-slot status was in_progress while the actual run and all three jobs were queued. The original helper additionally required the group-slot status queued, so it recorded admitted=false. Those originals are preserved; the admitted sole-membership and independent actual execution-state check are explicitly recorded in immediate-preactivation.json. No group query was repeated and no running job was admitted as queued.

primary-outcomes contains the original unmodified JSON response text for all five target runs and complete jobs, both keeper runs and complete jobs, and the operation run. manifest.json binds every packet file by length, SHA-256 and Git blob SHA-1. This is a finite operational receipt, not product qualification.

