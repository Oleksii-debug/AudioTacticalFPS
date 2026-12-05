# DONE: скінченне скасування 18 застарілих запусків CI

Операційний обсяг завершено: **18 початкових запусків мають `completed/cancelled`**. У їхніх повних звітах **28 виконуваних задач скасовано без призначеного runner і без виконаних кроків**; ще **8 задач читача залишилися навмисно пропущеними умовою workflow**. Це не результат продуктових тестів і не приймання встановленого продукту.

## Точна прив'язка

- Контрольний commit: [`3ab15cce7b10c93acadd151674ede97f1fb504de`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/3ab15cce7b10c93acadd151674ede97f1fb504de); tree `d4f64510dc120d1985c91e13cd241e845ab7bf01`.
- Workflow blob: `60f26c14f96ae4ea27de65712459889a49970f24`; його точна копія — [control-workflow.yml](control-workflow.yml).
- Єдина активація гілки `evidence/retire-finite-queued-heavy-20261205`: **2026-12-05 22:35:25.753 UTC**.
- [Контрольний run 47577755575](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47577755575), attempt 1, містить рівно 18 задач. На незалежному readback вони ще були unassigned:11 queued і 7 pending, жодних виконаних steps. Скасування початкових запусків уже завершилося.
- Джерело продукту під час допуску: `f4c09b76724ea8da53909b18112311938c4cdea5`. Попередні 26/19 були підготовленими переліками; опублікований контроль містить лише 18 рядків.
- Безпосередній preflight початкових задач, чотирьох keepers та PR head збережено з часом `22:35:24.713 UTC`. Публічні групи прочитано `22:33:58–22:34:09.395537 UTC`; обидва первинні набори містяться в архіві.

## Фактичний результат

Усі 28 виконуваних задач завершилися `cancelled` о **22:35:28 UTC**. Початкові run-об'єкти перейшли у кінцевий стан о 22:35:29–22:35:39. Незалежний API-readback о 22:36:38 і наступний повний readback jobs підтвердили точні IDs, початкові commits, repository, PR 2227, attempt 1, відсутність runner та `steps: []`.

| Початковий run | Workflow | Старе джерело | Скасовані / раніше пропущені задачі |
|---|---|---|---:|
| [47570540479](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570540479) | `carr-managed-update` | `12293574091f` | 1 / 0 |
| [47570540542](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570540542) | `carr-audio` | `12293574091f` | 1 / 1 |
| [47570540529](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570540529) | `carr-sync` | `12293574091f` | 1 / 0 |
| [47570540496](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570540496) | `carr-windows` | `12293574091f` | 3 / 0 |
| [47570361134](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570361134) | `carr-sync` | `ead5586f6b3a` | 1 / 0 |
| [47570360992](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570360992) | `carr-audio` | `ead5586f6b3a` | 1 / 1 |
| [47570361007](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570361007) | `carr-windows` | `ead5586f6b3a` | 3 / 0 |
| [47570361064](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570361064) | `carr-managed-update` | `ead5586f6b3a` | 1 / 0 |
| [47570017180](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570017180) | `carr-sync` | `d01f84eacbb8` | 1 / 0 |
| [47570017158](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570017158) | `carr-audio` | `d01f84eacbb8` | 1 / 1 |
| [47570017182](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47570017182) | `carr-windows` | `d01f84eacbb8` | 3 / 0 |
| [47569620688](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47569620688) | `carr-audio` | `c41523674bef` | 1 / 1 |
| [47569620702](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47569620702) | `carr-windows` | `c41523674bef` | 3 / 0 |
| [47569455262](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47569455262) | `carr-audio` | `82202bd716ec` | 1 / 1 |
| [47569455305](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47569455305) | `carr-windows` | `82202bd716ec` | 3 / 0 |
| [47569301013](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47569301013) | `carr-audio` | `a78d77b32ff5` | 1 / 1 |
| [47569193205](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47569193205) | `carr-audio` | `5fe2441ce012` | 1 / 1 |
| [47568921743](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47568921743) | `carr-audio` | `9d9b4bf0aadb` | 1 / 1 |

Вісім уже розпочатих кандидатів вилучено до активації; їхні IDs збережено в [outcome-receipt.json](outcome-receipt.json). Попередня операція на 13 задачах має окрему історію й не додається до цього числа 18.

## Keepers і подальша зміна джерела

Під час допуску всі чотири exact-source keepers були живими й виключеними з цілей. Після активації PR 2227 перейшов на `19f8696cfde1d7a396ce3fbb521eeed25a72feb9`: порівняння підтверджує strict descendant відf4c, ahead 3 / behind 0 та п'ять змінених product/test paths без змін workflow.

Windows keeper 47577305150 на f4c залишався queued. Audio 47577305152, Sync 47577305166 та Managed Update 47577305205 згодом стали cancelled о 22:36:15. Відповідні наступники 47577829298, 47577829299, 47577829316 на 19f створені о 22:36:14 й були pending. Їхні workflow використовують спільні групи PR 2227, які **не збігаються з жодною із 18 старих SHA-груп**. Це узгоджується зі штатною заміною pending-запуску наступною подією джерела; API не називає виконавця скасування, тому причинність позначена як висновок із джерела та часу, а не як запис аудиту. Історичні keepers не перейменовано на нові.

Захищений Studio run 47565347018 на 3045 і job 145815723802 завершилися **FAILURE о 22:29:42 UTC**, до цієї операції. Їх не було в матриці. Цей FAILURE збережено й не перетворено на PASS.

## Докази й відтворення

- [outcome-receipt.json](outcome-receipt.json): усі 18 outcomes, 36 job IDs, keepers, межі висновку.
- [source-binding.json](source-binding.json): commits/trees/workflow blobs, точні формули груп і подальша зміна джерела.
- [independent-review.json](independent-review.json): приймання 19 із дозволеним подальшим видаленням рядків; фінальний 18 є точним скороченням.
- [primary-evidence.zip](primary-evidence.zip): 72 первинних файлів — незмінені локальні preflight/review матеріали, API-returned decoded JSON та точні workflow bytes. Це створений локально контейнер доказів, а не Actions artifact.
- [archive-manifest.json](archive-manifest.json): розміри та SHA256 кожного члена; CRC усіх ZIP members перевірено.
- [verification.json](verification.json): перевірки узгодженості записів; продуктові тести не запускалися.

Архів: **239550 bytes**, SHA256 `c0b423e7fd124f03afeca9539b56221f85bf74d724e2eb68dbc7ee6ae802e26c`. Для перевірки завантажених файлів використайте `sha256sum -c SHA256SUMS`; для розпакування — стандартний ZIP-інструмент. JSON API збережено як незмінений decoded text у UTF-8; побайтова тотожність HTTP wire-format або заголовків не заявляється.

Цей запис закриває тільки скінченну операцію з 18 початковими запусками. Нативні, установлені та ручні продуктові gates зберігають власні фактичні стани. Нових cancel/dispatch, змін owner-ref чи продуктового коду під час незалежної перевірки не виконано.
