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


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('segments', [False, True])
@pytest.mark.parametrize('decision', ['apply', 'cancel-review', 'cancel-confirmation'])
def test_numbered_dialogue_review_preserves_rejection_identity_and_localized_names(
        monkeypatch, tmp_path, locale, segments, decision):
    """Portable UI contract: named controls, numbered rejection, focus and cancellation."""
    from carr_library.ui import research_actions
    source = ('“Ready?” asked Alice. “Yes!” said Bob.' if segments
              else '“Ready?” asked Alice.\n“Yes!” said Bob.')
    controller = audio_studio.StudioController(private_root=tmp_path / 'library')
    controller.new(source)
    proposal = controller.dialogue_suggestions()
    assert len(proposal.turns) == 2
    assert (proposal.turns[0].line == proposal.turns[1].line) is segments
    # Explicit reporting clauses supply editable review names, without
    # promoting the generic detection role or approving any suggestion.
    assert tuple(turn.suggested_role for turn in proposal.turns) == ('Dialogue', 'Dialogue')
    assert tuple(turn.review_role for turn in proposal.turns) == ('Alice', 'Bob')
    dialog, events = harness(locale, controller)
    dialog.busy = False
    dialog._script_dirty = False
    dialog._show_text = lambda heading, value: events.append(('preview', heading, value))
    controls, labels = [], []

    class Control:
        def __init__(self, parent, *, value, style):
            self.value, self.style, self.name = value, style, None
            controls.append(self)

        def SetName(self, value):
            self.name = value

        def SetFocus(self):
            events.append(('review-focus', self))

        def GetValue(self):
            return self.value

    class ReviewDialog:
        def __init__(self, *args, **kwargs):
            self.buttons = {i: _StockButton() for i in (1, 2)}

        def CreateStdDialogButtonSizer(self, flags):
            assert flags == 3
            return object()

        def FindWindow(self, identity):
            return self.buttons.get(identity)

        def SetSizer(self, sizer):
            pass

        def SetEscapeId(self, value):
            events.append(('escape', value))

        def ShowModal(self):
            _assert_stock_buttons(self.buttons, locale)
            assert ('review-focus', controls[0]) in events
            assert controls[0].style & 8
            assert not controls[1].style & 8
            assert controls[1].value == '1: Alice\n2: Bob'
            controls[1].value = '1: Actor A\n2:'
            return 2 if decision == 'cancel-review' else 1

        def Destroy(self):
            events.append(('destroy-review',))

    def static_text(parent, *, label):
        labels.append(label)
        return object()

    def confirm(*args):
        events.append(('confirm',))
        return 1 if decision == 'cancel-confirmation' else 0

    dialog.wx = SimpleNamespace(
        Dialog=ReviewDialog, BoxSizer=lambda *args: SimpleNamespace(Add=lambda *args: None),
        StaticText=static_text, TextCtrl=Control,
        DEFAULT_DIALOG_STYLE=1, RESIZE_BORDER=2, VERTICAL=1, ALL=2,
        EXPAND=4, TE_MULTILINE=16, TE_READONLY=8, OK=1, CANCEL=2,
        ID_OK=1, ID_CANCEL=2)
    monkeypatch.setattr(research_actions, 'NativeDialogs',
                        lambda: SimpleNamespace(choose=confirm))
    audio_studio.AudioStudioDialog.review_dialogue(dialog)

    if locale == 'en':
        noun = 'segment' if segments else 'line'
        expected = [
            f'Source {noun}s and suggested roles; literary dashes do not identify a speaker.',
            f'One role per numbered source {noun}. Leave the text after the colon empty to keep its original narration.',
        ]
    else:
        expected = [
            ('Фрагменти' if segments else 'Рядки') + ' джерела й запропоновані ролі; літературне тире не визначає мовця.',
            ('Одна роль на пронумерований фрагмент джерела.' if segments
             else 'Одна роль на пронумерований рядок.') + ' Залиште після двокрапки порожньо, щоб зберегти початкову начитку.',
        ]
    assert labels == [control.name for control in controls] == expected
    assert ('escape', 2) in events and ('destroy-review',) in events
    assert controller.draft.source_text == source
    previews = [entry for entry in events if entry[0] == 'preview']
    if decision == 'cancel-review':
        assert not previews and ('confirm',) not in events
    else:
        assert len(previews) == 1 and ('confirm',) in events
        assert 'Actor A: Ready?' in previews[0][2]
        assert 'Narrator: ' + proposal.turns[1].raw.strip() in previews[0][2]
    if decision == 'apply':
        assert controller.script == previews[0][2]
        assert ('refresh',) in events
        assert any(entry[0] == 'message' and entry[2] == {'focus': True}
                   for entry in events)
    else:
        assert controller.script == source
        assert ('refresh',) not in events
        assert not any(entry[0] == 'message' for entry in events)



