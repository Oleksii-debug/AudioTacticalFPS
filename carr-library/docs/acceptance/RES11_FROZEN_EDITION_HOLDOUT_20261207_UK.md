# RES-11 — незалежний заморожений корпус різних видань, 2026-12-07

DONE: отримано й незалежно перевірено модельні звіти. Загальне приймання якості NOT_DECIDED. Виробничі налаштування не змінено.

- Донор незмінних fixture: 85f98b1628ae0b8cb737e27a1675b5e3462b9f81, [PR #2916](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2916).
- Приймаюча база: 2771b0c32942aad77f17febf099a8ba13afaf989. Між 5e7b804 та базою 41 коміт, без перетину з трьома файлами fixture. Вісім blobs (evaluate_retrieval.py, verify_retrieval_receipt.py, application.py, thematic.py, semantic.py, semantic_cache.py, semantic_windows.py, semantic_prominence.py) ідентичні донору.
- [Windows run 47742482321](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47742482321), job 146376651667: completed/success; [артефакт 16025704623](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47742482321/artifacts/16025704623), SHA256 архіву 4f0dd69ebaf2dadf9cad898a327ba61b8c9114555941d57b9a55b0a464eba735 (значення GitHub і журналу, ZIP повторно не хешувався).
- CPUExecutionProvider, 2 threads, minimum_similarity 0.25, baseline без diagnostic prominence та prom20 з 0.20. Модель Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q revision faf4aa4225822f3bc6376869cb1164e8e3feedd0, 9 файлів; ONNX SHA256 634d0f66c29dc934c8fa72b8a4fe91dd4d420a22f1d82a241058d4316e659a99. Model identity 5d1d26d946cfc8068133cdc0239b7f47cc31e346bc400ddcb48a494adb7880d8.
- 16 синтетичних документів, 4 твори, 24 запити; UK/EN/SK по 8 запитів. Той самий корпус/порядок запитів, різні gold-мітки. SHA256 topic 6c00f0189df8bf0365fcfb952b573461800510d72a54b236bef1bf5f95994101; answer 41ff5e28c7684e63d18f1238da0a32b2a7431b0619366837f9cbfed37f0e0ebc.

## Результат

| Метрика | Baseline | Prominence 0.20 |
| --- | ---: | ---: |
| Topic recall@5 (релевантні видання) | 47/80 (58.75%) | 47/80 (58.75%) |
| Topic hit@5 (запити з ≥1 релевантним) | 20/20 | 20/20 |
| Topic rank1 | 20/20 | 20/20 |
| Topic unrelated with hits | 0/4 | 0/4 |
| Answer recall@5 | 16/16 | 16/16 |
| Answer rank1 | 11/16 | 11/16 |
| Answer MRR@5 | 0.75625 | 0.75625 |
| Answer negatives with hits | 4/8 | 4/8 |
| Thematic lexical positive queries with hits (topic) | 0/20 | 0/20 |

Усі 24 повні послідовності семантичних ordinal однакові між профілями й між осями. 201 перевірений source hit на кожен звіт; це повторні спостереження одного ранжування, не 804 незалежні джерела. Ранжування незалежно перераховано з чотирьох повних JSON рядків первинного журналу і двох оригінальних fixture: 486 перевірок тверджень (ідентичність осей, ordinal, лічильники, recall/MRR, negative flags, тотожність ранжування). Це арифметичне приймання, не повторний інференс чи незалежне читання фізичних сторінок.

Точне видання rank1: EN 6/6, UK 4/5, SK 1/5. Відхилення:

| Query ordinal | Мова | Очікуване видання | Rank | Перше видання |
| --- | --- | --- | ---: | --- |
| 2 | sk | lh2 | 5 | lh3 |
| 6 | sk | tm1 | 4 | tm2 |
| 11 | uk | sh1 | 5 | sh2 |
| 13 | sk | sh3 | 4 | sh1 |
| 17 | sk | vo2 | 5 | vo3 |

## Висновок

Prominence 0.20 не продемонстрував незалежного покращення: не приймати як новий виробничий default. Не використовувати цей вже розкритий holdout для налаштування. Вибір точного видання і тематична повнота залишаються відкритими. Поточна документація ACADEMIC_SEARCH.md забороняє автоматично виводити рік/видання з тексту; зберігати явний фільтр stable edition ID та окремо перевірити його фактичний маршрут. Гіпотеза: чинне _diverse_ranked ставить по одному джерелу кожного твору перед наступними виданнями; необхідно відокремити її вплив від raw model scores, не змінюючи контракт на основі цього корпусу.

Відтворення: у carr-library з перевіреним локальним MODEL запустити для кожної осі `python -B scripts/evaluate_retrieval.py --fixture tests/search/fixtures/retrieval_edition_unseen_TOPIC_OR_ANSWER_uk_en_sk.json --model-dir MODEL --k 5`, повторити з `--minimum-prominence 0.20` (підставити topic/answer у нижньому регістрі). Порівняти paired receipts штатним scripts/verify_retrieval_receipt.py. Ці команди виконано в зазначеному CI, а не повторно на приймаючій базі.

NOT_RUN: source suite на приймаючій базі, Linux model цього holdout, native egress (Python socket policy не є вимірюванням нативного трафіку), Word, Zotero, NVDA, installed release. Немає фінального build/install.
