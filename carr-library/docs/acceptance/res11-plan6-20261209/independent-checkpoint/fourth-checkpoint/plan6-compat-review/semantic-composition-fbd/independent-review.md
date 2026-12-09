# Незалежний аудит семантики й ранжування композиції Plan 6

**Висновок: SCOPED_SOURCE_COMPOSITION_ACCEPT** для PR #3702, `fbdc1acd77f3a06b0eebe250e11ef81342609e3a` (дерево `241c84f455c22e3206532112f0d3f3831247ce22`). Останнє читання PR підтвердило цей head; receiver — `c0b67b543ca7bb201b747458dbd9834965245bea`.

Це перевірка конкретного складання коду. Вона не стверджує виконання моделі на новому SHA, не приймає невідомі результати та не закриває D12 або весь Plan 6.

## Що збережено

| Частина | Точний результат |
|---|---|
| `semantic.py` | Увесь AST `OfflineSemanticRanker` збігається з прийнятим `35876458…`: пороги запиту **0.435**, покриття **0.30**, окремого збігу **0.25**, вікна, токенізація, cache, source allowlist та Stop/deadline. Єдина різниця від358 — `search_snapshot`, який точно відповідає receiver і передає `ranking` у семантичний шлях та lexical fallback. |
| `evaluate_retrieval.py` | `ranking` валідовано, передано в звичайний `LibraryApp.search` і записано в receipt. Hash модулю ranking додається до вже наявних coverage/question_terms. Вибір видання походить із незалежного перевіреного sidecar, а не з gold relevance. Старі scoring, aggregation і source-check функції AST-ідентичні358. |
| `verify_retrieval_receipt.py` | Ранжування є частиною перевіреної ідентичності обох осей. Усі попередні перевірки вибору видання, профілю покриття, моделі, модулів, runtime і метрик збережено. Відсутній historical ranking означає diverse; новий workflow вимагає явно записаний ranking. |
| `res11-receiver-minilm-evidence.yml` | Один workflow з source prerequisites для двох ОС, реальною Windows MiniLM оцінкою, п’ятьма старими осями для обох видів ранжування, незмінним default-diverse legacy gate та окремою frozen independent qualification. Закріплені модель і залежності, source identity, actual-executable firewall і cleanup залишаються обов’язковими. |
| `retrieval_quality_contract.py` | Спочатку беруться перші п’ять фактично показаних рядків, потім виконується групування. Work MRR використовує реальні позиції цих рядків. Шостий результат не може потрапити до top-five через видалення дублікатів. Старі legacy edition metrics залишаються окремими незмінними evaluator metrics. |

`LibraryApp.search/search_page`, `search/ranking.py`, `semantic_windows.py`, `thematic.py` і `federated_pages.py` точно відповідають receiver. `semantic_coverage.py`, legacy qualifier, його reference та frozen refinement protocol/calibration точно відповідають358. Cache, question_terms і lockfile збігаються з обома джерелами.

## Послідовність перевірок

До independent inference виконуються й перевіряються десять старих receipts, а незмінний default-diverse legacy qualifier застосовується до п’яти byte-identical alias receipts. Це зберігає початкову умову допуску. Paired та identity checks для обох видів ранжування також залишаються обов’язковими; частина цих перевірок відбувається після independent execution. Цей аудит не вводить окремого числового gate для relevance і не приписує його старому протоколу.

Перед остаточним independent qualifier виконуються paired/current-identity checks і cleanup. Qualifier сам залишає D12 `NOT_DECIDED` та factual acceptance `NOT_ASSESSED`: автоматичні метрики потребують незалежного рішення за первинними файлами.

## Що цей висновок дозволяє перенести

Можна перенести frozen selection provenance й реалізацію **0.435/0.30/0.25** із прийнятого358, поточну поведінку ранжування receiver, старі quality gates і статично перевірені межі виконання. Не можна називати числа latency/RSS/quality старого358 новим запуском fbd. Перший grounded215 має окремий фактичний HOLD; цей source-аудит його не змінює.

Конкретного дефекту в перевіреній композиції не знайдено. Наступний крок — прийняти перші первинні результати вже належного owner final workflow на явно зазначеному кандидатові. D03/D11/520 і сім CLI/native шляхів перевіряє `semantic_quality`; їх тут не дубльовано. Нових model runs, CI, production/remote змін не виконано. Untouched labels/outputs не читано.

Повні exact SHA256/bytes, AST та dependency bindings збережено в `independent-review.json`, `source-inventory.json` і `dependency-ast-review.json`. Усі локальні source snapshots повторно звірено за SHA256/bytes перед записом цього висновку.
