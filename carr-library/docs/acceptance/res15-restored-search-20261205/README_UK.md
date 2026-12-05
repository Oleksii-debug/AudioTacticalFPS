# Відновлення великої змішаної бібліотеки — 5 грудня 2026

**DONE: наскрізний source-сценарій на Windows і Linux.** Production source
5e7d57179bb034206fc2fef14c4e3b676940ac79, runtime tree
aa247375aecd924b05d2cb8ca38501012ba710f1; успішний CI control
dffcc8428a9ca0f04776151e1556f967b0ee1d46. Це приймання даних і пошуку саме
зафіксованої версії. Встановлений застосунок, NVDA, поточний final HEAD,
модельна якість та наступні зміни пошуку мають окреме приймання.

## Фактичний Windows/Linux CI

[Run 47567114808](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47567114808)
завершився SUCCESS на обох платформах. [PR №2440](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2440)
інтегровано як `f828972171c8336246b5d853783e479db0b9694b`; proof-гілка після
цього результату не змінена. Це окремі фактичні виконання, які не успадковують
початковий локальний PASS.

| Платформа | Job | Строгий результат JUnit | Незмінні файли | Artifact |
| --- | --- | --- | --- | --- |
| Ubuntu 24.04 / CPython 3.11.18 | 145821281499 | 1 PASS, 0 FAIL/ERROR/SKIP; 40.647 s | 2309 | 15953073029; 115586 B |
| Windows Server 2022 / CPython 3.11.9 | 145821281664 | 1 PASS, 0 FAIL/ERROR/SKIP; 137.798 s | 2309 | 15953600004; 115709 B |

На кожній ОС виконано 524 реальні імпорти, 27 ізольованих документних workers,
497 inline TXT; усі три великі обходи повернули 520 результатів на 18 сторінках.
Оригінальні live-корені фізично видалені до restore. Backup bytes, усі
edition/revision, три незмінні цитати, три query results та чотири результати
незалежного scope перевірені після відновлення. TXT quotations лишилися
перевіреними, PDF/DOCX/EPUB — явно неперевіреними для точного копіювання.

Збережені повні архіви GitHub, без повторного пакування чи зміни байтів:

- Linux: [artifact.zip](ci-47567114808/linux/artifact.zip),
  [повний job.log](ci-47567114808/linux/job.log),
  [ci-acceptance.json](ci-47567114808/linux/ci-acceptance.json).
  ZIP SHA-256: `76d1e71fe7260cfec08a4fb285edcb6688cbb9250d2c33a61e421c90b30389ba`.
- Windows: [artifact.zip](ci-47567114808/windows/artifact.zip),
  [повний job.log](ci-47567114808/windows/job.log),
  [ci-acceptance.json](ci-47567114808/windows/ci-acceptance.json).
  ZIP SHA-256: `e540c99aa3ab16bef8b34857b9b73d8ba73908a9804aba7f424d80a637309065`.

Кожен ZIP містить 13 оригінальних файлів: 7 фаз, command.json,
qualification.log, JUnit, strict-result, source-before та source-after.
Квитанції ci-acceptance містять SHA-256 кожного файла; усі 26 файлів, ZIP
і повні job logs звірені. Source-before зберігає залежності, Python/platform,
точні source/control/tree та 2309 початкових хешів; source-after підтверджує
їх незмінність. Розпаковані інвентарі не дублюються в репозиторії.

Windows qualification.log містить діагностичний stack dump на 120-й секунді:
`faulthandler_timeout=120` виводить стан довгого тесту. Виконання продовжилося
й завершилося PASS за 137.798 s; процесний timeout 900 s не досягнуто.
Цей первинний запис збережено. Windows workflow працював з `PYTHONUTF8=1`;
окрема native-CP1252 перевірка належить іншому evidence scope.

Probe SHA-256: `1f8fe530bb8b5e9ee51fa21c0afd3c5a0b104316b0575b2ea6a978f204befa0e`.
Workflow SHA-256: `ed009220cf2dd64d15f18cc0cf17102266a7d98bf6013e7ab38164ff0cb7a5aa`.
Наявний legacy guard понад 500 видань прийнятий саме на source `5e7d571`;
цей історичний результат не переноситься на майбутню семантику search.

## Початковий локальний Linux-прогін

Фактично пройдено 524 імпорти 520 унікальних синтетичних оригіналів:
496 TXT і по 8 PDF, DOCX та EPUB у головній бібліотеці, ще чотири джерела в
іншій незалежній бібліотеці. 27 документних імпортів виконали справжні
ізольовані workers; 497 TXT пройшли штатний inline-імпорт. Немає підміни
каталогу готовими SQL-рядками, mock-рушієм чи виключення складних результатів.

Перевірено всі 520 результатів пагінованого пошуку, точні edition/revision,
збережені байти й цитати. TXT мають перевірений статус; PDF/DOCX/EPUB лишаються
неперевіреними для копіювання цитат. Штатне обмеження legacy search на 500
видань збережено. Для всього корпусу використовується звичайний search_page.

