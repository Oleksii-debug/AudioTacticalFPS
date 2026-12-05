"""The final Stop dispatch cannot invalidate either already hashed component."""
from contextlib import contextmanager
import os
from pathlib import Path

import pytest

from carr_library import library_backup as backup, pending_backup as pending
from .test_res12_final_payload_admission import library


def _prepare(library, tmp_path, with_pending, route):
    app, relative = library
    workspace = app.create_workspace('Synthetic final settlement')
    batch = None
    if with_pending:
        queued = tmp_path / 'queued.txt'
        queued.write_text('Unfinished synthetic source.', encoding='utf-8')
        batch = app.plan_import_batch(workspace, [queued])['batch_id']
    archive, target = tmp_path / 'archive', tmp_path / 'target'
    digest = backup.create_backup(app, archive) if route == 'restore' else None
    return app, relative, workspace, batch, archive, target, digest


def _committed(target, route):
    if route == 'backup':
        return (target / backup.MANIFEST).is_file()
    return not (target / backup.INCOMPLETE).exists()


def _perform(app, archive, target, digest, route, cancelled):
    if route == 'backup':
        return backup.create_backup(app, target, cancelled=cancelled)
    return backup.restore_backup(archive, target, digest, cancelled=cancelled)


def _assert_clean(app, archive, target, digest, route, result, relative):
    assert _committed(target, route)
    if route == 'backup':
        backup.verify_backup(target, result)
    else:
        backup.verify_backup(archive, digest)
        assert (target / relative).read_bytes() == (app.root / relative).read_bytes()


def _append(path):
    before = path.read_bytes()
    assert before
    path.write_bytes(before + b'controlled-drift')
    assert path.read_bytes() != before


@pytest.mark.parametrize('route', ['backup', 'restore'])
@pytest.mark.parametrize('with_pending', [False, True])
@pytest.mark.parametrize('damage', ['database', 'original', 'sidecar', 'stop', 'none'])
def test_last_callback_cannot_invalidate_library(library, tmp_path, monkeypatch,
                                                 route, with_pending, damage):
    app, relative, _, _, archive, target, digest = _prepare(library, tmp_path, with_pending, route)
    real_verify = backup._verify_published_payloads
    real_hash = backup.sha256_file
    armed = False
    attempts = []
    late_hashes = []

    def final_readback(*args, **kwargs):
        nonlocal armed
        result = real_verify(*args, **kwargs)
        if args[0] == target:
            armed = True
        return result

    def observed_hash(path, *args, **kwargs):
        path = Path(path)
        if armed and not _committed(target, route) and path.is_relative_to(target):
            late_hashes.append(path)
        return real_hash(path, *args, **kwargs)

    def cancelled():
        if armed and not attempts and not _committed(target, route):
            attempts.append(damage)
            if damage == 'stop':
                return True
            if damage == 'database':
                _append(target / backup.DATABASE)
            elif damage == 'original':
                _append(next((target / backup.ORIGINALS).iterdir()))
            elif damage == 'sidecar':
                direct = target / relative
                _append(direct if direct.is_file() else target / backup.SIDECARS / relative)
        return False

    monkeypatch.setattr(backup, '_verify_published_payloads', final_readback)
    monkeypatch.setattr(backup, 'sha256_file', observed_hash)
    if damage == 'none':
        result = _perform(app, archive, target, digest, route, cancelled)
        _assert_clean(app, archive, target, digest, route, result, relative)
    else:
        error = InterruptedError if damage == 'stop' else ValueError
        with pytest.raises(error):
            _perform(app, archive, target, digest, route, cancelled)
        assert not _committed(target, route)
        if route == 'restore':
            assert (target / backup.INCOMPLETE).is_file()
            backup.verify_backup(archive, digest)
    assert armed and attempts == [damage]
    # POSIX keeps the metadata-only settlement. Windows needs one final
    # streaming digest pass after the last Stop, never repeated per member.
    if damage == 'none' and backup._needs_final_library_digest():
        assert len(late_hashes) == len(set(late_hashes))
        assert target / backup.DATABASE in late_hashes
        assert any(path.parent == target / backup.ORIGINALS for path in late_hashes)
        assert any(path.name == Path(relative).name for path in late_hashes)
    else:
        assert not late_hashes
    assert (app.root / relative).is_file()


@pytest.mark.parametrize('route', ['backup', 'restore'])
@pytest.mark.parametrize('damage', ['batch', 'journal', 'extra', 'none'])
def test_last_callback_cannot_invalidate_pending(library, tmp_path, monkeypatch, route, damage):
    app, relative, workspace, batch, archive, target, digest = _prepare(library, tmp_path, True, route)
    real_verify = backup._verify_published_payloads
    real_pending = pending._admitted_published_pending
    payload_done = False
    pending_done = False
    attempts = []
    blocked = []
    pending_root = target / backup.PENDING if route == 'backup' else target

    def final_readback(*args, **kwargs):
        nonlocal payload_done
        result = real_verify(*args, **kwargs)
        if args[0] == target:
            payload_done = True
        return result

    @contextmanager
    def final_pending(*args, **kwargs):
        nonlocal pending_done
        with real_pending(*args, **kwargs) as settle:
            if payload_done and args[0] == pending_root:
                pending_done = True
            yield settle

    def cancelled():
        if pending_done and not attempts and not _committed(target, route):
            attempts.append(damage)
            receipt = pending_root / 'import-batches' / (batch + '.json')
            if damage == 'batch':
                _append(receipt)
            elif damage == 'journal':
                try:
                    _append(pending_root / 'imports.sqlite')
                except PermissionError:
                    blocked.append(True)
            elif damage == 'extra':
                extra = receipt.parent / ('a' * 32 + '.json')
                assert not extra.exists()
                extra.write_bytes(b'{}')
        return False

    monkeypatch.setattr(backup, '_verify_published_payloads', final_readback)
    monkeypatch.setattr(pending, '_admitted_published_pending', final_pending)
    if damage == 'none' or (damage == 'journal' and os.name == 'nt'):
        result = _perform(app, archive, target, digest, route, cancelled)
        _assert_clean(app, archive, target, digest, route, result, relative)
        assert bool(blocked) == (damage == 'journal')
        # After the outer commit the journal lease must be released again.
        if damage == 'journal':
            journal = pending_root / 'imports.sqlite'
            with journal.open('r+b') as handle:
                assert handle.read(1)
    else:
        with pytest.raises(ValueError):
            _perform(app, archive, target, digest, route, cancelled)
        assert not _committed(target, route)
        assert not blocked
        if route == 'restore':
            backup.verify_backup(archive, digest)
    assert payload_done and pending_done and attempts == [damage]
