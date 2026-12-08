"""Receive both snapshot integrity and native empty mutex compatibility."""
from contextlib import contextmanager
import os

import pytest

from carr_library.security._files import TrustError
from carr_library.security import schema_transition_snapshot as snapshots


GUARDS = ('.carr-ingest-writer.lock', 'keyboard-shortcuts.json.lock',
          'runtime/resources/.admission.lock')


@pytest.mark.parametrize('relative', GUARDS)
def test_empty_mutex_is_observed_without_reading_its_locked_byte(tmp_path, monkeypatch, relative):
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    before = snapshots.payload_snapshot(tmp_path, lambda: None)
    path.touch()
    actual = snapshots.snapshot_reader
    observed = []

    @contextmanager
    def no_byte_read(candidate, info):
        with actual(candidate, info) as stream:
            if candidate == path:
                assert info.st_size == 0
                observed.append(candidate)
                class NoRead:
                    def read(self, *args):
                        pytest.fail('A held empty mutex must not read byte zero.')
                yield NoRead()
            else:
                yield stream

    monkeypatch.setattr(snapshots, 'snapshot_reader', no_byte_read)
    assert snapshots.payload_snapshot(tmp_path, lambda: None) == before
    assert observed == [path]


@pytest.mark.parametrize('relative', GUARDS)
def test_empty_mutex_final_checkpoint_is_sealed(tmp_path, relative):
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    calls = []
    def check():
        calls.append(None)
        # Directory visits precede the checkpoint inside the open snapshot.
        if len(calls) == len(path.relative_to(tmp_path).parts) + 1:
            path.write_bytes(b'changed')
    with pytest.raises(TrustError):
        snapshots.payload_snapshot(tmp_path, check)
    assert path.read_bytes() == b'changed'


@pytest.mark.parametrize('relative', GUARDS)
def test_nonempty_mutex_remains_payload(tmp_path, relative):
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    before = snapshots.payload_snapshot(tmp_path, lambda: None)
    path.write_bytes(b'private synthetic payload')
    after = snapshots.payload_snapshot(tmp_path, lambda: None)
    assert after['files'] == before['files'] + 1
    assert after['bytes'] == before['bytes'] + path.stat().st_size
    assert after['sha256'] != before['sha256']


def test_walk_error_cannot_return_partial_inventory(tmp_path, monkeypatch):
    nested = tmp_path / 'unreadable'
    nested.mkdir()
    (nested / 'preserve.bin').write_bytes(b'synthetic')
    actual = os.scandir
    def fail_nested(path):
        if os.fspath(path) == os.fspath(nested):
            raise PermissionError('synthetic enumeration failure')
        return actual(path)
    monkeypatch.setattr(os, 'scandir', fail_nested)
    with pytest.raises(TrustError, match='could not be enumerated completely'):
        snapshots.payload_snapshot(tmp_path, lambda: None)


@pytest.mark.parametrize('relative', GUARDS)
@pytest.mark.parametrize('damage', ['grow', 'remove', 'replace'])
def test_empty_mutex_post_close_checkpoint_is_sealed(tmp_path, monkeypatch, relative, damage):
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    actual = snapshots.snapshot_reader
    closed = False
    changed = False

    @contextmanager
    def mark_closed(candidate, info):
        nonlocal closed
        with actual(candidate, info) as stream:
            yield stream
        if candidate == path:
            closed = True

    def check():
        nonlocal changed
        if not closed or changed:
            return
        changed = True
        if damage == 'grow':
            path.write_bytes(b'changed')
        elif damage == 'remove':
            path.unlink()
        else:
            replacement = path.with_suffix('.replacement')
            replacement.touch()
            os.replace(replacement, path)

    monkeypatch.setattr(snapshots, 'snapshot_reader', mark_closed)
    with pytest.raises(TrustError, match='changed while reading'):
        snapshots.payload_snapshot(tmp_path, check)
    assert closed and changed
