# Перше untouched приймання retrieval #3702: FAIL збережено

**Вердикт: REJECT_D12_B_FIRST_UNTOUCHED_SELECTED_EDITION_RECALL.** Незалежний перерахунок підтвердив результат першого виконання: у явно вибраному виданні знайдено 21 із 24 позитивних запитів, тобто Recall@5 **0.875**, за заздалегідь зафіксованої вимоги **1.0**. Три позитивні запити повернули порожні результати. Це конкретний дефект retrieval якості за чинною політикою, не помилка CI, арифметики чи firewall cleanup.

Огляд виконано `/root/semantic_quality` після дозволеного відкриття першого результату. Runtime, corpus, policy, labels і thresholds не змінено; нових моделей, тестових наборів, CI, rerun або remote writes не було. Реалізацію чи пізніший кандидат цим результатом не підмінено.

## Точне первинне виконання

| Об’єкт | Ідентичність |
|---|---|
| Run | [48336969841](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48336969841), attempt **1**, завершено **FAILURE** |
| Source | `fbdc1acd77f3a06b0eebe250e11ef81342609e3a` |
| Runtime tree | `6a8b2d94796c0b692642765210f5a1381660271e` |
| Windows source job | `148420599266` — **1453 PASS**, 24 модулі, 0 fail/skip |
| Linux source job | `148420600139` — **1453 PASS**, 24 модулі, 0 fail/skip |
| Windows actual model job | `148424536320` — execution завершився; frozen qualification **FAIL** |
| Actual pinned-tokenizer перевірки | **9 PASS**, 0 fail/skip |
| Перераховані сирі дані | **13 reports, 672 case rows**, обидва modes; усі reported arithmetic **MATCH** |
| Модель | `Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q`, revision `faf4aa4225822f3bc6376869cb1164e8e3feedd0` |
| Model identity | `5d1d26d946cfc8068133cdc0239b7f47cc31e346bc400ddcb48a494adb7880d8` |
| Профіль | CPUExecutionProvider, 2 threads, hit floor **0.25**, query floor **0.435**, same-window coverage **0.30**, усі diagnostic override **false** |
| Залежності actual model | fastembed 0.9.1; onnxruntime 1.32.0; tokenizers 0.23.3; numpy 2.3.5 |

Перевірено збіг усіх 13 raw JSON з первинним job log: кожний є рівно один раз і побудовує той самий об’єкт, що й відповідний файл artifact. Усі module hashes, harness hash, source/proof trees і approved model manifest збігаються з точним fbd Git object. Це Windows CPU виконання; модель на Linux цим run не кваліфікована.

## Порядок виконання до першого нового запиту

Обидва source jobs завершилися успішно до початку model job. Model acquisition, actual tokenizer boundaries, calibration і всі п’ять попередніх axes для **diverse та relevance** завершилися до untouched кроку о **15:41:41 UTC**. Чинний default-diverse numerical legacy gate також пройшов до цього кроку.

Перерахунок підтвердив попередні topic gates для обох rankings: pooled topical FPR **0/18**, допустима втрата Recall/MRR не перевищена. Для diverse всі 40 positive Recall/MRR порівнянь із незмінним qualified3606 reference мають delta 0. Для relevance 34 порівняння точні, 6 покращилися; погіршень немає. Всі п’ять первинних edition axes і answer-axis false positives збережені.

Точна межа порядку: raw arithmetic перевірки кожного старого report пройшли до нового corpus; міжосеві paired audits і остаточне зв’язування source identity виконувалися після fresh inference. Не заявляємо, що ці пізні аудити відбулися раніше.

Перший topic report записаний о **15:42:31.239 UTC**, перший selected report — о **15:43:16.362 UTC**. `independent-execution-receipt.json` містить рівно два записи, `retries: false`, `ranking: diverse`. Frozen qualification завершилася з exit 1 о **15:43:23 UTC**.

## Незмінна політика й corpus

Policy: `plan6-source-discovery-20261209-v1`, SHA256 **`09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62`**. Це фактичний hash точного fbd джерела; попередній короткий hash з робочого листування не підставлявся.

Corpus містить **12 works, 24 editions**; кожен independent scope має **24 позитивні та 12 негативних запитів**. Для кожної UK/EN мови це **12 positive і 6 negative**. Selected sidecar явно задає всі 36 edition choices. Джерельні документи обох scopes тотожні; selection sidecar прив’язаний до точних байтів selected fixture. Усі freeze/provenance hashes збігаються.

Авторство: оригінальні synthetic тексти root integration agent, попередньо перевірені іншим агентом до inference. Людську розмітку чи зовнішній професійний корпус не заявлено. Після першого результату labels не переглядалися й не переозначалися.

## Незалежно перераховані результати

Work метрики беруть **ті самі перші п’ять сирих показаних рядків**. Лише після cutoff рядки групуються за authoritative work identity. Шостий рядок не може потрапити до top five через усунення дублікатів; MRR використовує реальну позицію показаного рядка. Історичні edition метрики з їх первинним правилом уникнення повторів збережені окремо.

| Scope / language | Positive hits | Work Recall@5 | Work MRR@5 | P@1 | FPR | Ordinary p95, ms |
|---|---:|---:|---:|---:|---:|---:|
| Topic, усі | 24/24 | 1.0000 | 1.0000 | 1.0000 | 0/12 | 1993.3925 |
| Topic, UK | 12/12 | 1.0000 | 1.0000 | 1.0000 | 0/6 | 2677.7295 |
| Topic, EN | 12/12 | 1.0000 | 1.0000 | 1.0000 | 0/6 | 1993.3925 |
| Selected, усі | **21/24** | **0.8750** | 0.8750 | 0.8750 | 0/12 | 1913.6503 |
| Selected, UK | **10/12** | 0.8333 | 0.8333 | 0.8333 | 0/6 | 2029.9077 |
| Selected, EN | **11/12** | 0.9167 | 0.9167 | 0.9167 | 0/6 | 1913.6503 |

