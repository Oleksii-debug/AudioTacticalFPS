# Закрите приймання восьми оригінальних архівів CI

**Усі вісім початкових ZIP фактично прийнято: `ORIGINAL_ZIP_BYTES_AND_CRC_ADMITTED`.** Повний журнал підтверджує успішне виконання незмінного читача, збереження результатів і точну передачу всіх публічних записів. Цей коміт лише закріплює вже отримані оригінали та похідні звіти; нових продуктових виконань він не запускає.

## Фактична ідентичність

- Run **47650760803 / attempt1**, workflow **442982916**, event `push`.
- Control **`c8f9b40a97684b84bb4a750f8dad239e47653a4c`**, його root **`205ff0901c171464dc5866b5ba33715f17d3ddf9`**.
- Єдине job **146086020293**, runner **1000511571**.
- Старт job **2026-12-06 12:42:16 UTC**, завершення **12:42:57 UTC**; усі **21 зафіксований крок SUCCESS**.
- Цей evidence commit має єдиного parent — фактичний control C8f9. Product tree залишається **`9485d25241ac03db11f5078d2956da86d2004b50`**; джерело C12, owner O8d, їхні контролі й користувацькі файли не змінюються.
- Документаційна гілка: `docs/owned8-results-c12-638-20261206`. Попередні author/independent reviews та старий README залишаються історичними знімками підготовки; фактичні результати наведено тут.

## Повнота й цілісність оригіналів

Один повний decoded joblog збережено у UTF-8 з початковим BOM, **3335 LF**, без CRLF і без U+FFFD. Його повне читання з Git blob побайтно збіглося з отриманим оригіналом.

Прочитано **2504 framing events / 54 повні records**: один receiving report, вісім повних inventories, вісім descriptive outcome summaries і 37 оригінальних receipt texts. Кожен `BEGIN → CHUNK → END` перевірено на точний порядок, суцільні індекси, кількість chunks, довжину UTF-8 bytes та SHA256. **Відмінностей або пропущених records немає.** Обидва зовнішні статуси — `ALL_EIGHT_ORIGINAL_ARCHIVES_READ`.

Підсумок восьми архівів: **1471 member**, **8 949 696 B** початкових ZIP та **48 356 642 B** розпакованих member bytes. Статуси взяті саме з фактичних admission records; зелений статус job не підміняє перевірку даних.

| Компонент | Original artifact ID | Members | Raw ZIP bytes | Original SHA256 |
| --- | ---: | ---: | ---: | --- |
| managed | 15980771214 | 66 | 207603 | `2407b378c0194c1b041ee8f94111ac791949959fb3f448be0a812c1e963d5016` |
| piper | 15980949228 | 28 | 97258 | `a81b1c98c1297a4ba6f22d9855c39b359f1c31895840da12a91d97a6fc2e6dec` |
| midi | 15980814464 | 13 | 24223 | `cd775c5b177a080ab46467045b80a8436cf14034091c3a929d25e9b13699b815` |
| carr_a1 | 15982268144 | 380 | 736614 | `4222de5415a2005e10aacab3080d0c5294db2a0b1275e267acc2a1a8e19778fa` |
| native256 | 15983468262 | 16 | 48047 | `ac03efe606b725f157cf7960b03bc163f44f059ac57bcf0dc682f5413c032489` |
| hymt | 15984982736 | 413 | 2222093 | `2a119cbdf8237bde95e23b9b8ea19cd16ab8f37d51c40bcd80e8bb9171ca3d9b` |
| studio | 15985084245 | 35 | 399255 | `8915d4cf810ba12a4041c57b387e9749452099ae5c6606ec73c708e53ff43347` |
| carr_a2 | 15986692775 | 520 | 5214603 | `342fb74c6ab29c18669c166a0bb24a95e065923e228694b343f06c992be9c644` |

Кожен complete component report містить повний inventory, actual outcome summary, ідентичності оригінальних frames і ті самі вибрані оригінальні receipt texts. Source/head/run/attempt/job/artifact bindings звірені між записами й попередньо прийнятими API identities.

## Фактичні результати й межі

### Managed

Source **17 модулів / 504 пройдені cases** та installed **12 модулів / 298 пройдених cases** збережені окремими фазами. Native migration receipt має **15 іменованих criteria**, PASS, **530.5459999999998 s** за deadline 660 s і `protected_fixture_cleanup=PASS`. Actual source A `665acf2c1fdb5a30a05ef31c482eb02dcaf1e141`, source B C12, schema 5→6 та зовнішній V6 host залишаються явними. Native update/repair/uninstall квитанція також PASS. Сирі native receipt bodies не публікуються: тут лише прийнята проєкція дозволених полів та їхні ідентичності.

### Piper

