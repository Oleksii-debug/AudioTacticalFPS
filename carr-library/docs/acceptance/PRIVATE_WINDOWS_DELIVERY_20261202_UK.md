# Перевірена приватна Windows-поставка — 2 грудня 2026

**DONE для приватного профілю OCR, документів і бібліотеки.** Новий комплект на точному source `50031cc2fa12b8adc9a4583b6d7cfc37ef7c4a91` / tree `42be2a9d0dfed9f7ea5865b18c05369506731f16` пройшов фактичне встановлення у Windows. Після цього два обов’язкові ZIP відтворено з точним збігом усіх 4 321 payload-файлу й передано власникові разом з українською інструкцією, двома квитанціями та окремим архівом доказів. Повна платформа й підписаний випуск залишаються окремими умовами.

## Фактичне встановлення

[Windows-прогін 46804677633](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46804677633), job `143199592255`: усі кроки завершилися успішно. Diagnostic commit `46af7691cc33c8fc523a2220eafdbdb4c1abcedc` виконав checkout саме `50031cc2…`; [точний workflow](private-windows-50031-20261202/executed-private-installed-workflow.yml) й [source-proof](private-windows-50031-20261202/source-proof.json) збережено.

| Умова | Результат |
| --- | --- |
| Установлення з локальних файлів під блокуванням вихідних з’єднань Python і Tesseract | PASS |
| Production pip check, нативні компоненти й self-test | PASS до додавання тестових залежностей |
| ResearchLibrary.cmd і CheckInstallation.cmd для завершеного/незавершеного встановлення | 4 перевірки PASS |
| Справжнє українське головне вікно, wx event loop і завершення | 8 перевірок PASS |
| 10 повних файлів установлених контрактів | **336 різних PASS; 0 FAIL; 0 SKIP** |
| OCR-керування | 26 різних PASS |
| Повний запечатаний payload після виконання | PASS; 4 321 файл маніфесту |

Усі сім незмінних gates — `offline_install`, `production_native_checks`, `shipped_launchers`, `installed_desktop`, `installed_contracts`, `native_ocr_controls`, `installed_payload_integrity` — мають PASS у [початковій Windows-квитанції](private-windows-50031-20261202/windows-qualification.json). [Повний журнал контрактів](private-windows-50031-20261202/installed-contracts.txt.gz) збережено lossless. Source, installed і native counts не додаються як незалежні функції.

Комплект містить CPython 3.11.18, 55 точних залежностей, Tesseract 5.5.4, OCR `eng`, `ukr`, `slk`, `osd` і Microsoft C++ runtime supplement. Build-host використовував CPython 3.11.9. Тестові пакети додавалися до одноразового встановленого середовища після production-перевірок і не входять до запечатаного інвентаря поставки.

[Незалежний огляд первинного artifact](private-windows-50031-20261202/artifact-independent-review.json), SHA-256 `4e13581c8645be96a4c7057dc1b55719b915c04dc6db4f43f6beb94ffdb4d277`, підтвердив 24 ZIP-члени, 23 індексовані записи, 34 source-входи, 264 різні завантажені модулі й точність wheel проти Git: 512 payload-файлів, 441 обов’язковий runtime-файл.

## Архіви, які справді створено й передано

| Обов’язковий ZIP | Байти | SHA-256 |
| --- | ---: | --- |
| Universal-Research-Library-Application-50031cc2fa12.zip | 139 878 579 | `05b34df23478a4ba9a2639a9192f095188f80eb246d602af14e129c02a41d873` |
| Universal-Research-Library-Sources-50031cc2fa12.zip | 311 594 934 | `65ae1363e5f264887121f64ac7d64e659a720fd96678c5a6bd9fc89e857ce243` |

Обидва ZIP потрібно розпакувати в ту саму нову папку й виконати `Install.cmd`. Для запуску українською використовується `ResearchLibrary.cmd --ui-language uk`. [Повна інструкція](private-windows-50031-20261202/START_HERE_UK.txt) описує імпорт, OCR-перегляд, точний пошук і резервне копіювання. Обидві квитанції також містяться в особисто переданому архіві доказів у папці `delivery`.

