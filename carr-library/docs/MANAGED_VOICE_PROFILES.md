# Managed voice references

The managed reference workflow is available from **Local engine settings → Managed voice references**. It saves a consented local recording as an immutable, named profile version, then optionally binds that profile to a reviewed voice which is already installed in the existing voice registry.

Saving a reference profile is a real local operation. Creating or training a new engine voice is a separate capability and currently reports **NOT_CONFIGURED**: no reviewed callable owner-engine creation protocol is available. The application does not train a model, copy private engine resources, download voice weights or treat a saved WAV as a newly cloned voice.

## State and authority

| State | Meaning |
| --- | --- |
| Reference measured | The selected PCM bytes have been checked and measured; no profile has been saved. |
| Saved / prepared | An immutable reference version, explicit consent and listening review are durably saved. |
| Bound | A fresh local review connects this version to the exact currently installed voice and its cache identity. |
| Revoked | The managed profile cannot admit new synthesis, another version, a new binding or protected export. |
| Deleted | A minimal identity tombstone remains; owned reference copies are removed or explicitly pending cleanup. |
| New engine-voice generation: NOT_CONFIGURED | The generic reference workflow is available, but no callable cloning or training interface has been configured. |

The persisted profile catalog uses `prepared` for saved reference versions. Installed-voice bindings are separate local state and are rechecked when voices are listed, cache identity is requested or synthesis starts. A saved or restored reference is never executable configuration.

## Prepare a reference

1. Choose **New reference**, then import a local PCM16 WAV or use **Record or select capture**. The capture action opens the existing recording workflow, including its microphone consent, native ownership and saved receipt checks. Selecting a recorded item verifies that receipt again.
2. Enter a unique profile name, speaker label and explicit language codes, for example `uk, en`.
3. State whether you are the speaker or have the speaker's explicit permission. Supply a bounded source-rights and permission statement and confirm permission for local voice use. Protected export is a separate permission.
4. Listen to the exact reference with **Listen to reference** and confirm the listening review. Measured warnings require their own explicit acknowledgment.
5. Choose **Save new profile**. To create a later immutable version, select a saved prepared profile, choose another reference, complete the new review and choose **Save new version**.

The service checks actual PCM format, duration, channels and peak level. It reports silent, quiet, clipped, short and stereo material. Silence cannot be accepted as a reference. The measurements do not establish speaker identity, absence of background noise, intelligibility or cloning quality; the user supplies the listening decision.

Imports do not alter the selected original. Every saved version receives an independent owned copy with its own filename, exact byte checksum and recorded audio measurements. The store rechecks the selected input immediately before copying. Hard-link aliases, changed bytes, changed file identities, stale profile revisions and unexpected schemas are refused.

Names are unique among retained profiles. Versions increase monotonically; an older version and its owned reference remain unchanged. A newly saved version requires a fresh local binding and invalidates an older managed alias.

## Bind, assign and audition

Use **Refresh installed voices** to read the current base registry. Choose an available installed voice, listen to that voice in every declared reference language, then explicitly confirm the reference review, current consent and language review before choosing **Bind reviewed installed voice**.

The binding records the current installed voice identity, reference-version identity and reviewed languages. It neither copies engine assets nor modifies the engine's own catalog. A changed installed voice or reference requires another review; no substitute voice is selected automatically.

Reload voices in Audio Studio after binding. Managed entries show the profile name, version and underlying installed voice. Existing Studio voice assignment, short audition, scene or paragraph assignment, batch rendering, prosody controls and selective rerender continue through the same `VoiceRegistry` and installed runtime. The reference itself is passive preparation data; the underlying installed voice remains the actual inference implementation.

The managed profile's language set is explicit. A request outside the reviewed languages is refused. The installed engine's own supported controls are carried through unchanged; a managed alias does not invent additional pitch, rate or volume capabilities.

The desktop dialog submits hashing, persistence, exchange and voice discovery to the existing main-frame job owner. **Stop operation** and the ordinary global Cancel use that owner's cancellation path. Playback reuses the existing player and media handoff. Closing or destroying the dialog retains the existing player cleanup owner until native cleanup is confirmed; late results cannot update another library or a destroyed dialog.

