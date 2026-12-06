"""Real checkpoint files retain publication ownership and primary failures."""
import errno
import os
from pathlib import Path
import stat
from types import SimpleNamespace

import pytest

from carr_library.assistant import state
from carr_library.assistant.models import canonical


@pytest.fixture
def checkpoint(tmp_path, monkeypatch):
    target = tmp_path / 'checkpoint.json'
    target.write_bytes(b'{"revision":1}\n')
    monkeypatch.setattr(state, 'uuid4', lambda: SimpleNamespace(hex='1' * 32))
    stage = target.with_name('.' + target.name + '.' + '1' * 32 + '.tmp')
    return target, stage


def failure(kind):
    if kind == 'cancel':
        return RuntimeError('Original cancellation')
    if kind == 'deadline':
        return TimeoutError('Original deadline')
    return OSError(errno.ENOSPC, 'Original storage failure')


class Stream:
    def __init__(self, actual, *, primary=None, cleanup=None):
        self.actual, self.primary, self.cleanup = actual, primary, cleanup

    def __getattr__(self, name):
        return getattr(self.actual, name)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def write(self, data):
        if self.primary is not None:
            raise self.primary
        return self.actual.write(data)

    def close(self):
        self.actual.close()
        if self.cleanup is not None:
            raise self.cleanup


@pytest.mark.parametrize('kind', ['cancel', 'deadline', 'disk'])
def test_stream_close_cannot_replace_primary_operation_failure(checkpoint, monkeypatch, kind):
    target, stage = checkpoint
    previous = target.read_bytes()
    primary = failure(kind)
    cleanup = OSError(errno.EIO, 'Secondary stream close failure')
    original = state.os.fdopen
    monkeypatch.setattr(state.os, 'fdopen', lambda *args, **kwargs:
        Stream(original(*args, **kwargs), primary=primary, cleanup=cleanup))
    with pytest.raises(BaseException) as caught:
        state.atomic_json(target, {'revision': 7})
    assert caught.value is primary
    assert any('close' in note for note in getattr(primary, '__notes__', ()))
    assert target.read_bytes() == previous
    assert not stage.exists()


@pytest.mark.parametrize('kind', ['cancel', 'deadline', 'disk'])
def test_owned_stage_cleanup_cannot_replace_primary_failure(checkpoint, monkeypatch, kind):
    target, stage = checkpoint
    previous = target.read_bytes()
    primary = failure(kind)
    original_unlink = Path.unlink

    def sync(descriptor):
        raise primary

    def unlink(path, *args, **kwargs):
        if path == stage:
            raise OSError(errno.EACCES, 'Secondary stage cleanup failure')
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(state.os, 'fsync', sync)
    monkeypatch.setattr(Path, 'unlink', unlink)
    with pytest.raises(BaseException) as caught:
        state.atomic_json(target, {'revision': 7})
    assert caught.value is primary
    assert any('cleanup' in note for note in getattr(primary, '__notes__', ()))
    assert target.read_bytes() == previous
    assert stage.is_file()


def test_fdopen_failure_releases_its_owned_descriptor(checkpoint, monkeypatch):
    target, stage = checkpoint
    previous = target.read_bytes()
    primary = MemoryError('Unable to allocate a checkpoint stream')
    descriptors = []

    def unavailable(descriptor, *args, **kwargs):
        descriptors.append(descriptor)
        raise primary

    monkeypatch.setattr(state.os, 'fdopen', unavailable)
    with pytest.raises(MemoryError) as caught:
        state.atomic_json(target, {'revision': 7})
    assert caught.value is primary and len(descriptors) == 1
    with pytest.raises(OSError) as closed:
        os.fstat(descriptors[0])
    assert closed.value.errno == errno.EBADF
    assert target.read_bytes() == previous
    assert not stage.exists()


def test_exclusive_creation_failure_does_not_remove_a_foreign_stage(checkpoint):
    target, stage = checkpoint
    previous = target.read_bytes()
    foreign = b'Temporary file owned by another operation'
    stage.write_bytes(foreign)
    with pytest.raises(FileExistsError):
        state.atomic_json(target, {'revision': 7})
    assert stage.read_bytes() == foreign
    assert target.read_bytes() == previous


