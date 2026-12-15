"""Unicode Piper transport: inert models, real owned PCM-producing children."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import engines
from carr_library.audio.model_manifest import ModelManifestError


def profile(tmp_path, monkeypatch, *, audio=None, speakers=False, external=False):
    # Select only the adapter transport; retain the real host filesystem and process APIs.
    monkeypatch.setattr(engines, 'sys', SimpleNamespace(platform='win32', executable=sys.executable))
    root = tmp_path / 'Голос Ω'
    root.mkdir()
    configuration = {'audio': {'sample_rate': 24000} if audio is None else audio,
                     'num_speakers': 3 if speakers else 1, 'phoneme_type': 'espeak'}
    payloads = {'piper.exe': b'inert executable fixture; never executed',
                'voice.onnx': b'inert model fixture',
                'voice.json': json.dumps(configuration).encode('utf-8'),
                'espeak-ng-data/phontab': b'reviewed phoneme fixture',
                'espeak-ng-data/lang/uk': b'reviewed language fixture'}
    for name, raw in payloads.items():
        selected = root / name
        selected.parent.mkdir(parents=True, exist_ok=True)
        selected.write_bytes(raw)
    settings = dict(executable='piper.exe', model='voice.onnx', config='voice.json', language='en')
    if speakers:
        settings['speaker_ids'] = [0, 1, 2]
    manifest = root / 'manifest.json'
    manifest.write_text(json.dumps(dict(schema_version=1, engine='piper', model_id='UnicodeFixture',
        revision='c' * 40, license='Synthetic fixture only', license_accepted=True, trusted_weights=True,
        files={name: sha256(raw).hexdigest() for name, raw in payloads.items()}, settings=settings)),
        encoding='utf-8')
    executable = Path(sys.executable).resolve() if external else root / 'piper.exe'
    engine = engines.PiperEngine(executable, manifest)
    destination = tmp_path / 'Озвучення Ω'
    destination.mkdir()
    return engine, destination / 'Мовлення.wav'


def owned_child(monkeypatch, source):
    """Substitute only the inert executable, retaining real owner/stream paths."""
    original = engines.start_owned_process
    calls = []

    def start(command, **streams):
        incoming = streams['stdin_file']
        data = incoming.read()
        incoming.seek(0)
        calls.append((command, streams['cwd'], data))
        return original([str(Path(sys.executable).resolve()), '-I', '-B', '-c', source], **streams)

    monkeypatch.setattr(engines, 'start_owned_process', start)
    return calls


def read_pcm(path):
    with wave.open(str(path), 'rb') as reader:
        geometry = (reader.getnchannels(), reader.getsampwidth(), reader.getframerate(), reader.getnframes())
        return geometry, reader.readframes(reader.getnframes())


def test_windows_piper_uses_reviewed_relative_data_and_binary_stdout(tmp_path, monkeypatch):
    engine, output = profile(tmp_path, monkeypatch, speakers=True)
    pattern = b'\x0a\x00\x1a\x00\x00\x80\xff\x7f'
    payload = pattern * 150000  # More than MAX_LOG_BYTES; remains bounded PCM.
    calls = owned_child(monkeypatch,
        f'import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write({pattern!r} * 150000)')
    voice = tuple(engine._speaker_by_voice)[2]
    identity = engine.cache_identity(voice)
    assert identity['pcm_transport'] == 'windows-raw-wave-1'
    assert identity['espeak_data'] == 'espeak-ng-data'
    assert identity['speaker_id'] == 2
    engine.synthesize('First.\r\nSecond.\n\nThird.\n', output, voice=voice, language='en')
    assert len(calls) == 1
    command, cwd, data = calls[0]
    assert cwd == engine.manifest.root and not str(cwd).isascii()
    assert command[0] == str(engine.binary)
    assert command[command.index('--model') + 1] == 'voice.onnx'
    assert command[command.index('--config') + 1] == 'voice.json'
    assert command[command.index('--espeak_data') + 1] == 'espeak-ng-data'
    assert command[command.index('--speaker') + 1] == '2'
    assert command.count('--output_raw') == 1 and '--output_file' not in command
    assert all(str(argument).isascii() for argument in command[1:])
    assert data == b'First. Second.  Third.'
    assert read_pcm(output) == ((1, 2, 24000, len(payload) // 2), payload)
    retained = output.read_bytes()
    with pytest.raises(FileExistsError):
        engine.synthesize('Another request.', output, voice=voice, language='en')
    assert output.read_bytes() == retained and len(calls) == 1
    assert not list(output.parent.glob('.speech-*'))


@pytest.mark.parametrize('payload,diagnostic,error', [
    (b'', b'', engines.EngineUnavailable),
    (b'\x01', b'', engines.EngineUnavailable),
    (b'\x00' * 34, b'', ValueError),
    (b'\x00\x00', b'x' * 17, RuntimeError),
], ids=['empty', 'odd', 'pcm-budget', 'stderr-budget'])
def test_raw_stdout_rejects_invalid_frames_or_separate_budgets(tmp_path, monkeypatch, payload, diagnostic, error):
    monkeypatch.setattr(engines, 'MAX_PCM_BYTES', 32)
    monkeypatch.setattr(engines, 'MAX_LOG_BYTES', 16)
    output = tmp_path / 'Мовлення Ω.wav'
    source = f'import sys; sys.stdout.buffer.write({payload!r}); sys.stderr.buffer.write({diagnostic!r})'
    with pytest.raises(error):
        engines._run([Path(sys.executable).resolve(), '-I', '-B', '-c', source],
                     output=output, pcm_rate=24000, timeout=10)
    assert not output.exists()


@pytest.mark.parametrize('failure', ['exit', 'cancel', 'copy-cancel', 'copy-deadline'])
def test_failed_or_cancelled_raw_child_cannot_publish(tmp_path, monkeypatch, failure):
    engine, output = profile(tmp_path, monkeypatch)
    ready = tmp_path / 'child-ready'
    stopped = [False]
    source = 'import sys; sys.stdout.buffer.write(b"\\x0a\\x00" * 100000); sys.stdout.buffer.flush()'
    if failure == 'exit':
        source += '; sys.exit(7)'
        expected = engines.EngineUnavailable
    elif failure == 'cancel':
        source += f'; import pathlib,time; pathlib.Path({str(ready)!r}).write_bytes(b"ready"); time.sleep(60)'
        expected = InterruptedError
    else:
        write = wave.Wave_write.writeframesraw
        def interrupt_copy(writer, data):
            result = write(writer, data)
            stopped[0] = True
            return result
        monkeypatch.setattr(wave.Wave_write, 'writeframesraw', interrupt_copy)
        expected = InterruptedError
        if failure == 'copy-deadline':
            clock = engines.time.monotonic
            monkeypatch.setattr(engines.time, 'monotonic', lambda: clock() + (100 if stopped[0] else 0))
            expected = TimeoutError
    engine.timeout = 10
    calls = owned_child(monkeypatch, source)
    cancelled = lambda: (ready.exists() if failure == 'cancel' else stopped[0] and failure == 'copy-cancel')
    with pytest.raises(expected):
        engine.synthesize('Request.', output, voice=engine.voice_id, language='en', cancelled=cancelled)
    assert len(calls) == 1 and not output.exists()
    assert not list(output.parent.glob('.speech-*'))



@pytest.mark.parametrize('audio', [{}, {'sample_rate': True}, {'sample_rate': 7999}, {'sample_rate': 192001}])
def test_windows_raw_rate_must_be_explicit_and_valid(tmp_path, monkeypatch, audio):
    engine, output = profile(tmp_path, monkeypatch, audio=audio)
    monkeypatch.setattr(engines, 'start_owned_process', lambda *args, **kwargs: pytest.fail('Invalid rate started a child'))
    with pytest.raises(engines.EngineUnavailable, match='sample rate'):
        engine.synthesize('Request.', output, voice=engine.voice_id, language='en')
    assert not output.exists() and not list(output.parent.glob('.speech-*'))


def test_raw_rate_snapshot_is_bound_even_with_custom_verifier(tmp_path, monkeypatch):
    engine, output = profile(tmp_path, monkeypatch)
    config = engine.manifest.asset(engine.config)
    value = json.loads(config.read_bytes())
    value['audio']['sample_rate'] = 48000
    config.write_text(json.dumps(value), encoding='utf-8')
    engine._verify_assets = lambda **kwargs: None
    monkeypatch.setattr(engines, 'start_owned_process', lambda *args, **kwargs: pytest.fail('Changed config started a child'))
    with pytest.raises(engines.EngineUnavailable, match='configuration is invalid or changed'):
        engine.synthesize('Request.', output, voice=engine.voice_id, language='en')
    assert not output.exists()


@pytest.mark.parametrize('phase', ['before-child', 'during-child'])
def test_bundled_espeak_rejects_unlisted_data_before_publication(tmp_path, monkeypatch, phase):
    engine, output = profile(tmp_path, monkeypatch)
    extra = engine.manifest.root / 'espeak-ng-data' / 'unlisted'
    source = 'import sys; sys.stdout.buffer.write(b"\\x0a\\x00")'
    if phase == 'before-child':
        extra.write_bytes(b'unreviewed')
    else:
        source += '; import pathlib; pathlib.Path("espeak-ng-data/unlisted").write_bytes(b"unreviewed")'
    calls = owned_child(monkeypatch, source)
    with pytest.raises(ModelManifestError, match='complete reviewed inventory'):
        engine.synthesize('Request.', output, voice=engine.voice_id, language='en')
    assert len(calls) == (0 if phase == 'before-child' else 1)
    assert not output.exists() and not list(output.parent.glob('.speech-*'))


@pytest.mark.parametrize('missing', ['binary', 'all-data'])
def test_bundled_data_requires_declared_runtime_members(tmp_path, monkeypatch, missing):
    engine, output = profile(tmp_path, monkeypatch)
    manifest = engine.manifest.path
    value = json.loads(manifest.read_bytes())
    if missing == 'binary':
        del value['files']['piper.exe']
    else:
        value['files'] = {name: digest for name, digest in value['files'].items()
                          if not name.startswith('espeak-ng-data/')}
    manifest.write_text(json.dumps(value), encoding='utf-8')
    engine = engines.PiperEngine(engine.binary, manifest)
    monkeypatch.setattr(engines, 'start_owned_process', lambda *args, **kwargs: pytest.fail('Unlisted runtime started a child'))
    with pytest.raises(ModelManifestError, match='reviewed'):
        engine.synthesize('Request.', output, voice=engine.voice_id, language='en')
    assert not output.exists()


def test_external_binary_keeps_its_data_selection(tmp_path, monkeypatch):
    engine, output = profile(tmp_path, monkeypatch, external=True)
    calls = owned_child(monkeypatch, 'import sys; sys.stdout.buffer.write(b"\\x0a\\x00")')
    assert 'espeak_data' not in engine.cache_identity(engine.voice_id)
    engine.synthesize('Request.', output, voice=engine.voice_id, language='en')
    assert '--espeak_data' not in calls[0][0]
    assert read_pcm(output) == ((1, 2, 24000, 1), b'\x0a\x00')


def test_default_runner_keeps_binary_log_result_and_limit(monkeypatch):
    command = [Path(sys.executable).resolve(), '-I', '-B', '-c',
               'import sys; sys.stdout.buffer.write(b"\\x00\\x0a\\x1a\\xff")']
    assert engines._run(command, timeout=10) == b'\x00\x0a\x1a\xff'
    monkeypatch.setattr(engines, 'MAX_LOG_BYTES', 3)
    with pytest.raises(RuntimeError, match='diagnostic byte budget'):
        engines._run(command, timeout=10)
