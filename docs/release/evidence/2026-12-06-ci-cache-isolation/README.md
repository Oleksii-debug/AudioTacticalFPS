# Ізоляція кешу pytest: перевірена зміна інструмента CI

## Результат

[Нативний запуск 47639963836, attempt 1](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47639963836/job/146051855587) завершився **SUCCESS 6 грудня 2026 о 10:45:26 UTC**.

| Об’єкт | Точна ідентичність |
|---|---|
| Перевірене джерело R | `ad59e2c2c32915a94283e66bb62a931338705650`, єдиний батько C12 |
| Дерево R | `eaa1b6fb6ee8072cffe00fecc8a0ce976e82b75f` |
| Контроль виконання | `cc3e986e4138a188014eba85520bb2d57c56941f`, єдиний батько R |
| Обсяг | Три повні модулі: 8 + 178 + 70 = **256 випадків** |
| Додатковий облік | **95 успішних subtests**, окремо від 256 батьківських випадків |

Виправлення додає один рядок у `carr-library/scripts/ci_check.py`:

```python
                '-o', f'cache_dir={Path(tmp) / "pytest-cache"}',
```

Кожен процес pytest отримує власний кеш усередині вже належного йому каталогу звітів, поруч із basetemp. Кеш залишається увімкненим. Паралельне збирання тестів більше не проходить через тимчасовий каталог кешу іншого процесу.

## Причина та незмінений обсяг

[Оригінальний CARR 47629973220/a1](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47629973220/job/146020023974) залишається **FAILURE**. Існуючий `test_disjoint_directory_and_file_still_run` отримав Windows FileNotFoundError для зниклого `pytest-cache-files-*`. Строгий driver правильно відмовив через failed collection і неповний JUnit. Модуль мав 69 PASS / 1 FAIL та 95 окремих subtests. Це не timeout. [Повний первинний запис причини](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7455806947) зберігає точні оригінали.

Новий файл має 26 085 байтів, blob `cb5aa0a7a3fd0a1e0c7be4436479db0c827d5cea` і SHA256 `f47d263b088562e444994df697eb7a1e4ba1287df9672dea5b9864e235a01821`. Видалення єдиного доданого рядка, рівно 65 байтів, відновлює весь попередній файл 31dc0af9 розміром 26 020 байтів. Решта 6 139 файлів, усі тести, assertions, селектори, політики мережі, ownership/cleanup та строки незмінні.

Повторно використано попередній native256 controller. У 23 змінах оновлено лише BINDING; усі 31 актуальні input pins звірено. Повний inverse відновлює старий workflow розміром 88 581 байт. Виконувані prefix/suffix і весь блок 256 очікуваних ID незмінні.

## Фактичне Windows-виконання

Незмінний controller друкує `NATIVE_FINAL_FIXTURES_WHOLE_MODULES_PASS: 256` лише після перевірки:

- усіх 256 буквальних ID: planning — 8, receipt provenance — 178, ci_check — 70;
- окремого успішного підсумку 95 subtests;
- трьох справжніх ізольованих процесів CPython 3.11 у Windows із cp1252, -I/-B та збереженим PYTHONUTF8;
- строгих умов JUnit, lifecycle phases, return code і незмінності 31 входу до та після виконання.

Справжній marker у збереженому оригіналі має timestamp **10:45:21.4275645Z**. Qualification step 5 тривав 10:44:15–10:45:21. Ці 66 секунд wall time не видаються за неперечитану внутрішню тривалість wrapper. Перші шість основних кроків і три кроки завершення мають SUCCESS.

## Оригінали та межі приймання

`github-job-146051855587-original.log` містить точні **145 584 байти UTF-8**, SHA256 `754f151d99ae50257b9ceedadc9582ce36b345f9bb42122c49c685e514773f6e`. BOM, 1 169 CRLF і два окремі LF збережено; replacement characters — 0. Це повний декодований joblog із первинного інструмента, без нормалізації.

Артефакт **15983468262** має 48 047 байтів та API SHA256 `ac03efe606b725f157cf7960b03bc163f44f059ac57bcf0dc682f5413c032489`. Оригінальний upload log повідомляє 16 файлів. Артефакт захоплено один раз; materialization — 0 через недоступний локальний host.

Докладні 256 outcome rows, native-original.log і child/delegation receipts містяться всередині цього незміненого артефакту. Їхнє незалежне читання, спостережений ZIP digest та CRC/member review залишаються **WAIT_HOST**. Фактичний успіх виконання підтверджено оригінальним marker і перевіреним controller. Незалежного читання внутрішніх квитанцій тут не заявлено.

Три JSON-файли поруч містять повний binding inverse/source review, незмінний незалежний static review та фактичний receiving review. Приватних file_uri, signed URLs, моделей або матеріалів 14ff/40ce у цьому пакеті немає.

## Відношення до Windows-поставки

Це **окрема перевірена CI maintenance, яка ще не включена до випуску**. Релізне джерело залишається C12 `c12c71fd09681c7bbd650a7ba74a44b254a734e5`, owner — `8d01ab3db8bfbec253ab4d293ee15433567a4798`. Цей test driver не є встановленим runtime payload.

[Єдиний діагностований CARR retry](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7455900754) є attempt 2 на незміненому C12. Його результат має власний облік. Native256 R не ремонтує C12 заднім числом і не переноситься до owner, його wheel, NVDA або користувацького ZIP.

[Приймання цього пакета](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7456062441) зберігає фактичні ідентичності й межі висновку.
