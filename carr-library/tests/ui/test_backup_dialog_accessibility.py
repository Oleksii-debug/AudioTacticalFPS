"""Component tests: backup modal scope, stable commands and localized receipts.

Synthetic wx controls and storage calls are not native Windows/NVDA evidence.
"""
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import sys

import pytest

from carr_library.ui import backup_capacity as capacity
from carr_library.ui import incremental_backup_dialog as ui


class Frame:
    def __init__(self, path, language='en'):
        self.library = SimpleNamespace(root=path)
        self.ui_language = language
        self._closing = self.working = False
        self.cancel_event = Event()
        self.queued, self.messages, self.receipts = [], [], []

    def run_job(self, title, work, done):
        self.queued.append((title, work, done))
        return self.queued[-1]

    def report(self, message):
        self.messages.append(message)


class Modal:
    def __init__(self, choice=0, accepted=True):
        self.choice, self.accepted = choice, accepted
        self.destroyed, self.read = 0, 0
        self.name = None

    def SetName(self, value):
        self.name = value

    def SetSelection(self, value):
        assert value == 0

    def ShowModal(self):
        return 1 if self.accepted else 2

    def GetSelection(self):
        self.read += 1
        return self.choice

    def GetValue(self):
        return ' {дані} '

    def GetPath(self):
        return 'папка/{data}'

    def Destroy(self):
        self.destroyed += 1


def native(monkeypatch, modal):
    calls = []
    def make(kind):
        def factory(*args, **kwargs):
            calls.append((kind, args, kwargs))
            return modal
        return factory
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        ID_OK=1, OK=1, CANCEL=2, DD_DIR_MUST_EXIST=4,
        SingleChoiceDialog=make('choice'), TextEntryDialog=make('text'),
        DirDialog=make('dir')))
    return calls


@pytest.mark.parametrize('selection', [-1, -6, -7, 6, 100, True, False, None, 1.0, '2'])
def test_invalid_modal_selection_never_routes_to_backup_action(monkeypatch, tmp_path, selection):
    modal = Modal(selection)
    native(monkeypatch, modal)
    with pytest.raises(ValueError, match='explicit incremental backup action'):
        ui._action(Frame(tmp_path))
    assert modal.destroyed == 1


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('selection', range(6))
def test_action_choice_retains_id_in_both_languages(monkeypatch, tmp_path, language, selection):
    modal = Modal(selection)
    calls = native(monkeypatch, modal)
    frame = Frame(tmp_path, language)
    assert ui._action(frame) == ui.ACTIONS[selection][0]
    _, (_, prompt, title, choices), _ = calls[0]
    assert modal.destroyed == 1
    assert len(set(choices)) == len(ui.ACTIONS)
    if language == 'uk':
        assert title == 'Сховище інкрементних резервних копій'
        assert modal.name == 'Дія інкрементного резервного копіювання'
        assert 'зашифровані паролем' in prompt
        assert all(choice != source for choice, (_, source) in zip(choices, ui.ACTIONS))
    else:
        assert title == 'Incremental backup repository'
        assert tuple(choices) == tuple(label for _, label in ui.ACTIONS)


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_cancel_does_not_read_native_selection(monkeypatch, tmp_path, language):
    modal = Modal(-1, accepted=False)
    native(monkeypatch, modal)
    assert ui._action(Frame(tmp_path, language)) is None
    assert modal.read == 0 and modal.destroyed == 1


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('selection', [0, 1])
def test_capacity_translation_preserves_machine_profile(monkeypatch, tmp_path, language, selection):
    modal = Modal(selection)
    calls = native(monkeypatch, modal)
    assert capacity.choose_backup_capacity(Frame(tmp_path, language)) == (
        True, None if selection == 0 else 'large-source-v1')
    _, (_, message, title, choices), _ = calls[0]
    assert modal.destroyed == 1
    assert len(choices) == len(capacity.CHOICES)
    if language == 'uk':
        assert title == 'Місткість повної резервної копії'
        assert 'Ліміти окремих аудіофайлів' in message
        assert '512 МіБ' in choices[0] and 'large-source-v1' in choices[1]
    else:
        assert title == 'Complete-backup capacity' and tuple(choices) == capacity.CHOICES


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_text_and_directory_translate_only_captions(monkeypatch, tmp_path, language):
    modal = Modal()
    calls = native(monkeypatch, modal)
    frame = Frame(tmp_path, language)
    assert ui._directory(frame, 'Choose a parent folder outside the library') == Path('папка/{data}')
    assert ui._text(frame, 'New folder name',
        'Enter one new folder name. Existing folders and their data are never overwritten.', '{original}') == ' {дані} '
    assert calls[1][1][-1] == '{original}'
    assert modal.destroyed == 2
    if language == 'uk':
        assert calls[0][1][1] == 'Виберіть батьківську папку поза бібліотекою'
        assert calls[1][1][2] == modal.name == 'Назва нової папки'
        assert 'ніколи не перезаписуються' in calls[1][1][1]
    else:
        assert calls[0][1][1] == 'Choose a parent folder outside the library'
        assert calls[1][1][2] == modal.name == 'New folder name'


