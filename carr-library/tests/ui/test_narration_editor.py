from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.reader.narration import NarrationStore, PronunciationRule, new_project, revise
from carr_library.ui.narration_editor import NarrationController, _parse_rules, show_narration_projects


@pytest.fixture
def controller(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    return NarrationController(NarrationStore(root), new_project('Original', title='Reading copy'))


def test_pending_typing_is_one_revision_and_recovery_does_not_claim_manual_save(controller):
    for text in ['E', 'Ed', 'Edited']:
        controller.set_text(text)
        assert 'Recovery draft' in controller.autosave()
    assert len(controller.project.revisions) == 1
    draft, _ = controller.store.load(controller.project.id, draft=True)
    assert draft.current_text == 'Edited' and len(draft.revisions) == 2
    assert controller.dirty and controller.saved_digest is None
    assert 'project saved' in controller.save()
    assert not controller.dirty and len(controller.project.revisions) == 2
    assert controller.draft_digest is None


def test_failed_save_leaves_pending_text_and_dirty_state(controller, monkeypatch):
    controller.save()
    old_project = controller.project
    controller.set_text('Unsaved text')
    monkeypatch.setattr(controller.store, 'save', lambda *_a, **_k: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError, match='disk full'):
        controller.save()
    assert controller.project is old_project
    assert controller.pending_text == 'Unsaved text' and controller.dirty


def test_stale_writer_cannot_silently_overwrite_other_editor(controller):
    controller.save()
    other = NarrationController(controller.store, controller.project, expected_digest=controller.saved_digest)
    controller.set_text('First editor edit')
    controller.save()
    other.set_text('Second editor edit')
    with pytest.raises(ValueError, match='changed elsewhere'):
        other.save()
    assert other.pending_text == 'Second editor edit' and other.dirty
    assert other.store.load(other.project.id)[0].current_text == 'First editor edit'


def test_controller_undo_redo_and_transform_keep_source(controller):
    controller.set_text('Edited')
    controller.undo()
    assert controller.pending_text == 'Original'
    controller.redo()
    assert controller.pending_text == 'Edited'
    controller.apply('Prepared', label='Explicit normalization')
    assert controller.pending_text == 'Prepared' and controller.project.original_text == 'Original'


def test_save_as_new_identity_does_not_overwrite_prior_project(controller):
    controller.save()
    original_id = controller.project.id
    controller.set_text('New copy')
    controller.save_as('Second project')
    assert controller.project.id != original_id
    assert controller.store.load(original_id)[0].current_text == 'Original'
    assert controller.project.original_text == 'Original'
    assert controller.pending_text == 'New copy' and not controller.dirty


def test_revoked_guard_blocks_save_and_draft(controller):
    controller.guard = lambda: (_ for _ in ()).throw(ValueError('Source scope closed'))
    with pytest.raises(ValueError, match='scope closed'):
        controller.save()
    with pytest.raises(ValueError, match='scope closed'):
        controller.autosave()
    assert not (controller.store.root / 'narration-projects').exists()


@pytest.mark.parametrize('existing', [False, True], ids=['new', 'confirmed-existing'])
def test_narration_export_retains_destination_approval_across_candidate_preparation(
        controller, tmp_path, existing):
    from carr_library.ui.export_destination import approve_export_destination
    target = tmp_path / 'reading-copy.txt'
    if existing:
        target.write_bytes(b'Approved previous reading copy')
    approval = approve_export_destination(None, target, private_root=controller.store.root,
                                          confirm=lambda *_: True)
    controller.guard = lambda: target.write_bytes(b'Newer external reading copy')
    with pytest.raises(ValueError, match='destination changed'):
        controller.export(target, overwrite=True, approval=approval)
    assert target.read_bytes() == b'Newer external reading copy'
    assert controller.project.original_text == 'Original'


def test_programmatic_narration_new_export_keeps_file_created_during_preparation(controller, tmp_path):
    target = tmp_path / 'reading-copy.txt'
    controller.guard = lambda: target.write_bytes(b'Competing new reading copy')
    with pytest.raises((ValueError, FileExistsError)):
        controller.export(target)
    assert target.read_bytes() == b'Competing new reading copy'


def test_dictionary_interchange_rejects_unexpected_fields_and_duplicates():
    assert _parse_rules('[{"written":"a","spoken":"b"}]') == (PronunciationRule('a', 'b'),)
    for invalid in ['{}', '[null]', '[{"written":"a","spoken":"b","execute":"shell"}]',
                    '[{"written":"a","spoken":"b"},{"written":"a","spoken":"c"}]']:
        with pytest.raises(ValueError):
            _parse_rules(invalid)


class Dialogs:
    def __init__(self, choices):
        self.choices = iter(choices)
        self.messages = []

    def choose(self, *args):
        self.messages.append(args)
        return next(self.choices)

    def show(self, *args):
        self.messages.append(args)


def test_project_picker_explicitly_recovers_draft_and_preserves_saved_lease(controller, monkeypatch):
    import carr_library.ui.narration_editor as ui
    controller.save()
    saved_digest = controller.saved_digest
    controller.set_text('Recovered words')
    controller.autosave()
    captured = {}
    monkeypatch.setattr(ui, 'open_narration_editor',
                        lambda parent, store, project, **kwargs: captured.update(project=project, **kwargs))
    show_narration_projects(None, controller.store, dialogs=Dialogs([0, 0]))
    assert captured['project'].current_text == 'Recovered words'
    assert captured['expected_digest'] == saved_digest
    assert captured['draft_digest'] == controller.draft_digest


def test_picker_can_choose_last_saved_text_or_cancel_without_deleting_recovery(controller, monkeypatch):
    import carr_library.ui.narration_editor as ui
    controller.save()
    controller.set_text('Draft')
    controller.autosave()
    captured = []
    monkeypatch.setattr(ui, 'open_narration_editor', lambda *args, **kwargs: captured.append(args[2]))
    show_narration_projects(None, controller.store, dialogs=Dialogs([0, 1]))
    assert captured[0].current_text == 'Original'
    show_narration_projects(None, controller.store, dialogs=Dialogs([0, 2]))
    assert len(captured) == 1
    assert controller.store.load(controller.project.id, draft=True)[0].current_text == 'Draft'


def test_draft_only_project_recovery_and_no_saved_project_message(controller, monkeypatch):
    import carr_library.ui.narration_editor as ui
    dialogs = Dialogs([])
    assert show_narration_projects(None, controller.store, dialogs=dialogs) is None
    assert 'no saved' in dialogs.messages[0][-1]
    controller.set_text('Draft only')
    controller.autosave()
    captured = {}
    monkeypatch.setattr(ui, 'open_narration_editor',
                        lambda parent, store, project, **kwargs: captured.update(project=project, **kwargs))
    show_narration_projects(None, controller.store, dialogs=Dialogs([0, 0]))
    assert captured['expected_digest'] is None
    assert captured['project'].current_text == 'Draft only'


@pytest.mark.parametrize('tamper_draft', [False, True])
def test_picker_rechecks_loaded_project_and_recovery_source_workspace(controller, monkeypatch, tamper_draft):
    from dataclasses import replace
    import carr_library.ui.narration_editor as ui
    from carr_library.reader.narration import text_digest
    from carr_library.reader.reading_state import ReadingLocation
    location = ReadingLocation('a', 'edition', 'revision', 'logical_segment', 1,
                               text_digest('Original'), '0' * 64)
    source = new_project('Original', source_location=location)
    controller.store.save(source)
    if tamper_draft:
        controller.store.save(source, draft=True)
    real_load = controller.store.load

    def changed_load(project_id, *, draft=False):
        project, digest = real_load(project_id, draft=draft)
        if draft == tamper_draft:
            project = replace(project, source_location=replace(project.source_location, workspace='b'))
        return project, digest

    class ChangedAfterList(Dialogs):
        def choose(self, *args):
            monkeypatch.setattr(controller.store, 'load', changed_load)
            return 0

    monkeypatch.setattr(ui, 'open_narration_editor', lambda *a, **k: pytest.fail('Cross-library project displayed'))
    with pytest.raises(ValueError, match='different library'):
        show_narration_projects(None, controller.store, workspace='a', dialogs=ChangedAfterList([]))


def test_picker_without_library_only_exposes_independent_authored_projects(controller, monkeypatch):
    import carr_library.ui.narration_editor as ui
    from carr_library.reader.narration import text_digest
    from carr_library.reader.reading_state import ReadingLocation
    source = new_project('Source text', title='Private source copy', source_location=ReadingLocation(
        'archived-library', 'edition', 'revision', 'logical_segment', 1,
        text_digest('Source text'), '0' * 64))
    controller.store.save(source)
    controller.save()
    captured = []
    dialogs = Dialogs([0])
    monkeypatch.setattr(ui, 'open_narration_editor', lambda *args, **kwargs: captured.append(args[2]))
    show_narration_projects(None, controller.store, dialogs=dialogs)
    assert [project.id for project in captured] == [controller.project.id]
    assert 'Private source copy' not in str(dialogs.messages)


def test_save_to_studio_keeps_original_derivative_and_exact_saved_provenance(tmp_path):
    from dataclasses import asdict
    from hashlib import sha256
    from carr_library.application import LibraryApp
    from carr_library.reader.narration import encode_project
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.ui.audio_studio import StudioController

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Reading')
    original = '# Heading\r\nDate: 2026-11-26\r\n[pause 2]\r\nExact source.'
    book = app.add_text(workspace, 'Book', original)
    page = ReadingDesk(app, workspace, book['edition']).page(1)
    controller = NarrationController(NarrationStore(app.root),
        new_project(page.raw_text, title='Prepared reading', source_location=page.location))
    current = original.replace('Exact source.', 'Explicit reading derivative.')
    controller.set_text(current)
    studio = controller.prepare_audio_studio()
    project, digest = controller.store.load(controller.project.id)
    assert project == controller.project and digest == controller.saved_digest
    assert digest == sha256(encode_project(project)).hexdigest()
    assert studio.draft.source_text == original and studio.script == current
    assert studio.input_kind == 'narration'
    reference = studio.source_reference
    assert reference['project_id'] == project.id
    assert reference['revision'] == project.revisions[project.cursor].number == 1
    assert reference['project_sha256'] == digest
    assert reference['original_sha256'] == project.original_sha256
    assert reference['reading_sha256'] == sha256(current.encode()).hexdigest()
    assert reference['source_location'] == asdict(page.location)
    plan = studio.plan()
    assert plan.original_script == current
    assert all(type(event).__name__ == 'Line' for scene in plan.scenes for event in scene.events)
    assert '# Heading' in ''.join(event.text for scene in plan.scenes for event in scene.events)
    assert '[pause 2]' in ''.join(event.text for scene in plan.scenes for event in scene.events)
    saved_studio = tmp_path / 'audio-project.json'
    studio.save(saved_studio)
    reopened = StudioController(private_root=app.root).open(saved_studio)
    assert reopened.source_reference == reference
    assert reopened.draft.source_text == original and reopened.script == current
    reopened.edit_script('Audio-only follow-up')
    reopened.save()
    assert controller.store.load(project.id) == (project, digest)
    assert ReadingDesk(app, workspace, book['edition']).page(1).raw_text == original


def test_studio_handoff_requires_successful_save_and_current_scope(controller):
    from unittest.mock import Mock
    factory = Mock()
    controller.save()
    other = NarrationController(controller.store, controller.project, expected_digest=controller.saved_digest)
    controller.set_text('Newer saved text')
    controller.save()
    other.set_text('Stale text')
    with pytest.raises(ValueError, match='changed elsewhere'):
        other.prepare_audio_studio(controller_factory=factory)
    factory.assert_not_called()
    controller.guard = lambda: (_ for _ in ()).throw(ValueError('Source scope closed'))
    with pytest.raises(ValueError, match='scope closed'):
        controller.prepare_audio_studio(controller_factory=factory)
    factory.assert_not_called()


@pytest.mark.parametrize('save_all', [False, True])
@pytest.mark.parametrize('edited', [False, True])
def test_native_multiline_normalization_only_enters_saved_text_after_an_edit(tmp_path, monkeypatch, edited, save_all):
    """Drive actual editor callbacks with a control that displays CRLF as LF."""
    import itertools
    import sys
    from hashlib import sha256
    from carr_library.ui.narration_editor import open_narration_editor

    identifiers, queue = itertools.count(1), []
    original = 'Exact original.\r\nДругий рядок.\r\n'
    displayed = original.replace('\r\n', '\n')

    class Window:
        def __init__(self, *args, value='', style=0, **kwargs):
            self.value, self.style = value.replace('\r\n', '\n'), style
            self.handlers, self.identity = {}, next(identifiers)
            self.enabled = True
        def Bind(self, event, callback, *args, **kwargs):
            self.handlers[event] = callback
        def Enable(self, value=True):
            self.enabled = bool(value)
        def IsEnabled(self):
            return self.enabled
        def GetId(self):
            return self.identity
        def GetValue(self):
            return self.value
        def ChangeValue(self, value):
            self.value = value.replace('\r\n', '\n')
        def SetValue(self, value):
            self.ChangeValue(value)
            self.handlers['text'](SimpleNamespace(Skip=lambda: None))
        def GetWindowStyleFlag(self):
            return self.style
        def SetWindowStyleFlag(self, style):
            self.style = style
        def ShowModal(self):
            while queue:
                queue.pop(0)()
            return 1
        def __getattr__(self, name):
            if name in ('SetName', 'SetMinSize', 'SetInsertionPoint', 'SetFocus', 'SetTitle',
                        'SetAcceleratorTable', 'SetSizer', 'SetEscapeId', 'EndModal', 'Destroy'):
                return lambda *args: None
            raise AttributeError(name)

    class Sizer:
        def __init__(self, *args):
            pass
        def Add(self, *args, **kwargs):
            pass

    class Timer:
        def __init__(self, *args):
            pass
        def StartOnce(self, *args):
            pass
        def Stop(self):
            pass

    constants = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
                 'LEFT', 'RIGHT', 'TOP', 'BOTTOM', 'ALL', 'EXPAND', 'TE_MULTILINE',
                 'TE_READONLY', 'TE_PROCESS_TAB', 'ACCEL_CTRL', 'ACCEL_SHIFT', 'ACCEL_ALT',
                 'ACCEL_NORMAL', 'WXK_F3')
    wx = SimpleNamespace(**{name: 1 << index for index, name in enumerate(constants)},
        Dialog=Window, TextCtrl=Window, StaticText=Window, Button=Window,
        BoxSizer=Sizer, WrapSizer=Sizer, Timer=Timer, ID_OK=1,
        EVT_BUTTON='button', EVT_MENU='menu', EVT_TIMER='timer', EVT_CLOSE='close', EVT_TEXT='text',
        EVT_WINDOW_DESTROY='destroy', EVT_SYS_COLOUR_CHANGED='system-colour',
        AcceleratorTable=lambda rows: rows, CallAfter=lambda fn, *args: queue.append(lambda: fn(*args)))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    root = tmp_path / 'library'
    root.mkdir()
    store, project = NarrationStore(root), new_project(original)
    captured = []

    def studio_factory(parent, studio):
        captured.append(studio)
        return SimpleNamespace(show=lambda: studio.edit_script('Audio-only edit'))

    def ready(dialog, controller, controls):
        assert controls['editor'].GetValue() == displayed
        assert controls['editor'].IsEnabled() and controls['save'].IsEnabled()
        assert controls['live_reading'].IsEnabled() and controls['close'].IsEnabled()
        assert controls['appearance'].IsEnabled()
        assert not controls['cancel_preview'].IsEnabled()
        dialog.handlers['timer'](None)
        assert store.load(project.id, draft=True)[0].current_text == original
        controls['save_all' if save_all else 'save'].handlers['button']()
        assert store.load(project.id)[0].current_text == original
        assert len(controller.project.revisions) == 1
        if edited:
            controls['editor'].SetValue(displayed + 'Explicit editor change.')
        controls['audio_studio'].handlers['button']()
        assert len(captured) == 1
        controls['close'].handlers['button']()

    result = open_narration_editor(None, store, project, dialogs=Dialogs([]),
                                   on_ready=ready, studio_factory=studio_factory)
    expected = displayed + 'Explicit editor change.' if edited else original
    assert result.original_text == original and result.current_text == expected
    assert store.load(project.id)[0] == result
    assert captured[0].draft.source_text == original
    assert captured[0].source_reference['reading_sha256'] == sha256(expected.encode()).hexdigest()


