# Приймання виконаних складових, 3 грудня 2026

Цей запис закриває лише наведені виконані роботи. Повний поточний Windows-пакет має окремий прогін встановлення; підготовлений код, черга CI і компонентний PASS його не замінюють.

Первинні журнали та квитанції зібрані в `product-component-evidence-20261203.zip`. Індекс `product-component-evidence-index.json` містить точні джерела, розміри та SHA-256 кожного з 26 файлів. SHA-256 ZIP: `59683aacd191adb41485ca98e7b2da56dc6f6f8a4585b5262ee29fbc7ce16a41`. У ZIP також збережено первинний невдалий NVDA-прогін; це не пакет лише успішних результатів.

| Статус | Реалізований і виконаний обсяг | Точне джерело та доказ |
|---|---|---|
| DONE | Читалка зберігає визначену мову через технічні межі довгого тексту та скидає її на справжніх межах. 524 різні локальні PASS; початкові 14 FAIL збережено. | `a8f05e9f926c4f925a0e79617ce25850af87d963`; `reader-evidence/` у ZIP. |
| DONE | 128 перевірок приватних OCR-контрактів, незмінності вхідних файлів і прав передачі. | `f9824c655bfe4d706ed0dc7fcda3b68ec4c516bf`; `res10-evidence/` у ZIP. Це не закриття подальшого installed OCR-прогону, який знайшов застаріле очікування ліцензії. |
| DONE | Поточний контракт черги відтворення, інструкції встановлення та передача core-пакета без додаткового native runtime. 151 PASS на Linux і ті самі 151 на Windows. | `b2c5b9da17f4503e9b41511095e2b6e2f2709fbc`; [Windows/Linux run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47004353859). |
| DONE | Справжнє Windows-оновлення Inno A→B, реєстрація, блокування запущеної програми, відкат, резервна копія та відновлення, Repair, Uninstall зі збереженням користувацьких даних. 262 source PASS і всі нативні gates PASS. | `b2c5b9da17f4503e9b41511095e2b6e2f2709fbc`; [run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47004353823); оригінальний `managed-update-b2c5b9da-evidence.zip` та точні квитанції всередині компонентного ZIP. |
| DONE | Одне явне підтвердження локального встановлення; режим без підтвердження нічого не створює; процеси й журнали належать операції. На Windows: 108 PASS і 12 subtests, 0 FAIL/SKIP. | `d045c524d676cdf1f63df4b260dda8dfa1781c8c`; [run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47005999287); оригінальний ZIP та logs/XML у `owner-helper-evidence/d045-windows/`. |
| DONE | Запечатані незмінені first-party засоби підготовки приватної транскрипції входять до інвентаря базового комплекту; зміна байтів виявляється. 108 переносних PASS і 12 subtests; один явно Windows-only SKIP. | `707e27221e62f8cec7e08b8869f095d477ca4edf`; відновлені точні log/XML/receipt у `owner-helper-evidence/`. Приватні worker, Python і моделі не поширюються. |
| DONE | Встановлена програма автоматично знаходить лише свій повністю перевірений локальний FFmpeg; явний вибір лишається авторитетним. 40 нових перевірок плюс 3 перевірки інвентаря, 0 FAIL/SKIP. | `592ce6d7df1246998509be28ceeb322466a550d1`; `current-audio-and-inventory.xml`. Нативне автоматичне знаходження має окремий installed gate. |
| DONE | Один повний ZIP із запечатаним payload, маніфестом і відповідним вихідним кодом; точна перевірка після запису; заборони передачі native runtime/FFmpeg збережені. Чотири повні модулі: 169 PASS, 0 FAIL/SKIP. | `6952dd5a0e751a0332328826de91e0800ec217fc`; `6952-complete-delivery-contracts.xml`. Це приймання пакувальника, а не вже створеного фінального Windows-дистрибутива. |
| DONE | Українські назви, стани й довідка двох читалок; переклад не звертається до wx із фонового потоку; текст, голосові та командні IDs збережено. 141 PASS, 0 FAIL/SKIP; незалежний перегляд ACCEPT. | `2a74b1e803f66153e184cc2e0e25cfce0753c2db`; окремі `final-reader.log` і `final-reader.xml` поряд із цим записом. Нативні українські проби включено до owner-проходу. |
| DONE | Підготовка наданого приватного Whisper через новий доступний діалог: точне джерело, окремий standalone runtime, незмінені helpers, копіювання з перевіркою інвентаря та явний перегляд. 48 нових PASS без пропусків; повний суміжний набір — 285 PASS, один старий Windows-only SKIP; незалежний ACCEPT. | `bb6d551ae78f3077d75e90456c23fd457ff334e5`; `asr-setup-final-exact.log` і `.xml`. Receipt — `PREPARED_NOT_EXECUTED`; справжнє розпізнавання не виконувалось. |
| DONE | Виправлено конкретний Windows build blocker: pinned ZIP компілятора розпаковується стандартним Python без несумісного успадкованого PowerShell-модуля. 7 PASS і 10 subtests, 0 FAIL/SKIP; незалежний ACCEPT. | Код `assemble_owner_delivery.py`, Git blob `a6b854e41984ce35964966f3df9e2fd415959026`; тести `192bd4cc226acc8d8c2d671c734c8e35bf38fcce`; `owner-toolchain-extraction.xml`. Native rebuild залишається окремим gate. |

