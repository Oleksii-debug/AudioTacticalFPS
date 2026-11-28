"""Canonical portable-name fixes applied to the existing historical read adapter."""
from hashlib import sha256
import json

import pytest

from carr_library.backup_legacy_state import validate_state, verify_state
from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from .backup_compat_fixture import create_historical_backup


def entry(name, data=b'x'):
    return {'filename': name, 'size_bytes': len(data), 'sha256': sha256(data).hexdigest()}


@pytest.mark.parametrize('name', [
    '.', 'draft?.json', 'draft*.json', 'draft".json', 'draft<.json',
    'draft>.json', 'folder/part|one.json', 'COM\u00b9.json',
    'folder/LPT\u00b2.json', 'com\u00b3.txt', 'CONIN$', 'conout$.json',
    'AUX .json', 'folder//part.json', 'folder\\part.json',
    'folder/NUL.txt', 'folder/ending. ', '../escaped', '/absolute', 'C:/absolute',
])
def test_invalid_legacy_names_are_refused_before_any_filesystem_read(tmp_path, name):
    target = tmp_path / 'new-destination'
    with pytest.raises(ValueError, match='Invalid portable legacy'):
        verify_state(tmp_path / 'absent-source', target, [entry(name)])
    assert not target.exists()


@pytest.mark.parametrize('names', [
    ('voice.json', 'VOICE.JSON'),
    ('A/one.json', 'a/two.json'),
    ('caf\u00e9/one.json', 'cafe\u0301/two.json'),
    ('caf\u00e9.json', 'cafe\u0301.json'),
    ('folder', 'folder/item.json'),
    ('folder/item.json', 'folder'),
])
def test_legacy_aliases_and_file_directory_conflicts_precede_destination_creation(tmp_path, names):
    target = tmp_path / 'new-destination'
    with pytest.raises(ValueError, match='Conflicting'):
        verify_state(tmp_path / 'absent-source', target, [entry(name) for name in names])
    assert not target.exists()


def test_ordinary_unicode_and_exact_shared_ancestors_remain_valid():
    validate_state([entry('Folder/one.json'), entry('Folder/two.json'),
                    entry('Other/one.json'), entry('knihy/Голос.json'),
                    entry('folder2/COM10.json'), entry('folder2/.draft.json')])


def test_actual_historical_unicode_copy_keeps_exact_original_and_streamed_bytes(tmp_path):
    source, target = tmp_path / 'source', tmp_path / 'target'
    values = {'knihy/Голос.json': 'Точний незмінний оригінал'.encode('utf-8'),
              'Folder/one.json': b'one', 'Folder/two.json': b'two',
              'folder2/COM10.json': b'ordinary device-like name',
              'folder2/.draft.json': b''}
    for name, data in values.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    entries = [entry(name, data) for name, data in values.items()]
    verify_state(source, target, entries)
    verify_state(target, None, entries)
    assert {name: (source / name).read_bytes() for name in values} == values
    assert {name: (target / name).read_bytes() for name in values} == values


