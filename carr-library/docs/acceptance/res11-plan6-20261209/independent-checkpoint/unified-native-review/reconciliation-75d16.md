# Незалежне приймання зведення PR #3649

**Висновок: ACCEPT_PUBLISHED_RECONCILIATION_SOURCE_EQUIVALENCE.** Опублікований commit `75d16b4b60802ec6ea1677b7e7f8aceea1c0963e` має tree `22308ad39ad47cfef51499e3c66f0dbf9ba75c2e` і батьків `642704b62a45dd615f5dae51acf5d972de8568a2` та `9ca13cf1c785953492957e0bb50de2bbb0ef8d4d`. Це коректне зведення вже кваліфікованої CLI/native13 роботи з новішим receiver. Публікувати старіший локальний `c78743847c096a7e17065e13bd9e47bc3c9b9627` не потрібно.

## Що перевірено

Повний Git tree 75d16 дорівнює перевіреному локальному c787 із точно накладеними 20 receiver paths між 209b7148 та 9ca13cf1. Перетин цих 20 paths із сімома paths PR порожній. Усі сім файлів PR побайтово ідентичні c787, включно з двома файлами, у яких виникали конфлікти.

| Файл | Git blob у 75d16 |
|---|---|
| `.github/workflows/res10-ocr-restored-native.yml` | `e07474c2a0f2451f5e7fbaff9522fc292cccc1eb` |
| `.github/workflows/res15-receiver-metadata-publisher.yml` | `b7124f7f6f5173bf555e76869e5a8ddfe47d7bde` |
| `.github/workflows/res15-restored-native-nvda.yml` | `b5070d70b1a97d7d156493a6dc3be880a5b945cf` |
| `carr-library/src/carr_library/streamed_import_cli.py` | `906d734ccf4fdb97c2b7f59c55a0545bc270d2a4` |
| `carr-library/tests/e2e/test_streamed_import_cli.py` | `76285a5374021bed1c9cc5783c6198eac90427b8` |
| `carr-library/tests/ui/native_nvda_research_smoke.py` | `8a0ed0b1a8f5abd1dcaaa4a0a8420a843c543c9d` |
| `carr-library/tests/ui/test_nvda_owned_research.py` | `8c442a8d07be11e7bf9a9626bf595801b1d4086e` |

Перші п’ять blobs також побайтово ідентичні кваліфікованому 642. У probe збережено всі director helpers та `main.director_sequence` із receiver; їх AST ідентичний. `focus_source_continuation`, `search_source_pages`, `main.sequence` і `main.speech` залишилися AST-ідентичними 642. Застарілий другий драйвер `await_search_result` не повернувся.

Усі 68 методів qualified642 і всі 59 методів receiver складають точну множину з **69 методів** у 75d16. Збережено deferred-unwind перевірку director, обидва continuation класи та доповнення research fixtures. CLI зберігає strict existing-library opening, видимий durable request до запуску worker, resume identity validation та всі десять e2e випадків, включно з негативними.

## Незмінні native контракти

- 13 обов’язкових мовленнєвих перевірок, включно з реальною NVDA вимовою видимої локалізованої назви continuation.
- Реальний keyboard focus через Shift+Tab і продовження пошуку через Alt+P; єдиний driver.
- Спільний дедлайн пошуку 20 секунд, speech очікує не більше 12 секунд і лише в межах залишку цього дедлайну; research journey 180 секунд.
- 520 окремих відновлених оригіналів, точні source identities, нові operation tokens, збереження draft/evidence та cleanup.
- Нові receiver director guards і endpoint deadline guards збережені.

## Межі перенесення доказів

Локальний c787 фактично виконав **476 source cases: 452 із точного native workflow та 24 director modal cleanup; нуль failures, errors або skips**. У 75d16 усі 16 модулів цього набору й усі 275 вже наявних support paths побайтово ідентичні. Повторний локальний запуск не виконувався; це перевірка перенесення точного source contract pack, а не новий execution receipt.

Actual native run **48316547261** залишається прив’язаним до **642**: EN job **148355774008**, UK job **148355774324**; кожен має 449 source cases, 53 native checkpoints і 13 speech assertions. Із 287 фактично завантажених тоді product modules у 75d16 побайтово збігаються 266. Усі receiver versions збережено; додаткові зміни щодо c787 стосуються `legacy_reading.py`, `engine_settings.py`, `reading_import.py`, `save_all.py`. Тому старий actual PASS не оголошено новим whole-product PASS для 75d16.

Автоматично запущений exact75 native run **48321914949 завершився SUCCESS**, а його primary artifacts пройшли окремий незалежний verifier: **452 source cases, 53 native checkpoints і 13 speech assertions у кожному з двох Windows jobs EN/UK**. EN job **148366453399**, artifact **16295015412**; UK job **148366453046**, artifact **16295490403**. Це два мовні сценарії на Windows. Усі 288 фактично завантажених product modules відповідають exact75, усі 53 checkpoints із 642 збережено. Реально зафіксовані Enter → чотири Shift+Tab → видима назва continuation від NVDA → Alt+P, нові tokens, сторінки 0/1, 520 точних оригіналів, WASAPI cleanup та graceful owned NVDA shutdown без forced termination. Окремий повний actual receipt: `unified-native-75-review.json`; historical642 збережено без змін.

API також показував success для exact75 director run **48321933316** та metadata run **48321914688**; цей огляд не підміняє їхніх окремих runtime receipts.

Receiver після створення зведення вже просунувся до `95b484ad8c8336d6b2f3db986b20c195e3d49192`. Це окремий стан гілки, а не другий parent 75d16. Жодного push, merge, CI dispatch, app build або install цим оглядом не виконано. Whole Plan6 DONE тут не заявлено.

Повні hashes, AST/method перевірки й module audit містяться у `reconciliation-75d16-review.json`, `source-match-75d16.json`; відтворюваний read-only verifier — `review_75d16_reconciliation.py`.
