"""Late mutations must not survive final library payload admission."""
import os
from pathlib import Path

import pytest

from carr_library import library_backup as backup
from .test_res12_final_payload_admission import library


def _mutate(path):
    stamp = path.stat()
    raw = path.read_bytes()
    assert raw
    path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert path.stat().st_size == stamp.st_size
    assert path.stat().st_mtime_ns == stamp.st_mtime_ns


@pytest.mark.parametrize('route', ['backup', 'restore'])
@pytest.mark.parametrize('component', ['database', 'original', 'sidecar', 'none'])
def test_final_native_stamp(library, tmp_path, monkeypatch, route, component):
    app, relative = library
    source, target = tmp_path / 'archive', tmp_path / 'destination'
    if route == 'restore':
        digest = backup.create_backup(app, source)
        manifest_before = (source / backup.MANIFEST).read_bytes()
    real_verify, real_hash = backup._verify_published_payloads, backup.sha256_file
    active = False
    touched = []

    def final_verify(*args, **kwargs):
        nonlocal active
        assert args[0] == target
        active = True
        try:
            return real_verify(*args, **kwargs)
        finally:
            active = False

    def hash_then_change(path, *args, **kwargs):
        result = real_hash(path, *args, **kwargs)
        path = Path(path)
        matches = (
            component == 'database' and path == target / backup.DATABASE
            or component == 'original' and path.parent == target / backup.ORIGINALS
            or component == 'sidecar' and path.is_relative_to(target)
            and path.name == Path(relative).name
        )
        if active and matches and not touched:
            _mutate(path)
            touched.append(path)
        return result

    monkeypatch.setattr(backup, '_verify_published_payloads', final_verify)
    monkeypatch.setattr(backup, 'sha256_file', hash_then_change)

    def perform():
        if route == 'backup':
            return backup.create_backup(app, target)
        return backup.restore_backup(source, target, digest)

    if component == 'none':
        result = perform()
        assert not touched
        if route == 'backup':
            backup.verify_backup(target, result)
        else:
            assert not (target / backup.INCOMPLETE).exists()
    else:
        with pytest.raises(ValueError, match='changed'):
            perform()
        assert len(touched) == 1
        assert not (target / backup.MANIFEST).exists()
        if route == 'restore':
            assert (target / backup.INCOMPLETE).is_file()
    if route == 'restore':
        assert (source / backup.MANIFEST).read_bytes() == manifest_before
        backup.verify_backup(source, digest)


@pytest.mark.parametrize('route', ['backup', 'restore'])
def test_no_callback_between_final_member_admissions(library, tmp_path, monkeypatch, route):
    app, _ = library
    source, target = tmp_path / 'archive', tmp_path / 'destination'
    if route == 'restore':
        digest = backup.create_backup(app, source)
    real_verify = backup._verify_published_payloads
    real_tree = backup._verify_sidecar_tree
    real_identity = backup._identity
    active = False
    tree_done = False
    database_checked = False
    touched = False

    def final_verify(*args, **kwargs):
        nonlocal active
        active = True
        try:
            return real_verify(*args, **kwargs)
        finally:
            active = False

    def tree(*args, **kwargs):
        nonlocal tree_done
        result = real_tree(*args, **kwargs)
        if active:
            tree_done = True
        return result

    def identity(info):
        nonlocal database_checked
        result = real_identity(info)
        # A managed archive has additional root-listing callbacks after the
        # first sidecar walk. Bind the injection to actual final DB admission,
        # not to a guessed count of callbacks.
        if active and tree_done:
            current = (target / backup.DATABASE).stat()
            if (info.st_dev, info.st_ino) == (current.st_dev, current.st_ino):
                database_checked = True
        return result

    def cancelled():
        nonlocal touched
        if active and database_checked and not touched:
            _mutate(target / backup.DATABASE)
            touched = True
        return False

    monkeypatch.setattr(backup, '_verify_published_payloads', final_verify)
    monkeypatch.setattr(backup, '_verify_sidecar_tree', tree)
    monkeypatch.setattr(backup, '_identity', identity)
    if route == 'backup':
        result = backup.create_backup(app, target, cancelled=cancelled)
        assert not touched
        backup.verify_backup(target, result)
    else:
        backup.restore_backup(source, target, digest, cancelled=cancelled)
        assert not touched
        assert not (target / backup.INCOMPLETE).exists()
    assert tree_done and database_checked
