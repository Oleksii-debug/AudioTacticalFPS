# Plan 6: точний залишок і приймання спільного кандидата

Стан перевірено 9 грудня 2026. **Сумісність прийнятих D11/D13 компонентів із receiver `ca8e82a2c35629116151258cfc02b3a34f2d229f` підтверджена в заявлених межах. Весь Plan 6 ще IN_PROGRESS.** Цей документ не додає порогів, обов’язкових повторів чи нової продуктової гілки.

## 1. Що вже достатньо доведено

| Початковий обсяг | Наявний доказ і його межа | Залишок для фінального C |
| --- | --- | --- |
| Незалежні бібліотеки/колекції, дедуплікація, редакції, метадані, оригінали — D11-A | Прийняті metadata/source/lifecycle receipts; незмінені application/import/catalog authority paths через ca8. | Прив’язати точні або окремо перевірені залежності C. Новий імпортний benchmark не потрібний. |
| Великий різнорідний імпорт і місткість — D11-B, V3-07 | Історичні фактичні 5000 inputs/4994 publications, retained 1k/10k/50k та 2 GiB джерела вже прийняті в RELEASE. Це різні вимірювання, із власними OS/source/resource межами. | Зберегти початкові SHA та scoped carry. Не називати retained50k п’ятдесятьма тисячами звичайних UI imports і не вигадувати нове вимірювання пам’яті. |
| Backup/physical restore, точні джерела, пошук і цитати — D11-C/D12-C/D13-C | Прийняті mixed520 route та окремий restored520 native/NVDA route; оригінальні search/journey bounds збережені. | Матеріальне порівняння C із пакетами source/native. Не повторювати 520/50k лише через новий unrelated commit. |
| Дослівний/логічний/тематичний/семантичний/міжмовний пошук — D12-A | Прийняті literal/logical/scope/ranking contracts. | Якість нового selected admission окремо нижче; функціональна наявність не заміняє D12-B. |
| Цитати, ревізії, CSL/RIS/BibTeX, бібліографія та Zotero bridge — D13-A/B | Реальне Zotero10 exchange/restart/restore, source42f78/run48315967755; прийнятий receiver72069. Усі99 записаних citation dependencies незмінені545→ca8, із96 початкових exact Zotero blobs і3 раніше перевіреними deltas. | Отримати C з цими залежностями. Native Word/Office account не є додатковою умовою: ТЗ дозволяє Zotero bridge. |
| Нотатки з кількома джерелами та backup merge | #3710 exact2e1a33f, run48344901435:19 complete modules/286PASS,0FAIL/SKIP на кожній ОС. Decoder і3 storage blobs exact ca8; catalog authority exact3710. | Зберегти ці bytes/контракти в C. Повторний merge або новий codec не потрібні. |
| Portable sync, lawful optional acquisition, outline/comparison exports | Уже прийняті окремі sync/acquisition компоненти; outline/literature/review matrix core незмінений. #3708 має actual bibliography/outline/matrix exports і обидві мови. | Зберегти межі: контрольоване acquisition не доводить живу доступність постачальника; метадані матриці не доводять правильність згенерованої відповіді. |
| Поточна локалізація каталогових команд | #3708 exacted5d214, run48351651763/job148473556412:173 strict source PASS; кожна мова16cases/80checks/14stages/38UIA-MSAA rows/16menu events; final verifier PASS/errors=[]. Три UI blobs exact ca8. Formatters exacted5, `_evidence_links` exact3710. | Нового source/native replay не потрібно для цього прийнятого поєднання. Це не physical keyboard/NVDA/human-language verdict. |

Основний published carry packet: [abe060b2](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/abe060b2ef54c7203710cc89a7900cadb8cc8b0e/carr-library/docs/evidence/res11-plan6-common-compatibility-20261209). Новий машинний addendum: `compatibility-review.json` у цій папці. Він також перевіряє точні вже прийняті provider-history/preference merge postimages; нового приймання Plan7 тут немає.

Фінальний fresh read receiver о17:22 UTC: `94cbc33d610b845dab7ed3e753f2b491457fc131`,16ahead/0behind ca8. Новий `receiver-94c-noninterference.json` підтверджує відсутність змін D11/D13 paths:7 production changes стосуються audio/book/transcription. Єдиний shared файл runtime_settings змінює тільки `_ProfileSpeechEngine.synthesize` (31/32 methods exact): додано перевірку change-time/SHA256 retained PCM перед публікацією; research/semantic/registration paths незмінені. Це scoped noninterference, не нове приймання аудіо або всього HEAD.

## 2. Мінімальний незавершений обсяг

### D12-B: справжня якість обраної реалізації

Єдиний обраний owner — #3652, production freeze `18a0961631d39a922f752d79fd819c4d774e9779`, selected `.30/.20/.25`, звичайний global `.435/.30/.25`. Сам вибір кандидата не є PASS. Його власний уже підготовлений ordinary-product replay/qualification має дати повні первинні результати й незалежний review; іншу модельну гілку або дубль запуску не створювати.

Незмінна policy SHA256 `09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62` вимагає:

