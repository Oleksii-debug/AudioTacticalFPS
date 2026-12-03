# Video audio and export qualification

Use the existing synthetic qualification helpers with explicitly selected,
reviewed local FFprobe and FFmpeg executables. No runtime is downloaded, no
private data or model is required for the regression tests, and no ASR engine
is invoked. The optional decoding path is not a production media decoder or
an operating-system network sandbox.

From the product directory, with `PYTHONPATH=src:scripts/qualification/res07`
(on Windows set `PYTHONPATH` to `src;scripts/qualification/res07`):

    python scripts/qualification/res07/score_video_observation.py clip.mp4 reference.json hypothesis.json --ffprobe /path/to/ffprobe --ffmpeg /path/to/ffmpeg

Without `--ffmpeg`, scoring retains the previous stream-header-only behavior
and marks decoded sample duration `NOT_RUN`. With it, the same hash-bound
snapshot is actually decoded, and physically readable 16-bit PCM frames and
geometry are counted independently. Supported fixtures have one audio and one
video stream, zero start ticks, mono or stereo AAC or selected integer PCM,
and an integral declared sample count. Each native process has a 30-second
qualification deadline; input and decoded output are limited to 64 MiB (FFmpeg's
output-size limit is approximate, so the resulting size is checked as well).
The runner retains at most 1 MiB of standard output and rejects any standard
error byte without waiting for normal process exit. Both pipes are drained
concurrently; stdin is closed, and timeout/cancellation kills and reaps the
direct child. Use reviewed direct FFmpeg/FFprobe executables, not arbitrary
wrappers that spawn descendants. The PCM and video scoring wrappers bind both
annotation digests before media verification and reject an intervening change
to either annotation. This is snapshot consistency, not a filesystem lock.

An exact PCM frame count is required for integer PCM. For AAC, up to 2048 extra
frames are admitted by the narrow fixture policy and explicitly reported, not
assumed to be correctly trimmed padding. Missing frames, excessive extra frames,
ambiguous streams and decode errors fail. This check is not gapless, listening,
word timing, speaker identity or WER/DER evidence by itself.

Compare four per-input plain exports from a video with independently recorded
SHA-256 digests (replace all uppercase placeholders):

    python scripts/qualification/res07/verify_subtitle_exports.py clip.mp4 --ffprobe /path/to/ffprobe --ffmpeg /path/to/ffmpeg --txt clip.txt --srt clip.srt --vtt clip.vtt --json clip.json --media-sha256 MEDIA_SHA --txt-sha256 TXT_SHA --srt-sha256 SRT_SHA --vtt-sha256 VTT_SHA --json-sha256 JSON_SHA

Both decoders are mandatory for MOV/MP4 export verification. The JSON duration
must match the declared zero-origin audio timeline, not padded decoder duration.
The decoded result, TXT, SRT, VTT and JSON identities and text/timing consistency
are checked, including final revalidation of the pinned bytes. The WAV route
retains its prior schema. Neither route authenticates a product completion
receipt or establishes actual recognition accuracy; use the existing service
receipt verifier and independent ground truth for those gates.

Source regression command (requires locally available FFmpeg and FFprobe):

    python -m pytest -q scripts/qualification/res07/test_score_video_observation.py scripts/qualification/res07/test_verify_subtitle_exports.py