ROUTES = {
    'init': ('action', 'output_parent', 'output_name'),
    'create': ('action', 'repository', 'parent'),
    'list': ('action', 'repository'),
    'verify': ('action', 'repository', 'checksum'),
    'materialize': ('action', 'repository', 'checksum', 'output_parent', 'output_name'),
    'restore': ('action', 'repository', 'checksum', 'output_parent', 'output_name'),
}
STAGES = [(command, stage) for command, route in ROUTES.items() for stage in route]


def route_dialogs(monkeypatch, frame, command, on_stage=lambda stage: None):
    seen = []
    def visit(stage, value):
        seen.append(stage)
        on_stage(stage)
        return value
    def directory(parent, title):
        if title.startswith('Select an existing'):
            return visit('repository', frame.library.root.parent / 'repo')
        return visit('output_parent', frame.library.root.parent)
    def text(parent, title, message, value=''):
        if title == 'Optional parent snapshot':
            return visit('parent', '')
        if title == 'Independently saved snapshot SHA256':
            return visit('checksum', 'a' * 64)
        return visit('output_name', 'new-folder')
    monkeypatch.setattr(ui, '_action', lambda parent: visit('action', command))
    monkeypatch.setattr(ui, '_directory', directory)
    monkeypatch.setattr(ui, '_text', text)
    return seen


@pytest.mark.parametrize('command,stage', STAGES)
@pytest.mark.parametrize('change', ['replacement', 'root', 'closing', 'working'])
def test_modal_scope_invalidated_at_any_stage_stops_further_prompts(monkeypatch, tmp_path, command, stage, change):
    frame = Frame(tmp_path / 'lib')
    def invalidate(actual):
        if actual != stage:
            return
        if change == 'replacement':
            frame.library = SimpleNamespace(root=frame.library.root)
        elif change == 'root':
            frame.library.root = tmp_path / 'other'
        elif change == 'closing':
            frame._closing = True
        else:
            frame.working = True
    seen = route_dialogs(monkeypatch, frame, command, invalidate)
    ui.show_incremental_backup(frame)
    assert tuple(seen) == ROUTES[command][:ROUTES[command].index(stage)+1]
    assert not frame.queued
    assert not getattr(frame, '_incremental_backup_prompt_active', False)


@pytest.mark.parametrize('command', ROUTES)
def test_reentrant_prompt_does_not_open_or_queue_twice(monkeypatch, tmp_path, command):
    frame = Frame(tmp_path / 'lib')
    triggered = False
    def reenter(stage):
        nonlocal triggered
        if not triggered:
            triggered = True
            ui.show_incremental_backup(frame)
    seen = route_dialogs(monkeypatch, frame, command, reenter)
    ui.show_incremental_backup(frame)
    assert tuple(seen) == ROUTES[command]
    assert len(frame.queued) == 1
    assert not getattr(frame, '_incremental_backup_prompt_active', False)


@pytest.mark.parametrize('command', ['bogus', 1, [], {}])
def test_unknown_dispatch_fails_before_opening_directory(monkeypatch, tmp_path, command):
    frame = Frame(tmp_path / 'lib', 'uk')
    seen = route_dialogs(monkeypatch, frame, command)
    ui.show_incremental_backup(frame)
    assert seen == ['action']
    assert not frame.queued
    assert frame.messages == ['Виберіть конкретну дію інкрементного резервного копіювання.']


@pytest.mark.parametrize('command', ROUTES)
@pytest.mark.parametrize('language', ['uk', 'en'])
def test_receipt_uses_current_language_and_preserves_identifiers(monkeypatch, tmp_path, command, language):
    frame = Frame(tmp_path / 'lib', 'en' if language == 'uk' else 'uk')
    route_dialogs(monkeypatch, frame, command)
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app', SimpleNamespace(
        show_text=lambda parent, title, text: frame.receipts.append((title, text))))
    ui.show_incremental_backup(frame)
    assert len(frame.queued) == 1
    title, _, done = frame.queued[0]
    assert title == dict(ui.ACTIONS)[command]  # canonical key for shared progress labels
    frame.ui_language = language
    common = dict(path='папка/{без змін}', snapshot_sha256='a'*64,
        backup_manifest_sha256='b'*64, new_chunks=0, new_bytes=123,
        reused_chunks=4, reused_bytes=456, created_at='2026-12-01T12:34:56Z',
        files=3, payload_bytes=789, older_history_unavailable=True,
        durability_confirmed=False, lock_cleanup_pending=True,
        resource_cleanup_pending=True, staging_cleanup_pending=True,
        retained_temporary_directory='залишок/{copy}')
    done([common] if command == 'list' else common)
    label, body = frame.receipts[-1]
    assert label == ('Результат інкрементного резервного копіювання' if language == 'uk' else 'Incremental backup result')
    if command in ('init', 'materialize', 'restore'):
        assert common['path'] in body
    if command in ('create', 'list', 'verify'):
        assert common['snapshot_sha256'] in body
    if command in ('create', 'list', 'verify', 'materialize'):
        assert common['backup_manifest_sha256'] in body
    if command not in ('init', 'list'):
        assert common['retained_temporary_directory'] in body
        assert ('не підтвердила надійність' if language == 'uk' else 'did not confirm durability') in body
    if command == 'list':
        assert common['created_at'] in body and '789' in body
        assert ('не підтвердження перевірки' if language == 'uk' else 'not a verification') in body
    if command == 'create':
        assert ('Нових блоків: 0 (123 байтів)' if language == 'uk' else 'New chunks: 0 (123 bytes)') in body


