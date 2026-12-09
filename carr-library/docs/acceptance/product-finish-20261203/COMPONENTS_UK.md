# Поточне приймання Резонансу — 3 грудня 2026

Поточний код і передаваний пакет: `48ca157e7a2464914b24012e35255e2bc7a3c777`. Нижче закриті лише фактично виконані обсяги. Усі поточні execution gates завершені; integrated Windows job144300848126 у run47119911119 — SUCCESS.

| Статус | Поточний обсяг | Доказ |
|---|---|---|
| DONE | Повне owner-встановлення комплектним Python, native/offline функції, обидві мови Search Center NVDA та створення повного ZIP.580 source executions+19 subtests,376 installed executions;271 job-control cases у кожному контексті. | [Owner run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47119916002); [первинний receipt](owner-48ca/success-record.json), [незалежний review](owner-48ca/independent-review.json), [root verification](owner-48ca/root-original-verification.json). |
| DONE | По46 checks і всі12 NVDA speech observations кожною мовою. Повернення до того самого редактора, незмінені draft/scope/source/evidence та точна цитата в clipboard. | [EN result](owner-48ca/en-result.json), [UK result](owner-48ca/uk-result.json), [надрукований acceptance](owner-48ca/acceptance.stdout.json). Event excerpts позначені як tails; повні event bytes не відновлювалися. |
| DONE | Поточні Linux contracts:197 модулів/5591 PASS; native Windows commands:10 модулів/302 PASS і13 native stages. Нуль FAIL/SKIP у цих gates. | [Linux](main-48ca-linux.json), [native commands](main-48ca-native-commands.json), [незалежне root-звірення](main-48ca-completed-root-verification.json). |
| DONE | Реальний готовий до завантаження ZIP, одне розпакування; producer, uploader та GitHub API підтверджують ті самі bytes/SHA-256. | [Resonance-Windows-48ca157e7a24.zip](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47119916002/artifacts/15731191327) — 676146948 bytes; SHA-256`96bf67f58633756188f7f12b743c1bb11472c1714763dfca934265595889a963`. Artifact15731191327, чинний до2 січня2027. |
| DONE | Повний current integrated Windows48ca: 241 source-модуль / 6416 PASS; complete installed bundle / 5604 PASS, 0 FAIL/SKIP; по271 job-control case у source/installed, усі12 modal IDs; реальні install/repair/uninstall та12 обов'язкових lifecycle guards. | [Main run47119911119](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47119911119), [повний receipt](main-48ca-windows.json), [root verification](main-48ca-windows-root-verification.json), [незалежний огляд](main-48ca-windows-independent-review.json). |

[Актуальний execution ledger](execution-ledger.json) зберігає39 DONE scopes,22 первинні FAIL та0 pending execution gates. Фактична інтеграція в`carr-library` і перевірка кінцевих refs записуються в[PR895](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/895). Кваліфікований ZIP лишається прив'язаним до48ca; підсумкові зміни документації не змінюють його код.

Download connector має512MiB ліміт і не прийняв повний676146948-byte ZIP; окремий rehash завантажених через нього bytes не заявляється. Опублікований повний архів не скорочено й не перепаковано. Приватні моделі, Authenticode та фізичне/слухове/Брайль-приймання не додаються як нові gates і не позначаються виконаними. Успішний f66 Literature NVDA scope зберігається лише через [його16 незмінених consumed inputs](modal-control-full-tree-independent-review.json).

## Історія компонентного приймання

Наведений далі первинний запис описує свої ранні SHA та тодішні відкриті умови. Поточний стан визначається таблицею й ledger вище; початкові FAIL та обмеження залишаються збереженими.

### Первинне приймання виконаних складових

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

### Відкриті умови на момент первинного запису

- Перший реальний NVDA-прогін `f4c15990e2eaa74e70ce6eec61ff4b8a4868d527` завершився FAIL до перевірок оголошень: Windows PowerShell не надав `Get-FileHash`. Оригінальний артефакт збережено. Заміна на SHA-256 відкритого файлового потоку в `c046bf00347f33ad39c03f70fe5fc7b46993a5bb` потребує власного фактичного прогону; source-перевірки не підміняють NVDA.
- Owner-прохід має реально зібрати базу, виконати запечатаний встановлювач у новій папці, заблокувати вихідний трафік установлених runtime, перевірити нативний запуск, SAPI/Studio, українські читалки, OCR, MiniLM і конвертер, а тоді створити та опублікувати повний ZIP.
- Перші owner-прогони `dc7cc82d0876ae402d3798b7f6991717ec6dd131` і `d045c524d676cdf1f63df4b260dda8dfa1781c8c` пройшли source-контракти, зібрали залежності/OCR/MiniLM та зупинилися під час legacy `Expand-Archive`. Подальше встановлення там `NOT_RUN`. Оригінальні ZIP, повні журнали та manifest обох FAIL збережено в `owner-install-extraction-failures.zip`; ці FAIL не приховано source-виправленням.
- Приватне ASR-розпізнавання, фізичні пристрої, ручне слухове/Брайль-приймання та Authenticode не оголошуються виконаними. Відсутні приватні активи не замінюються іншим рушієм.