- Усі п’ять legacy fixtures і обидва ranking choices, точні bytes/проєкції, paired-order identity. Recall/MRR loss не більше .05 overall і на кожній мові; axis FPR≤.25, pooled FPR≤.10 over18negatives.
- Original/exposed independent cohorts як регресії та нова, справді недоторкана cohort після остаточного production freeze. Наші чотири файли `plan6-retrieval-v2` прив’язані до cfd7 і залишаються UNUSED; їх не можна перейменувати як cohort18a.
- Topic workRecall@5≥.90, workMRR@5≥.85, P@1≥.85; per-language≥.90/.80/.80. Вікно — саме перші5 показаних rows, обрізане **до** edition/work dedup.
- Explicit selected edition recall@5=1.0; source/quote exactness=1.0; wrong workspace/edition=0. Topic і selected negative FPR≤.10 за погодженим до exposure тлумаченням; загальний p95≤2000ms для обох виконань. Окремий per-language FPR або latency threshold не додається.
- Exact source/runtime/model/module/fixture/selection hashes; ordinary `LibraryApp.search`/validated explicit edition intent; native isolation до/після й owned cleanup. Network attempts лишаються NOT_MEASURED, якщо їх не вимірювали.
- Development384 replay зберігає всі36 positive,12 на мову, та окремі348negative-pair/192true-negative/156wrong-edition denominators. Калібрувальний FPR не підміняє незалежний acceptance FPR.

Зберегти як FAIL старі2/18 pooled-FPR, prospective11/19 numeric gates, fbd selected21/24 і всі наступні failed/development profiles. Наші P1/P2/P3 — supplemental, не elected acceptance.

### V3-08: фактичні grounded answers і summaries

Єдиний elected answer successor `71a1e1c8ed4e2c0809d7dd805ccca84eb03f6a43` зберігає прийняті summary prefixes і виправляє загальний answer protocol. Його source review не доводить поведінку моделі.

Потрібне вже заявлене виконання5cohorts×10:40 exposed regressions плюс10 справді fresh v5. Усі відповідні outputs перевіряються за незмінною policy: strict schema/status, кожний факт та citation, точне видання, усі запитані частини, absence/related-answerless abstention, необхідність/достатність умов і conjunctions, процедури/об’єкти/інтервали, мова. Multi-source summaries перевіряються за цими ж правилами; зведена матриця метаданих не замінює їхню factual fidelity. Збереження/повторне відкриття/physical-original-root restore мають власні exact receipts без додаткового model call.

Зберегти всі попередні FAIL: first10; automatic20/20 але independent19/20; primary30 independent23/30 після condition addendum; first40 —30/34 returned responses accepted,4qualityFAIL,1dispatched/noresponse,5notcalled. Шість summary outputs останнього запуску PASS лише у своєму обсязі; два відсутні outputs не оцінені. Нові явні per-cohort1620/1650 bounds не видавати за незмінений старий shared1620 budget. Жодної автоматичної якості з числа schema/save PASS.

### Один сумісний кандидат

Після двох фактичних quality PASS final integrator отримує один immutable C/tree: актуальний receiver, обраний18a runtime,71a answer source з exact final harness, accepted177 advertised-Alt+A correction та збережені3710/3708 зміни. Перевірити лише реальні source/runtime/contract deltas проти published packet та цього ca8 addendum. Не переносити donor-only177 workflow guard для direct parent/5-path diff у common workflow: його гарантія вже є в історичному native receipt.

## 3. Точна контрольна транзакція після PASS

`validate.py` blob `a338e28a2aef7a32c582504779df691b2b0bf487` лише перевіряє структуру. Зараз8/9 Plan6 CEU DONE, тількиD12-B IN_PROGRESS; original requirement6 IN_PROGRESS. Для справжнього Plan6 DONE потрібні всі три прийняті напрями **11,12,13 на тому самому C** та original record6 DONE.

1. Fresh-read state/D12.json і RELEASE.json з expected blob SHA; зберегти чужі нові записи й історичні FAIL. D12-B →DONE лише з exact tested candidate, primary evidence URLs, scoped verified_scope, blocker=null. Старі D11/D13 CEU можуть залишити власні історичні tested SHAs; додати конкретний compatibility reference, не переписувати їх як виконані на C.
2. `RELEASE.candidate_sha=C`, nonempty HTTPS `candidate_evidence_urls`; upsert `accepted_directions`11/12/13 з `candidate_sha=C` і прийнятими scoped proofs.
3. Перевірити **всі вже наявні candidate-bound rows**. На цьому snapshot це accepted direction3 і обидва DONE routes на old5c. Їхнє збереження потребує вже наявного D03 та document-route carry до C; не можна просто змінити global candidate і залишити суперечливі rows. Це структурне узгодження історичних приймань, не новий Plan6 audio/manual gate.
4. `original_plan_requirements["6"]`: `status="DONE"`, `candidate_sha=C`, `remaining=[]`, nonempty `evidence_urls`, конкретний `verified_scope` для всього початкового Plan6/V3-07/V3-08. Зберегти source_urls і limitations/accepted_component_scopes. Plan7 та інші плани не закривати цією дією.
5. Запустити незмінений validator на свіжому повному control checkout, зробити remote readback. Очікується Plan6:9/9CEU,3/3compatible directions,original requirements:DONE. Structural PASS сам не заміняє engineering review.

`release_status` залишається IN_PROGRESS. Canonical merge, фінальна збірка, інсталяція й увесь продукт цим Plan6 прийманням не оголошуються завершеними.

## 4. Прив’язка невикористаної роботи

`/workspace/scratch/37269e3e0ee9/plan6-retrieval-v2/unused-status.json`, SHA256 `39bfb1cfa01490c52d1d2617e3a6ffcbad66abe15fe2d88d8e5930f48943e6ee`, зберігає hashes усіх4 файлів і початкову cfd7 provenance. Zero inference, жодних змін facts/labels/provenance після freeze або election. Primary18a має власну незалежну cohort.
