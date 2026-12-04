# RES-09 — діагностична ізоляція абзаців EuroLLM (2026-12-04)

База: 9cfc53450dca31373792f74987962165574b9a39.
Точний донор #1817: 55cb28f9ed068ccc04242c56330b5c43e90b2071,
probe.py blob 9c891d0337ddc7d89db2a8009632c3448eb294cf.
Не змінює продукт, модель, джерельний корпус або попередні результати.

DONE: попередній фактичний EN→UK Q031 у run 47243109430 має два
вхідні абзаци, але втратив другий. Q032 та обидва UK→EN є контролями.
Усі чотири джерела побайтово відтворені з восьми частин; точні пробіли
між абзацами не передаються моделі. Окремі сирі відповіді, запити та
хеші зберігаються; assembler повторно перевіряє квитанції та не
публікує неповну похідну. Для експериментальної похідної видаляються
лише крайові пробіли модельних відповідей. Нова мовна якість NOT_ACCEPTED:
поділ може погіршити контекст або займенники. Це діагностика, не
гарантія семантичного збереження абзацу.

Локальний source test: 5 unittest methods PASS, 8 негативних
subtests у test_fail_closed; exact donor blob перевірений.
Продукт, новий інференс, незалежна людська оцінка, Windows/NVDA,
фінальна збірка NOT_RUN. Не активувати автоматичний fallback.

Workflow використовує три точні checkout: діагностику, донор і
reviewed provisioning helper ef1539b9847b812a84c30269c926474c632182c7.
Лише публічні дані, numeric loopback, без платних API.


## 2026-12-04 — фактичний результат і посилений контракт

База перенесення: 9a558bf67b17c56982956b256c00ff9ef95a57bf. Донор #1851 491ff72ea88cfa7e3fd4fd04f558f1bce2b1f577. Історичний branch-specific workflow не переноситься й повторно не запускається.

DONE: [первинний CI 47259400422](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259400422), job 144794832741 — SUCCESS. Artifact 15804848962: 23433 bytes, SHA-256 ee73f191b5a72c6f060f9d2cc9e7c5812127dbfec2a9235e53a4861bb2a7b546. Незалежний локальний replay: 21/21 архівних записів, 8/8 квитанцій, 4/4 похідних, 35/35 runtime entries збігаються з перевіреним baseline 614a15a0654941523062487328710e665d435a7b458c57052bd5ba0da985591e. Baseline 64 квитанції повторно перевірено через #1831 audit.py.

EN→UK Q031 відновив пропущене речення «Вони порівняли обидві групи, не поєднуючи їх.» (1→2 абзаци). Інші 3 матеріали мали 2→2 абзаци; одна похідна побайтово незмінна. EN→UK Q032 досі містить граматичну помилку «окрему переклад». 4 контрольні матеріали не доводять загальної мовної готовності.

DONE — виправлення суто діагностичного assembler: 10 негативних сценаріїв раніше помилково приймалися (missing/wrong schema, bool exit, float count, empty runtime inventory, wrong/missing asset declarations, false human/product/distribution status). Після зміни 6 unittest methods PASS, у т.ч. 10 нових негативних та 8 наявних. Окремий незалежний replay auditor: 4 methods PASS, 14 негативних мутацій архіву. Після першої локальної спроби виправлено тип runtime_inventory з list на фактичний dict; остаточний assembler відтворює 4 похідні з реального архіву, із підстановкою перевірених джерел baseline замість читання повного frozen corpus. Повторний повний CI зміненого коду NOT_RUN. Новий model inference у цьому аудиті NOT_RUN.

Exact tested blobs: paragraph_arm.py 5b57cd666cfc780d177ebd4731ead1e6618356fd; test_paragraph_arm.py e95d744386067bc2be60e0e0962f6076d3749ec5. Команда з цієї папки: PYTHONPATH=<exact #1817 donor directory> python -B -m unittest -v test_paragraph_arm.

Professional quality NOT_ACCEPTED; human review, production application, installed Windows/NVDA, optional external providers, OS egress isolation and final build NOT_RUN. Distribution NOT_CLEARED. Ніякого автоматичного fallback чи активації моделі.
