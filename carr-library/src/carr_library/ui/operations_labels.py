"""Presentation-only labels for the existing task view; never translate IDs."""
import re

_UK = {
    'Tasks and resources': 'Завдання й ресурси',
    'Saved &jobs': 'Збережені завдання (&J)',
    'Selected operation details': 'Відомості про вибрану операцію',
    'Allowed &CPU slots': 'Дозволені слоти CPU (&C)',
    'Declared &memory allowance in MiB': 'Ліміт пам’яті в МіБ (&M)',
    'Declared &temporary disk allowance in GiB': 'Ліміт тимчасового дискового простору в ГіБ (&T)',
    'Keep &free disk space in MiB': 'Залишати вільне місце на диску в МіБ (&F)',
    '&GPU devices and MiB allowances; one per line, for example cuda:0=4096': 'Пристрої GPU та ліміти в МіБ; по одному на рядок, наприклад cuda:0=4096 (&G)',
    'Maximum live reservations': 'Максимум активних резервувань',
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
    'CPU slots must be an integer between 1 and 65536.': 'Кількість слотів CPU має бути цілим числом від 1 до 65536.',
    'Declared memory capacity must be an integer between 0 and 9223372036854775807.': 'Заявлений обсяг пам’яті має бути цілим числом від 0 до 9223372036854775807 байтів.',
    'Declared disk capacity must be an integer between 0 and 9223372036854775807.': 'Заявлений обсяг дискового простору має бути цілим числом від 0 до 9223372036854775807 байтів.',
    'Free disk reserve must be an integer between 0 and 9223372036854775807.': 'Резерв вільного місця на диску має бути цілим числом від 0 до 9223372036854775807 байтів.',
    'Active reservation limit must be an integer between 1 and 4096.': 'Ліміт активних резервувань має бути цілим числом від 1 до 4096.',
    'GPU capacities must be a bounded sequence of device/byte pairs.': 'Список лімітів GPU має містити не більше 64 пар «пристрій — кількість байтів».',
    'A GPU capacity needs its exact device ID and declared memory bytes.': 'Для ліміту GPU потрібні точний ідентифікатор пристрою й обсяг пам’яті в байтах.',
    'Invalid GPU device; use a stable non-secret operation/device identifier.': 'Некоректний ідентифікатор GPU; використовуйте стабільний несекретний ідентифікатор пристрою.',
    'GPU device identifiers must be distinct and lowercase.': 'Ідентифікатори GPU мають бути унікальними й записаними малими літерами.',
    'Declared GPU memory capacity must be an integer between 1 and 9223372036854775807.': 'Заявлений обсяг пам’яті GPU має бути цілим числом від 1 до 9223372036854775807 байтів.',
    'Unsupported resource limit fields.': 'Непідтримувані поля лімітів ресурсів.',
    'Use a validated local resource policy.': 'Використовуйте перевірені локальні ліміти ресурсів.',
    'The owning workflow did not confirm the control request.': 'Процес завдання не підтвердив приймання запиту керування.',
}

_COUNTS = re.compile(r'(Resource allowances saved\. )?([0-9]+) saved operations; ([0-9]+) live reservations\. Completion is a journal observation\. Verify results and resume in the original workflow\.')


def task_text(language, text):
    if language != 'uk':
        return text
    if text in _UK:
        return _UK[text]
    # Reuse the same captions for the main frame's canonical job titles.
    if text in ('Loading tasks and allowances', 'Saving local resource allowances',
                'Requesting pause', 'Requesting cancel'):
        return _UK[text + '…'][:-1]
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


_PHASE_UK = {
    'Stored assistant checkpoint; completed steps.': 'Збережена контрольна точка помічника; виконані кроки.',
    'Archived assistant approval needs review in Local assistant.': 'Архівний дозвіл потребує перегляду в локальному помічнику.',
    'Stored translation checkpoint; accepted chunks.': 'Збережена контрольна точка перекладу; прийняті частини.',
    'Archived translation binding; reopen Translation to review access.': 'Архівна прив’язка перекладу; відкрийте переклад для перевірки доступу.',
    'Stored capture receipt; opening the saved recording verifies its PCM bytes.': 'Збережена квитанція запису; відкриття запису перевіряє його байти PCM.',
    'Stored conversion checkpoint; verify outputs in Audio and video conversion.': 'Збережена контрольна точка конвертації; перевірте результати в конвертері аудіо й відео.',
    'Stored batch checkpoint; completed, duplicate or excluded files.': 'Збережена контрольна точка пакета; завершені, дубльовані або виключені файли.',
    'Stored import request; verify its publication in Import centre.': 'Збережений запит імпорту; перевірте публікацію в центрі імпорту.',
    'Stored render checkpoints; no comparable total. Verify the master in Audio Studio.': 'Збережені контрольні точки рендерингу; порівнянна загальна кількість відсутня. Перевірте мастер в аудіостудії.',
    'Stored transcription checkpoint; verify outputs in Local speech transcription.': 'Збережена контрольна точка транскрипції; перевірте результати в локальній транскрипції.',
    'Checkpoint needs review in its original workflow.': 'Контрольна точка потребує перевірки в початковому процесі.',
}


