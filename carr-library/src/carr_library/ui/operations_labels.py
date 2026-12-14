"""Presentation-only labels for the existing task view; never translate IDs."""
import re

_UK = {
    'The task view could not close. Retry to close the same window.': 'Не вдалося закрити вікно завдань. Повторіть команду, щоб закрити те саме вікно.',
    'Task-view cleanup also failed.': 'Також не вдалося завершити закриття вікна завдань.',
    'Tasks and resources': 'Завдання й ресурси',
    'Saved &jobs': 'Збережені завдання (&J)',
    'Selected operation details': 'Відомості про вибрану операцію',
    'Allowed &CPU slots': 'Дозволені слоти CPU (&C)',
    'Declared &memory allowance in MiB': 'Ліміт пам’яті в МіБ (&M)',
    'Declared &temporary disk allowance in GiB': 'Ліміт тимчасового дискового простору в ГіБ (&T)',
    'Keep &free disk space in MiB': 'Залишати вільне місце на диску в МіБ (&F)',
    '&GPU devices and MiB allowances; one per line, for example cuda:0=4096': 'Пристрої GPU та ліміти в МіБ; по одному на рядок, наприклад cuda:0=4096 (&G)',
    'Maximum live reservations': 'Максимум активних резервувань',
    'Whole audio production time limit in seconds (0 disables)': 'Часовий ліміт усієї аудіопостановки в секундах (0 вимикає)',
    'Thermal sensor NVIDIA GPU UUID (nvidia-smi -L); blank with 0 disables': 'UUID датчика NVIDIA GPU (nvidia-smi -L); порожнє поле та 0 вимикають контроль',
    'Selected GPU thermal limit in Celsius (0 disables with blank UUID)': 'Температурний ліміт вибраного GPU у градусах Цельсія (0 та порожній UUID вимикають контроль)',
    'Optional NVIDIA GPU telemetry stops cooperating work at the selected limit or when telemetry is missing. This is not a CPU temperature or hardware safety control.': 'Необов’язковий контроль NVIDIA GPU зупиняє узгоджені операції після досягнення ліміту або втрати показань. Це не температура CPU та не апаратний захист.',
    'Enter an exact NVIDIA GPU UUID and a temperature limit from 1 to 120 C.': 'Введіть точний UUID NVIDIA GPU і температурний ліміт від 1 до 120 градусів Цельсія.',
    'Thermal policy cannot change while reservations are active.': 'Температурну політику не можна змінювати за наявності активних резервувань.',
    'Current resource reservations': 'Поточні резервування ресурсів',
    'Allowances apply to cooperating local operations; they do not measure hardware. Empty GPU settings disable GPU admission. Existing results remain available.': 'Ліміти діють для узгоджених локальних операцій; вони не вимірюють обладнання. Порожні налаштування GPU забороняють його використання. Наявні результати залишаються доступними.',
    'Saved operations': 'Збережені операції',
    'Resource allowances': 'Ліміти ресурсів',
    'Tasks and resources status': 'Стан завдань і ресурсів',
    '&Refresh': 'Оновити (&R)',
    '&Pause selected': 'Призупинити вибране (&P)',
    'Cance&l selected': 'Скасувати вибране (&L)',
    '&Save allowances': 'Зберегти ліміти (&S)',
    'Cl&ose': 'Закрити (&O)',
    'Load saved operations and local resource allowances.': 'Завантажте збережені операції та локальні ліміти ресурсів.',
    'Loading tasks and allowances…': 'Завантаження завдань і лімітів…',
    'Saving local resource allowances…': 'Збереження локальних лімітів ресурсів…',
    'Requesting pause…': 'Запит на призупинення…',
    'Requesting cancel…': 'Запит на скасування…',
    'The task-view request was cancelled. Saved jobs remain unchanged.': 'Запит вікна завдань скасовано. Збережені завдання не змінено.',
    'The resource coordinator is busy. Retry after its current short update finishes.': 'Координатор ресурсів зайнятий. Повторіть після завершення поточного оновлення.',
    'The new allowances conflict with active reservations. Existing reservations remain active.': 'Нові ліміти конфліктують з активними резервуваннями. Наявні резервування залишаються активними.',
    'The task view could not complete this request. Review the original workflow and retry.': 'Не вдалося виконати запит вікна завдань. Перевірте початковий процес і повторіть.',
    'The selected data folder changed. Reopen Tasks and resources.': 'Вибрана папка даних змінилася. Відкрийте «Завдання й ресурси» повторно.',
    'This frame is running an operation. Use its current pause or cancel controls; reopen Tasks and resources when that operation settles.': 'У цьому вікні виконується операція. Скористайтеся її кнопками призупинення або скасування; після завершення повторно відкрийте «Завдання й ресурси».',
    'The request returned; refresh the task view to review its saved state.': 'Запит завершено; оновіть вікно завдань, щоб перевірити збережений стан.',
    'The task-view request did not start.': 'Запит вікна завдань не запустився.',
    'Resource allowances saved. Refresh was not completed; reload the view when ready.': 'Ліміти ресурсів збережено. Оновлення не завершено; завантажте вікно повторно.',
    'Select a job whose existing workflow supports this control.': 'Виберіть завдання, поточний процес якого підтримує цю дію.',
    'Pause requested. Its owning workflow records when it stops. Refresh to observe the next checkpoint.': 'Запит на призупинення надіслано. Власний процес завдання фіксує його зупинку. Оновіть вікно для перегляду наступної контрольної точки.',
    'Cancel requested. Its owning workflow records when it stops. Refresh to observe the next checkpoint.': 'Запит на скасування надіслано. Власний процес завдання фіксує його зупинку. Оновіть вікно для перегляду наступної контрольної точки.',
    'Waiting for this short task-view request to settle before closing.': 'Очікування завершення короткого запиту перед закриттям вікна.',
    'Resource allowances must be bounded whole numbers.': 'Ліміти ресурсів мають бути цілими числами в допустимих межах.',
    'Enter a bounded list of GPU IDs and MiB allowances.': 'Введіть список ідентифікаторів GPU та лімітів у МіБ у допустимих межах.',
    'Use one GPU per line, for example cuda:0=4096, with memory in MiB.': 'Вкажіть по одному GPU на рядок, наприклад cuda:0=4096, з пам’яттю в МіБ.',
    'Use the previously validated resource policy.': 'Використайте попередньо перевірені ліміти ресурсів.',
}

