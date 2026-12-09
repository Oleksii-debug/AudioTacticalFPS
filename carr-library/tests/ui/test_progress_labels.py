from types import SimpleNamespace
import pytest
from carr_library.ui.progress_labels import caption, progress_text, elapsed_text


def event(**changes):
    values = dict(title='Import Ω', state='running', percent=50, completed=2,
                  total=4, unit='files', phase='', message='', total_changed_reason='',
                  eta_seconds=None, text='Canonical English event.')
    values.update(changes)
    return SimpleNamespace(**values)


@pytest.mark.parametrize('state, expected', [('running','Робота триває'), ('paused','Призупинено'),
    ('complete','Завершено'), ('failed','Помилка'), ('cancelled','Скасовано')])
def test_states(state, expected):
    assert expected in progress_text(event(state=state), 'uk')


def test_english_uses_existing_format():
    assert progress_text(event(), 'en') == 'Canonical English event.'


def test_idle_and_error():
    assert progress_text(None, 'uk', 'device failure') == 'Немає активної операції. device failure'
    assert progress_text(None, 'uk') == 'Немає активної операції.'


def test_known_work():
    assert progress_text(event(), 'uk') == 'Import Ω; Робота триває; 50%; 2 з 4 файлів.'


def test_unknown_work():
    text = progress_text(event(total=None, percent=None), 'uk')
    assert 'Загальний обсяг невідомий' in text and 'Виконано: 2 файлів' in text and '%' not in text


def test_unknown_unit_preserved():
    assert '2 з 4 Ω-units' in progress_text(event(unit='Ω-units'), 'uk')


def test_raw_diagnostics_preserved_without_duplication():
    text = progress_text(event(phase='detail Ω', message='detail Ω'), 'uk', 'device error')
    assert text.count('detail Ω') == 1 and text.endswith('device error')


def test_distinct_message_and_phase():
    assert 'phase; message' in progress_text(event(phase='phase', message='message'), 'uk')


def test_changed_total_and_eta():
    text = progress_text(event(total_changed_reason='changed Ω', eta_seconds=2.2), 'uk')
    assert 'Обсяг змінено: changed Ω' in text and '3 с' in text


def test_measured_99_not_promoted():
    assert '99%' in progress_text(event(percent=99), 'uk')


def test_cancel_wait_is_not_completion():
    text = progress_text(event(phase='Stopping; waiting for the service result or saved checkpoint.'), 'uk')
    assert 'Зупинення' in text and 'Робота триває' in text


@pytest.mark.parametrize('language, expected', [('en','Cancel'),('uk','Скасувати')])
def test_button_caption(language, expected):
    assert caption(language, 'Cancel') == expected


def test_unknown_caption_unchanged():
    assert caption('uk', 'Voice-ID: Ω') == 'Voice-ID: Ω'


def test_elapsed():
    assert elapsed_text('uk', 7) == ' Минуло секунд: 7.'
    assert elapsed_text('en', 7) == ' Elapsed 7 seconds.'
