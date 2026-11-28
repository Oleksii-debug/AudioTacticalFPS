# Voice references and prepared voice packages

Open **Audio → Voice references and prepared profiles** in the native desktop. The window has **References and consent** and **Prepared packages** pages. The interface is initially English.

This host workflow retains a verified PCM reference, the user's explicit permission assertion, and an exact link to an existing-owner prepared voice package. A reference WAV is not a generated voice. Creating a Holos profile from raw recording still needs the separately admitted Holos preparation API and its assets. The current host does not invent, download or substitute that runtime.

## Prepare and inspect a reference

Choose a local PCM WAV, or choose **Record or choose microphone recording** to use the existing capture, pause, resume, preview and retake workflow. Opening either window does not start the microphone. Select a completed recording explicitly.

Enter a reference name, speaker label, your authority and a rights/permission statement. Select allowed uses: reference preparation is required; synthesis and protected export are separate choices. Set an explicit UTC expiry or explicitly choose no expiry. Affirm the current permission. A prior saved checkbox does not carry into another reference.

Review the silence threshold and minimum duration, then choose **Prepare new reference**. The service validates bounded 16-bit PCM and retains a verified copy. Peak, clipped-sample and silence measurements are factual measurements; they do not verify speaker identity, rights, suitability or cloning quality.

**Recheck measurements** produces a current review without overwriting the stored preparation receipt. **Listen to selected reference** is explicit and keeps the exact authorized PCM and current consent owned through playback and cleanup. Missing playback hardware remains `UNAVAILABLE`; it is not a successful listening test.

## Install, change and readmit a prepared package

Register the already installed local Dordiai runtime through **Local engine settings**. Registration and current complete file inventories remain local to this computer.

Select a saved reference, then the matching local runtime. Choose **Inspect prepared package**. For an encrypted transfer, select the protected-input checkbox and enter its passphrase privately. A plain owner ZIP is not encrypted or signed merely because its files have hashes.

Review the exact engine, package ID, version, manifest digest and source digest. **Install inspected package** rechecks these identities and the selected reference's consent revision. Actual package operations use the existing owner's versioned package store. Host reference storage does not duplicate that store or its model assets.

Use **List installed versions** to choose an exact version for activation, deactivation, deletion or protected export. Deleting an owner package deletes that selected package ID and all of its retained installed versions. Protected export requires an explicit export grant and a privately confirmed passphrase; an existing destination is never replaced.

Package changes leave the local runtime disabled with `WAITING_RUNTIME_REVIEW`, or `INCOMPLETE_RETAINED` when an owner operation needs review. Choose **Review complete changed runtime**, review the full inventory and proposed manifest identities, then use the separate **Approve exact review and readmit** action. Changed bytes invalidate the review. The prior manifest is retained; readmission preserves the selected registration identity.

The managed runtime gate checks the current reference authorization for registered discovery, direct manifests and synthesis. It does not claim control over independent external NVDA processes or previously exported copies.

## Renew, revoke and delete

Consent renewal requires a current explicit assertion and the exact existing document revision. It cannot revive a revoked or pending reference. A withdrawn permission blocks new managed use immediately. A package-bound reference remains `REVOCATION_PENDING` until owner deactivation is confirmed under the shared runtime guard.

Complete pending revocation with **Deactivate and complete pending revocation**. Local reference deletion is available only after completed revocation; a failed deletion stays retryable. Deletion removes the owned PCM and personal statement, retaining only the minimal denial record. Original imported files, original recording records and earlier backup/export copies are separate data.

Typed backups preserve reviewed reference data and metadata. They cannot grant executable access, runtime registration or machine-local authorization on restore. Restored data must be explicitly reviewed and rebound before managed runtime use.

## Command line

The same services are available through the installed entrypoint:

```text
python -m carr_library voice-profiles --help
python -m carr_library voice-profiles --data-dir C:\\ResonanceData list
```

Prepare one reference from an explicit consent JSON:

```json
{
  "speaker": "Speaker label",
  "authority": "self",
  "rights_basis": "The speaker's explicit permission statement for this reference",
  "uses": ["prepare", "synthesize"],
  "issued_utc": "2026-11-28T00:00:00Z",
  "expires_utc": null,
  "attested": false
}
```

The example is a template, not a grant. Supply the actual speaker, permission, allowed uses and issue/expiry times. `--attest` records a fresh explicit assertion for this invocation.

```text
python -m carr_library voice-profiles --data-dir C:\\ResonanceData prepare-import C:\\Inputs\\reference.wav --name "My reference" --consent C:\\Inputs\\consent.json --attest --threshold-dbfs -45 --minimum-seconds 0.5
```

Save the JSON result to retain the reference ID and current `document_sha256`. Operations changing that record require `--reference-sha256`; they refuse a stale revision.

Prepared-package inspection returns an exact `package` identity and `source_sha256`. Save that JSON and pass it through `--package-review` for installation. Existing-version actions also accept one exact identity object selected from `list-packages`. There is no passphrase argument: protected import/export prompts privately.

`review-runtime` produces an inventory and proposed manifest pair. `readmit-runtime` requires that saved review, a local name and the explicit `--approve` flag. Deletion commands require `--approve-delete`. Cancellation returns code 130; an error returns code 1. A change already committed before a later cleanup error is printed as `REVIEW_REQUIRED` with its retained receipt.

## Acceptance boundaries

Source and handler coverage, the real native-window probe and runtime acceptance are recorded separately in the exact-run evidence. This document itself does not claim any test ran.

Actual model assets, profile preparation, speaker rights, language/acoustic quality, NVDA reading and real microphone/output-device qualification remain separate prerequisites. Prepared references and synthetic tests never establish those results.
