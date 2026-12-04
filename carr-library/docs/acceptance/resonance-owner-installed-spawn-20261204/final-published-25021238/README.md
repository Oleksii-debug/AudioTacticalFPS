# DONE: штатний installed-прогін — 191 PASS на опублікованому джерелі

**Звичайний `scripts/ci_check.py --installed` виконав 191 PASS / 0 FAIL / 0 SKIP без environment prebinding.** Точний опублікований commit — `250212382a174f7e40a4f658c4f16d0ee71ff59f`, дерево `a1dd64497424f1cedb42da3baf9360d0300166a6`. Робоча копія була чистою до й після виконання. Тривалість восьми повних модулів — **12,16 с**, exit **0**, distinct PASS node IDs — **191**.

Це закриває попередній `NOT_RUN` для ordinary installed 191 після виправлення spawn. Історичний prebound-прогін `2979595c`, початковий source-fallback FAIL та відхилений installed-first hook залишаються окремими доказами.

| Повний модуль | PASS |
|---|---:|
| `tests/ingest/test_res12_catalog_acknowledgement.py` | 40 |
| `tests/ingest/test_res12_catalog_postcheck.py` | 12 |
| `tests/ingest/test_res12_catalog_publication_recovery.py` | 51 |
| `tests/ingest/test_res12_terminal_receipt.py` | 24 |
| `tests/storage/test_res12_storage_transaction_owners.py` | 12 |
| `tests/ingest/test_res12_ingest_journal_owners.py` | 23 |
| `tests/storage/test_res12_revision_savepoint_owners.py` | 14 |
| `tests/ingest/test_res12_sqlite_commit_death.py` | 15 |

## Фактично виконаний код

Read-only спостерігач не імпортує application-пакети та не містить коду environment prebinding. Він записав origins **усіх восьми pytest-процесів і дев'яти справжніх SQLite-death дітей**. Перевірено **68 унікальних production-модулів і просторів імен**, включно з обома коренями `carr_library`/`bootstrap`, vendor hasher та `publication_settlement`. Усі origins і hashes відповідають установленому wheel; source fallback немає.

У дітях origins записано на реальному `sqlite3.connect` до штатного `os._exit`. Fault injection, SQLite COMMIT, коди завершення та assertions не змінено. Ролі процесів визначено за точним аргументом `--multiprocessing-fork`. Штатний runner сам забезпечує коректні imports через прийнятий приватний spawn guard.

## Wheel і незмінність джерела

Використано попереднє окреме встановлення свіжого wheel, початково зібраного з `2979595cd38bca19c28275ce8990daf4bcb04048`. Application payload, `bootstrap`, `pyproject.toml` та `MANIFEST.in` однакові в `2979595c` і `25021238`. Штатний `packaging/source_wheel.py` заново звірив wheel із точним **новим committed tree**: **546 payload files / 475 Python-файлів**. Усі 475 установлених Python-файлів повторно перевірено перед і після виконання; inventory незмінний.

Wheel SHA-256: `d237d92ce7c0fcea7a51cb444af838886418b24c367db0b9f06ceaf46f17960e`.

Усі **2 500** відстежуваних входів джерела залишилися незмінними. Source inventory fingerprint — `06a64ece0c7227a9e0ef125b2beae14098b2220a96ead14eec13d79ddd0cd7f5`; SHA-256 before/after manifest однаковий: `fc341a8684d1f9eb4d368e9f6c29a5911dd70fa5e6ffdafcc0d3fc7f1034cc53`.

## Первинні квитанції

- [summary.json](summary.json) — exact source/tree, фактична команда, case counts і межі.
- [strict-installed-191.log](strict-installed-191.log) — повний первинний журнал; SHA-256 `c581680e96685355a0bf0c5597647d9e0e7aadb73b054f9a9a976a6b0e050e59`.
- [source-wheel-proof.json](source-wheel-proof.json) — wheel payload, заново прив'язаний до `25021238`.
- [loaded-production-audit.json](loaded-production-audit.json) — aggregate origins усіх 17 тестових процесів і точні hashes первинних process receipts.
- [completed-test-nodes.json](completed-test-nodes.json) — усі 191 distinct PASS node IDs.
- [input-bindings.json](input-bindings.json) — hashes runner, verifier, observer, восьми модулів та before/after inventories.
- [validation.log](validation.log) — фактичні before/after перевірки 475 installed Python-файлів і зведений результат.

**Межі:** Linux installed wheel. Windows/native виконання, новий owner ZIP та загальне приймання продукту цим локальним прогоном не заявляються. Додаткові тести або моделі не запускалися.
