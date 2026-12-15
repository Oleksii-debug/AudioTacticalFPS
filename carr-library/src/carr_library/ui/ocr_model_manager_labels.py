"""OCR installation captions; model IDs, paths and hashes stay literal."""
from .ocr_selector_labels import OCR_UK


INSTRUCTIONS = (
    'This manager installs recognition data from a folder you choose. It never downloads files.\n\n'
    'Choose Fast or Best to match your offline model files. These are separate official '
    'Tesseract model sets; actual speed and accuracy depend on the document and hardware. '
    'The catalogue shows the exact reviewed upstream revision, size and file identity.\n\n'
    'The selected source folder must contain files such as eng.traineddata and '
    'ukr.traineddata directly, and script models such as script/Latin.traineddata in '
    'a script subfolder. Select the model folder, not an archive. Each selected file '
    'must match this catalogue; files from another revision or profile are refused.\n\n'
    'Use Find models to search names or identifiers. Space checks or clears a model. '
    'Selections survive filtering; the selection summary includes hidden selections. '
    'Fast and Best keep separate selections. Select all shown affects the current '
    'search only; Clear selection clears the whole current profile.\n\n'
    'The size estimate is the selected model data, including already installed models. '
    'Temporary verification/copying may need additional free space. Cancel stops the '
    'operation without activating an incomplete selection. Choose OCR languages '
    'separately when importing; installing a script or orientation model is not '
    'automatic language detection.'
)