class _StockButton:
    def __init__(self):
        # A stock OS-language caption is not the selected application language.
        self.label = 'System default'
        self.name = 'System default'

    def SetLabel(self, label):
        self.label = label

    def SetName(self, name):
        self.name = name


def _assert_stock_buttons(buttons, locale):
    expected = (('&OK', 'OK'), ('&Cancel', 'Cancel')) if locale == 'en' else (
        ('Гаразд (&O)', 'Гаразд'), ('Скасувати (&C)', 'Скасувати'))
    assert tuple((buttons[i].label, buttons[i].name) for i in (1, 2)) == expected


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('accept', [False, True])
def test_output_format_stock_buttons_follow_selected_ui_and_preserve_modal_result(locale, accept):
    from carr_library.audio.models import FORMATS
    previous = {'output_format': FORMATS[0], 'export_stems': True, 'sample_rate': 44100}
    changes, controls = [], []
    controller = SimpleNamespace(source_reference=None, output_settings=previous,
                                 configure=lambda **kw: changes.append(kw))
    dialog, events = harness(locale, controller)
    dialog._changed = lambda: events.append(('changed',))
    dialog.plan_text = SimpleNamespace(ChangeValue=lambda text: events.append(('plan', text)))

    class Choice:
        def __init__(self, parent, *, choices):
            self.choices = choices
            self.selection = None
            controls.append(self)

        def SetName(self, name):
            self.name = name

        def SetSelection(self, selection):
            self.selection = selection

        def GetSelection(self):
            return self.selection

        def SetFocus(self):
            events.append(('choice-focus', self))

    class OutputDialog:
        def __init__(self, *args, **kwargs):
            self.buttons = {i: _StockButton() for i in (1, 2)}

        def CreateStdDialogButtonSizer(self, flags):
            assert flags == 3
            return object()

        def FindWindow(self, identity):
            return self.buttons.get(identity)

        def SetSizerAndFit(self, sizer):
            # The translated label must be present before calculating layout.
            _assert_stock_buttons(self.buttons, locale)

        def SetEscapeId(self, identity):
            assert identity == 2

        def ShowModal(self):
            assert ('choice-focus', controls[0]) in events
            assert controls[0].selection == 1
            assert controls[1].selection == 1
            assert [control.name for control in controls] == (
                ['Audio output format', 'Separate WAV stems'] if locale == 'en' else
                [studio_text('uk', 'Audio output format'), studio_text('uk', 'Separate WAV stems')])
            controls[0].selection = 0
            controls[1].selection = 2
            return 1 if accept else 2

        def Destroy(self):
            events.append(('destroy-output',))

    dialog.wx = SimpleNamespace(
        Dialog=OutputDialog, BoxSizer=lambda *args: SimpleNamespace(Add=lambda *args: None),
        StaticText=lambda *args, **kwargs: object(), Choice=Choice,
        VERTICAL=1, ALL=2, LEFT=4, RIGHT=8, TOP=16, EXPAND=32,
        OK=1, CANCEL=2, ID_OK=1, ID_CANCEL=2)
    audio_studio.AudioStudioDialog.choose_audio_output(dialog)
    assert ('destroy-output',) in events
    assert controller.output_settings == previous
    if accept:
        assert changes == [{'output_options': {'export_stems': False, 'sample_rate': 44100}}]
        assert ('changed',) in events and ('plan', '') in events
    else:
        assert not changes and ('changed',) not in events


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('route', ['project', 'restore', 'voice', 'receipt'])
@pytest.mark.parametrize('accept', [False, True])
def test_stock_chooser_labels_preserve_cancel_and_dispatch(monkeypatch, tmp_path, locale, route, accept):
    from carr_library.ui import speech_preparation
    from carr_library.ui import omnivoice_toolkit_dialog
    from carr_library.audio import backup
    chosen, destroyed = [], []
    project_path = tmp_path / 'project.json'
    receipt_path = tmp_path / 'book.epub'
    private_root = tmp_path / 'private'
    controller = SimpleNamespace(
        private_root=private_root,
        open=lambda path: chosen.append(('project', path)),
        publication_receipts=lambda **kw: [{'id': 'r1', 'format': 'epub', 'status': 'complete'}],
        verify_publication=lambda identity, path, **kw: (
            chosen.append(('receipt', identity, path)) or {'id': identity, 'output': str(path)}))
    dialog, events = harness(locale, controller)
    dialog.busy = False
    dialog._unsaved = lambda: True
    dialog._stop_for_project_change = lambda: True
    dialog.plan_text = SimpleNamespace(ChangeValue=lambda text: None)
    monkeypatch.setattr(audio_studio, 'ManagedProjects',
                        lambda root: SimpleNamespace(projects=lambda: [('Project', project_path)]))
    monkeypatch.setattr(omnivoice_toolkit_dialog, 'show_toolkit_setup',
                        lambda owner, *, continued: chosen.append(('voice', owner, continued)))
    monkeypatch.setattr(speech_preparation, 'choose_kx47_installation',
                        lambda *args: pytest.fail('Unexpected voice runtime selection'))
    monkeypatch.setattr(backup, 'restore_project',
                        lambda snapshot, destination, **kw: (
                            chosen.append(('restore', snapshot, destination))
                            or {'project_file': project_path, 'directory': destination}))

    class StockChooser:
        def __init__(self, *args, **kwargs):
            self.buttons = {i: _StockButton() for i in (1, 2)}

        def FindWindow(self, identity):
            return self.buttons.get(identity)

        def ShowModal(self):
            _assert_stock_buttons(self.buttons, locale)
            return 1 if accept else 2

        def GetSelection(self):
            assert accept
            return 5 if route == 'voice' else 0

        def GetValue(self):
            assert accept
            return 'restored'

        def Destroy(self):
            destroyed.append('stock')

    class FilePicker:
        def __init__(self, *args, **kwargs):
            assert route == 'restore' or (route == 'receipt' and accept)

        def ShowModal(self):
            return 1

        def GetPath(self):
            return str(tmp_path / 'snapshot.zip' if route == 'restore' else receipt_path)

        def Destroy(self):
            destroyed.append('file')

    class DirectoryPicker(FilePicker):
        def GetPath(self):
            return str(tmp_path)

    dialog.wx = SimpleNamespace(
        SingleChoiceDialog=StockChooser, TextEntryDialog=StockChooser,
        FileDialog=FilePicker, DirDialog=DirectoryPicker,
        ID_OK=1, ID_CANCEL=2, FD_OPEN=4, FD_FILE_MUST_EXIST=8,
        DD_DEFAULT_STYLE=16, DD_DIR_MUST_EXIST=32)
    method = {'project': 'open_library', 'restore': 'restore',
              'voice': 'kx47_voice', 'receipt': 'verify_book'}[route]
    getattr(audio_studio.AudioStudioDialog, method)(dialog)
    assert destroyed.count('stock') == 1
    if not accept:
        assert not chosen
    elif route == 'project':
        assert chosen == [('project', project_path)]
    elif route == 'restore':
        assert chosen == [('restore', tmp_path / 'snapshot.zip', tmp_path / 'restored'),
                          ('project', project_path)]
    elif route == 'voice':
        assert chosen == [('voice', dialog, True)]
    else:
        assert chosen == [('receipt', 'r1', receipt_path)]


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('decision', ['yes', 'no', 'cancel'])
def test_omnivoice_toolkit_permission_is_localized_and_decline_never_dispatches(
        monkeypatch, tmp_path, locale, decision):
    from carr_library.ui import omnivoice_toolkit_dialog as toolkit

    library = tmp_path / 'library'
    library.mkdir()
    dialog, events = harness(locale, SimpleNamespace(private_root=library))
    dialog.busy = False
    # Source contract only: no model assets, setup execution or native GUI.
    selected = iter([tmp_path / 'runtime.zip', tmp_path / 'model.gguf',
                     tmp_path / 'tokenizer.gguf'])
    destroyed = []
    queued = []
    monkeypatch.setattr(toolkit.NativeDialogs, 'fields',
                        lambda *args, **kw: {'folder': 'toolkit'})
    monkeypatch.setattr(toolkit.setup, 'prepare',
                        lambda *args, **kw: pytest.fail('No asset preparation in this test'))
    dialog._run = lambda label, work, done: queued.append((label, work, done))

    class Picker:
        def __init__(self, *args, **kwargs):
            self.path = next(selected)

        def ShowModal(self):
            return 1

        def GetPath(self):
            return str(self.path)

        def Destroy(self):
            destroyed.append('file')

    class ParentPicker(Picker):
        def __init__(self, *args, **kwargs):
            self.path = tmp_path

        def Destroy(self):
            destroyed.append('parent')

    class Consent:
        def __init__(self, parent, message, caption, style):
            assert parent is dialog.dialog
            assert style == (8 | 16 | 32)
            assert message == (
                'Confirm personal, noncommercial use of the selected OmniVoice model files.'
                if locale == 'en' else
                'Підтвердьте особисте некомерційне використання вибраних файлів моделей OmniVoice.')
            assert caption == (
                'OmniVoice model permission' if locale == 'en' else
                'Дозвіл на використання моделі OmniVoice')
            self.labels = None

        def SetYesNoLabels(self, yes, no):
            self.labels = (yes, no)

        def ShowModal(self):
            assert self.labels == (
                ('&Yes, I confirm', '&No, I do not confirm') if locale == 'en' else
                ('Так, підтверджую (&Y)', 'Ні, не підтверджую (&N)'))
            return {'yes': 2, 'no': 3, 'cancel': 4}[decision]

        def Destroy(self):
            destroyed.append('consent')

    dialog.wx = SimpleNamespace(
        FileDialog=Picker, DirDialog=ParentPicker, MessageDialog=Consent,
        ID_OK=1, ID_YES=2, ID_NO=3, ID_CANCEL=4, FD_OPEN=1,
        FD_FILE_MUST_EXIST=2, DD_DIR_MUST_EXIST=4,
        YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32)
    toolkit.show_toolkit_setup(dialog)

    assert destroyed == ['file', 'file', 'file', 'parent', 'consent']
    assert [entry[0] for entry in queued] == (
        ['Preparing local OmniVoice files'] if decision == 'yes' else [])
    assert not (tmp_path / 'toolkit').exists()
    assert not list(library.iterdir())


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('stage', [
    'file0', 'file0-destroy', 'file1', 'file1-destroy', 'file2', 'file2-destroy',
    'fields', 'parent', 'parent-destroy', 'consent', 'consent-destroy',
])
@pytest.mark.parametrize('signal', [
    'cancelled', 'close_pending', 'closed', 'busy', 'window', 'window-deleting',
    'controller', 'library', 'job',
])
def test_omnivoice_toolkit_abandoned_modal_chain_never_dispatches(
        monkeypatch, tmp_path, locale, stage, signal):
    from carr_library.ui import omnivoice_toolkit_dialog as toolkit

    root = tmp_path / 'library'
    root.mkdir()
    dialog, _ = harness(locale, SimpleNamespace(private_root=root))
    dialog.busy = False
    dialog._job_token = object()
    deleting = [False]
    dialog.dialog = SimpleNamespace(IsBeingDeleted=lambda: deleting[0])
    visited = []
    selected = iter([tmp_path / 'runtime.zip', tmp_path / 'model.gguf',
                     tmp_path / 'tokenizer.gguf'])
    sequence = iter(['file0', 'file1', 'file2'])

    def step(name):
        visited.append(name)
        if name != stage:
            return
        if signal == 'cancelled':
            dialog.cancelled.set()
        elif signal == 'window':
            dialog.dialog = object()
        elif signal == 'window-deleting':
            deleting[0] = True
        elif signal == 'controller':
            # Replacing the controller with the same root also loses authority.
            dialog.controller = SimpleNamespace(private_root=root)
        elif signal == 'library':
            dialog.controller.private_root = tmp_path / 'other-library'
        elif signal == 'job':
            dialog._job_token = object()
        else:
            setattr(dialog, signal, True)

    def modal(name, result, **extra):
        def show():
            step(name)
            return result
        return SimpleNamespace(ShowModal=show, Destroy=lambda: step(name + '-destroy'),
                               **extra)

    def file(*args, **kwargs):
        name, path = next(sequence), next(selected)
        return modal(name, 1, GetPath=lambda: str(path))

    def fields(*args, **kwargs):
        step('fields')
        return {'folder': 'toolkit'}

    dialog.wx = SimpleNamespace(
        FileDialog=file,
        DirDialog=lambda *args, **kwargs: modal('parent', 1, GetPath=lambda: str(tmp_path)),
        MessageDialog=lambda *args, **kwargs: modal(
            'consent', 2, SetYesNoLabels=lambda yes, no: None),
        ID_OK=1, ID_YES=2, FD_OPEN=1, FD_FILE_MUST_EXIST=2, DD_DIR_MUST_EXIST=4,
        YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32)
    monkeypatch.setattr(toolkit.NativeDialogs, 'fields', fields)
    monkeypatch.setattr(toolkit.setup, 'prepare',
                        lambda *args, **kwargs: pytest.fail('Abandoned selection prepared assets'))
    dialog._run = lambda *args, **kwargs: pytest.fail('Abandoned selection dispatched a worker')
    toolkit.show_toolkit_setup(dialog)

    order = ['file0', 'file0-destroy', 'file1', 'file1-destroy',
             'file2', 'file2-destroy', 'fields', 'parent', 'parent-destroy',
             'consent', 'consent-destroy']
    end = order.index(stage)
    if stage in ('file0', 'file1', 'file2', 'parent', 'consent'):
        end += 1
    assert visited == order[:end + 1]
    assert not (tmp_path / 'toolkit').exists()
    assert not list(root.iterdir())
