# RES-13: Брайль — реальний локальний Liblouis x64

## Прийнятий контракт (DONE)

7 грудня 2026 року [Windows run 47728866584](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47728866584), job 146333351867: 8 PASS, 0 FAIL, 0 SKIP. Точний код продуктового перекладача — `977b03516ba5768e53f21ab60e86b7954ea67360`; контрольний прогін — `966db9328894dfeb690d6de9a661933d12d3c5a5`. SHA Git blob тесту — `05ab44a55ce4151342355227ed056cad54c371af`. Жодної компіляції або інсталяції фінального «Резонансу».

Офіційний NVDA 2026.3.2 portable, отриманий за чинним [manifest](../../scripts/nvda-runtime.json), 70 215 952 байти, SHA256 `daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e`. Реальний Liblouis 3.39.0, PE machine 0x8664, Python x64, Unicode unit 4 bytes, DLL SHA256 `45ff2a7c2885c30445905b01e140bb18adb179268d53bb7187e2e6b49064ce09`. Бінарні файли не переносились до репозиторію.

| Таблиця | SHA256 |
| --- | --- |
| en-ueb-g1.ctb | 446717b55e49ff41aef2c204b58ea1d2872a77a4473a821e766bffd51cee0b4d |
| en-ueb-g2.ctb | 223c22b450b67c2eb9178e193f8bf323d789ab72b4888afe65f973ed016d5e14 |
| uk.utb | cd2cabb0db2d64d10ea33418d1f7e45a27d04e0bec741179d00edaffd8c21c41 |
| sk-g1.ctb | 2725330a91ca3e1cf986340f530f8f644e0c523eb5d5c80f753327efa187a3af |

Підтверджені: чотири наявні еталонні Unicode-послідовності, реальний переклад і публікація UTF-8 з порожнім рядком та завершальним переносом, незмінність первинного тексту, відмова від неавторизованої заміни для кожної таблиці. Повний інвентар таблиць, контрольні суми джерел та результатів — у журналі й артефакті run. Це порівняння з наявними еталонами тестів продукту, не незалежний читач і не тактильна оцінка.

Первинний [run 47728787241](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47728787241) мав 4 PASS / 4 FAIL: діагностика помилково перетворювала `ExportReceipt` на `Path`. Повторне приймання виправило лише перевірку на `receipt.path`. Ця історія не замінена успішним результатом.

## Відтворення

Використовувати окремий тестовий Windows x64 профіль або одноразову GitHub-hosted VM. Не запускати офіційний саморозпаковувач, коли є активний NVDA, не змінювати його конфігурацію або синтезатор. Перевірити повний розмір та SHA256 офіційного архіву до розпаковування. Діагностичний [workflow](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/966db9328894dfeb690d6de9a661933d12d3c5a5/.github/workflows/res13-braille-portable-977b035.yml) зберігає точний спосіб підготовки, без встановлення звукового драйвера.

З папки carr-library та з наявними source-залежностями, в PowerShell:

    $env:RES13_PORTABLE = 'C:\test\verified-portable-nvda'
    $env:RES13_EVIDENCE = 'C:\test\res13-braille-evidence'
    python -B -m pytest -vv -s -rs tests/reader/probe_res13_braille_runtime.py

Шляхи — приклади, не встановлені розташування. Тест підмінює лише `_installed_runtime` для явно вказаного portable каталогу, справжні перекладач, native DLL, file writer і таблиці не замінені. Відсутня або несумісна DLL є FAIL, не SKIP.

**NOT_RUN:** штатне виявлення встановленого NVDA у Program Files, нативний UIA/MSAA діалогу експорту, фізична клавіатура, фактичне озвучення NVDA, незалежний читач, фізичний Брайлівський дисплей і тактильна якість. Розділ RES-13 в цілому IN_PROGRESS. Див. [ручний маршрут](RES13_NATIVE_ROUTE.md).
