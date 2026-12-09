"""Closing-frame queries and locale-dependent progress numeric input."""
from types import SimpleNamespace
import pytest
from carr_library.ui import operation_progress as op


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('state', ['closed', 'closing', 'closes_in_tick', 'closing_in_tick', 'live'])
def test_read_status_never_focuses_closing_frame(monkeypatch, language, state):
    p = object.__new__(op.OperationProgress)
    reports, ticks = [], []
    p.frame = SimpleNamespace(ui_language=language, _closing=state == 'closing', report=reports.append)
    p.closed = state == 'closed'
    p.reporter = None
    p._started = None
    p.notifications = SimpleNamespace(error='')
    monkeypatch.setattr(op, 'progress_text', lambda value, locale: locale)
    def tick():
        ticks.append(True)
        if state == 'closes_in_tick': p.closed = True
        if state == 'closing_in_tick': p.frame._closing = True
    p.tick = tick
    p.read_status()
    assert reports == ([language] if state == 'live' else [])
    assert len(ticks) == (0 if state in ('closed', 'closing') else 1)


@pytest.mark.parametrize('language,value,expected', [
    ('en', '0.5', .5), ('en', ' 120 ', 120), ('en', '0', 0), ('en', '1', 1),
    ('uk', '0,5', .5), ('uk', '0.5', .5), ('uk', ' 120 ', 120), ('uk', '1,0', 1),
])
def test_valid_numbers_preserve_existing_locale_semantics(language, value, expected):
    assert op._parse_progress_number(value, language, 'error') == expected


@pytest.mark.parametrize('language,value', [('en', '0,5'), ('en', ''), ('en', 'abc'),
    ('uk', ''), ('uk', 'abc'), ('uk', '1,2,3'), ('uk', '1.2,3'), ('en', '—'), ('uk', '—')])
@pytest.mark.parametrize('error', ['Enter a valid notification interval.', 'Enter a valid notification volume.'])
def test_invalid_numbers_return_stable_localizable_error(language, value, error):
    with pytest.raises(ValueError) as raised:
        op._parse_progress_number(value, language, error)
    assert str(raised.value) == error


@pytest.mark.parametrize('message,expected', [
    ('Enter a valid notification interval.', 'Введіть коректний інтервал повідомлень.'),
    ('Enter a valid notification volume.', 'Введіть коректну гучність повідомлень.'),
    ('Choose Off, Beep, Speech, or Beep and Speech.', 'Виберіть «Вимкнено», «Сигнал», «Мовлення» або «Сигнал і мовлення».'),
    ('Notification interval must be between 0.5 and 120.', 'Інтервал повідомлень має бути від 0,5 до 120 секунд.'),
    ('Notification volume must be between 0 and 1.', 'Гучність повідомлень має бути від 0 до 1.'),
    ('Progress voice identity must be bounded, readable single-line text.', 'Ідентифікатор голосу повідомлень має бути обмеженим за довжиною читабельним однорядковим текстом.'),
    ('Select one verified local voice and its notification language.', 'Виберіть один перевірений локальний голос і мову повідомлень.'),
    ('Invalid progress voice selection.', 'Некоректний вибір голосу повідомлень.'),
    ('Choose an explicit local voice before enabling progress speech.', 'Явно виберіть локальний голос перед увімкненням мовленнєвих повідомлень.'),
    ('Use validated progress preferences.', 'Використовуйте перевірені налаштування повідомлень.'),
    ('Synthetic device error — 123', 'Synthetic device error — 123'),
])
@pytest.mark.parametrize('language', ['uk', 'en'])
def test_progress_validation_labels_preserve_external_diagnostics(message, expected, language):
    from carr_library.ui.progress_labels import caption
    assert caption(language, message) == (expected if language == 'uk' else message)
