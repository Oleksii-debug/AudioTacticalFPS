"""Actual TXT conversion must settle callbacks before publishing its receipt."""
from hashlib import sha256
import json
import os

import pytest

from carr_library.audio import jobs
from carr_library.conversion import ConversionError, ConversionService
from carr_library.conversion.service import read_completed_text


ORIGINAL = b'ALPHA\n'
CHANGED = b'OMEGA\n'


def selected(tmp_path):
    source = tmp_path / 'original.txt'
    source.write_bytes(ORIGINAL)
    directory = tmp_path / 'reading'
    directory.mkdir()
    target = directory / 'reading.txt'
    receipt = target.with_name(target.name + '.provenance.json')
    return source, directory, target, receipt, ConversionService(directory, input_roots=(source,))


def change(target, kind):
    if kind == 'delete':
        target.unlink()
        return None
    if kind.startswith('replace'):
        payload = ORIGINAL if kind == 'replace-same-text' else CHANGED
        replacement = target.with_name('replacement.txt')
        replacement.write_bytes(payload)
        os.replace(replacement, target)
        return payload
    before = target.stat()
    target.write_bytes(CHANGED)
    if kind == 'same-stat':
        os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
    return CHANGED


@pytest.mark.parametrize('kind', ['overwrite', 'same-stat', 'replace', 'replace-same-text', 'delete'])
def test_actual_worker_refuses_changed_text_before_completion_marker(tmp_path, kind):
    source, directory, target, receipt, converter = selected(tmp_path)
    observed = []

    def cancelled():
        if target.exists() and not receipt.exists() and not observed:
            observed.append(change(target, kind))
        return False

    with pytest.raises((ConversionError, RuntimeError, OSError), match='changed|No such file|cannot find'):
        converter.extract(source, target.name, cancelled=cancelled)
    assert len(observed) == 1
    assert source.read_bytes() == ORIGINAL
    assert not receipt.exists()
    if kind == 'delete':
        assert list(directory.iterdir()) == []
    else:
        assert target.read_bytes() == observed[0]
        assert sorted(path.name for path in directory.iterdir()) == [target.name]


@pytest.mark.parametrize('kind', ['overwrite', 'same-stat', 'replace', 'replace-same-text'])
def test_cancel_after_external_change_preserves_text_without_false_receipt(tmp_path, kind):
    source, directory, target, receipt, converter = selected(tmp_path)
    observed = []

    def cancelled():
        if target.exists() and not receipt.exists() and not observed:
            observed.append(change(target, kind))
            return True
        return False

    with pytest.raises(InterruptedError, match='cancelled'):
        converter.extract(source, target.name, cancelled=cancelled)
    assert len(observed) == 1
    assert target.read_bytes() == observed[0]
    assert source.read_bytes() == ORIGINAL
    assert not receipt.exists()
    assert sorted(path.name for path in directory.iterdir()) == [target.name]


def test_cancel_after_first_move_removes_unchanged_owned_text_and_allows_retry(tmp_path):
    source, directory, target, receipt, converter = selected(tmp_path)

    with pytest.raises(InterruptedError, match='cancelled'):
        converter.extract(source, target.name, cancelled=lambda: target.exists() and not receipt.exists())
    assert list(directory.iterdir()) == []
    result = converter.extract(source, target.name)
    assert read_completed_text(result) == ORIGINAL.decode('ascii')
    assert source.read_bytes() == ORIGINAL


def test_success_is_readable_after_real_worker_and_completed_observer_callbacks(tmp_path):
    source, directory, target, receipt, converter = selected(tmp_path)
    observations = []

    def cancelled():
        if target.exists():
            observations.append(receipt.exists())
        return False

    result = converter.extract(source, target.name, cancelled=cancelled)
    assert observations and not any(observations)
    assert read_completed_text(result) == ORIGINAL.decode('ascii')
    assert result.report == json.loads(receipt.read_text(encoding='utf-8'))
    assert result.report['text_sha256'] == sha256(target.read_bytes()).hexdigest()
    assert sorted(path.name for path in directory.iterdir()) == [target.name, receipt.name]
    assert source.read_bytes() == ORIGINAL


def test_late_callback_after_hashing_cannot_publish_mutated_text(tmp_path, monkeypatch):
    source, directory, target, receipt, converter = selected(tmp_path)
    original_reader = jobs.verified_reader
    from contextlib import contextmanager
    active, completed, attempted, blocked = [], [], [], []

    @contextmanager
    def watched_reader(path, **options):
        with original_reader(path, **options) as stream:
            if path == target:
                active.append(stream)
            try:
                yield stream
            finally:
                if path == target:
                    active.remove(stream)
                    completed.append(stream)

    # Observe the actual existing immutable reader, without replacing hashing,
    # publication or the real supervised conversion worker.
    monkeypatch.setattr('carr_library.conversion.service.verified_reader', watched_reader)

    def cancelled():
        if target.exists() and not receipt.exists() and completed and active and not attempted:
            attempted.append(True)
            try:
                change(target, 'same-stat')
            except PermissionError:
                if os.name != 'nt':
                    raise
                blocked.append(True)
                raise
        return False

    with pytest.raises((ConversionError, RuntimeError, OSError)):
        converter.extract(source, target.name, cancelled=cancelled)
    assert attempted == [True]
    assert not active and all(stream.closed for stream in completed)
    assert not receipt.exists()
    assert source.read_bytes() == ORIGINAL
    if blocked:
        assert list(directory.iterdir()) == []
    else:
        assert target.read_bytes() == CHANGED
        assert sorted(path.name for path in directory.iterdir()) == [target.name]
