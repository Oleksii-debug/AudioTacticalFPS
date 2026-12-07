# RES-03 — підтвердження переходів і повторне приймання отримувача, 07.12.2026

**DONE (тільки окремий кандидат):** [PR 3078](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3078), source eca553ae4efe7696aeaabcdcaab37aa7cf8e5a0a; [run 47852590634](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47852590634), Windows job 146744912232 і Linux job 146744912722 SUCCESS. Merge e589f97bf47f667e65120d6f5a0c98600ffbc2a4; qualification harness blob 7b3051f89831dd938f7f3386dbcb9d24c6f7a721 збігається з донором #3072 (46 точних доданих рядків); #3072 SUPERSEDED.

Незалежна перевірка первинних ZIP, Python 3.13.5 / FFmpeg 7.1.5: 19 груп переходів, 12 груп маршрутизації (перекриваються), окрема перевірка WAV, MP3, SRT і фрагмента репліки; 11 unittest methods PASS, зокрема 11 negative stage subtests та 7 negative routing tests. [Детальні результати](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3078#issuecomment-7488606142).

| | Windows | Linux |
|---|---|---|
| Artifact ID | 16076196104 | 16073549930 |
| ZIP SHA256 | 659ecf146c674aece1cb0706b7aa8ec5280fe1805fc7e581f6063cd956c431d7 | c4831e8d90e88b776acc5c99d6cf25f94a9ad606a1d7bd2c59ad5c6b7ef4610a |
| Фінальний master PCM, кадрів | 5720027 | 5730723 |
| Тривалість, с (24 kHz) | 238.334458 | 238.780125 |
| Декодовані MP3 кадри | 5720027 | 5730723 |
| Глави / репліки / доріжки | 8 / 48 / 4 | 8 / 48 / 4 |
| Kernel offline | не підтверджено | підтверджено |

49 фактичних викликів синтезу постановки + 3 допоміжні; 296 — розрахункова контрфактична кількість без reuse, 247 — розрахункова економія. Не було другого прогону без кешу. Два контрольовані публічні голоси і кліп реакції через Piper, не професійне клонування. Природність, вимова, емоції та NVDA NOT_RUN.

**Новий незалежний крок:** frozen receiving base c6a41e0ac73b28357c1ac9c4d810713455f65fd9. Цей коміт додає лише цей документ, щоб використати чинний source-only workflow `.github/workflows/res03-real-full-episode.yml` на отримувачі з наступними змінами music/media/UI. Не переносити попередній runtime verdict на новий SHA. Не компілювати та не інсталювати фінальний застосунок. Остаточний статус напряму OPEN.
