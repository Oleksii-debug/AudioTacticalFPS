# DONE — сумісність збережених історій перекладу Qwen і Hy

## Виправлення й точна версія

Атомарний commit `d09c460c95a373420640f4de64f7abf6218eb4ed`, дерево `b8f36921ec1d9f0d42ac8dd37da22cdd4491ea6a`, база `730934e44f4761453443677a36336aaf78c03c84` змінює рівно три файли: спільну перевірку стану перекладу та два чинні модулі регресій. Цей пакет зберігає первинні результати, команди, негативні контролі й повні карти входів. Він не змінює продукт.

Дві опубліковані гілки присвоїли версії `/6` і `/7` різним перекладачам. Старий канонічний код читав Qwen `/5`, `/6`, `/7`, але відхиляв правильну історію Hy `/7`. Виправлення читає обидві опубліковані історії за точно зв'язаними provider/model, зберігаючи їхні початкові правила поділу тексту.

| Історія | Прийняті версії | Нова історія після виправлення |
|---|---|---|
| Qwen з точним штатним provider/model | `/5`, `/6`, `/7` | `/7` |
| Hy з точним локальним model | `/6`, `/7` | `/6` |
| Історичний generic local Hy | `/4`, початковий generic-поділ | Без зміни політики |

Чужі provider/model, невідомі версії та невідповідні chunk-політики відхиляються. Перевірки згоди, запитів, прийнятих квитанцій, ledger і джерела збережені. Старі документи не переписуються й не перенумеровуються. Нової версії формату не введено. Незмінні Qwen splitter, тіло generic/Hy splitter і код producer; зміна стосується лише допуску двох уже опублікованих історій.

## Виконане приймання

**DONE: 34 повні модулі, 1 000 різних основних випадків PASS, 0 FAIL, 0 SKIP** у трьох звичайних source-групах чинного `scripts/ci_check.py`:

| Група | Модулі | PASS | Фактичний час |
|---|---:|---:|---:|
| Історії Qwen/Hy, loopback | 3 | 144 | 18,214 с |
| Суміжні source-модулі | 30 | 852 | 12,042 с |
| Runtime wire, loopback | 1 | 4 | 0,609 с |

Збережено jobs2, первинний 600-секундний ліміт окремого модуля, строгі collection/JUnit/skip/selector-перевірки. Numeric loopback дозволено лише для вже допущених повних модулів. Усі 2 517 Git blob/розмірів входів відповідають атомарному commit; до- і після-карти всіх трьох груп побайтово рівні. Виконання відбулося на checkout бази730 з точним трифайловим накладанням; commit d09 створений після нього без зміни виконаних байтів. Ці два факти не підміняються одним SHA запуску.

Нові випадки створюють справжні producer-checkpoint через чинний сервіс і синтетичний HTTP, з реальними квитанціями. Перевірено Unicode/буквальні пробіли, межі512 UTF-8 байтів, відновлення й повторне відкриття, export, повний backup/verify/restore/rebackup, чергу та завершені завдання, зв'язок з базою й незмінність історичних байтів. Штучні HTTP-відповіді не є оцінюванням реальної моделі.

## Початкові результати збережені окремо

- На незміненому production730 повний Hy-модуль дав **60 старих PASS і 17 нових FAIL**: правильні опубліковані Hy7-квитанції не допускались або отримували неправильний історичний поділ.
- Початкові convergence-контролі дали **13 PASS**, включно з чинним Qwen7, історичними Qwen5/6 і generic Hy4.
- Попередня спроба вибрати одну функцію з `--allow-loopback` була **відхилена чинним runner до запуску тестів**. Це не FAIL продукту. Відмову збережено в `baseline-hymt7-writer.log.gz`; потім виконано дозволений повний модуль без зміни guard.

