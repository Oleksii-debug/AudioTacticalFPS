# b0a14fea: підтверджене source-приймання та складання

**DONE у цьому обсязі:** виконано всі 37 модулів двох узгоджених source-груп,
зібрано application wheel і Windows-комплект штатними будівниками, створено
архіви передачі та незалежно перевірено їхню повноту й байти.

Точний код продукту —
[`b0a14fea4058672f2db1ae34dd012afae2da11de`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/b0a14fea4058672f2db1ae34dd012afae2da11de),
Git tree `fbce7213a65d99369779f4a046e2edcf5efa78fd`.
Документаційний коміт цього пакета не змінює код перевіреного продукту.

Фінальна встановлена Windows-версія, native CMD/UI, NVDA та виконання моделей
на цьому зібраному артефакті мають окремі незавершені gates. Цей запис зберігає
їхній відкритий статус і не змінює історичних FAIL або меж раніших PASS.

## Виконане source-приймання

| Група | Повні модулі | PASS | FAIL / SKIP | Час процесу |
|---|---:|---:|---:|---:|
| Offline | 34 | 1 041 | 0 / 0 | 119,880 с |
| Numeric loopback | 3 | 97 | 0 / 0 | 30,912 с |
| Разом у цьому запуску | 37 | 1 138 | 0 / 0 | Дві окремі групи |

Виконано точні повні offline/loopback selections із committed
`.github/workflows/resonance-composed-source.yml`. На спільному Linux executor
паралельність зменшено до `--jobs 1`; модулі й обов'язкові перевірки не вилучалися.
Інтерпретатор — Python 3.12.16, CPU affinity — два ядра, обмеження адресного
простору кожного процесу — 2 GiB. Це source-середовище, не Windows-профіль
встановленого продукту.

Первинні докази збережено побайтно:

- [Команда offline](source/offline-command.json) і [повний журнал](source/offline.log).
- [Команда loopback](source/loopback-command.json) і [повний журнал](source/loopback.log).
- [Початкові параметри](source/inputs.json), [результат процесів](source/result.json)
  та [приймання з усіма 37 рядками](source/acceptance.json).
- [Незалежне зіставлення журналів із committed selections](archive-review/source-acceptance-review.json).

Незалежний аудит звірив усі 37 strict PASS rows, collected counts і 1 138
індивідуальних `PASSED` записів. Канонічний strict runner перевірив кожен
початковий JUnit XML і видалив тимчасові XML після перевірки. У цьому пакеті
залишилися оригінальні журнали та команди; вилучений XML не відтворювався.
Попередні окремі 64 UI PASS й інші історичні прогони не додаються до 1 138.

## Встановлений Linux entrypoint — окремий виконаний обсяг

Той самий wheel встановлено з `--no-index --no-deps --no-compile` у нове venv.
Обидві команди запущено з `-I -B` поза checkout: штатний `--self-test` успішно
виконав **9 функціональних перевірок**, а `--help` завершився з exit code 0.
Self-test перевіряє import, scoped search, exact quotation, workspace isolation,
saved research, reopen, academic reading list, bibliography export і backup/restore.

[Приймання](installed-linux/acceptance.json),
[остаточна перевірка](installed-linux/verification.json),
[первинний self-test output](installed-linux/self-test.stdout) та всі команди,
stdout/stderr і origin receipts збережено в `installed-linux/`.
Усі **10 declared base dependency versions** збігаються; wheel залишився
незмінним. Усі 157 завантажених first-party modules self-test і 7 modules help
походять із нового site-packages та відповідають wheel. Це кількості модулів,
а не додаткових тестів. Тимчасові дані й середовища прибрано після перевірки.

Обсяг — Linux/Python 3.12.16 із наявними Linux dependency installations.
Встановлений Windows CPython 3.11.18 lock, native GUI, NVDA й моделі цим запуском
не перевірялися. Дев'ять self-checks не додаються до числа 1 138 source cases.

## Складання точного коду

Усі три штатні кроки завершилися з exit code 0:

| Крок | Результат | Час |
|---|---|---:|
| Application wheel через `pip wheel --no-index --no-deps --no-build-isolation` | PASS | 1,817 с |
| `packaging/build_windows_bundle.py` з чинними lock/SBOM та перевіреними входами | PASS | 6,326 с |
| `packaging/create_delivery.py` з чинними transfer-перевірками | PASS | 30,231 с |

Повні аргументи та результати є в [assembly.json](assembly/assembly.json),
первинний вивід — в [assembly.log](assembly/assembly.log).
Код залишився чистим після виконання.

