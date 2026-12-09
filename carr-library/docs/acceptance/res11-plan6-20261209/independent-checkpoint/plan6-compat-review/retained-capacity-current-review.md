# Plan 6: фактичний retained corpus та сумісність receiver

## Висновок

**Новий масштабний CI не потрібен для цього перевіреного профілю.** Приймається фактичне виконання [run47649091744](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47649091744) на source `2dce22bb4428ac0a837503a45967532296d5cd2c` зі scoped compatibility до receiver `04d6c086d7e89303dc4a9e94f87081fcce983e20`. Попередній локальний draft `08528d0007ac57b98c865b040ec12f7d3c699b01` не опубліковано й не запущено; він не є потрібною залежністю цього приймання.

Усі три Linux profiles —1k/10k/50k retained books,20k/200k/1M actual source segments,41/401/2001 exact result-page requests — **PASS**. Окремий contract job має4+5 PASS,0FAIL/SKIP. Перевірено original ZIP bytes/SHA256, точний tested-commit, harness hash і всі10 installed source-module hashes у кожному report.

## Первинні файли

| Профіль | Artifact ID | ZIP bytes | Перевірений SHA256 |
|---|---:|---:|---|
| 1000 | 15987038522 | 5035 | `7899769788c7c88e7b3e4f33afa18abeaceb74bc52059fa639aacd726c537db0` |
| 10000 | 15987473008 | 5555 | `b43b94b36b80437488ab0d43ba268865e3b40ecb0ca90022326ba49df835cd81` |
| 50000 | 15990383769 | 7539 | `c1750d490d03cd908a6ddde6ff2f7cfceccf71a86bd6eb85c2611bd0b5d31509` |
| contracts | 15987307515 | 1187 | `70135bbba9459632b2b466d2773358a1843eaacad1faf9f3b71ae34d84a59c50` |

Primary jobs:1k `146081309663`,10k `146081309637`,50k `146081309706`, contracts `146080769825`. Чотири originals, raw JSON, installed package lists, primary logs та API metadata збережено в `scale-2dce/`. Artifact retention закінчується13.12.2026, тому локальні originals варто включити до durable evidence.

## Фактичні виміри

Linux7.0.0-1020-azure x86_64/glibc2.39; Python3.11.18; SQLite3.45.1;4 logical CPUs. Усі числа нижче виміряні **на source2dce і цьому runner**, а не повторно на receiver04d6. Сирі JSON збережено без зміни точності.

| Метрика | 1k | 10k | 50k |
|---|---:|---:|---:|
| Каталог, P50/P95, с | 0.003494 / 0.003513 | 0.003188 / 0.003694 | 0.006626 / 0.009323 |
| Сторінка результатів, P50/P95, с | 0.235749 / 0.240947 | 0.308392 / 0.324001 | 1.214588 / 1.308965 |
| Відкриття source page, P50/P95, с | 0.005408 / 0.005507 | 0.005067 / 0.006274 | 0.011654 / 0.018780 |
| Підготовка original view, P50/P95, с | 0.007833 / 0.008342 | 0.009212 / 0.009721 | 0.032045 / 0.035959 |
| Звичайний імпорт, P50/P95, с | 0.656068 / 0.669209 | 5.288892 / 5.341699 | 33.210762 / 33.380727 |
| Новий startup process, P50/P95, с | 0.621215 / 0.624676 | 2.868226 / 2.875862 | 16.946402 / 17.005198 |
| Startup після restore, P50/P95, с | 0.625255 / 0.627175 | 2.849819 / 2.852662 | 16.839484 / 16.849656 |
| Peak RSS лише parent, MiB | 48.570312 | 72.109375 | 164.390625 |
| Logical disk у фазових точках, bytes | 196635301 | 591783645 | 2349740633 |
| Повний elapsed, с | 56.162157 | 468.674434 | 4604.994323 |
| Backup, с | 10.038448 | 75.003194 | 424.385780 |
| Verify, с | 1.979342 | 9.794537 | 55.380401 |
| Restore, с | 10.286079 | 76.272593 | 452.208902 |