## Revoke and delete

**Revoke voice use** requires an explicit confirmation whose default is No. Revocation is saved before any later managed use can be admitted. An old voice list or cached managed identifier does not bypass the fresh admission check.

An already admitted installed-engine operation holds the same profile guard until it settles. A concurrent revoke, delete or backup reports that the reference operation is active and must be retried after that operation finishes. If an engine reports the existing pending native cleanup condition, its actual cleanup owner retains that exact guard until quiescence; the guard is not released merely because the foreground call returned an error.

Revocation preserves the user's originals, owned reference versions and completed renders. **Delete owned reference copies** first saves a deleted tombstone, then removes only that profile's exact owned copies. A failed or stopped removal leaves an explicit pending count and can be retried. Deletion does not remove original imported WAVs, retained microphone recordings, independently installed engines or previous exports and renders.

These controls govern managed aliases in this library. They do not uninstall the underlying independently installed voice or remotely revoke previously exported material. A protected package cannot overwrite an existing identity or undo that library's revoked or deleted tombstone.

## Protected exchange

**Protected export** requires both the saved speaker's protected-export permission and a new explicit export confirmation. Choose a new destination outside private library storage and supply a passphrase. Existing destination files are never overwritten.

The exchange uses the application's existing authenticated encryption and archive services. Its typed plaintext payload contains exactly two files: passive profile metadata and one exact reference WAV. No executable, model, runtime path, installed-voice binding or microphone activation is included. The exporter retains the successful encrypted receipt if only subsequent private staging cleanup needs attention.

**Protected import** authenticates the complete encrypted input before publishing any profile. Wrong passphrases, altered or truncated ciphertext, extra package members, unexpected metadata, missing reference bytes and checksum or measured-audio mismatches are refused. A successful import reports **saved**, with **local binding: REVIEW_REQUIRED**. It does not report cloning success or activate an engine.

The passphrase field is cleared when an exchange operation is submitted. It is not persisted in profile metadata. Keep the passphrase separately if the protected file must be opened later.

## Complete-library backup and restore

The existing full-library backup owns the snapshot. Its typed allowlist includes `state/studio/voice-profiles/profiles.json` and the owned UUID-named WAV files. It validates every referenced version against the current bytes and uses the same profile guard as mutations and managed voice use.

Uncommitted UUID-named copies are retained as inert recovery inputs, without granting synthesis authority. A deleted profile's pending reference copies are excluded while its tombstone remains. Unsupported files or incomplete reference authority cause backup refusal.

The separate machine-local binding file, `state/audio/voice-activations.json`, is deliberately excluded from backup and protected exchange. A restored library preserves the passive references, immutable versions and revocation/deletion state, but requires current local consent, reference and language review plus an installed-voice binding before use. Restore creates a new library through the existing restore service; it does not merge active configuration into an existing one.

## Resource limits and validation scope

The typed store currently allows up to 256 profile identities, 1,024 retained reference versions or pending deleted copies, 4 MiB of catalog metadata, 512 MiB and 1,200 seconds per reference, and 32 GiB of owned reference storage. Declared languages are limited to 32 distinct codes. Existing file, archive, encryption, free-space, native-runtime and cancellation checks also apply. Reaching a limit produces a refusal rather than a partial profile publication.

The dedicated test selectors are:

```text
tests/audio/test_voice_profiles.py
tests/audio/test_voice_profile_exchange.py
tests/storage/test_voice_profile_backup.py
tests/ui/test_voice_profiles.py
tests/ui/test_engine_settings.py
```

The support fixture module is `tests/audio/voice_profile_fixtures.py`. Tests generate PCM and use an explicitly named installed-engine boundary. Storage, checksums, independent file copies, encryption, authenticated package rejection, full backup/restore, shared worker routing and reference-lock transfer use actual application services. Native widget and device boundaries are declared in the UI controls.

Source review alone does not establish native microphone playback, screen-reader operation, actual owner-engine cloning or voice quality. Those outcomes require their corresponding real runtime and separately recorded acceptance evidence.