@pytest.mark.parametrize('names', [
    ('draft?.json',),
    ('A/one.json', 'a/two.json'),
    ('caf\u00e9/one.json', 'cafe\u0301/two.json'),
    ('folder', 'folder/item.json'),
])
def test_full_legacy_restore_dispatch_rejects_portability_before_missing_payload_or_publish(tmp_path, names):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Original library')
    original = app.add_text(workspace, 'Original', 'Unchanged verified source.')
    backup = tmp_path / 'backup'
    create_historical_backup(app, backup)
    manifest_path = backup / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    assert manifest['version'] == 2
    manifest.update(version=3, state=[entry(name) for name in names],
                    generated_audio_included=False)
    raw = (json.dumps(manifest, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')
    manifest_path.write_bytes(raw)
    database_before = app.database.read_bytes()
    destination = tmp_path / 'rejected'
    with pytest.raises(ValueError, match='Invalid portable legacy|Conflicting legacy'):
        restore_backup(backup, destination, sha256(raw).hexdigest())
    assert not destination.exists()
    assert manifest_path.read_bytes() == raw
    assert app.database.read_bytes() == database_before
    assert app.search(workspace, 'Unchanged')[0].edition_id == original['edition']


def test_historical_depth_preserves_legacy_recovery_without_relaxing_typed_state():
    from carr_library.backup_files import portable_relative
    from carr_library.backup_legacy_state import relative_name
    historical = "/".join(["a"] * 20) + "/empty.txt"
    assert relative_name(historical).as_posix() == historical
    validate_state([entry(historical, b"")])
    with pytest.raises(ValueError, match="Invalid portable relative"):
        portable_relative(historical)
    assert portable_relative("/".join(["a"] * 15) + "/x").parts == (*(["a"] * 15), "x")


@pytest.mark.parametrize("name", ["/".join(["a"] * 2049), "a" * 4097])
def test_historical_depth_still_has_a_finite_portable_character_budget(tmp_path, name):
    target = tmp_path / "uncreated"
    with pytest.raises(ValueError, match="Invalid portable legacy"):
        verify_state(tmp_path / "missing", target, [entry(name)])
    assert not target.exists()


def test_historical_manifest_keeps_unicode_siblings_and_exact_byte_budgets():
    entries = [entry('knihy/\u0413\u043e\u043b\u043e\u0441.json'),
               entry('Folder/one.json'), entry('Folder/two.json'),
               entry('Other/COM10.json'), entry('Other/.draft.json')]
    validate_state(entries, max_files=5, max_bytes=5)
    with pytest.raises(ValueError, match='budget'):
        validate_state(entries, max_bytes=4)


def seal(folder, manifest):
    raw = (json.dumps(manifest, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')
    (folder / 'manifest.json').write_bytes(raw)
    return sha256(raw).hexdigest(), raw


def historical_fixture(tmp_path, payloads):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Canonical snapshot')
    source = tmp_path / 'canonical-backup'
    create_historical_backup(app, source)
    manifest = json.loads((source / 'manifest.json').read_bytes())
    assert manifest['version'] == 2
    state = source / 'state'
    state.mkdir()
    for name, raw in payloads.items():
        target = state / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    manifest.update(version=3, state=[entry(name, raw) for name, raw in payloads.items()],
                    generated_audio_included=False)
    digest, raw = seal(source, manifest)
    return source, manifest, digest, raw


def test_portable_historical_state_restores_and_rebacks_exact_inert_bytes(tmp_path):
    payloads = {'knihy/\u0413\u043e\u043b\u043e\u0441.json': b'{"saved":"source"}\n',
                'Folder/COM10.json': b'{"saved":"another"}\r\n'}
    source, _, digest, manifest_raw = historical_fixture(tmp_path, payloads)
    before = {p.relative_to(source).as_posix(): p.read_bytes()
              for p in source.rglob('*') if p.is_file()}
    verify_backup(source, digest)
    restored = restore_backup(source, tmp_path / 'restored', digest)
    retained = restored / 'state' / 'historical-backups' / digest
    assert (retained / 'manifest.json').read_bytes() == manifest_raw
    for name, raw in payloads.items():
        assert (retained / 'files' / sha256(name.encode('utf-8')).hexdigest()).read_bytes() == raw
    assert not (restored / 'state' / 'knihy').exists()
    backup_again = tmp_path / 'backup-again'
    new_digest = create_backup(LibraryApp(restored), backup_again)
    verify_backup(backup_again, new_digest)
    second = restore_backup(backup_again, tmp_path / 'second', new_digest)
    again = second / 'state' / 'historical-backups' / digest
    assert {p.relative_to(again).as_posix(): p.read_bytes()
            for p in again.rglob('*') if p.is_file()} == {
                p.relative_to(retained).as_posix(): p.read_bytes()
                for p in retained.rglob('*') if p.is_file()}
    assert {p.relative_to(source).as_posix(): p.read_bytes()
            for p in source.rglob('*') if p.is_file()} == before


def test_invalid_historical_manifest_is_rejected_without_restore_publication(tmp_path):
    source, manifest, _, _ = historical_fixture(tmp_path, {})
    manifest['state'] = [entry('A/one.json'), entry('a/two.json')]
    digest, raw = seal(source, manifest)
    destination = tmp_path / 'rejected'
    with pytest.raises(ValueError, match='Conflicting'):
        verify_backup(source, digest)
    with pytest.raises(ValueError, match='Conflicting'):
        restore_backup(source, destination, digest)
    assert not destination.exists()
    assert (source / 'manifest.json').read_bytes() == raw
    assert tuple((source / 'state').iterdir()) == ()
