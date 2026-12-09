# Інтеграційний статус: SUPERSEDED_VARIANT

**SUPPLEMENTAL_SOURCE_EVIDENCE / SUPERSEDED_VARIANT.** Цей каталог зберігає
відтворюваний доказ для окремого source donor; його реалізацію не слід
переносити поверх нового canonical core існуючої #3668. Окремий implementation
PR для цього donor не потрібний. Попередні 15 файлів доказу залишені незмінними.

| Роль | Точна ревізія |
| --- | --- |
| Наш перевірений source donor | [`149dafac4ee51d505626a31768fe6b14a461289c`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/149dafac4ee51d505626a31768fe6b14a461289c) |
| Опублікований незмінний proof цього donor | [`8a8a6cc4a8a7a0dee505ec3e3a5f948d33b45583`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/8a8a6cc4a8a7a0dee505ec3e3a5f948d33b45583) |
| Обраний canonical source freeze існуючої answer-гілки | [`a26b7887611bc7c56df898ca7ec881c2ed048d55`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/a26b7887611bc7c56df898ca7ec881c2ed048d55) |

Це статичне порівняння саме `a26b788`, не підтвердження будь-якого пізнішого
рухомого HEAD. Прочитано лише runtime source, два відповідні test modules,
campaign metadata та незмінний provider fingerprint path. Нові cohort facts
не відкривалися; тестів, native validation чи inference для `a26b788` тут
не запускали.

## Чому canonical source замінює наш варіант

У `a26b788` assessment містить `parts` та `missing`. Answer grammar вимагає
`missing=null` і 1–8 parts із `sufficient=true`. Abstain grammar вимагає
окремий missing item із `sufficient=false` та 0–7 інших parts, які можуть
бути supported або missing. Парсер незалежно перевіряє той самий інваріант
і загальну межу восьми пунктів. Тому all-true abstention вже структурно
неможливий, а mixed supported/missing checklist зберігається без tuple union.

Той самий core також дозволяє одному assessed relation містити кілька
source/span groups. Grammar зв'язує кожний span enum із конкретним source;
парсер перевіряє зв'язок, дублікати й точну сукупність citations у claim.
Це охоплює нашу причину виправлення та додатковий joint-source дефект.

Обидва незалежні варіанти мають назву wire `/4`, але **різні несумісні
структури**. Наш missing-only list і його parser regression, що відхиляє
mixed checklist, не треба cherry-pick у grouped canonical protocol.
Campaign canonical source окремо позначає `grouped_source_span_ids`.
Повний prompt і schema входять у approval fingerprint, тому номер `/4`
сам по собі не робить consent чи output двох варіантів взаємозамінними.

## Корисні review findings для власника canonical core

Це вимоги до доказів для точного canonical source, а не знайдені runtime
регресії чи вимога змінити вже frozen source.

- **Native constrained decode.** Наша пара actual all-true abstention failures
  і pinned b6000 validator лишаються придатними як regression inputs/method.
  Переглянуті canonical tests перевіряють schema AST і парсер. Для grouped
  wire потрібен власний exact-source native receipt: supported answer,
  supported parts + missing false, неправдивий all-true abstain, source/span
  binding і межа восьми items. Наші 206 результатів до іншої grammar не
  переносяться; діагностичні копії мають лишатися окремими від model outputs.
- **Попередній consent.** Existing wrong-mode approval regression і незмінний
  fingerprint path підтримують потрібну гарантію. У переглянутих tests немає
  окремого переходу старого `/3` consent або нашого іншого `/4` consent до
  grouped `/4` із нульовим dispatch. Наш proof є прикладом такої перевірки,
  але не є її виконанням на `a26b788`.
- **Історичний abstention backup/restore.** `ResearchDraft`,
  `_parse_stored_draft`, `research_request`, `generate_research`,
  `render_research` і `save_research` AST-ідентичні базі `0aabd47`;
  `STORED_SCHEMA` лишається `/1`. Отже, у порівнянні не знайдено зміни
  persisted contract. Canonical tests містять legacy answer shape та
  backup/restore нового joint-source answer; специфічний старий abstention,
  утворений із mixed `/3` assessment, покритий нашим окремим proof. Його
  receipt не слід видавати за нове виконання на canonical source.

Статично звірений canonical runtime blob:
`ebf954cf0e535ad835e798e203794ac0bfa25323`; campaign blob:
`c1182c3a0689eb26f4dfad372861351880afe193`. Provider blob незмінний від бази:
`ab50e6c90df52e763964ec1db9b6fb4fa388ebcf`.

## Межі статусу

**189 tests і 206 native checks належать тільки `149dafac`, не `a26b788`.**
Первинний first70 результат 58/70 та всі failures незмінні. Цей додаток
не засвідчує модельну якість, не приймає нову campaign і не змінює D12-B
або цілий План 6 на DONE. Подальша кваліфікація належить одному canonical
core існуючої #3668 з його власним замороженим source, регресіями та
незалежно підготовленим untouched cohort.
