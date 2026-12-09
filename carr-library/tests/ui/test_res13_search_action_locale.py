from threading import Event
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from carr_library.ui.federated_search import SearchCenter


@pytest.fixture(params=['en', 'uk'])
def state(request):
    lang = request.param
    c = object.__new__(SearchCenter)
    hit = NS(library_name='Бібліотека {topic} & A', workspace='id-1')
    topic = NS(name='Тема {library} & B', id='id-2', parent=None)
    c.frame = NS(ui_language=lang, cancel_event=Event())
    c.view = Mock()
    c.dialogs = Mock()
    c.service = Mock()
    c.epoch = 7
    c.selected = Mock(return_value=hit)
    c._same_result = Mock(return_value=True)
    c._cancelled = Mock(return_value=False)
    c._report_error = Mock(side_effect=lambda error: pytest.fail(str(error)))
    c.service.copy.return_value = 'Дослівно {text} & citation'
    c.service.topics.return_value = (topic,)
    c.dialogs.choose.return_value = 0
    c.dialogs.text.return_value = 'Нотатка {raw}'
    def job(title, operation, done, **kwargs):
        assert kwargs['epoch'] == 7 and kwargs['hit'] is hit
        done(operation())
    c._job = job
    return c, hit, topic, lang


@pytest.mark.parametrize('field', ['quote', 'citation'])
@pytest.mark.parametrize('persisted', [False, True])
def test_copy_localized_without_changing_payload(state, field, persisted):
    c, hit, _, lang = state
    c.view.copy_text.return_value = persisted
    c.copy(field)
    expected = ({'quote':'Цитату скопійовано з бібліотеки ', 'citation':'Бібліографічне посилання скопійовано з бібліотеки '}[field]
                if lang == 'uk' else field.capitalize()+' copied from ')
    expected += hit.library_name + '.'
    if not persisted:
        expected += (' Не закривайте застосунок, доки не вставите текст.' if lang == 'uk'
                     else ' Keep the application open while pasting.')
    c.view.report.assert_called_once_with(expected)
    c.view.copy_text.assert_called_once_with(c.service.copy.return_value)
    c.service.copy.assert_called_once_with(hit, field, cancelled=c._cancelled)
    c.view.focus_results.assert_called_once()


@pytest.mark.parametrize('outcome', ['save', 'late_cancel', 'no_topics', 'cancel_choice', 'cancel_note'])
def test_save_localized_without_changing_destination(state, outcome):
    c, hit, topic, lang = state
    if outcome == 'no_topics':
        c.service.topics.return_value = ()
    elif outcome == 'cancel_choice':
        c.dialogs.choose.return_value = None
    elif outcome == 'cancel_note':
        c.dialogs.text.return_value = None
    elif outcome == 'late_cancel':
        c.service.save_hit.side_effect = lambda *a, **k: c.frame.cancel_event.set()
    c.save()
    uk = lang == 'uk'
    if outcome == 'no_topics':
        expected = (f'У бібліотеці {hit.library_name} немає активних тем. Створіть тему в цій бібліотеці перед збереженням.' if uk
                    else f'No active topics in {hit.library_name}. Create a topic in that library before saving.')
        c.view.report.assert_called_once_with(expected, focus=True)
        c.dialogs.choose.assert_not_called()
    else:
        args = c.dialogs.choose.call_args.args
        assert args[1] == ('Зберегти цитату в темі' if uk else 'Save quotation to a topic')
        assert args[2] == (('Виберіть тему в бібліотеці джерела: ' if uk else 'Choose a topic in the source library: ') + hit.library_name)
        if outcome != 'cancel_choice':
            args = c.dialogs.text.call_args.args
            assert args[1] == ('Примітка до цитати' if uk else 'Quotation note')
            assert args[2] == (('Необов’язкова дослідницька примітка для ' if uk else 'Optional research note for ') + hit.library_name+' / '+topic.name)
        if outcome in ('cancel_choice', 'cancel_note'):
            c.view.report.assert_called_once_with('Збереження цитати скасовано.' if uk else 'Saving the quotation was cancelled.')
        else:
            expected = ('Цитату збережено в ' if uk else 'Quotation saved to ') + hit.library_name+' / '+topic.name+'.'
            if outcome == 'late_cancel':
                expected += (' Запит на скасування надійшов після завершення збереження.' if uk else ' Cancellation arrived after saving finished.')
            expected += (' Відкрийте або оновіть цю тему для перегляду.' if uk else ' Open or refresh that topic to view it.')
            c.view.report.assert_called_once_with(expected)
            c.service.save_hit.assert_called_once_with(hit, topic.id, c.dialogs.text.return_value, cancelled=c._cancelled)
        c.view.focus_results.assert_called_once()
    if outcome not in ('save','late_cancel'):
        c.service.save_hit.assert_not_called()