def _translation_editor_scene(tmp_path, monkeypatch, language, inspect_editor, *, dialogs=None):
    """Use the real reviewed Translation handler and the real editor constructor."""
    import importlib.util
    import sys
    from carr_library.assistant.translation_review import TranslationReadingDraft, job_digest
    from carr_library.reader.narration import encode_project, text_digest
    from carr_library.ui import narration_editor as ui

    fixture_path = Path(__file__).with_name('test_translation_locale.py')
    spec = importlib.util.spec_from_file_location('_narration_translation_locale_fixture', fixture_path)
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    open_workspace = fixture.open_workspace.__wrapped__(tmp_path, monkeypatch)
    real_editor = ui.open_narration_editor
    captured = SimpleNamespace(opened=[], prepared=[], pickers=[], failures=[])

    def inspect(view):
        wx, widget = view.wx, view.wx.Dialog
        new_constants = ('TE_PROCESS_TAB', 'ACCEL_CTRL', 'ACCEL_SHIFT', 'ACCEL_ALT',
            'ACCEL_NORMAL', 'WXK_F3', 'LEFT', 'RIGHT', 'TOP', 'BOTTOM',
            'EVT_TEXT', 'EVT_MENU', 'EVT_TIMER', 'ID_OK', 'ID_CANCEL', 'FD_OPEN',
            'FD_FILE_MUST_EXIST', 'FD_SAVE')
        for index, name in enumerate(new_constants):
            if not hasattr(wx, name):
                setattr(wx, name, 1 << (32 + index))
        original_init, original_show = widget.__init__, widget.ShowModal

        def initialize(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            self.style = kwargs.get('style', 0)
            self.position = 0

        def bind(self, event, callback, *args, **kwargs):
            key = (event, kwargs['id']) if 'id' in kwargs else event
            self.bindings[key] = callback

        def show(self):
            if self.title.startswith(('Reading copy — ', 'Копія для читання — ')):
                view.drain()
                return wx.ID_OK
            return original_show(self)

        def set_value(self, value):
            self.value = value
            if wx.EVT_TEXT in self.bindings:
                self.bindings[wx.EVT_TEXT](SimpleNamespace(Skip=lambda: None))

        def selection(self, *values):
            self.selection = values[0] if len(values) == 1 else tuple(values)

        replacements = dict(
            __init__=initialize, Bind=bind, ShowModal=show, SetValue=set_value,
            SetSelection=selection, SetLabel=lambda self, value: setattr(self, 'label', value),
            SetTitle=lambda self, value: setattr(self, 'title', value),
            GetName=lambda self: self.name, GetId=lambda self: id(self),
            GetWindowStyleFlag=lambda self: self.style,
            SetWindowStyleFlag=lambda self, value: setattr(self, 'style', value),
            IsEnabled=lambda self: self.enabled,
            SetMinSize=lambda *args: None, SetFocus=lambda self: setattr(self, 'focused', True),
            SetInsertionPoint=lambda self, value: setattr(self, 'position', value),
            GetInsertionPoint=lambda self: self.position,
            GetRange=lambda self, first, last: self.value[first:last],
            ShowPosition=lambda *args: None,
            SetAcceleratorTable=lambda self, rows: setattr(self, 'accelerators', rows),
            FindWindow=lambda self, identity: getattr(self, 'stock', {}).get(identity))
        for name, replacement in replacements.items():
            monkeypatch.setattr(widget, name, replacement, raising=False)

        class Timer:
            def __init__(self, *args):
                self.running = False
            def StartOnce(self, *args):
                self.running = True
            def Stop(self):
                self.running = False

        class Picker(widget):
            def __init__(self, parent, title, **kwargs):
                super().__init__(parent, title=title, **kwargs)
                self.wildcard = kwargs.get('wildcard')
                self.stock = {wx.ID_OK: widget(self, label='OK'),
                              wx.ID_CANCEL: widget(self, label='Cancel')}
                captured.pickers.append(self)
            def ShowModal(self):
                return wx.ID_CANCEL
            def GetPath(self):
                raise AssertionError('A cancelled picker must not supply a destination.')

        wx.Timer, wx.FileDialog = Timer, Picker
        wx.AcceleratorTable = lambda rows: rows
        button = fixture._finish_translation_for_review(view, language)
        original_calls = list(view.service.calls)
        original_job = view.service.jobs.load('displayed')
        expected = job_digest(original_job)

        def prepare(identity, *, expected_job_sha256, cancelled):
            assert expected_job_sha256 == expected and not cancelled()
            project = revise(new_project(fixture.SOURCE, title=fixture.TITLE),
                fixture.DERIVATIVE, label='Unreviewed machine translation')
            draft = TranslationReadingDraft(identity, expected, text_digest(fixture.SOURCE),
                text_digest(fixture.DERIVATIVE), project)
            captured.prepared.append((draft, encode_project(project)))
            return draft

        def editor(parent, store, project, *, guard):
            guard()
            assert parent is view.dialog
            assert parent.GetParent() is view.frame
            assert not hasattr(parent, 'ui_language')
            assert project.original_text == fixture.SOURCE
            assert project.current_text == fixture.DERIVATIVE
            def ready(dialog, controller, controls):
                assert dialog.GetParent() is parent
                captured.opened.append((dialog, controller, controls))
                try:
                    inspect_editor(SimpleNamespace(dialog=dialog, controller=controller,
                        controls=controls, view=view, wx=wx, fixture=fixture, capture=captured))
                except BaseException as error:
                    captured.failures.append(error)
                    raise
            return real_editor(parent, store, project, guard=guard, dialogs=dialogs or Dialogs([]),
                on_ready=ready,
                appearance_factory=lambda *args, **kwargs:
                    SimpleNamespace(notice='', close=lambda: None))

        view.service.review_draft = prepare
        monkeypatch.setattr(ui, 'open_narration_editor', editor)
        view.click(button)
        view.drain()
        if captured.failures:
            raise captured.failures[0]
        assert len(captured.prepared) == len(captured.opened) == 1
        assert view.service.calls == original_calls
        assert view.service.jobs.load('displayed') == original_job
        result_name = ('Accepted translation derivative; not a source quotation' if language == 'en'
            else 'Прийнята похідна версія перекладу; не цитата з джерела')
        assert view.find(result_name).value == fixture.DERIVATIVE
        assert view.frame.ui_language == language

    open_workspace(language, inspect)
    return captured


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_actual_translation_action_opens_localized_editor_without_changing_literal_data(
        tmp_path, monkeypatch, language):
    from carr_library.reader.narration import encode_project
    from carr_library.ui.narration_editor_labels import translator

    def inspect(scene):
        tr = translator(scene.view.frame)
        project = scene.controller.project
        controls = scene.controls
        assert scene.dialog.title == tr('Reading copy — {title}', title=scene.fixture.TITLE)
        assert controls['editor'].GetValue() == scene.fixture.DERIVATIVE
        assert controls['original'].GetValue() == scene.fixture.SOURCE
        assert controls['origin'].GetValue() == project.provenance
        assert controls['save'].label == tr('&Save project (Ctrl+S)')
        assert controls['close'].label == tr('C&lose')
        assert controls['editor'].name == (
            'Editable reading copy (not quotation evidence)' if language == 'en'
            else 'Копія для редагування й читання (не джерело цитат)')
        assert controls['status'].GetValue() == tr(
            'Edit the reading copy. Ctrl+S saves; Ctrl+Shift+S creates a new copy.')
        assert len(scene.dialog.accelerators) == 8
        assert scene.dialog.accelerators[0][1] == ord('S')
        assert scene.dialog.accelerators[0][2] == controls['save'].GetId()
        controls['save'].bindings[scene.wx.EVT_BUTTON]()
        assert controls['status'].GetValue() == tr('Reading project saved. Original source unchanged.')
        assert encode_project(scene.controller.store.load(project.id)[0]) == scene.capture.prepared[0][1]
        assert scene.controller.project.title == scene.fixture.TITLE
        assert scene.controller.project.revisions[-1].label == 'Unreviewed machine translation'
        controls['close'].bindings[scene.wx.EVT_BUTTON]()

    result = _translation_editor_scene(tmp_path, monkeypatch, language, inspect)
    assert result.opened[0][0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_localized_transform_keeps_canonical_revision_labels_and_original_source(
        tmp_path, monkeypatch, language):
    from carr_library.ui.narration_editor_labels import translator
    prompts = Dialogs([1])

    def inspect(scene):
        tr = translator(scene.view.frame)
        controls = scene.controls
        literal = '  Reading project saved. Original source unchanged.  \n\n\nA-17'
        controls['editor'].SetValue(literal)
        controls['normalize'].bindings[scene.wx.EVT_BUTTON]()
        assert prompts.messages[0][1] == tr('Normalize spacing')
        assert prompts.messages[0][-1] == tuple(map(tr, (
            'Read the proposed text', 'Apply the proposed change', 'Cancel')))
        assert scene.controller.project.revisions[-1].label == 'Normalize spacing'
        assert any(row.label == 'Edited reading text' for row in scene.controller.project.revisions)
        assert scene.controller.project.original_text == scene.fixture.SOURCE
        assert 'Reading project saved. Original source unchanged.' in scene.controller.pending_text
        assert scene.controller.project.title == scene.fixture.TITLE
        controls['save'].bindings[scene.wx.EVT_BUTTON]()
        saved = scene.controller.store.load(scene.controller.project.id)[0]
        assert saved.revisions[-1].label == 'Normalize spacing'
        assert saved.original_text == scene.fixture.SOURCE
        controls['close'].bindings[scene.wx.EVT_BUTTON]()

    _translation_editor_scene(tmp_path, monkeypatch, language, inspect, dialogs=prompts)


def test_ukrainian_editor_keeps_raw_storage_error_literal_and_failed_save_open(
        tmp_path, monkeypatch):
    prompts = Dialogs([0])
    raw_error = 'Reading project saved. Original source unchanged.'

    def inspect(scene):
        controller, controls = scene.controller, scene.controls
        original_save = controller.store.save
        def fail(*args, **kwargs):
            raise OSError(raw_error)
        monkeypatch.setattr(controller.store, 'save', fail)
        controls['save'].bindings[scene.wx.EVT_BUTTON]()
        assert controls['status'].GetValue() == raw_error
        assert controller.saved_digest is None and controller.dirty
        assert not hasattr(scene.dialog, 'modal_result')
        controls['close'].bindings[scene.wx.EVT_BUTTON]()
        assert controls['status'].GetValue() == (
            'Копія для читання залишається відкритою, оскільки збереження не завершилося. '
            + raw_error)
        assert not hasattr(scene.dialog, 'modal_result')
        monkeypatch.setattr(controller.store, 'save', original_save)
        controls['save'].bindings[scene.wx.EVT_BUTTON]()
        controls['close'].bindings[scene.wx.EVT_BUTTON]()

    _translation_editor_scene(tmp_path, monkeypatch, 'uk', inspect, dialogs=prompts)


def test_ukrainian_saved_status_keeps_original_secondary_error_and_recovery_text(
        tmp_path, monkeypatch):
    raw_error = 'Original {error} & E42 — Ångström'

    def inspect(scene):
        controller, controls = scene.controller, scene.controls
        scene.dialog.bindings[scene.wx.EVT_TIMER](None)
        draft, digest = controller.store.load(controller.project.id, draft=True)
        def fail(*args, **kwargs):
            raise OSError(raw_error)
        monkeypatch.setattr(controller.store, 'clear_draft', fail)
        controls['save'].bindings[scene.wx.EVT_BUTTON]()
        assert controls['status'].GetValue() == (
            'Копію для читання збережено. Оригінал не змінено. '
            'Чернетку відновлення залишено: ' + raw_error)
        assert controller.store.load(controller.project.id, draft=True) == (draft, digest)
        assert controller.store.load(controller.project.id)[0].current_text == scene.fixture.DERIVATIVE
        assert controller.project.original_text == scene.fixture.SOURCE
        controls['close'].bindings[scene.wx.EVT_BUTTON]()

    _translation_editor_scene(tmp_path, monkeypatch, 'uk', inspect)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_editor_and_import_file_pickers_localize_owned_chrome_only(
        tmp_path, monkeypatch, language):
    from carr_library.ui import narration_editor as ui
    from carr_library.ui.narration_editor_labels import translator
    from carr_library.ui.studio_dialog_language import accessible_caption

    def inspect(scene):
        tr = translator(scene.view.frame)
        for key in ('import_dictionary', 'export_dictionary'):
            scene.controls[key].bindings[scene.wx.EVT_BUTTON]()
        scene.view.find(accessible_caption(tr('&Export UTF-8 text'))).bindings[scene.wx.EVT_BUTTON]()
        assert ui.import_reading_text(scene.view.dialog, scene.controller.store) is None
        expected = (
            ('Import pronunciation dictionary', 'JSON dictionaries (*.json)|*.json'),
            ('Export pronunciation dictionary', 'JSON dictionaries (*.json)|*.json'),
            ('Export UTF-8 reading text', 'Text files (*.txt)|*.txt'),
            ('Import UTF-8 text as a reading copy', 'UTF-8 text files (*.txt)|*.txt|All files (*.*)|*.*'),
        )
        assert len(scene.capture.pickers) == len(expected)
        for picker, (title, wildcard) in zip(scene.capture.pickers, expected):
            assert picker.title == tr(title) and picker.wildcard == tr(wildcard)
            assert picker.destroyed
            assert picker.stock[scene.wx.ID_OK].name == ('OK' if language == 'en' else 'Гаразд')
            assert picker.stock[scene.wx.ID_CANCEL].name == ('Cancel' if language == 'en' else 'Скасувати')
        assert scene.controller.project.original_text == scene.fixture.SOURCE
        assert scene.controls['editor'].GetValue() == scene.fixture.DERIVATIVE
        scene.controls['save'].bindings[scene.wx.EVT_BUTTON]()
        scene.controls['close'].bindings[scene.wx.EVT_BUTTON]()

    _translation_editor_scene(tmp_path, monkeypatch, language, inspect)


def test_ukrainian_recovery_picker_keeps_literal_project_title_id_and_saved_lease(
        controller, monkeypatch):
    from carr_library.ui import narration_editor as ui
    controller.save()
    saved_digest = controller.saved_digest
    controller.set_text('Cancel {raw} & A-17')
    controller.autosave()
    parent = SimpleNamespace(GetParent=lambda: SimpleNamespace(ui_language='uk'))
    prompts, opened = Dialogs([0, 0]), []
    monkeypatch.setattr(ui, 'open_narration_editor',
        lambda *args, **kwargs: opened.append((args[2], kwargs)))
    ui.show_narration_projects(parent, controller.store, dialogs=prompts)
    assert prompts.messages[0][1:3] == ('Відкрити копію для читання', 'Виберіть копію для читання.')
    assert prompts.messages[0][3] == [
        controller.project.title + ' — доступна чернетка відновлення — ' + controller.project.id]
    assert prompts.messages[1][1] == 'Відновити чернетку для читання'
    assert prompts.messages[1][-1] == (
        'Відновити збережену чернетку', 'Відкрити останню збережену копію', 'Скасувати')
    assert opened[0][0].current_text == 'Cancel {raw} & A-17'
    assert opened[0][0].original_text == 'Original'
    assert opened[0][1]['expected_digest'] == saved_digest
    assert opened[0][1]['draft_digest'] == controller.draft_digest


def test_editor_locale_capture_walks_nested_parents_without_changing_unknown_payloads():
    from carr_library.ui.narration_editor_labels import controller_status, translator
    frame = SimpleNamespace(ui_language='uk')
    first = SimpleNamespace(GetParent=lambda: frame)
    second = SimpleNamespace(GetParent=lambda: first)
    tr = translator(second)
    frame.ui_language = 'en'
    assert tr('C&lose') == 'Закрити (&L)'  # This open editor keeps its captured UI locale.
    literal = 'User {title} & A-17 — not a fixed application message'
    assert tr(literal) == literal
    assert controller_status(literal, tr) == literal
    assert translator(None)('C&lose') == 'C&lose'
    first.GetParent = lambda: second
    assert translator(second)('C&lose') == 'C&lose'
