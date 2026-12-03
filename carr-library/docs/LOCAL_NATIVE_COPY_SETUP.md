# Встановлення «Резонансу» у Windows

Цей переданий комплект містить власний Python. Окремі Microsoft C++ компоненти
готуються на вашому комп'ютері перед першим встановленням. Потрібне інтернет-з'єднання
для двох зафіксованих файлів загальним розміром 1 342 993 байти.

1. Розпакуйте весь комплект у нову папку.
2. У Провіднику відкрийте `SetupLocalNative.cmd` клавішею Enter. Python на комп'ютері
   встановлювати окремо не потрібно. Попередньо запускати `Install.cmd` не потрібно.
3. Для підтвердження підготовки та встановлення введіть `YES` і натисніть Enter.
   Інша відповідь скасовує дію до завантаження й створення файлів.
4. Дочекайтеся повідомлення «Встановлення завершено». Програма сама запускає
   наявний офлайн-інсталятор і створює перевірений ярлик у меню «Пуск».
5. Натисніть клавішу Windows, введіть **Резонанс** і натисніть Enter.
   Початкова мова інтерфейсу — українська; наступні запуски зберігають ваш вибір.

Початковий комплект не змінюється. Підготовка створює незалежну нову папку,
зберігає оригінальні ліцензії та після вашого `YES` встановлює програму. Не потрібно
шукати папку у прихованому AppData або окремо відкривати `Install.cmd`. Папка з
локально отриманими Microsoft-компонентами призначена для вашого використання;
цей крок не надає дозволу на її подальше розповсюдження. FFmpeg готується окремо
через `SetupLocalAudio.cmd` після встановлення програми. Кнопки встановлення
українських голосів і аудіокомпонентів також доступні в «Аудіостудії»; власний
Python, pip або ручне складання моделей для цих дій не потрібні.

Якщо встановлення або створення ярлика не завершилось, повідомлення про успіх
не з'явиться. Початковий комплект, підготовлена папка та журнал встановлення
залишаються на місці; наявні ярлики не перезаписуються.

Якщо потрібні файли вже завантажено, можна вказати їх через `--package` і
`--zstandard-wheel`. Обидва файли перевіряються за точними контрольними сумами;
за наявності обох підготовка не звертається до мережі. Для іншої папки результату
додайте `--output "C:\Resonance-Local"`; вибрана папка ще не повинна існувати.

Для перевірки плану без змін запустіть із папки комплекту:

```console
runtime\python.exe -I -B -X utf8 tools\native-copy\setup_local_native_copy.py
```

## English

Extract the complete core package, then open `SetupLocalNative.cmd`.
It uses the bundled Python; no system Python is needed.
Type `YES` to authorize preparation and installation. The script downloads
only the pinned C++ archive and a temporary decompressor wheel, 1,342,993 bytes
in total. It checks every input and creates a new independent local bundle.

Your `YES` authorizes preparation, offline installation and a checked Start-menu
shortcut. Wait for **Installation complete**, press the Windows key, search for
**Resonance** and press Enter. No hidden AppData path or separate `Install.cmd`
step is required. The transferred core is unchanged. The first interface language
is Ukrainian; the app retains your saved language choice on later launches.
Original component licenses remain present. The completed local folder is not
cleared for redistribution. Set up optional FFmpeg separately after installation
with `SetupLocalAudio.cmd`.

Use `--ui-language en` for English setup text, `--output` for a new destination,
or `--package` plus `--zstandard-wheel` for previously downloaded exact files.
With both local inputs, setup needs no network. Running the Python command above
without `--interactive` or `--download` only prints a plan and writes no files.
The underlying Python helper and its `prepare()` API remain prepare-only by
default. Explicit `--install` completes installation and creates the shortcut;
the shipped CMD already selects it. Add `--launch` as well only when you want the
application to open immediately. Installer and shortcut failures return an error,
retain the prepared files and logs, and never overwrite an existing shortcut.

## Pinned temporary setup dependency

The temporary decompressor is zstandard 0.25.0, Windows x64 / CPython 3.11.
The exact wheel, published size and SHA-256 come from
https://pypi.org/pypi/zstandard/0.25.0/json and are recorded in
`tools/native-copy/setup-dependencies.json`. Its BSD-3-Clause license is retained
with the temporary dependency. It is not added to the application's dependency
lock or runtime. The dependency is loaded only inside the owned setup worker;
the worker exits before temporary files are removed.