Після checked backup фізично видалено тільки створені тестом живу бібліотеку
й матеріали. Відновлення в новий Unicode-каталог зберегло всі джерела, три
незмінні цитати з окремими нотатками та три результати збереженого пошукового
запиту. У новій бібліотеці повторно звірено всі 520 результатів для колекції
і всієї бібліотеки, чотири результати незалежного scope, SQLite integrity та
foreign keys. Байти резервної копії не змінилися.

- Строгий результат pytest: 1 PASS, 0 FAIL/SKIP, 40.83 секунди.
- Кожен повний великий пошук: 18 сторінок.
- Backup: 520 assets, 3631791 bytes.
- Manifest SHA-256:
  71bb658bf3ceb1fa1426b43729ab3061bb8a1022e466261cd472387ee445588c.
- Точні команди, Python, залежності, SHA тесту й журналу:
  local-acceptance.json.
- Первинний успішний журнал: local-qualification.log.
- Сім окремих фаз з фактичними метриками: решта JSON у цьому каталозі.

Попередні спроби не приховані: fixture-argument-failure.log містить помилку
нового тесту з неіснуючим аргументом second_text; її виправлено. Файл
workspace-enospc.log містить справжню відмову запису через заповнений диск
хоста. Наступна tmpfs-спроба була втрачена після reset хоста на 496 TXT.
Цим незавершеним спробам PASS не приписується.

Виконаний локальний тест збережено як scripts/qualify_large_restored_search.py.
Відмінність CI-копії — лише узагальнений опис ОС у межах доказу.
Точний запит до трьох нотаток: Independent, field=note.
Окремий workflow res15-large-restored-search.yml перевіряє Windows і Linux,
записує ідентичність base source та control commit, звіряє незмінність
production/test/bootstrap дерев, не встановлює застосунок і вимагає рівно
один успішний JUnit-сценарій без пропусків. Його результат має власні receipts;
локальний PASS не переноситься автоматично.

## Первинний CI і виправлення підготовки каталогу

Run 47566624921, Windows job 145819735336, control 0f9b057: setup/dependencies
пройшли, але pytest tmp_path отримав FileNotFoundError WinError 3, бо workflow
не створив батьківські каталоги вкладеного --basetemp. Фактичний результат:
0 PASS, 0 FAIL, 1 ERROR, 0 SKIP за 1.09 s; тіло сценарію NOT_RUN.
Повний original log і точний діагноз збережено у windows-initial-job.log та
windows-initial-failure.json. Виправлення додає лише mkdir для приватного
run-specific parent перед pytest. Probe, production source, усі assertions та
ліміти незмінні. Новий Windows/Linux результат має окремий run і не успадковує
локальний PASS.

Той самий run на Linux, job `145819735674`, також отримав `FileNotFoundError`
через відсутній parent: 0 PASS, 0 FAIL, 1 ERROR, 0 SKIP за 0.97 s; тіло
сценарію NOT_RUN. Оригінали збережено у [linux-initial-job.log](linux-initial-job.log)
і [linux-initial-failure.json](linux-initial-failure.json). Виправлений run
`47567114808` має власні фактичні PASS, наведені вище; setup ERROR не змінено.

## Окремий новіший Linux source-сценарій PR №2455

Для exact source `a5816c56cf012d0e4b5a6192670cfca141e52a55` окремий похідний
probe пройшов **1 PASS, 0 FAIL/ERROR/SKIP за 41.858 s** на Linux: повний
дослівний пошук після restore перевірив перші 100 результатів і видання на
позиції 520 у восьми mode/scope випадках. Усі початкові import/pagination/
backup/delete/restore assertions збережені; 2626 input-файлів незмінні.
[Окремий архів і походження probe](complete-search-2455/README_UK.md) містять
повні первинні докази. **Windows, installed/NVDA та current-final — NOT_RUN
для цього прогону.** Він має власне джерело й не змінює нативний результат
`5e7d571` / `dffcc842` або його історичний legacy guard.

## Окреме приймання зведеного source d01 на Linux

Exact source `d01f84eacbb83eee3b8f81373c1aa343b4a7e4b9` пройшов той самий
520-source/524-import backup/delete/restore і complete literal сценарій:
**1 PASS, 0 FAIL/ERROR/SKIP**, JUnit **42.038 s**, driver **42.348870658 s**,
**2743 незмінні input-файли**. Відносно прийнятого probe `a581` змінено
тільки `SOURCE_SHA`, усі 55 assertions збережені.
[Окремий ZIP, result і derivation](complete-search-final-d01/README_UK.md)
фіксують composition application `931b16465854df8f1444d3f968d1f01572e4b281`
і literal `947bf6cd8e83e418a49aef511506a1f4d911e860`.
**Windows, installed/NVDA, наступні ревізії та поточний Windows-кандидат
мають окреме приймання.** Цей Linux source-результат не змінює ідентичності
чи підрахунки нативного `5e7`/`dff` і donor `a581` доказів.
