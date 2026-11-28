"""Shared-worker scope guards with actual local repository operations."""
from pathlib import Path
import json
import sys
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.backup_capacity import LARGE_SOURCE_PROFILE, RESEARCH_LIBRARY_PROFILE
from carr_library import incremental_backup
from carr_library.extract.page_ocr import Config
from carr_library.ingest import worker
from carr_library.ingest.source_profiles import OriginalTextProfile, inspect_source
from carr_library.ui import incremental_backup_dialog as ui


class Frame:
    def __init__(self, library):
        self.library = library
        self._closing = False
        self.working = False
        self.cancel_event = Event()
        self.queued = []
        self.messages = []
        self.opened = []

    def report(self, message):
        self.messages.append(message)

    def run_job(self, title, operation, done):
        self.queued.append((title, operation, done))
        return self.queued[-1]

    def _open_data_root(self, path):
        self.opened.append(path)


@pytest.fixture
def frame(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Backup UI')
    app.add_text(workspace, 'Original', 'Railway original retained.')
    result = Frame(app)
    result.workspace = workspace
    result.outputs = []
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app',
        SimpleNamespace(show_text=lambda parent, title, text: result.outputs.append((title, text))))
    return result


def select(monkeypatch, command, directories=(), texts=(), *, capacity=(True, None)):
    monkeypatch.setattr(ui, 'choose_backup_capacity', lambda frame: capacity)
    folders, inputs = iter(directories), iter(texts)
    monkeypatch.setattr(ui, '_action', lambda frame: command)
    monkeypatch.setattr(ui, '_directory', lambda frame, title: next(folders))
    monkeypatch.setattr(ui, '_text', lambda frame, title, prompt, value='': next(inputs))


def execute(frame):
    _, operation, done = frame.queued[-1]
    result = operation()
    done(result)
    return result


def test_ui_actions_use_real_canonical_repository_and_never_switch_library(frame, tmp_path, monkeypatch):
    repository = tmp_path / 'repository'
    select(monkeypatch, 'init', [tmp_path], ['repository'])
    ui.show_incremental_backup(frame)
    assert not repository.exists()
    assert execute(frame)['path'] == str(repository)
    select(monkeypatch, 'create', [repository], [''])
    ui.show_incremental_backup(frame)
    snapshot = execute(frame)
    assert snapshot['published']
    assert snapshot['snapshot_sha256'] in frame.outputs[-1][1]
    assert 'typed state' in frame.outputs[-1][1] and 'credentials are excluded' in frame.outputs[-1][1]
    select(monkeypatch, 'list', [repository])
    ui.show_incremental_backup(frame)
    assert execute(frame)[0]['payloads_verified'] is False
    assert 'not a verification' in frame.outputs[-1][1]
    select(monkeypatch, 'verify', [repository], [snapshot['snapshot_sha256']])
    ui.show_incremental_backup(frame)
    assert execute(frame)['payloads_verified']
    select(monkeypatch, 'materialize', [repository, tmp_path],
           [snapshot['snapshot_sha256'], 'ordinary-full'])
    ui.show_incremental_backup(frame)
    assert execute(frame)['published']
    select(monkeypatch, 'restore', [repository, tmp_path],
           [snapshot['snapshot_sha256'], 'restored'])
    ui.show_incremental_backup(frame)
    restored = execute(frame)
    assert restored['restored'] and frame.opened == []
    recovered = LibraryApp(Path(restored['path']))
    assert recovered.search(frame.workspace, 'Railway')[0].quote == 'Railway'
    assert frame.library.root == tmp_path / 'library'
    assert 'Open it explicitly' in frame.outputs[-1][1]


@pytest.mark.parametrize('stage', ['action', 'repository', 'capacity', 'parent', 'checksum', 'output_parent', 'output_name'])
def test_cancelled_selection_does_not_queue_or_write(frame, tmp_path, monkeypatch, stage):
    repository = tmp_path / 'repository'
    if stage == 'action':
        select(monkeypatch, None)
    elif stage == 'repository':
        select(monkeypatch, 'create', [None])
    elif stage == 'capacity':
        select(monkeypatch, 'create', [repository], capacity=(False, None))
    elif stage == 'parent':
        select(monkeypatch, 'create', [repository], [None])
    elif stage == 'checksum':
        select(monkeypatch, 'restore', [repository], [None])
    elif stage == 'output_parent':
        select(monkeypatch, 'restore', [repository, None], ['a' * 64])
    else:
        select(monkeypatch, 'restore', [repository, tmp_path], ['a' * 64, None])
    ui.show_incremental_backup(frame)
    assert not frame.queued and not repository.exists() and not frame.outputs


