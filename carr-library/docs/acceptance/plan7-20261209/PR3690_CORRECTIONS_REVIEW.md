# Independent elected full-merge correction review

## Exact source and scope

Reviewed PR #3690 exact `1a47d2d38c23003982c7fc0c133f09b9d01da48b`, tree `62eeb3634422b7ee6ea5b9f2a7e7e40a3966baf8`, parent `98ad152bc5895a859a9b7019f20520c90bb64202`. This is the elected existing full engine B (`backup_merge.py`, catalog, pending, history and its UI), not the separate #3683 `snapshot_merge.py` or selective research merge. Source observations below do not transfer the latter candidates' execution results to B.

This review covers the ten-path published correction: decision immutability, natural-name blockers, separate content Stop, caller forwarding, five new Stop contracts, thirteen previously supplied decision/catalog cases and their seven-suite workflow admission. It does not duplicate their implementation or execution.

## Source verdict

No new blocking defect established in this correction delta. The existing public backup contract is retained: arbitrary ordinary observers stay outside final content queries, while explicit pure Stop remains observable.

- `preview_merge` and `merge_backups` now accept separate optional `content_cancelled`; the existing canonical `_cancellation_queries` supplies legacy/Event behavior. Both private input restores, output create/verify and final restore receive that distinct query. Ordinary SQL/progress checks still use the ordinary combined cancellation query outside content fences.
- The native UI explicitly passes its captured pure library/session/Event query to both parameters. It still checks active library identity, close state, work state and user acceptance before merge; no implicit approval is added.
- The caller-owned decisions dictionary is copied before observers run. Exact required-key/value validation and revalidated review digest remain. Receipt and authenticated losing-history publication both use the same detached decisions.
- Natural-name preview blockers stream the two actual canonical uniqueness domains (active collection names and research tag names), preserve logical IDs and existing conflict caps, and check Stop while scanning. A name is a fixed blocker only when no available version can change/archive it; explicit editable rename choices are retained. The final complete-graph verifier remains authoritative.
- Existing `_prepared` cleanup already preserves a completed receipt when temporary-directory cleanup raises OSError, including its InterruptedError subclass. It marks staging_cleanup_pending and the retained stage path. This is different from the demonstrated separate #3683 cleanup defect and is not reported as a new B bug.
- Existing source/destination separation, canonical private restores, exact graph verification, inert losing history, final incomplete-marker publication, no credentials and no automatic execution remain in the inspected service call chain.

The tests are meaningful behavioral contracts: the separate pure query is invoked around actual canonical backup calls and must not increment an ordinary observer counter; explicit and implicit Event Stop refuse without publishing; the UI forwards its owned query; changing the submitted mutable dictionary after preview cannot change the approved note, receipt or retained history. Original source inventories are compared. The 21 original service and 14 original UI cases remain unchanged.

## Published source gate

Existing run `48330397896` qualifies exact 1a47d2d3. At this review checkpoint Windows job `148396988059` and Linux `148396988420` are still in progress. No PASS is inferred. The workflow now requires exactly seven complete modules and 53 successful cases, zero failure/skip: original 21+14; pure Stop 5; decision snapshot 1; independent catalog 8; natural conflicts 2; page/choices 2. Source hashes are checked before/after and the exact checkout is bound.

Final primary read-back: both jobs completed SUCCESS (Linux 15:00:17 UTC; Windows 15:03:16 UTC). Both full primary logs and downloaded artifact contents independently confirm all seven modules, 53 PASS, zero failures/skips, exact commit `1a47d2d38c23003982c7fc0c133f09b9d01da48b` and production tree `559294753f8c9308ba264ca192d7818ccef41f54`. Five source files (service, catalog, dialog, labels and canonical cancellation helper) were independently retrieved, Git-blob checked, SHA256 computed and compared with both artifact source inventories. Windows inventory path separators were normalized for comparison without changing source bytes.

| OS | Job | Artifact | ZIP SHA256 |
| --- | --- | --- | --- |
| Windows 2022 | 148396988059 | 16300060443 | 362e3bff65e934c505d33c07e12630c31519e2fd7bb5d80e94fb4ba454dacde3 |
| Ubuntu 24.04 | 148396988420 | 16297423632 | cdf6c08c333b8eca3f44ff4adcfafa5dee5011ec39b5e9a077e5152cdcfe0a2a |

This establishes PASS for the reviewed correction and its existing source gate. The original ZIPs plus `pr3690-evidence/independent-verification.json` are retained beside this report. Native and final composed-plan acceptance remain separate.

The native journey is separately owned. Existing automatically triggered director/recovery workflows are not proof that this new merge journey executed. The known source donors for disjoint complete graphs, mixed catalog/Studio choices and preference transfer/rebind remain separate until their exact composition is published/admitted; this note does not add their local counts to this 53-case gate.

## Exact changed production/workflow blobs

| Path | Git blob |
| --- | --- |
| carr-library/src/carr_library/backup_merge.py | 491d342c5805f4653105b221841ec4392f982cdd |
| carr-library/src/carr_library/backup_merge_catalog.py | e053317325d602009bdc437a5e5df081c4948a34 |
| carr-library/src/carr_library/ui/backup_merge_dialog.py | 94f1d59b0e53d854d788007e60cccbc2449b44bf |
| carr-library/src/carr_library/ui/backup_merge_labels.py | 2dde575fb6fb1b29b8ea469fa519a8a8f27719f6 |
| .github/workflows/res12-merge-source.yml | 4bf8dc217ac7ba66208e2a62f91318d80c9c49f5 |

## Preferences readiness pin

The elected recovered preferences core is already published at `0c1181470300a4b8e8272b59a8c21cbda51c6456`, branch `res14/provider-preferences-20261209`. Independently computed source bytes match the existing companion's dependency: provider_preferences.py blob `5dbb1951d403210130051f48eb8040ffc9a7fd1d`, SHA256 `0dba44964d888b0cfc722b86ebed9ad5f48968fa3d282f256678bebe3fe103ba`.

Do not receive that whole branch: it includes the superseded optional-STT ancestry, provisional registry and stt capability admission. The current receiver composition must retain accepted audio/registry, the existing reviewed audio-policy and transfer leaves, and the two independently demonstrated ordinary-translation/live-policy-revocation fixes. Those implementations have existing owners. This provenance pin was published at #3635/comment7555202628 so the owner can compose durable Git source instead of waiting for an unpublished core.

## Primary links

- [Elected full merge PR](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3690).
- [Published correction](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/1a47d2d38c23003982c7fc0c133f09b9d01da48b).
- [Existing source run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48330397896).
- [Exact elected preferences-core pin](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3635#issuecomment-7555202628).

