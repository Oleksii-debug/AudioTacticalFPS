# ACE-Step recommended turbo shift comparison: quiet output remains unresolved

The exact one-inference comparison completed on the ordinary Windows runner, but the recommended `shift=3` profile did **not** cure the near-silent output. The original mechanical PCM check passed with peak 7, compared with peak 9 in the shift-1 baseline. Neither that check nor complete observation establishes usable music or a quality acceptance.

## Exact execution and evidence

- Product: `763b4589646bb92a1cfdcfecb939874535f32a58`; diagnostic: `4e6381a0a3f547e98290d6756e8d225ee4112b63`.
- Actual run [47220553464](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47220553464), job `144661348429`: workflow SUCCESS; exactly one inference; original owned worker returned zero and completed cleanup.
- Both source-gate jobs passed all 94 cases with no skips. Their independently retained records are in evidence commit `47371ed35d69e9dde1661169448b028b2b0871d5`.
- Original eight-step shift-1 baseline remains in evidence commit `adf08c120ac5849b840db0cd0b32c747578061af`. Earlier failed diagnostics remain failures.
- This directory preserves 17 complete original JSON files (1,970,859 bytes in total) plus this explanation and the compact acceptance record. Every raw file was independently matched to the length and SHA256 recorded in the original job log.
- Full child: 553,125 bytes, SHA256 `8edbc4958c5ebc608f65df716719574c2f2d9da030d05eb5ab422441b3012f3a`.
- Full summary: 655,300 bytes, SHA256 `f630453a7d2610d38af3f4898abc50dbbd50ea95341a2210e55218ea0e3d0b8e`. Its always-inline copy exceeded that step's aggregate display limit; the complete earlier stdout JSON was recovered from the same log and its original bytes matched exactly.

## What the comparison observed

The actual effective values were shift 3, eight Euler steps, seed 42 and turbo guidance 1. The model bytes, CPU runtime, prompt, duration, normalization, PCM conversion, capacity guards, process ownership and egress conditions were unchanged. The complete runtime manifest remained `e9db089127adf9433f7278241a083e5009ade83b0a7dc52b3813729ceb576d2b`.

Task and batch JSON, token IDs and masks, initial noise, original silence and loaded model key/shape metadata match the baseline exactly. Three conditioning tensor hashes differ (text embeddings and two encoder-state observations); 29 reported numeric statistics differ, with a maximum absolute statistic difference of 0.000019073486328125. This is not an elementwise error bound or proof of a cause.

The final latent has correlation 0.9974795263 with original silence (baseline 0.9956796539), temporal AC RMS 0.06620137990 (baseline 0.06940171361), and RMSE 0.1157139123 from that silence (baseline 0.09508566098). Global latent RMS is dominated by channel offsets and is not evidence of audible modulation.

The original authored 48 kHz stereo FLOAT waveform has temporal AC RMS approximately 0.00000663421 left and 0.00000466722 right, derived as sqrt(recorded RMS squared minus recorded mean squared). These are about -103.56 and -106.62 dBFS, respectively, before PCM conversion. No sample, gain, mixing or normalization was changed during this analysis. The final 480,000-frame mono PCM16 output has peak 7 and SHA256 `84d646f8739ad9884fe07d853eff48fee1a0554b28439ed16b0de6bc1813c992`.

The original loading observation matched 677 DiT and 310 text keys/shapes, all CPU float32, against BF16 checkpoints. **It did not compare loaded tensor values with checkpoint values.** That remains a concrete untested boundary; the records must not be read as proving value identity.

## Documented configuration scope

Pinned upstream [INFERENCE.md](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/docs/en/INFERENCE.md) explains explicit shift selection for turbo. The pinned [Tutorial.md](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/docs/en/Tutorial.md) describes supported shifts 1, 2 and 3 and recommends 3. Shift 1 is supported. The candidate therefore records an explicit recommended profile and a corresponding turbo cache identity; this experiment does not justify describing it as a proved silence fix.

## Actual audio and activation retention

Actions artifact `15782902402`, `ace-turbo-shift3-comparison-4e6381a0a3f547e98290d6756e8d225ee4112b63-1`, was uploaded successfully: 4,839,406 bytes, SHA256 `bfe82759935dbaec8f4648022c36a681590d8e0d23355f11c28165fd4734d792`. It retains the actual authored FLOAT WAV, final PCM and fixed-public-caption activation tensors. Its reported expiration is 2026-12-10T22:55:41Z. The full artifact was not downloaded or executed while making this text evidence checkpoint.

Listening, music quality, the full production cancellation/resume/export acceptance and product qualification are **not** established by this comparison. Distribution remains NOT_CLEARED. No new heavy run or production-main change is part of this evidence commit.
