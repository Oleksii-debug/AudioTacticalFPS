# DONE — Linux installed-wheel recovery, 4 грудня 2026

**51 PASS, 0 FAIL/SKIP** у повному модулі
`tests/ingest/test_res12_catalog_publication_recovery.py`, запущеному через наявний
`ci_check.py --installed`. Свіжий wheel зібрано з точного опублікованого source;
залежності повторно використано з наявного локального середовища.

| Ідентичність | Значення |
|---|---|
| Перевірений source | `0de2873f7fb594bd6821652241f2223f04434142` |
| Перевірене Git-дерево | `a02a2e64275abe746084b762750b63677efe5b72` |
| Merge PR #2164 | `99f87ff238a85dc4cc4ede411a2152cd610f95fb` |
| Git-дерево merge | `1c8018ae8ba62d5a86ed58df0b9615c06f7543fa` |
| Wheel SHA256 | `8170392ee3143554c8a96c11873d072810449e1e7d7d154e38a7a74012f17939` |
| Wheel | `universal_research_library-0.2.0.dev3-py3-none-any.whl`, 2 781 071 байт |
| Windows / native installer | `NOT_RUN` у цьому прийманні |

Локальне звірення Git-об’єктів `0de2873f` → `99f87ff2` підтвердило рівно
**32 змінені шляхи, усі під `carr-library/docs/`**. Код продукту, тести,
залежності та workflow збережені. Виконаний installed-run прив’язаний до `0de2873f`.

## Первинні докази

- [summary.json](summary.json) — результат, точні source/test/helper хеші та обсяг.
- [strict-installed.log](strict-installed.log) — повний журнал усіх 51 випадку.
- [source-wheel-proof.json](source-wheel-proof.json) — наявний verifier звірив
  549 файлів wheel, зокрема 477 Python-файлів, із committed source.
- [loaded-production-594.json](loaded-production-594.json) — усі 42 фактично
  завантажені production-модулі й namespace мають походження зі свіжої інсталяції,
  включно з `publication_settlement` і `bootstrap.vendor.cairn_extractors.hasher`.
- [build-install.log](build-install.log) — фактичні offline build/install команди.

Усі 2 567 source inputs і всі встановлені Python-файли залишилися незмінними.
Пройдено три випадки відкритої сторонньої транзакції каталогу — ordinary,
streamed і file-backed PDF: первинна помилка, `pending` та власність транзакції
збережені. П’ять первинних файлів вище скопійовано побайтово без редагування.

[Повне source-приймання: 749 PASS у 27 модулях](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/0de2873f7fb594bd6821652241f2223f04434142/carr-library/docs/acceptance/resonance-ingest-convergence-20261204/README.md).
[Історичний попередній етап f9acc811](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/f9acc81114c0b83fc007a6401d1ca2fa3184dcd8/carr-library/docs/acceptance/resonance-ingest-settlement-20261204/README.md)
має окреме приймання; поточні source і дерево наведені в таблиці вище.

## Опційний пакет для чинної owner-гілки

Для `d38aaf8d1e9f007eb3d5c98c07d6b221751d8097` збережено
[перевірку застосовності](owner-d38/applicability.json),
[датоване спостереження стану](owner-d38/live-receipt.json) та
[об’єднаний source patch](owner-d38/owner-d38-source.patch).
Статус застосовності — `CLEAN_APPLICABLE`; змінюються лише сім названих шляхів.
Виконання тестів або нової збірки саме на target d38 — `NOT_RUN`.
