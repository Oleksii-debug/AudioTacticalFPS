# Retire one superseded pre-repair native snapshot diagnostic

The single approved operation retired [old run 47574765744/job 145845459730](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47574765744/job/145845459730). At the original 23:16:49 UTC readback on 2026-12-05, both run and job were completed/cancelled, updated 23:16:34 UTC. The job had runner ID 0 and zero steps. It did not execute or qualify the old or current product.

## Exact operation

- Activation commit: d2ccda310fffa0f4b74bbb846e605f924b91e476, sole parent 3ab869303fd54aeeb56b6e8ebc4d39d9502bf49a.
- Activation branch: evidence/retire-finite-native94-20261205, absent before its one creation.
- Workflow blob: 0f7b10687441cda5d14ae195df9964d58adbc6ad; SHA256: 276211b0070eceebc3a94c9248407618c5fcd33509855f1d915bb7f82e23e89e.
- Exact old target source: 169e47050b45dc9e75ebfb4444a7b5e009c8b12d.
- Exact old group: res15-owner-native-70-24-169e47050b45dc9e75ebfb4444a7b5e009c8b12d.
- One fresh public group GET returned HTTP 200 and exactly that sole member. Its original bytes, headers and timing are preserved. No retry or additional query occurred.
- The independent run/job API check admitted one queued, unassigned, zero-step job. Public group-slot in_progress was interpreted separately from actual execution state.
- Control run [47581528836](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47581528836) was pending at outcome readback. The original target/job terminal state is the cancellation evidence.

There was one activation, one target, no rerun, no replacement target and no product or final-owner control change.

## Why this exact old diagnostic was superseded

The old diagnostic tested pre-repair backup blob 8f555ef346b83d8538d680a73b2b9185d256bdcf. Current owner c36269a6d02db726fda0b03150ab6b9961c232fd is the sole child of selected source aaccdd5f63ea6331143737bdf7e7168035bfd9b9 and contains accepted backup blob 740eae65d48110084d121fd92af294f60a382f75. No ancestry claim is made for the separate old diagnostic branch.

Current owner workflow blob 3510a8cb84916b3ee624fc9f3e8398bf1096aba0 selects the whole updated snapshot module exactly once in its 299 source and 330 installed ordinary-module commands. Both current owner and aacc contain identical accepted snapshot blob bd7c262f6229c9afb136e1f773bd5dd8b7236132. The original accepted XML contains all 27 unique snapshot IDs: 24 portable PASS and 3 actual-Windows-only SKIP. This portable result is not native Windows acceptance.

The original 70-case fixture also remains selected as a whole module in both owner commands. Its prior actual Windows 70 PASS is retained by [merged PR 2432](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2432), qualified source 417864f6ea4e5a2dc679f05ca9179f45a6013211, [run 47566440968/job 145819152733](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47566440968/job/145819152733). This review reread the existing original-log admission and actual completed SUCCESS job metadata; it did not rerun or reinterpret that qualification.

Actual current-owner Windows source/installed acceptance remains required and pending. Retiring the old diagnostic does not waive it or claim a current native PASS.

## Protected outcomes

At 23:16:49 UTC, corrected owner run 47579430698/job 145860235875 remained queued with runner 0 and zero steps. Current aacc CARR 47578124931 and its three jobs remained queued and unassigned. Both exact identities, full job sets and current refs were checked before the single activation; original outcome responses are retained afterward. Every other source-component, owner, consumer and native gate was outside this exact one-member group.

## Evidence

The packet retains the independent exact-draft approval; immutable workflow and fixture/runtime identities; accepted original 27-case witness; exact public group response; complete original preparation, immediate-admission and outcome responses; the single activation receipt; terminal-outcomes.json; and a SHA256/Git-blob manifest. activation.json retains its original pending-readback phase; terminal-outcomes.json supplies the actual subsequent result. Cancellation is not product PASS.