def operation_details(language, row):
    """Readable, localized observation; identifiers and evidence remain exact."""
    if row is None:
        return ''
    uk = language == 'uk'
    unknown = 'невідомо' if uk else 'unknown'
    unspecified = 'не вказано' if uk else 'not specified'
    kind = _KIND_UK.get(row.kind, row.kind) if uk else row.kind
    state = _STATE_UK.get(row.status, row.status) if uk else row.status
    unit = _UNIT_UK.get(row.unit, row.unit) if uk else row.unit
    phase = (_PHASE_UK.get(row.phase, row.phase) if uk else row.phase) or unspecified
    controls = {'pause': 'призупинити', 'cancel': 'скасувати'} if uk else {}
    actions = ', '.join(controls.get(action, action) for action in row.controls)
    verification = row.verification
    if verification == 'not_performed':
        verification = 'не виконано' if uk else 'not performed'
    live = ('активне резервування' if uk else 'live reservation') if row.live is True else unknown
    fields = (
        ('Kind', 'Тип', kind),
        ('Operation ID', 'Ідентифікатор операції', row.id),
        ('Workspace', 'Робочий простір', row.workspace if row.workspace is not None else unspecified),
        ('Recorded status', 'Стан за журналом', state),
        ('Completed', 'Виконано', row.completed if row.completed is not None else unknown),
        ('Total', 'Загальна кількість', row.total if row.total is not None else unknown),
        ('Unit', 'Одиниця', unit),
        ('Phase', 'Етап', phase),
        ('Updated', 'Оновлено', row.updated or unspecified),
        ('Available controls', 'Доступні дії', actions or ('немає' if uk else 'none')),
        ('Checkpoint', 'Контрольна точка', row.checkpoint),
        ('Live state', 'Поточний стан', live),
        ('Output verification', 'Перевірка результатів', verification),
    )
    return '\n'.join(f'{label_uk if uk else label_en}: {value}' for label_en, label_uk, value in fields)

_RESOURCE_LABELS = {
    'schema': ('Schema', 'Схема'),
    'limits': ('Declared allowances', 'Заявлені ліміти'),
    'usage': ('Reserved totals', 'Сумарні резервування'),
    'leases': ('Active reservations', 'Активні резервування'),
    'gpu_devices_reserved': ('Reserved GPU devices', 'Зарезервовані GPU'),
    'exclusive_devices': ('Exclusive devices', 'Ексклюзивні пристрої'),
    'measurement': ('Measurement', 'Характер даних'),
    'cpu_slots': ('CPU slots', 'Слоти CPU'),
    'memory_bytes': ('Memory (bytes)', 'Пам’ять (байти)'),
    'disk_bytes': ('Temporary disk (bytes)', 'Тимчасовий дисковий простір (байти)'),
    'min_free_disk_bytes': ('Free disk reserve (bytes)', 'Резерв вільного місця (байти)'),
    'gpu_devices': ('GPU allowances (device, bytes)', 'Ліміти GPU (пристрій, байти)'),
    'max_leases': ('Maximum reservations', 'Максимум резервувань'),
    'id': ('Reservation ID', 'Ідентифікатор резервування'),
    'operation_id': ('Operation ID', 'Ідентифікатор операції'),
    'gpu_device': ('GPU device', 'Пристрій GPU'),
    'gpu_memory_bytes': ('GPU memory (bytes)', 'Пам’ять GPU (байти)'),
    'devices': ('Devices', 'Пристрої'),
}


def resource_details(language, snapshot):
    """Present the existing redacted resource view without rounding byte counts."""
    if snapshot is None:
        return ''
    uk = language == 'uk'
    empty = 'немає' if uk else 'none'
    unspecified = 'не вказано' if uk else 'not specified'
    lines = []

    def emit(label, value, depth=0, key=None):
        prefix = '  ' * depth + label + ': '
        if isinstance(value, dict):
            lines.append(prefix.rstrip() if value else prefix + empty)
            for field, item in value.items():
                names = _RESOURCE_LABELS.get(field, (field, field))
                emit(names[uk], item, depth + 1, field)
        elif isinstance(value, (list, tuple)):
            lines.append(prefix.rstrip() if value else prefix + empty)
            for index, item in enumerate(value, 1):
                emit(str(index), item, depth + 1)
        else:
            if key == 'measurement' and uk and value == 'declared cooperative reservations, not measured CPU/RAM/VRAM usage':
                value = 'заявлені узгоджені резервування, а не виміряне використання CPU/RAM/VRAM'
            lines.append(prefix + (unspecified if value is None else str(value)))

    for field, value in snapshot.items():
        names = _RESOURCE_LABELS.get(field, (field, field))
        emit(names[uk], value, key=field)
    return '\n'.join(lines)