@pytest.mark.parametrize('change', ['same_path_replacement', 'root_change', 'close', 'cancel'])
def test_queued_snapshot_checks_actual_library_scope_before_any_write(frame, tmp_path, monkeypatch, change):
    repository = tmp_path / 'repository'
    incremental_backup.initialize_repository(repository)
    select(monkeypatch, 'create', [repository], [''])
    ui.show_incremental_backup(frame)
    if change == 'same_path_replacement':
        frame.library = LibraryApp(frame.library.root)
    elif change == 'root_change':
        frame.library.root = tmp_path / 'other-library'
    elif change == 'close':
        frame._closing = True
    else:
        frame.cancel_event.set()
    with pytest.raises(InterruptedError):
        execute(frame)
    assert not list((repository / 'snapshots').iterdir())
    assert not frame.outputs


def test_late_scope_change_suppresses_old_ui_but_preserves_committed_result(frame, tmp_path, monkeypatch):
    repository = tmp_path / 'repository'
    incremental_backup.initialize_repository(repository)
    select(monkeypatch, 'create', [repository], [''])
    ui.show_incremental_backup(frame)
    _, operation, done = frame.queued[-1]
    result = operation()
    frame.library = LibraryApp(frame.library.root)
    done(result)
    assert not frame.outputs
    assert incremental_backup.verify_snapshot(repository, result['snapshot_sha256'])['payloads_verified']


def test_late_cancel_still_displays_committed_snapshot_identity(frame, tmp_path, monkeypatch):
    repository = tmp_path / 'repository'
    incremental_backup.initialize_repository(repository)
    select(monkeypatch, 'create', [repository], [''])
    ui.show_incremental_backup(frame)
    _, operation, done = frame.queued[-1]
    result = operation()
    frame.cancel_event.set()
    done(result)
    assert result['published'] and result['snapshot_sha256'] in frame.outputs[-1][1]


@pytest.mark.parametrize('invalid', ['../escape', 'a/b', 'NUL', ''])
def test_new_repository_folder_name_cannot_escape_explicit_parent(frame, tmp_path, monkeypatch, invalid):
    select(monkeypatch, 'init', [tmp_path], [invalid])
    ui.show_incremental_backup(frame)
    assert not frame.queued and frame.messages
    assert not (tmp_path.parent / 'escape').exists()


def test_invalid_independent_token_fails_before_queue(frame, tmp_path, monkeypatch):
    select(monkeypatch, 'verify', [tmp_path / 'repository'], ['not-a-checksum'])
    ui.show_incremental_backup(frame)
    assert not frame.queued and 'SHA256' in frame.messages[-1]


def test_native_entry_registers_one_stable_shared_command(frame, monkeypatch):
    events, registrations = [], []
    item = SimpleNamespace()
    menu = SimpleNamespace(Append=lambda identity, label: item)
    frame.menu_bar = SimpleNamespace(FindMenu=lambda label: 0, GetMenu=lambda index: menu)
    frame.Bind = lambda event, handler, selected: events.append((handler, selected))
    monkeypatch.setitem(sys.modules, 'wx',
                        SimpleNamespace(NOT_FOUND=-1, ID_ANY=-1, EVT_MENU=object()))
    from carr_library.ui import keyboard_settings
    monkeypatch.setattr(keyboard_settings, 'register_menu_command',
                        lambda parent, spec, selected: registrations.append((parent, spec, selected)))
    assert ui.install_incremental_backup(frame) is item
    assert len(events) == len(registrations) == 1
    assert registrations[0][1].command_id == 'library.incremental_backup'
    calls = []
    monkeypatch.setattr(ui, 'show_incremental_backup', lambda parent, event: calls.append(parent))
    events[0][0](None)
    assert calls == [frame]


def test_unknown_durability_and_cleanup_outcomes_remain_truthful():
    message = ui._result_text('create', dict(snapshot_sha256='a' * 64,
        backup_manifest_sha256='b' * 64, new_chunks=2, reused_chunks=4,
        new_bytes=123, reused_bytes=456, durability_confirmed=False))
    assert 'published' in message.casefold() and 'did not confirm durability' in message
    message = ui._result_text('restore', dict(path='/new-library', staging_cleanup_pending=True,
        retained_temporary_directory='/retained-private-copy'))
    assert 'operation completed' in message.casefold() and '/retained-private-copy' in message


