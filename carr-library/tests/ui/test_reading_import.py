"""Headless scope/lifecycle policy for the native historical-reading flow."""
from hashlib import sha256
import json
import sys
import threading
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.reader.legacy_reading import DIRECTORY, LegacyReadingStore
from carr_library.reader.narration import NarrationStore
from carr_library.ui.reading_import import ReadingImportActions, install_reading_import_actions


class Frame:
    def __init__(self, library, workspace):
        self.library, self.active = library, (workspace, None)
        self.working, self.busy, self._closing = False, False, False
        self.cancel_event = threading.Event()
        self.jobs, self.messages = [], []
        self.before_done = None

    def run_job(self, title, work, done):
        assert not self.working
        self.working = True
        self.cancel_event.clear()
        self.jobs.append((title, work, done))

    def settle(self):
        _, work, done = self.jobs.pop(0)
        try:
            value = work()
        except Exception as exc:
            self.messages.append(str(exc))
            self.working = False
            return
        self.working = False
        if self.before_done is not None:
            callback, self.before_done = self.before_done, None
            callback()
        done(value)

    def report(self, value):
        self.messages.append(value)


class Dialogs:
    def __init__(self, path):
        self.selected_path = path
        self.choices = [1]
        self.title = 'Explicitly imported reading copy'
        self.previews = []
        self.on_choose = None
        self.on_preview = None

    def path(self, parent):
        return self.selected_path

    def choose(self, parent, title, label, choices):
        if self.on_choose is not None:
            self.on_choose()
        return self.choices.pop(0)

    def preview(self, parent, snapshot):
        self.previews.append(snapshot)
        if self.on_preview is not None:
            self.on_preview()
        return self.title


@pytest.fixture
def flow(tmp_path):
    library = LibraryApp(tmp_path / 'data')
    workspace = library.create_workspace('Active library')
    value = dict(schema='carr.reading-copy.v1', title='Earlier saved copy',
        source_text='Original', source_sha256=sha256(b'Original').hexdigest(),
        edits=[dict(start=0, end=8, replacement='Selected historical text', label='Retained edit')],
        revision=0)
    path = tmp_path / 'earlier.json'
    path.write_text(json.dumps(value), encoding='utf-8')
    frame, dialogs = Frame(library, workspace), Dialogs(path)
    opened = []
    actions = ReadingImportActions(frame, dialogs=dialogs, editor=lambda *args, **kwargs: opened.append((args, kwargs)))
    return frame, dialogs, actions, opened, path


def finish(frame):
    while frame.jobs:
        frame.settle()


def test_explicit_historical_selection_saves_exact_archive_then_opens_existing_editor(flow):
    frame, dialogs, actions, opened, path = flow
    original = path.read_bytes()
    actions.import_file()
    frame.settle()
    assert not (frame.library.root / DIRECTORY).exists()
    frame.settle()
    assert dialogs.previews[0].selected_revision == 1
    assert not (frame.library.root / DIRECTORY).exists()
    frame.settle()
    assert len(opened) == 1 and not frame.jobs
    args, kwargs = opened[0]
    assert args[0] is frame and isinstance(args[1], NarrationStore)
    project = args[2]
    assert project.current_text == 'Selected historical text'
    assert project.legacy_origin.selected_revision == 1
    assert args[1].load(project.id) == (project, kwargs['expected_digest'])
    assert LegacyReadingStore(frame.library.root).load(project.legacy_origin.archive_sha256).raw == original
    assert path.read_bytes() == original
    kwargs['guard']()


@pytest.mark.parametrize('stage', ['file', 'revision', 'preview'])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_cancelling_any_review_stage_keeps_both_original_and_store_unchanged(flow, stage, language):
    frame, dialogs, actions, opened, path = flow
    frame.ui_language = language
    original = path.read_bytes()
    if stage == 'file':
        dialogs.selected_path = None
    elif stage == 'revision':
        dialogs.choices = [None]
    else:
        dialogs.title = None
    actions.import_file()
    finish(frame)
    assert not opened
    assert not (frame.library.root / DIRECTORY).exists()
    assert not (frame.library.root / 'narration-projects').exists()
    assert path.read_bytes() == original


@pytest.mark.parametrize('stage', ['revision', 'preview', 'completion'])
def test_scope_changes_cannot_publish_or_open_into_new_library(flow, stage):
    frame, dialogs, actions, opened, _ = flow
    old_root = frame.library.root
    other = frame.library.create_workspace('Another active library')
    change = lambda: setattr(frame, 'active', (other, None))
    if stage == 'revision':
        dialogs.on_choose = change
    elif stage == 'preview':
        dialogs.on_preview = change
    actions.import_file()
    if stage == 'completion':
        frame.before_done = change
    finish(frame)
    assert not opened and any('changed' in message for message in frame.messages)
    assert not (old_root / DIRECTORY).exists()