Topical semantic work Recall/MRR/P@1 покращився з **0.25** у thematic baseline до **1.0**. Це не робить усі показані результати релевантними: historical topic edition Recall@5 **0.791667**, precision@5 **0.316667** за ceiling **0.4**; серед реально повернених edition rows у top five релевантні **38/105 = 0.361905**. Політика не встановлювала нового мінімуму для цього supplementary precision; він відкрито збережений як обмеження.

Із **17 числових перевірок frozen assessor 16 PASS і 1 FAIL**. Topic overall/per-language recall, MRR, P@1, обидві FPR межі, selected identity scope, точні quote/source checks та обидві overall p95 межі проходять. Єдиний numeric failure — selected Recall@5 **0.875 < 1.0**.

Латентність — nearest rank `ceil(0.95*n)` по всіх 36 послідовних звичайних запитах; cache може прогріватися. Час завантаження моделі та подальше context/copy verification не входять у цей p95. Model load був 2294.9434 ms для topic і 2413.4670 ms для selected. UK-only p95 перевищує 2000 ms; це явно показано, але новий per-language latency gate після результату не додано: frozen assessor обмежує overall p95 кожного scope.

## Три незнайдені позитивні запити

| Row | Мова / явно вибране видання | Запит | Фактичний результат |
|---|---|---|---|
| 5 | UK → `solar-first`, англійське джерело | Вплив герметизації країв на старіння перовскітних фотоелементів у вологому середовищі | 0 rows |
| 15 | UK → `endgame-first`, англійське джерело | Чому зайвий слон не завжди виграє закінчення з крайнім пішаком біля кута перетворення? | 0 rows |
| 16 | EN → `endgame-revised`, українське джерело | A defending king in the promotion corner against a rook pawn and the wrong-coloured bishop | 0 rows |

Повні незмінні source excerpts цих трьох випадків є у review JSON. Порожній результат не створює wrong-edition violation, але лишається пропуском позитивного retrieval запиту. Source integrity не замінює recall.

## Source/quote і мережеве оточення

**150/150 topic hits та 21/21 selected hits** мають виконані source checks, нуль wrong workspace/edition results. Exact frozen harness застосовує normal `LibraryApp.search` із `limit=100`, справжній sidecar `edition_id` і перевірку одного actual rank call без fallback status. Перевіряються imported revision, UTF-8 asset hash, catalog work/edition metadata, workspace, verified flag, original quote substring; далі повторно відкриваються source reference/anchor, звіряються повний original text, locator, metadata, citation і результат copy.

Межа доказу: artifact містить per-case counts і returned ordinals, а не всі ephemeral reopened page/quote байти. Приймання source checks спирається на точний перевірений fail-closed harness, його первинне успішне виконання до формування report і тотожні counts. Нове відкриття тимчасової runner бібліотеки оглядачем не виконувалося.

Selected `source_checks: NOT_EXERCISED` — aggregate через порожній **thematic** baseline. Окремий `source_evidence.semantic` є **PASS** для всіх 21 hits. Це не приховує трьох порожніх semantic позитивних випадків.

Native firewall before/after має ті самі **дві точні Python executable paths** і два унікальні owned rules. Точний workflow перевіряє ActiveStore `Enabled=True`, `Direction=Outbound`, `Action=Block`, `Profile=Any` для обох processes та всі три enabled firewall profiles. ONNX виконується in-process. Після inference правила ще активні; cleanup видаляє тільки свої rule names, перевіряє відсутність залишків і відновлює попередні Domain/Private/Public states. Обидві перевірки та cleanup завершилися **PASS** до numeric failure. Python socket/getaddrinfo calls також заблоковані самим harness.

**Network attempts: NOT_MEASURED.** Не заявляємо виміряні нуль спроб або packet-level спостереження. Native UI, NVDA та фізична клавіатура не входять у цей retrieval run.

## Повний пакет доказів

| Первинний artifact | Bytes | SHA256 |
|---|---:|---|
| Model `16303440850` | 135761 | `8bd72185e60c7118f13962410e268551ace3c52443dde68d4678bbf77a3f0c62` |
| Windows source `16300853233` | 25859 | `23ff7585e4f5d56b6d0dca6968aa88173472a0dcb8061223eb24db229f2954bb` |
| Linux source `16301191898` | 26552 | `beec10bac96ff7dbad79c5ced2211757d231978bd7854f8904029c2895428653` |

У цій директорії збережені всі три перевірені ZIP, точні розпаковані файли, primary model log, API run/jobs/artifact metadata та незмінні source snapshots. `independent-first-acceptance.json` — висновок із кожною policy bound та джерельними ідентичностями. `raw-arithmetic-review.json` — перерахунок усіх 672 rows. `verify_first_untouched.py` використовує тільки стандартну бібліотеку для arithmetic і читає exact Git objects; застосунок/harness/model/test модулі не імпортує.

**First FAIL залишається FAIL.** Пізніше виправлення повинне зберегти regression над цим corpus та виконати чинну зафіксовану вимогу нового untouched qualification cohort. Mixed520 restore — окреме приймання інтеграції; воно не може замінити цей числовий результат. Загальний Plan6 DONE і source-grounded answer correctness цим оглядом не прийнято.
