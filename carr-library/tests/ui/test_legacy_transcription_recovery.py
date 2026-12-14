"""Current modal/session contracts; native control acceptance remains separate."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import legacy_transcription as ui
from carr_library.transcription_receipt import DEFAULT_SETTINGS
from tests.ui.test_transcription_dialog import view_fixture


def row():
    return dict(reference=dict(kind='archive', archive='a' * 64, job='b' * 32),
        title='Earlier project', recorded_status='complete', source_count=2, result_count=1,
        sources=[dict(id='1' * 32, name='Original.wav', bytes=40, has_result=True, has_edit=True),
                 dict(id='2' * 32, name='Pending.wav', bytes=30, has_result=False, has_edit=False)],
        historical=True)


def choices(monkeypatch, *answers):
    remaining = iter(answers)
    calls = []
    def choose(view, title, explanation, labels, *, multiple=False):
        view.session.guard()
        calls.append((title, tuple(labels), multiple))
        return next(remaining)
    monkeypatch.setattr(ui, '_choice', choose)
    return calls


def prepared():
    return dict(id='c' * 32, definition=dict(id='c' * 32, title='Recovered',
        settings=dict(DEFAULT_SETTINGS), runtime_manifest_sha256='d' * 64,
        inputs=[dict(relative='original.wav', path='inputs/root-0/original.wav', bytes=40)]),
        warning=None, historical_source=True)


def test_historical_listing_does_not_capture_or_activate_old_runtime(tmp_path, monkeypatch):
    view, finish = view_fixture(tmp_path)
    choices(monkeypatch, 0)
    listed = Mock(return_value=())
    retained = Mock(side_effect=AssertionError('No automatic live capture.'))
    monkeypatch.setattr(ui.recovery, 'jobs', listed)
    monkeypatch.setattr(ui.recovery, 'retain_live', retained)
    view.historical()
    assert not listed.called and view.session.busy
    finish()
    listed.assert_called_once()
    retained.assert_not_called()
    assert 'No retained' in view.status.value and view.service.calls == []


def test_explicit_capture_and_selected_import_use_current_worker_boundary(tmp_path, monkeypatch):
    view, finish = view_fixture(tmp_path)
    view.manifest_path = str(tmp_path / 'reviewed-manifest.json')
    chosen = choices(monkeypatch, 1, 0, 3, (1,))
    retained = Mock()
    monkeypatch.setattr(ui.recovery, 'retain_live', retained)
    monkeypatch.setattr(ui.recovery, 'jobs', Mock(return_value=(row(),)))
    imported = Mock(return_value=prepared())
    monkeypatch.setattr(ui.recovery, 'import_as_new', imported)
    view.historical()
    retained.assert_not_called()
    finish()
    retained.assert_called_once()
    imported.assert_not_called()
    assert view.session.busy and view.session.kind == 'historical-prepare'
    finish()
    args, kwargs = imported.call_args
    assert args[0] is view.service and args[1] == row()['reference']
    assert args[2] == ('2' * 32,)
    assert str(args[3]) == view.manifest_path and args[4] == dict(DEFAULT_SETTINGS)
    assert kwargs['title'] == 'Synthetic job'
    assert view.current_job == 'c' * 32 and view.definition is not None
    assert view.buttons['start'].enabled and view.service.calls == []
    assert chosen[-1][2] is True


def test_old_completion_never_substitutes_for_current_runtime_selection(tmp_path, monkeypatch):
    view, finish = view_fixture(tmp_path)
    choices(monkeypatch, 0, 0, 3)
    monkeypatch.setattr(ui.recovery, 'jobs', Mock(return_value=(row(),)))
    imported = Mock()
    monkeypatch.setattr(ui.recovery, 'import_as_new', imported)
    view.historical()
    finish()
    imported.assert_not_called()
    assert view.current_job is None and 'reviewed runtime' in view.status.value
    assert not view.buttons['start'].enabled


def test_committed_import_with_unreadable_definition_requires_explicit_reopen(tmp_path, monkeypatch):
    view, finish = view_fixture(tmp_path)
    view.manifest_path = str(tmp_path / 'reviewed.json')
    choices(monkeypatch, 0, 0, 3, (0,))
    monkeypatch.setattr(ui.recovery, 'jobs', Mock(return_value=(row(),)))
    result = dict(id='c' * 32, definition=None, historical_source=True,
                  warning='The new job was prepared; reopen its definition.')
    monkeypatch.setattr(ui.recovery, 'import_as_new', Mock(return_value=result))
    view.historical()
    finish()
    finish()
    assert 'c' * 32 in view.status.value and 'Refresh saved jobs' in view.status.value
    assert view.current_job is None and view.definition is None
    assert not view.buttons['start'].enabled and view.service.calls == []


def test_newer_library_blocks_historical_picker_callback(tmp_path, monkeypatch):
    view, finish = view_fixture(tmp_path)
    selected = choices(monkeypatch, 0)
    def changed(*args, **kwargs):
        view.frame.library = SimpleNamespace(root=tmp_path / 'other')
        return (row(),)
    monkeypatch.setattr(ui.recovery, 'jobs', changed)
    view.historical()
    finish()
    assert len(selected) == 1 and view.session.closed
    assert view.current_job is None and view.service.calls == []


def test_cancelled_historical_choice_keeps_current_draft_controls(tmp_path, monkeypatch):
    view, _ = view_fixture(tmp_path)
    view.sources = ('unsaved.wav',)
    view.title.ChangeValue('Current unfinished draft')
    choices(monkeypatch, None)
    jobs = Mock()
    monkeypatch.setattr(ui.recovery, 'jobs', jobs)
    view.historical()
    assert view.sources == ('unsaved.wav',) and view.title.GetValue() == 'Current unfinished draft'
    jobs.assert_not_called()


def test_close_waits_for_historical_copy_and_ignores_late_result(tmp_path, monkeypatch):
    view, finish = view_fixture(tmp_path)
    selected = choices(monkeypatch, 1)
    def cancelled(*args, **kwargs):
        assert kwargs['cancelled']()
        raise InterruptedError('Historical copy stopped at its byte boundary.')
    monkeypatch.setattr(ui.recovery, 'retain_live', cancelled)
    view.historical()
    assert view.session.request_close() is False
    finish()
    assert view.session.closed and len(selected) == 1
    assert view.current_job is None and view.service.calls == []


def test_only_accepted_sources_are_offered_for_historical_reading(tmp_path, monkeypatch):
    view, finish = view_fixture(tmp_path)
    view.dialog = object()
    selected = choices(monkeypatch, 0, 0, 0, 0)
    monkeypatch.setattr(ui.recovery, 'jobs', Mock(return_value=(row(),)))
    project = object()
    reader = Mock(return_value=project)
    monkeypatch.setattr(ui.recovery, 'reading_copy', reader)
    opened = Mock()
    monkeypatch.setattr('carr_library.ui.narration_editor.open_narration_editor', opened)
    view.historical()
    finish()
    assert selected[-1][1] == ('Original.wav',)
    finish()
    assert reader.call_args.args[2] == '1' * 32
    assert reader.call_args.kwargs['edited'] is False
    assert opened.call_args.args[2] is project
    assert view.service.calls == []



def test_historical_uk_listing_and_empty_result(tmp_path, monkeypatch):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = 'uk'
    chosen = choices(monkeypatch, 0)
    monkeypatch.setattr(ui.recovery, 'jobs', Mock(return_value=()))
    view.historical()
    assert chosen[0][0] == 'Попередні проєкти транскрипції'
    assert chosen[0][1][0] == 'Відкрити збережені історичні проєкти'
    finish()
    assert view.status.value.startswith('Збережених попередніх проєктів транскрипції не знайдено.')


def test_historical_uk_review_preserves_raw_titles_and_status(tmp_path, monkeypatch):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = 'uk'
    chosen = choices(monkeypatch, 0, 0, None)
    record = row()
    record['title'] = 'Project {title} & Ω'
    monkeypatch.setattr(ui.recovery, 'jobs', Mock(return_value=(record,)))
    view.historical()
    finish()
    assert chosen[1][0] == 'Вибір попередньої транскрипції'
    assert chosen[1][1] == ('Project {title} & Ω — зафіксований стан complete — збережених джерел: 2',)
    assert chosen[2][1][3] == 'Підготувати вибрані джерела як нове поточне завдання'
    assert view.service.calls == []


def test_historical_uk_prepare_warning_keeps_identity_and_review_gate(tmp_path, monkeypatch):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = 'uk'
    view.manifest_path = str(tmp_path / 'reviewed.json')
    chosen = choices(monkeypatch, 0, 0, 3, (0,))
    record = row()
    record['sources'][0]['name'] = 'Original {1} & Ω.wav'
    monkeypatch.setattr(ui.recovery, 'jobs', Mock(return_value=(record,)))
    warning = 'Raw warning {path} & Ω'
    imported = Mock(return_value=dict(id='c' * 32, definition=None, historical_source=True, warning=warning))
    monkeypatch.setattr(ui.recovery, 'import_as_new', imported)
    view.historical()
    finish()
    assert chosen[-1][1][0] == 'Original {1} & Ω.wav — 40 байтів'
    finish()
    assert 'c' * 32 in view.status.value and warning in view.status.value
    assert 'Оновіть збережені завдання' in view.status.value
    assert not view.buttons['start'].enabled
    assert imported.call_args.args[2] == ('1' * 32,)


def test_historical_templates_and_canonical_progress_titles():
    from string import Formatter
    from carr_library.ui.progress_labels import caption
    fields = lambda value: sorted(key for _, key, _, _ in Formatter().parse(value) if key is not None)
    for english, ukrainian in ui._LABELS.items():
        assert fields(english) == fields(ukrainian)
    for title in ["Reading earlier transcription projects","Verifying the saved historical transcript","Preparing selected historical originals as a new job","Exporting the accepted historical output"]:
        assert caption('en', title) == title
        assert caption('uk', title) != title


@pytest.mark.parametrize('language, expected', [
    ('en', 'Choose a value for Speech task.'),
    ('uk', 'Виберіть значення параметра «Завдання обробки мовлення».'),
])
def test_historical_prepare_invalid_typed_choice_is_localized(tmp_path, monkeypatch, language, expected):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = language
    view.manifest_path = str(tmp_path / 'reviewed.json')
    view.fields['task'].SetSelection(-1)
    choices(monkeypatch, 0, 0, 3)
    monkeypatch.setattr(ui.recovery, 'jobs', Mock(return_value=(row(),)))
    imported = Mock()
    monkeypatch.setattr(ui.recovery, 'import_as_new', imported)
    view.historical()
    finish()
    assert expected in view.status.value
    imported.assert_not_called()
    assert view.current_job is None and not view.buttons['start'].enabled


_LINK_EN = ('The new job was prepared. Reopen it by its ID to review the definition; '
            'the historical recovery link could not be confirmed. The original archive is retained.')
_LINK_UK = ('Нове завдання підготовлено. Повторно відкрийте його за ідентифікатором для перегляду визначення; '
            'зв’язок з історичним відновленням не вдалося підтвердити. Оригінальний архів збережено.')
_CLEAN_EN = 'The prepared job is retained; private temporary input cleanup needs attention.'
_CLEAN_UK = 'Підготовлене завдання збережено; очищення приватних тимчасових джерел потребує уваги.'
_RAW = 'Unknown warning {path} & Ω'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('readable', [False, True])
@pytest.mark.parametrize('english, ukrainian', [
    (_LINK_EN, _LINK_UK),
    (_CLEAN_EN, _CLEAN_UK),
    (_LINK_EN + ' ' + _CLEAN_EN, _LINK_UK + ' ' + _CLEAN_UK),
    (_RAW, _RAW),
])
def test_historical_prepare_exact_warnings_and_review_gate(
        tmp_path, monkeypatch, language, readable, english, ukrainian):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = language
    view.manifest_path = str(tmp_path / 'reviewed.json')
    choices(monkeypatch, 0, 0, 3, (0,))
    monkeypatch.setattr(ui.recovery, 'jobs', Mock(return_value=(row(),)))
    result = prepared()
    if not readable:
        result['definition'] = None
    result['warning'] = english
    imported = Mock(return_value=result)
    monkeypatch.setattr(ui.recovery, 'import_as_new', imported)
    view.historical()
    finish()
    finish()
    expected = ukrainian if language == 'uk' else english
    assert expected in view.status.value
    if ukrainian != english and language == 'uk':
        assert english not in view.status.value
    assert result['id'] in view.status.value and result['warning'] == english
    assert (view.current_job == result['id']) is readable
    assert view.buttons['start'].enabled is readable
    if not readable:
        assert ('Оновіть збережені завдання' if language == 'uk' else 'Refresh saved jobs') in view.status.value
    assert view.service.calls == []
    assert imported.call_args.args[2] == ('1' * 32,)