У поточних original TXT підтверджено **88 модулів / 5527 PASSED parent rows**. `piper-result.json` має **сім фаз PASS**: чотири початкові реальні синтези — три українські голоси та один англійський — і один selective rerender, разом **п'ять фактичних викликів**. Completed reuse та restore виконали по нуль нових синтезів. Присутні два chapter WAV, master WAV/MP3, чотири stems, timeline і subtitles; independent backup/restore має `original_audio_detached=true` та `restored_output_confined=true`.

Оригінальне поле **`kernel_offline=false` збережено**. Human listening/voice cloning, фізичний playback/microphone, NVDA та installed application acceptance цим source/native receipt не заявляються. Попередні 305 native checks не додаються до 5527 parent cases.

### MIDI

Фактичний `native.xml` має **30 унікальних testcase pairs**, 0 failures/errors/skips. `unicode.xml` має **один** case, який точно збігається з одним native case: `tests.audio.test_res05_native_fluidsynth_profile::test_real_backend_resumes_and_rejects_tampered_soundfont[library]`. Це **не 31 unique**. Control head C745 та його C12 product scope залишаються окремими. Незалежної post-cleanup absence або фізичного/людського підтвердження не вигадано.

### CARR a1

Історичний **FAILURE збережено**. Common CASE описує 8503 rows: 8502 PASSED і 1 FAILED; шість bootstrap cases цей незмінний regex не охоплює. Окремий попередній повний joblog має точну популяцію 284 вибраних модулів.

В original TXT є 285 receipt-shaped рядків, зокрема `other/test_second.py` поза цією 284-module population. Його збережено як фактичний рядок, без перетворення 285 parser rows на 285 вибраних модулів. Mixed `1 failed, 69 passed, 95 subtests passed` summary також збережений буквально, хоча all-passed-only parser не заповнює його числові поля. Успіх другої спроби не переписує цей результат.

### Окреме native256 CI-maintenance джерело

Original receipt підтверджує **256 = 8 + 178 + 70** пройдених cases, окремі **95 subtests**, wrapper returncode 0 і три фактичні isolated CPython3.11.9/CP1252 children. **Усі 31 input pins та collection IDs незмінні.** Source — `ad59e2c2c32915a94283e66bb62a931338705650`, control CC3e. Installed wheel/owner installation залишаються NOT_RUN, full Studio workflow — NOT_CLAIMED; результат не підміняє C12/O8d.

### HyMT

Current original receipts мають PASS для **independent source-built installed application**, **489 Python files**, незмінні source/bundle/original inputs. Звичайний application path має два напрями: **EN→UK 18 POST** та **UK→EN 27 POST**, разом **45**; по шість exports у кожному напрямку.

Прийнятий inventory містить 45 application request/response pairs та **136 native request/response pairs**. Index має `OBSERVED` і порожній errors list. Число 136 описує наявні діагностичні пари і не перетворюється на незалежну атестацію model weights.

Після owned stop: `stopped=true`, фактичний `returncode_after_owned_stop=1` збережено; bridge STOPPED, owned family stopped, registered=false. Firewall cleanup підтверджує 29 власних rules, потім **0 remaining**, відновлені профілі й PASS.

Оригінальні обмеження залишаються точними: model identity NOT_ATTESTED, actual model inference NOT_INDEPENDENTLY_ATTESTED, API weight attestation=false, server egress/linguistic quality/NVDA NOT_RUN, rights REVIEW_REQUIRED. Нової оцінки якості мов або повтору model corpus96 немає.

### Studio

Actual XML observation: **29 771 testcase elements / 29 771 unique classname-name pairs**, **211 skipped**, **0 failures/errors**. Collection receipt також містить 29771. Original suite header має **tests=29 805**.

**Різниця 34 між header і testcase elements залишається UNEXPLAINED.** Її не названо typed subreports. Незмінний `require_pass` закономірно записав descriptive refusal через skips; це не приховано й не скасовує приймання точних ZIP bytes/CRC.

Фактичні окремі TXT також зберігають local translation HTTP 97, MP3 boundaries 784, installed receipt 30 та strict recording 81 модуль / 2261 cases. Ці популяції не додаються до великого XML без окремого обґрунтування.

Початковий Studio joblog залишився недоступним після єдиного `Transport closed`/0 B запиту, без повтору; ці нові факти отримано з того самого actual artifact у контрольованому owned8 читачі.

### CARR a2

Attempt2 SUCCESS залишається окремим від a1. Actual integrated TXT має 284 strict module receipts і 8503 common CASE rows; повний попередній joblog охоплює 8509 parent IDs, включно із шістьма bootstrap cases, та окремі 244 subtests.

Installed bulk XML має фактичні **7332 + 173 = 7505 testcase elements**, без adverse elements. Header count A 7359 залишається окремим; різниця не перейменовується на subreports без явного оригінального маркера. Оригінальні standard installer result/setup/toolchain receipts підтверджують install/repair/uninstall і збереження даних. Authenticode, NVDA, окремий unprivileged account та native network trace цим CARR receipt не заявляються.

