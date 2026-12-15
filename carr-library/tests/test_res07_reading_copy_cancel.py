"""Cancellation at verified transcript -> in-memory reading project boundaries."""
from contextlib import contextmanager
import hashlib
from types import SimpleNamespace

import pytest
from carr_library import transcription_service as module
from carr_library.reader import narration


JOB_ID = 'a' * 32


def reading_service(tmp_path, *, completed, definition):
    # Reading copies now own the same namespace/job/worker guards as exports.
    # Keep these real; only the completion and metadata boundaries are faked.
    root = tmp_path / 'library'
    root.mkdir()
    service = module.TranscriptionService(root)
    (service.root / JOB_ID / 'logs').mkdir(parents=True)
    service.completed, service.definition = completed, definition
    return service


@pytest.mark.parametrize('point', ['initial', 'completion', 'open', 'read', 'definition', 'project'])
def test_reading_copy_cancellation(tmp_path, monkeypatch, point):
    path = tmp_path / 'Запис.txt'
    raw = 'Українська English 42'.encode('utf-8-sig')
    path.write_bytes(raw)
    state = {'stop': point == 'initial', 'events': []}

    def cancelled():
        return state['stop']

    def mark(name):
        state['events'].append(name)
        if point == name:
            state['stop'] = True

    def completed(identity, *, cancelled):
        mark('completion')
        return {'results_root': str(tmp_path), 'outputs': [
            {'path': path.name, 'format': 'txt', 'bytes': len(raw),
             'sha256': hashlib.sha256(raw).hexdigest()}]}

    @contextmanager
    def reader(source):
        mark('open')
        with source.open('rb') as stream:
            def read(size):
                mark('read')
                return stream.read(size)
            yield SimpleNamespace(read=read)

    def definition(identity, *, verify_inputs, cancelled=lambda: False):
        mark('definition')
        return {'title': 'Тест'}

    def new_project(*args, **kwargs):
        mark('project')
        return object()

    monkeypatch.setattr(module, 'verified_reader', reader)
    monkeypatch.setattr(narration, 'new_project', new_project)
    service = reading_service(tmp_path, completed=completed, definition=definition)
    with pytest.raises(InterruptedError):
        service.reading_copy(JOB_ID, path.name, cancelled=cancelled)
    ordered = ['completion', 'open', 'read', 'definition', 'project']
    assert state['events'] == ([] if point == 'initial' else ordered[:ordered.index(point)+1])
    assert path.read_bytes() == raw


@pytest.mark.parametrize('format', ['txt', 'srt', 'vtt', 'json'])
def test_reading_copy_preserves_verified_bytes_and_forwards_cancel(tmp_path, monkeypatch, format):
    path = tmp_path / ('Запис.' + format)
    raw = 'Українська English 42\r\n'.encode('utf-8-sig')
    path.write_bytes(raw)
    cancelled = lambda: False
    captured = {}

    def definition(identity, *, verify_inputs, **kwargs):
        assert verify_inputs is False
        captured['cancelled'] = kwargs.get('cancelled')
        return {'title': 'Тест'}

    def completed(identity, **kwargs):
        assert kwargs['cancelled'] is cancelled
        return {'results_root': str(tmp_path), 'outputs': [
            {'path': path.name, 'format': format, 'bytes': len(raw),
             'sha256': hashlib.sha256(raw).hexdigest()}]}

    def new_project(text, **kwargs):
        return text, kwargs

    monkeypatch.setattr(narration, 'new_project', new_project)
    service = reading_service(tmp_path, completed=completed, definition=definition)
    text, options = service.reading_copy(JOB_ID, path.name, cancelled=cancelled)
    assert captured['cancelled'] is cancelled
    assert text == raw.decode('utf-8-sig')
    assert options == {'title': 'Тест — reading copy', 'original_path': str(path)}
    assert path.read_bytes() == raw


@pytest.mark.parametrize('change', ['same-size', 'truncated', 'invalid-utf8'])
def test_reading_copy_rejects_bad_bytes(tmp_path, monkeypatch, change):
    path = tmp_path / 'bad.txt'
    raw = b'abc' if change != 'invalid-utf8' else b'\xffbc'
    path.write_bytes({'same-size': b'xyz', 'truncated': b'a', 'invalid-utf8': raw}[change])
    def completed(identity, **kwargs):
        return {'results_root': str(tmp_path), 'outputs': [
            {'path': path.name, 'format': 'txt', 'bytes': len(raw),
             'sha256': hashlib.sha256(raw).hexdigest()}]}
    def unexpected(*args, **kwargs):
        pytest.fail('A bad transcript must not reach the reading project.')
    monkeypatch.setattr(narration, 'new_project', unexpected)
    service = reading_service(tmp_path, completed=completed, definition=unexpected)
    with pytest.raises((ValueError, UnicodeDecodeError)):
        service.reading_copy(JOB_ID, path.name)