Використано колесо саме з цього успішного Windows-прогону, SHA-256 `1a2b1722dff2be28a0d4ba850e4efd440f17907b47f7c787d8e3f8a7be3d2eee`. Чинні builders повторно використали 127 звірених кешованих вхідних файлів; старе колесо застосунку не переносилося. 4 318 payload-хешів одразу збіглися з Windows. У трьох дозволених генерованих JSON відрізнялися лише закінчення рядків при тотожному розібраному вмісті; у свіжій стадії використано початкові Windows-байти. Код, wheel, джерела, моделі OCR, DLL та ліцензії не адаптувалися.

Перший локальний виклик `deliver` не мав `carr_library` у шляху свіжого build-host Python та завершився до публікації результату. [Початкову помилку](private-windows-50031-20261202/local-initial-host-import-failure.log.gz) збережено. [Повтор](private-windows-50031-20261202/local-successful-delivery.log.gz) із явним `PYTHONPATH=src` виконав той самий helper і всі gates без зміни коду. [Підсумок відтворення](private-windows-50031-20261202/local-delivery-result.json) зберігає обидві спроби.

[Незалежний огляд готових ZIP](private-windows-50031-20261202/delivery-independent-review.json), SHA-256 `5dec7a0fc62a0bc027eaee7db406ec88fed4ca905a48a4fb22569cf85cf767b6`, потоково звірив **усі 4 322 члени**: 4 321 payload-файл і точний маніфест. Немає зайвих, відсутніх, повторних або небезпечних шляхів. SHA-256 початкового [маніфесту в lossless gzip](private-windows-50031-20261202/bundle-manifest.json.gz): `d47d9d5b31c1c4ac4b2fadbb8fd7057647889ff9e518cecd57da2b122e3d25b5`; це хеш розпакованих JSON-байтів, не gzip-файла. Квитанція у поставці байт у байт дорівнює початковій Windows-квитанції.

Усі шість файлів збережено для приватного завантаження власником; після перенесення їхні локальні контрольні суми незмінні. Архів доказів має 5 522 333 байти та SHA-256 `b1a659ee9efc08d55ee9f901ecabb40004a510e26eec4fd7f74c191969802ea9`, 45 індексованих файлів плюс індекс. [Квитанція фіксації](private-windows-50031-20261202/private-evidence-package-freeze.json) описує саме цей окремий повний архів доказів.

## Публічний обсяг і збережені межі

Тут розміщено вибрані текстові квитанції, хеші та явно описані gzip-похідні. Великі інсталяційні архіви, облікові ID власника, приватні посилання й квитанцію приватного файлового сервісу не опубліковано. [Публічний індекс](private-windows-50031-20261202/evidence-index.json) охоплює лише файли цієї папки; [початковий artifact-index](private-windows-50031-20261202/original-artifact-qualification-index.json) залишається індексом початкового GitHub artifact і не стверджує, що всі його файли включено до цього піднабору. [Опис похідних](private-windows-50031-20261202/public-derivations.json) містить raw/decompressed/compressed hashes та точні заміни двох локальних build-шляхів у журналах.

MiniLM, FFmpeg, native EXE launcher та голосові, музичні й транскрипційні моделі не входять до профілю. `SetupLocalAudio.cmd` після явного підтвердження користувача готує закріплений FFmpeg у зовнішній локальній папці; payload аудіорушія не передається в цих ZIP. Підписаний Setup.exe, повний install/repair/uninstall профіль, ручні NVDA й фізичні пристрої, модельна й акустична якість залишаються окремими умовами.

Пізніший source `55fa` має власні [3 951 source PASS](GLOBAL_FOLLOWUP_20261202_UK.md). [Git-порівняння](global-followup-20261202/private-to-source-identity.json) доводить незмінність production й installer між ним і `50031`; installed-квитанція все одно залишається прив’язаною до свого точного `50031`. Нових тестів, build чи install під час підготовки цієї документації не виконувалося.