## Два явні public-text omissions

Усі members пройшли byte/CRC admission. Через наперед заданий public output budget не надруковано:

| Component / original member | Байти | SHA256 |
| --- | ---: | --- |
| HyMT `source-before.json` |1565136|`fa69d4a0db3bf8ddb9cdb3eec25cac906d774fff42240083a3cd3fbb30083d0c`|
| Studio `audio-source.xml` |4812806|`1594f64ac1c3fa4c66c6991011709534c7beb8da7838587b1ee320035b8b9f68`|

Ці originals повністю збережені у retained packet; їхні inventories та описові результати присутні у перевірених frames. Загалом виведено **2 148 847 B** вибраного original text.

## Збережений пакет і ledger

[Retained artifact 15987658310](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47650760803/artifacts/15987658310): **95 602 261 B**, SHA256 **`70b1d6f5fe3d00d8ca0568502dcf9c29c9903ee9efe1e3aead7061b553deee79`**. Ідентичність підтверджена actual upload step і public outer records. Retention manifest: 715028 B / SHA256 `d408f961970c5bb8ecc33e461896886b45636985484df9df2d7d82fc6928f4b7`.

Авторизований cloud run виконав **по одному додатковому raw-download action кожного з восьми вже наявних оригіналів**. Поточний receiver після його завершення виконав **рівно один повний joblog request**, **0 artifact requests**, **0 component API requests**, **0 локальних матеріалізацій**. Це різні записи ledger; вісім raw-перенесень не приховано під нульовим лічильником receiver.

Нових продуктових тестів, builds, моделей, first-freeze, користувацьких архівів або ручної оцінки якості не було. Оригінальні FAIL/skips/unknown fields не змінено.

## Незмінні файли

| Файл | Git blob | Байти | SHA256 |
| --- | --- | ---: | --- |
| [Повний joblog](github-job-146086020293-original.log) | `3ad81aa682095e8f2b8bdaa0092c1dea9418fc2c` |5791569|`345b82a24af8e9792002290163fb68c888b2ef12b2b450d667a61af566a8afdb`|
| [Повний receiving review](receiving-review.json) | `b337b0eaf92bf327c8b0886413d5673d4f5eeb01` |117986|`1eb32ee8a091b8345c0dd27e61c3ac2560a773d0e2d17f9991fa91a6f928a449`|
| [Оригінальний master](owned-original-admission.json) | `a32c134cfb0de157f9572992c17cb9fbcbb079a9` |6983|`7a460a7371090eb4326bca31c44e5fd557c82baf1aaf5bfdb8b465f9c0a4c4e2`|
| [managed.json](managed.json) | `3994dc414debe599f524ca0ee93a60c58a8fb3ad` | 108016 | `19dfdbdabe643c57181ffc382c754e92345bbe324d5e5a3fbea48c50181d3edc` |
| [piper.json](piper.json) | `0f1bd78cd8ed22f93f6377df044aa24407c223d8` | 157164 | `b882cdf1b62243b674688183adc2ac0b7e4132973ed98d74e6ba28d09f525ad7` |
| [midi.json](midi.json) | `6dd1d4c1b5ec2bd18da6bce5cd966e95710e8a89` | 50207 | `511de89d85be9317a83a850448b2c91ff4271cf48f4a5ddff821f68de87d0881` |
| [carr-a1.json](carr-a1.json) | `c6b21d550fe1df7e4df389ee62171aead2211b43` | 884928 | `95686d8bfc92711e6c4ed2cbcbcc87930f970d91d5a84f9ca39908dc84f62f21` |
| [native256.json](native256.json) | `5b354c4a6acaabeedd2dd565c5d09b6c6874e2db` | 565324 | `3eb0fb955d0ff312bc972e2056787ea6df0beffacdf4645b17c642d5ab4a07bd` |
| [hymt.json](hymt.json) | `a5bc6ba9c052a10648e3cf1692b9b477f818c70a` | 2246520 | `b82d39b6697250f9bb4212d82dce90da98b799e9d69a429a18d8cfaf62a6b974` |
| [studio.json](studio.json) | `3d5daac6529ec4978952674d8509b656190d122d` | 91148 | `02bd554fbf483503453253f632e6f391b54d0a0c24003b017cebdb4375660e69` |
| [carr-a2.json](carr-a2.json) | `5e0f7b0eae00801f63ecddc780148eba6ff751d8` | 1082868 | `bffcdd6baa509786bc1f904df54aa354266c637bb74c6ec41d1629bc6a0ce73e` |

Усі 11 повторно використаних blobs повністю прочитані й побайтно перевірені до цієї документаційної публікації. Повний review містить 54-record index, обидва outer frames, actual per-component scope та всі точні bindings.
