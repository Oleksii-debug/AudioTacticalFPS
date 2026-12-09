# NVDA: старий збій Search Center і вже наявне виправлення

## Завершена робота

`DONE`: встановлено причину фактичного збою [run 47038056028](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47038056028) на старому source `3a4595e97186e6ead16c58cd5232c74a3fbd345d`; точний старий модуль відтворює дефект у чотирьох constructor cases. Після відновлення точних поточних source bytes виконано **71 PASS, 0 FAIL/SKIP**: 67 NVDA contract cases і чотири наявні cases для EN/UK та поточної/відсутньої active library. Нових product або test implementation змін немає.

У focused NVDA workflow до наявного source-виклику додано лише вже виконаний constructor node. Native job, реальний драйвер, п’ять свіжих власних speech events для кожної мови, нативний keyboard input та звичайне завершення програми/NVDA збережено. Новий native запуск не створювався.

## Що сталося в старому запуску

NVDA працював із справжнім `oneCore`, app PID 2304 і NVDA PID 4732. Події 6 та 34 підтвердили назву й опис бібліотеки. Після звичайного `Ctrl+Alt+F` відкрився Research Search Center, але події 66–68 показали focused editable query із назвою **Libraries to search (Space selects)**. Очікувана назва query не прозвучала; через 25 секунд обов’язкова перевірка `search_query` правильно завершилася FAIL. До української native послідовності цей старий запуск не дійшов.

Причина — порядок створення native siblings: старий helper одержував уже створений control, а його StaticText створював пізніше. [Наявне виправлення 9d3919f](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/9d3919f40a473e35c3a52f97dfb82e84dc847401) створює label перед control factory. Незалежно прочитані frozen `b0a14fea4058672f2db1ae34dd012afae2da11de` і current `38d14c5d481c64aaa10f0046cc41093bd0fe82b0` містять один і той самий виправлений field blob `f3531199c85109ee8eef923da98ebeb7b2a6d95b`.

## Межі виконаного приймання

Перед/після перевірка виконана на current checkout: лише один field module тимчасово замінено точними старими bytes, після чого повністю відновлено. Старий module дав **4 FAIL**, current source із контрактами — **71 PASS**. Контрольовані wx widgets викликають справжній constructor і перевіряють десять полів, порядок siblings, локалізовані names і initial focus; це source regression, не Windows/NVDA execution.

[Оригінальний execution output](source-execution-output.jsonl), [розбір і точні hashes](failure-analysis.json), [індекс п’яти оригінальних artifact текстів](artifact-text-index.json) та самі тексти збережено без зміни вмісту. Повний оригінальний ZIP, усі 14 його файлів, raw JUnit/command/result і reproduction script залишаються у workspace evidence, зазначеному в індексі. Після executor outage їх не підмінено відтвореними “оригіналами”. Короткий current stdout відновлено і підтверджено його раніше виміряним SHA-256.

Фактичний [frozen b0 run 47045563244](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47045563244) станом на 07:40 UTC очікує Windows runner. Його результат відкритий; старий native FAIL збережено. Manual NVDA, фізичне прослуховування та Braille — **NOT_RUN**.
