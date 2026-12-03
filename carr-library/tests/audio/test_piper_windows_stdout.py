"""Windows Piper byte transport and owned stdout bounds, without model downloads."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import engines


def pcm_bytes(samples=b'\x0a\x00\x0d\x0a\xff\x7f' * 32):
    output = BytesIO()
    with wave.open(output, 'wb') as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(22050)
        writer.writeframes(samples)
    return output.getvalue()


@pytest.fixture
def windows(monkeypatch):
    # Keep the actual OS/process modules intact; select only the adapter route.
    monkeypatch.setattr(engines, 'sys', SimpleNamespace(platform='win32', byteorder=sys.byteorder))


@pytest.mark.parametrize('samples', [
    b'\x00\x00' * 32,
    b'\x0a\x00' * 32,
    b'\x0d\x0a' * 32,
    bytes(range(256)) * 4,
    # The inserted CR is the last byte of a 1 MiB read; LF begins the next.
    b'\x00' * (1024 * 1024 - 44 - 1) + b'\n\x00\x00',
], ids=['no-expansion', 'lf', 'original-crlf', 'all-byte-values', 'chunk-boundary'])
def test_crt_expansion_recovers_exact_original_whole_wave(tmp_path, windows, samples):
    original = pcm_bytes(samples)
    source, target = tmp_path / 'stdout.wav', tmp_path / 'decoded.wav'
    source.write_bytes(original.replace(b'\n', b'\r\n'))
    admitted = engines._piper_windows_wave(source, target)
    assert admitted.read_bytes() == original
    assert engines._wave_info(admitted)['frames'] == len(samples) // 2
    assert source.read_bytes() == original.replace(b'\n', b'\r\n')


def test_valid_binary_wave_with_real_crlf_is_never_transformed(tmp_path, windows):
    original = pcm_bytes(b'\r\n' * 128)
    source, target = tmp_path / 'stdout.wav', tmp_path / 'decoded.wav'
    source.write_bytes(original)
    assert engines._piper_windows_wave(source, target) == source
    assert source.read_bytes() == original and not target.exists()


@pytest.mark.parametrize('damage', ['bare-lf', 'truncated', 'concatenated', 'wrong-riff'])
def test_invalid_stdout_cannot_become_admitted_pcm(tmp_path, windows, damage):
    raw = pcm_bytes().replace(b'\n', b'\r\n')
    if damage == 'bare-lf':
        raw += b'\n'
    elif damage == 'truncated':
        raw = raw[:-3]
    elif damage == 'concatenated':
        raw += raw
    else:
        raw = b'NOPE' + raw[4:]
    source = tmp_path / 'stdout.wav'
    source.write_bytes(raw)
    with pytest.raises((ValueError, wave.Error, EOFError)):
        engines._piper_windows_wave(source, tmp_path / 'decoded.wav')


def test_decoder_does_not_overwrite_an_existing_file(tmp_path, windows):
    source, target = tmp_path / 'stdout.wav', tmp_path / 'decoded.wav'
    source.write_bytes(pcm_bytes().replace(b'\n', b'\r\n'))
    target.write_bytes(b'keep this unrelated file')
    with pytest.raises(FileExistsError):
        engines._piper_windows_wave(source, target)
    assert target.read_bytes() == b'keep this unrelated file'


def test_decoder_cancellation_and_platform_are_checked_before_creation(tmp_path, monkeypatch, windows):
    source, target = tmp_path / 'stdout.wav', tmp_path / 'decoded.wav'
    source.write_bytes(pcm_bytes().replace(b'\n', b'\r\n'))
    with pytest.raises(InterruptedError):
        engines._piper_windows_wave(source, target, cancelled=lambda: True)
    engines.sys.platform = 'linux'
    with pytest.raises(ValueError, match='Windows standalone'):
        engines._piper_windows_wave(source, target)
    assert not target.exists()


@pytest.mark.parametrize('kind', ['capture', 'decoded-pcm'])
def test_capture_and_decoded_pcm_have_independent_bounds(tmp_path, monkeypatch, windows, kind):
    monkeypatch.setattr(engines, 'MAX_PCM_BYTES', 16)
    source, target = tmp_path / 'stdout.wav', tmp_path / 'decoded.wav'
    source.write_bytes(b'x' * (2 * (16 + 4096) + 1) if kind == 'capture'
                       else pcm_bytes(b'\x0a\x00' * 16).replace(b'\n', b'\r\n'))
    with pytest.raises(ValueError, match='PCM'):
        engines._piper_windows_wave(source, target)


@pytest.mark.parametrize('source,expected', [
    ('one', 'one'), ('one\n', 'one'), ('one\n\n', 'one '),
    ('\none', ' one'), ('one\n\ntwo', 'one  two'),
    ('one\r\ntwo\r\n', 'one two'), ('one\rtwo', 'one\rtwo'),
    ('one\u2028two', 'one\u2028two'), ('one\v\ftwo', 'one\v\ftwo'),
])
def test_stdin_gathering_matches_getline_without_splitting_other_unicode(source, expected):
    assert engines._piper_stdin_text(source) == expected


def test_owned_stdout_file_accepts_pcm_larger_than_log_budget(tmp_path):
    count = engines.MAX_LOG_BYTES + 128
    path = tmp_path / 'stdout.wav'
    result = engines._run([sys.executable, '-I', '-B', '-c',
                           'import os; os.write(1, b"x" * ' + str(count) + ')'],
                          stdout_pcm=path, timeout=20)
    assert result == b''
    assert path.read_bytes() == b'x' * count


@pytest.mark.parametrize('stream,pattern', [('stdout', 'PCM stdout'), ('stderr', 'diagnostic')])
def test_actual_child_output_keeps_separate_pcm_and_log_limits(tmp_path, monkeypatch, stream, pattern):
    monkeypatch.setattr(engines, 'MAX_LOG_BYTES', 64)
    monkeypatch.setattr(engines, 'MAX_PCM_BYTES', 16)
    descriptor = 1 if stream == 'stdout' else 2
    count = 2 * (16 + 4096) + 1 if stream == 'stdout' else 65
    with pytest.raises(RuntimeError, match=pattern):
        engines._run([sys.executable, '-I', '-B', '-c',
                      'import os; os.write(' + str(descriptor) + ', b"x" * ' + str(count) + ')'],
                     stdout_pcm=tmp_path / 'stdout.wav', timeout=20)


def test_stdout_budget_is_rechecked_after_owned_family_cleanup(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, 'MAX_PCM_BYTES', 16)
    state = {}
    process = SimpleNamespace(returncode=0, poll=lambda: 0)

    def start(command, *, stdout, **kwargs):
        state['stdout'] = stdout
        return process

    def stop(child):
        assert child is process
        # A buffered descendant write can arrive while the family is settling.
        state['stdout'].write(b'x' * (2 * (16 + 4096) + 1))
        state['stdout'].flush()
        state['stopped'] = True

    monkeypatch.setattr(engines, 'start_owned_process', start)
    monkeypatch.setattr(engines, '_stop', stop)
    with pytest.raises(RuntimeError, match='PCM stdout'):
        engines._run(['synthetic-never-executed'], stdout_pcm=tmp_path / 'stdout.wav')
    assert state['stopped']


@pytest.mark.parametrize('change_model', [False, True])
def test_windows_piper_publishes_in_unicode_destination_and_rechecks_assets(
        tmp_path, monkeypatch, windows, change_model):
    runtime = tmp_path / 'Перевірена модель'
    runtime.mkdir()
    assets = {'piper.exe': b'Synthetic unexecuted runtime', 'voice.onnx': b'Synthetic weights',
              'voice.json': b'{}'}
    for name, content in assets.items():
        (runtime / name).write_bytes(content)
    manifest = runtime / 'manifest.json'
    manifest.write_text(json.dumps(dict(
        schema_version=1, engine='piper', model_id='stdout-fixture', revision='a' * 40,
        license='Synthetic test fixtures', license_accepted=True, trusted_weights=True,
        files={name: sha256(content).hexdigest() for name, content in assets.items()},
        settings=dict(executable='piper.exe', model='voice.onnx', config='voice.json',
                      language='en', cli='standalone'))), encoding='utf-8')
    original_inventory = {path.name: path.read_bytes() for path in runtime.iterdir()}
    destination = tmp_path / 'Бібліотека з текстами'
    destination.mkdir()
    target = destination / 'голос.wav'
    engine = engines.PiperEngine(runtime / 'piper.exe', manifest)
    original = pcm_bytes()
    calls = []

    def native(command, *, data, cwd, stdout_pcm, **kwargs):
        assert command[command.index('--output_file') + 1] == '-'
        assert command[command.index('--model') + 1] == 'voice.onnx'
        assert command[command.index('--config') + 1] == 'voice.json'
        assert cwd == runtime
        assert stdout_pcm.is_relative_to(destination)
        assert not stdout_pcm.is_relative_to(runtime)
        assert data == b'first  second\rthird\xe2\x80\xa8fourth '
        stdout_pcm.write_bytes(original.replace(b'\n', b'\r\n'))
        if change_model:
            (runtime / 'voice.onnx').write_bytes(b'Changed weights')
        calls.append(command)

    monkeypatch.setattr(engines, '_run', native)
    text = 'first\n\nsecond\rthird\u2028fourth\n\n'
    if change_model:
        with pytest.raises(ValueError):
            engine.synthesize(text, target, voice=engine.voice_id, language='en')
        assert not target.exists()
    else:
        assert engine.synthesize(text, target, voice=engine.voice_id, language='en') == target
        assert target.read_bytes() == original
        assert {path.name: path.read_bytes() for path in runtime.iterdir()} == original_inventory
    assert len(calls) == 1 and not list(destination.glob('.speech-*'))


def _identity_fixture(root, cli):
    root.mkdir()
    payloads = {'piper.exe': b'Synthetic interpreter, never run', 'voice.onnx': b'Synthetic model',
                'voice.json': b'{}'}
    for name, raw in payloads.items():
        (root / name).write_bytes(raw)
    path = root / 'manifest.json'
    path.write_text(json.dumps(dict(
        schema_version=1, engine='piper', model_id='identity-fixture', revision='b' * 40,
        license='Synthetic test assets', license_accepted=True, trusted_weights=True,
        files={name: sha256(raw).hexdigest() for name, raw in payloads.items()},
        settings=dict(cli=cli, executable='piper.exe', model='voice.onnx',
                      config='voice.json', language='en'))), encoding='utf-8')
    return engines.PiperEngine(root / 'piper.exe', path)


def test_windows_ctrl_z_is_rejected_before_child_or_publication(tmp_path, monkeypatch, windows):
    engine = _identity_fixture(tmp_path / 'runtime', 'standalone')
    monkeypatch.setattr(engines, '_run', lambda *a, **k: pytest.fail('Truncated text reached native Piper.'))
    target = tmp_path / 'reading.wav'
    with pytest.raises(engines.EngineUnavailable, match='CTRL-Z'):
        engine.synthesize('first\x1asecond', target, voice=engine.voice_id, language='en')
    assert not target.exists() and not list(tmp_path.glob('.speech-*'))


@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
def test_stdout_policy_cache_version_is_limited_to_windows_standalone(tmp_path, windows, cli):
    engine = _identity_fixture(tmp_path / 'runtime', cli)
    engines.sys.platform = 'linux'
    previous = engine.cache_identity(engine.voice_id)
    assert 'windows_transport' not in previous
    engines.sys.platform = 'win32'
    current = engine.cache_identity(engine.voice_id)
    assert current == ({**previous, 'windows_transport': 'piper-wav-stdout-crt-1'}
                       if cli == 'standalone' else previous)
