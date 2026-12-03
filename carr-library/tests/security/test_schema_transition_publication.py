"""Real record bytes with injected write/cleanup/durability failures."""
from hashlib import sha256
from pathlib import Path
import stat

import pytest

from carr_library.security import schema_transition_data as subject


class Failure(OSError):
    pass


@pytest.fixture
def fault_boundary(monkeypatch):
    real_temp = subject.NamedTemporaryFile
    real_fsync, real_link = subject.os.fsync, subject.os.link
    real_unlink, real_sync = Path.unlink, subject.sync_directory
    faults, events = {}, []

    def fail(stage):
        if stage in faults:
            raise faults[stage]

    class Stream:
        def __init__(self, raw):
            self.raw, self.name = raw, raw.name

        def write(self, raw):
            events.append('write')
            fail('write')
            if 'short-write' in faults:
                return self.raw.write(raw[:-1])
            return self.raw.write(raw)

        def flush(self):
            events.append('flush')
            fail('flush')
            return self.raw.flush()

        def fileno(self):
            return self.raw.fileno()

        def close(self):
            events.append('close')
            self.raw.close()
            fail('close')

    def temporary(*args, **kwargs):
        events.append('create')
        fail('create')
        return Stream(real_temp(*args, **kwargs))

    def fsync(descriptor):
        if not stat.S_ISDIR(subject.os.fstat(descriptor).st_mode):
            events.append('fsync')
            fail('fsync')
        return real_fsync(descriptor)

    def link(source, destination, *args, **kwargs):
        events.append('link')
        fail('link')
        return real_link(source, destination, *args, **kwargs)

    def unlink(path, *args, **kwargs):
        if path.name.startswith('.record-'):
            events.append('unlink')
            fail('unlink')
        return real_unlink(path, *args, **kwargs)

    def sync(root):
        events.append('directory-sync')
        fail('directory-sync')
        return real_sync(root)

    monkeypatch.setattr(subject, 'NamedTemporaryFile', temporary)
    monkeypatch.setattr(subject.os, 'fsync', fsync)
    monkeypatch.setattr(subject.os, 'link', link)
    monkeypatch.setattr(Path, 'unlink', unlink)
    monkeypatch.setattr(subject, 'sync_directory', sync)
    return faults, events


def test_success_is_complete_no_replace_and_synced_after_cleanup(tmp_path, fault_boundary):
    _, events = fault_boundary
    digest = subject._publish_record(tmp_path, 'prepared.json', {'status': 'PREPARED_V5_ONLY'})
    raw = (tmp_path / 'prepared.json').read_bytes()
    assert sha256(raw).hexdigest() == digest
    assert events == ['create', 'write', 'flush', 'fsync', 'close', 'link', 'unlink', 'directory-sync']
    assert not list(tmp_path.glob('.record-*'))
    assert (tmp_path / 'prepared.json').stat().st_nlink == 1


@pytest.mark.parametrize('stage', ('create', 'write', 'flush', 'fsync', 'close', 'link',
                                   'unlink', 'directory-sync'))
def test_each_record_fault_fails_without_a_success_receipt(tmp_path, fault_boundary, stage):
    faults, events = fault_boundary
    marker = Failure('original ' + stage + ' failure')
    faults[stage] = marker
    with pytest.raises(Failure) as caught:
        subject._publish_record(tmp_path, 'prepared.json', {'status': 'PREPARED_V5_ONLY'})
    assert caught.value is marker
    if stage == 'create':
        assert events == ['create'] and list(tmp_path.iterdir()) == []
    else:
        assert events[-1] == 'directory-sync'
        assert events.index('close') < events.index('unlink') < events.index('directory-sync')
    if stage in ('create', 'write', 'flush', 'fsync', 'close', 'link'):
        assert not (tmp_path / 'prepared.json').exists()
    else:
        # A visible file after a cleanup/durability failure is recovery input,
        # not a returned complete preparation. The caller saw the exception.
        assert (tmp_path / 'prepared.json').is_file()
        assert bool(list(tmp_path.glob('.record-*'))) is (stage == 'unlink')


@pytest.mark.parametrize('first', ('write', 'fsync', 'close', 'link', 'unlink'))
def test_primary_exception_survives_later_cleanup_failures(tmp_path, fault_boundary, first):
    faults, events = fault_boundary
    primary = Failure('keep original ' + first)
    faults[first] = primary
    if first in ('write', 'fsync'):
        faults['close'] = Failure('secondary close')
    if first != 'unlink':
        faults['unlink'] = Failure('secondary unlink')
    faults['directory-sync'] = Failure('secondary directory sync')
    with pytest.raises(Failure) as caught:
        subject._publish_record(tmp_path, 'prepared.json', {'status': 'PREPARED_V5_ONLY'})
    assert caught.value is primary
    notes = '\n'.join(caught.value.__notes__)
    assert 'syncing the record directory' in notes
    if first != 'unlink':
        assert 'removing the record temporary' in notes
    if first in ('write', 'fsync'):
        assert 'closing the record stream' in notes
    if first in ('write', 'fsync', 'close'):
        assert 'link' not in events
    assert events[-1] == 'directory-sync'


def test_short_write_is_not_published(tmp_path, fault_boundary):
    faults, events = fault_boundary
    faults['short-write'] = True
    with pytest.raises(OSError, match='Incomplete transition record write'):
        subject._publish_record(tmp_path, 'prepared.json', {'status': 'PREPARED_V5_ONLY'})
    assert 'link' not in events and events[-1] == 'directory-sync'
    assert list(tmp_path.iterdir()) == []


def test_existing_record_is_preserved_and_cleanup_is_still_synced(tmp_path, fault_boundary):
    _, events = fault_boundary
    target = tmp_path / 'prepared.json'
    target.write_bytes(b'Existing foreign record; retain exact bytes')
    with pytest.raises(FileExistsError):
        subject._publish_record(tmp_path, target.name, {'status': 'PREPARED_V5_ONLY'})
    assert target.read_bytes() == b'Existing foreign record; retain exact bytes'
    assert not list(tmp_path.glob('.record-*'))
    assert events[-2:] == ['unlink', 'directory-sync']


def test_interruption_remains_primary_when_cleanup_also_fails(tmp_path, fault_boundary):
    faults, events = fault_boundary
    primary = KeyboardInterrupt('preserve interruption')
    faults['write'] = primary
    faults['close'] = Failure('close after interruption')
    faults['unlink'] = Failure('unlink after interruption')
    with pytest.raises(KeyboardInterrupt) as caught:
        subject._publish_record(tmp_path, 'prepared.json', {'status': 'PREPARED_V5_ONLY'})
    assert caught.value is primary and len(primary.__notes__) == 2
    assert events[-1] == 'directory-sync'
