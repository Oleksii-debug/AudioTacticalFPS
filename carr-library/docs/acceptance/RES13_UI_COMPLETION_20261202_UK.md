# RES-13: українські й англійські підписи пошуку, перекладу, бібліографії та рушіїв

## Результат і точна межа приймання

**`DONE` — визначений нижче UI-обсяг [PR #921](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/921) має завершені програмні докази.** На Linux і Windows ті самі **14 обов’язкових наборів дали 445 PASS, 0 FAIL, 0 SKIP**. Окремо завершено **46 перевірок реальних wx-діалогів** перекладу й бібліографії українською та англійською. Прийнято контракти локалізації, збереження даних та конкретний нативний сценарій створення/закриття цих двох діалогів. Машиночитний стан — [acceptance-summary.json](res13-ui-20261202/acceptance-summary.json).

Цей обсяг охоплює підписи результатів пошуку, діалоги перекладу й бібліографії, а також відображення профілів локальних рушіїв. Повна платформа, локалізація всіх інших вікон, ручне приймання NVDA, фізична клавіатура, live Word/Zotero та встановлений фінальний випуск залишаються відкритими. Результати попереднього RES-11 описані в [окремому прийманні](RES11_INTEGRATION_20261202_UK.md).

## Ідентичність коду та походження

| Межа | Точна ідентичність |
|---|---|
| Опублікований код UI | [`3152272f3807c322695f36ca61f24bdd40e5284a`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/3152272f3807c322695f36ca61f24bdd40e5284a) |
| Дерево коду UI | `8c01c9c1efc2959444a86ef5f05c805aa70fd6ad` |
| Локальна ревізія спільного прогону | `879e988a071ee8574cf2ce5293f551d580db715d`; усе дерево байтово тотожне опублікованому `3152272` |
| Фактична база UI | `2488e9ffdd18bf476d99ffc4e865dd6bcda74c6c`, дерево `f45ac4b009a302739dd43e5a1753708c37df63e7` |
| RES-11 parent фактичного merge | `a8e247dfd14e4db6056e2f15a446989ce2de01b8` |
| Паралельний reader/audio parent | `c4c53ded17a822b65a777a880f8b980758d104d4` |

[Маніфест коду](res13-ui-20261202/source-manifest.json) містить усі **24 змінені шляхи** між фактичною базою й кодом UI: 11 runtime-модулів, 10 тестових файлів, один Windows-сценарій та два історичні документи донора. Для кожного наведено Git blob, SHA-256, розмір і точну ревізію компонента, з якою збігаються байти. Нові файли цього пакета приймання не зараховано до тих 24 шляхів.

Для рушіїв повторно використано [PR #883](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/883), head `fb2df16883828fa33163ce2e5b2d562928c46e87`: UK/EN-відображення разом із захистами часткового відображення та модальної згоди з [PR #861](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/861), head `03eaadb7bc5390f55a0e221ee427b2f8965b2cc6`. Рушійний код збережено точно; окремо виправлено лише неправильно типізовані тестові дані. Пошуковий компонент походить із `87b739fec096c4b9ce499c070dc98c328d35168c`, переклад і бібліографія — з `5c078b10d8aab0d132614607db0563293dd959c4`.

Спільний `studio_dialog_language.py` повторно використано байт у байт: blob `7b36b90dd7da4b5cae2bda8e794068ec53f5e066` з наявного донора `0260e38bb72e0ef4990559845e60bd711671ed50`. Один helper обслуговує рушії та нові словники діалогів. Пошук розширює вже наявний механізм `search_caption` / `search_labels`. Повні зв’язки компонентів — у [composition-receipt.json](res13-ui-20261202/composition-receipt.json).

Два документи [рушійної локалізації](RES13_ENGINE_LOCALE_NATIVE_UK.md) та [цілісності відображення](RES13_ENGINE_PROJECTION_NATIVE_UK.md) збережено як історичне походження й маршрути ручного приймання. Їхні старі числа та середовища не переносяться на нинішнє дерево. Поточні результати визначає цей пакет.

### Успадковані зміни reader/audio

Незалежна [перевірка фактичного merge](res13-ui-20261202/res11-actual-merge-provenance-review.json) підтверджує включення всіх **173 шляхів PR #898** з точними mode/type/blob: 173 exact, 0 змінених, 0 втрачених. Повна [матриця об’єктів](res13-ui-20261202/res11-actual-merge-object-comparison.json) окремо показує шість reader/audio-шляхів, успадкованих від `c4c53de`; вони лежать поза delta PR #898 та поза 24 новими UI-шляхами.

Окремий [запис завершення RES-11](res13-ui-20261202/res11-pr-closeout.json) фіксує повторне API-звіряння всіх 41 donor PR: вони закриті, очікувані heads збережено, записи `DONE` стосуються прийнятого інтегрованого програмного обсягу. Це завершення походження попереднього етапу; воно не розширює кількість UI-тестів або статус повного продукту.

У `reading_desk.py` додано рівно три рядки: два коментарі та `self.cancelled.clear()` після чинної перевірки closed/busy/current і перед незмінною перевіркою бібліотеки та видимого джерела. Це дозволяє новій явній команді читання продовжити роботу після вже завершеного скасування. Зайнята або закрита читалка повертається до цього очищення. Усі шість успадкованих файлів залишаються байтово тотожними паралельному parent і в коді `3152272`. Окремий [read-only огляд](res13-ui-20261202/res13-inherited-reader-audio-review.json) не виявив конкретного дефекту сполучення з UI.

Чотирнадцять UI-наборів не містять трьох успадкованих reader-тестових файлів. Нового PASS для цього reader/audio-обсягу тут не заявлено. Попередні RES-11 source/model-результати залишаються прив’язаними до `f19b972746878af79184a3242572f88f0bf88fe3` та явно названих test-only доповнень: **ціле дерево фактичного merge `2488` не оголошується тотожним `f19`**.

## Що змінилося та які контракти збережено

| Ділянка | Підтверджений результат | Межа даних і повноважень |
|---|---|---|
| Результати пошуку | UK/EN-заголовки колонок і деталей у `SearchModel`, `SearchPanel` та federated search; старий виклик без language має English fallback | Ключі й порядок колонок, row header, ширини, workspace/ref/revision, цитата, бібліографічне посилання та непорожня причина залишаються первинними значеннями |
| Мова пошукового UI | Реальні конструктори трьох panel-класів передають `frame.ui_language`; покрито uk, en, відсутнє/None та невідоме значення | Колонки фіксують мову під час створення; нового механізму перебудови вже відкритих вікон немає |
| Профілі рушіїв | Локалізовано власні підписи, доступні назви й повідомлення; reused захисти не допускають команд під час часткового відображення або закриття | Імена, ID, engine-коди, шляхи, SHA-256, ліцензії та references залишаються буквальними. Згода звіряє покоління, список, reviewed object і вибір навколо модального діалогу |
| Переклад | Локалізовано власні підписи, прогрес, підтвердження та відомі помилки | Незмінні typed request, профіль/fingerprint, точний source, language pair, budget, title, glossary, структура, decline/cancel і перевірка після підтвердження |
| Бібліографія | Локалізовано власні підписи, доступні назви, статуси та запити на збереження | Style ID, citation locale, name mode, format ID, розширення та filter pattern збережено. Destination approval захоплюється до overwrite-питання; `NO_DEFAULT`, `require_absent`, decline і worker identity збережено |

Перекладаються лише визначені шаблони. Джерельний текст, результат перекладу, згенерована цитата, користувацькі назви та зовнішні діагностичні значення підставляються буквально; значення з фігурними дужками, Unicode, CRLF чи ampersand не стають командами або ключами словника. Для словників перекладу й бібліографії перевірено 145 шаблонів: поля форматування збігаються, повторних ключів і невідповідних placeholder немає.

Незалежні огляди підтверджують 23 незмінні AST-визначення пошукових scope/copy/focus/cancel-guards, незмінний AST `TranslationController`, дев’ять критичних translation-викликів і дванадцять citation-викликів. Це перевірка збереження контрактів поряд із виконаними тестами; вона не є ручною перевіркою доступності. Докази: [search boundary review](res13-ui-20261202/res13-search-ui-boundary-review.json), [спільний engine/search review](res13-ui-20261202/res13-engine-search-ui-independent-review.json), [engine review](res13-ui-20261202/res13-engine-ui-independent-review.json), [dialog review](res13-ui-20261202/res13-dialog-locale-independent-review.json).

## Фактично виконані source-перевірки

Спільний прогін виконано з `carr-library`, з імпортом вихідного коду, Linux CPython 3.12.16 та pytest 9.0.2, через чинний `scripts/ci_check.py --jobs 2`. Кожен набір завершився ненульовою кількістю успішних JUnit-випадків, нульовими failed/skipped і `pytest_exit=0`. Точний список, file hashes, виходи та тривалості містить [source-qualification.json](res13-ui-20261202/source-qualification.json).

| Набір | PASS | FAIL / SKIP |
|---|---:|---:|
| `test_engine_settings.py` | 7 | 0 / 0 |
| `test_res13_engine_projection.py` | 72 | 0 / 0 |
| `test_res13_engine_locale.py` | 68 | 0 / 0 |
| `test_search_model.py` | 12 | 0 / 0 |
| `test_search_panel_accessibility.py` | 29 | 0 / 0 |
| `test_res13_search_labels.py` | 23 | 0 / 0 |
| `test_search_paging.py` | 6 | 0 / 0 |
| `test_federated_search.py` | 113 | 0 / 0 |
| `test_federated_labels.py` | 40 | 0 / 0 |
| `test_citation_styles_jobs.py` | 34 | 0 / 0 |
| `test_translation_locale.py` | 6 | 0 / 0 |
| `test_translation_dialog.py` | 16 | 0 / 0 |
| `test_translation_structure.py` | 9 | 0 / 0 |
| `test_translation_advanced.py` | 10 | 0 / 0 |
| **Єдиний спільний прогін** | **445** | **0 / 0** |

Попередні окремі прогони 147 engine, 223 search і 75 dialog перевіряють підмножини цих самих випадків. Їх не додають ще раз до 445, до попередніх 4 230 RES-11 або до 73 supplemental випадків. Windows повторює ті самі 445 випадків Linux: це 445 різних випадків на двох платформах, а не 890 різних. У source-наборах нативні wx-контроли замінено контрольованими fixtures; 46 нативних assertions записано окремо, їх не додають до числа pytest-випадків.

### Виправлення тестових даних без послаблення production

- **12 engine FAIL.** Початковий donor fixture передавав `SimpleNamespace` як music-профіль; чинний `profile_reference` вимагає справжній `EngineProfile`. Fixture переведено на `EngineProfile.from_dict` з шістьма валідованими полями. Усі 24 комбінації параметрів, подальші assertions і дії збережено; production-відмова для неправильного типу не змінювалася. [Receipt зі старим FAIL і наступним PASS](res13-ui-20261202/res13-engine-integration-qualification.json), [незалежна перевірка fixture](res13-ui-20261202/res13-engine-fixture-independent-review.json).
- **Чотири translation negative fixtures.** Старий extracted callback не отримував `structured_source` та `dialog`, тому ранній `NameError` міг задовольнити негативний сценарій до показу згоди. Посилені assertions спочатку виявили чотири FAIL. Додано тільки відсутні інертні closure inputs і справжній English translator; тепер кожен сценарій вимагає рівно одного виклику approval та конкретної наступної помилки зміни контексту. Заборона submit/worker після відмови лишається. [Receipt](res13-ui-20261202/res13-dialog-localization-receipt.json) явно вказує, що початкові чотири FAIL спостерігалися в tool stdout, а збережений strict log містить фінальний результат.
- **Пошукова регресія.** 23 нові contract-випадки на незміненому production дали 9 FAIL / 14 PASS; після локалізації шість повних наборів дали 223 PASS. Це підтверджує конкретний дефект підписів, а не лише відповідність тесту новому коду. [Receipt](res13-ui-20261202/search-locale-final-receipt.json) і [публічний baseline log](res13-ui-20261202/search-locale-baseline.public.log).

## Нативний Windows-етап

**PASS.** [Run `46784962047`](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46784962047), job `143132457028`, diagnostic commit `495794ea0d9e694d3f97cc3ee62b6c1756abdf2a`, перевіряв точний source `3152272f3807c322695f36ca61f24bdd40e5284a`. Усі кроки завершилися успішно. Artifact `15559176500`: 18 383 bytes, SHA-256 ZIP `6d2dc1bb3126a651d1539d0400b1e5af5a4ca262384218a8e267f47c24213c28`. До пакета включено всі 13 текстових файлів цього artifact; сам ZIP не дублюється.

| Фактичний результат Windows | Доказ |
|---|---|
| 14 source-наборів, 445 PASS / 0 FAIL / 0 SKIP; canonical exit 0 | [source-result.json](res13-ui-20261202/windows-native/source-result.json), [повний log](res13-ui-20261202/windows-native/source-tests.txt) |
| 46 унікальних native checks: 18 citation і 28 translation; усі PASS, native exit 0 | [native-dialog-locales.json](res13-ui-20261202/windows-native/native-dialog-locales.json) |
| Source/tree, чистий checkout, 25 точних file hashes, pinned runtime | [source-proof.json](res13-ui-20261202/windows-native/source-proof.json) |
| Підсумок і hashes текстових доказів | [qualification-result.json](res13-ui-20261202/windows-native/qualification-result.json), [artifact summary](res13-ui-20261202/windows-artifact-summary.json) |

Незалежно звірено 445 унікальних PASSED node IDs, усі 14 наборів, 46 унікальних native checks, 25 source-proof file hashes/sizes, шість native imported module hashes і всі члени ZIP. Дві групи file records охоплюють 27 унікальних файлів. Windows-набір node IDs точно збігається з Linux. Докази — [artifact review](res13-ui-20261202/ui-locale-windows-final-review.json) та [незалежний перехресний review](res13-ui-20261202/res13-ui-windows-artifact-independent-review.json). Це зв’язує результат із точним кодом, а не лише із зеленим станом workflow.

Маршрут підтвердив Windows CPython 3.11.9 x64, wxPython 4.2.4, hash-locked базові залежності, pytest 9.0.2, відсутність встановленого застосунку, чистоту tracked source та байтову відповідність імпортованих модулів точному commit. Після 14 source-наборів виконано `scripts/windows_dialog_locale_smoke.py` з реальним wx.

Native smoke створив **translation і citation** діалоги українською та англійською, перевірив власні назви, буквальний source/title та cleanup; сценарій має п’ятисекундний modal watchdog. Синтетичні domain inputs забороняють model/provider/render/export-роботу. Цей сценарій не є нативною перевіркою всіх engine/search-вікон, фізичних клавіш чи озвучення NVDA. Початковий [огляд дизайну](res13-ui-20261202/res13-dialog-locale-independent-review.json) зберігає свій тодішній `NOT_RUN`; нове виконання підтверджують наведені Windows-receipts.

### Перша Windows-спроба та корекція середовища

[Run `46784517411`](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46784517411), job `143130929935`, diagnostic commit `7e6cbdf7f24f3bc1d51f891d8e624a263f60603f`, завершився **444 PASS / 1 FAIL / 0 SKIP**, 13 із 14 наборів PASS. `test_pdf_preview_has_no_verified_actions` отримав `ModuleNotFoundError: reportlab` під час створення синтетичного PDF. Нативний крок тоді не запускався через source FAIL.

До наступного diagnostic-середовища додано `reportlab==4.4.9`; код і тести продукту лишилися на тому самому `3152272`. Початковий FAIL не змінено на PASS і стару спробу не підмінено повтором. Збережено [звіт причини](res13-ui-20261202/ui-locale-windows-first-failure.json), [первинний результат](res13-ui-20261202/windows-first-attempt/source-result.json) і [log](res13-ui-20261202/windows-first-attempt/source-tests.txt). Artifact першої спроби `15559400387` має ZIP SHA-256 `ffc17aa8c3609b2f96011698f46d08823f33550574f303768735f611c74b23d9`; усі десять його текстових файлів також включено.

## Докази та правила читання пакета

[Індекс доказів](res13-ui-20261202/evidence-index.json) містить повний перелік прикладених файлів, розміри та SHA-256; сам індекс не включає рекурсивний hash себе. Поточний [спільний log](res13-ui-20261202/res13-composed-current.public.log) зберігає всі test IDs, результати й тривалості. З нього прибрано лише абсолютні шляхи executor та випадкові адреси тимчасового JUnit-виводу. SHA-256 початкового raw log: `8a761db6bfb28210c2443e4ba100005ca115d18a3945ed5e4dd819eca8c82eba`.

[evidence-derivations.json](res13-ui-20261202/evidence-derivations.json) зв’язує кожен прикладений `.public.log` із hash і розміром його raw-оригіналу та описує заміни. Усі canonical PASS/FAIL/summary-рядки збережено буквально. Неперетворені історичні JSON-receipts збережено байт у байт; згадані в них hash сирих логів, XML або patch не означають, що всі ці raw-байти прикладені. Прикладеними є лише файли з індексу. Публічні логи містять і початкові невдалі результати, і виправлені прогони. У поточній копії `ui-locale-windows-final-review.json` адаптовано лише три поля розташування artifact/receipt; hash raw-огляду та точні назви змінених полів наведено в індексі. Висновки, ідентичності й результати огляду не змінено.

## Завершені вузькі обсяги та відкриті вимоги

| Статус | Завершений обсяг | Підстава |
|---|---|---|
| `DONE` | UK/EN-підписи колонок і деталей результатів пошуку зі збереженням первинних значень | Точний 7-path компонент, source-контракти та спільні Linux/Windows прогони |
| `DONE` | Інтеграція UK/EN-відображення профілів рушіїв і reused захистів projection/modal approval | Точний #883 із #861, typed fixture correction, незалежні reviews та спільні прогони |
| `DONE` | UK/EN-відображення перекладу й бібліографії зі збереженням consent/cancel/export identity | Точний dialog-компонент, посилені negative fixtures, незалежний review та спільні прогони |
| `DONE` | Автоматизоване нативне створення, перевірка підписів і закриття translation/citation діалогів EN/UK | Точний Windows source, 46 native checks PASS і перевірений artifact |

Ці записи не закривають повну локалізацію платформи або всіх вікон. Загальна модельна якість, installed release, приватні рушії, live Word/Zotero, повний сценарій користувача з NVDA, фізична клавіатура та фінальне складання тут не прийняті. Зміни мови у вже відкритих вікнах і нативні ручні engine/search-маршрути залишаються окремими вимогами. Остаточна публікація цього пакета та записів у спільному реєстрі прив’язується до PR #921.
