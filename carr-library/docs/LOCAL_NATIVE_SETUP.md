# Встановлення «Резонансу» у Windows

1. Розпакуйте весь переданий комплект у нову папку. Якщо є окремий архів
   оригінальних джерел OCR, розпакуйте його в ту саму папку.
2. У Провіднику виберіть `Install.cmd` і натисніть Enter. Окремий Python
   установлювати не потрібно.
3. Прочитайте шлях нової локальної папки. Введіть точне `YES` і натисніть
   Enter, щоб підготувати компоненти Windows. Будуть отримані лише два
   зафіксовані файли загальним розміром 1 342 993 байти.
4. Дочекайтеся встановлення. Інсталятор сам перевірить повний комплект, створить
   незалежну локальну папку, встановить програму без мережі й перевірить
   фактичне завантаження її нативних бібліотек. Початковий комплект не зміниться.
5. Після встановлення з'явиться окремий план для аудіокомпонента FFmpeg.
   Точне `YES` дозволяє його отримати, перевірити й зберегти для наступних
   операцій читалки, книжкового озвучення й Аудіостудії. Збережіть усю створену
   аудіопапку. Цей крок потребує інтернету, якщо точний архів не надано локально.
   Інша відповідь пропускає необов'язковий компонент; стандартне читання через
   Windows SAPI залишається доступним.
6. Відкриється програма українською. Надрукований шлях локальної папки потрібен
   для наступних запусків: у ній відкривайте `ResearchLibrary.cmd` або,
   якщо включено, `ResearchLibrary.exe`. `CheckInstallation.cmd` перевіряє
   встановлення. Вікно інсталятора залишається відкритим до закриття програми.

Командний рядок і зміни PATH для цього маршруту не потрібні.
Збережений аудіокомпонент можна перевірити, замінити або забути у
«Інструменти → Профілі локальних рушіїв → Локальний аудіокомпонент».
Забути означає прибрати вибір; файли компонента не видаляються.
Пошкоджений чи переміщений компонент дає виправну помилку без тихого підбору
іншого FFmpeg. Якщо відмовитися від додаткового налаштування, базова програма
відкриється із повідомленням про потребу переглянути старий вибір. Голос і підтримувану ним мову вибирають окремо в читалці;
український SAPI-голос не входить до комплекту.

Відмова на першому підтвердженні завершує роботу без завантажень і запису.
Якщо встановлення перервалося, залиште початковий комплект і підготовлену папку:
інсталятор не видаляє чужу або частково створену `.venv` та не оголошує її
готовою. Для повтору запустіть `Install.cmd` із початкового комплекту: буде
обрано нову папку. Повідомлення про помилку додаткового аудіокроку не означає,
що встановлену програму видалено; його можна повторити через
`SetupLocalAudio.cmd` у новій локальній папці.

Microsoft C++ компоненти й FFmpeg отримуються на вашому комп'ютері лише для
локального використання. Їхні оригінальні ліцензії зберігаються. Цей крок не
надає дозволу на подальше розповсюдження підготовленої папки.

## Підготовка без встановлення й локальні входи

`SetupLocalNative.cmd` є додатковим входом до того самого повного маршруту.
Безпечний перегляд плану, без мережі та змін:

```console
runtime\python.exe -I -B -X utf8 tools\native-setup\setup_local_native.py
```

Прямий helper із `--interactive` готує лише нову папку.
`--install` додає offline-встановлення, `--setup-audio` — окреме чинне
підтвердження аудіокомпонента, `--launch` — відкриття програми після успіху.
`--download` є явним дозволом лише на підготовку компонентів Windows;
він не підтверджує за користувача аудіокомпонент.

Для вже завантажених точних файлів є `--package` і `--zstandard-wheel`;
за наявності обох підготовка Windows не звертається до мережі.
`--audio-archive` передає точний FULL-архів у незмінний інтерактивний
аудіопідготовлювач. `--output` вибирає нову локальну папку програми,
`--audio-output` — окрему нову папку аудіокомпонента.
Жодну наявну папку не перезаписують.

## English

Extract the complete transferred core and open `Install.cmd`. The bundled
Python is used. Type the exact `YES` after reviewing the new destination.
The two pinned Windows setup inputs total 1,342,993 bytes. The original core
stays unchanged; a fresh local copy is prepared and installed offline.
The installer loads actual native extensions before declaring completion.

A separate existing audio prompt offers FFmpeg. Confirming it prepares and
saves the verified runtime for the reader, book audio and Audio Studio.
Declining preserves basic Windows SAPI reading. No command-line environment
configuration is needed. The installed desktop opens after the selected steps
succeed. Retain the printed installed folder for subsequent launcher use.
The installer console remains until the desktop closes.

Use `--ui-language en` for English preparation and the English desktop.
Preparation alone remains available by calling the Python helper directly
with `--interactive`, without `--install`. A read-only plan is the default.
Neither native Windows components nor the separate audio payload are added
to a transferable application archive.

## Pinned temporary setup dependency

The temporary decompressor is zstandard 0.25.0, Windows x64 / CPython 3.11.
The exact wheel, published size and SHA-256 come from
https://pypi.org/pypi/zstandard/0.25.0/json and are recorded in
`tools/native-setup/setup-dependencies.json`. Its BSD-3-Clause license is retained
with the temporary dependency. It is not added to the application's runtime.
The decompressor runs only in the owned preparation worker. That family
settles before temporary files are removed. Offline installation uses its own
owned family. Only after both stages settle does the explicit installed
foreground process receive the user's console; its exit status is returned
to the original installer without an early success result.
