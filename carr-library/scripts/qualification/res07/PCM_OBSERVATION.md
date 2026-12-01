# RES-07: verify the sample duration of a PCM observation

This optional developer tool supplements #471 and does not change the supplied
worker, runtime protocol, output formats, or product acceptance. It has no new
dependencies. From carr-library:

    python scripts/qualification/res07/verify_pcm_observation.py MEDIA.wav SHA256 DURATION_MS
    python -m pytest -q scripts/qualification/res07/test_verify_pcm_observation.py

Use the media_sha256 and duration_ms fields of the actual observation score
report; do not substitute a regenerated recording. The same callable can be
used by the observation scorer, with its cancellation callback, when a PCM WAV
is explicitly selected for this extra check. It is not automatically invoked
by #471. A successful result carries acceptance=NOT_CERTIFIED.

The verifier checks one ordinary little-endian RIFF/WAVE PCM format and one
frame-aligned, nonempty data chunk, container bounds and padding, matching file
identity around reads, the SHA-256 of every byte, and exact sample duration
rounded to the nearest millisecond (half up). Unknown ancillary chunks are
skipped; this is sample data duration, not a general playback timeline parser.
Compressed audio, RF64, extensible WAV, alternate data layouts, video and
container timestamps are outside this subset. A rejected file can be a valid
media file outside the supported subset; do not label it corrupt on that basis.
No implicit conversion, model calls, writes to source media, or network calls.

The previous scoring tool deliberately accepted two matching declared
durations without independent measurement. Locally it accepted 1000 ms for
the 3500 ms synthetic silence fixture with the correct SHA-256; this extra
check rejected that mismatch. The same six PCM fixtures from #432 matched
their manifests, Python wave frame counts and ffprobe stream duration. Tests
also cover malformed RIFF structure, sample alignment, channels and bit
depths, rounding, input identity, hash mismatch and cooperative cancellation.

This does not authenticate annotation provenance, verify actual words,
establish speaker activity, prove a product receipt, or guarantee protection
against all concurrent native filesystem mutations. Actual inference, media
playback, video qualification, system-level isolation and native Windows/NVDA
remain separate acceptance checks. Keep observation files and reports local.