def test_late_cancelled_worker_result_never_launches_editor_or_new_save(flow):
    frame, dialogs, actions, opened, _ = flow
    actions.import_file()
    frame.cancel_event.set()
    frame.settle()
    assert not opened and not dialogs.previews
    assert not (frame.library.root / DIRECTORY).exists()
    assert any('cancelled' in message for message in frame.messages)


def test_a_previous_cancel_latch_does_not_disable_a_new_explicit_import(flow):
    frame, _, actions, opened, _ = flow
    frame.cancel_event.set()
    actions.import_file()
    finish(frame)
    assert len(opened) == 1


def test_invalid_new_title_fails_before_retaining_a_history(flow):
    frame, dialogs, actions, opened, _ = flow
    dialogs.title = 'x' * 201
    actions.import_file()
    finish(frame)
    assert not opened and any('title' in message for message in frame.messages)
    assert not (frame.library.root / DIRECTORY).exists()


def test_retained_history_reopens_original_cursor_and_redo_without_original_file(flow):
    frame, dialogs, actions, opened, path = flow
    actions.import_file()
    finish(frame)
    first = opened[0][0][2]
    path.unlink()
    dialogs.choices = [0, 0]
    actions.open_retained()
    finish(frame)
    assert len(opened) == 2
    second = opened[1][0][2]
    assert second.id != first.id and second.current_text == 'Original'
    assert second.legacy_origin.archive_sha256 == first.legacy_origin.archive_sha256
    assert second.legacy_origin.selected_revision == 0
    assert len(list((frame.library.root / DIRECTORY).glob('*.json'))) == 1


def test_current_history_action_discovers_canonical_recovery_envelope_without_running_saved_voice(flow):
    frame, dialogs, actions, opened, path = flow
    document = json.loads(path.read_bytes())
    value = dict(schema='carr.reader-session.v1', document=document,
        voice_id='old-unavailable-voice', rate=-3, volume=49, cursor=6, audio_seconds=12)
    raw = (json.dumps(value, indent=3) + '\r\n').encode('utf-8')
    session = frame.library.root / 'state' / 'speech' / (sha256(b'manual').hexdigest() + '.reader.json')
    session.parent.mkdir(parents=True)
    session.write_bytes(raw)
    dialogs.choices = [0, 1]
    actions.open_retained()
    finish(frame)
    assert len(opened) == 1 and len(dialogs.previews) == 1
    preview = dialogs.previews[0]
    assert preview.raw == raw and preview.session.voice_id == 'old-unavailable-voice'
    project = opened[0][0][2]
    assert project.current_text == 'Selected historical text'
    assert project.original_path == str(session)
    assert not hasattr(project, 'voice_id')
    assert LegacyReadingStore(frame.library.root).load(project.legacy_origin.archive_sha256).raw == raw
    assert session.read_bytes() == raw
    # The retained copy and original recovery envelope share one listing entry.
    dialogs.choices = [0, 0]
    actions.open_retained()
    finish(frame)
    assert len(opened) == 2 and opened[1][0][2].current_text == 'Original'


def test_busy_frame_rejects_a_second_import_without_opening_native_picker(flow):
    frame, dialogs, actions, opened, _ = flow
    frame.working = True
    dialogs.path = lambda parent: pytest.fail('A second native picker must not open.')
    actions.import_file()
    assert not frame.jobs and not opened
    assert any('Wait' in message for message in frame.messages)


