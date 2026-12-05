# Неактивний NVDA consumer: поєднане приймання owner wheel

STATUS: DONE — підготовлено два control files, точний patch та незалежні offline перевірки. Прив’язка до остаточного успішного producer, приймання його справжніх receipts, native NVDA та активація залишаються NOT_RUN.

Цей документ і [combined-binding-map.json](combined-binding-map.json) замінюють попередню focused-only карту з `nvda-final-binding-preparation-20261205`. Чотири погоджені media/backup модулі обов’язкові в обох цілих contract gates. Їх не потрібно штучно додавати до окремого focused cohort.

## Погоджена публікація неактивного donor

Координатор незалежно переглянув увесь helper delta та весь workflow delta й прийняв цю композицію для неактивного копіювання. Перегляд підтвердив source-first fingerprints, окремі paired whole-module gates, original run-step metadata binding, збереження eleven-input chain і двох точних public6b steps. Підставою для offline admission залишаються ті самі 39 перевірок CPython 3.11.18; новий runtime запуск цим переглядом не заявлений.

Публічний code-only commit — [`b0f50b2e5a3113cf6443428e9e46b60b42f31bff`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/b0f50b2e5a3113cf6443428e9e46b60b42f31bff), гілка `docs/nvda-combined-admission-20261205`. Його дерево `a7e381690b5d525d5636311747c438f9afc00a3e` точно дорівнює переглянутому локальному ceba; єдиний parent — public6b. Нижче наведено локальну авторську ідентичність і незмінний patch, які засвідчують ті самі bytes. Супровідний docs-only child додає лише цей пакет пояснень і synthetic proof.

Ця гілка не збігається з push-trigger consumer. Усі identities залишаються UNBOUND/zero, `SOURCE_EXPECTATIONS` — `None`. Прийняття будь-якого проміжного source або активація не виконані.

## Точний donor

| Ідентичність | Значення |
| --- | --- |
| Code-only commit | `ceba9ff9d0c4b1c3abd1f395b1a2a36b6950db82` |
| Root tree | `a7e381690b5d525d5636311747c438f9afc00a3e` |
| Єдиний parent | `6b689dc69c3c475cbd2165c646ae3453220d2408` |
| Public base tree | `76f6bc3b95ce235ca0db0aa45f4e57ec8ad744c8` |
| Patch SHA256 | `3c7a8c59cd7a51c9b0f263c367c4748f2b131ae4520f93b504b8e3195715e602` |

[combined-consumer-from-public6b.patch](combined-consumer-from-public6b.patch) змінює рівно два наявні файли:

- `.github/scripts/admit_owner_nvda_wheel.py`;
- `.github/workflows/resonance-owner-wheel-nvda.yml`.

Це підготовчий donor. Остаточний активований consumer повинен бути новим commit з одним прямим parent, який дорівнює прийнятому producer head, і рівно тими самими двома зміненими шляхами. Історію цього donor не можна видавати за такий зв’язок.

Поточний `PROFILE` збережено з public base: `UNBOUND_FINAL_PRODUCER_SOURCE`, `UNBOUND_FINAL_PRODUCER_TREE`, нульові run/attempt/workflow/job IDs. `SOURCE_EXPECTATIONS = None`, а `PRODUCT_SOURCE_COHORT_SHA256` порожній. Helper відмовляє до доступу до токена й мережі; перший workflow guard — до checkout. Наявний єдиний `needs: contracts` збережено.

## Два незалежні види доказу

### Focused receipts

Із перевіреного остаточного focused controller та незалежного source collection фіксуються всі модулі, їхні Git blobs, primary case counts, компактні SHA256 списків node IDs, загальні й subset fingerprints. Початкові 69 шляхів залишаються мінімумом; усі справжні фінальні focused additions також входять до повного map. Історичні числа cases не є константами приймання нового producer.

