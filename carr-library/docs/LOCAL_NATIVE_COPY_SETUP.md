# Підготовка окремої локальної копії «Резонансу» у Windows

Цей переданий комплект містить власний Python. Окремі Microsoft C++ компоненти
готуються на вашому комп'ютері перед першим встановленням. Потрібне інтернет-з'єднання
для двох зафіксованих файлів загальним розміром 1 342 993 байти.

1. Розпакуйте весь комплект у нову папку.
2. У Провіднику відкрийте `SetupLocalNative.cmd` клавішею Enter. Python на комп'ютері
   встановлювати окремо не потрібно. Попередньо запускати `Install.cmd` не потрібно.
3. Прочитайте шлях нової папки. Для підтвердження введіть `YES` і натисніть Enter.
   Інша відповідь скасовує дію до завантаження й створення файлів.
4. Після повідомлення «Підготовлено» відкрийте надрукований повний шлях до
   **нового** `Install.cmd`. Дочекайтеся успішного встановлення.
5. Запускайте `ResearchLibrary.cmd --ui-language uk` із нової папки.

Початковий комплект не змінюється. Підготовка створює незалежну нову папку,
зберігає оригінальні ліцензії й не встановлює програму автоматично. Папка з
локально отриманими Microsoft-компонентами призначена для вашого використання;
цей крок не надає дозволу на її подальше розповсюдження. FFmpeg готується окремо
через `SetupLocalAudio.cmd` після встановлення програми.

Якщо потрібні файли вже завантажено, можна вказати їх через `--package` і
`--zstandard-wheel`. Обидва файли перевіряються за точними контрольними сумами;
за наявності обох підготовка не звертається до мережі. Для іншої папки результату
додайте `--output "C:\Resonance-Local"`; вибрана папка ще не повинна існувати.

Для перевірки плану без змін запустіть із папки комплекту:

```console
runtime\python.exe -I -B -X utf8 tools\native-copy\setup_local_native_copy.py
```

## English

Extract the complete core package, then open `SetupLocalNative.cmd` **before**
the first `Install.cmd`. It uses the bundled Python; no system Python is needed.
Read the new destination path and type `YES` to prepare. The script downloads
only the pinned C++ archive and a temporary decompressor wheel, 1,342,993 bytes
in total. It checks every input and creates a new independent local bundle.

After **Prepared**, open the exact new `Install.cmd` path printed by the tool.
Then launch `ResearchLibrary.cmd --ui-language en` from that new folder. The
transferred core is unchanged, and no application is installed automatically.
Original component licenses remain present. The completed local folder is not
cleared for redistribution. Set up optional FFmpeg separately after installation
with `SetupLocalAudio.cmd`.

Use `--ui-language en` for English setup text, `--output` for a new destination,
or `--package` plus `--zstandard-wheel` for previously downloaded exact files.
With both local inputs, setup needs no network. Running the Python command above
without `--interactive` or `--download` only prints a plan and writes no files.

## Pinned temporary setup dependency

The temporary decompressor is zstandard 0.25.0, Windows x64 / CPython 3.11.
The exact wheel, published size and SHA-256 come from
https://pypi.org/pypi/zstandard/0.25.0/json and are recorded in
`tools/native-setup/setup-dependencies.json`. Its BSD-3-Clause license is retained
with the temporary dependency. It is not added to the application's dependency
lock or runtime. The dependency is loaded only inside the owned setup worker;
the worker exits before temporary files are removed.