def test_installation_is_idempotent_and_registers_semantic_commands_without_hotkeys(monkeypatch):
    from carr_library.ui import keyboard_settings
    fake_wx = SimpleNamespace(ID_ANY=-1, EVT_MENU='menu')
    monkeypatch.setitem(sys.modules, 'wx', fake_wx)
    specs, items = [], []
    monkeypatch.setattr(keyboard_settings, 'register_menu_command',
                        lambda frame, spec, item: specs.append(spec))
    class Menu:
        def Append(self, identity, label):
            item = SimpleNamespace(label=label)
            items.append(item)
            return item
    menu = Menu()
    bar = SimpleNamespace(GetMenuCount=lambda: 1, GetMenuLabel=lambda index: '&Tools',
                          GetMenu=lambda index: menu)
    bindings = []
    frame = SimpleNamespace(menu_bar=bar, Bind=lambda *args: bindings.append(args))
    first = install_reading_import_actions(frame)
    assert install_reading_import_actions(frame) is first
    assert len(items) == len(bindings) == len(specs) == 2
    assert [spec.command_id for spec in specs] == [
        'reading.import_legacy_copy', 'reading.open_legacy_history']
    assert all(spec.context == 'main' and spec.default_shortcut == '' for spec in specs)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_historical_import_uses_interface_language_and_keeps_user_history_literal(flow, language):
    frame, dialogs, actions, opened, path = flow
    frame.ui_language = language
    value = json.loads(path.read_bytes())
    value['title'] = 'Cancel {original}'
    value['edits'][0]['label'] = '0 — Original snapshot'
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    original = path.read_bytes()
    dialogs.title = 'Question {voice}'
    observed = []
    choose = dialogs.choose

    def record(parent, title, label, choices):
        observed.append((title, label, tuple(choices)))
        return choose(parent, title, label, choices)

    dialogs.choose = record
    actions.import_file()
    jobs = []
    while frame.jobs:
        jobs.append(frame.jobs[0][0])
        frame.settle()
    assert len(opened) == 1
    project = opened[0][0][2]
    assert project.title == 'Question {voice}'
    assert project.current_text == value['edits'][0]['replacement']
    assert LegacyReadingStore(frame.library.root).load(project.legacy_origin.archive_sha256).raw == original
    assert path.read_bytes() == original
    assert observed[0][2][1] == '1 — 0 — Original snapshot'
    if language == 'uk':
        assert observed[0][0] == 'Вибрати історичну редакцію тексту для читання'
        assert observed[0][2][0] == '0 — Початковий знімок'
        assert jobs == ['Читання попередньої історії копії для читання',
                        'Перевірка історичних позицій у джерелі',
                        'Збереження імпортованої копії для читання']
        assert frame.messages[-1] == 'Історичну копію для читання збережено; повна початкова історія залишилася незмінною.'
    else:
        assert observed[0][0] == 'Choose historical reading revision'
        assert observed[0][2][0] == '0 — Original snapshot'
        assert jobs == ['Reading earlier reading-copy history',
                        'Checking historical source positions', 'Saving imported reading copy']
        assert frame.messages[-1] == 'Historical reading copy saved; complete original history retained.'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_component_history_preview_inherits_locale_and_preserves_original_text(monkeypatch, flow, language):
    from carr_library.reader.legacy_reading import decode_snapshot
    from carr_library.ui.reading_import import ReadingImportDialogs

    _, _, _, _, path = flow
    document = json.loads(path.read_bytes())
    document['title'] = 'Cancel {original}'
    snapshot = decode_snapshot(json.dumps(document).encode('utf-8'), revision=1)
    controls = []

    class Control:
        def __init__(self, kind, *args, **kwargs):
            self.kind, self.args, self.kwargs = kind, args, kwargs
            self.name = None
            self.focused = self.destroyed = False
            controls.append(self)

        def Add(self, *args, **kwargs):
            pass

        def AddButton(self, button):
            pass

        def Realize(self):
            pass

        def Wrap(self, width):
            pass

        def SetMinSize(self, size):
            pass

        def SetSizer(self, layout):
            pass

        def SetEscapeId(self, identifier):
            self.escape = identifier

        def SetInsertionPoint(self, position):
            self.position = position

        def SetName(self, name):
            self.name = name

        def SetFocus(self):
            self.focused = True

        def GetValue(self):
            return self.kwargs['value']

        def ShowModal(self):
            return 1

        def Destroy(self):
            self.destroyed = True

    native = SimpleNamespace(ID_OK=1, ID_CANCEL=2, VERTICAL=4, DEFAULT_DIALOG_STYLE=8,
        RESIZE_BORDER=16, EXPAND=32, ALL=64, LEFT=128, RIGHT=256, TE_READONLY=512,
        TE_MULTILINE=1024, ALIGN_RIGHT=2048)
    for kind in ('Dialog', 'BoxSizer', 'StaticText', 'TextCtrl', 'StdDialogButtonSizer', 'Button'):
        setattr(native, kind, lambda *args, _kind=kind, **kwargs: Control(_kind, *args, **kwargs))
    monkeypatch.setitem(sys.modules, 'wx', native)
    owner = SimpleNamespace(ui_language=language)
    parent = SimpleNamespace(GetParent=lambda: owner)
    result = ReadingImportDialogs().preview(parent, snapshot)
    assert result == snapshot.title == 'Cancel {original}'
    texts = [item for item in controls if item.kind == 'TextCtrl']
    assert len(texts) == 3
    assert texts[0].kwargs['value'] == 'Cancel {original}'
    assert texts[2].kwargs['value'] == snapshot.text == document['edits'][0]['replacement']
    assert texts[2].focused and texts[2].position == 0
    for field in texts[1:]:
        label = controls[controls.index(field) - 1]
        assert label.kind == 'StaticText' and label.kwargs['label'] == field.name
    assert snapshot.raw == json.dumps(document).encode('utf-8')
    dialog = next(item for item in controls if item.kind == 'Dialog')
    assert dialog.destroyed and dialog.escape == 2
    assert dialog.name == dialog.kwargs['title']
    buttons = [item.args[2] for item in controls if item.kind == 'Button']
    assert all(item.name == item.args[2] for item in controls if item.kind == 'Button')
    if language == 'uk':
        assert dialog.kwargs['title'] == 'Переглянути історичну редакцію тексту для читання'
        assert texts[0].name == 'Назва нової копії для читання'
        assert texts[2].name == 'Попередній перегляд історичного тексту для читання'
        assert texts[1].kwargs['value'].startswith('Cancel {original}\nІсторична редакція: 1\n')
        assert snapshot.archive_sha256 in texts[1].kwargs['value']
        assert buttons == ['Створити нову редаговану копію для читання', 'Скасувати']
    else:
        assert dialog.kwargs['title'] == 'Review historical reading revision'
        assert texts[0].name == 'New reading-copy title'
        assert texts[1].kwargs['value'].startswith('Cancel {original}\nHistorical revision: 1\n')
        assert buttons == ['Create new editable reading copy', 'Cancel']


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['history', 'revision', 'preview'])
def test_retained_review_cancel_preserves_original_archive_without_new_project(flow, language, stage):
    frame, dialogs, actions, opened, path = flow
    frame.ui_language = language
    original = path.read_bytes()
    retained = LegacyReadingStore(frame.library.root)
    retained.retain(original)
    dialogs.choices = {'history': [None], 'revision': [0, None], 'preview': [0, 1]}[stage]
    dialogs.title = None
    actions.open_retained()
    finish(frame)
    assert not opened and not (frame.library.root / 'narration-projects').exists()
    assert retained.load(sha256(original).hexdigest()).raw == path.read_bytes() == original