@pytest.mark.parametrize('profile', [LARGE_SOURCE_PROFILE, RESEARCH_LIBRARY_PROFILE])
def test_selected_capacity_crosses_real_incremental_create_export_restore(frame, tmp_path, monkeypatch, profile):
    source = tmp_path / 'prepared-original.txt'
    raw = b'Prepared original remains inert after restore.'
    source.write_bytes(raw)
    source_profile = OriginalTextProfile(len(raw), len(raw), 1)
    metadata = dict(title='Prepared original', authors=[], language=None,
        edition=None, volume=None, collections=[], work_id=uuid4().hex,
        edition_id=uuid4().hex)
    request = worker.prepare_request(frame.library.root, frame.workspace, source,
        metadata, Config(), expected_manifest=inspect_source(source, source_profile).manifest(),
        source_profile=source_profile)
    assert request['state'] == 'pending'
    original_assets = {path.name: path.read_bytes() for path in frame.library.assets_dir.iterdir()
                       if path.is_file()}
    def no_implicit_import(*args, **kwargs):
        raise AssertionError('Backup, verify and fresh restore must not run the prepared import.')
    monkeypatch.setattr(worker, '_invoke', no_implicit_import)
    repository = tmp_path / 'repository'
    incremental_backup.initialize_repository(repository)
    choice = (True, profile)
    select(monkeypatch, 'create', [repository], [''], capacity=choice)
    ui.show_incremental_backup(frame)
    created = execute(frame)
    assert created['capacity_profile'] == profile and created['published']
    assert profile in frame.outputs[-1][1]
    token = created['snapshot_sha256']
    source.unlink()  # Only the actual snapshot can now supply this pending original.
    select(monkeypatch, 'verify', [repository], [token], capacity=choice)
    ui.show_incremental_backup(frame)
    assert execute(frame)['payloads_verified']
    select(monkeypatch, 'materialize', [repository, tmp_path], [token, 'profiled-full'], capacity=choice)
    ui.show_incremental_backup(frame)
    exported = execute(frame)
    manifest = json.loads((Path(exported['path']) / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['version'] == 6 and manifest['capacity_profile'] == profile
    select(monkeypatch, 'restore', [repository, tmp_path], [token, 'profiled-restored'], capacity=choice)
    ui.show_incremental_backup(frame)
    restored = execute(frame)
    app = LibraryApp(Path(restored['path']))
    try:
        assert app.search(frame.workspace, 'Railway')[0].quote == 'Railway'
        rows = app.import_requests(frame.workspace)
        assert len(rows) == 1 and rows[0]['request_id'] == request['request_id']
        assert rows[0]['state'] == 'pending' and rows[0]['result'] is None
        rebound = worker.load_request(app.root, request['request_id'])
        stable = ('version', 'request_id', 'workspace', 'metadata', 'config',
                  'expected_manifest', 'source_profile', 'state')
        assert {key: rebound[key] for key in stable} == {key: request[key] for key in stable}
        assert rebound['data_dir'] == str(app.root)
        assert Path(rebound['source']).parent == app.assets_dir
        assert Path(rebound['source']).read_bytes() == raw
        assert not any(key in rebound for key in
                       ('attempt', 'publication_candidate', 'publication_watermark'))
        assert all((app.assets_dir / name).read_bytes() == value
                   for name, value in original_assets.items())
    finally:
        assert app.close_search()
    assert frame.library.root == tmp_path / 'library' and frame.opened == []
    assert worker.load_request(frame.library.root, request['request_id']) == request
    assert not source.exists()
    assert all((frame.library.assets_dir / name).read_bytes() == value
               for name, value in original_assets.items())


def test_capacity_review_owner_change_refuses_before_queue(frame, tmp_path, monkeypatch):
    repository = tmp_path / 'repository'
    select(monkeypatch, 'create', [repository], [''])
    original = frame.library
    before = {path.relative_to(original.root): path.read_bytes()
              for path in original.root.rglob('*') if path.is_file()}
    def choose(parent):
        frame.library = LibraryApp(tmp_path / 'replacement')
        return True, RESEARCH_LIBRARY_PROFILE
    monkeypatch.setattr(ui, 'choose_backup_capacity', choose)
    ui.show_incremental_backup(frame)
    assert frame.library is not original and not frame.queued
    assert not frame.messages and not frame.outputs  # The replaced owner receives no old-scope UI.
    assert {path.relative_to(original.root): path.read_bytes()
            for path in original.root.rglob('*') if path.is_file()} == before
    assert not repository.exists()