Кожний оригінальний `focused-source-cohort.json` і `focused-installed-cohort.json` окремо звіряється із цими очікуваннями. Потім залишається попередня перевірка їхньої взаємної рівності. Одночасне вилучення чи підміна того самого case в обох receipts не може визначити нове очікування. Збережені рівно шість повних POSIX skip IDs, їхні точні причини та вимога PASSED для решти cases.

### Парні цілі contract gates

Окреме поле `paired_contracts` зберігає current-source Git blobs цих обов’язкових модулів:

- `tests/ui/test_media_conversion.py`;
- `tests/storage/test_incremental_media_cancellation.py`;
- `tests/storage/test_incremental_backup_cli.py`;
- `tests/ui/test_incremental_backup_dialog.py`.

Інші погоджені component modules визначає фінальний source review. Для source і installed gate фіксуються точний workflow blob, повний step name, SHA256 сирих bytes усього step, SHA256 повної command line та повний упорядкований список whole-module selectors. Кожний обов’язковий модуль має бути присутній в обох списках. Вибрана функція, duplicate selector або неправильний source/installed режим відхиляються.

Helper перевіряє фактичні Git та working bytes workflow, controller, driver, module maps і lock перед прийманням. За оригінальним attempt-specific jobs API response кожний із двох required step names повинен траплятися **рівно один раз** зі `status=completed` та `conclusion=success`. Missing, duplicate, skipped або failed step відхиляється навіть тоді, коли весь job позначений success.

Це доказ виконання цілих модулів через точні переглянуті команди, строгий driver та успішні required steps провайдера. Він не заявляє per-case receipt identity чотирьох contract-only модулів, яких немає у focused receipts. Додаткові сирі inputs для цього приймання не введені.

## Сумісність із підготовленим owner route

[prepared-owner-route-review.json](prepared-owner-route-review.json) зберігає source-only розбір підготовленого owner `a39b9a59615ed730533088607fe5ff29cdc9729b`, tree `9d6388fb15e63a8cdfa5ae9ee56ecad14fd84e15`. У ньому 69 focused modules; жодний із чотирьох mandatory contract modules не входить до focused `MODULES`.

| Required step | Whole-module selectors | Оригінальний вихід |
| --- | ---: | --- |
| `Require current owner-setup and transfer contracts` | 154 | `source-contracts.txt` |
| `Exercise installed native desktop and real local runtime with egress blocked` | 180 | `installed-contracts.txt` |

Нова перевірка успішно розібрала точні bytes обох prepared steps, перевірила режими запуску та наявність усіх чотирьох модулів. Ці числа описують тільки перевірене підготовлене джерело. Вони не вбудовані як майбутні accepted counts. Цей локальний prepared owner не прив’язаний до consumer і не заявлений як фактично успішний Windows producer.

## Збережена реалізація portable NVDA

Повністю та byte-for-byte з public `6b689dc...` збережено steps:

- `Require evidence and real handler regressions`, включно з цілими `tests/ui/test_nvda_process_ownership.py` та `tests/ui/test_nvda_portable_setup.py`;
- `Prepare the hash-pinned official portable NVDA outside the product`.

Збережений виклик використовує admitted installed Python:

```powershell
& $env:NVDA_PYTHON -I -B -X utf8 scripts/prepare_nvda_portable.py --source-commit $env:PRODUCT_SOURCE_SHA --installer $asset --portable $portable --log $installLog 2>&1 | Tee-Object 'ci-results/nvda-portable-family.txt'
if ($LASTEXITCODE -ne 0) { throw 'Owned portable NVDA preparation failed.' }
```

Фактичний helper береться з прийнятого source і входить до input proof. Застарілий helper blob не зафіксований; consumer `GITHUB_SHA` не підміняє product source identity. Extraction policy та поведінка helper цією зміною не редагуються.

Змінено run bodies лише чотирьох уже наявних steps: initial identity guard, source/control binding, installed wheel verification, final installed byte recheck. Job/step inventory, порядок, pins, permissions, timeouts, native EN/UK gates і single `needs: contracts` збережені.