Повторні прогони та різні операційні системи не додаються як незалежні функції. Старі результати прив'язані до своїх SHA; вони не оголошують PASS нового зведеного commit.

Після зведення читалки, ASR-підготовки, bundle helper, пакувальника й extractor виконано шість повних змінених модулів: 196 PASS, один старий Windows-only SKIP і 10 subtests. `composed-final-contracts.xml` зберігає цей локальний integration-прохід. Він не дублюється як 196 нових функцій і не підміняє installed-прогін.

## Відкриті умови поточної поставки

- Перший реальний NVDA-прогін `f4c15990e2eaa74e70ce6eec61ff4b8a4868d527` завершився FAIL до перевірок оголошень: Windows PowerShell не надав `Get-FileHash`. Оригінальний артефакт збережено. Заміна на SHA-256 відкритого файлового потоку в `c046bf00347f33ad39c03f70fe5fc7b46993a5bb` потребує власного фактичного прогону; source-перевірки не підміняють NVDA.
- Owner-прохід має реально зібрати базу, виконати запечатаний встановлювач у новій папці, заблокувати вихідний трафік установлених runtime, перевірити нативний запуск, SAPI/Studio, українські читалки, OCR, MiniLM і конвертер, а тоді створити та опублікувати повний ZIP.
- Перші owner-прогони `dc7cc82d0876ae402d3798b7f6991717ec6dd131` і `d045c524d676cdf1f63df4b260dda8dfa1781c8c` пройшли source-контракти, зібрали залежності/OCR/MiniLM та зупинилися під час legacy `Expand-Archive`. Подальше встановлення там `NOT_RUN`. Оригінальні ZIP, повні журнали та manifest обох FAIL збережено в `owner-install-extraction-failures.zip`; ці FAIL не приховано source-виправленням.
- Приватне ASR-розпізнавання, фізичні пристрої, ручне слухове/Брайль-приймання та Authenticode не оголошуються виконаними. Відсутні приватні активи не замінюються іншим рушієм.


## Фактичне Windows-оновлення core-18 на 6fb

`DONE` — точний [run 47013337505](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47013337505), job `143936503500`, source `6fb797caaaa8eff63e63105635f19b3b3c8236cc`: вісім повних source-модулів, 265 PASS без помилок і пропусків. Реальні Inno install A→B, Windows registration/Vault, live-app exclusion, full-wrapper rollback, backup/restore, update, Repair, Uninstall та збереження джерел користувача завершились PASS. A має незмінний source `665acf2c1fdb5a30a05ef31c482eb02dcaf1e141`.

