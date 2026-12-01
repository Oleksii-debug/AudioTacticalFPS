"""Real shared caption modules; no wx/NVDA claims."""
import pytest
from carr_library.ui.operations_labels import task_text
from carr_library.ui.progress_labels import caption, progress_text
from types import SimpleNamespace


TITLES = [
    ('Loading tasks and allowances', 'Завантаження завдань і лімітів'),
    ('Saving local resource allowances', 'Збереження локальних лімітів ресурсів'),
    ('Requesting pause', 'Запит на призупинення'),
    ('Requesting cancel', 'Запит на скасування'),
]
MESSAGES = [
    ('The task-view request was cancelled. Saved jobs remain unchanged.', 'Запит вікна завдань скасовано. Збережені завдання не змінено.'),
    ('The resource coordinator is busy. Retry after its current short update finishes.', 'Координатор ресурсів зайнятий. Повторіть після завершення поточного оновлення.'),
    ('The new allowances conflict with active reservations. Existing reservations remain active.', 'Нові ліміти конфліктують з активними резервуваннями. Наявні резервування залишаються активними.'),
    ('The task view could not complete this request. Review the original workflow and retry.', 'Не вдалося виконати запит вікна завдань. Перевірте початковий процес і повторіть.'),
]


@pytest.mark.parametrize('canonical,uk', TITLES)
@pytest.mark.parametrize('language', ['uk', 'en'])
def test_job_title_agrees_with_existing_task_status(canonical, uk, language):
    expected = uk if language == 'uk' else canonical
    assert caption(language, canonical) == expected
    assert task_text(language, canonical + '…') == expected + '…'


@pytest.mark.parametrize('canonical,uk', MESSAGES)
@pytest.mark.parametrize('language', ['uk', 'en'])
def test_worker_error_matches_task_dialog(canonical, uk, language):
    expected = uk if language == 'uk' else canonical
    assert caption(language, canonical) == task_text(language, canonical) == expected


@pytest.mark.parametrize('value', ['raw {error}', 'C:/Шлях/α.txt', 'codec [E123]', '', None, 12])
@pytest.mark.parametrize('language', ['uk', 'en'])
def test_unknown_diagnostic_preserved(value, language):
    assert caption(language, value) == value


@pytest.mark.parametrize('title,uk_title', TITLES)
@pytest.mark.parametrize('message,uk_message', MESSAGES)
@pytest.mark.parametrize('language', ['uk', 'en'])
def test_current_language_used_for_progress_events(title, uk_title, message, uk_message, language):
    event = SimpleNamespace(title=title, state='failed', percent=50, total=2, completed=1,
                            unit='checkpoints', phase='', message=message, total_changed_reason='',
                            eta_seconds=None, text=title + '; 1 of 2 checkpoints; ' + message)
    result = progress_text(event, language)
    assert (uk_title if language == 'uk' else title) in result
    assert (uk_message if language == 'uk' else message) in result

    assert ('контрольних точок' if language == 'uk' else 'checkpoints') in result
