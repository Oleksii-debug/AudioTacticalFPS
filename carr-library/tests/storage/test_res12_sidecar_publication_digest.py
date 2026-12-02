"""The complete backup must publish the same sidecar bytes it admitted."""
from hashlib import sha256
import os

import pytest

from carr_library import library_backup as backup
from carr_library.application import LibraryApp
from carr_library.reader.narration import NarrationStore, new_project


@pytest.fixture
def library(tmp_path):
    app = LibraryApp(tmp_path / 'source')
    project = new_project('Незмінне джерело. Synthetic original.', title='Original')
    NarrationStore(app.root).save(project)
    relative = f'narration-projects/{project.id}.json'
    return app, relative


@pytest.mark.parametrize('route', ['backup', 'restore'])
@pytest.mark.parametrize('damage', ['same-size', 'truncate', 'append', 'hardlink'])
def test_tampered_staged_sidecar_blocks_completion(library, tmp_path, monkeypatch, route, damage):
    app, relative = library
    original = (app.root / relative).read_bytes()
    source = tmp_path / 'archive'
    destination = tmp_path / 'destination'
    if route == 'restore':
        digest = backup.create_backup(app, source)
        source_manifest = (source / backup.MANIFEST).read_bytes()
    real = backup._publish_sidecars
    injected = []

    def corrupt(stage, destination, entries, *args, **kwargs):
        path = stage / relative
        assert path.read_bytes() == original
        if damage == 'same-size':
            path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        elif damage == 'truncate':
            path.write_bytes(original[:-1])
        elif damage == 'append':
            path.write_bytes(original + b' ')
        else:
            try:
                os.link(path, tmp_path / 'foreign-link')
            except OSError as exc:
                pytest.skip(f'Hard links unavailable: {exc}')
        injected.append(path)
        return real(stage, destination, entries, *args, **kwargs)

    monkeypatch.setattr(backup, '_publish_sidecars', corrupt)
    with pytest.raises(ValueError):
        if route == 'backup':
            backup.create_backup(app, destination)
        else:
            backup.restore_backup(source, destination, digest)
    assert injected and (app.root / relative).read_bytes() == original
    assert not (destination / relative).exists()
    if route == 'backup':
        assert not (destination / backup.MANIFEST).exists()
    else:
        assert (destination / backup.INCOMPLETE).exists()
        assert (source / backup.MANIFEST).read_bytes() == source_manifest
        assert (source / relative).read_bytes() == original


def test_identical_substitution_after_digest_is_rejected(library, tmp_path, monkeypatch):
    app, relative = library
    stage, target = tmp_path / 'stage', tmp_path / 'target'
    stage.mkdir()
    target.mkdir()
    path = stage / relative
    path.parent.mkdir()
    raw = (app.root / relative).read_bytes()
    path.write_bytes(raw)
    entry = dict(path=relative, size_bytes=len(raw), sha256=sha256(raw).hexdigest())
    original_hash = backup.sha256_file

    def substitute(*args, **kwargs):
        digest = original_hash(*args, **kwargs)
        replacement = path.with_suffix('.replacement')
        replacement.write_bytes(raw)
        os.replace(replacement, path)
        return digest

    monkeypatch.setattr(backup, 'sha256_file', substitute)
    with pytest.raises(ValueError):
        backup._publish_sidecars(stage, target, [entry])
    assert path.read_bytes() == raw and not (target / relative).exists()


def test_clean_sidecar_roundtrip(library, tmp_path):
    app, relative = library
    raw = (app.root / relative).read_bytes()
    source, target = tmp_path / 'archive', tmp_path / 'restored'
    digest = backup.create_backup(app, source)
    backup.verify_backup(source, digest)
    backup.restore_backup(source, target, digest)
    assert (target / relative).read_bytes() == raw
    assert (source / relative).read_bytes() == raw
    assert not (target / backup.INCOMPLETE).exists()
