# RES-03 — Receive existing audio tags and cover workflow

Original V3-04 bullet 2 requires metadata, lawful cover art, tags and metadata edits.
The current receiver had no tag/cover route. This change reuses the already authored
current-media-owner component from #143, exact f5c2a315fd2cd7dac06c5a6142ab563d6aed254e.
The donor manifest binds every reused source, test and probe blob. No new audio engine,
model or application installer is introduced.

## Product behavior

Tools → Review audio metadata and cover opens the existing native worker and shared
media resource coordinator. MP3, FLAC and M4A/M4B have explicit tag changes and
keep/replace/remove cover choices. Unselected tags remain intact; a selected empty
field removes the tag. One owned local still PNG/JPEG can replace the cover.
The exact original stays unchanged. Export creates one new folder with the audio
copy and a durable verification receipt. Unsupported containers and extra tracks
are refused rather than silently converted or discarded.

The result retains exact encoded audio packet hashes, measured chapter geometry,
source/cover identity and metadata, using current bounded FFmpeg operations and
atomic create-only publication. Current worker shutdown now polls Stop after its
readers close; the adapted context stops querying user cancellation only after the
completed publication has passed its full readback. The original late-cancel test
remains unchanged and passes. Precommit Stop and uncertain/failed publication keep
their existing refusal and cleanup behavior.

The current desktop gets one stable keyboard command. English and Ukrainian labels,
control names, status, plain-text change review and completion paths are supported.
The full technical receipt remains in its file. Opening/reviewing does not export;
the current explicit acknowledgement and Export boundary remain separate.

## Qualification

The original97 actual FFmpeg and handler cases passed after one proved cancellation
compatibility fix. Three additional real-service locale cases passed after fixing a
missing fixture import. Original failed XML and the corrected terminal receipts are
retained; stages overlap and are not added as separate product cases.

The adapted existing native scenario is explicitly source-only and verifies module
bytes against the exact Git commit before and after the current real keyboard/menu,
review/export, late callback and native lifetime route. It reuses the donor's bounded
owned-modal teardown rather than replacing the current speech-preparation helper.
Its EN/UK runs and the full100-case Windows/Linux source matrix are pending at this
checkpoint. Native file picker, physical operator, audio listening and NVDA are not
claimed by this component probe. The whole Plan2/D04 gates remain unchanged.
