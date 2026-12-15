# D13: сумісність прийнятих дослідницьких маршрутів із receiver

**DONE — лише перевірка матеріальних залежностей на точному receiver
`59d92dd721e6c7c7152bad87e57087c3a350e45f`.** Це не повторне виконання
історичних кампаній і не завершення всього Plan 6 чи фінального продукту.

SWARM_LANE_KEY: FINISH-D13-MATERIAL-CARRY-20261210

CLAIM_SCOPE: незмінність і класифікація фактичних змін D13 research/citation/export
на вже наявному receiver; лише цей окремий документ, без змін спільного реєстру.

UPSTREAM_IDENTITY: receiver `59d92dd721e6c7c7152bad87e57087c3a350e45f`;
control `59c2d6f74e06cf0259ff23b5d18c2b2d05b944ef`;
попередній compatibility blob `5cbbb9adc0a64e6e201986e0c361a66bdc35941f`.

PURPOSE: закрити конкретний запит D17-B на D13 material carry, зберегти вже
прийняті результати й залишити лише реальні зміни для подальшої інтеграції.

## Результат

Повний Git-інвентар точного receiver порівняно з оригінальними binding records.
Виконано локальні read-only перевірки Git-ідентичностей та Python AST; також
прочитано обмежені source diff. Повні таблиці й межі висновку збережено в
[receiver-59d92-review.json](receiver-59d92-review.json).

| Набір | Фактичний результат | Значення |
| --- | --- | --- |
| 99 citation-залежностей | 97 byte-exact, 2 класифіковані наступники | Зміни BibTeX DOI/URL та explicit topic restore вже прийняті; нової регресії D13 не виявлено. |
| 82 методи LibraryApp | 81 AST-exact; один обмежений ranked-search delta | Після видалення лише одного selection assignment і двох selected-edition forwarding аргументів попередній `search` AST точно збігається з receiver. |
| 18 методів історичного mixed520 probe | 17 AST-exact; `search` класифіковано | Literal-гілки та початкова відмова ranked-пошуку понад 500 видань збережені. Сам probe byte-exact. |
| 66 функцій і методів desktop shell | 63 AST-exact | Зміни лише search-panel constructor, menus та вже прийнятого library rename; наявні export, query, backup, restore і evidence handlers незмінні. |
| 24 залежності large-source/2GiB | 21 byte-exact, 3 класифіковані | Доданий Windows snapshot guard, optional thermal policy і audio deadline; історичний сценарій з вимкненою optional policy не оголошено повторно виконаним. |
| 15 acquisition-залежностей | 15 byte-exact | Додатковий історичний запуск не потрібний через перевірені зміни. |
| 27 загальних production postimages | 12 byte-exact, 15 змінені | Це також audio, translation, transcription і provider-файли; blanket-сумісність усього продукту не заявляється. |

### Два змінені citation-файли

`research/bibtex_import.py` має прийнятий decoder із #3744. DOI й URL
зберігають буквальні special symbols; явні LaTeX escapes продовжують
декодуватися, prose не переключено на identifier decoder. Exact source
`744eac70ba44782bc4288de21f4b86d17d7bb801`, run `48415257904`, reception
`cd0d379e506e41ad80d7e224f9262c9655ae1a45`. Старий receipt має 796 PASS та
18 subtests на кожній ОС. Ця перевірка не додає цих чисел як нові тести.

`research/topic_tree.py` зберігає всі попередні функції та вісім методів
TopicTree з точним AST; додано лише explicit `restore`. Прийнятий reception
`3d7eebc0b222a70e6e86fcf5dd93d0b82f5e0cc3` містить exact donor
`21a7ef982ed8e4bc8df443343aae8aa6ad2e87df`. Його Windows product subset мав
316 PASS; topic 78 і rename 171 є підмножинами. Загальний первинний run
`48425156245` залишився FAIL через два окремі CMD probes. Цей факт збережено;
з product subset не робиться installer або native UI PASS.

## Що залишено чинним

Історичний mixed520 результат залишається прив'язаним до source
`e661e0d3c27994581544f12abc62e72311ab600c`, run `48369839561` та його
оригінального control. Нове source execution не приписується цьому запуску.
Точні `saved_evidence`, `span_snapshot`, `revisions`, `evidence_export`,
`library_backup`, `import_center` і `portable_sync` blobs збережені.

Історичні export hashes не переатрибутовано новому receiver. Самостійне
повторне хешування відсутніх у початкових артефактах backup/export payloads
не заявляється. Прийнята автентичність цитат стосується TXT; OCR/extraction,
factual-answer quality, фізичний слух і ручне NVDA не стають PASS від AST-перевірки.

## Межа фінальної інтеграції

Receiver ще не містить selected-edition semantic forwarding, який є на
активному Plan 6 donor. Це вже наявна відповідальність D12 retrieval/answer
і майбутньої композиції. У цій роботі donor не пересаджено і дубльовані
model campaigns не запущено. Якість D12 та actual ordinary model route
залишаються окремими початковими вимогами.

На фінальному common candidate достатньо звірити ці точні bindings і
розібрати тільки подальші матеріальні зміни. Незмінні capacity, Zotero,
mixed520, 2GiB та native результати не потребують повтору лише через цей
документ. Plan 7 залишається DONE у своєму прийнятому scope та повторно
не зараховується. D16 manual/physical, D18 actual model quality і D17
остаточний підписаний пакет зберігають фактичний стан.

Нові product tests: **0**. Нові model calls: **0**. Нові native runs: **0**.
Production edits: **0**. Перевірка exact blobs/AST: **PASS**.