def test_localized_history_description_preserves_default_and_never_translates_source_values(flow):
    from carr_library.reader.legacy_reading import decode_snapshot, history_description
    from carr_library.ui.reading_history_labels import HISTORY_UK
    from carr_library.ui.studio_dialog_language import dialog_translator
    _, _, _, _, path = flow
    document = json.loads(path.read_bytes())
    document.update(title='none', source_text='Cancel {literal} & Київ', edits=[], revision=0)
    document['source_sha256'] = sha256(document['source_text'].encode()).hexdigest()
    raw = json.dumps(document, ensure_ascii=False).encode()
    snapshot = decode_snapshot(raw)
    expected = '\n'.join((
        'none', 'Historical revision: 0', 'Saved cursor: 0', 'Complete history: 0 edits',
        'Original file SHA256: ' + sha256(raw).hexdigest(),
        'Quotation authority: none. Captured verification flags remain historical data.',
        'Independent legacy copy: no library source anchor.',
        'Exact snapshot offsets: reading [0, 23); source [0, 23).',
    ))
    assert history_description(snapshot) == expected
    translated = history_description(snapshot, translate=dialog_translator(
        SimpleNamespace(ui_language='uk'), HISTORY_UK))
    assert translated.startswith('none\nІсторична редакція: 0\n')
    assert 'Точні позиції у знімку: читання [0, 23); джерело [0, 23).' in translated
    assert sha256(raw).hexdigest() in translated
    assert snapshot.raw == raw and snapshot.text == document['source_text']
    assert snapshot.title == 'none' and snapshot.revision_labels == ('0 — Original snapshot',)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_import_dialog_adapter_keeps_unrelated_editor_choices_generic(monkeypatch, language):
    from carr_library.ui.reading_import import ReadingImportDialogs
    from carr_library.ui.research_actions import NativeDialogs
    parent = SimpleNamespace(ui_language=language)
    calls = []
    def choose(self, owner, title, label, choices):
        calls.append((owner, title, label, choices))
        return 2
    monkeypatch.setattr(NativeDialogs, 'choose', choose)
    options = ('Save project and close', 'Keep recovery draft and close', 'Keep editing')
    result = ReadingImportDialogs().choose(parent, 'Unsaved reading changes', 'Exact {prompt}', options)
    assert result == 2 and calls == [(parent, 'Unsaved reading changes', 'Exact {prompt}', options)]
