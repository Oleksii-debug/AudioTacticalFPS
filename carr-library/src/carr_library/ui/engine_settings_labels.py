"""Presentation only: local engine identities and wire values stay unchanged."""
from .studio_dialog_language import dialog_translator

_UK = {
    "CPU voice setup is not installed with this copy. Install the Windows desktop package to use this command.": "Налаштування клонування голосу на CPU не встановлено в цій копії програми. Для цієї команди встановіть настільний пакет для Windows.",
    "CPU voice setup could not be verified. Repair this installation and try again.": "Не вдалося перевірити налаштування клонування голосу на CPU. Відновіть установлену програму й повторіть спробу.",
    "Windows could not open CPU voice setup. Check this installation and try again.": "Windows не вдалося відкрити налаштування клонування голосу на CPU. Перевірте встановлену програму й повторіть спробу.",
    "Opening CPU voice setup. Confirm the model terms, choose the supplied CPU package and a new external folder. Then register your permitted reference and profile in Audio Studio.": "Відкриваємо налаштування клонування голосу на CPU. Підтвердьте умови моделі, виберіть наданий CPU-пакет і нову зовнішню папку. Потім зареєструйте дозволений запис голосу та профіль в Аудіостудії.",
    "Local translator tools are not installed with this copy. Install the Windows desktop package to use this command.": "Інструменти локального перекладача не встановлено в цій копії програми. Для цієї команди встановіть настільний пакет для Windows.",
    "Local translator tools could not be verified. Repair this installation and try again.": "Не вдалося перевірити інструменти локального перекладача. Відновіть установлену програму й повторіть спробу.",
    "Windows could not open the local translator command. Check this installation and try again.": "Windows не вдалося відкрити команду локального перекладача. Перевірте встановлену програму й повторіть спробу.",
    "Opening local translator setup. Review the Hy-MT3 licenses, choose a new folder and confirm the download or original asset folder there. Provider registration remains a separate choice.": "Відкриваємо налаштування локального перекладача. Перегляньте ліцензії Hy-MT3, виберіть нову папку й підтвердьте завантаження або папку оригінальних файлів у тому вікні. Реєстрація профілю залишається окремою дією.",
    "Opening local translator start. Select local-translator-runtime.json and confirm there. Keep its window open, then add Local English/Ukrainian translator (Hy-MT3) in AI and API connections using the shown address.": "Відкриваємо запуск локального перекладача. Виберіть local-translator-runtime.json і підтвердьте дію в тому вікні. Залиште його відкритим; у розділі «Підключення ШІ та API» додайте «Локальний перекладач англійської та української (Hy-MT3)» з показаною адресою.",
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
    'Registered {name}. To generate music, open Audio Studio > Production > Generate local audio, choose Music and the matching engine, then select this manifest: {path}': 'Зареєстровано {name}. Для генерації музики відкрийте «Аудіостудія» > «Виробництво» > «Згенерувати локальне аудіо», виберіть «Музика» й відповідний рушій, потім виберіть цей маніфест: {path}',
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
