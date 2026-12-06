# RES-04 — ручні ланцюги подачі голосу

Це відтворювані приклади наявних типізованих ефектів, не нові спеціальні режими інтерфейсу і не висновок про природність людського голосу.

У студії, в редакторі ланцюга ефектів ролі, задавати ефекти в указаному порядку. Не змінювати оригінал; за потреби зберегти перевірений ланцюг як окремий іменований пресет.

| Приклад | Послідовність |
|---|---|
| Близька подача | lowshelf 200 Hz, +6 dB; gain +3 dB |
| Далека подача | gain -12 dB; lowpass 1800 Hz; reverb room_ms=40, mix=.3, decay=.5 |
| Телефонна подача | highpass 300 Hz двічі; lowpass 2700 Hz двічі |

Контрольні значення вибрані для цього синтетичного експерименту, не є акустичним стандартом чи обов'язковими налаштуваннями для будь-якого голосу.

## Evidence

Pinned tested source: 193523adad55e3f0bc152f44254d889215b7394f. FFmpeg 7.1.5, Linux, Python 3.13.5. Exact extracted process_voice, effect_filters and _extended_effect, controlled CLI boundary; actual WAV input/output. Test: tests/audio/test_res04_voice_distance_native.py. Isolated run 9 passed. Complete repository execution NOT_RUN.

Input: 1 second mono PCM16, 100/1000/3500 Hz, each component amplitude 1200 PCM units; output 2 channels, pan=-1, silent right. Relative level measured over steady 0.4 s, compared to dry render.

| Rate | Chain | Frames | 100 Hz dB | 1000 Hz dB | 3500 Hz dB |
|---:|---|---:|---:|---:|---:|
| 8000 | close | 8000 | 9.44 | 2.89 | 3.00 |
| 16000 | close | 16000 | 9.44 | 2.89 | 2.99 |
| 48000 | close | 48000 | 9.44 | 2.88 | 2.99 |
| 8000 | distant | 8995 | -12.98 | -13.27 | -43.29 |
| 16000 | distant | 17990 | -12.96 | -13.55 | -27.12 |
| 48000 | distant | 53971 | -12.96 | -13.59 | -25.17 |
| 8000 | telephone | 8000 | -38.42 | -0.08 | -36.11 |
| 16000 | telephone | 16000 | -38.31 | -0.18 | -13.71 |
| 48000 | telephone | 48000 | -38.28 | -0.23 | -11.84 |

Reverb extends the processed voice by its measured reflection tail; do not describe distant mode as frame-identical. Input SHA-256 unchanged in all scenarios. Listening on actual voice, preset dialog, physical monitoring, Windows/NVDA and distribution runtime qualification NOT_RUN. No final build/install.
