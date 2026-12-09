# RES-02 — реальна двомовна читалка OmniVoice AVX2 / FULL, 2026-12-08

DONE — обмежене приймання зареєстрованого локального голосу на точній ревізії, не приймання всього RES-02.

- Виконана ревізія: `d897df5e0b69af127a1ff677b5ab12141822eaef`; продуктова база `2e623591bcc53322ad5e8d67ea64ba4082968e76`. CI перевірив рівно чотири діагностичні додавання.
- [PR #3287 (CI ONLY, DO NOT MERGE)](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3287), [Windows job 147346989749](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48028451441/job/147346989749): completed/success, 2026-12-08 09:34 UTC.
- [Артефакт 16153857950](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48028451441/artifacts/16153857950): незалежно завантажено, 9057 bytes, SHA-256 `80f54cf8d58c19099b14ee0fb4cc2e5e53eb30a9c52f145b25ead32caa7dcfbd`, CRC усіх ZIP members PASS. Чотири JSON: ffmpeg-runtime, physical-runtime, public-weight-hashes, reader-evidence. Аудіо немає.
- Engine `kx47-omnivoice`, adapter `kx47-omnivoice-5-avx2-quality`, CPU AVX2, 200 chars, 16 steps; synthetic profile `local-8bc91b685beebf292f1e708fdb099c03:voice`. Один синтетичний англомовний референс, en та uk.
- Runtime digest `e49a8fac70765600f5c8dc2765c74110ae302061a13ec0db19e62ba9dc061a8a`; два pinned GGUF, native DLL/capability.exe та FFmpeg пройшли перевірку хешів. FULL py3langid 0.4.0 / NumPy 2.3.5. 646 оголошених кодів каталогу не є доказом 646 озвучених мов.

## Первинні результати (reader-evidence.json)

| Випадок | Мова / span | Результат |
|---|---|---|
| missing_voice | — | PASS; no PCM/cursor advance |
| unsupported_language | — | PASS; no PCM/cursor advance |
| unassigned_auto_route | — | PASS; no PCM/cursor advance |
| first_stopped | en [0,84) | 111840 frames |
| first_retry | en [0,84) | 111840 frames |
| second_auto_after_reopen | uk [85,158) | 103680 frames |
| explicit_uk | uk [85,158) | 103680 frames |

Чотири валідні ненульові mono PCM 16-bit 24000 Hz; англійська пара має однаковий SHA-256 `1f1aedefab78d691ad7282091cb8d90e10e2aca94481cc6f2e7815be370f45aa`, українська пара — `806c5825adbd521f192e4d0e8abb8d27ddcb098681c9c6bf5b416985f24438d0`. Не стверджуємо чотири незалежні модельні результати лише за фактом чотирьох PCM. Автоматичний перехід усередині речення після крапки з комою, explicit uk, закладка, reopen, resume, незмінність оригіналу, відхилення зміненого джерела та завершення PASS. Шість сесій з перевірками source authority. Фаза final-runtime-and-source на 668.187 s; діагностичні watchdog stack snapshots під час довгого CPU inference не є помилками виконання, але latency потребує оцінки.

## Відтворення

[Точний workflow](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/d897df5e0b69af127a1ff677b5ab12141822eaef/.github/workflows/res02-ci-only-omnivoice-mixed-full.yml) та [probe](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/d897df5e0b69af127a1ff677b5ab12141822eaef/carr-library/scripts/res02_omnivoice_mixed_reader_probe.py). Workflow invokes runpy with explicit --toolkit, --reference, --transcript, --ffmpeg, --output, --source-commit and --authorized-synthetic-noncommercial. Use only synthetic input, exact pins, isolated library; no private recordings or final application build.

## Receiving tree and limits

Receiving HEAD `a0f0d7e8f90a6c3d7cacef53903d2ecd5a94cec6`: 8/9 explicitly imported source files have identical Git blobs to executed source; `runtime_settings.py` changed from `2a1fff5aab996473ef50d92a4222d71e97fc5b2c` to `d50ea4ba32bfd1b546c986c791bdd7c277d52c13` (registration recheck for _ProfileSpeechEngine; OmniVoice remains separate). No fresh whole-tree inference claimed.

Physical playback, native keyboard, NVDA, SAPI 4, installed desktop: NOT_RUN in this test. Listening, voice similarity, acoustic stress: NOT_DECIDED. Actual completion simulated by explicit playback acknowledgment, not device playback. Distribution NOT_CLEARED: GGUF weights CC-BY-NC-4.0, FFmpeg exact diagnostic build has its own obligations. No commercial release qualification. No production code change in this evidence PR.
