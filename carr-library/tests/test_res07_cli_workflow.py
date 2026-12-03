"""Full saved-job CLI routes; the protocol peer does not qualify ASR accuracy."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from carr_library import transcription_cli as cli
from tests.test_transcription_service import prepared_environment, real_protocol_child


def _plain_command(service, identity, tmp_path, encoding, module, *, unbuffered=False):
    import carr_library
    import bootstrap
    environment = dict(os.environ)
    environment['PYTHONPATH'] = os.pathsep.join((
        str(Path(carr_library.__file__).resolve().parent.parent),
        str(Path(bootstrap.__file__).resolve().parent.parent),
    ))
    environment['PYTHONIOENCODING'] = encoding + ':strict'
    arguments = [sys.executable, '-B']
    if unbuffered:
        arguments.append('-u')
    arguments.extend(['-m', module])
    if module == 'carr_library':
        arguments.append('transcription')
    arguments.extend(['--data-dir', str(service.library_root), 'read', identity, '--plain'])
    return subprocess.run(arguments, cwd=tmp_path, env=environment,
                          capture_output=True, timeout=30)


@pytest.mark.parametrize('encoding', ['utf-8', 'cp1252', 'ascii'])
@pytest.mark.parametrize('module', ['carr_library', 'carr_library.transcription_cli'])
def test_plain_saved_transcript_is_exact_utf8_in_actual_cli(
        prepared_environment, real_protocol_child, tmp_path, encoding, module):
    service, manifest, source, settings = prepared_environment()
    identity = service.prepare([source], manifest, settings)
    service.run(identity, manifest, timeout=10)
    before = service.completed(identity)
    relative = before['outputs'][0]['path']
    expected = service.reading_copy(identity, relative).original_text.encode('utf-8')
    assert 'не реальна транскрипція'.encode('utf-8') in expected

    # Reading an accepted output must work independently of the old runtime.
    source.unlink()
    shutil.rmtree(manifest.parent)
    result = _plain_command(service, identity, tmp_path, encoding, module)
    assert result.returncode == 0, result.stderr.decode('ascii', errors='backslashreplace')
    assert result.stdout == expected
    assert result.stderr == b''
    assert service.completed(identity)['outputs'] == before['outputs']


class _ShortRawOutput(io.RawIOBase):
    """An actual raw stream with deterministic, contract-permitted short writes."""

    def __init__(self, limit):
        super().__init__()
        self.limit = limit
        self.data = bytearray()
        self.calls = 0

    def writable(self):
        return True

    def write(self, data):
        self.calls += 1
        count = min(self.limit, len(data))
        self.data.extend(data[:count])
        return count


@pytest.mark.parametrize('limit', [7, 16383])
def test_plain_output_completes_short_raw_stream_writes(monkeypatch, limit):
    # This models a raw stream, not a native Windows console qualification.
    text = 'Український текст 日本語 🎧\r\nНаступний рядок.\n' * 1024
    raw = _ShortRawOutput(limit)
    stream = io.TextIOWrapper(raw, encoding='cp1252', newline='\r\n', write_through=True)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(cli.sys, 'stdout', stream)
            cli._write_plain(text)
        assert bytes(raw.data) == text.encode('utf-8')
        assert raw.calls > 1
    finally:
        stream.detach()


@pytest.mark.parametrize('progress', [None, 0, -1, True, 1.5, 1000000])
def test_plain_output_rejects_raw_stream_without_valid_progress(monkeypatch, progress):
    class InvalidProgress(io.RawIOBase):
        def writable(self):
            return True

        def write(self, data):
            return progress

    stream = io.TextIOWrapper(InvalidProgress(), encoding='utf-8', write_through=True)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(cli.sys, 'stdout', stream)
            with pytest.raises(OSError, match='output'):
                cli._write_plain('Збережений текст')
    finally:
        stream.detach()


def test_plain_output_supports_an_embedded_text_only_stream(monkeypatch):
    stream = io.StringIO()
    text = 'Український текст 🎧\r\n'
    with monkeypatch.context() as patch:
        patch.setattr(cli.sys, 'stdout', stream)
        cli._write_plain(text)
    assert stream.getvalue() == text


def test_long_saved_transcript_survives_actual_unbuffered_cli(
        prepared_environment, real_protocol_child, tmp_path):
    service, manifest, source, settings = prepared_environment()
    worker = manifest.parent / 'worker.py'
    script = worker.read_text(encoding='utf-8')
    original = "data = ('Synthetic protocol text; не реальна транскрипція. ' + str(indices) + '\\n').encode('utf-8')"
    enlarged = "data = (('Synthetic protocol text; не реальна транскрипція. ' + str(indices) + '\\n') * 4096).encode('utf-8')"
    assert script.count(original) == 1
    worker.write_text(script.replace(original, enlarged), encoding='utf-8')
    inventory = json.loads(manifest.read_text(encoding='utf-8'))
    inventory['files']['worker.py'] = hashlib.sha256(worker.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(inventory), encoding='utf-8')
    identity = service.prepare([source], manifest, settings)
    service.run(identity, manifest, timeout=10)
    before = service.completed(identity)
    expected = service.reading_copy(identity, before['outputs'][0]['path']).original_text.encode('utf-8')
    assert len(expected) > 256 * 1024
    source.unlink()
    shutil.rmtree(manifest.parent)
    result = _plain_command(service, identity, tmp_path, 'cp1252', 'carr_library', unbuffered=True)
    assert result.returncode == 0, result.stderr.decode('ascii', errors='backslashreplace')
    assert result.stdout == expected and result.stderr == b''
    assert service.completed(identity)['outputs'] == before['outputs']
