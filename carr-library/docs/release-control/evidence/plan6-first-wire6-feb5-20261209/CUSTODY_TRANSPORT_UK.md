# Перенесення перших оригінальних артефактів wire6

## Межі цього доповнення

Це окремий транспорт доказів для run **48440216215**, attempt **1**, source
**feb5e6c937f8f46bda96fa20cba3630a329f49ed**. Він не викликає модель, не імпортує
продукт, не запускає evaluator повторно, не замінює перші відповіді й не визначає
якість або завершення Plan6.

Підготовка коду завершена. Фактичний intake ще **NOT_RUN**: перед запуском потрібен
окремо зафіксований `custody-manifest.json` з усіма десятьма точними API ID,
іменами, розмірами, SHA-256, ролями й прив'язками до початкових jobs. Під час
підготовки нові wire6 ZIP не читалися. Правила відбору текстових членів визначені
за оригінальним inventory старого 7aa та звірені з незмінним qualifier/auditor
джерела feb5.

Оригінальний workflow: `.github/workflows/res11-whole-request-research.yml`.
Оригінальна гілка: `res11/plan6-whole-request-regression-20261209`.
Новий workflow має окрему гілку
`res11/plan6-wire6-original-custody-20261209`; публікацією керує головний агент.

## Що зберігається

Матриця має рівно десять ролей: `source`, `native`, `regression-v1`–`regression-v7`,
`aggregate`. Кожен job завантажує лише один ZIP, один раз. Спочатку три read-only
API запити перевіряють повні незмінні записи run, jobs і artifacts. Зіставляються
точні ID, source, attempt, гілка, workflow, висновки jobs, імена, розміри та
SHA-256 артефактів. Перелік має бути повним: рівно десять jobs і десять artifacts.

Отриманий ZIP залишається побайтово оригінальним. Він не перепаковується й не
розпаковується у файлову систему. Python standard library читає кожен член,
перевіряє CRC, заявлений і фактичний розмір та безпечність імені. Intake містить
ім'я, розмір, SHA-256 і CRC32 кожного члена. Перевірений ZIP, часткове завантаження,
API-відповіді, точний manifest і перші помилки зберігаються окремо.

У stdout передаються початковий ZIP та релевантні незмінні члени:

- Для всіх ролей — верхні `.json` і `.txt` receipts.
- Для cohort — `actual/case-01..10/{input,request,response,draft,result,source-metadata-binding}.{json,txt}`,
  якщо вони реально присутні в оригіналі.
- Також — `actual/frozen-corpus.json`, `actual/frozen-policy.json`,
  `actual/result.json`, `actual/source-setup-preflight.json` і manifest backup.
- Повторні копії корпусу в backup/restored directories залишаються всередині
  початкового ZIP та повному CRC inventory.

Відсутній draft або некоректний model JSON не перетворюється на іншу відповідь.
Передаються наявні оригінальні байти, а якість окремо оцінює наступний читач.
Сам транспорт не вважає неповний продукт успішним.

## Межі виконання

Один процес має 240 секунд cooperative deadline, 250 секунд hard deadline та
10 секунд загального TERM/KILL grace. Автоматичного retry немає; дозволений лише
перший push attempt. До старту перевіряються Git HEAD, GITHUB_SHA та чистота
tracked source.

Максимальні межі: 4 MiB ZIP/HTTP response, 8 MiB на член, 32 MiB сумарних
нестиснених даних, 4096 членів. Перед публікацією весь stdout має вміститися в
6 MiB; окремі матричні jobs не створюють спільний великий log.

Authorization надсилається тільки першому GET до фіксованого GitHub API.
Підписані redirects його не отримують, навіть при поверненні до API. Допускаються
лише HTTPS і відомі сховища артефактів, максимум три redirects. URL з підписами,
HTTP bodies помилок, токени й URL-bearing tracebacks у stdout не друкуються.
Поточний токен також перевіряється на відсутність у ZIP і його членах перед
публікацією payload.

## Manifest

Формат `res11-fixed-campaign-artifact-custody/1` має лише такі поля:

- `schema`, `repository`;
- `run`: `id`, `attempt`, `source`, `branch`, `event`, `conclusion`, `workflow_path`;
- `jobs`: десять об'єктів `id`, `name`, `conclusion`;
- `artifacts`: десять об'єктів `role`, `id`, `name`, `bytes`, `sha256`, `job_id`.

ID, ролі, імена та прив'язки artifact-to-job мають бути унікальними.
Імена артефактів додатково звіряються з шаблонами саме frozen whole-request
workflow. Довільні download URL або підміна source/run не приймаються.
Manifest має бути доданий до цієї директорії перед окремим дозволеним
публікуванням transport-гілки. Порожній або синтетичний manifest не підставляється.

## Формат перенесення

Кожен stream має `WIRE6_CUSTODY_V1_START`, послідовні
`WIRE6_CUSTODY_V1_CHUNK` та тотожний `WIRE6_CUSTODY_V1_END`.
У chunk не більше 16 384 символів base64. START/END містять тип stream, ім'я,
роль, artifact ID, original run/source/attempt, SHA-256 manifest, розмір,
SHA-256 payload і кількість chunks. Типи stream: `manifest`, `metadata`,
`zip`, `member`.

Окремі маркери `INTAKE`, `RESULT`, `PROCESS` зв'язують bytes з повним
inventory і першим завершеним bounded process. `ERROR`, пропущений або
повторний chunk, підміна digest чи незавершений process не приймаються.

Чистий JS reader `scripts/read_wire6_custody_log.cjs` можна виконувати у
functions V8 через exported `decodeWire6CustodyLog`, без локального executor.
Він незалежно перевіряє SHA-256/розмір всього ZIP, точність manifest/API records,
порядок та повноту stream і SHA-256/CRC32 вибраних членів. Повне ZIP decompression
і CRC усіх членів виконує зафіксований Python collector у CI; JS не приписує
собі цю перевірку.

Node CLI, коли він доступний:

```text
node scripts/read_wire6_custody_log.cjs --log first-custody-job.log \
  --manifest docs/release-control/evidence/plan6-first-wire6-feb5-20261209/custody-manifest.json \
  --role regression-v1 --custody-source EXACT_CUSTODY_COMMIT \
  --custody-run EXACT_CUSTODY_RUN --output new-custody-intake.json
```

Output створюється лише якщо його ще немає. ZIP base64 можна передати
GitHub create_blob з encoding base64. Члени зберігають точні оригінальні байти,
а UTF-8 text додається лише якщо декодування коректне.

## Перевірки підготовки

У functions V8 виконано **35/35 PASS** синтетичних receiver controls. Серед них
відомі SHA-256/CRC32 vectors, двійковий base64, UTF-8, повний багаточастинний log,
незмінне перенесення некоректного model JSON, втрачений/повторний/переставлений
chunk, підміни source/run/role/manifest, CRC, process status і спроба назвати
транспортний PASS прийманням продукту. Це виключно синтетичні дані.

Python collector містить **47** синтетичних controls без network/model calls;
їхній стан при підготовці — **NOT_RUN**. Workflow вимагає їхнього успішного
виконання перед будь-яким API-завантаженням оригінального артефакту.
Node CLI окремо ще не виконувався; його чиста implementation виконана у V8.

Успішний intake залишає `independent_quality: NOT_ASSESSED_BY_CUSTODY_READER`
і `plan6_acceptance: NOT_DECIDED`. Для фактичного приймання потрібні окрема
перевірка всіх 70 початкових відповідей і решта незмінного Plan6.