[Квитанція](managed-update-6fb-native.json) зберігає фактичний native report, кожний source-підсумок та metadata оригінального evidence artifact `15680298529`: 85 177 байтів, SHA-256 `9d6034a53e9b7dfc2a3e7c36683044a326a5bc134ce279dbc70fd761d9b63879`. Це дані GitHub про артефакт; окремий локальний byte-audit ZIP тут не заявлено.

Цей PASS закриває саме core-18 managed scope. Повний owner/audio-successor комплект і пізніша зведена ревізія мають окреме приймання. Фактичний report зберігає `NVDA NOT_RUN`, `Authenticode NOT_CLAIMED` і `production publisher NOT_CONFIGURED`.


## Windows source-контракти пакування на 26e

`DONE` — сім повних модулів, 286 PASS без помилок або пропусків у [run 47017606466](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47017606466), job `143950929409`, source `26e812883ec7062a570c5d9ecd07f6daeac26969`. Серед них 35 випадків повного `test_local_native_setup.py`, включно із сімома перевірками точного Unicode-шляху й відмови від чужого/порожнього/надмірного shortcut-результату.

[Квитанція](native-setup-source-26e.json) містить кожний фактичний підсумок. Вона також зберігає окремий native FAIL: ZIP-імпорт `carr_library.storage` до offline pip. Нативну інсталяцію й фактичний IShellLinkW-ярлик на цьому старому head не оголошено успішними. Виправлення двох package markers і реальний isolated-wheel regression з `47aa40b` мають власне нове приймання.


## Повторне фактичне Windows-оновлення core-18 на 26e

`DONE` — точний [run 47017606432](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47017606432), job `143950930142`, source `26e812883ec7062a570c5d9ecd07f6daeac26969`: вісім повних source-модулів, 266 PASS без помилок або пропусків. Справжні Inno install A→B, Windows registration/Vault, live-app exclusion, full-wrapper rollback, backup/restore, update, Repair, Uninstall та збереження джерел користувача — PASS. Незмінний A: `665acf2c1fdb5a30a05ef31c482eb02dcaf1e141`.

[Квитанція](managed-update-26e-native.json) містить первинний native report, вісім source-підсумків та metadata оригінального artifact `15683522334`: 85 378 байтів, SHA-256 `fc7ec919a6cd1fda1edb4f17132b0dab9542ef1fbea8e7325c7379c7a2a9ae5b`. Прочитано фактичний job log і GitHub metadata; окремий локальний byte-audit ZIP не заявлено.

Прийнято саме core-18 `665acf2→26e`. Цей результат не підміняє приймання повного owner/audio-successor пакета, пізнішого зведеного source або NVDA. Первинні `NOT_RUN`, `NOT_CLAIMED` та `NOT_CONFIGURED` у звіті збережено.


## Windows OCR на 26e та Linux owned-translation на 8766

`DONE` — [OCR run 47017606444](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47017606444), job `143950930011`, source `26e812883ec7062a570c5d9ecd07f6daeac26969`: усі 16 source-модулів (1 390 PASS) і 12 installed-модулів (483 PASS), без помилок і пропусків. Два справжні wxMSW прогони дали 28/26 перевірок, порожні errors та однакові SHA-256 шести модулів. [Квитанція](ocr-26e-windows.json) зберігає первинні звіти, кожний підсумок і metadata artifact `15686100046` (35 696 байтів, SHA-256 `c5990466070d04c0a51fdd6d03c18a2ddd1a1732a96598d51f9e2378f4ab0f5c`). Ці шість вихідних файлів окремо звірені з f57; повний f57 package run, ручне NVDA й OCR accuracy цим записом не прийнято.

`DONE` — [Linux run 47019908926](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47019908926), job `143958705805`, source `8766a4d9a563ac91e22aa1f32154c9f931a50a37`: 285 source та 92 installed виконання без помилок і пропусків, включно з окремими source/installed TCP suite. Перевірено 454 installed Python files. [Квитанція](translation-8766-linux.json) та [точний обсяг](../RES09_OWNED_TRANSLATION_20261203.md) зберігають синтетичну межу inference, справжнє завершення власного Python child та відмінності від нового stdin/setup/UI. Artifact `15684951606`: 239 200 байтів, SHA-256 `fbe8a9eb0f9ff8efc2195959e1bebf4671fabf8dfe707c58796426b6e2079316`.