OCR_MANAGER_UK = {
    **OCR_UK,
    INSTRUCTIONS: (
        'Цей менеджер установлює дані для розпізнавання з вибраної вами папки. Він не завантажує файли з мережі.\n\n'
        'Виберіть Fast або Best відповідно до наявних файлів моделей. Це окремі офіційні набори '
        'моделей Tesseract; фактичні швидкість і точність залежать від документа та обладнання. '
        'У каталозі наведено точну перевірену версію першоджерела, розмір та ідентичність файлу.\n\n'
        'У вибраній папці мають безпосередньо міститися файли на кшталт eng.traineddata і '
        'ukr.traineddata, а моделі писемності на кшталт script/Latin.traineddata — у підпапці script. '
        'Вибирайте папку з моделями, а не архів. Кожний вибраний файл має відповідати цьому каталогу; '
        'файли іншої версії або профілю не приймаються.\n\n'
        'Поле пошуку знаходить моделі за назвою чи ідентифікатором. Пробіл вибирає модель або '
        'скасовує її вибір. Фільтрування зберігає вибір; підсумок охоплює й приховані фільтром '
        'моделі. Fast і Best мають окремі набори вибраних моделей. Команда вибору всіх показаних '
        'моделей стосується лише поточного пошуку; очищення вибору стосується всього поточного профілю.\n\n'
        'Оцінка розміру охоплює всі вибрані дані, зокрема вже встановлені моделі. Для тимчасової '
        'перевірки та копіювання може знадобитися додаткове місце. Скасування зупиняє операцію '
        'без активації неповного набору. Мови OCR вибираються окремо під час імпорту; встановлення '
        'моделі писемності чи орієнтації не вмикає автоматичне визначення мови.'),
    'Fast — prioritizes speed': 'Fast — перевага швидкості',
    'Best — prioritizes recognition accuracy': 'Best — перевага точності розпізнавання',
    '{amount:.2f} {unit} ({value:,} bytes)': '{amount:.2f} {unit} ({value:,} байтів)',
    'Invalid model size.': 'Некоректний розмір моделі.',
    'Offline OCR model manager': 'Менеджер офлайн-моделей OCR',
    'Offline OCR model installation': 'Установлення офлайн-моделей OCR',
    'Choose official language or script models and install verified files from your offline folder. No downloads are performed.':
        'Виберіть офіційні мовні моделі або моделі писемності й установіть перевірені файли з локальної папки. Завантаження з мережі не виконується.',
    '&Profile': 'Профіль (&P)',
    'OCR model profile': 'Профіль моделей OCR',
    '&Find models': 'Знайти моделі (&F)',
    'Find OCR models by language, script or identifier': 'Пошук моделей OCR за мовою, писемністю або ідентифікатором',
    '&Models to install': 'Моделі для встановлення (&M)',
    'OCR models; Space selects or clears a model': 'Моделі OCR; Пробіл вибирає модель або скасовує її вибір',
    'Select &all shown': 'Вибрати всі показані (&A)',
    'C&lear selection': 'Очистити вибір (&L)',
    '&Refresh installed': 'Оновити перелік установлених (&R)',
    'Selected models and disk-size estimate': 'Вибрані моделі та потрібне місце на диску',
    'Selected model details and verified catalogue identity': 'Відомості про вибрану модель та перевірену ідентичність у каталозі',
    'Offline source folder': 'Локальна папка з файлами моделей',
    'Offline model source folder': 'Локальна папка з файлами моделей',
    'Choose &source folder…': 'Вибрати папку з моделями… (&S)',
    'Current model copy progress': 'Перебіг копіювання поточної моделі',
    'OCR model installation status and errors': 'Стан установлення моделей OCR та помилки',
    '&Install selected': 'Установити вибрані (&I)',
    'Cancel &operation': 'Скасувати операцію (&O)',
    '&Help': 'Довідка (&H)',
    '&Close': 'Закрити (&C)',
    'Choose the offline folder containing traineddata files': 'Виберіть локальну папку з файлами traineddata',
    'status unknown': 'стан невідомий',
    'installed': 'установлено',
    'not installed': 'не встановлено',
    'Latin script': 'Латинська писемність',
    'Orientation and script detection': 'Визначення орієнтації та писемності',
    'The model catalogue changed. Reopen the manager.': 'Каталог моделей змінився. Відкрийте менеджер знову.',
    '{count} official {profile} models in the catalogue. Check the models to install from your offline folder.':
        'Офіційних моделей {profile} у каталозі: {count}. Позначте моделі для встановлення з локальної папки.',
    'Model status could not be refreshed: {error}': 'Не вдалося оновити стан моделей: {error}',
    'Choose Fast or Best.': 'Виберіть Fast або Best.',
    'Model search could not be completed: {error}': 'Не вдалося завершити пошук моделей: {error}',
    '{count} models selected; {hidden} outside the current search.\nSelected model data: {size}. Temporary space may also be needed.':
        'Вибрано моделей: {count}; поза поточним пошуком: {hidden}.\nОбсяг вибраних даних: {size}. Також може знадобитися місце для тимчасових файлів.',
    'No model matches this search. Change the search or profile.': 'Моделей за цим запитом не знайдено. Змініть запит або профіль.',
    '{label}\nIdentifier: {identifier}\nKind: {kind}; profile: {profile}\nModel data: {size}\nOffline file: {path}\nUpstream revision: {revision}\nGit file identity: {digest}':
        '{label}\nІдентифікатор: {identifier}\nТип: {kind}; профіль: {profile}\nОбсяг даних: {size}\nЛокальний файл: {path}\nВерсія першоджерела: {revision}\nІдентичність файлу Git: {digest}',
    'Cancellation requested. Waiting for the current copy to stop safely.': 'Запит на скасування прийнято. Очікується безпечне завершення поточного копіювання.',
    '{identifier}: {completed:,} of {total:,} bytes processed.': '{identifier}: оброблено {completed:,} із {total:,} байтів.',
    'Select at least one model. Space checks the current model.': 'Виберіть принаймні одну модель. Пробіл вибирає поточну модель.',
    'Choose an offline source folder first.': 'Спочатку виберіть локальну папку з файлами моделей.',
    'Verifying and installing {count} {profile} models from the selected folder.': 'Перевіряються та встановлюються моделі {profile} з вибраної папки. Кількість: {count}.',
    'Installation could not start: {error}': 'Не вдалося розпочати встановлення: {error}',
    'The installation result does not match the selected models.': 'Результат установлення не відповідає вибраним моделям.',
    'Installed status does not confirm the complete selected set.': 'Стан установлення не підтверджує наявність усього вибраного набору.',
    '{count} selected models verified and available: {new} newly installed, {present} already present. New copied data: {size}.':
        'Перевірено й доступно вибраних моделей: {count}. Установлено зараз: {new}; були встановлені раніше: {present}. Скопійовано нових даних: {size}.',
    'Installation cancelled. The previous active model set is preserved.': 'Установлення скасовано. Попередній активний набір моделей збережено.',
    'Installation not completed: {error}': 'Установлення не завершено: {error}',
    ' Installed status could not be refreshed; choose Refresh installed.': ' Не вдалося оновити стан установлених моделей; виберіть «Оновити перелік установлених».',
    ' Model list could not be refreshed: {error}': ' Не вдалося оновити перелік моделей: {error}',
    'Not enough free space for the selected OCR models and staging files.': 'Недостатньо вільного місця для вибраних моделей OCR і тимчасових файлів.',
    'The installed OCR model manifest is invalid.': 'Маніфест установлених моделей OCR некоректний.',
    'The installed OCR model manifest is unreadable.': 'Не вдалося прочитати маніфест установлених моделей OCR.',
    'Install the selected OCR languages and orientation model first.': 'Спочатку встановіть вибрані мовні моделі OCR та модель орієнтації.',
}
