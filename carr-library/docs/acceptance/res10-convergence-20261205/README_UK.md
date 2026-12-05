# RES-10 — зведений кандидат, 2026-12-05

IN_PROGRESS. Receiver cb62f6867e0ac98d1f54766b25cadf1b028782d2. Зведено 11 донорських PR без повторної реалізації: #2155, #2180, #2206, #2215, #2220, #2225, #2231, #2241, #2244, #2250, #2257. 27 неперетинних файлів; на актуальному receiver кожен попередній blob або відсутність нового файла перевірено, donor blob і mode звірено з точним деревом та PR files. Вихідні PR не закривалися й не зливалися; заміна можлива тільки після приймання спільного кандидата.

## DONE — локальне сумісне тестування (обмежений scope)

49 PASS, 0 FAIL: PYTHONPATH=combined python -m pytest -q test_epub_metadata.py test_metadata_preview.py. Обидва повні модулі каталогу, office_archive.py та обидва тестові файли мають точні Git blobs; EPUB extractor — проєкція семи допоміжних визначень з попереднього архіву, не повний extractor/application. Синтетичні fixtures.

## DONE — ізольований файловий preflight 5000

На Linux, дві окремі тимчасові папки по 2500 файлів, Unicode TXT, вкладені каталоги, два дублікати і два непідтримувані файли у кожній. Для кожної папки: 2496 queued, 2 duplicate, 2 rejected; повтор із власним digest-index: 0 queued, 2498 duplicate, 2 rejected. 20 сторінок на кожен прохід, два скасування посеред сторінки та успішний повтор; 5000 SHA256 незмінні. Чотири проходи: 6.216848 s, максимальна сторінка 0.126257 s; повний wall включно з генерацією і перевірками 8.248462 s; peak Python allocation 12864935 bytes, peak process RSS 120860 KiB. Це реальний filesystem, але синтетичний TXT snapshot adapter та in-memory lookup, не SQLite/library publication. scan_page prefix donor blob 9e5f084abdff59a3eda44ccaf0dd00e31d40ba3c: 359 рядків, 16638 символів, FNV-1a efa89ecf; локальна копія відрізняється тільки одним кінцевим LF. Початковий тест помилково двічі додавав rejected, виправлено саме облік, а не production.

## OPEN — єдиний exact-source gate

Збережено попередні 29 Linux selectors і додано 11 без повторів у чинний strict source workflow. Тестовий маршрут: реальні змішані імпорти, EPUB, метадані, точні OCR/EML/конвертаційні контракти, 5000-file preflight на LibraryApp. Власне виконання CI ще NOT_RUN. test_selected_adapters_native.py залишений для окремого схваленого Pandoc/Tesseract host gate; Windows/NVDA, native short-line quality, 5000 publications, final distribution NOT_RUN. Не інсталювати/не компілювати фінальний застосунок.

## Blob manifest

