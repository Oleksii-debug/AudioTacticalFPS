"""Presentation only: local engine identities and wire values stay unchanged."""
from .studio_dialog_language import dialog_translator

_UK = {
    "The installed SAPI 4 provider failed. Recheck the selected voice and runtime.": "Встановлений рушій SAPI 4 не виконав операцію. Перевірте вибраний голос і його середовище.",
    "SAPI 4 requires the fixed 32-bit Windows host.": "Для SAPI 4 потрібен штатний 32-бітний виконавець Windows.",
    "SAPI 4 compatibility requires Windows and its 32-bit PowerShell host.": "Для сумісності із SAPI 4 потрібна Windows зі штатним 32-бітним PowerShell.",
    "No installed SAPI 4 Unicode voices were found.": "Установлених Unicode-голосів SAPI 4 не знайдено.",
    "The selected voice folder contains no loaded engine module.": "Вибрана папка не містить завантаженого модуля голосового рушія. Виберіть папку встановлення самого голосу.",
    "The selected 32-bit COM registration is missing.": "Відсутня потрібна 32-бітна реєстрація COM. Перевірте встановлення голосу й середовища SAPI 4.",
    "SAPI 4 synthesis timed out.": "Час очікування синтезу SAPI 4 вичерпано.",
    "SAPI 4 aborted its text buffer.": "Рушій SAPI 4 перервав обробку тексту.",
    "The selected voice identity changed.": "Ідентичність вибраного голосу змінилася. Повторіть локальну перевірку.",
    "A SAPI 4 COM registration changed.": "Реєстрація COM для SAPI 4 змінилася. Повторіть локальну перевірку.",
    "A loaded module is outside the locally verified runtime.": "Завантажений модуль не входить до перевіреного середовища. Повторіть локальну перевірку після оновлення рушія.",
    "The selected SAPI 4 voice produced only digital silence.": "Вибраний голос SAPI 4 створив лише цифрову тишу. Перевірте встановлення голосу та введений текст.",
    "The license changed after review; read and accept its current bytes again.": "Ліцензія змінилася після перегляду. Прочитайте й підтвердьте її поточний текст.",
    "The selected SAPI 4 voice does not advertise this language.": "Вибраний голос SAPI 4 не підтримує зазначену мову.",
    "This SAPI 4 voice does not support the requested rate.": "Цей голос SAPI 4 не підтримує зміну швидкості.",
    "This SAPI 4 voice does not support the requested pitch.": "Цей голос SAPI 4 не підтримує зміну висоти.",
    "This SAPI 4 voice does not support the requested volume.": "Цей голос SAPI 4 не підтримує зміну гучності.",
    "Optional voice license document": "Необов’язковий документ ліцензії голосу",
    "Select the installed voice folder containing its driver and data. Some legacy providers do not report this location; use the folder chosen in their installer. A separate license text file is optional.": "Виберіть папку встановленого голосу з його драйвером і даними. Деякі старі рушії не повідомляють цю адресу; скористайтеся папкою, вибраною в їхньому інсталяторі. Окремий текстовий файл ліцензії необов’язковий.",
    "Review installed SAPI &4...": "Перевірити встановлений SAPI 4... (&4)",
    "Review installed SAPI 4": "Перевірка встановленого SAPI 4",
    "Only a separately licensed, already installed SAPI 4 voice can be verified here. Discovery loads installed 32-bit providers. No engine is downloaded or substituted.": "Тут можна перевірити лише вже встановлений голос SAPI 4 з окремою ліцензією. Пошук завантажує встановлені 32-бітні рушії. Нові рушії не завантажуються й не підміняються.",
    "Installed voice &folder": "Папка встановленого голосу (&F)",
    "Choose voice folder...": "Вибрати папку голосу...",
    "Voice license document": "Документ ліцензії голосу",
    "Choose and read license...": "Вибрати й прочитати ліцензію...",
    "Selected license text": "Текст вибраної ліцензії",
    "I reviewed these terms and have permission for direct application synthesis and WAV export.": "Я прочитав ці умови й маю дозвіл на прямий синтез у застосунку та експорт WAV.",
    "&Discover installed SAPI 4 voices": "Знайти встановлені голоси SAPI 4 (&D)",
    "Choose the exact voice and language": "Виберіть конкретний голос і мову",
    "Installed SAPI 4 voices, languages and ModeIDs": "Встановлені голоси SAPI 4, мови та ідентифікатори ModeID",
    "Test text in the selected voice language": "Текст перевірки мовою вибраного голосу",
    "SAPI 4 verification progress and result": "Перебіг і результат перевірки SAPI 4",
    "&Verify PCM and register selected voice": "Перевірити PCM і зареєструвати вибраний голос (&V)",
    "&Stop verification": "Зупинити перевірку (&S)",
    "Choose the installed SAPI 4 voice folder": "Виберіть папку встановленого голосу SAPI 4",
    "Choose the installed voice license text": "Виберіть текст ліцензії встановленого голосу",
    "License text (*.txt;*.rtf;*.md)|*.txt;*.rtf;*.md|All files (*.*)|*.*": "Текст ліцензії (*.txt;*.rtf;*.md)|*.txt;*.rtf;*.md|Усі файли (*.*)|*.*",
    "Choose one voice, enter matching-language test text, then verify its PCM before registration.": "Виберіть один голос, введіть текст відповідною мовою та перевірте PCM перед реєстрацією.",
    "Discovering installed 32-bit SAPI 4 voices": "Пошук встановлених 32-бітних голосів SAPI 4",
    "The selected ModeID and language are fixed; interface language does not change the voice.": "Ідентифікатор ModeID і мову зафіксовано; мова інтерфейсу не змінює вибраний голос.",
    "Enter a profile name and nonempty test text in the selected voice language.": "Введіть назву профілю й непорожній текст перевірки мовою вибраного голосу.",
    "Verified and registered {name}. Close this window and refresh Studio or reader voices.": "Профіль «{name}» перевірено й зареєстровано. Закрийте це вікно та оновіть голоси у студії або вікні читання.",
    "Verifying real SAPI 4 PCM and saving the local registration": "Перевірка справжнього PCM від SAPI 4 і збереження локальної реєстрації",
    'Local audio setup is not installed with this copy. Install the Windows desktop package to use this command.': 'Налаштування локального аудіо не встановлено в цій копії програми. Для цієї команди встановіть настільний пакет для Windows.',
    'Local audio setup could not be verified. Repair this installation and try again.': 'Не вдалося перевірити налаштування локального аудіо. Відновіть установлену програму й повторіть спробу.',
    'Windows could not open local audio setup. Check this installation and try again.': 'Windows не вдалося відкрити налаштування локального аудіо. Перевірте встановлену програму й повторіть спробу.',
    'Opening local audio setup. Review the licenses and confirm the download in its window. After preparation, choose ffmpeg.exe in Audio Studio > Production.': 'Відкриваємо налаштування локального аудіо. Перегляньте ліцензії та підтвердьте завантаження в тому вікні. Після підготовки виберіть ffmpeg.exe у розділі «Аудіостудія» > «Виробництво».',
    'Local model tools are not installed with this copy. Install the Windows desktop package to use this command.': 'Інструменти локальної моделі не встановлено в цій копії програми. Для цієї команди встановіть настільний пакет для Windows.',
    'Local model tools could not be verified. Repair this installation and try again.': 'Не вдалося перевірити інструменти локальної моделі. Відновіть установлену програму й повторіть спробу.',
    'Windows could not open the local model command. Check this installation and try again.': 'Windows не вдалося відкрити команду локальної моделі. Перевірте встановлену програму й повторіть спробу.',
    'Opening local model setup. Review the licenses and confirm the download in its window. Provider registration remains a separate choice.': 'Відкриваємо налаштування локальної моделі. Перегляньте ліцензії та підтвердьте завантаження в тому вікні. Реєстрація профілю залишається окремою дією.',
    'Opening local model start. Select the prepared qwen-runtime.json and confirm there. Keep that window open while translating; close it to stop the server.': 'Відкриваємо запуск локальної моделі. Виберіть підготовлений qwen-runtime.json і підтвердьте дію в тому вікні. Залиште це вікно відкритим під час перекладу; закрийте його, щоб зупинити сервер.',
    'Local engine profiles': 'Профілі локальних рушіїв',
    'Ukrainian voice setup is not installed with this copy. Install the Windows desktop package to use this command.': 'Налаштування українських голосів не встановлено в цій копії програми. Для цієї команди встановіть настільний пакет для Windows.',
    'Ukrainian voice setup could not be verified. Repair this installation and try again.': 'Не вдалося перевірити налаштування українських голосів. Відновіть установлену програму й повторіть спробу.',
    'Windows could not open Ukrainian voice setup. Check this installation and try again.': 'Windows не вдалося відкрити налаштування українських голосів. Перевірте встановлену програму й повторіть спробу.',
    'Opening Ukrainian voice setup. Review its licenses and confirm there. After preparation, use Local engine profiles to review and save piper-manifest.json.': 'Відкриваємо налаштування українських голосів. Перегляньте ліцензії та підтвердьте дію в тому вікні. Після підготовки відкрийте «Профілі локальних рушіїв», перевірте й збережіть piper-manifest.json.',
    'Local engine registration and current asset verification': 'Реєстрація локальних рушіїв і перевірка поточних файлів',
    'Choose an already installed, reviewed manifest. Registration stays on this computer; portable projects and backups cannot configure executables.': 'Виберіть маніфест уже встановленого й перевіреного рушія. Реєстрація залишається на цьому комп’ютері; переносні проєкти й резервні копії не можуть налаштовувати виконувані файли.',
    'Saved local engine profiles and enabled state': 'Збережені профілі локальних рушіїв і стан доступності',
    'Local profile &name': 'Назва локального профілю (&N)',
    'Local profile name': 'Назва локального профілю',
    'Selected manifest identity, license and registration status': 'Ідентичність вибраного маніфесту, ліцензія та стан реєстрації',
    'Local engine operation progress and errors': 'Перебіг операцій локальних рушіїв і помилки',
    'Choose and &review manifest...': 'Вибрати й перевірити маніфест... (&R)',
    '&Save reviewed registration': 'Зберегти перевірену реєстрацію (&S)',
    'Rechec&k selected profile': 'Повторно перевірити вибраний профіль (&K)',
    '&Enable or disable selected': 'Увімкнути або вимкнути вибране (&E)',
    'Remove re&gistration': 'Видалити реєстрацію (&G)',
    'Re&fresh list': 'Оновити список (&F)',
    'Managed &voice references...': 'Керовані голосові референси... (&V)',
    '&Close': 'Закрити (&C)',
    'enabled': 'увімкнено',
    'disabled': 'вимкнено',
    'Legacy executable declarations are preserved but inactive. Choose reviewed manifests to register locally.': 'Застарілі декларації виконуваних файлів збережено, але вони неактивні. Виберіть перевірені маніфести для локальної реєстрації.',
    '{count} local registrations. Current files are verified again before use.': 'Кількість локальних реєстрацій: {count}. Перед використанням поточні файли перевіряються повторно.',
    'Engine: {engine}\nManifest: {path}\nSHA-256: {sha}\nState: {state}': 'Рушій: {engine}\nМаніфест: {path}\nSHA-256: {sha}\nСтан: {state}',
    'Structured-script reference: model_manifest={reference}': 'Посилання для структурованого сценарію: model_manifest={reference}',
    'Review the captured identity and license, then Save reviewed registration. No engine has run.': 'Перевірте зафіксовану ідентичність і ліцензію, потім збережіть перевірену реєстрацію. Рушій не запускався.',
    'Choose an installed local-model manifest': 'Вибрати маніфест встановленої локальної моделі',
    'JSON manifest (*.json)|*.json': 'Маніфест JSON (*.json)|*.json',
    'Verifying installed local engine files': 'Перевірка файлів встановленого локального рушія',
    'Registered {name}. Reload Studio voices or choose this saved transcription runtime.': 'Зареєстровано {name}. Оновіть голоси студії або виберіть цей збережений рушій транскрипції.',
    'Saving reviewed local engine registration': 'Збереження перевіреної реєстрації локального рушія',
    'Choose a saved local engine profile.': 'Виберіть збережений профіль локального рушія.',
    'Rechecking selected engine assets': 'Повторна перевірка файлів вибраного рушія',
    'Changing local engine availability': 'Зміна доступності локального рушія',
    'Removing local engine registration': 'Видалення реєстрації локального рушія',
    'Engine: {engine}\nModel: {model}\nRevision: {revision}\nLicense: {license}\nManifest SHA-256: {sha}\nVerified local files: {files}; bytes: {bytes}\nRegistration verifies identity and declared acceptance; it does not qualify inference quality.': 'Рушій: {engine}\nМодель: {model}\nРевізія: {revision}\nЛіцензія: {license}\nSHA-256 маніфесту: {sha}\nПеревірено локальних файлів: {files}; байтів: {bytes}\nРеєстрація перевіряє ідентичність і заявлене приймання; вона не підтверджує якість інференсу.',
    'Finish or stop the current operation before starting another.': 'Завершіть або зупиніть поточну операцію перед запуском іншої.',
    'The local operation did not start.': 'Локальна операція не запустилася.',
    'Stopping; waiting for the current worker and file checks to finish.': 'Зупинення; очікування завершення поточного виконавця та перевірок файлів.',
    'Stopped. Prepared inputs and completed files remain available for review.': 'Зупинено. Підготовлені вхідні дані та завершені файли залишаються доступними для перевірки.',
    'The local transcription operation could not complete.': 'Не вдалося завершити локальну операцію транскрипції.',
    'The operation returned; its result needs review. ': 'Операція повернула результат, який потребує перевірки. ',
    'A local file could not be accessed: ': 'Не вдалося отримати доступ до локального файлу: ',
    'check the selected files and available space.': 'перевірте вибрані файли та вільне місце.',
    'Use a nonempty local profile name of at most 128 characters.': 'Введіть непорожню назву локального профілю до 128 символів.',
    'Use a local profile name of at most 128 normalized characters.': 'Введіть назву локального профілю до 128 нормалізованих символів.',
    'The local engine registration no longer exists.': 'Реєстрація локального рушія більше не існує.',
    'The selected library directory changed.': 'Вибрана папка бібліотеки змінилася.',
    'Local engine settings are being changed by another operation; retry.': 'Налаштування локальних рушіїв змінює інша операція; повторіть спробу.',
    'Local engine settings changed; review the current registrations.': 'Налаштування локальних рушіїв змінилися; перевірте поточні реєстрації.',
    'Choose a distinct local profile name.': 'Виберіть унікальну назву локального профілю.',
    'The local engine registration changed during verification.': 'Реєстрація локального рушія змінилася під час перевірки.',
    'The local profile changed; select it again.': 'Локальний профіль змінився; виберіть його повторно.',
}


def engine_translator(frame):
    return dialog_translator(frame, _UK)


def engine_status(translate, value):
    """Translate owned diagnostics without replacing arbitrary paths or model text."""
    value = str(value)
    for prefix in ('The operation returned; its result needs review. ', 'A local file could not be accessed: '):
        if value.startswith(prefix):
            return translate(prefix) + engine_status(translate, value[len(prefix):])
    return translate(value)


def reviewed_description(translate, reviewed):
    if translate('enabled') == 'enabled':
        return reviewed.description()
    value = reviewed.manifest
    return translate('Engine: {engine}\nModel: {model}\nRevision: {revision}\nLicense: {license}\n'
                     'Manifest SHA-256: {sha}\nVerified local files: {files}; bytes: {bytes}\n'
                     'Registration verifies identity and declared acceptance; it does not qualify inference quality.',
                     engine=value.engine, model=value.model_id, revision=value.revision,
                     license=value.license, sha=value.manifest_sha256, files=reviewed.files, bytes=reviewed.bytes)
