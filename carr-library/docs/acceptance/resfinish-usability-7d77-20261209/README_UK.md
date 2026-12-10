# DONE — точний текст читання, доступні сценарії та обмежений пошук SAPI

## Результат

Чотири конкретні виправлення [PR #3769](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3769) злиті до спільного receiver як **5da1b11e9ba3a4df44fb364b3de38dea73b914ce**. Перевірене виконуване джерело — **43d63a9a55488bc33fcc0baf5f3c3cf696bb3785**, tree **3299f226b2a4807c7b7f3678efc5a34fb8686ce2**. Незалежний readback підтвердив точні merge parents cf7ca211 + 43d63, дерево 6c568fbdcba340a2a28c927b5d73d41fe96c95db та збереження всіх 15 наших змінених файлів коду/тестів/workflow і всіх 27 інших вхідних файлів коду. Усього merged дерева окремий native-запуск не заявляється.

1. **DONE — джерело читання.** Read aloud використовує перевірений pending_text. Незмінений оригінал CRLF не перетворюється на похідну копію через нормалізацію wx; позиції виділення й курсору після emoji зберігають джерельні offsets. Явна правка залишається копією. Читання не зберігає проєкт потайки.
2. **DONE — робота зі сценарієм під час пошуку голосів.** Поточний read-only discovery дозволяє редагування, Preview, Save/Save As/Save All/autosave. Пізні й скасовані відповіді не перезаписують поточний вибір; операції запису, рендерингу, заміни проєкту та publication authority залишаються послідовними.
3. **DONE — причина недопуску ресурсів.** Останній timeout зберігає фактичну причину, зокрема резерв вільного місця. Дедлайн, резерви й скасування не послаблені.
4. **DONE — обмежений пошук SAPI.** Обидва inventory transports використовують окремий inventory_timeout=10 секунд на один запит; озвучення зберігає timeout=300. Завислий primary завершується разом зі своїм сімейством до резервного виклику. InterruptedError припиняє операцію, без переходу до fallback. Відсутній або неприйнятий список залишається недоступним. Це не загальний 30-секундний ліміт усієї багаторушійної реєстрації.

## Фактично виконані перевірки

[Run 48429212387, attempt 1](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48429212387) завершився **SUCCESS** на exact 43d63.

| Середовище / сценарій | Результат |
|---|---|
| Linux source | 19 повних модулів, 676 PASS, 0 FAIL/SKIP |
| Windows source | Ті самі 19 модулів, 676 PASS, 0 FAIL/SKIP |
| Windows installed application wheel | Ті самі 19 модулів, 676 PASS, 0 FAIL/SKIP |
| Source native Read aloud | EN 36/36, UK 36/36, по 30 секунд; точний текст/позиції, cleanup 0 |
| Справжній SAPI source | Один pytest case, звичайний список + реальний native fallback; PASS |
| Справжній SAPI installed | Один pytest case, ті самі два внутрішні сценарії; PASS |

Це 676 різних portable cases у трьох умовах, не 2028 різних тестів. Усі 20 installed module invocations — 19 portable і один native SAPI — звірили байти та походження всіх 524 Python-файлів. Карта 3060 source inputs збережена до/після й між обома ОС. Звичайний SAPI повернув два реальні канонічні голоси за 5,469 секунди з джерела та 0,406 секунди з installed package. Після контрольованого TimeoutError лише primary-виклику справжній COM worker повернув ті самі два IDs за 0,250 і 0,235 секунди. Цей окремий керований сценарій не видається за відтворення фізичного зависання PowerShell.

[Первинні журнали, source/native/installed JSON та незалежний огляд wheel](run-48429212387/README_UK.md). Початковий SAPI portable модуль 12 FAIL / 2 PASS, виправлений 14 PASS і локальний composed набір 676 PASS збережені у [source-прийманні](sapi-inventory/README_UK.md). Наявний Linux-only skip справжнього Windows synthesis у старій окремій групі 165 PASS не входить до успішних 676.

## Справжній NVDA director

[Run 48429222222, attempt 1](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48429222222) на тому самому 43d63: **EN SUCCESS і UK SUCCESS**, по 288 native checks та 19 незалежно звірених NVDA speech observations. Кожен артефакт підтверджує походження 316 завантажених модулів. Save/Discard/Cancel, захист збереженого оригіналу та звичайне завершення власного NVDA пройшли без forced termination.

Залишок першого очікування discovery: UK 10,818838 с, EN 10,290271 с; другого — 0,777262 і 0,872286 с. Початковий критерій 30 секунд збережений. Первинні результати, повні журнали та NVDA transcripts збережені без втрати байтів у [native-прийманні](run-48429222222/README_UK.md). PCM незалежно перерахований; повні PCM залишаються в точно вказаних початкових артефактах. Endpoint binding прийнятий; speaker/process attribution не встановлена.

Це source/uninstalled, planning-only сценарій із фактичним NVDA/eSpeak та симульованими native keys. Фізичне натискання клавіш, людське прослуховування, нейронний синтез і model quality не заявляються.

## Перевірений файл програми

[Завантажити first-party wheel artifact 16347227386](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48429212387/artifacts/16347227386).

- Файл: universal_research_library-0.2.0.dev3-py3-none-any.whl.
- WHL: 3176205 байтів; SHA256 **07a5b125cad0e6d6f2fbbc6826526679d6967ca8f958e822af8c8d1a269addfa**.
- Artifact ZIP: 3122596 байтів; SHA256 **200c1126145eca339529780cadfe2da866039165f981349ecdac02903898e559**.
- Незалежно прийняті всі 613 RECORD entries, 596 source payload files та 524 Python-файли; обидва proof JSON точно збігаються у wheel і diagnostic artifacts.

Це Python application package exact 43d63 з усіма чотирма виправленнями. Він не включає окремих dependency wheels, native runtimes чи моделей і не є автономним Windows EXE/Setup. Після 43d63 receiver отримав інші незалежні функції; вони не приписуються цьому wheel. Копіювання wheel поверх старого sealed installer тут не кваліфіковане.

## Збережені невдачі та початкові плани

Попередній 86dd director UK FAIL у run 48424213607, первинні результати й snapshot дочірнього PowerShell збережені [окремо](native-director-run-48424213607/evidence-receipt.json). Успіх нового 43d63 не переписує той результат. Успішний старий wheel 86dd, reader probe import/cursor failures і native 313 також зберігають свої точні джерела й обсяги.

Цей closeout закриває чотири конкретні виправлення та наведені перевірки. Початкові повні плани зберігають фактичні стани в resonance/release-control-v1: виконання цих сценаріїв не закриває решту model quality, фізичного/ручного приймання чи кінцевого повного Windows delivery. Нових повних планів у цьому closeout не заявлено. Код і workflow не змінюються цим документаційним комітом.
