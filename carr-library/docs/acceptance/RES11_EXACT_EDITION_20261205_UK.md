# RES-11 — точне приймання пошуку та наукового обміну, 2026-12-05

## DONE: source-регресія та реальний CPU MiniLM

Точний протестований product SHA: `9279a02b2318d1ef71ff5c29b0616e5195f69244`.
HEAD під час аудиту: `506d786b189606ee4dc1b98b91cd5404ed9e099f`.
[Порівняння](https://github.com/Oleksii-debug/AudioTacticalFPS/compare/9279a02b2318d1ef71ff5c29b0616e5195f69244...506d786b189606ee4dc1b98b91cd5404ed9e099f): 26 комітів, 25 змінених файлів; прямі зміни в модулях пошуку, цитат, бібліографії, їхніх тестах та evaluator відсутні. Це не новий повний тест HEAD: спільні залежності, наприклад pending_backup.py, змінювалися.

### Source gate

[Run 47535812906](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47535812906), workflow commit `b8c48e4aad7d2b409182ee7e1ef7c1d043d535de`, exact checkout незалежно від workflow branch.
[Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47535812906/job/145722829113): 183 PASS за 10.98 s, 291 PASS за 104.15 s.
[Linux job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47535812906/job/145722829399): 183 PASS за 1.80 s, 291 PASS за 7.46 s.
474 випадки на кожній ОС, 0 FAIL/SKIP у підсумках; не 948 різних випадків і не додаються до попередніх перекривних наборів.

Команди виконані з carr-library:
```sh
python -m pytest -ra -q tests/search/test_advanced_search.py tests/search/test_res11_lexical_cross_language_control.py tests/search/test_res11_thematic_gold_controls.py tests/search/test_res11_exact_edition.py tests/search/test_res11_model_free_evaluation.py
python -m pytest -ra -q tests/research/test_academic_library.py tests/research/test_academic_editions.py tests/research/test_res11_export_roundtrip.py tests/research/test_res11_reference_links.py tests/research/test_res11_export_preflight.py
```

### Реальна модель

[Run 47535918512 / Windows job 145723161200](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47535918512/job/145723161200), workflow commit `da71fb7556b02d6cdc38e8ba3a31d3dac65c82cf`. Усі 9 файлів звірені, реальний ONNX CPU inference; 2 threads, minimum_similarity 0.25, minimum_prominence null, без override. Ревізія `faf4aa4225822f3bc6376869cb1164e8e3feedd0` Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q, Apache-2.0 за маніфестом. SHA-256 model_optimized.onnx: `634d0f66c29dc934c8fa72b8a4fe91dd4d420a22f1d82a241058d4316e659a99`. Model identity `5d1d26d946cfc8068133cdc0239b7f47cc31e346bc400ddcb48a494adb7880d8`. FastEmbed 0.9.1, ONNX Runtime 1.32.0, tokenizers 0.23.3, numpy 2.3.5. Report identity MATCH, harness SHA-256 `aaeb2a685c4831dca43660406b42b633f8c61729ad2c566c2564e522eee8cd6f`; source module hashes independently rechecked in job. Python socket policy BLOCKED during evaluation; native egress NOT_MEASURED. GPU NOT_RUN. Acquisition occurred before offline inference.

Команда для кожної із трьох fixture-проєкцій:
```powershell
& $env:CARR_SOURCE_PYTHON -B scripts/evaluate_retrieval.py --fixture $fixture --model-dir $env:CARR_TEST_MODEL_DIR --k 5
```

Артефакт із первинними JSON: [run artifacts](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47535918512), ZIP SHA-256 за upload log `aa762f8f6443ee02d2d10e09ba46b37f36ed9e50e5acfa0275043234eb6227e1`. Метрики нижче переписані з первинних JSON-рядків журналу, не з повторного моделювання.

| Набір / вісь | Режим | Recall@5 | MRR@5 | Precision@5 | nDCG@5 | Негативні запити з результатами |
|---|---|---:|---:|---:|---:|---:|
| Gold, 12 документів, 24 запити | thematic | .5000 | .5000 | .1000 | .5000 | 3/12 |
| Gold | semantic | 1.0000 | .8750 | .2000 | .9077 | 6/12 |
| Holdout topic, 15 документів, 18 запитів | thematic | .0000 | .0000 | .0000 | .0000 | 0/6 |
| Holdout topic | semantic | .8542 | 1.0000 | .6833 | .8923 | 2/6 |
| Той самий holdout, answer labels | thematic | .0000 | .0000 | .0000 | .0000 | 0/12 |
| Той самий holdout, answer labels | semantic | 1.0000 | .8056 | .3000 | .8418 | 8/12 |

Holdout topic та answer — ті самі запити, ранги збігаються; не незалежні повтори. Topic та answer є різними осями релевантності. UK topic recall .6875, EN 1.0, SK .875. Answer-negative leakage UK 3/4, EN 2/4, SK 3/4. Gold independence NOT_ESTABLISHED_BY_HARNESS; синтетичний corpus, не реальна бібліотека.

## DONE: розмежування джерельної точності й релевантності

Gold: 9 thematic та 145 semantic повернених фрагментів пройшли перевірку джерела. Holdout: 101 semantic фрагмент PASS на кожній осі (ті самі ранги; не 202 різних); thematic не повернув фрагментів, source check NOT_EXERCISED, не PASS. Цілісність фрагмента не є доказом відповіді. На answer-осі 8/12 запитів без відповіді отримали хоча б один результат, зокрема всі шість topic-only запитів. Перші шість позитивних query мають MRR .8056; точне джерело може бути другим або третім. У режимі пошуку це діагностичне обмеження, не твердження про галюцинацію генеративної моделі.

## IN_PROGRESS: наступне приймання

- Незалежний новий corpus із перевіреними edition labels; відокремити retrieval від answer verification. Не налаштовувати threshold на цьому holdout і не позначати результати як перевірені відповіді. Якщо порівнювати prominence/threshold, робити це на окремому development наборі, а потім на новому незмінному holdout.
- Word/Zotero live, фізична клавіатура, фактичне NVDA, повна native egress перевірка, current HEAD повна регресія та фінальна збірка: NOT_RUN у цьому доказі.
- Якість моделі NOT_DECIDED; весь RES-11 IN_PROGRESS. Не зливати CI-only workflows до продукту. Цей документ не змінює код/порогові параметри і не встановлює фінальний застосунок.
