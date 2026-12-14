"""Atomic failure recovery, hostile imports and concurrent keyboard settings."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.keyboard_preferences import KeymapChangedError, KeymapError, KeymapStore, MAX_BYTES, validate_keymap
from carr_library.ui.command_registry import CommandRegistry, CommandSpec, ShortcutError


@pytest.fixture
def registry():
    return CommandRegistry((
        CommandSpec('library.import', 'Import books', default_shortcut='Ctrl+I'),
        CommandSpec('library.search', 'Search books', default_shortcut='Ctrl+F'),
        CommandSpec('reader.next', 'Next source', 'reader', 'Ctrl+PageDown'),
    ))


def test_first_run_is_read_only_and_save_roundtrips(tmp_path, registry):
    path = tmp_path / 'private' / 'keyboard-shortcuts.json'
    store = KeymapStore(path)
    assert store.load() == {}
    assert not path.parent.exists()
    expected = {'library.import': 'Ctrl+Shift+K', 'reader.next': ''}
    assert store.save({'library.import': 'control+shift+k', 'reader.next': ''}, registry) == expected
    assert KeymapStore(path).load() == expected
    assert json.loads(path.read_text()) == {'version': 1, 'bindings': expected}
    if os.name != 'nt':
        assert path.stat().st_mode & 0o777 == 0o600


def test_required_import_refuses_missing_file_without_creating_defaults(tmp_path):
    path = tmp_path / 'missing-folder' / 'selected-keymap.json'
    store = KeymapStore(path)
    with pytest.raises(KeymapError, match='no longer exists'):
        store.load(require_existing=True)
    assert not path.parent.exists()
    assert store.load() == {}


def test_required_import_accepts_an_explicit_empty_keymap(tmp_path, registry):
    path = tmp_path / 'selected-keymap.json'
    KeymapStore(path).save({}, registry)
    original = path.read_bytes()
    assert KeymapStore(path).load(require_existing=True) == {}
    assert path.read_bytes() == original


@pytest.mark.parametrize('raw', [
    b'{', b'\xff\xfe', b'[]', b'null', b'{"version":true,"bindings":{}}',
    b'{"version":1.0,"bindings":{}}', b'{"version":2,"bindings":{}}',
    b'{"version":1,"bindings":{},"extra":false}', b'{"version":1}',
    b'{"version":1,"version":1,"bindings":{}}',
    b'{"version":1,"bindings":{"library.import":"Ctrl+K","library.import":"Ctrl+J"}}',
    b'{"version":1,"bindings":[]}', b'{"version":1,"bindings":{"bad id":"Ctrl+K"}}',
    b'{"version":1,"bindings":{"library.import":true}}',
    b'{"version":1,"bindings":{"library.import":"Ctrl+C"}}',
    b'{"version":' + b'9' * 5000 + b',"bindings":{}}',
    b' ' * (MAX_BYTES + 1),
], ids=['truncated', 'non-utf8', 'array', 'null', 'bool-version', 'float-version',
        'future-version', 'unknown-field', 'missing-bindings', 'duplicate-root',
        'duplicate-command', 'array-bindings', 'invalid-id', 'bool-shortcut',
        'protected-key', 'huge-number', 'oversized'])
def test_corrupt_settings_are_never_overwritten_by_load(tmp_path, raw):
    path = tmp_path / 'keyboard-shortcuts.json'
    path.write_bytes(raw)
    with pytest.raises(KeymapError):
        KeymapStore(path).load()
    assert path.read_bytes() == raw
    assert list(tmp_path.iterdir()) == [path]


def test_oversized_binding_population_is_rejected(tmp_path):
    path = tmp_path / 'keyboard-shortcuts.json'
    path.write_text(json.dumps({'version': 1, 'bindings': {f'command.c{i}': '' for i in range(513)}}))
    with pytest.raises(KeymapError, match='512'):
        KeymapStore(path).load()


def test_invalid_save_never_changes_disk_or_caller_mapping(tmp_path, registry):
    path = tmp_path / 'keyboard-shortcuts.json'
    store = KeymapStore(path)
    store.save({'library.import': 'Ctrl+K'}, registry)
    previous = path.read_bytes()
    for invalid in ({'library.import': 'Ctrl+F'}, {'unknown.command': 'Ctrl+K'},
                    {'library.import': 'Ctrl+C'}, {'library.import': False}):
        original = invalid.copy()
        with pytest.raises(ShortcutError):
            store.save(invalid, registry)
        assert invalid == original
        assert path.read_bytes() == previous


@pytest.mark.parametrize('failure', ['replace', 'fsync'])
def test_io_failure_before_commit_preserves_previous_file_and_removes_temporary(tmp_path, registry, monkeypatch, failure):
    path = tmp_path / 'keyboard-shortcuts.json'
    store = KeymapStore(path)
    store.save({'library.import': 'Ctrl+K'}, registry)
    previous = path.read_bytes()

    def disk_failure(*args, **kwargs):
        raise OSError('Synthetic disk full')
    monkeypatch.setattr('carr_library.keyboard_preferences.os.' + failure, disk_failure)
    with pytest.raises(KeymapError, match='could not be saved'):
        store.save({'library.import': 'Ctrl+J'}, registry)
    assert path.read_bytes() == previous
    assert not list(tmp_path.glob('*.tmp'))
    assert not list(tmp_path.glob('.*.tmp'))


def test_other_window_edit_is_reported_without_losing_newer_settings(tmp_path, registry):
    path = tmp_path / 'keyboard-shortcuts.json'
    first, second = KeymapStore(path), KeymapStore(path)
    assert first.load() == second.load() == {}
    first.save({'library.import': 'Ctrl+K'}, registry)
    with pytest.raises(KeymapChangedError, match='another window'):
        second.save({'library.import': 'Ctrl+J'}, registry)
    assert KeymapStore(path).load() == {'library.import': 'Ctrl+K'}
    assert second.load() == {'library.import': 'Ctrl+K'}
    second.save({'library.import': 'Ctrl+J'}, registry)
    assert KeymapStore(path).load() == {'library.import': 'Ctrl+J'}


def test_external_deletion_is_not_silently_recreated(tmp_path, registry):
    path = tmp_path / 'keyboard-shortcuts.json'
    store = KeymapStore(path)
    store.save({'library.import': 'Ctrl+K'}, registry)
    path.unlink()
    with pytest.raises(KeymapChangedError):
        store.save({'library.import': 'Ctrl+J'}, registry)
    assert not path.exists()


def test_directory_and_symlink_targets_are_refused(tmp_path, registry):
    directory = tmp_path / 'not-a-file'
    directory.mkdir()
    for method in ('load', 'save'):
        with pytest.raises(KeymapError, match='regular file'):
            getattr(KeymapStore(directory), method)(*(() if method == 'load' else ({}, registry)))
    original = tmp_path / 'original.json'
    original.write_text('{"version":1,"bindings":{}}')
    link = tmp_path / 'link.json'
    try:
        link.symlink_to(original)
    except (OSError, NotImplementedError):
        # Windows tests require no symlink privilege; directory rejection above
        # is still exercised. The link branch is exercised on POSIX CI.
        return
    with pytest.raises(KeymapError, match='symbolic links'):
        KeymapStore(link).load()
    with pytest.raises(KeymapError, match='symbolic links'):
        KeymapStore(link).save({}, registry)
    assert original.read_text() == '{"version":1,"bindings":{}}'


def test_known_version_file_still_requires_registry_validation(tmp_path, registry):
    path = tmp_path / 'keyboard-shortcuts.json'
    raw = b'{"version":1,"bindings":{"removed.command":"Ctrl+K"}}'
    path.write_bytes(raw)
    bindings = KeymapStore(path).load()
    with pytest.raises(ShortcutError, match='Unknown command'):
        registry.validate(bindings)
    assert path.read_bytes() == raw


def test_corrupt_load_still_detects_external_change_before_explicit_repair(tmp_path, registry):
    path = tmp_path / 'keyboard-shortcuts.json'
    path.write_bytes(b'{broken JSON')
    store = KeymapStore(path)
    with pytest.raises(KeymapError):
        store.load()
    KeymapStore(path).save({'library.import': 'Ctrl+K'}, registry)
    with pytest.raises(KeymapChangedError):
        store.save({}, registry)
    assert KeymapStore(path).load() == {'library.import': 'Ctrl+K'}


def test_explicit_repair_of_unchanged_corrupt_file_is_possible(tmp_path, registry):
    path = tmp_path / 'keyboard-shortcuts.json'
    path.write_bytes(b'{broken JSON')
    store = KeymapStore(path)
    with pytest.raises(KeymapError):
        store.load()
    store.save({}, registry)
    assert KeymapStore(path).load() == {}


def test_hard_link_settings_and_lock_are_rejected_without_touching_original(tmp_path, registry):
    original = tmp_path / 'original.json'
    raw = b'{"version":1,"bindings":{}}'
    original.write_bytes(raw)
    linked = tmp_path / 'keyboard-shortcuts.json'
    os.link(original, linked)
    with pytest.raises(KeymapError, match='hard links'):
        KeymapStore(linked).load()
    with pytest.raises(KeymapError, match='hard links'):
        KeymapStore(linked).save({}, registry)
    linked.unlink()
    os.link(original, tmp_path / 'keyboard-shortcuts.json.lock')
    with pytest.raises(KeymapError, match='hard links'):
        KeymapStore(linked).save({}, registry)
    assert original.read_bytes() == raw
    assert not linked.exists()


def test_windows_reparse_attribute_is_rejected_even_without_posix_symlink(tmp_path, registry, monkeypatch):
    path = tmp_path / 'keyboard-shortcuts.json'
    raw = b'{"version":1,"bindings":{}}'
    path.write_bytes(raw)
    original = Path.lstat

    def metadata(value):
        actual = original(value)
        if value == path:
            return SimpleNamespace(st_mode=actual.st_mode, st_file_attributes=0x400)
        return actual
    monkeypatch.setattr(Path, 'lstat', metadata)
    with pytest.raises(KeymapError, match='symbolic links'):
        KeymapStore(path).load()
    with pytest.raises(KeymapError, match='symbolic links'):
        KeymapStore(path).save({}, registry)
    assert path.read_bytes() == raw


def test_backup_validator_preserves_inert_future_commands_but_requires_bounded_strict_bytes():
    assert validate_keymap(b'{"version":1,"bindings":{"future.module":"control+shift+j"}}') == {
        'future.module': 'Ctrl+Shift+J'}
    for invalid in ('{}', bytearray(b'{}'), None, b' ' * (MAX_BYTES + 1),
                    b'{"version":true,"bindings":{}}',
                    b'{"version":1,"bindings":{"future.module":"Ctrl+C"}}',
                    b'{"version":1,"bindings":{},"code":"print(1)"}'):
        with pytest.raises(KeymapError):
            validate_keymap(invalid)


def test_external_edit_during_temporary_write_is_preserved(tmp_path, registry, monkeypatch):
    path = tmp_path / 'keyboard-shortcuts.json'
    store = KeymapStore(path)
    store.save({'library.import': 'Ctrl+K'}, registry)
    external = b'{"version":1,"bindings":{"library.import":"Ctrl+Shift+J"}}'
    original = os.fsync
    edited = False

    def edit_during_flush(descriptor):
        nonlocal edited
        original(descriptor)
        if not edited:
            edited = True
            path.write_bytes(external)
    monkeypatch.setattr('carr_library.keyboard_preferences.os.fsync', edit_during_flush)
    with pytest.raises(KeymapChangedError, match='before saving'):
        store.save({'library.import': 'Ctrl+J'}, registry)
    assert path.read_bytes() == external
    assert not list(tmp_path.glob('.*.tmp'))


@pytest.mark.parametrize('route', ['keymap', 'progress'])
@pytest.mark.parametrize('phase', ['fdopen', 'fdopen-close', 'read', 'read-close', 'close', 'normal'])
def test_preference_reader_settles_owned_descriptor_without_losing_primary(tmp_path, monkeypatch, route, phase):
    from carr_library import progress

    root = tmp_path / 'Налаштування'
    root.mkdir()
    if route == 'keymap':
        path = root / 'keyboard-shortcuts.json'
        expected = {'library.import': 'Ctrl+K'}
        raw = json.dumps({'version': 1, 'bindings': expected}).encode('utf-8')
        store = KeymapStore(path)
        read = lambda: store.load(require_existing=True)
        error_type = KeymapError
    else:
        path = root / progress.FILENAME
        expected = progress.ProgressPreferences(mode='beep', interval_seconds=7)
        raw = progress.encode_preferences(expected)
        read = lambda: progress.load_preferences(root)
        error_type = OSError
    path.write_bytes(raw)
    primary = OSError('Synthetic primary preference read failure')
    secondary = OSError('Synthetic cleanup failure after release')
    actual_fdopen, actual_close = os.fdopen, os.close
    opened, closed = [], []

    class Reader:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            if phase.startswith('read'):
                raise primary
            return self.stream.read(size)

        def close(self):
            closed.append(self.stream.fileno())
            self.stream.close()
            if phase in ('read-close', 'close'):
                raise secondary

    def fdopen(fd, mode):
        opened.append(fd)
        if phase.startswith('fdopen'):
            raise primary
        return Reader(actual_fdopen(fd, mode))

    def close(fd):
        closed.append(fd)
        actual_close(fd)
        if phase == 'fdopen-close':
            raise secondary

    try:
        with monkeypatch.context() as m:
            m.setattr(os, 'fdopen', fdopen)
            m.setattr(os, 'close', close)
            if phase == 'normal':
                assert read() == expected
            else:
                with pytest.raises(error_type) as caught:
                    read()
                observed = caught.value.__cause__ if route == 'keymap' else caught.value
                assert observed is (secondary if phase == 'close' else primary)
                if phase in ('fdopen-close', 'read-close'):
                    assert any('cleanup failure' in note
                               for note in getattr(observed, '__notes__', ()))
        assert len(opened) == 1 and opened == closed
        with pytest.raises(OSError):
            os.fstat(opened[0])
    finally:
        # Keep the failing baseline runnable without leaving an open descriptor.
        for fd in opened:
            try:
                os.fstat(fd)
            except OSError:
                pass
            else:
                actual_close(fd)
    assert path.read_bytes() == raw
    assert read() == expected
    assert list(root.iterdir()) == [path]
