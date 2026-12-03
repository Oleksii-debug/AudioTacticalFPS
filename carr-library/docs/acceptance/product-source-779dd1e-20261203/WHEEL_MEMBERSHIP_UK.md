# Включення Unicode shortcut модуля до production wheel — DONE

На точному source `779dd1e173b85217dc0c5cfdde3b21d7e669dce1` / tree `73119deb3518d723656a68152cce36cd55f5a2f9` виконано offline-побудову штатним wheel builder із вже встановленими build-залежностями. Використано `--no-index --no-deps --no-build-isolation`; вхід скопійовано з точних відстежуваних Git-файлів у новий тимчасовий каталог. Початковий checkout залишився без змін.

`source_wheel.verify_application_wheel` прийняв усе колесо: 523 payload-файли та 452 обов'язкові runtime-файли. Новий модуль `carr_library/windows_shortcuts.py` наявний у колесі, побайтово збігається з source та має рівно один правильний запис RECORD: 8 178 байтів, SHA256 `dc81e3976469d2946ad724dea4ce00e28aea97e9545b50fa3d960ced08e15c74`.

SHA256 побудованого колеса: `e8558c33e0a8c69b8f00a563bc258778c4c7e40f0c23a3ddcf4793a4e66370b5`.

[Метадані й результат verifier](wheel-membership.json) · [повний build log](wheel-build.log).

Ця перевірка доводить включення необхідного модуля до application wheel. Вона не є запуском COM у Windows, повним installed-прийманням чи кваліфікованим ZIP для кінцевого користувача. Додаткового CI, завантажень залежностей і нових тестів не створено.
