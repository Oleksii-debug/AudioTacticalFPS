"""The complete-backup marker must bind actual published payload bytes."""
from hashlib import sha256
import json

import pytest

from carr_library import library_backup as backup
from carr_library.application import LibraryApp


@pytest.fixture
def library(tmp_path):
    app = LibraryApp(tmp_path / 'source')
    workspace = app.create_workspace('Synthetic Ukrainian library')
    app.add_text(workspace, 'Original', 'Незмінне джерело. Exact original.')
    return app, workspace


def damage(path, kind):
    raw = path.read_bytes()
    assert raw
    if kind == 'flip':
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    elif kind == 'truncate':
        path.write_bytes(raw[:-1])
    else:
        path.write_bytes(raw + b'!')


@pytest.mark.parametrize('kind', ['flip', 'truncate', 'append'])
@pytest.mark.parametrize('component', ['database', 'original', 'manifest'])
def test_backup_refuses_corrupt_stage(library, tmp_path, monkeypatch, kind, component):
    app, _ = library
    archive = tmp_path / 'archive'
    source_original = next((app.root / backup.ORIGINALS).iterdir())
    source_raw = source_original.read_bytes()
    real = backup._sync_file
    injected = []

    def corrupt(path, raw):
        real(path, raw)
        if path.name != backup.MANIFEST:
            return
        selected = {'database': path.parent / backup.DATABASE,
                    'original': path.parent / backup.ORIGINALS / source_original.name,
                    'manifest': path}[component]
        damage(selected, kind)
        injected.append(selected)

    monkeypatch.setattr(backup, '_sync_file', corrupt)
    with pytest.raises(ValueError, match='staged payload'):
        backup.create_backup(app, archive)
    assert injected and source_original.read_bytes() == source_raw
    assert not (archive / backup.MANIFEST).exists()


@pytest.mark.parametrize('kind', ['flip', 'truncate', 'append'])
@pytest.mark.parametrize('component', ['database', 'original'])
def test_restore_refuses_corrupt_stage(library, tmp_path, monkeypatch, kind, component):
    app, _ = library
    archive, target = tmp_path / 'archive', tmp_path / 'restored'
    digest = backup.create_backup(app, archive)
    archive_original = next((archive / backup.ORIGINALS).iterdir())
    source = archive / backup.DATABASE if component == 'database' else archive_original
    original = source.read_bytes()
    real = backup._sync_file
    injected = []

    def corrupt(path, raw):
        real(path, raw)
        if path.name != backup.INCOMPLETE:
            return
        # The private restore claim is prepared after all typed validators,
        # including pending import rebinding. Inject at the publication seam.
        stage = path.parent.parent
        selected = stage / backup.DATABASE if component == 'database' else stage / backup.ORIGINALS / archive_original.name
        damage(selected, kind)
        injected.append(selected)

    monkeypatch.setattr(backup, '_sync_file', corrupt)
    with pytest.raises(ValueError, match='staged payload'):
        backup.restore_backup(archive, target, digest)
    assert injected and source.read_bytes() == original
    assert (target / backup.INCOMPLETE).exists()
    assert sha256((archive / backup.MANIFEST).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize('kind', ['flip', 'truncate', 'append', 'extra'])
def test_backup_refuses_corrupt_published_pending(library, tmp_path, monkeypatch, kind):
    app, workspace = library
    source = tmp_path / 'queued.txt'
    raw = 'Незавершений імпорт. Exact queued bytes.'.encode('utf-8')
    source.write_bytes(raw)
    batch = app.plan_import_batch(workspace, [source])
    assert batch['counts']['queued'] == 1
    archive = tmp_path / 'archive'
    real = backup.publish_tree
    injected = []

    def corrupt(incoming, target, **kwargs):
        real(incoming, target, **kwargs)
        if target.name == backup.PENDING:
            selected = target / 'imports.sqlite'
            if kind == 'extra':
                (target / 'unexpected.bin').write_bytes(b'!')
            else:
                damage(selected, kind)
            injected.append(selected)

    monkeypatch.setattr(backup, 'publish_tree', corrupt)
    with pytest.raises(ValueError):
        backup.create_backup(app, archive)
    assert injected and source.read_bytes() == raw
    assert not (archive / backup.MANIFEST).exists()


def test_clean_catalog_pending_roundtrip(library, tmp_path):
    app, workspace = library
    source = tmp_path / 'queued.txt'
    source.write_bytes('Незавершений імпорт.'.encode('utf-8'))
    app.plan_import_batch(workspace, [source])
    archive, target = tmp_path / 'archive', tmp_path / 'restored'
    digest = backup.create_backup(app, archive)
    manifest = json.loads((archive / backup.MANIFEST).read_bytes())
    backup.verify_backup(archive, digest)
    backup.restore_backup(archive, target, digest)
    assert not (target / backup.INCOMPLETE).exists()
    for entry in manifest['assets']:
        path = target / backup.ORIGINALS / entry['filename']
        assert sha256(path.read_bytes()).hexdigest() == entry['sha256']
    assert sha256((target / backup.DATABASE).read_bytes()).hexdigest() == manifest['database']['sha256']


@pytest.mark.parametrize('kind', ['flip', 'truncate', 'append', 'extra-file', 'extra-root', 'missing', 'stop'])
def test_restore_refuses_pending_tree_drift(library, tmp_path, monkeypatch, kind):
    app, workspace = library
    source = tmp_path / 'queued.txt'
    raw = 'Український незавершений імпорт.'.encode('utf-8')
    source.write_bytes(raw)
    app.plan_import_batch(workspace, [source])
    archive, target = tmp_path / 'archive', tmp_path / 'restored'
    digest = backup.create_backup(app, archive)
    real = backup.publish_tree
    injected = []

    def corrupt(incoming, destination, **kwargs):
        real(incoming, destination, **kwargs)
        if destination != target / 'import-batches':
            return
        batch = next(destination.glob('*.json'))
        if kind == 'extra-file':
            (destination / ('a' * 32 + '.json')).write_bytes(b'{}')
        elif kind == 'extra-root':
            # No request records in a queued-only fixture is a valid absence.
            root = target / 'import-requests'
            if root.exists():
                (root / ('b' * 32 + '.json')).write_bytes(b'{}')
            else:
                root.mkdir()
        elif kind == 'missing':
            batch.unlink()
        elif kind != 'stop':
            damage(batch, kind)
        injected.append(batch)

    monkeypatch.setattr(backup, 'publish_tree', corrupt)
    expected = InterruptedError if kind == 'stop' else ValueError
    with pytest.raises(expected):
        backup.restore_backup(archive, target, digest,
                              cancelled=lambda: kind == 'stop' and bool(injected))
    assert injected and source.read_bytes() == raw
    assert (target / backup.INCOMPLETE).exists()
    assert sha256((archive / backup.MANIFEST).read_bytes()).hexdigest() == digest
    with pytest.raises(ValueError, match='incomplete'):
        LibraryApp(target)
