import pytest
try:
    from carr_library.ui.operations_labels import task_text, task_accessible_name
except ModuleNotFoundError as exc:
    if exc.name != 'carr_library':
        raise
    from operations_labels import task_text, task_accessible_name

@pytest.mark.parametrize('source,expected', [
    ('Tasks and resources', 'Завдання й ресурси'),
    ('Saved &jobs', 'Збережені завдання (&J)'),
    ('Allowed &CPU slots', 'Дозволені слоти CPU (&C)'),
    ('&Refresh', 'Оновити (&R)'),
    ('&Pause selected', 'Призупинити вибране (&P)'),
    ('Cance&l selected', 'Скасувати вибране (&L)'),
    ('&Save allowances', 'Зберегти ліміти (&S)'),
    ('Cl&ose', 'Закрити (&O)'),
    ('Requesting pause…', 'Запит на призупинення…'),
    ('Requesting cancel…', 'Запит на скасування…'),
])
def test_bilingual_labels(source, expected):
    assert task_text('en', source) == source
    assert task_text('uk', source) == expected

@pytest.mark.parametrize('caption,expected', [
    ('Saved &jobs', 'Saved jobs'), ('Збережені завдання (&J)', 'Збережені завдання'),
    ('Cl&ose', 'Close'), ('Закрити (&O)', 'Закрити'), ('A && B', 'A & B'),
])
def test_accessible_name(caption, expected):
    assert task_accessible_name(caption) == expected

@pytest.mark.parametrize('prefix', ['', 'Resource allowances saved. '])
def test_dynamic_counts(prefix):
    raw = prefix + '2 saved operations; 17 live reservations. Completion is a journal observation. Verify results and resume in the original workflow.'
    localized = task_text('uk', raw)
    assert 'операції: 2;' in localized and 'резервування: 17.' in localized
    assert localized.startswith('Ліміти ресурсів збережено.') == bool(prefix)
    assert task_text('en', raw) == raw

@pytest.mark.parametrize('raw', ['unknown diagnostic: cuda:0=4096', 'asr:1234', 'Resource allowances saved. unknown diagnostic', ''])
def test_unknown_is_not_rewritten(raw):
    assert task_text('uk', raw) == raw
    assert task_text('xx', raw) == raw

@pytest.mark.parametrize('completed,total,live,uk,en', [
    (0, 5, True, 'виконано: 0 з 5 (файли); активне резервування', '0 of 5 files; live reservation'),
    (5, 5, False, 'виконано: 5 з 5 (файли); поточний стан невідомий', '5 of 5 files; live state unknown'),
    (2, None, None, 'виконано: 2 (файли); загальна кількість невідома; поточний стан невідомий', '2 files; total unknown; live state unknown'),
    (None, 5, None, 'перебіг невідомий (файли); поточний стан невідомий', 'progress unknown (files); live state unknown'),
])
def test_operation_row(completed, total, live, uk, en):
    from types import SimpleNamespace
    try:
        from carr_library.ui.operations_labels import operation_row
    except ModuleNotFoundError as exc:
        if exc.name != 'carr_library':
            raise
        from operations_labels import operation_row
    row = SimpleNamespace(kind='asr', id='1234', status='running', unit='files',
                          completed=completed, total=total, live=live)
    before = vars(row).copy()
    assert operation_row('uk', row) == 'транскрипція: 1234; виконується; ' + uk
    assert operation_row('en', row) == 'asr: 1234; running; ' + en
    assert vars(row) == before


def test_future_operation_codes_are_visible():
    from types import SimpleNamespace
    try:
        from carr_library.ui.operations_labels import operation_row
    except ModuleNotFoundError as exc:
        if exc.name != 'carr_library':
            raise
        from operations_labels import operation_row
    row = SimpleNamespace(kind='future_kind', id='abcdef', status='future_state',
                          unit='future_unit', completed=None, total=None, live=None)
    assert 'future_kind: abcdef; future_state; перебіг невідомий (future_unit)' in operation_row('uk', row)
