"""Locale changes presentation, not job identity, result, or raw diagnostic."""
from types import SimpleNamespace

import pytest
from tests.ui.test_res13_job_control_state import frame, setup


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('title', ['Importing books', 'External job {name} / 漢字'])
@pytest.mark.parametrize('scenario', ['busy', 'submit', 'success', 'service-error', 'display-error', 'observer-error'])
def test_job_status_templates_preserve_external_values(frame, language, title, scenario):
    value, queued, future, reports, done, failed = frame
    setup(value, 15, False)
    value.ui_language = language
    expected_title = 'Імпортування книжок' if language == 'uk' and title == 'Importing books' else title
    error = OSError('raw {diagnostic} / Кирилиця / 漢字')
    def reject(*args, **kwargs):
        raise error
    if scenario == 'busy':
        value.working = True
    elif scenario == 'submit':
        value.executor.submit = reject
    elif scenario == 'observer-error':
        value.operation_progress = SimpleNamespace(start=reject)
    callback = reject if scenario == 'display-error' else done.append
    value.run_job(title, lambda: 'result', callback, failed.append)
    if scenario == 'busy':
        assert reports == ['Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».' if language == 'uk'
                           else 'An operation is already running. Wait or choose Cancel current operation.']
        assert not queued and not done and not failed
        return
    assert reports[0] == expected_title + '…'
    if scenario != 'submit':
        if scenario == 'service-error':
            future.set_exception(error)
        else:
            future.set_result('result')
        queued.pop()()
    suffix = {
        'submit': 'не вдалося розпочати: ' + str(error) if language == 'uk' else 'could not start: ' + str(error),
        'success': 'завершено.' if language == 'uk' else 'complete.',
        'service-error': str(error),
        'display-error': ('результат отримано, але не вдалося його показати: ' if language == 'uk' else 'result returned, but its display failed: ') + str(error),
        'observer-error': ('отримано результат. Повідомлення про перебіг недоступні.' if language == 'uk'
                           else 'result returned. Progress reporting is unavailable.'),
    }[scenario]
    assert reports[-1] == expected_title + ': ' + suffix
    assert done == (['result'] if scenario in ('success', 'observer-error') else [])
    assert failed == ([error] if scenario in ('submit', 'service-error', 'display-error') else [])


@pytest.mark.parametrize('initial_language', ['en', 'uk'])
@pytest.mark.parametrize('terminal_language', ['en', 'uk'])
@pytest.mark.parametrize('state,percent,total,completed,uk_state', [
    ('complete', 100, 4, 4, 'Завершено'),
    ('cancelled', None, 4, 2, 'Скасовано'),
    ('paused', None, None, 2, 'Призупинено'),
    ('failed', None, 4, 1, 'Помилка'),
])
def test_terminal_status_reuses_localized_measured_progress(frame, initial_language, terminal_language,
                                                          state, percent, total, completed, uk_state):
    value, queued, future, reports, done, failed = frame
    setup(value, 15, True)
    value.ui_language = initial_language
    outcome = SimpleNamespace(title='Importing books', state=state, percent=percent, total=total,
                              completed=completed, unit='files', phase='', message='raw {detail}',
                              total_changed_reason='', eta_seconds=None, text='English terminal event')
    value.operation_progress.finish_result = lambda *a, **k: outcome
    value.run_job('Importing books', lambda: 'result', done.append, failed.append)
    value.ui_language = terminal_language
    future.set_result('result')
    queued.pop()()
    if terminal_language == 'en':
        assert reports[-1] == outcome.text
    else:
        measured = '100%' if percent == 100 else 'Загальний обсяг невідомий'
        count = f'{completed} з {total} файлів' if total is not None else f'Виконано: {completed} файлів'
        assert reports[-1] == f'Імпортування книжок; {uk_state}; {measured}; {count}; raw {{detail}}.'
    assert done == ['result'] and not failed
