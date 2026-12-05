# Історичний C3045: завершення Studio та точний обсяг доказу

## 1. Закритий обсяг — DONE

Збережено і перевірено первинний terminal результат CARR Studio на `3045a5d3964583ed96994a163cced76e5dca2d38`. Run `47565347018`, attempt 1, Windows job `145815723802` завершився **FAILURE** 5 грудня 2026 року о 22:29:42 UTC. Цей невдалий результат збережено без підміни на PASS.

Єдиний отриманий original artifact `15957035931` має 379 884 байти, SHA256 `29ef0b57576bcd291954d59d140770d0bbae487eee4d4ac2868f3ff798859ed5`. Усі 35 ZIP member CRC і SHA256 перевірено. Первинні API run/jobs/artifacts, фінальні 16 sibling states і повні оригінальні ZIP bytes входять у цей пакет. Один supported terminal job-log fetch повернув Transport closed; повторного завантаження не робили. Висновок спирається на фактичний original JUnit.

## 2. Причина та результати

1. Єдина невдала перевірка — `tests/assistant/test_planning_runtime.py::test_only_default_renderer_uses_shared_resource_and_music_admission[shared-admission]`. Старий вкладений fixture `managed()` не приймав уже наявний keyword `content_cancelled`; отримано TypeError.
2. Original `audio-source.xml` містить 29 003 testcase elements: 28 791 без adverse outcome, 1 FAIL, 211 SKIP. Raw suite metadata окремо має `tests=29037`, `failures=1`, `errors=0`, `skipped=211`, `time=6009.165`. Додатковий pytest accounting не нормалізовано в нові вигадані тестові результати.
3. Останній CASE_START і CASE_END мають номер 29003. Джерельний corpus завершився; фактична причина цього run — зазначений TypeError. Цей результат не свідчить про зависання або вичерпання aggregate budget. Installed step 15 не виконувався.
4. У точному пізнішому `f4c09b76724ea8da53909b18112311938c4cdea5` fixture blob `03c504b11f7c4b410cbc5b21b2857db24c57143c` уже приймає `content_cancelled`, виклик передає `pure_stop`, а fixture перевіряє його тотожність. Це static current-byte correlation, без нового виконання current head. Новіші зміни fixture збережені; файл відрізняється від історичного `64ad8190`.

## 3. Остаточний історичний стан sibling CI

На точному C3045 усі 16 pull_request runs terminal: 13 SUCCESS, 2 FAILURE, 1 CANCELLED. `head-runs-original.json` містить первинні run IDs, head SHA і висновки. Два FAIL — Studio та integrated desktop; RES-11 має CANCELLED. Жодний cancellation не перейменовано на PASS.

## 4. Межі завершення

Цей docs-only checkpoint закриває збереження та класифікацію оригінального історичного Studio failure. Він не змінює продукт, workflows, locks або active refs і не створює нового тестового gate. C3045 результати не переносяться на новий source, owner, original-wheel consumer, final ZIP або канонічну інтеграцію. Вісім загальних планів і 18 продуктових напрямів не позначаються DONE.

Історичний попередній scoped checkpoint — `5968e0d621eca2e00e4d0b609c10eb64d6a64c70`. Чинний склад і виправлений owner продовжують уже призначені виконавці.