Повторні source/installed результати не підсумовуються як незалежні функції. Обидва записи спираються на прочитані фактичні logs і GitHub artifact metadata; окремий локальний byte-audit ZIP не заявлено. OPUS direct smoke не замінює завершений application probe або незалежний мовний перегляд; поточна квитанція моделей лишається `NOT_REVIEWED`.


## Контракти V3, незалежні формати та setup на 26e

`DONE` — [V3 run 47017606396](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47017606396): на кожній із Linux і Windows завершилися всі 23 source-модулі (524 PASS), 22 installed-модулі (473 PASS) та 2 numeric-loopback модулі (57 PASS), без помилок і пропусків. [Квитанція](v3-contracts-26e.json) зберігає повні module inventories, обидві ОС, їхні точні журнальні підсумки та окремі original artifacts. Це повторені контексти на source `26e812883ec7062a570c5d9ecd07f6daeac26969`, не сума нових функцій і не current-product model/NVDA verdict.

`DONE` — [audiobook run 47017606542](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47017606542), job `143950930036`: 13 source і 13 installed boundary cases, три справжні EPUB через EPUBCheck 5.3.0, три DAISY через локальні DTD, з окремими invalid EPUB/XHTML controls. [Квитанція](audiobook-validators-26e.json) містить обидва повні первинні native reports і точну metadata artifact `15684036532`. Використано синтетичний PCM та справжній production/FFmpeg path; слухове приймання, reader interoperability, NVDA й повний DAISY rule set залишаються `NOT_RUN`.

`DONE` — [owner-setup source run 47017606407](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47017606407), job `143950929410`: чотири повні модулі, 110 PASS та окремо 12 subtests. [Квитанція](owner-setup-source-26e.json) виділяє справжній ізольований Windows JobProcess і не переносить його PASS на синтетичні native-composition байти, повний owner install, Unicode shortcut або пізніший source.

Усі три записи прив'язані до точного 26e та прочитаних фактичних logs/metadata. ZIP bytes не пройшли окремого локального аудиту в цьому записі. Пізніший зведений пакет має власні gates.


## Виконаний bootstrap wheel та source-контракти аудіо на 47aa

`DONE` — точний [run 47025023082](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47025023082), source `47aa40b685f53a9f950089260b1b910a453e0793`, job `143975688406`: Linux Ubuntu 24.04, CPython 3.11.18; усі три повні модулі пройшли без помилок і пропусків. `test_local_setup_runtime.py` дав 67 PASS, `test_source_wheel.py` — 32, `test_owner_local_updates.py` — 69; разом **168 виконаних тестів**, без підрахунку повторів як незалежних функцій.

У тесті справжньої збірки sdist/wheel виконано обидва окремі процеси `-I -B -S`: native bootstrap і full-setup job factory. Побудований wheel містив markers `storage` та `citations`; кожний завантажений application-модуль належав ZIP loader цього точного wheel, без установленої чи source-підстановки. Реальний attach guard викликав типізоване скасування до публікації. SHA-256 wheel до й після кожного процесу збігся; буквальне значення створеного wheel-хешу журнал не друкував, тому його не вигадано в записі. Два процеси входять до вже порахованого тесту збірки, а не додаються до 168.

Source-сценарії збереження аудіо перевірили незмінну початкову квитанцію, перший відкат до A, ідемпотентне відновлення після переривання публікації перед/після ready, точний health/bootstrap виняток, другий перехід B→C і відкат до B, відмову після зміни доказів та нормалізацію регістру Windows-шляху. Це виконані source-транзакції з контрольованими payload і fault injection; вони не підміняють справжнє встановлене Windows-аудіоприймання.

