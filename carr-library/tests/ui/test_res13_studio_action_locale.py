"""RES-13 portable action contracts; fake GUI/services, not native or export proof."""
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.ui import audio_studio, audio_markers, audio_clips, audio_publication
from carr_library.ui.progress_labels import caption
from carr_library.ui.studio_labels import studio_text


def harness(locale, controller):
    events = []
    dialog = SimpleNamespace(
        parent=SimpleNamespace(ui_language=locale), dialog=object(), controller=controller,
        closed=False, close_pending=False, cancelled=Event(),
        _capture=lambda: None, _refresh_text=lambda: events.append(('refresh',)),
        script=SimpleNamespace(SetFocus=lambda: events.append(('script-focus',))),
        _message=lambda text, **kw: events.append(('message', text, kw)),
        _error=lambda exc: pytest.fail(str(exc)),
    )

    def run(label, action, done, **kwargs):
        events.append(('canonical-job', label))
        done(action())
    dialog._run = run
    return dialog, events


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('changed', [True, False])
def test_marker_action_preserves_job_id_and_localizes_result(monkeypatch, locale, changed):
    editor = SimpleNamespace(plan=object(), fingerprint='exact')
    request = {'action': 'edit', 'marker_id': 'мітка'}
    result = {'marker_id': 'мітка'}
    controller = SimpleNamespace(
        draft=object(), marker_snapshot=lambda: 'snapshot',
        marker_editor=lambda snapshot, **kw: editor,
        _assert_marker_snapshot=lambda value: None,
        prepare_marker_edit=lambda given, value, **kw: result,
        accept_marker_edit=lambda value: changed)
    monkeypatch.setattr(audio_markers, 'show_marker_editor', lambda *args, **kw: request)
    dialog, events = harness(locale, controller)
    audio_studio.AudioStudioDialog.edit_markers(dialog)
    assert dialog._selected_marker_id == 'мітка'
    assert [v[1] for v in events if v[0] == 'canonical-job'] == [
        'Reading current scene markers', 'Applying the scene marker edit']
    expected = ({
        ('en', True): 'Scene marker updated. Save the project to keep it.',
        ('en', False): 'The scene marker is unchanged.',
        ('uk', True): 'Мітку сцени оновлено. Збережіть проєкт, щоб залишити зміни.',
        ('uk', False): 'Мітка сцени не змінилася.',
    })[locale, changed]
    assert ('message', expected, {'focus': True}) in events


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('copied', [True, False])
def test_clip_result_preserves_canonical_request_and_focus(monkeypatch, locale, copied):
    editor = SimpleNamespace(plan=object(), fingerprint='exact')
    request = {'action': 'copy' if copied else 'edit', 'clip_id': 'clip-one'}
    result = {'clip_id': 'clip-one', **({'clipboard': object()} if copied else {'script': 'Оригінал'})}
    accepted = []
    controller = SimpleNamespace(
        draft=object(), clip_snapshot=lambda: 'snapshot',
        clip_editor=lambda value: editor, _assert_clip_snapshot=lambda value: None,
        prepare_clip_edit=lambda given, value, **kw: result,
        accept_clip_edit=lambda value: accepted.append(value))
    monkeypatch.setattr(audio_clips, 'show_clip_editor', lambda *args, **kw: request)
    dialog, events = harness(locale, controller)
    audio_studio.AudioStudioDialog.edit_clips(dialog)
    assert accepted == [result] and dialog._selected_clip_id == 'clip-one'
    assert ('script-focus',) in events
    assert [v[1] for v in events if v[0] == 'canonical-job'] == [
        'Reading chapter clip settings', 'Retaining and checking the clip edit']
    expected = ({
        ('en', True): 'Clip copied. Choose a chapter and Start, then Paste clip.',
        ('en', False): 'Clip edit applied to the draft. Undo keeps the previous script; save and render to update the master.',
        ('uk', True): 'Кліп скопійовано. Виберіть главу й початкову позицію, потім вставте кліп.',
        ('uk', False): 'Зміни кліпу застосовано до чернетки. Скасування відновлює попередній сценарій; збережіть і відрендерте проєкт, щоб оновити майстер.',
    })[locale, copied]
    assert ('message', expected, {'focus': True}) in events


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('kind', ['epub', 'daisy-2.02'])
def test_publication_metadata_and_receipt_remain_verbatim(monkeypatch, tmp_path, locale, kind):
    from carr_library.research import export_file
    filename = 'Книга {1}&.epub' if kind == 'epub' else 'Книга {1}&.zip'
    path = Path(filename)
    published = []
    approval = SimpleNamespace(require_absent=True)
    options = {'language': 'sk-SK', 'creator': 'Автор {A}&'}
    if kind == 'daisy-2.02':
        options['publisher'] = 'Видавець'
    record = {'output': str(path), 'id': 'receipt-{1}&', 'cleanup_warning': 'External {warning}&'}

    def publish(path, **kw):
        published.append((path, kw))
        return record

    controller = audio_studio.StudioController(private_root=tmp_path / 'library')
    controller.new('Exact literal source', title='Reviewed book')
    controller.language = 'sk-SK'
    controller.publish_book = publish
    dialog, events = harness(locale, controller)
    monkeypatch.setattr(audio_publication, 'show_publication_options',
                        lambda *args, **kw: options)
    monkeypatch.setattr(export_file, 'capture_export_destination', lambda *args, **kw: approval)
    def picker(parent, title, **kwargs):
        events.append(('picker', title, kwargs))
        return SimpleNamespace(ShowModal=lambda: 1, GetPath=lambda: str(path),
                               Destroy=lambda: events.append(('destroy-picker',)))
    dialog.wx = SimpleNamespace(FileDialog=picker, FD_SAVE=2, ID_OK=1)
    audio_studio.AudioStudioDialog.export_book(dialog, kind)
    assert len(published) == 1
    saved, kw = published[0]
    assert saved == path and kw['approval'] is approval and kw['book_format'] == kind
    assert all(kw[key] == value for key, value in options.items())
    assert ('canonical-job', 'Verifying and publishing the completed audiobook') in events
    title = next(v[1] for v in events if v[0] == 'picker')
    assert title == ('Виберіть нову назву файла синхронізованої аудіокнижки'
                     if locale == 'uk' else 'Choose a new synchronized audiobook filename')
    message = next(v[1] for v in events if v[0] == 'message')
    assert message.startswith('Синхронізовану аудіокнижку збережено й перевірено.'
                              if locale == 'uk' else 'Synchronized audiobook saved and verified.')
    assert record['output'] in message and record['id'] in message
    assert message.endswith(record['cleanup_warning'])
    assert ('destroy-picker',) in events


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('allowed', [True, False])
def test_reading_copy_requires_existing_approval(monkeypatch, locale, allowed):
    exported = []
    path = Path('Original {A}&.txt')
    approval = object()
    controller = SimpleNamespace(private_root=Path('library'),
        export_reading_copy=lambda *args, **kwargs: exported.append((args, kwargs)))
    dialog, events = harness(locale, controller)
    def choose(title, **kw):
        events.append(('file', title, kw))
        return path
    dialog._file = choose
    monkeypatch.setattr(audio_studio, 'approve_export_destination',
                        lambda *args, **kw: approval if allowed else None)
    audio_studio.AudioStudioDialog.export_copy(dialog)
    assert ('file', 'Експортувати окрему копію для читання' if locale == 'uk'
            else 'Export separate reading copy', {'save': True, 'text': True}) in events
    if allowed:
        assert exported == [((path,), {'overwrite': True, 'approval': approval})]
        expected = ('Копію для читання експортовано. Оригінальні джерела й цитати не змінено.'
                    if locale == 'uk' else 'Reading copy exported. Original sources and quotations are unchanged.')
        assert ('message', expected, {'focus': True}) in events
    else:
        assert exported == [] and not any(v[0] == 'message' for v in events)


@pytest.mark.parametrize('key', [
    'Applying the scene marker edit', 'Reading current scene markers',
    'Preparing selected clip preview', 'Retaining and checking the clip edit',
    'Reading chapter clip settings', 'Verifying and publishing the completed audiobook',
])
def test_progress_caption_agrees_with_studio_without_changing_canonical_key(key):
    assert caption('en', key) == studio_text('en', key) == key
    assert caption('uk', key) == studio_text('uk', key) != key


def test_known_error_localizes_and_unknown_error_keeps_diagnostics():
    dialog, events = harness('uk', None)
    audio_studio.AudioStudioDialog._error(dialog,
        FileExistsError('Choose a new audiobook filename. Existing books are not overwritten.'))
    audio_studio.AudioStudioDialog._error(dialog, ValueError('External {details}&'))
    assert events == [
        ('message', 'Виберіть нову назву файла аудіокнижки. Наявні книжки не перезаписуються.', {'focus': True}),
        ('message', 'External {details}&', {'focus': True}),
    ]