P50/P95 — nearest rank. Для public import/source-open n=12, startup n=3; для search n=41/401/2001. Малі n не дають універсальної оцінки хвоста. На50k public import справді займає приблизно33с, startup приблизно17с; ці затримки не приховані. Search Stop latency становить0.000091622с, але **owned-worker Stop** на50k —16.644499с; це різні виміри.

## Що реально виконано

- Корпус створено чинними retained/catalog/revision writers по250 книг на транзакцію; кожна має власний original і20 strict UTF8 segments. Це не50k звичайних supervised imports.
- На кожному масштабі виконано **12** звичайних `LibraryApp.import_file` для окремих двосегментних текстів; їхні часи й denominator збережено окремо.
- Пройдено всі exact literal hits, незалежну library isolation, source Copy, reopening cursor, cooperative cancellation/retry,12 source opens, actual owned worker cancellation/resume після видалення лише синтетичного external input.
- На кожному масштабі виконано повний `large-source-v1` library backup, verify, **фізичне видалення тестової live library**, restore в інший root, порівняння повного ordered catalog/source identity, перевірку всіх manifest files,12 source opens і три fresh startup processes після restore. Відновлено1014/10014/50014 editions.
- На50k snapshot містить50033 files/1188180955 logical bytes. Повний repeated search через усі2001 pages **після** restore цей harness не робить: separate520 mixed-library restored-search/native route зберігає власне приймання.

## Чому source compatibility обґрунтована

Benchmark, workflow і pyproject byte-identical між2dce та04d6. Перевірено31 AST-identical called method: LibraryApp initialization/import/resume/catalog/search_page/copy/backup, storage transactions/publication, pagination candidates/scope/metadata, document admission та shared file helpers. Цілі modules ingest pipeline, retained assets, catalog membership/registration/read views, reader, streamed TXT/worker, text attestation і backup capacity також exact-identical.

Решта релевантних змін обмежена такими гілками:

1. **Printed-label authority.** Fixture має лише logical TXT locators з `printed=None`, `verified=False`. `Locator.from_persisted` повертає звичайний strict constructor, printed authority лишаєтьсяFalse. Literal `_read_source` SQL AST-identical; semantic question fallback не виконується.
2. **Backup namespace/cleanup.** Ті самі capacity names, manifests, sizes, copy/hash loops і payloads. Bounded scandir порівнює ті самі назви; Stop/identity settlement посилено. Додатковий pending scan стосується малих `import-requests`/`import-batches`, а не50k originals. Чинні guard gates [48220430865](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48220430865), [48243080568](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48243080568), [48251864249](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48251864249) зберігають своє приймання.
3. **Спільні helper modules.** Самі використовувані file helpers і `document_request` незмінні. Змінені audio project/cache/atomic JSON branches не обираються цим fixture; document broker має окремий незмінний `operations._state.atomic_json`. OCR rotation/GPU paths не виконуються.

Це scoped перенесення функціонального corpus/restore profile з видимим історичним baseline вимірів. Воно не приписує receiver точний новий elapsed/RSS і не означає виконання цілого нового HEAD. JSON receipt містить точні Git blobs, SHA256, AST fingerprints та перевірені гілки.

## Межі

Parent RSS не є peak усього process tree. Disk — logical bytes у фазових точках, не transient high water. OS disk cache не очищено. Python socket guards не доводять native-worker egress isolation. Semantic model, native UI/NVDA, Windows50k, зовнішній viewer, whole-machine migration та final application install/distribution цим прогоном не прийняті. Windows/mixed-source/native й2GiB мають власні фактичні докази.

Історичний431 report лишається недоступним через expired artifacts; його відсутні P50/P95/RSS не вигадані. Поточне рішення спирається на новіший повністю перевірений2dce proof. Ledger, GATES і remote не змінено; нових CI не запущено.
