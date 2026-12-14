"""Recovery draft publication and native file boundary regression tests."""
import errno
from hashlib import sha256
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from carr_library import evidence_drafts as drafts
from carr_library.ingest.writer_guard import exclusive_writer


def row(text='Початкова чернетка', revision='a' * 32):
    return drafts.EvidenceDraft('бібліотека', 'тема', 'доказ', '1' * 64, '2' * 64,
                                text, revision, '2026-01-01T00:00:00.000000Z')


def publish(store, value):
    with exclusive_writer(store.root):
        _, previous = store._read()
        store._publish({value.key: value}, previous)


@pytest.fixture
def store(tmp_path):
    result = drafts.EvidenceDrafts(tmp_path)
    publish(result, row())
    return result


def child(code, root, *, timeout=4):
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join(p for p in sys.path if p)
    return subprocess.run([sys.executable, '-c', code, str(root)], env=env,
                          capture_output=True, text=True, timeout=timeout)


@pytest.mark.skipif(not hasattr(os, 'mkfifo'), reason='native POSIX FIFO')
def test_fifo_replacement_does_not_block(store):
    code = '''
import os, sys
from pathlib import Path
from carr_library import evidence_drafts as m
s = m.EvidenceDrafts(sys.argv[1])
real = os.open
def raced(path, flags, *args, **kwargs):
    if Path(path) == s.path:
        s.path.rename(s.root / 'retained-original')
        os.mkfifo(s.path)
    return real(path, flags, *args, **kwargs)
m.os.open = raced
try:
    s.get('бібліотека', 'тема', 'доказ')
except (OSError, ValueError):
    sys.exit(0)
sys.exit(1)
'''
    result = child(code, store.root)
    assert result.returncode == 0, result.stderr
    assert (store.root / 'retained-original').is_file()


def test_fdopen_failure_does_not_leak_descriptor(store, monkeypatch):
    seen = []
    def fail(fd, *args, **kwargs):
        seen.append(fd)
        raise OSError(errno.ENOMEM, 'controlled stream failure')
    with monkeypatch.context() as patch:
        patch.setattr(drafts.os, 'fdopen', fail)
        with pytest.raises(OSError, match='controlled stream failure'):
            store._read()
    assert len(seen) == 1
    try:
        with pytest.raises(OSError) as exc:
            os.fstat(seen[0])
        assert exc.value.errno == errno.EBADF
    finally:
        try:
            os.close(seen[0])
        except OSError:
            pass


