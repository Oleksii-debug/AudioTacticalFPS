"""Pending-import stable admission, cancellation, and legacy source proof."""
from contextlib import contextmanager, closing
from hashlib import sha256
import json
import os
import sqlite3

import pytest
from carr_library import pending_backup as pending


def _source(tmp_path, data=b'abc'):
    source = tmp_path / 'source.txt'
    source.write_bytes(data)
    return source, dict(filename=source.name, size_bytes=len(data), sha256=sha256(data).hexdigest())


def _spy(monkeypatch, *, on_open=lambda: None, on_read=lambda data: None):
    real = pending.verified_reader
    calls = []

    @contextmanager
    def reader(*args, **kwargs):
        with real(*args, **kwargs) as stream:
            on_open()

            class Spy:
                def fileno(self):
                    return stream.fileno()

                def read(self, n):
                    calls.append(n)
                    data = stream.read(n)
                    on_read(data)
                    return data

            yield Spy()

    monkeypatch.setattr(pending, 'verified_reader', reader)
    return calls


@pytest.mark.parametrize('size', [1, 17, 1000])
def test_read_uses_admitted_size(tmp_path, monkeypatch, size):
    source, _ = _source(tmp_path, b'x' * size)
    calls = _spy(monkeypatch)
    assert pending._read(source, 64 * 1024 * 1024) == b'x' * size
    assert calls == [size + 1]


def test_read_pre_cancel_does_not_open(tmp_path, monkeypatch):
    source, _ = _source(tmp_path)
    calls = _spy(monkeypatch)
    with pytest.raises(InterruptedError):
        pending._read(source, 100, cancelled=lambda: True)
    assert calls == []


def test_read_cancel_during_read(tmp_path, monkeypatch):
    source, _ = _source(tmp_path)
    stopped = []
    _spy(monkeypatch, on_read=lambda _: stopped.append(True))
    with pytest.raises(InterruptedError):
        pending._read(source, 100, cancelled=lambda: bool(stopped))


@pytest.mark.parametrize('data', [b'', b'abc', b'a' * (1024 * 1024 + 3)], ids=['empty', 'small', 'multiblock'])
def test_copy_pre_cancel_creates_nothing(tmp_path, data):
    source, entry = _source(tmp_path, data)
    target = tmp_path / 'new' / 'output.txt'
    with pytest.raises(InterruptedError):
        pending._copy(source, target, entry, lambda: True)
    assert not target.parent.exists()


def test_copy_cancel_on_open_creates_nothing(tmp_path, monkeypatch):
    source, entry = _source(tmp_path)
    target = tmp_path / 'new' / 'output.txt'
    stopped = []
    calls = _spy(monkeypatch, on_open=lambda: stopped.append(True))
    with pytest.raises(InterruptedError):
        pending._copy(source, target, entry, lambda: bool(stopped))
    assert not target.parent.exists()
    assert calls == []


@pytest.mark.parametrize('operation', ['copy', 'entry'])
def test_cancel_on_eof(tmp_path, monkeypatch, operation):
    source, entry = _source(tmp_path)
    stopped = []
    _spy(monkeypatch, on_read=lambda data: stopped.append(True) if not data else None)
    with pytest.raises(InterruptedError):
        if operation == 'copy':
            pending._copy(source, tmp_path / 'copy.txt', entry, lambda: bool(stopped))
        else:
            pending._entry(source, source.name, lambda: bool(stopped))


@pytest.mark.parametrize('data', [b'', b'abc', b'a' * (1024 * 1024 + 3)], ids=['empty', 'small', 'multiblock'])
@pytest.mark.parametrize('operation', ['copy', 'entry'])
def test_streamed_exact_budget(tmp_path, monkeypatch, data, operation):
    source, entry = _source(tmp_path, data)
    calls = _spy(monkeypatch)
    if operation == 'copy':
        target = tmp_path / 'copy.txt'
        pending._copy(source, target, entry, lambda: False)
        assert target.read_bytes() == data
    else:
        assert pending._entry(source, source.name, lambda: False) == entry
    assert calls[-1] == 1
    assert calls[0] == min(1024 * 1024, len(data) + 1)


def test_entry_pre_cancel_empty_file(tmp_path, monkeypatch):
    source, _ = _source(tmp_path, b'')
    calls = _spy(monkeypatch)
    with pytest.raises(InterruptedError):
        pending._entry(source, source.name, lambda: True)
    assert calls == []


