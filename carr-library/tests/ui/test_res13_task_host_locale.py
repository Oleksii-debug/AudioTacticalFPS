"""Exercise the shared host's actual terminal-report method using its existing fixture."""
import pytest
from test_res13_job_control_state import frame, setup
from test_res13_task_progress_locale import TITLES, MESSAGES


@pytest.mark.parametrize('title,uk_title', TITLES)
@pytest.mark.parametrize('message,uk_message', MESSAGES + [('raw {diagnostic} / Кирилиця / 漢字', 'raw {diagnostic} / Кирилиця / 漢字')])
@pytest.mark.parametrize('initial_language', ['en', 'uk'])
@pytest.mark.parametrize('terminal_language', ['en', 'uk'])
@pytest.mark.parametrize('progress', [False, True])
def test_host_terminal_uses_current_language(frame, title, uk_title, message, uk_message,
                                             initial_language, terminal_language, progress):
    value, queued, future, reports, done, failed = frame
    setup(value, 15, progress)
    value.ui_language = initial_language
    value.run_job(title, lambda: 'result', done.append, failed.append)
    assert reports[0] == (uk_title if initial_language == 'uk' else title) + '…'
    value.ui_language = terminal_language
    error = RuntimeError(message)
    future.set_exception(error)
    queued.pop()()
    expected_title = uk_title if terminal_language == 'uk' else title
    expected_message = uk_message if terminal_language == 'uk' else message
    assert reports[-1] == f'{expected_title}: {expected_message}'
    assert not value.working and not done and failed == [error]