- #2155 `src/carr_library/extract/ocr_languages.py`: `22c2ad33d06fe8ab593246c021e370b757643364` → `96e67cdbf78dc7ec76f8715a33c47d9f8344d8f1`
- #2155 `tests/extract/test_res10_native_inventory_delimiters.py`: `absent` → `e7174ee830070fb4725ac15b8039cb958e557448`
- #2180 `docs/acceptance/res10-mixed-pinned-order-20261204/README_UK.md`: `absent` → `c88d3067e6a06bff2df23dc6e910c903ac6d100a`
- #2180 `scripts/qualification/res10/mixed_pinned_order_probe.py`: `absent` → `a3f684215897fa531a6b56cfb7481c9194050747`
- #2206 `src/carr_library/extract/document_formats_text.py`: `bceafaae881857d637f8dce7e0f9b9d6592d04e3` → `39c70c9a7ce293e3709a20926e3bc10f4355228e`
- #2206 `tests/extract/test_res10_eml_effective_charset.py`: `absent` → `18e14cdd03a7805313cf68983ac2caf3045b88f9`
- #2215 `src/carr_library/conversion/adapters.py`: `96310d6eeaf0ae134c51fa740beb8f7e93322bae` → `993b3e0086fb6f98d5b3ff4c7ae248d5f10297ac`
- #2215 `src/carr_library/conversion/models.py`: `eedd0780c167f101b7493f0186fc406739c95f0e` → `a46136eb89241f401591446639dbf74e5c2f0e73`
- #2215 `tests/conversion/test_selected_adapters.py`: `0d07412d22bc535a2e3348045e9d023969a14a2b` → `9cabef7faf58d7d41568d8122b3011f6408bb1ed`
- #2215 `tests/conversion/test_selected_adapters_native.py`: `7a36325add9bcf8c5bd29258846b83f33037ce4b` → `02f25b8870d227113c6c3bceda7494f9c3acaf6e`
- #2220 `src/carr_library/ingest/scan_pages.py`: `3ee6a5765cf838a5e60574944739d968a5a99502` → `9e5f084abdff59a3eda44ccaf0dd00e31d40ba3c`
- #2220 `tests/ingest/test_scan_pagination.py`: `953dc1557250277e092f3436c121c04973900193` → `6e5ad699a3b1c90dbbfb631e80d06fc8679c3ae2`
- #2225 `docs/acceptance/res10-mixed-rotation-20261205/README_UK.md`: `absent` → `dd73bf7729a63c3569747049d5d2cd8530c25996`
- #2225 `scripts/qualification/res10/mixed_rotation_probe.py`: `absent` → `f9efda356bd63ab6665ae9ef9cfb95ffff55a4fd`
- #2231 `docs/acceptance/res10-pinned-readback-20261205/README_UK.md`: `absent` → `818e8c5465376053657f413d3f22fb7bd7fbdde6`
- #2231 `scripts/qualification/res10/short_direction_probe.py`: `absent` → `26665e35d6f4ee8b30aa0ee722f4e63bbab432db`
- #2231 `src/carr_library/extract/pinned_tessdata.py`: `13541a673d10fec4a9599879e7954ff90ec092e3` → `b129bac6e85557e718e9ed694c57462f19c30b28`
- #2231 `tests/extract/test_res10_pinned_staged_readback.py`: `absent` → `e4f2c49ce21983a0ce4b225de3e038cba17a500c`
- #2241 `src/carr_library/conversion/service.py`: `da6f56e3e5624437c85c337b00e689f1274c63ac` → `a917b5c7f2a3ddfa54d3792b250809f38525725d`
- #2241 `tests/conversion/test_conversion.py`: `ba877b3a6b8cf5e67a57a09d83b2c6a2e84b9fac` → `30d35112379ecd3c816457add39fda0f7cd5b9af`
- #2244 `src/carr_library/extract/ocr_orientation_bridge.py`: `4570018cda3fcbf1f132fea6d560a8b2cb972938` → `58d8fef067ab7d7796d78ad0d2cefdbb35b70f85`
- #2244 `tests/extract/test_ocr_orientation_cancellation.py`: `4182dd9dda7223479306b5774296c4cdc77d395e` → `69716e54f5d52fc9c93e4279d9b2a71b390d7891`
- #2244 `tests/extract/test_res10_orientation_layout.py`: `absent` → `c94d523f499cdc5009002ff05d4419959b2e57d6`
- #2250 `src/carr_library/catalog/metadata_preview.py`: `300732fcc195d6a30dcc1c190eea3b5cc2eb2542` → `083178609ba23cb6c548fc87adb97fddd7bd1d07`
- #2250 `tests/catalog/test_metadata_preview.py`: `dd59b871a5ca3842c14b4ecab3bfbaa6bb58a834` → `f9f567bda41d6e62590cf2493f48105b7e6931de`
- #2257 `src/carr_library/catalog/epub_metadata.py`: `f006f38332eac1544345f0e384d684c0f0ea5257` → `2c3ecfb4c6c0b014be40e552af3aa146f4266ef0`
- #2257 `tests/catalog/test_epub_metadata.py`: `3dcac1a6ec1d3f7947894afb3f4fc3ab04c2679d` → `7f00e2fe0e438affc20fa2eb7fc99df1b40483e4`
