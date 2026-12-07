"""Source contracts for bilingual schedule review; no wx or job execution."""
from types import SimpleNamespace

import pytest

from carr_library.ui.assistant_schedule import (
    _UK, _SCHEDULE_MESSAGE_UK, schedule_row_text, schedule_detail_text, plan_text,
)
from carr_library.ui.studio_dialog_language import dialog_translator


STATES = [
    ('pending', 'очікує запуску'),
    ('dispatching', 'спробу допущено до запуску'),
    ('queued', 'у черзі'),
    ('running', 'виконується'),
    ('complete', 'завершено'),
    ('attention', 'потребує уваги'),
    ('disabled', 'вимкнено'),
    ('paused', 'призупинено'),
    ('cancelled', 'скасовано'),
    ('failed', 'помилка'),
]
MESSAGES = [
    ('This schedule was restored or moved. Review and submit a new plan in the current library.',
     'Цей розклад відновлено або перенесено. Перегляньте й подайте новий план у поточній бібліотеці.'),
    ('A scheduled attempt has no settled completion. Review the saved job and use ordinary Resume; '
     'it will not be dispatched again automatically.',
     'Завершення запланованої спроби не підтверджено. Перегляньте збережене завдання й скористайтеся звичайною командою «Продовжити»; '
     'автоматичного повторного запуску не буде.'),
    ('Disabled by an explicit local action.', 'Вимкнено явною локальною дією.'),
    ('The approved start window expired. Nothing was run; review a new time explicitly.',
     'Затверджене вікно запуску минуло. Нічого не запускалося; явно перегляньте новий час.'),
    ('A single scheduled attempt was admitted; completion is not yet confirmed.',
     'Дозволено одну заплановану спробу; завершення ще не підтверджено.'),
    ('Ordinary explicit Run/Resume took ownership; this slot will not run automatically.',
     'Керування передано явній звичайній команді «Запустити/Продовжити»; цей розклад автоматично не запуститься.'),
    ('The UTC clock moved backwards after admission. The job result is retained; review before any new schedule.',
     'Після дозволу запуску годинник UTC переведено назад. Результат завдання збережено; перегляньте його перед новим плануванням.'),
    ('The existing assistant verified all scheduled operations.',
     'Наявний асистент перевірив усі заплановані операції.'),
    ('The single scheduled attempt stopped or failed. Review the saved job and use ordinary Resume.',
     'Єдина запланована спроба зупинилася або завершилася помилкою. Перегляньте збережене завдання й скористайтеся звичайною командою «Продовжити».'),
]


def translators(language):
    owner = SimpleNamespace(ui_language=language)
    parent = SimpleNamespace(GetParent=lambda: owner)
    return dialog_translator(parent, _UK), dialog_translator(parent, _SCHEDULE_MESSAGE_UK)


def view(**values):
    row = dict(id='job-{literal}-日本語', state='pending', job_status='queued',
               due='2026-12-07T12:00:00+00:00', expires='2026-12-07T13:00:00+00:00',
               plan_sha256='a'*64, schedule_sha256='b'*64, message='', local_binding_valid=True)
    row.update(values)
    return SimpleNamespace(**row)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('state,uk', STATES)
@pytest.mark.parametrize('armed', [False, True])
def test_row_state_and_arming(language, state, uk, armed):
    tr, _ = translators(language)
    item = view(state=state)
    before = vars(item).copy()
    ids = {item.id} if armed else {'other'}
    if language == 'uk':
        expected = f'{item.id}; {uk}; початок {item.due}; ' + (
            'запуск дозволено в цьому вікні' if armed else 'запуск не дозволено')
    else:
        expected = f'{item.id}; {state}; due {item.due}; ' + (
            'armed in this window' if armed else 'not armed')
    assert schedule_row_text(item, ids, tr) == expected
    assert vars(item) == before


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('state,uk', STATES)
def test_detail_state_and_journal(language, state, uk):
    tr, message_tr = translators(language)
    item = view(state=state, job_status=state)
    shown = plan_text({'title': 'literal {pending} & 日本語'})
    before = vars(item).copy()
    detail = schedule_detail_text(item, shown, tr, message_tr)
    expected = f'Стан: {uk}; журнал: {uk}' if language == 'uk' else f'State: {state}; journal: {state}'
    assert detail.splitlines()[1] == expected
    for literal in (item.id, item.due, item.expires, item.plan_sha256, item.schedule_sha256):
        assert literal in detail
    assert detail.endswith('\n\n' + shown)
    assert vars(item) == before


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('message,uk', MESSAGES)
def test_exact_durable_review_messages(language, message, uk):
    tr, message_tr = translators(language)
    item = view(message=message)
    shown = plan_text({'text': message})
    detail = schedule_detail_text(item, shown, tr, message_tr)
    assert detail.split('\n\n', 1)[0].splitlines()[-1] == (uk if language == 'uk' else message)
    assert detail.endswith('\n\n' + shown)
    assert item.message == message


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('message', ['', 'queued', 'unknown {id} & C:\\test\\шлях 日本語',
                                     'Disabled by an explicit local action. extra'])
def test_unknown_diagnostic_is_literal(language, message):
    tr, message_tr = translators(language)
    item = view(message=message)
    shown = '{}'
    detail = schedule_detail_text(item, shown, tr, message_tr)
    assert detail.endswith('\n' + message + '\n\n' + shown)


def test_unknown_state_remains_visible():
    tr, message_tr = translators('uk')
    item = view(state='new-state', job_status='new-journal')
    assert '; new-state; ' in schedule_row_text(item, set(), tr)
    assert 'Стан: new-state; журнал: new-journal' in schedule_detail_text(item, '{}', tr, message_tr)