@pytest.mark.parametrize('change', ['replaced', 'in-place', 'new-target'])
def test_publication_keeps_a_concurrently_changed_destination(checkpoint, monkeypatch, change):
    target, stage = checkpoint
    if change == 'new-target':
        target.unlink()
    foreign = b'{"foreign":"newer saved checkpoint"}\n'
    original = state.replace_json_file

    def publish(source, destination, **kwargs):
        if change == 'replaced':
            replacement = target.with_name('replacement.json')
            replacement.write_bytes(foreign)
            replacement.replace(target)
        else:
            target.write_bytes(foreign)
        return original(source, destination, **kwargs)

    monkeypatch.setattr(state, 'replace_json_file', publish)
    with pytest.raises(ValueError, match='changed'):
        state.atomic_json(target, {'revision': 7})
    assert target.read_bytes() == foreign
    assert not stage.exists()


def test_publication_refuses_a_replaced_stage_and_retains_foreign_bytes(checkpoint, monkeypatch):
    target, stage = checkpoint
    previous = target.read_bytes()
    foreign = b'{"foreign":"replacement stage"}\n'
    original = state.replace_json_file

    def publish(source, destination, **kwargs):
        replacement = stage.with_name('foreign-stage.json')
        replacement.write_bytes(foreign)
        replacement.replace(stage)
        return original(source, destination, **kwargs)

    monkeypatch.setattr(state, 'replace_json_file', publish)
    with pytest.raises(ValueError, match='changed'):
        state.atomic_json(target, {'revision': 7})
    assert target.read_bytes() == previous
    assert stage.read_bytes() == foreign


def test_closed_stage_must_still_contain_the_exact_encoded_payload(checkpoint, monkeypatch):
    target, stage = checkpoint
    previous = target.read_bytes()
    foreign = b'{"revision":9}\n'
    original = state.os.fsync
    changed = False

    def sync(descriptor):
        nonlocal changed
        original(descriptor)
        if not changed and stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.lseek(descriptor, 0, os.SEEK_SET)
            assert os.write(descriptor, foreign) == len(foreign)
            changed = True

    monkeypatch.setattr(state.os, 'fsync', sync)
    with pytest.raises(ValueError, match='changed'):
        state.atomic_json(target, {'revision': 7})
    assert changed
    assert target.read_bytes() == previous
    assert not stage.exists()


def test_publication_cannot_adopt_a_replaced_parent_directory(checkpoint, monkeypatch):
    target, stage = checkpoint
    previous = target.read_bytes()
    parent = target.parent
    retained = parent.with_name(parent.name + '-retained')
    foreign_target, foreign_stage = b'Unrelated destination', b'Unrelated staging file'
    original = state.replace_json_file

    def publish(source, destination, **kwargs):
        parent.rename(retained)
        parent.mkdir()
        target.write_bytes(foreign_target)
        stage.write_bytes(foreign_stage)
        return original(source, destination, **kwargs)

    monkeypatch.setattr(state, 'replace_json_file', publish)
    with pytest.raises(ValueError, match='changed'):
        state.atomic_json(target, {'revision': 7})
    assert target.read_bytes() == foreign_target
    assert stage.read_bytes() == foreign_stage
    assert (retained / target.name).read_bytes() == previous
    assert (retained / stage.name).is_file()


def test_a_standalone_stream_close_error_is_not_silently_successful(checkpoint, monkeypatch):
    target, stage = checkpoint
    previous = target.read_bytes()
    cleanup = OSError(errno.EIO, 'Stream close failed')
    original = state.os.fdopen
    monkeypatch.setattr(state.os, 'fdopen', lambda *args, **kwargs:
        Stream(original(*args, **kwargs), cleanup=cleanup))
    with pytest.raises(OSError) as caught:
        state.atomic_json(target, {'revision': 7})
    assert caught.value is cleanup
    assert target.read_bytes() == previous
    assert not stage.exists()


def test_success_preserves_canonical_checkpoint_serialization(checkpoint):
    target, stage = checkpoint
    value = {'revision': 7, 'text': 'Український текст', 'nested': [True, None, 2.5]}
    state.atomic_json(target, value)
    assert target.read_bytes() == (canonical(value) + '\n').encode('utf-8')
    assert not stage.exists()
