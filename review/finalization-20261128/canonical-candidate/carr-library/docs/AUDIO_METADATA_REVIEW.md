# Review audio metadata and cover art

Open **Tools → Review audio metadata and cover...** to make an explicit export
from an existing MP3, FLAC, M4A or M4B. This workspace uses the current media
conversion service, Desktop worker and resource broker. The original audio and
cover files remain unchanged.

## Review and export

1. Choose one original audio file, an existing export parent folder and a new
   folder name. Existing destinations are refused.
2. Select only the metadata fields you intend to change. An unselected field
   keeps its admitted existing value. A selected blank field explicitly removes
   that tag.
3. Choose **Keep**, **Replace** or **Remove** for the cover. Replace requires one
   explicitly selected local PNG or JPEG.
4. Review the work allowance in MiB and the finite timeout. The UI starts with
   256 MiB and 300 seconds; the current shared AudioBudget validates them and the
   real operation admits staging/verification space before publication.
5. Choose **Review metadata and cover**. Read the original SHA-256, tag changes,
   cover action, source format and actual measured chapter inventory in the
   read-only review.
6. Check the acknowledgement only after reviewing the exact choices. Choose
   **Export reviewed metadata** to create a new folder containing the audio and
   metadata.json together. A changed source, cover, output parent, processor or
   choice invalidates the previous approval.

The portable fields are title, artist/narrator, album/book, album artist/author,
composer, genre, date, track, disc, comment and copyright. Track and disc use a
positive number, optionally followed by /total; the number cannot exceed its
total. Each value is bounded to 4,096 characters. The workspace does not add
arbitrary container-specific fields or an embedded synchronized-lyrics editor.

Keep preserves an admitted still cover; Remove explicitly omits it. A replacement
must be an ordinary local PNG/JPEG within 8 MiB, 8,192 pixels per side and
16 million pixels. Animated PNG and unsupported/ambiguous image structures are
refused. Use only source audio and art whose export is authorized.

## What the export verifies

The selected FFmpeg/FFprobe pair is captured and checked through the current
media owner. The export copies encoded audio packets rather than re-synthesizing
speech or changing playback controls. Actual before/after encoded-audio stream
hashes must match; selected tags, cover and chapters are independently probed.
Chapter boundaries must agree within the admitted one-millisecond container
precision. This is not a promise to preserve every unknown tag, extra stream
or unsupported container.

The receipt records original and output hashes, the resulting tags, actual audio
properties, cover/chapter observations, processor identity and the encoded
packet hash. The audio and receipt are published together into the new folder.
They do not change an existing Studio production plan, completed-render identity
or library quotation. Later moving/deleting the export is an ordinary explicit
file action, not an in-place rewrite of the source.

The source, replacement cover and selected processor files stay under the
current held-reader proof through publication. Final callbacks precede the final
callback-free byte/identity checks. Same-size source/cover changes and changed
destinations are refused. Native process-family cleanup and shared reservations
must settle through the existing owners.

## Cancellation and a completed export

Cancel during review cannot authorize an export. Closing a view withdraws its
callback delivery and cancels only its own session. If the actual create-only
publication has already completed, a later Cancel or closed native observer
does not undo the saved output. The result retains the committed folder and any
cleanup/durability warning; it is not reported as an unstarted operation.

The UI uses the same Desktop executor, a private TranscriptionSession and cached
native IDs. It does not introduce another player or background watcher. A
returned result cannot update a replaced library, changed review or destroyed
view. The exported receipt remains the durable record even when its observer
has gone away.

## Source and acceptance record

Current implementation paths:

- audio/media_metadata.py: typed changes, bounded cover/metadata parsing,
  actual stream/receipt checks and create-only export.
- audio/media_conversion.py: review_metadata and publish_metadata on the
  existing service and resource owner.
- ui/media_metadata.py: explicit current Tools review, acknowledgement,
  cancellation and result display.
- tests/audio/test_media_metadata.py,
  tests/audio/test_media_metadata_stream_hash.py and
  tests/ui/test_media_metadata_actions.py: actual FFmpeg exports, independent
  packet-hash comparison, malformed/source-mutation/no-clobber outcomes and
  genuine worker/late-owner controls.

The selected corrected component is
[506117cdd8ad7d8b307ce7f30efc52db0066431e](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/506117cdd8ad7d8b307ce7f30efc52db0066431e).
At the 2026-11-28 correction checkpoint,
[common run 46169542500](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46169542500)
and [native run 46169545573](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46169545573)
have been admitted and are pending; no corrected runtime PASS is claimed. The common
gate requires 11 suites in source and isolated installed contexts on both OSes.
The native script windows_media_metadata_smoke.py requires 11 fixed criteria,
23 installed module files, both script identities and both selected processors
before and after the actual scenario.

The predecessor e09f Linux job in
[run 46163352074](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46163352074)
finished with 286 passing cases and two collection errors per context. The two
new metadata suites could not collect because their shared fixture imported the
resolver from `audio.ffmpeg` instead of the actual `audio.runtime`. All four
before/after identity proofs passed. The 286 passing cases include 23 pure
stream-hash cases; they do not qualify the uncollected export/UI cases.
Evidence 89cb32e9748ea8725f18363d2ec5330cf15a6253 preserves the failure and its
actual pinned-FFmpeg prerequisite success. The corrected head changes only that
one import and the same source-discovered resolver call in the native probe;
product and workflow bytes are unchanged. The predecessor native job later
failed at that exact resolver call, after only the real nested-modal negative
controls and authored-root identity. Its before/after full identity proofs
passed, and the metadata business scenarios were not reached. Evidence
ac39715012dfc4e2dc8e7f3507831a80bdec5465 retains the actual trace. The old Windows
common job remains queued; no corrected-run outcome is inferred.

That native scenario uses a real current M4B with measured Unicode chapters,
actual tag/cover remux and packet proofs. It exercises acknowledgement,
genuine cancelled review, and committed exports held through Close/direct
native death with late-callback refusal. Authored input answers and post-result
holds are controlled and disclosed. Native file pickers, physical listening,
physical keypresses and NVDA are not qualified by this probe.

See [media conversion](MEDIA_CONVERSION.md) for prepared conversion batches and
[the finite acceptance checklist](READING_WORKFLOW_CHECKLIST.md) for the wider
reading/audio scope. Results from an earlier implementation or another commit
do not qualify this component or a later final composition.