def test_copy_conflict_preserves_destination(tmp_path):
    source, entry = _source(tmp_path)
    target = tmp_path / 'copy.txt'
    target.write_bytes(b'old')
    with pytest.raises(FileExistsError):
        pending._copy(source, target, entry, lambda: False)
    assert target.read_bytes() == b'old'


def test_copy_enospc_is_not_success(tmp_path, monkeypatch):
    source, entry = _source(tmp_path)
    target = tmp_path / 'copy.txt'
    def fail(_):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(pending.os, 'fsync', fail)
    with pytest.raises(OSError) as exc:
        pending._copy(source, target, entry, lambda: False)
    assert exc.value.errno == 28


def test_read_rejects_replaced_file(tmp_path, monkeypatch):
    source, _ = _source(tmp_path)
    replacement = tmp_path / 'replacement.txt'
    replacement.write_bytes(b'xyz')
    real = pending.verified_reader

    @contextmanager
    def swapped(*args, **kwargs):
        os.replace(replacement, source)
        with real(*args, **kwargs) as stream:
            yield stream

    monkeypatch.setattr(pending, 'verified_reader', swapped)
    with pytest.raises((RuntimeError, ValueError)):
        pending._read(source, 100)


def _journal(db, text, digest, *, count=1):
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE checkpoint(job TEXT, ordinal INTEGER, payload TEXT)')
    jobs = {}
    for i in range(count):
        job = 'job' + str(i)
        jobs[job] = {'id': job, 'asset': digest, 'count': 1,
                     'config': json.dumps({'kind': 'logical_segment'})}
        payload = dict(raw_text=text, provenance=dict(asset_sha256=digest, method='strict_utf8'),
                       status='candidate', blocks=[], warnings=[])
        db.execute('INSERT INTO checkpoint VALUES (?, 1, ?)', (job, json.dumps(payload)))
    return jobs


def test_checkpoint_valid(tmp_path):
    source, asset = _source(tmp_path, 'Привіт'.encode())
    asset['mime'] = 'text/plain'
    with closing(sqlite3.connect(':memory:')) as db:
        jobs = _journal(db, 'Привіт', asset['sha256'])
        pending._source_checkpoints(asset, source, jobs, db, lambda: False)


def test_checkpoint_rejects_changed_original_even_if_text_matches_checkpoint(tmp_path):
    source, asset = _source(tmp_path, b'abc')
    asset['mime'] = 'text/plain'
    source.write_bytes(b'xyz')
    with closing(sqlite3.connect(':memory:')) as db:
        jobs = _journal(db, 'xyz', asset['sha256'])
        with pytest.raises(ValueError, match='checksum'):
            pending._source_checkpoints(asset, source, jobs, db, lambda: False)


def test_checkpoint_rejects_changed_text(tmp_path):
    source, asset = _source(tmp_path)
    asset['mime'] = 'text/plain'
    with closing(sqlite3.connect(':memory:')) as db:
        jobs = _journal(db, 'xyz', asset['sha256'])
        with pytest.raises(ValueError, match='exact original'):
            pending._source_checkpoints(asset, source, jobs, db, lambda: False)


def test_checkpoint_pre_cancel(tmp_path):
    source, asset = _source(tmp_path)
    asset['mime'] = 'text/plain'
    with closing(sqlite3.connect(':memory:')) as db:
        jobs = _journal(db, 'abc', asset['sha256'])
        with pytest.raises(InterruptedError):
            pending._source_checkpoints(asset, source, jobs, db, lambda: True)


def test_checkpoint_cancel_before_row_decode(tmp_path, monkeypatch):
    source, asset = _source(tmp_path)
    asset['mime'] = 'text/plain'
    stopped = []
    with closing(sqlite3.connect(':memory:')) as db:
        jobs = _journal(db, 'abc', asset['sha256'])
        def stop(_):
            stopped.append(True)
        db.set_trace_callback(stop)
        with pytest.raises(InterruptedError):
            pending._source_checkpoints(asset, source, jobs, db, lambda: bool(stopped))


def test_checkpoint_multiple_jobs_read_original_once(tmp_path, monkeypatch):
    source, asset = _source(tmp_path)
    asset['mime'] = 'text/plain'
    calls = _spy(monkeypatch)
    with closing(sqlite3.connect(':memory:')) as db:
        jobs = _journal(db, 'abc', asset['sha256'], count=3)
        pending._source_checkpoints(asset, source, jobs, db, lambda: False)
    assert len(calls) == 1
