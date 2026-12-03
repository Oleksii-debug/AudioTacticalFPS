"""Empty native mutex observation with actual retained owners and exact payloads."""
from contextlib import contextmanager
import os
from pathlib import Path

from filelock import FileLock, Timeout
import pytest

from carr_library.ingest.writer_guard import WriterBusy, exclusive_writer
from carr_library.security._files import TrustError
from carr_library.security import schema_transition_snapshot as snapshots


MUTEXES = ('.carr-ingest-writer.lock', 'keyboard-shortcuts.json.lock')


def no_check():
    pass


@pytest.mark.parametrize('name', MUTEXES)
def test_empty_established_mutex_never_reads_the_locked_byte(tmp_path, monkeypatch, name):
    (tmp_path / 'private-note.txt').write_bytes(b'Preserve every private source byte.')
    before = snapshots.payload_snapshot(tmp_path, no_check)
    real_reader = snapshots.snapshot_reader
    opened = []

    class NoByteRead:
        def read(self, size=-1):
            raise PermissionError('A native empty mutex has no readable locked byte.')

    @contextmanager
    def checked_reader(path, expected):
        with real_reader(path, expected) as stream:
            if Path(path).name == name:
                assert expected.st_size == 0
                opened.append((expected.st_dev, expected.st_ino))
                yield NoByteRead()
            else:
                yield stream

    def guard():
        if name == MUTEXES[0]:
            return exclusive_writer(tmp_path)
        return FileLock(tmp_path / name, timeout=0)

    with guard():
        with monkeypatch.context() as patch:
            patch.setattr(snapshots, 'snapshot_reader', checked_reader)
            observed = snapshots.payload_snapshot(tmp_path, no_check)
        assert opened
        assert observed == before
        # Observation must not release or replace either real native owner.
        with pytest.raises((WriterBusy, Timeout)):
            with guard():
                pytest.fail('Snapshot observation released the native owner.')
    assert snapshots.payload_snapshot(tmp_path, no_check) == before


def test_unknown_empty_and_nested_mutex_files_remain_payload(tmp_path):
    before = snapshots.payload_snapshot(tmp_path, no_check)
    (tmp_path / 'unknown-empty.lock').write_bytes(b'')
    nested = tmp_path / 'nested'
    nested.mkdir()
    (nested / MUTEXES[0]).write_bytes(b'')
    after = snapshots.payload_snapshot(tmp_path, no_check)
    assert after['files'] == 2 and after['directories'] == 1 and after['bytes'] == 0
    assert after['sha256'] != before['sha256']


@pytest.mark.parametrize('name', MUTEXES)
def test_nonempty_established_mutex_is_hashed_as_payload(tmp_path, name):
    file = tmp_path / name
    file.write_bytes(b'First retained content')
    first = snapshots.payload_snapshot(tmp_path, no_check)
    file.write_bytes(b'Other retained content')
    second = snapshots.payload_snapshot(tmp_path, no_check)
    assert first['files'] == second['files'] == 1
    assert first['bytes'] == second['bytes'] == len(b'First retained content')
    assert first['sha256'] != second['sha256']


@pytest.mark.parametrize('name', MUTEXES)
def test_empty_mutex_hardlink_alias_is_rejected(tmp_path, name):
    source = tmp_path / 'independent-original'
    source.write_bytes(b'')
    root = tmp_path / 'payload'
    root.mkdir()
    os.link(source, root / name)
    with pytest.raises(TrustError, match='ordinary, unlinked'):
        snapshots.payload_snapshot(root, no_check)


def test_empty_mutex_growth_during_observation_is_rejected(tmp_path, monkeypatch):
    lock = tmp_path / MUTEXES[0]
    lock.write_bytes(b'')
    original = snapshots.snapshot_reader

    @contextmanager
    def change_before_revalidation(path, before):
        with original(path, before) as stream:
            yield stream
            if Path(path) == lock:
                lock.write_bytes(b'Unexpected content')

    monkeypatch.setattr(snapshots, 'snapshot_reader', change_before_revalidation)
    with pytest.raises(TrustError, match='changed while reading'):
        snapshots.payload_snapshot(tmp_path, no_check)
    assert lock.read_bytes() == b'Unexpected content'


def test_empty_mutex_replacement_before_open_is_rejected(tmp_path, monkeypatch):
    root = tmp_path / 'payload'
    root.mkdir()
    lock = root / MUTEXES[0]
    lock.write_bytes(b'')
    replacement = tmp_path / 'replacement'
    replacement.write_bytes(b'')
    original = snapshots.snapshot_reader

    @contextmanager
    def replace_before_open(path, before):
        if Path(path) == lock:
            os.replace(replacement, lock)
        with original(path, before) as stream:
            yield stream

    monkeypatch.setattr(snapshots, 'snapshot_reader', replace_before_open)
    with pytest.raises(TrustError, match='changed while reading'):
        snapshots.payload_snapshot(root, no_check)


def test_cancellation_during_empty_mutex_observation_keeps_writer_held(tmp_path, monkeypatch):
    original = snapshots.snapshot_reader
    observing_mutex = [False]

    @contextmanager
    def mark_mutex(path, before):
        with original(path, before) as stream:
            observing_mutex[0] = Path(path).name == MUTEXES[0]
            try:
                yield stream
            finally:
                observing_mutex[0] = False

    def check():
        if observing_mutex[0]:
            raise RuntimeError('Stop this observation')

    with exclusive_writer(tmp_path):
        with monkeypatch.context() as patch:
            patch.setattr(snapshots, 'snapshot_reader', mark_mutex)
            with pytest.raises(RuntimeError, match='Stop this observation'):
                snapshots.payload_snapshot(tmp_path, check)
        with pytest.raises(WriterBusy):
            with exclusive_writer(tmp_path):
                pytest.fail('Cancelled snapshot released the retained writer.')
    assert snapshots.payload_snapshot(tmp_path, no_check)['files'] == 0


def test_cancellation_after_empty_mutex_reader_exit_keeps_writer_held(tmp_path, monkeypatch):
    original = snapshots.snapshot_reader
    reader_closed = [False]

    @contextmanager
    def cancel_after_revalidation(path, before):
        with original(path, before) as stream:
            yield stream
        if Path(path).name == MUTEXES[0]:
            reader_closed[0] = True

    def check():
        if reader_closed[0]:
            raise RuntimeError('Stop after the final reader closed')

    with exclusive_writer(tmp_path):
        with monkeypatch.context() as patch:
            patch.setattr(snapshots, 'snapshot_reader', cancel_after_revalidation)
            with pytest.raises(RuntimeError, match='final reader closed'):
                snapshots.payload_snapshot(tmp_path, check)
        assert reader_closed[0]
        with pytest.raises(WriterBusy):
            with exclusive_writer(tmp_path):
                pytest.fail('Post-reader cancellation released the retained writer.')
    assert snapshots.payload_snapshot(tmp_path, no_check)['files'] == 0
