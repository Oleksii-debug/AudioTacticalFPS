# RES-05: PCM master versus decoded listening copy

Source base: `72e6a5c066e3ed791d8d97134aefd65510379d12`. Reuse the current
transcode implementation, including the independent #426 input lease. The
new measurement is a separate operation over a private generated export with
a fixed demuxer and file-only protocol. It decodes to the FFmpeg loudnorm
filter, not to an intermediate PCM16 file that could clamp an overshoot.
It uses the existing cancellation/diagnostic process contract and verified
file reader, then binds the receipt to the exact encoded SHA-256.

`measurements` and `master_processing.loudness_target` refer to master.wav.
The new `measurement_artifact` field states that explicitly. For non-WAV
exports, `encoded_measurements` independently records the decoded LUFS,
true peak, loudness range, status, SHA-256 and whether the true peak exceeds
0 dBTP. A non-finite value is null, not an invented number. The PCM programme
remains the chapter/subtitle timeline authority. No automatic re-encoding,
gain change or policy to reject a positive true peak is introduced; the
result is reported and the existing status callback gives a warning.
An unreadable encoded stream or invalid/missing measurement receipt prevents
new completion publication. Retained encoded reports must match the recorded
artifact checksum and shape. A revision only changes completed non-WAV
production identity; the shared speech/music/PCM chunk keys stay unchanged.

## Native source-fragment qualification

Linux, Python 3.13.5, pytest 9.0.2, FFmpeg 7.1.5. Real files, codecs and
decoder loudness measurement, exact selected source functions, controlled
subprocess host and archived file/cache dependencies; not a full app run.

27 dynamic/transient cases (24 and 48 kHz), all nine non-WAV formats,
with chapter metadata and Unicode filenames; six silence/short cases;
17 controlled admission/receipt tests. 50/50 passed with the base
transcode and 50/50 with #426 transcode. All 27 numeric measurements
agree across configurations; 21/27 container hashes agree, while separately
encoded OGG/Opus files have different container hashes. No bit-exact
re-encoding promise is made. Six forged or absent completion receipts were
accepted by the old isolated completion verifier; after the new guard all
eight replay scenarios pass (including valid encoded and historical WAV).
The same eight pass with the composed #251 receipt function.

Transient fixture, PCM -14.22 LUFS, -1.22 dBTP:

| Format | Decoded LUFS | Decoded dBTP |
|---|---:|---:|
| FLAC | -14.22 | -1.22 |
| AIFF | -14.22 | -1.22 |
| MP3 | -14.90 | +0.23 |
| M4A | -14.71 | +0.55 |
| M4B | -14.71 | +0.55 |
| AAC | -14.75 | +0.55 |
| Opus | -14.64 | -1.44 |
| OGG | -14.78 | -1.33 |
| WMA | -14.02 | -0.37 |

This demonstrates actual peak overshoot after encoding, not evidence that
every such file clips in every decoder/device. The lossless measurements
match the PCM master. Across dynamic cases the maximum LUFS delta is
0.42 LU; across transient cases it is 0.68 LU.

Real procedural and FluidSynth 2.4.4 scene replay (24.125 seconds, 24 kHz,
synthetic tone foreground, chime clip with trim/pan/fades, positioned ducked
mix, #459 terminal master helper): 2/2 music renders, 14/14 retained
chunks, 2/2 mixes, 2/2 mastered WAVs, 18/18 encoded measurements. Exact MIDI
hashes agree between engines. At the -18 LUFS target, PCM measurements
were -17.97 and -17.92 LUFS; MP3 measured -18.44 and -18.37 LUFS.
All 18 listening copies stayed below 0 dBTP in these particular scenes.
The TimGM6mb SoundFont SHA-256 is
`c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854`.
Local qualification only; redistribution rights are not cleared.

A 120.125-second stereo PCM stream (961000 frames at 8 kHz) was corrected
to -17.95 LUFS and encoded in FLAC, MP3 and Opus. The decoded measurements
were -17.95, -18.45 and -17.95 LUFS; respective true peaks -17.11, -17.35
and -16.89 dBTP. Measurement took about 3.14–3.19 seconds each with no
temporary decoded audio file; max child RSS approximately 94.9 MiB.
This is streaming decoded measurement, not full-duration neural composition.

## Reproduction and limits

From a full source checkout, with a known installed FFmpeg:

    cd carr-library
    PYTHONPATH=src python -m pytest -q -s tests/audio/test_res05_encoded_measurement.py tests/audio/test_res05_encoded_production.py

The second file adds full production, reuse and cancellation regressions,
but those four cases are **NOT_RUN** locally (direct Git clone failed DNS).
Only exact-function replay and real native audio probes are locally qualified.
Full integrated production, native Windows/Studio/NVDA, listening, physical
devices, ACE-Step/MusicGen model inference, OS-level network isolation and
shipping-license clearance remain **NOT_RUN** / open. No installer, build,
canonical merge, external paid inference or private audio was used.