`tests/loopback/test_res12_qwen_versioned_backup.py` не входить до чинного numeric-loopback allowlist і залишається **NOT_RUN**. Його не додавали до дозволів і не запускали обхідним способом. Заявлені1 000 випадків — саме34 дозволені модулі. Належні сценарії backup/restore історій виконано в чинних допущених adapter/convergence-модулях.

## Докази й відновлення після збою середовища

Первинні `.json`, driver та всі `.json.gz` карти входів скопійовано точно. Шість початкових `.log` збережено як детерміновані gzip із mtime0; `log-preservation.json` містить розміри й SHA-256 початкових та стиснутих байтів. Для кожного gzip перевірено точне відновлення початкового журналу. `atomic-source.patch` походить безпосередньо з Git-різниці база→d09.

Під час подальшого незалежного перегляду executor став недоступним. Первинний source-report і журнали в workspace вціліли; зовнішній worktree та середовище зникли. Після відновлення цей крок лише перечитав Git і збережені файли, перевірив їхні хеші та сформував пакет. Нічого не відтворювали з пам'яті, тести й build повторно не запускали. Первинна неповна незалежна перевірка через помилку її parser обліковується окремо; наступна завершена квитанція reviewer не змінює первинних результатів.

Installed-кваліфікація наступної спільної композиції належить до окремого приймання. Новий Windows native/Setup/NVDA, моделі, слухання і FINAL усього продукту цим пакетом **не підтверджені**. Штатні writer-політики залишаються Qwen7/Hy6.

## Повний перелік виконаних модулів

| Повний модуль | Основні PASS |
|---|---:|
| `tests/assistant/test_res09_chunk_separators.py` | 26 |
| `tests/assistant/test_res09_cli_boundaries.py` | 22 |
| `tests/assistant/test_res09_export_folder_binding.py` | 20 |
| `tests/assistant/test_res09_export_payload_integrity.py` | 32 |
| `tests/assistant/test_res09_inline_literals.py` | 30 |
| `tests/assistant/test_res09_inventory_case_boundaries.py` | 26 |
| `tests/assistant/test_res09_join_consumers.py` | 32 |
| `tests/assistant/test_res09_literal_reconciliation.py` | 129 |
| `tests/assistant/test_res09_local_detection_receipts.py` | 21 |
| `tests/assistant/test_res09_probe_export_binding.py` | 22 |
| `tests/assistant/test_res09_qwen_control_preflight.py` | 50 |
| `tests/assistant/test_res09_qwen_receipt_json.py` | 31 |
| `tests/assistant/test_res09_resume_admission.py` | 49 |
| `tests/assistant/test_res09_runtime_probe.py` | 61 |
| `tests/assistant/test_res09_runtime_probe_wire.py` | 4 |
| `tests/assistant/test_res09_section_receipts.py` | 28 |
| `tests/assistant/test_res09_structure_job_compatibility.py` | 6 |
| `tests/assistant/test_res09_structured_export_cancellation.py` | 21 |
| `tests/assistant/test_translation.py` | 41 |
| `tests/assistant/test_translation_advanced.py` | 17 |
| `tests/assistant/test_translation_checkpoint_validation.py` | 14 |
| `tests/assistant/test_translation_local_wire.py` | 34 |
| `tests/assistant/test_translation_markdown_boundaries.py` | 49 |
| `tests/assistant/test_translation_structure.py` | 17 |
| `tests/loopback/test_translation_local_adapter.py` | 77 |
| `tests/loopback/test_translation_qwen_adapter.py` | 40 |
| `tests/loopback/test_translation_schema_convergence.py` | 27 |
| `tests/storage/test_translation_structure_backup.py` | 3 |
| `tests/test_translation_cli.py` | 12 |
| `tests/ui/test_res15_translation_lifecycle.py` | 16 |
| `tests/ui/test_translation_advanced.py` | 10 |
| `tests/ui/test_translation_dialog.py` | 16 |
| `tests/ui/test_translation_locale.py` | 8 |
| `tests/ui/test_translation_structure.py` | 9 |
