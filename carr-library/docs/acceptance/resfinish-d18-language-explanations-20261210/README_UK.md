# DONE — українські пояснення у вікні мовних можливостей

Вузький статус: **DONE_SOURCE_TWO_OS**. У звичайному українському вікні перекладено контрольовані пояснення можливостей, декларацій, мовних стандартів і результатів перевірок. Первинні діагностичні повідомлення користувача, рушій, локаль, runtime identity, source commit, proof hash та канонічні вихідні рядки збережено без змін. Жодній мові не присвоєно нової кваліфікації.

## Точне джерело та перевірка

- База: `0a27535ed3462455407383178e911982316f3bf9`.
- Перевірений source commit: `3e9e2a75dcad6cbf176f73ef7e9fcdacaa4e8f34`.
- [PR #3847](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3847).
- [Первинний run 48499766575](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48499766575), Windows job `148990874539`, Linux job `148990874986`: обидва SUCCESS.
- Кожна ОС відтворила рівно **3 очікувані FAIL** на двох точних вихідних blobs, без помилок підготовки або пропусків; після відновлення candidate source усі три повні модулі пройшли strict runner: **32 + 11 + 20 = 63 PASS, 0 FAIL, 0 SKIP на ОС**.
- Нові перевірки охоплюють пояснення всіх 135 канонічних записів, обидва результати звіту, первинні повідомлення з фігурними дужками, незмінність evidence/matrix та нуль автоматично кваліфікованих мов.
- Незалежний source-review root-агента прийняв точний patch: зміна лише presentation, первинні докази й qualification status не змінено.
- Після кваліфікації вилучено тільки тимчасовий branch-specific workflow та додано ці первинні докази. Три перевірені source/test postimages збережено точно; це не новий запуск тестів.

## Точні postimages

| Шлях | Git blob |
|---|---|
| src/carr_library/ui/language_matrix.py | `14719b1f26c0f24463c3050646634153e6243b24` |
| src/carr_library/ui/language_matrix_labels.py | `57f5652232c6d3229e0f8171a5ba7c50611ed2e4` |
| tests/language_qualification/test_ui.py | `db8206b49668293f03c729aa2b9b1637bcaa3a43` |

## Первинні докази

[Індекс перевірених архівів](verified-artifacts.json) містить exact source, SHA-256 усіх шести прив’язаних source/test files та обидва архіви:

- Windows artifact `16380476956`: 7135 bytes, SHA-256 `cdf696339ce04ee0722e40d10afaadbf3ee75c56b20d549a3f660c2dca7e04cd`.
- Linux artifact `16380386157`: 7034 bytes, SHA-256 `7d18397b07b63af58ffe0bd1b81611953d79587ecaa1035edf081cbbe0ef9c74`.

Обидва ZIP незалежно завантажено: size, SHA-256 та CRC всіх п’яти файлів перевірено. У підкаталогах [Windows](windows-2022/) і [Linux](ubuntu-24.04/) збережено первинні logs, source manifests, dependency inventories та baseline XML. Текстові файли збережено з початковими UTF-8 bytes і перенесеннями рядків.

Це source-перевірка відображення. Нової модельної інференції, мовної або слухової якості, фізичної Windows/NVDA-перевірки, фінального пакування або повного приймання D18/плану1 вона не засвідчує.