[Квитанція](setup-bootstrap-audio-source-47aa.json) містить кожний первинний підсумок, точні source blobs і metadata artifact `15687473010`: 5 152 байти, SHA-256 `250624c9fbec4a1e5ed05f5b0d045661893aac7919666e8cc50f80a924cb1665`. Прочитано повний фактичний log і metadata; окремий byte-audit ZIP не заявлено.

Наступний Windows job `144028180203` на зафіксований момент `2026-12-03T05:13:56Z` стояв у черзі. Нативні owner install, FFmpeg A→B→C/rollback, Unicode shortcut і NVDA цим Linux-результатом не прийнято. Пізніший зведений source має змінені setup/runtime файли та власні gates; цей запис залишається прив'язаним до 47aa.


## 3 грудня 2026 — прийняті складові зведеного source f57

Усі записи нижче стосуються точного `f57c6d330053e3bddc8c6c2f5fab196874185533`, tree `47ce537dc1344641849642aa6f4bb43d4f296427`. [Зведена квитанція](current-f57-completed-scopes.json) зберігає повні модульні підсумки, первинні native reports і точні artifact identities. Прочитано фактичні повні logs; окремий byte-audit ZIP у цьому записі не заявлено.

| Статус | Виконаний обсяг | Прямий доказ | Межі |
|---|---|---|---|
| `DONE` | Windows OCR, імпорт і відновлення: 16 source-модулів / 1 390 PASS, 12 installed-модулів / 483 PASS; справжні native OCR controls — 28 і 26 checks. | [Run 47031485618](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47031485618), job `143997139211`. | 0 FAIL/SKIP. Ручне NVDA та OCR accuracy qualification залишаються `NOT_RUN`. |
| `DONE` | Бібліографія: усі 27 обов'язкових модулів / 1 082 PASS; 108 native checks для стилю, експорту, клавіатури та clipboard. | [Run 47031485644](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47031485644), job `143997138700`. | Файловий вибір у контрольованих шляхах; native file pickers, manual keyboard, NVDA та installer `NOT_RUN`. |
| `DONE` | Контракти V3 на Windows і Linux: на кожній ОС 23 source-модулі / 524 PASS, 22 installed-модулі / 473 PASS, 2 numeric-loopback модулі / 57 PASS. | [Run 47031485687](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47031485687), jobs `143997139376` та `143997139786`. | 0 FAIL/SKIP у всіх названих повних модулях. Повторені контексти; не приймання якості перекладу. |
| `DONE` | Три EPUB через справжній EPUBCheck 5.3.0 та три DAISY через локальні DTD; invalid EPUB/XHTML відхилено. По 13 source та installed boundary cases PASS. | [Run 47031485712](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47031485712), job `143997139291`. | Синтетичний PCM і справжній FFmpeg. Слухове приймання, зовнішні читачі, NVDA та full DAISY rules `NOT_RUN`. |
| `DONE` | Windows contextual commands, draft recovery та source/installed native flows: 10 повних модулів / 302 PASS, усі 14 первинних native reports PASS. | [Run 47031485645](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47031485645), саме job `143997139804`. | Синтетичні provider/inference сценарії позначено в оригінальних reports. Інший integrated-desktop job цього run завершився FAIL; його результат не переноситься на цей обсяг. |
| `DONE` | Windows signed-client contracts та доступний Help/status/import: 11 source-модулів / 225 PASS, один exact installed-origin PASS, 10 справжніх native checks. | [Run 47031485588](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47031485588), job `143997138956`. | Production authority `NOT_CONFIGURED`; NVDA та production installer upgrade `NOT_RUN`. Це не Authenticode-приймання. |

Source/installed/OS-контексти перекриваються; їх не додано як нові функції. Повна поставка лишається `IN_PROGRESS`: owner run `47031485661` зупинився на неприйнятій model receipt до acquisition, а Windows owner job був пропущений; actual NVDA та завершений переклад мають власні відкриті gates. Окремий Windows integrated-desktop job `143997139707` виявив ранній timeout у post-commit PDF fixture і вичерпав 12-хвилинний aggregate source budget. Наявність успішних складових не змінює цих FAIL/NOT_RUN.

