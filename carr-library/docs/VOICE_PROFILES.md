# Consented voice references and profiles

Use **Tools → Consented voice references and profiles** to retain a permitted
reference and manage named versions of prepared voice data. The command also
has the stable keyboard identity `engines.voice_profiles`.

This feature owns reference audio, permission records and version admission.
It calls the fixed package and speech interfaces of an explicitly registered
local Dordiai installation. It does not download model weights, train a model,
or turn an arbitrary WAV into a Holos/OpenVoice embedding. Real engine, device,
speaker and language quality must be assessed separately for the actual build.

## Prepare the local runtime

First use **Local engine profiles** to register and enable the complete manifest
of an installation you have reviewed. See [Local engine profiles](LOCAL_ENGINE_PROFILES.md).
The manifest must cover the installed interpreter, observed helper source,
worker and required resources. A missing or changed installation is unavailable;
the manager does not substitute another engine.

The managed backend choices have different input requirements:

| Backend | Required prepared input | Additional constraint |
| --- | --- | --- |
| Holos | Genuine finite NPY `holos_profile`, shape `(1, 256)` | An optional `target_embedding`, shape `(1, 256, 1)`, does not establish resources for every language. |
| OpenVoice | Genuine finite NPY `target_embedding`, shape `(1, 256, 1)` | An optional `english_embedding` is separate. Discovery requires the actual reviewed converter, encoder and selected language resources. |
| OmniVoice | The exact retained reference WAV and transcript | The local manifest must explicitly identify its inventory-covered backend and language declarations. |

NPY admission reads bounded numeric data without pickle and rejects nonfinite
values, unsupported geometry and trailing data. Holos/OpenVoice preparation
remains **waiting-input** when the genuine prepared asset is absent. Resource
presence and declared language compatibility do not certify acoustic quality.

## Retain and review a reference

1. Choose **Import reference WAV**, or **Record or choose microphone input**.
   Recording opens the existing microphone manager; opening this voice manager
   does not open a microphone or an output device.
2. Enter the display name, speaker/provenance, who granted permission, source,
   license or permission terms, permitted uses and exact transcript. Confirm
   local use only when that permission applies. The export checkbox is a
   separate decision and starts unchecked.
3. Confirm retention. The original remains in place; the library receives a
   separate bounded copy. A microphone take likewise remains in its existing
   recording store.
4. Use **Listen to reference**, then **Review reference permission** to inspect
   the retained record and acknowledge the exact sample, transcript and current
   permission. Approval is distinct from importing and from voice activation.

Accepted references are real 16-bit PCM WAV, mono or stereo, 8–96 kHz, no longer
than 120 seconds and no larger than 32 MiB. The manager records duration, peak,
RMS, clipped-sample and zero-sample measurements. These measurements describe
the retained bytes; they are not a listening-quality score or proof of identity.

A cancelled or interrupted copy can leave an explicitly indexed, unreviewed
record. It cannot be used as an approved reference. Inspect and revoke that
record before explicitly deleting its retained partial data.

## Create, prepare and enable a version

Select the reviewed reference and choose **New voice version**. Choose the
reviewed local runtime, stable voice identifier, display name, version, backend,
language IDs, prepared-asset license and permitted uses. Creating this record
does not run synthesis.

Use **Prepare supplied assets** to supply genuine prepared data or an exact
custom package. A package import requires its independently reviewed plaintext
SHA-256; a protected package also requires its passphrase. Its identity,
version, backend, languages and asset license must match the pending version;
the package's recorded source provenance is retained for review.
Existing versions are not overwritten.

Preparation uses the installed public data-package API in the existing owned
process boundary. The result is a sealed, inactive candidate. Next choose
**Review prepared version**, inspect its immutable receipt and acknowledge the
assets, permissions, runtime and compatibility. Finally choose
**Enable reviewed voice use**. Each confirmation starts with **No** selected.

After activation, reload the local voice list in the existing speech or Studio
surface. A managed voice ID includes its version, for example
`managed-my-voice:1.0.0`. Cached voice lists cannot silently retarget an older
selection to a newer version. Activating another version makes the former
active version a candidate; old selections must be refreshed explicitly.

Before use and final output publication, the application rechecks the current
permission, exact version, reference, receipt and complete local runtime.
During owned work, small live authority checks detect revocation. Studio also
rechecks managed authority when it reuses cached audio or resumes a completed
render. A previous cache entry is not new permission to publish speech.

## Stop, revoke and delete

**Stop current operation** requests cancellation through the existing desktop
worker. Close requests wait for that operation to settle. The existing audio
cleanup owner retains reference readers and leases until playback cleanup
confirms silence.

**Revoke reference permission** also revokes its bound prepared versions.
**Revoke voice version** withdraws only that version. Revocation retains data
and is not undone by a normal review action.

Deletion is separate. Inspect the exact private file inventory, review its
counts and digest, then explicitly confirm deletion. Revoke a prepared version
first; delete all retained bound versions before deleting their reference.
Active preview or synthesis leases refuse deletion. Unexpected changed files
are retained for fresh inspection. Original recordings, supplied inputs,
installed runtimes, other versions and revocation tombstones are preserved.

## Protected transfer

**Export protected data** can export an approved reference or a custom profile
package only when its recorded permission allows export. Enter and repeat the
passphrase and select a new destination. The existing encrypted-transfer owner
creates the output without replacing another file. Save the returned plaintext
digest separately so that the receiver can verify the exact intended data.

Reference export contains the exact WAV, reference receipt and fixed transfer
metadata. Custom-profile export contains the custom package only; it does not
include the local baseline catalogue or installed runtime.

Use **Open protected data** for a reference transfer. Enter its plaintext
archive digest, passphrase and new local permission. Imported permission is
not adopted as current authority. The imported reference still needs preview,
transcript review and explicit approval.

To import a protected custom profile, first create its matching pending version
with a locally reviewed reference, then choose **Protected custom package**
under **Prepare supplied assets**. Importing never activates the version.

## Backup and restore

The complete-library backup includes typed reference/profile data and immutable
receipts through its existing standard and large-source routes. It refuses
active voice maintenance, preview, synthesis or protected-transfer ownership.
Unknown content, executable suffixes or retained private transfer files require
explicit recovery before backup.

The machine-local engine registry and installed runtime remain excluded.
Restoring a backup preserves revoked/deleted states and makes positive reference
reviews and prepared voice versions dormant. The verified private restore stage
is changed before publication; the original backup is not rewritten.

After restore, register the exact installed runtime again, review the reference,
review the dormant version against a runtime with the identical manifest digest,
and activate it explicitly. Restore does not start an engine or acquire missing
assets. An unavailable runtime or genuine prepared input remains a visible
requirement.

## Verification scope

The focused acceptance workflow checks complete source and isolated installed
suites on Windows and Linux. Its synthetic reference fixtures exercise the real
supplied passive package APIs, native ownership, typed backup, consent changes
and publication boundaries. Separate production checks use real FFmpeg with
explicitly synthetic PCM. Native Windows controls have their own keyboard
smoke.

Only a completed receipt for the exact integrated commit establishes that a
particular check passed. Synthetic resource-presence files, a generated WAV,
static review or a successful package operation do not establish real model
quality, speaker identity, human keyboard/NVDA acceptance, microphone capture
or physical playback.