@pytest.mark.skipif(os.name != 'posix', reason='native directory descriptor')
def test_directory_replacement_rejected_before_stream_construction(store, monkeypatch):
    real_open, real_fdopen = os.open, os.fdopen
    descriptors, streams = [], []
    def raced(path, flags, *args, **kwargs):
        if Path(path) == store.path:
            store.path.rename(store.root / 'retained-original')
            store.path.mkdir()
        fd = real_open(path, flags, *args, **kwargs)
        descriptors.append(fd)
        return fd
    def observe(fd, *args, **kwargs):
        streams.append(fd)
        return real_fdopen(fd, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(drafts.os, 'open', raced)
        patch.setattr(drafts.os, 'fdopen', observe)
        with pytest.raises((OSError, ValueError)):
            store._read()
    try:
        assert descriptors and not streams
        with pytest.raises(OSError):
            os.fstat(descriptors[0])
    finally:
        for fd in descriptors:
            try:
                os.close(fd)
            except OSError:
                pass


def test_read_size_bound_matches_admitted_file(store, monkeypatch):
    real = os.fdopen
    requests = []
    class Reader:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.close()
        def close(self):
            self.stream.close()
        def fileno(self):
            return self.stream.fileno()
        def read(self, size):
            requests.append(size)
            return self.stream.read(size)
    monkeypatch.setattr(drafts.os, 'fdopen', lambda *args, **kwargs: Reader(real(*args, **kwargs)))
    assert store.get(*row().key) == row()
    assert requests == [store.path.stat().st_size + 1]


def test_changed_native_timestamp_refuses_snapshot(store, monkeypatch):
    stamps = iter((1, 2))
    monkeypatch.setattr(drafts, 'stream_change_time', lambda stream: next(stamps), raising=False)
    with pytest.raises(ValueError, match='changed while reading'):
        store._read()


def replace_stage(store):
    stages = list(store.root.glob('.evidence-drafts-*.tmp'))
    assert len(stages) == 1
    stage = stages[0]
    retained = store.root / 'retained-stage'
    stage.rename(retained)
    stage.write_bytes(b'foreign file, must remain')
    return stage, retained


def test_replaced_stage_cannot_be_published(store, monkeypatch):
    old = store.path.read_bytes()
    _, previous = store._read()
    real = drafts._regular_if_present
    seen = []
    def raced(path, **kwargs):
        real(path, **kwargs)
        if path == store.path:
            seen.extend(replace_stage(store))
    with monkeypatch.context() as patch:
        patch.setattr(drafts, '_regular_if_present', raced)
        with pytest.raises(drafts.DraftConflict, match='staging changed'):
            store._publish({row().key: row('new', 'b' * 32)}, previous)
    assert store.path.read_bytes() == old
    stage, retained = seen
    assert stage.read_bytes() == b'foreign file, must remain' and retained.is_file()


@pytest.mark.skipif(os.name != 'posix', reason='rename open staging file')
def test_replaced_stage_preserved_after_disk_full(store, monkeypatch):
    original = store.path.read_bytes()
    _, previous = store._read()
    seen = []
    def disk_full(fd):
        seen.extend(replace_stage(store))
        raise OSError(errno.ENOSPC, 'controlled full disk')
    with monkeypatch.context() as patch:
        patch.setattr(drafts.os, 'fsync', disk_full)
        with pytest.raises(OSError) as exc:
            store._publish({row().key: row('new', 'b' * 32)}, previous)
        assert exc.value.errno == errno.ENOSPC
    stage, retained = seen
    assert store.path.read_bytes() == original
    assert stage.read_bytes() == b'foreign file, must remain' and retained.is_file()


def test_destination_conflict_does_not_delete_replaced_stage(store, monkeypatch):
    _, previous = store._read()
    real = drafts._regular_if_present
    seen = []
    def raced(path, **kwargs):
        real(path, **kwargs)
        if path == store.path:
            seen.extend(replace_stage(store))
            store.path.write_bytes(b'new external destination')
    with monkeypatch.context() as patch:
        patch.setattr(drafts, '_regular_if_present', raced)
        with pytest.raises(drafts.DraftConflict, match='storage changed'):
            store._publish({row().key: row('new', 'b' * 32)}, previous)
    stage, retained = seen
    assert store.path.read_bytes() == b'new external destination'
    assert stage.read_bytes() == b'foreign file, must remain' and retained.is_file()


@pytest.mark.skipif(os.name != 'posix', reason='write to open staging file')
def test_stage_readback_rejects_same_length_modified_bytes(store, monkeypatch):
    old = store.path.read_bytes()
    _, previous = store._read()
    real = os.fsync
    def corrupt(fd):
        real(fd)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return
        stage, = store.root.glob('.evidence-drafts-*.tmp')
        raw = stage.read_bytes()
        assert b'new' in raw
        changed = raw.replace(b'new', b'bad')
        assert len(changed) == len(raw)
        stamp = stage.stat()
        with stage.open('r+b') as out:
            out.write(changed)
        os.utime(stage, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with monkeypatch.context() as patch:
        patch.setattr(drafts.os, 'fsync', corrupt)
        with pytest.raises(drafts.DraftConflict, match='staging changed'):
            store._publish({row().key: row('new', 'b' * 32)}, previous)
    assert store.path.read_bytes() == old


def test_owned_stage_removed_after_disk_full_and_retry(store, monkeypatch):
    old = sha256(store.path.read_bytes()).hexdigest()
    def disk_full(fd):
        raise OSError(errno.ENOSPC, 'controlled full disk')
    with monkeypatch.context() as patch:
        patch.setattr(drafts.os, 'fsync', disk_full)
        with pytest.raises(OSError):
            publish(store, row('нова', 'b' * 32))
    assert sha256(store.path.read_bytes()).hexdigest() == old
    assert not list(store.root.glob('.evidence-drafts-*.tmp'))
    publish(store, row('нова', 'b' * 32))
    assert store.get(*row().key) == row('нова', 'b' * 32)


@pytest.mark.skipif(os.name != 'posix', reason='directory fsync contract')
def test_directory_failure_returns_committed_revision(store, monkeypatch):
    real = os.fsync
    def fail_directory(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError(errno.EIO, 'controlled durability failure')
        return real(fd)
    with monkeypatch.context() as patch:
        patch.setattr(drafts.os, 'fsync', fail_directory)
        publish(store, row('нова', 'b' * 32))
    assert 'durability' in store.last_warning
    assert store.get(*row().key) == row('нова', 'b' * 32)
    assert not store.discard(row())
    assert store.discard(row('нова', 'b' * 32))


@pytest.mark.skipif(os.name != 'posix', reason='native process crash boundary')
@pytest.mark.parametrize('point,expected', [('before', 'a' * 32), ('after', 'b' * 32)])
def test_actual_crash_before_or_after_publication(store, point, expected):
    code = '''
import os, stat, sys
from carr_library import evidence_drafts as m
from carr_library.ingest.writer_guard import exclusive_writer
s = m.EvidenceDrafts(sys.argv[1])
point = %r
if point == 'before':
    def stop(*args, **kwargs):
        os._exit(79)
    m.os.replace = stop
else:
    real = os.fsync
    def sync(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            os._exit(79)
        return real(fd)
    m.os.fsync = sync
with exclusive_writer(s.root):
    rows, previous = s._read()
    old = next(iter(rows.values()))
    new = m.EvidenceDraft(*old.key, old.source_sha256, old.baseline_sha256,
                         'нова', 'b' * 32, old.updated_at)
    s._publish({new.key: new}, previous)
''' % point
    result = child(code, store.root)
    assert result.returncode == 79, result.stderr
    recovered = store.get(*row().key)
    assert recovered.revision == expected
    assert len(list(store.root.glob('.evidence-drafts-*.tmp'))) == (point == 'before')
    publish(store, row('retry', 'c' * 32))
    assert store.get(*row().key).revision == 'c' * 32
