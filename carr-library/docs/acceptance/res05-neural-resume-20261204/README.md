# RES-05: bounded neural resume probe and native sound-cue component qualification

Date: 2026-12-04. Starting source: cf6654f0289f51192f851c06de547d4e26551319.
Rechecked integration base: 2f6a3bad53762c091b9d8dc26cbccf1817b7697f (18 intervening commits; none changed the reviewed audio files or the new qualification paths).
Product music.py Git blob: bce0f29e3a56766a4e70edbc5b8ba916c1aa150a.

## Bounded neural qualification helper — source candidate

The new scripts/neural_resume_qualification.py uses the existing render_music, LocalModelManifest, digest_file, measure_peak and measure_loudness implementations; it introduces no model engine or downloads. Supply only an already reviewed complete local manifest and a new output stem outside its installation. Nothing uploads files. Do not claim OS-level isolation unless the caller independently enforces it.

Short mode writes a two-second final WAV at 48 kHz. Resume mode stops after the first accepted chunk, verifies no final WAV/receipt was published, verifies the retained chunk's exact file identity and SHA256, resumes the same score and checks both checkpoints, their actual PCM, the exact concatenated PCM of the final WAV, the reported number of reused chunks, the model manifest and the final loudness/true peak. MusicGen uses 25 + 2 seconds and requires the second checkpoint to identify the first checkpoint's SHA256. ACE-Step uses the manifest's configured 10–120-second chunk plus two seconds and explicitly records its independent-chunk contract. The default probe budget limits the first chunk to 30 seconds; a higher budget must be explicit. The upstream ten-second minimum for ACE-Step inference still applies to short output and the second tail. Full-duration long neural composition and transition quality are separate unaccepted capabilities.

Examples (from carr-library, with existing output directory and distinct new stems):

    python -B scripts/neural_resume_qualification.py --engine ace-step --manifest /reviewed/model/local-model.json --mode short --output /local/probes/ace-short.wav
    python -B scripts/neural_resume_qualification.py --engine ace-step --manifest /reviewed/model/local-model.json --mode resume --output /local/probes/ace-resume.wav
    python -B scripts/neural_resume_qualification.py --engine musicgen --manifest /reviewed/musicgen/local-model.json --mode resume --output /local/probes/musicgen-resume.wav

The actual local source-helper test command in a directory with the two exact files:

    python -B -m pytest -q -p no:cacheprovider test_neural_resume_qualification.py

Result: 26 passed in 0.13s, Linux x86_64, CPython 3.13.5, pytest 9.0.2. No failures or skips. Git blobs 25441c509e97abf9b3b248437cb340b2e0a3dd8f (helper) and 5027e56f0dd46ed972165d27f71ddad1534d276d (tests) match the locally executed bytes. These are synthetic-renderer and measurement-double tests of the qualification helper, not actual product inference. The cases include wrong parent, rewritten checkpoint, cancellation publishing prematurely, cancellation ignored, wrong assembly despite a matching final receipt, wrong receipt, silence, excessive true peak, output change during measurement, existing output and output within the model installation.

## Native DSP component — DONE for exact filter replay only

Executed sfx_native_component.py (Git blob 84a6a5c3bd55d1a3c31a8c1ec2e719ba950ddb8b) using the exact filter equations and FFmpeg command from the above music.py blob. Actual FFmpeg 7.1.5-0+deb13u1, binary SHA256 e8a8d46f5225f3062cec7c07fb145d58ae73c603cb740dcd5bad34bfb54e455a, GNU time %M, Linux x86_64. Command:

    python -B sfx_native_component.py > sfx_native_component.json

16 actual FFmpeg renders: four cue families, two identical 2-second renders at seed 0, one 2-second render at seed 2147483647, and one 600-second render at that seed for each family. All PCM mono/16-bit/24 kHz, all exact durations, nonzero peak below full scale, all true peaks below 0 dBFS. All four repeated PCM hashes matched; changing seed changed door/noise but not the deterministic click/chime equations. No final WAV payload is published.