@pytest.mark.parametrize('command', ROUTES)
def test_late_cancel_preserves_result_but_replaced_scope_suppresses_it(monkeypatch, tmp_path, command):
    frame = Frame(tmp_path / 'lib')
    route_dialogs(monkeypatch, frame, command)
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app', SimpleNamespace(
        show_text=lambda parent, title, text: frame.receipts.append((title, text))))
    ui.show_incremental_backup(frame)
    _, _, done = frame.queued[0]
    result = [] if command == 'list' else dict(path='new', snapshot_sha256='a'*64,
        backup_manifest_sha256='b'*64, new_chunks=0, new_bytes=0, reused_chunks=0, reused_bytes=0)
    frame.cancel_event.set()
    done(result)
    assert len(frame.receipts) == 1
    frame.library = SimpleNamespace(root=frame.library.root)
    done(result)
    assert len(frame.receipts) == 1


@pytest.mark.parametrize('which', ['action', 'text'])
def test_dialog_is_destroyed_even_if_accessible_name_cannot_be_set(monkeypatch, tmp_path, which):
    modal = Modal()
    def fail(value):
        raise RuntimeError('synthetic native peer failure')
    modal.SetName = fail
    native(monkeypatch, modal)
    frame = Frame(tmp_path)
    with pytest.raises(RuntimeError, match='synthetic native peer failure'):
        if which == 'action':
            ui._action(frame)
        else:
            ui._text(frame, 'New folder name', 'Enter one new folder name.')
    assert modal.destroyed == 1


@pytest.mark.parametrize('command', ['bogus', None, [], 0])
def test_unknown_result_cannot_claim_restoration(command):
    with pytest.raises(ValueError, match='explicit incremental backup action'):
        ui._result_text(command, {'path': 'untouched'})


SERVICES = {
    'init': 'initialize_repository', 'create': 'create_snapshot',
    'list': 'list_snapshots', 'verify': 'verify_snapshot',
    'materialize': 'materialize_snapshot', 'restore': 'restore_snapshot',
}


@pytest.mark.parametrize('command', ROUTES)
@pytest.mark.parametrize('change', ['none', 'replacement', 'root', 'closing', 'cancel'])
def test_queued_route_invokes_only_exact_service_or_stops(monkeypatch, tmp_path, command, change):
    frame = Frame(tmp_path / 'lib')
    route_dialogs(monkeypatch, frame, command)
    calls = []
    for key, name in SERVICES.items():
        def service(*args, _key=key, **kwargs):
            calls.append((_key, args, kwargs))
            return 'synthetic-result'
        monkeypatch.setattr(ui.repository, name, service, raising=False)
    ui.show_incremental_backup(frame)
    assert len(frame.queued) == 1
    title, work, _ = frame.queued[0]
    assert title == dict(ui.ACTIONS)[command]
    original = frame.library
    if change == 'replacement':
        frame.library = SimpleNamespace(root=original.root)
    elif change == 'root':
        original.root = tmp_path / 'different'
    elif change == 'closing':
        frame._closing = True
    elif change == 'cancel':
        frame.cancel_event.set()
    if change != 'none':
        with pytest.raises(InterruptedError):
            work()
        assert calls == []
        return
    assert work() == 'synthetic-result'
    assert len(calls) == 1
    actual, args, kwargs = calls[0]
    assert actual == command
    assert kwargs['cancelled']() is False
    repo, destination = tmp_path / 'repo', tmp_path / 'new-folder'
    expected = {
        'init': (destination,), 'create': (original, repo), 'list': (repo,),
        'verify': (repo, 'a'*64), 'materialize': (repo, 'a'*64, destination),
        'restore': (repo, 'a'*64, destination),
    }[command]
    assert args == expected
    if command == 'create':
        assert kwargs['parent'] is None
    frame.cancel_event.set()
    assert kwargs['cancelled']() is True
