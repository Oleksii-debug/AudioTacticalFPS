# RES-03 — об'єктивний PCM аудит, 07.12.2026

DONE: незалежна перевірка конкретного контрольного source `ed7891fdadda6cd8164c4c2252e8f4e55f0bca6b`, [run 47866466633](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47866466633), обидві ОС SUCCESS. [Детальний звіт приймання](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3098#issuecomment-7490232672). #3098 merged `448144c98be2764077661d75d4c6c26251e888d6`. Новіші зміни clips/media_worker не успадковують runtime verdict.

| | Windows | Linux |
|---|---:|---:|
| Artifact ID | 16082194760 | 16080319600 |
| ZIP SHA256 | dc9e636426ed3235ae179867de5e926d666a43fc985c939b37baef425e85f86c | f19c58c219d6b6c34844c490c3cb3f859c9fdfea877761207d44bfbdf14931b4 |
| PCM кадри master | 5705842 | 5793295 |
| Секунди (24 kHz) | 237.743417 | 241.387292 |
| Ізольовані ненульові репліки | 48/48 | 48/48 |
| Full-scale samples, репліки / master | 0 / 0 | 0 / 0 |
| Sample peak master, обидва канали (dBFS) | -0.718 | -0.718 |
| RMS реплік, min…max (dBFS) | -22.888…-13.312 | -21.917…-13.082 |
| Найдовший low-energy інтервал репліки, ms | 483.75 | 920 |
| Реакція RMS обидва канали (dBFS) | -29.366 | -29.725 |

Виконано Python 3.13.5, FFmpeg 7.1.5. Команди з каталогу цього документа:
```bash
python -B -m unittest -v test_res03_pcm_audit
python -B res03_pcm_audit.py res03-receiver-windows.zip res03-receiver-linux.zip > res03_pcm_receipt.jsonl
```
6 unittest PASS, 0 FAIL/SKIP; обидва архіви виміряні, exit 0. Скрипт приймає тільки точні ZIP із таблиці; файли ZIP завантажуються з указаного Actions run (закінчення строку зберігання 14.12.2026). Результат JSONL SHA256 `23fdd7b0c263bef3fe28a359af2c10e3c8adf76cbdff0e7d4ef90d622cb3fbc3`. Локально виконаний скрипт Git blob `3ce6828b273d0ea43a99abc4b7fa4f01731d83cc`, тести blob `023bbdc4cb8514942cf87aa13c5871e4f10a70a0`; ідентичність GitHub підтверджено.

20-ms блоки з RMS нижче -50 dBFS — діагностичний proxy низької енергії, не VAD і не поріг якості. Відсутність full-scale samples не доводить відсутність інших спотворень; sample peak не true peak. Ненульова репліка не доводить зрозумілість або правильну вимову. Професійне клонування, слухова оцінка, нативне керування і фактичне озвучення NVDA NOT_RUN. Kernel offline Linux підтверджено, Windows не підтверджено. Не компілювали й не інсталювали фінальний застосунок.
