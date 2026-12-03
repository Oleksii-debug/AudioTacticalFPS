"""Presentation only: local engine identities and wire values stay unchanged."""
from .studio_dialog_language import dialog_translator

_UK = {
    "Opening MusicGen setup for the current library. Review the noncommercial model terms and confirm in its window.": "Відкриваємо налаштування MusicGen для поточної бібліотеки. Перегляньте умови некомерційного використання моделі й підтвердьте дію в тому вікні.",
    "Open the library that will receive the MusicGen profile.": "Відкрийте бібліотеку, у якій потрібно зберегти профіль MusicGen.",
    "Opening local audio setup. Review and confirm in its window; close it after setup finishes.": "Відкриваємо налаштування локального аудіо. Перегляньте й підтвердьте дію в тому вікні; закрийте його після завершення.",
    "Opening Ukrainian voice setup for the current library. Confirm in its window, then refresh voices in the reader.": "Відкриваємо налаштування українських голосів для поточної бібліотеки. Підтвердьте дію в тому вікні, а потім оновіть голоси у вікні читання.",
    "Opening local model setup. Review the licenses and confirm the download in its window.": "Відкриваємо налаштування локальної моделі. Перегляньте ліцензії та підтвердьте завантаження в тому вікні.",
    "Opening local model start. Choose qwen-runtime.json and confirm there. Keep its window open while using the model; Ctrl+C stops it.": "Відкриваємо запуск локальної моделі. Виберіть qwen-runtime.json і підтвердьте дію. Залиште це вікно відкритим під час роботи з моделлю; Ctrl+C зупиняє її.",
    "The component command could not start. Check this installation and try again.": "Не вдалося запустити налаштування компонента. Перевірте встановлену програму й повторіть спробу.",
    "This setup is available in the installed Windows application.": "Це налаштування доступне у встановленій програмі для Windows.",
    "Install the application before opening local component setup.": "Спочатку встановіть програму, а потім відкрийте налаштування локального компонента.",
    "This installation does not include the requested setup helper. Install the current application package.": "У цій установленій копії немає потрібного засобу налаштування. Встановіть актуальний пакет програми.",
    "A local setup helper changed. Repair the application before continuing.": "Засіб налаштування змінено. Відновіть програму перед продовженням.",
    'Local engine profiles': 'Профілі локальних рушіїв',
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
