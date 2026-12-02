"""The commit marker must cover bytes at the final paths, not only staging."""
from pathlib import Path

import pytest

from carr_library import library_backup as backup
from carr_library.application import LibraryApp
from carr_library.reader.narration import NarrationStore, new_project


@pytest.fixture
def library(tmp_path):
    app = LibraryApp(tmp_path / 'source')
    workspace = app.create_workspace('Synthetic final publication')
    app.add_text(workspace, 'Original', 'Exact source. Незмінний матеріал.')
    project = new_project('Незмінне джерело. Synthetic original.', title='Original')
    NarrationStore(app.root).save(project)
    return app, f'narration-projects/{project.id}.json'


@pytest.mark.parametrize('route', ['backup', 'restore'])
@pytest.mark.parametrize('component', ['database', 'original', 'sidecar'])
@pytest.mark.parametrize('damage', ['same-size', 'truncate', 'append', 'missing'])
def test_final_payload_damage_blocks_commit(library, tmp_path, monkeypatch, route, component, damage):
    app, relative = library
    source, target = tmp_path / 'archive', tmp_path / 'destination'
    original = (app.root / relative).read_bytes()
    if route == 'restore':
        digest = backup.create_backup(app, source)
        source_manifest = (source / backup.MANIFEST).read_bytes()
    real = backup._publish_sidecars
    touched = []

    def corrupt(stage, destination, entries, *args, **kwargs):
        result = real(stage, destination, entries, *args, **kwargs)
        if component == 'database':
            path = target / backup.DATABASE
        elif component == 'original':
            path = next((target / backup.ORIGINALS).iterdir())
        else:
            path = destination / relative
        raw = path.read_bytes()
        assert raw
        if damage == 'same-size':
            path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        elif damage == 'truncate':
            path.write_bytes(raw[:-1])
        elif damage == 'append':
            path.write_bytes(raw + b'!')
        else:
            path.unlink()
        touched.append(path)
        return result

    monkeypatch.setattr(backup, '_publish_sidecars', corrupt)
    with pytest.raises((ValueError, OSError)):
        if route == 'backup':
            backup.create_backup(app, target)
        else:
            backup.restore_backup(source, target, digest)
    assert touched and (app.root / relative).read_bytes() == original
    if route == 'backup':
        assert not (target / backup.MANIFEST).exists()
    else:
        assert (target / backup.INCOMPLETE).exists()
        assert (source / backup.MANIFEST).read_bytes() == source_manifest
        backup.verify_backup(source, digest)


@pytest.mark.parametrize('route', ['backup', 'restore'])
def test_unlisted_final_original_blocks_commit(library, tmp_path, monkeypatch, route):
    app, _ = library
    source, target = tmp_path / 'archive', tmp_path / 'destination'
    if route == 'restore':
        digest = backup.create_backup(app, source)
    real = backup._publish_sidecars

    def add_unlisted(*args, **kwargs):
        result = real(*args, **kwargs)
        (target / backup.ORIGINALS / 'unlisted.txt').write_bytes(b'foreign')
        return result

    monkeypatch.setattr(backup, '_publish_sidecars', add_unlisted)
    with pytest.raises(ValueError):
        if route == 'backup':
            backup.create_backup(app, target)
        else:
            backup.restore_backup(source, target, digest)
    assert (target / backup.ORIGINALS / 'unlisted.txt').read_bytes() == b'foreign'
    assert not (target / backup.MANIFEST).exists()
    if route == 'restore':
        assert (target / backup.INCOMPLETE).exists()


@pytest.mark.parametrize('route', ['backup', 'restore'])
def test_stop_during_final_hash_blocks_commit(library, tmp_path, monkeypatch, route):
    app, _ = library
    source, target = tmp_path / 'archive', tmp_path / 'destination'
    if route == 'restore':
        digest = backup.create_backup(app, source)
    real = backup.sha256_file
    stopped = False

    def stop_after_read(path, *args, **kwargs):
        nonlocal stopped
        result = real(path, *args, **kwargs)
        if Path(path) == target / backup.DATABASE:
            stopped = True
        return result

    monkeypatch.setattr(backup, 'sha256_file', stop_after_read)
    with pytest.raises(InterruptedError):
        if route == 'backup':
            backup.create_backup(app, target, cancelled=lambda: stopped)
        else:
            backup.restore_backup(source, target, digest, cancelled=lambda: stopped)
    assert stopped
    assert not (target / backup.MANIFEST).exists()
    if route == 'restore':
        assert (target / backup.INCOMPLETE).exists()


def test_clean_final_payload_roundtrip(library, tmp_path):
    app, relative = library
    source, target = tmp_path / 'archive', tmp_path / 'destination'
    digest = backup.create_backup(app, source)
    backup.verify_backup(source, digest)
    backup.restore_backup(source, target, digest)
    assert (target / relative).read_bytes() == (app.root / relative).read_bytes()
    assert not (target / backup.INCOMPLETE).exists()
