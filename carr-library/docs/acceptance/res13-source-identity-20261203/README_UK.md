# RES13: прив’язка NVDA-прогону до точного вихідного коду

Статус цього обсягу: **DONE**. Дев’ять stdlib-контрактів виконані на точному
`c454bdf46282911cbec92b048d3b95dc69b95b13`, дерево
`3b60db60af64ea0c1255e54200a9bc426204dbf1`: **9 PASS, 0 FAIL, 0 SKIP**, exit 0.

Це source-контракти на Linux / CPython 3.13.5. Вони не запускають Windows, NVDA,
SAPI чи фізичний пристрій і не є прийманням установленого фінального продукту.

## Що підтверджено

- Без нового аргументу обидва helper використовують незмінний `GITHUB_SHA`.
- Явний `--source-commit` відокремлює коміт програми від коміту приватного workflow.
- Короткі SHA, назви гілок, порожні, malformed та нестрокові значення відхиляються.
- Невідповідний checkout HEAD зупиняє підготовку до завантаження інструментів або
  створення її вихідної папки.
- Receipt іншого source або workflow не допускає запуску native-процесів.
- Чинний `verify_packaged_python` перевірений на фактичних staged Python-файлах:
  однакові файли приймаються; змінені, зайві, відсутні та source-shadowing —
  відхиляються. Mock Git HEAD не підмінює перевірку вмісту файлів.

Прогін виконав лише новий модуль із дев’ятьма методами. Попередні 202 reader-тести
не повторювалися та не додаються до цього числа. Виробничий source, pins,
workflow й native assertions цим документаційним checkpoint не змінені.

## Первинні докази

- [Повний stdout/stderr](source-identity-c454.txt):
  SHA-256 `c61a62a00edb8c3c0219a6554bc219a08475bb4431884bd74757ec92766b21a2`,
  1 863 байти.
- [Квитанція з командою, ревізіями та хешами source-файлів](source-identity-c454.json):
  SHA-256 `de3bb84dd9f5a0ad57cbac342db3e2bd0f97f3787be7b198a19fe01a6859246f`.
- [Перевірений код](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/c454bdf46282911cbec92b048d3b95dc69b95b13).

Команда з `carr-library/`:

```text
python -I -B -X utf8 -m unittest discover -s tests/ui -p test_res13_nvda_source_identity.py -v
```

Фактичний Windows/NVDA first-run, його generated speech, ручне приймання NVDA,
фізичне слухання й акустична якість залишаються `NOT_RUN` у цьому доказі.
Повний native gate потребує власного результату на зафіксованому фінальному source.