| Cue | 600 s frames | WAV bytes | FFmpeg wall seconds | FFmpeg child peak RSS KiB | LUFS | True peak dBFS | Nonzero samples |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| door | 14400000 | 28800078 | 0.4515 | 32828 | -29.7 | -9.7 | 9587 |
| click | 14400000 | 28800078 | 1.9994 | 32748 | -26.3 | -9.0 | 4474 |
| chime | 14400000 | 28800078 | 3.6342 | 32752 | -22.6 | -6.9 | 49410 |
| noise | 14400000 | 28800078 | 0.2896 | 32508 | -29.4 | -14.6 | 14395580 |

The short-event envelopes intentionally leave mostly silence in long door/click/chime files; this is not 600 seconds of continuous active sound. Noise remains active. RSS and elapsed measurements are of generation FFmpeg children only; loudness measurement is separate. This does not requalify the product's lock, disk admission, recovery, publication, native Windows UI or listening.

Original local JSON SHA256: 5065e8240c26422dbc094db4535fd93efafb21071c7c481d66f8a56dd301ab17.

## Asset and acceptance boundaries

The official [ACE-Step 1.5 model card](https://huggingface.co/ACE-Music/Ace-Step1.5) declares MIT. The [Qwen3 embedding model](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) declares Apache-2.0. The official main repository lists the turbo, VAE and embedding directories plus an unused LM. Neither the card label nor the separate stable-audio-format VAE card establishes the exact downloaded bundle identity, full dependency notices or all distribution rights. The current model adapter uses its existing pinned upstream source and complete local manifest; this work does not change pins or accept licenses for the owner. Actual weights, native ACE-Step and MusicGen two-chunk inference, physical disk exhaustion, Windows/NVDA, listening and final installed product: NOT_RUN in this execution. Local direct GitHub/Hugging Face DNS resolution was unavailable and the local environment had no ACE-Step/AudioCraft packages. No final application build or install was attempted.


## Follow-up — 2026-12-04, probe evidence integrity

Source review began at `395684cf64d782095ac7dabe914b99eb9e31e48e`. Nine additional synthetic tests reproduced false-positive PASS verdicts: wrong model manifest identity, wrong prompt, wrong seed, boolean channel count, receipt modified during measurement, identical-byte WAV replacement, checkpoint state modified during measurement, model identity modified on final verification, and uppercase WAV bypassing the fixed lowercase lock-stem check. Before: 26 PASS / 9 FAIL; after: **35 PASS / 0 FAIL / 0 SKIP**, 0.20 s in the local Linux source-helper environment. Command: `python -B -m pytest -q -p no:cacheprovider test_neural_resume_qualification.py`. Exact tested Git blobs: helper `4fcefd0cd8f63b81240a63fc0325dc43ac326929`; tests `bbbfcd03a1a691d8b012fa6a4090a491cc28d036`. These fixes affect qualification only, not the production audio engines. They bind the requested model and score, JSON types, and file identities through final verification; they do not prove protection against every concurrent filesystem race.

Native FluidSynth shared-library component: **8 successful actual renders and 2 expected failures**, Linux, original worker extracted from product music.py Git blob `bce0f29e3a56766a4e70edbc5b8ba916c1aa150a`, extracted worker Git blob (without its leading newline) `61959bc05f7c1095d866c840e853d4c95b741b80`. Runtime 2.4.4 (Debian 2.4.4+dfsg-1+deb13u1), library SHA256 `d1842aa8e4a303f054ae1740414839ed2881484c81ce5e78e4ef6f648278fca5`; TimGM6mb 1.3-5 SHA256 `c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854`. Debian package copyright identifies SoundFont as GPL-2, not blanket output or distribution clearance. No runtime, SoundFont, model or WAV uploaded.

Synthetic one-note SMFs in Unicode paths, seven programs and seven sample rates (8–48 kHz), one-second-plus-one-frame requests: 8/8 exact native 64-frame-rounded stereo PCM16 geometry, repeat PCM SHA256 identical, 0 overloads. Generation wall 0.050–0.097 s, child RSS 31616 KiB, LUFS -35.5…-27.7, true peak -25.6…-20.0 dBFS. Wrong runtime version and truncated 64-byte SoundFont: both exit 1 before WAV publication. These are native worker calls, not the complete product lock/manifest/render/publication route. Actual model weights, neural resume/inference, physical disk exhaustion, OS-level network isolation, native Windows UI, listening and NVDA remain NOT_RUN in this follow-up.


## Follow-up — 2026-12-04, independent PCM and companion acceptance

Reviewed current product source `5f1e57322b70a64f6a03a17c908ed5774e4ee515`; the existing qualification PR's exact starting helper and test blobs `2dfdd16843a7d6a4e6977e5d25df8b11ce8a3e24` and `901f14ec2c3c81c9f20cb3a184514ac0c634ee7a` were recovered from prior local evidence and matched GitHub before editing. The 52 historical cases passed locally. Ten new negative cases reproduced acceptance of silent PCM, clipped PCM, mismatched peak, float geometry, non-boolean clipped status, negative loudness range, MIDI/SFX companions after cancellation, and MIDI/SFX companions after completed neural generation. The helper now independently checks the exact PCM16 peak while hashing bounded blocks, agrees with the production measurement contract, and rejects unrelated companions without deleting them. Production audio/UI sources are unchanged.

Command in an isolated directory containing the exact helper and tests:

    python -B -m pytest -q -p no:cacheprovider

Before fix: 52 PASS, 10 FAIL (negative cases unexpectedly passed); after fix: **62 PASS, 0 FAIL, 0 SKIP, 0.60 s** (Linux, CPython 3.13.5, pytest 9.0.2). Tested Git blobs: helper `2fb4aadd7d3eeba92a827e3f48cd6b1acab32988`; tests `e4914d848eb2143635aa8ae6b89ffe8d904ba080`. Both equal GitHub candidate `1d30a5d5169ebfd636523d0cf98f1ac38f3dd486`. Baseline log SHA256 `96618247bec08fa8e2b8791fe2034385e2891bc79088222782821f5c7fd35372`; final log SHA256 `88d4505b4aa12c066da89bc9995ec54080f675ee2772a89c42728ed1d28e01e6`.

Real native FFmpeg 7.1.5 component measurement, from carr-library (Linux, GNU time and /usr/bin/ffmpeg):

    PYTHONPATH=scripts python -B docs/acceptance/res05-neural-resume-20261204/native_pcm_check.py

Actual command in the isolated local evidence directory was `python -B native_pcm_check.py`; exact script blob `a0a39eb3fc3d6a6d41eb0778806a40fc823782ca`. Four 2-second mono PCM16 recordings at 48000 Hz, 96000 frames each; independent integer-by-integer calculation matched the streaming peak and splitting at frame 12345 preserved the concatenated sample SHA256 for all four. Generation process elapsed/RSS measured separately from loudness.

| Signal | PCM16 peak | LUFS | True peak dBTP | Generate seconds | RSS KiB | Peak gate |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| tone | 8190 | -15.75 | -12.04 | 0.1041 | 32768 | PASS |
| quiet | 410 | -41.75 | -38.05 | 0.0989 | 32768 | PASS |
| silence | 0 | -inf | -inf | 0.1079 | 32516 | expected reject |
| clipping | 32768 | -1.35 | +0.10 | 0.0951 | 32800 | expected reject |

Native result JSON SHA256 `ff69775c5a8fd0bf27f94e2305af3fa5d50b0c538c99d331babde75787bad07b`. These are real synthetic DSP signals, not generated musical compositions, product routing or neural inference. **DONE: source qualification-helper regression and native PCM component check only.** Real ACE-Step and MusicGen short/resume inference in this environment, long neural continuity, native Windows/UI/NVDA, listening, complete rights review and physical disk exhaustion remain NOT_RUN. AudioCraft and ACE-Step Python packages are absent; direct GitHub DNS access failed. No full application build, installation or download of model assets.
