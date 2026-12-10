# Незалежне приймання звичайного Windows-маршруту Qwen3

**DONE, точний обмежений scope:** `22cc52c857de60a6ffe542d3eca80b6d3e693cf1`, [run 48494028950](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48494028950). Це фактично завершене виконання локальної дослідницької відповіді через звичайний Windows UI, збереження, повторне відкриття, перша зупинка й відновлення власного процесного/мережевого стану. Новий CEU, весь Plan 6, D16-B та реліз не зараховуються.

## Що перевірено незалежно

- Обидва первинні ZIP незалежно завантажено: prerequisite artifact `16376121636`, 44 705 B, SHA256 `38c606e5a3429b2f5c7c54c1ea52b13bd2204c329d05b29cb335df75835cfa98`; ordinary artifact `16376640908`, 63 348 B, SHA256 `29bb4f93aef008933422c10ac710374fdb6a8938482f0e175243835fca052638`. Хеші дорівнюють API та upload logs; усі 20 + 52 записи мають правильний CRC, без повторених імен.
- Первинні журнали jobs `148971722184` і `148972586374` прочитано та збережено без зміни тексту у gzip. Обидва jobs і всі потрібні кроки SUCCESS. Source gate: 70 observer + 228 menu cases, разом 298 різних PASS, 0 FAIL/SKIP. Це кількість тестів; нативні observations рахуються окремо.
- Нативні EN/UK передумови зі синтетичним transport: по 113 checks, 82 введення клавіш, 11 UIA/MSAA станів і 4 вибори меню. Справжній український маршрут: 116 checks, 82 введення клавіш, 11 UIA/MSAA станів, 4 вибори меню, 109.547 s. Незалежно звірено назви, ролі, значення і фокус за первинними snapshots.
- Multiline UIA/MSAA значення Windows містять CRLF. При їх незалежній звірці застосована саме чинна умова pinned `native_federated_provider_smoke.py`: лише CRLF → LF для display value. Первинні ZIP, запити, відповіді, джерела й SQLite-нотатки не нормалізовано. Початкова занадто строга byte-перевірка самого reviewer виявила тільки ці 24 відмінності display endings; product/native приймання не змінювалось.
- Усі 13 реально записаних source bindings незалежно прочитано з точного Git revision: Git blob і SHA256 збігаються; карти до/після execution однакові. Gzip `source-readback.json.gz` містить точні base64 відповіді для повторної автономної звірки без виконання коду.
- Рівно два оригінальні HTTP POST на numeric loopback: перший завершений response з `finish_reason=stop`, другий фактично надісланий до натискання Stop і скасований. Усі raw request/response hashes, одноразові LOCAL_ONLY approvals та operation identities звірено. Підставленої другої відповіді й retry немає.
- Від збереження до повторного відкриття кількість model POST залишається 1. Обидва SQLite архіви незалежно відкрито read-only, integrity check PASS: рівно дві нотатки, стара збережена; текст нової збігається з save/reopen receipt, незмінна primary/reference source snapshot і Unicode slice точні. Після Stop немає третьої нотатки. Реальна operation DB дорівнює первинним ledger receipts: `complete`, потім `uncertain`.
- Перша Stop-сесія завершилась через **0.235 s** після початку натискання, у незмінному 30-second bound. Власний server family quiescent; wrapper exit 0. Server process має записаний exit **1** після requested stop; він не перейменований на normal exit 0.
- Exact owned outbound rule активний до й після native route. Cleanup receipt PASS прив'язаний до того самого executable/rule, original liveness QUIESCENT. Пінований PowerShell спочатку перевіряє quiescence, знімає лише власне правило, повертає всі три початкові profile flags і перевіряє їх рівність перед PASS. Supervisor записав `ALREADY_RESTORED`.

## Попередні FAIL та короткий шлях доказу

Run `48487454010` лишається FAIL через початковий cleanup; `48492692065` лишається FAIL checkout до тестів. Compare `8315b7` → `22cc52c` має три evidence-only commits/10 paths, жодної зміни production, workflow чи probe. Єдине переміщення старого raw member у Git має нуль змінених bytes: довгий архівний шлях став `library-original.txt`.

Незалежно перечитано незмінений оригінальний ZIP старого run: 72 044 B, SHA256 `f850ddda2787aa9b138a5077915d02739321f5fcedd891e132af042f7e4b01cc`, усі 55 entries CRC PASS. Оригінальне внутрішнє ім'я ZIP і його 78 B точно дорівнюють новому короткому Git alias; первинний intake також byte/hash exact. Архів та імена в ньому не перепаковано. Це виправлення зберігання evidence, а не зміна тесту чи продукту.

## Межі приймання

Закривається execution-частина **V3-08** для цієї точної конфігурації: локальна згода → справжня відповідь → окрема generated note → save/reopen → перший Stop → збереження джерела й старої нотатки → owned cleanup. Це корисний доказ для D13 та native command presentation D16, але **NVDA, фізична клавіатура, прослуховування, незалежна мовна/семантична якість, новий untouched holdout, інсталяція й final package тут NOT_RUN**. Реальний model route виконано українською; EN має окремий synthetic-native scope.

Elected common candidate залишається `95699e79ca0d42f2f4456a700c8d60a4ad3b867f`. Цей експериментальний source не можна автоматично переносити на нього або на moving receiver HEAD. Потрібні окреме приймання семантичної якості й перевірка матеріальних залежностей перед candidate carry. Історичні D13/D14/D15/D16/D18 рішення не переписані.

## Повторення перевірки доказів

`python review_native.py .` використовує тільки стандартну бібліотеку та збережені файли, перевіряє архіви, 13 source blobs, snapshots, requests/approvals/ledgers, read-only SQLite, Stop і cleanup identities. Команда не імпортує програму, не запускає native payload, inference або мережу. Її прийнятий результат — `independent-review.json`. Повторне виконання product/native/model під час цього незалежного review: **0**.
