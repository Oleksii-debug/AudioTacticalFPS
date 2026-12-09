# Чи можна зараз закрити інші три початкові плани

**Серед перевірених планів 1, 4, 5 і 8 немає трьох, які зараз можна правдиво оголосити повністю DONE.** Кожен має початкові невиконані умови. Це read-only triage поточного `RELEASE_PLAN_UK.md`, V3-10 та release-control state; нових вимог, model campaigns або виправлень цим документом не відкрито.

| Початковий план | Що вимагає первинний release plan | Наявний обсяг та реальна незакрита умова | Висновок зараз |
|---|---|---|---|
| 1 · Голос і мови | Дозволені записи з різними сесіями для відбору референсу й оцінки; той самий профіль українською, англійською та мовою поза референсом; перевірка слів, наголосів, тембру й подачі. | D01-B і D18-A мають scoped DONE. D01-A/C та D18-B/C не мають повного actual cloning/runtime/rights, незалежних reference/held-out матеріалів і людського висновку про voice identity/вимову. Каталог мов не є actual coverage. | OPEN; не закривається новою табличкою чи повтором уже прийнятого carrier test. |
| 4 · Керування | Команди без миші, фокус, назви, стан, progress/errors/Cancel і повернення фокуса EN/UK; reader/player/NVDA/audio outputs на одному кандидатові. | D02-A/B, D08-A/B, D16-A/C мають окремі прийняті scopes. V3-10 прямо вимагає manual Windows 11 NVDA з real keyboard та real audio devices для основних маршрутів; D02-C/D08-C/D16-B зберігають незалежну вимову й фізичне керування. Нові фактичні native automation PASS лишаються чинними, але не підміняють manual частину. | OPEN; фізичні й незалежні слухові умови присутні в початковому ТЗ. |
| 5 · Обробка матеріалу | Різні й змішані записи Whisper/мовців, документи різної якості, незалежні двомовні приклади; original/derivative, quality, Stop/resume, export та перевірка байтів. | Є source/native/runtime компоненти D07/D09/D10. Однак D07-B має реальні ASR/diarization quality відмови; D09-B — незакриту істотну semantic помилку; D10-B — mandatory typography/Unicode non-regression FAIL. Потрібні exact supplied-worker qualification та незалежні матеріали/двомовна оцінка, а D09-C також повний physical long-document route. | OPEN; це чинні якісні відмови, а не лише очікування CI. |
| 8 · Остаточна поставка | Усі докази попередніх планів на одному SHA, дозволена фінальна збірка, підпис і components, чисте встановлення, offline запуск, update/rollback зі збереженими проєктами, точний запуск і журнал. | D17-A/B/C відкриті: exact component rights/pack authority, prior-plan та common-candidate gates, signed final package та installation/update/rollback. Поточна робота не дозволяє нову final build/install. | OPEN; source-only компонент не є прийнятою фінальною поставкою. |

## Точна manual умова плану 4

`UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md`, V3-10: “Manual Windows 11 NVDA with real keyboard and real audio devices for import, editing, audio, dialogue, save/restore, effects, assistant, academic tools; record spoken labels, focus, failure, not simulated evidence.” Це чинний required пункт, а не додатковий критерій цього аудиту. Optional spatial processing або окремий tactile-hardware gate тут не додаються.

## Межі triage

Прочитаний control snapshot містить історичні невдалі runs поряд із новішими scoped PASS. Висновок не використовує як нові blockers старі voice-discovery, export-focus або favorite speech помилки, для яких уже є наступні виправлення й нові фактичні результати. Залишені лише незалежні умови з первинних планів і неусунені domain-quality відмови. Прийняті компоненти не понижено.

Це не висновок, що безпечно продовжувати роботу неможливо: finite source gaps, receiver composition, незалежна перевірка та збереження первинних доказів можуть виконуватися далі. Він лише не дозволяє вибрати будь-які три з цих чотирьох планів і замінити їхній початковий обсяг завершеними компонентами.

Джерела: `RELEASE_PLAN_UK.md` розділи 1/4/5/8; `UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md` V3-10, blob `d0b2761dd22b33233b311d4800230fb47f5d3d8b`; release-control `state/D01.json`, `D02.json`, `D07.json`, `D08.json`, `D09.json`, `D10.json`, `D16.json`, `D17.json`, `D18.json`. Супутній [початковий обсяг плану 3](PLAN3_ORIGINAL_SCOPE_AUDIT_2026_12_09.md) має власні ordered requirements, два конкретні remaining source gaps і точні межі current favorites CI.