## Оригінальний wheel та eleven-input chain

Точний selected-input map містить ті самі 11 originals. Наявні artifact/API/ZIP bounds, wheel byte hashes, source proof, raw B/I manifest hashes, setup/CMD receipts та before/after identities збережені. Незмінні transport functions перевірені порівнянням AST із exact public base. `admit_run` зберіг усі попередні умови й return shape; додано лише required contract-step admission.

Wheel не перебудовується. Runtime, production та dependency counts беруться з перевіреного остаточного source expectation map у всіх місцях перевірки, включно з фінальним installed recheck.

Якщо пізніше потрібен окремий transport execution logs для contract-only modules, точні originals мають назви `source-contracts.txt` та `installed-contracts.txt`. У поточний selected-input map вони **не додані**. Тимчасові per-suite JUnit directories звичайного driver видаляються; retained JUnit receipts не вигадані.

## Виконані перевірки

**39 різних offline checks: PASS на CPython 3.11.18.** Результат належить exact donor bytes, зазначеним у [composition-review.json](composition-review.json) і [combined-offline-review-py311.json](combined-offline-review-py311.json).

[check_combined_consumer.py](check_combined_consumer.py) створює тимчасові локальні Git worktrees, synthetic API metadata, wheel/B/I/setup/CMD chain та receipts. Positive fixture містить рівно 69 focused modules, чотири mandatory contract-only modules і ще один source-specific contract module. Жодний case contract-only модуля не підкладається до focused receipt.

Перевірки охоплюють незалежні source/installed fingerprints; synchronized omission/substitution; wrong module blob/count/hash; exact skip rules; повний eleven-input positive; raw B manifest mutation; окреме вилучення кожного mandatory contract module; вилучення selector з одного gate; wrong source/installed flags; raw workflow mutation; missing, duplicate, skipped і failed required step у кожному режимі; actual Git one-parent/two-path positive та second-parent rejection. Unbound configuration відхиляється до token/network/checkout.

Попередні результати 25 і 22 cases з focused-only draft залишені як історичні. Вони не додаються до нинішніх 39 і не підтверджують сумісність старої карти з актуальним owner route. CPython 3.12 для поточної композиції повторно не запускався; shared environments не змінено.

Для відтворення потрібні CPython 3.11 із PyYAML, checkout цього evidence та exact donor checkout. Отримайте baseline helper через `git show 6b689dc69c3c475cbd2165c646ae3453220d2408:.github/scripts/admit_owner_nvda_wheel.py`, потім виконайте:

```text
python3.11 -I -B carr-library/docs/acceptance/nvda-combined-admission-20261205/check_combined_consumer.py --helper /exact/donor/.github/scripts/admit_owner_nvda_wheel.py --workflow /exact/donor/.github/workflows/resonance-owner-wheel-nvda.yml --baseline-helper /exact/public6b-helper.py --output /owned/evidence/combined-review.json
```

## Що потрібно для остаточної прив’язки

Спочатку reviewer приймає повний producer source і незалежно фіксує focused collection та paired contract expectations із нього. Коли product source ancestor S та owner controls O окремі, `PROFILE.source_commit` і `PRODUCT_SOURCE_SHA` повинні називати фактичний успішний owner run head **O**. Wheel, manifests, receipts, run/job і root tree мають узгоджено називати цей самий producer head.

Далі потрібні справжні completed/success run, exact attempt/job/workflow IDs, required step execution metadata, непрострочений original owner evidence artifact та приймання всіх 11 inputs. Значення не можна виводити з гіпотетичного run або підганяти source expectations під passed receipts. Точний склад полів і порядок наведено у [combined-binding-map.json](combined-binding-map.json).

Лише після цього створюється двофайловий single-parent consumer child і виконується його native NVDA acceptance. Нинішні offline checks не заявляють owner-installed I execution, manual NVDA, braille або оцінку якості звучання. Повне приймання delivery archive залишається окремою дією receiver.