[Source-wheel proof](assembly/source-wheel-proof.json) прив'язує wheel до цього
самого commit/tree: 535 payload-файлів і 464 required runtime-файли, SHA-256
`7b12d6190d8529f38acc41254a9878a86d04d90e8966cd214bb631be8880889e`.
Нативний launcher повторно використано після перевірки його прив'язки до
поточного вихідного коду; нового компілювання цим запуском не заявлено.
SHA-256 launcher:
`adeb3c5a2ab42f997da1c6e4285ce4e0104f9339eca6eae5b52842d32c06c950`.

Профіль складання використовує чинні semantic lock/SBOM, pinned Python,
OCR із corresponding source, MiniLM і sealed first-party setup helpers.
Оригінальні delivery та licensing guards залишилися обов'язковими.

## Незалежний аудит архівів

[Первинний archive audit](archive-review/archive-audit.json) підтверджує:

- усі **4 359 sealed payload-файлів** відповідають manifest за розміром і SHA-256;
- у bundle немає додаткових файлів;
- **4 360 ZIP entries** у двох архівах утворюють точне об'єднання без перетинів;
- перевірено ZIP headers, compressed frames, CRC та SHA-256, а входи залишалися
  незмінними протягом читання.

| Артефакт | Bytes | ZIP entries | SHA-256 |
|---|---:|---:|---|
| `Universal-Research-Library-Application-b0a14fea4058.zip` | 364 663 862 | 4 359 | `29f21fa69b7aa6c500ac625eb5d9725a26340668114d440acad5a128471cb3bb` |
| `Universal-Research-Library-Sources-b0a14fea4058.zip` | 311 594 934 | 1 | `65ae1363e5f264887121f64ac7d64e659a720fd96678c5a6bd9fc89e857ce243` |

Application ZIP включає Windows manifest; corresponding-source archive
зберігається в окремому Sources ZIP. Тому кількість ZIP entries на один більша
за кількість sealed payload-файлів. Повний первинний
[entry inventory](archive-review/delivery-entry-inventory.json) і
[код незалежного аудиту](archive-review/audit_delivery.py) збережено разом.
Цей публічний checkpoint містить текстові докази; самі delivery binaries
зберігаються окремо.

## Огляд композиції й походження

[Незалежний огляд b0](source-review/independent-review.json) зберігає повний
union і file identities, source readback, Qwen readiness delta, точні Calibre
module pins та межі доказів. Його
[manifest](source-review/manifest.json) і попередні
[огляди 522](source-review/review-522.json) та [28](source-review/review-28.json)
наведено в оригінальному вигляді. Статуси на момент кожного огляду не переписано;
пізніше фактичне source-приймання й складання мають окремі receipts вище.

[Глибокий source-binding audit](archive-review/source-binding-review.json) —
**PASS**: усі 535 wheel payload-файлів і 464 required runtime-файли відповідають
точним b0 Git blobs, RECORD та entrypoints; звірено 43 source/doc copies,
включно з 25 helper/support files і всіма вісьмома CMD у CRLF без BOM.
Перевірено п'ять launcher source hashes, фактичний PE та embedded manifest,
дев'ять точних файлів/revision MiniLM, 205 OCR runtime-файлів і 37 TAR entries
corresponding source для 32 source packages. Це статична прив'язка артефакту,
не виконання Windows або моделі. [Незалежний підсумковий індекс](archive-review/independent-acceptance.json)
зберігає точні хеші первинних audit receipts.

## Стан окремих remote gates

Під час цього checkpoint remote first-party workflow runs
[47045560927](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47045560927)
і [47045559407](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47045559407)
мали FAIL до виконання jobs; причину розбирають окремо. Інші b0 Windows/NVDA/model
runs залишаються pending. Успішне локальне складання та source-прогони вище
не змінюють ці remote результати й не означають «усі CI пройдено».

## Межа DONE

Завершені тут source-приймання, Linux installed entrypoint, складання та перевірка архівів — `DONE`.
Для цього самого готового комплекту залишаються окремо pending: Windows
install/start/repair/uninstall і managed migration/rollback, installed native
menu/CMD, NVDA, виконання та оцінка якості моделей, фізичне аудіо й слухове
приймання. Source-кейси з synthetic fixtures не переносяться до цих категорій.

[Manifest цього checkpoint](manifest.json) перелічує всі оригінальні текстові
файли з їхніми розмірами та SHA-256. Production-код, workflows, locks,
поведінка установки й приватні upload records цим документаційним пакетом
не змінюються.
