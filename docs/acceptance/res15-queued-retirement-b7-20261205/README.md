# Completed b7 finite queued-run retirement

This evidence records one completed operational action. It is not a product acceptance result.

Root activated `ops/resonance-final-queued-b7-20261205` once at **2026-12-05 23:21:44.862 UTC**, at commit `baf41e58c418c030a8395152f8d4f8bbcc3e4f79`, tree `fdcb6cfd0bd34cdcc51057f2a49953e6470c3f67`, sole parent `aaccdd5f63ea6331143737bdf7e7168035bfd9b9`. Only the 53 reviewed scheduler workflows were added. Their workflow-level concurrency guards apply to both group selection and cancellation; each has `permissions: {}` and one always-skipped job. No application, source, owner or consumer reference was changed by this operation.

## Actual results

- All **53 exact target runs are completed/cancelled**, with updates from **23:21:47 through 23:21:57 UTC**.
- All **136 target jobs are completed/cancelled**, with no assigned runner and zero executed steps in their terminal metadata.
- All **53 corresponding helper runs and 53 helper jobs are completed/skipped**, with attempt1/run-number1, no assigned runner and zero steps.
- The protected source reference remains `aaccdd5f63ea6331143737bdf7e7168035bfd9b9`; the owner reference remains `c36269a6d02db726fda0b03150ab6b9961c232fd`. Owner run47579430698 and current-source CARR47578124931 were still queued in the retained post-operation reads.
- This operation is complete. It must not be retried or extended from this evidence. Windows/installed/NVDA and final product delivery retain their own actual execution requirements.

The immutable starting ceiling was one two-page final-branch snapshot of141 queued runs. Explicit protections and group review reduced it to72. Fresh checks only subtracted:72→64→59→55→54→53. The last direct check of the actual53 ran from23:21:39.918 through23:21:43.245 UTC. The activation followed at23:21:44.862. All earlier excluded, started and terminal rows remain excluded; their real observations are retained. The older73 draft is explicitly superseded because it still included legacy keeper47573594913.

## Metadata index discrepancy

The initial Actions list returned52 helper runs. An exact-commit check-run query returned53. Its primary `details_url` identified helper47582009919 for target47573267351. Direct run and all-attempt job queries confirmed exactbaf41, attempt1, run-number1 and completed/skipped job145868372633. The initial incomplete index, failed filename-based lookup, complete check-run response and successful direct resolution are retained. No second workflow or rerun was used to resolve this reporting discrepancy.

## Scheduling race

The preflight and scheduler admission were not atomic. Terminal metadata shows no assigned runner or executed step for any of the136 actual target jobs; no execution race was observed. This is an observation from the originals, not a claim that the scheduler provided an atomic cancellation lease. Queue-created `started_at` fields are preserved exactly and are not mistaken for executed steps.

## Evidence layout

`compact-closeout.json` binds all53 target and helper identities and outcomes. `activated-controls/` contains the exact53 activated YAML files. `terminal-originals/` and its manifest retain the primary post-operation data. The deterministic archive additionally includes:

- The fixed141 snapshot, protected72 proposal, namespace resolution, original workflow bytes and existing unchanged A206 resolver.
- The reviewed72-control preparation and exact template, independent source/control and inherited-trigger reviews.
- All immediate shrinking readbacks, raw response manifests, the unchanged namespace proof and later operation-tail checks.
- The root's55 and53 preparation/activation originals, including the last106 direct target/job responses and the actual branch-creation receipt.
- The relevant earlier complete global status-page originals needed for the namespace proof. Unrelated old fixed16 target/job packets are excluded.

`evidence-manifest.json` maps every archive member to its source, byte length and SHA256. All supplied evidence bytes are reused unchanged; decoded raw response files preserve the exact fetched content. Older structured snapshot files retain their original serialized representation. File paths in historical reports are preserved; the manifest supplies their archive locations.

`b7-53-retirement-originals.tar.gz` uses sorted member order, normalized metadata and gzip timestamp0. `archive-receipt.json` records its actual digest, size and member count. No tests, builds, binder executions, artifact downloads, further cancellations or product mutations were performed to create this archive.