_COUNTS = re.compile(r'(Resource allowances saved\. )?([0-9]+) saved operations; ([0-9]+) live reservations\. Completion is a journal observation\. Verify results and resume in the original workflow\.')


def task_text(language, text):
    if language != 'uk':
        return text
    if text in _UK:
        return _UK[text]
    match = _COUNTS.fullmatch(text)
    if match:
        saved, operations, reservations = match.groups()
        prefix = 'Ліміти ресурсів збережено. ' if saved else ''
        return (f'{prefix}Збережені операції: {operations}; активні резервування: {reservations}. '
                'Завершення є записом у журналі. Перевірте результати й продовжуйте у початковому процесі.')
    return text


def task_accessible_name(caption):
    """Remove wx mnemonic syntax, not literal ampersands."""
    return re.sub(r'(?<!&)\(&[A-Za-z]\)$', '', caption).rstrip().replace('&&', '\0').replace('&', '').replace('\0', '&')


_KIND_UK = {'assistant': 'помічник', 'asr': 'транскрипція', 'document': 'документ',
            'import': 'імпорт', 'studio': 'студія', 'translation': 'переклад',
            'recording': 'запис', 'media': 'конвертація'}
_STATE_UK = {'complete': 'завершено', 'cancelled': 'скасовано', 'failed': 'помилка',
             'attention': 'потрібна увага', 'superseded': 'замінено',
             'quarantined': 'у карантині', 'conflict': 'конфлікт',
             'timed_out': 'час вичерпано', 'queued': 'у черзі', 'running': 'виконується',
             'paused': 'призупинено', 'verifying': 'перевірка', 'prepared': 'підготовлено',
             'pending': 'очікує'}
_UNIT_UK = {'steps': 'кроки', 'chunks': 'частини', 'PCM frames': 'кадри PCM',
            'files': 'файли', 'records': 'записи', 'checkpoints': 'контрольні точки'}


def operation_row(language, row):
    """Format an observation only; never infer a total or alter the row key."""
    if language != 'uk':
        return (f'{row.kind}: {row.id}; {row.status}; '
                + (f'{row.completed} of {row.total} {row.unit}' if row.total is not None and row.completed is not None
                   else f'{row.completed} {row.unit}; total unknown' if row.completed is not None
                   else f'progress unknown ({row.unit})')
                + ('; live reservation' if row.live is True else '; live state unknown'))
    kind = _KIND_UK.get(row.kind, row.kind)
    state = _STATE_UK.get(row.status, row.status)
    unit = _UNIT_UK.get(row.unit, row.unit)
    if row.completed is None:
        progress = f'перебіг невідомий ({unit})'
    elif row.total is None:
        progress = f'виконано: {row.completed} ({unit}); загальна кількість невідома'
    else:
        progress = f'виконано: {row.completed} з {row.total} ({unit})'
    live = 'активне резервування' if row.live is True else 'поточний стан невідомий'
    return f'{kind}: {row.id}; {state}; {progress}; {live}'
