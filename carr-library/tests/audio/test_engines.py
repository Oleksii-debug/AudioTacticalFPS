import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch
import wave

import pytest

from carr_library.audio.engines import (DordiaiVoicesEngine, EngineUnavailable, FliteEngine, ESpeakEngine,
    PiperEngine, SAPI5Engine, Voice, VoiceRegistry, _DORDIAI_OFFLINE_BOOTSTRAP, _SAPI_SCRIPT, _run, default_registry)


def wav(path, data=b'\x01\x00' * 240):
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(24000)
        stream.writeframes(data)


@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
def test_piper_local_cli_applies_pcm_volume(tmp_path, monkeypatch, cli):
    assets = {'voice.onnx': b'model fixture', 'voice.json': b'{"audio":{"sample_rate":24000}}'}
    settings = dict(model='voice.onnx', config='voice.json', language='uk')
    executable = Path(sys.executable).resolve()
    if cli == 'python-module':
        executable = tmp_path / 'python.exe'
        assets[executable.name] = b'python runtime fixture'
        settings.update(cli=cli, executable=executable.name)
    for name, content in assets.items():
        (tmp_path / name).write_bytes(content)
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps(dict(schema_version=1, engine='piper', model_id='Fixture',
        revision='a' * 40, license='Fixture only', license_accepted=True, trusted_weights=True,
        files={name: sha256(content).hexdigest() for name, content in assets.items()},
        settings=settings)), encoding='utf-8')
    engine = PiperEngine(executable, manifest)
    from carr_library.audio.kx47_named_voice import _carrier
    from carr_library.audio.models import digest
    registry = VoiceRegistry((engine,))
    expected_voice = engine.voices()[0]
    expected_identity = digest(engine.cache_identity(engine.voice_id))
    with patch.object(engine, '_verify_assets', wraps=engine._verify_assets) as verify:
        assert _carrier(registry, engine.voice_id, 'uk', lambda: False) == (expected_voice, expected_identity)
        assert verify.call_count == 1

    def local_cli(command, *, data, output, cwd, env, **kwargs):
        assert '--volume' not in command and '--speaker' not in command
        expected_output = '--output_raw' if cli == 'standalone' and sys.platform == 'win32' else '--output_file'
        assert expected_output in command
        start = command.index('--model')
        assert cwd == tmp_path and command[start:start + 4] == ['--model', 'voice.onnx', '--config', 'voice.json']
        if cli == 'python-module':
            assert command[1:6] == ['-I', '-S', '-B', '-X', 'utf8']
            target_worker = Path(command[6])
            assert target_worker.name == 'piper_module_worker.py' and target_worker.is_file()
            assert command[7] == 'uk'
            assert env['OMP_THREAD_LIMIT'] == '1'
        else:
            assert start == 1
        assert data.decode('utf-8') == 'Тест.'
        wav(output, struct.pack('<4h', -32768, -1000, 1000, 32766))
        return b''

    monkeypatch.setattr('carr_library.audio.engines._run', local_cli)
    target = tmp_path / 'result.wav'
    engine.synthesize('Тест.', target, voice=engine.voice_id, language='uk', volume=.5)
    with wave.open(str(target), 'rb') as reader:
        assert reader.getnframes() == 4 and reader.getframerate() == 24000
        assert struct.unpack('<4h', reader.readframes(4)) == (-16384, -500, 500, 16383)


def test_piper_moves_explicit_ukrainian_stress_without_changing_other_phonemes():
    from carr_library.audio.piper_module_worker import apply_ukrainian_stress

    calls = []

    def phonemize(language, text):
        calls.append((language, text))
        return [list('zamˈok')]

    assert apply_ukrainian_stress('За́мок. замо́к, замок. José [[fɔː]]', phonemize) == (
        '[[zˈamok]]. [[zamˈok]], замок. José [[fɔː]]')
    assert calls == [('uk', 'Замок'), ('uk', 'замок')]
    for text in ('з́амок', 'за́мо́к'):
        with pytest.raises(ValueError, match='stress mark'):
            apply_ukrainian_stress(text, phonemize)
    with pytest.raises(ValueError, match='map the marked Ukrainian vowel'):
        apply_ukrainian_stress('за́', phonemize)


def test_registry_never_silently_substitutes_missing_engine(tmp_path):
    registry = VoiceRegistry()
    with pytest.raises(EngineUnavailable, match='No substitute'):
        registry.synthesize('Test', tmp_path / 'voice.wav', voice='sapi5:default')
    assert not (tmp_path / 'voice.wav').exists()


@pytest.mark.parametrize('setting,value', [('rate', float('nan')), ('volume', float('inf')),
                                        ('pitch', True), ('volume', 1.2), ('rate', -11)])
def test_invalid_controls_fail_before_engine_execution(tmp_path, setting, value):
    with pytest.raises(ValueError):
        VoiceRegistry().synthesize('Test', tmp_path / 'voice.wav', voice='missing:voice', **{setting: value})


def test_sapi_command_is_constant_and_text_remains_json_data(tmp_path):
    engine = SAPI5Engine(Path(sys.executable).resolve())
    captured = []
    def fake(command, **kwargs):
        captured.append((command, kwargs))
        request = json.loads(kwargs['data'])
        if request['operation'] == 'voices':
            return json.dumps([{'id':'test-id','name':'Test Voice','language':'en-US',
                                'default':True,'version':'fixture'}]).encode()
        wav(request['output'])
        return b'{"complete":true,"voice_id":"test-id"}'
    hostile = '$(Remove-Item C:\\sample); <speak>not executable SSML</speak> "quotes"'
    with patch('carr_library.audio.engines._run', fake):
        engine.synthesize(hostile, tmp_path / 'voice.wav', voice='sapi5:default')
        assert engine.cache_identity('sapi5:default')['version'] == 'fixture'
    command, kwargs = captured[-1]
    assert hostile not in ' '.join(map(str, command))
    assert json.loads(kwargs['data'])['text'] == hostile
    assert base64.b64decode(command[-1]).decode('utf-16-le') == _SAPI_SCRIPT
    assert '.SpeakSsml' not in _SAPI_SCRIPT
    assert (tmp_path / 'voice.wav').is_file()


def test_sapi_unavailable_pitch_and_language_fail_closed(tmp_path):
    engine = SAPI5Engine(Path(sys.executable).resolve())
    engine._records = {'sapi5:test': {'id':'id','name':'voice','language':'en-US','version':'fixture'}}
    with pytest.raises(EngineUnavailable, match='pitch'):
        engine.synthesize('Test', tmp_path / 'v.wav', voice='sapi5:test', pitch=2)
    with pytest.raises(EngineUnavailable, match='language'):
        engine.synthesize('Test', tmp_path / 'v.wav', voice='sapi5:test', language='uk')


def test_native_sapi_fallback_keeps_normal_token_identity_and_renders_exact_voice(tmp_path, monkeypatch):
    from carr_library.audio import engines

    # Exercise the native protocol with a regular executable, not the Linux launcher symlink.
    monkeypatch.setattr(engines.sys, 'executable', str(Path(sys.executable).resolve()))
    engine = SAPI5Engine(Path(sys.executable).resolve(), native_fallback=True)
    token = r'HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices\Tokens\DESKTOP_EN'
    desktop = {'token': token, 'name': 'Fixture desktop', 'language': '409'}
    online = dict(desktop, token=token + '_ONLINE', name='Fixture Online')
    calls = []
    monkeypatch.setattr(engines, 'find_spec', lambda name: object() if name == 'comtypes' else None)

    def unavailable(*args, **kwargs):
        raise EngineUnavailable('Unavailable Windows system speech wrapper.')

    def native(request, *, output=None, **kwargs):
        calls.append(request)
        if request['operation'] == 'voices':
            return {'voices': [desktop, online], 'default_token': token}
        wav(output)
        return {'status': 'rendered'}

    monkeypatch.setattr(engine, '_call', unavailable)
    monkeypatch.setattr(engine, '_native_request', native)
    voice, = engine.voices()
    assert voice.id == 'sapi5:' + sha256(b'DESKTOP_EN').hexdigest()[:24]
    assert voice.languages == ('en-US',)
    identity = engine.cache_identity('sapi5:default')
    assert identity['version'] == 'native-comtypes/1' and len(identity['worker_sha256']) == 64
    assert engine.synthesize('Literal text.', tmp_path / 'native.wav', voice='sapi5:default').is_file()
    assert calls[-1] == {'operation': 'render', 'token': token, 'text': 'Literal text.',
                         'rate': 0, 'volume': 100, 'punctuation': False}


def test_espeak_does_not_substitute_another_language(tmp_path):
    engine = ESpeakEngine(Path(sys.executable).resolve())
    engine._voices = {'espeak-ng:en': Voice('espeak-ng:en','English',('en',),'espeak-ng')}
    with pytest.raises(EngineUnavailable, match='language'):
        engine.synthesize('Привіт.',tmp_path/'speech.wav',voice='espeak-ng:en',language='uk')


def test_local_process_cancellation_stops_owned_worker():
    started = time.monotonic()
    with pytest.raises(InterruptedError):
        _run([Path(sys.executable).resolve(), '-I', '-B', '-c', 'import time; time.sleep(20)'],
             cancelled=lambda: time.monotonic() - started > .12)
    assert time.monotonic() - started < 5


def test_engine_logs_do_not_expose_document_content():
    with pytest.raises(EngineUnavailable) as caught:
        _run([Path(sys.executable).resolve(), '-I', '-B', '-c',
              'import sys; print("PRIVATE DOCUMENT",file=sys.stderr);sys.exit(3)'])
    assert 'PRIVATE DOCUMENT' not in str(caught.value)


def protocol_engine(tmp_path):
    engine = object.__new__(DordiaiVoicesEngine)
    engine.manifest = SimpleNamespace(root=tmp_path)
    engine.timeout = 5
    return engine


def test_dordiai_real_process_protocol_streams_pcm_and_requests_next(tmp_path):
    # This is a protocol fixture, not neural speech acceptance.
    worker = tmp_path / 'worker.py'
    worker.write_text('''import sys,json,base64
request=json.loads(sys.stdin.readline())
assert request['text']=='Literal test text'
print(json.dumps({'chunk':base64.b64encode(b'\\x01\\x00'*24).decode()}),flush=True)
assert json.loads(sys.stdin.readline())=={'mode':'next'}
print(json.dumps({'chunk':base64.b64encode(b'\\x02\\x00'*36).decode()}),flush=True)
assert json.loads(sys.stdin.readline())=={'mode':'next'}
print(json.dumps({'finished':True}),flush=True)
''', encoding='utf-8')
    target = tmp_path / 'audio.wav'
    protocol_engine(tmp_path)._stream([str(Path(sys.executable).resolve()), '-I', '-B', str(worker)],
                                     {'text':'Literal test text'}, target, lambda: False)
    with wave.open(str(target),'rb') as source:
        assert source.getframerate() == 24000
        assert source.getnframes() == 60
        assert source.readframes(60) == b'\x01\x00'*24 + b'\x02\x00'*36


@pytest.mark.parametrize('reply', [{'chunk':'!!invalid'}, {'chunk':'AA=='}, {'finished':True},
                                 {'pcm':'AQI=', 'chunk':'AQI='}, {'finished':True,'pcm':'AQI='},
                                 ['unexpected']])
def test_dordiai_protocol_rejects_invalid_or_empty_pcm(tmp_path, reply):
    worker = tmp_path / 'worker.py'
    worker.write_text('import sys;sys.stdin.readline();print(' + repr(json.dumps(reply)) + ',flush=True)\n', encoding='utf-8')
    with pytest.raises((ValueError, EngineUnavailable)):
        protocol_engine(tmp_path)._stream([str(Path(sys.executable).resolve()), '-I', '-B', str(worker)],
                                         {'text':'test'}, tmp_path/'audio.wav', lambda: False)


def test_dordiai_worker_denies_network_before_external_code(tmp_path):
    worker = tmp_path / 'worker.py'
    worker.write_text('import socket;socket.create_connection(("127.0.0.1",9))', encoding='utf-8')
    with pytest.raises(EngineUnavailable):
        _run([Path(sys.executable).resolve(), '-I', '-B', '-c', _DORDIAI_OFFLINE_BOOTSTRAP, worker])


def test_dordiai_cancels_worker_that_never_reads_large_unicode_request(tmp_path):
    worker = tmp_path/'worker.py'
    worker.write_text('import time;time.sleep(20)',encoding='utf-8')
    started = time.monotonic()
    with pytest.raises(InterruptedError):
        protocol_engine(tmp_path)._stream([str(Path(sys.executable).resolve()), '-I', '-B', str(worker)],
            {'text':'\U0001f600'*8000}, tmp_path/'audio.wav', lambda: time.monotonic()-started > .15)
    assert time.monotonic()-started < 4


def local_flite():
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('No local FFmpeg build is installed.')
    engine = FliteEngine(Path(ffmpeg).resolve())
    try:
        engine.voices()
    except EngineUnavailable:
        pytest.skip('This installed FFmpeg does not include libflite.')
    return engine


def test_actual_flite_speech_has_nonzero_pcm_and_cannot_overwrite(tmp_path):
    engine = local_flite()
    voice = engine.voices()[0].id
    target = engine.synthesize('A real local voice reads this sentence.', tmp_path/'actual.wav', voice=voice)
    with wave.open(str(target),'rb') as source:
        pcm = source.readframes(source.getnframes())
        assert source.getnframes() > 2400
        assert source.getframerate() == 24000
        assert any(pcm)
    previous = target.read_bytes()
    with pytest.raises(FileExistsError):
        engine.synthesize('Different text.', target, voice=voice)
    assert target.read_bytes() == previous


def test_actual_flite_treats_filter_metacharacters_as_text(tmp_path):
    engine = local_flite()
    marker = tmp_path/'not-created'
    text = 'Hello. [out]; amovie=https://invalid.test/private. $(touch not-created)'
    target = engine.synthesize(text, tmp_path/'safe.wav', voice=engine.voices()[0].id)
    assert target.is_file() and not marker.exists()
    with pytest.raises(EngineUnavailable, match='English only'):
        engine.synthesize('Привіт.', tmp_path/'uk.wav',voice=engine.voices()[0].id,language='uk')


@pytest.mark.skipif(os.name != 'nt', reason='Actual SAPI synthesis requires Windows.')
def test_actual_installed_windows_sapi_voice(tmp_path):
    engine = SAPI5Engine()
    voices = engine.voices()
    assert voices, 'No usable installed Windows SAPI 5 voice is available.'
    selected = voices[0]
    target = engine.synthesize('This is a local Windows speech test.', tmp_path/'sapi.wav',
                              voice=selected.id, language=selected.languages[0])
    with wave.open(str(target),'rb') as source:
        assert source.getnframes() > 0
        assert any(source.readframes(source.getnframes()))
    # SelectVoice itself accepts substrings. Our actual helper must reject a
    # request that differs from the full installed name or its opaque ID.
    record = engine._records[selected.id]
    for name, identity in ((record['name'][:-1], record['id']),
                           (record['name'], record['id'] + '-not-installed')):
        rejected = tmp_path / 'wrong-voice.wav'
        with pytest.raises(EngineUnavailable):
            engine._call({'operation': 'speak', 'voice': name, 'voice_id': identity,
                          'text': 'Synthetic rejection probe.', 'output': str(rejected),
                          'rate': 0, 'volume': 100})
        assert not rejected.exists()


def _piper_speaker_fixture(tmp_path, ids, config, cli='standalone'):
    if isinstance(config, dict):
        config = {'audio': {'sample_rate': 24000}, **config}
    assets = {'voice.onnx': b'fixture', 'voice.json': json.dumps(config).encode('utf-8'),
              'piper-runtime.exe': b'fixture runtime'}
    settings = dict(model='voice.onnx', config='voice.json', language='uk-UA',
                    name='Ukrainian TTS', speaker_ids=ids)
    if cli == 'python-module':
        settings.update(cli=cli, executable='piper-runtime.exe')
    for name, content in assets.items():
        (tmp_path / name).write_bytes(content)
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps(dict(schema_version=1, engine='piper', model_id='SpeakerFixture',
        revision='b' * 40, license='Fixture only', license_accepted=True, trusted_weights=True,
        files={name: sha256(content).hexdigest() for name, content in assets.items()},
        settings=settings)), encoding='utf-8')
    return PiperEngine(tmp_path / 'piper-runtime.exe', manifest)


@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
def test_res02_piper_speaker_selection_is_exact_and_cache_distinct(tmp_path, monkeypatch, cli):
    engine = _piper_speaker_fixture(tmp_path, [2, 0, 1],
        {'num_speakers': 3, 'speaker_id_map': {'lada': 0, 'mykyta': 1, 'tetiana': 2}}, cli)
    registry = VoiceRegistry((engine,))
    voices = registry.voices()
    assert [v.name for v in voices] == ['Ukrainian TTS / tetiana', 'Ukrainian TTS / lada', 'Ukrainian TTS / mykyta']
    assert len({v.id for v in voices}) == 3
    assert [registry.cache_identity(v.id)['speaker_id'] for v in voices] == [2, 0, 1]
    assert all(v.languages == ('uk-UA',) for v in voices)
    rendered = []
    def local_cli(command, *, data, output, **kwargs):
        assert command.count('--speaker') == 1
        rendered.append(int(command[command.index('--speaker') + 1]))
        assert data.decode('utf-8') == 'Замок.'
        wav(output)
        return b''
    monkeypatch.setattr('carr_library.audio.engines._run', local_cli)
    for i, voice in enumerate(voices):
        described, identity = engine.review_voice(voice.id)
        assert described == voice and identity['speaker_id'] == [2, 0, 1][i]
        registry.synthesize('Замок.', tmp_path / f'{i}.wav', voice=voice.id, language='uk')
    assert rendered == [2, 0, 1]
    for wrong in (voices[0].id.rsplit(':speaker:', 1)[0], voices[0].id.rsplit(':', 1)[0] + ':3'):
        with pytest.raises(EngineUnavailable):
            registry.synthesize('Тест.', tmp_path / 'wrong.wav', voice=wrong, language='uk')
    assert not (tmp_path / 'wrong.wav').exists() and rendered == [2, 0, 1]


@pytest.mark.parametrize('ids', [None, [], [True], [-1], [1.0], ['1'], [0, 0], [4096], {}, [0] * 257])
def test_res02_piper_rejects_invalid_explicit_speaker_ids(tmp_path, ids):
    from carr_library.audio.engines import ModelManifestError
    with pytest.raises(ModelManifestError, match='speaker_ids'):
        _piper_speaker_fixture(tmp_path, ids, {'num_speakers': 3})


@pytest.mark.parametrize('config', [{}, [], {'num_speakers': True}, {'num_speakers': 1},
    {'num_speakers': 2}, {'num_speakers': 3, 'speaker_id_map': []},
    {'num_speakers': 3, 'speaker_id_map': {'one': True}},
    {'num_speakers': 3, 'speaker_id_map': {'one': 1, 'alias': 1}},
    {'num_speakers': 3, 'speaker_id_map': {'': 1}},
    {'num_speakers': 3, 'speaker_id_map': {'bad\nname': 1}}])
def test_res02_piper_rejects_invalid_speaker_model(tmp_path, monkeypatch, config):
    from carr_library.audio.engines import ModelManifestError
    engine = _piper_speaker_fixture(tmp_path, [2], config)
    monkeypatch.setattr('carr_library.audio.engines._run', lambda *args, **kwargs: pytest.fail('unexpected synthesis'))
    with pytest.raises(ModelManifestError):
        engine.voices()
    with pytest.raises(ModelManifestError):
        engine.synthesize('Тест.', tmp_path / 'wrong.wav', voice=engine.voice_id, language='uk')
    assert not (tmp_path / 'wrong.wav').exists()


def test_res02_piper_unnamed_speaker_and_changed_configuration(tmp_path):
    from carr_library.audio.engines import ModelManifestError
    engine = _piper_speaker_fixture(tmp_path, [1], {'num_speakers': 3})
    assert engine.voices()[0].name == 'Ukrainian TTS / speaker 1'
    # Deliberately bypass the ordinary asset verifier to exercise the exact
    # speaker-config snapshot binding itself.
    engine._verify_assets = lambda **kwargs: None
    (tmp_path / 'voice.json').write_text('{"num_speakers": 4}', encoding='utf-8')
    with pytest.raises(ModelManifestError, match='configuration changed'):
        engine.cache_identity(engine.voice_id)


@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
def test_res02_ukrainian_text_inventory_is_bound_before_either_cli(tmp_path, monkeypatch, cli):
    inventory = "_^$ !',-.:;?абвгґдеєжзиіїйклмнопрстуфхцчшщьюя\u0301\u0306\u0308—"
    engine = _piper_speaker_fixture(tmp_path, [0],
        {'num_speakers': 3, 'phoneme_type': 'text',
         'phoneme_id_map': {char: [index] for index, char in enumerate(inventory)}}, cli)
    sent = []
    def local_cli(command, *, data, output, **kwargs):
        sent.append(data.decode('utf-8'))
        wav(output)
        return b''
    monkeypatch.setattr('carr_library.audio.engines._run', local_cli)
    target = tmp_path / 'result.wav'
    source = 'За́мок, П’ять.'
    engine.synthesize(source, target, voice=engine.voice_id, language='uk')
    assert sent == ["за́мок, п'ять."]
    assert source == 'За́мок, П’ять.'
    saved = target.read_bytes()
    for i, unsupported in enumerate(('42', 'hello україна')):
        rejected = tmp_path / f'rejected-{i}.wav'
        with pytest.raises(EngineUnavailable, match='compatible voice or language'):
            engine.synthesize(unsupported, rejected, voice=engine.voice_id, language='uk')
        assert not rejected.exists()
        assert target.read_bytes() == saved
    for i, malformed in enumerate(('слово \u0301', 'а\u0308', 'а\u0306')):
        rejected = tmp_path / f'malformed-{i}.wav'
        with pytest.raises(EngineUnavailable, match='combining marks'):
            engine.synthesize(malformed, rejected, voice=engine.voice_id, language='uk')
        assert not rejected.exists()
        assert target.read_bytes() == saved
    for i, reserved in enumerate(('_', 'а^б', 'за́мок $')):
        rejected = tmp_path / f'reserved-{i}.wav'
        with pytest.raises(EngineUnavailable, match='reserved Piper sequence'):
            engine.synthesize(reserved, rejected, voice=engine.voice_id, language='uk')
        assert not rejected.exists()
        assert target.read_bytes() == saved
    # The independent create-only contract must reject existing output even
    # for valid text, and never invoke either CLI a second time.
    with pytest.raises(FileExistsError):
        engine.synthesize(source, target, voice=engine.voice_id, language='uk')
    assert target.read_bytes() == saved
    assert not list(tmp_path.glob('.speech-*'))
    assert sent == ["за́мок, п'ять."]
    if cli == 'standalone':
        assert engine.cache_identity(engine.voice_id)['adapter'] == 'piper-pcm-gain-6'


@pytest.mark.parametrize('cli,kind,source,error', [
    ('standalone', 'espeak', 'за́мок', 'Python-module Piper'),
    ('standalone', 'espeak', 'замо́к', 'Python-module Piper'),
    ('standalone', 'espeak', 'з́амок', 'stress mark'),
    ('python-module', 'espeak', 'за́мо́к', 'stress mark'),
    ('standalone', 'pinyin', 'за́мок', 'phoneme type'),
    ('python-module', 'pinyin', 'за́мок', 'phoneme type'),
])
def test_res02_marked_piper_request_rejected_without_child_or_output(tmp_path, monkeypatch, cli, kind, source, error):
    engine = _piper_speaker_fixture(tmp_path, [0],
        {'num_speakers': 3, 'phoneme_type': kind}, cli)
    monkeypatch.setattr('carr_library.audio.engines._run',
                        lambda *args, **kwargs: pytest.fail('unexpected synthesis'))
    target = tmp_path / 'rejected.wav'
    with pytest.raises(EngineUnavailable, match=error):
        engine.synthesize(source, target, voice=engine.voice_id, language='uk-UA')
    assert not target.exists()
    assert not list(tmp_path.glob('.speech-*'))
    if cli == 'standalone':
        assert engine.cache_identity(engine.voice_id)['adapter'] == 'piper-pcm-gain-6'


def test_res02_marked_piper_espeak_keeps_python_worker_route(tmp_path, monkeypatch):
    engine = _piper_speaker_fixture(tmp_path, [0],
        {'num_speakers': 3, 'phoneme_type': 'espeak'}, 'python-module')
    seen = []
    def local_cli(command, *, data, output, **kwargs):
        assert Path(command[6]).name == 'piper_module_worker.py'
        assert command[7] == 'uk-UA'
        seen.append(data.decode('utf-8'))
        wav(output)
        return b''
    monkeypatch.setattr('carr_library.audio.engines._run', local_cli)
    target = tmp_path / 'result.wav'
    engine.synthesize('за́мок, замо́к', target, voice=engine.voice_id, language='uk-UA')
    assert seen == ['за́мок, замо́к'] and target.is_file()


# RES-02: native SAPI inventory/default and cache identities must not alias
# different COM tokens that happen to have the same leaf name.
_RES02_NATIVE_TOKEN = r'HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices\Tokens\VOICE'
_RES02_OTHER_TOKEN = r'HKEY_CURRENT_USER\SOFTWARE\Microsoft\Speech\Voices\Tokens\VOICE'


def _res02_native_adapter(rows, default):
    engine = object.__new__(SAPI5Engine)
    engine.id = 'sapi5'
    engine.binary = 'fixture'
    engine._native_request = lambda *a, **k: {'voices': rows, 'default_token': default}
    return engine


def _res02_native_row(token, name='Desktop', lang='409'):
    return {'token': token, 'name': name, 'language': lang}


@pytest.mark.parametrize('default', [_RES02_OTHER_TOKEN, _RES02_NATIVE_TOKEN + '_ONLINE',
                                     _RES02_NATIVE_TOKEN + '_MISSING'])
def test_res02_explicit_different_default_is_not_replaced(default):
    engine = _res02_native_adapter([_res02_native_row(_RES02_NATIVE_TOKEN)], default)
    assert engine._native_voices(cancelled=lambda: False)[0]['default'] is False


@pytest.mark.parametrize('default', ['', _RES02_NATIVE_TOKEN, _RES02_NATIVE_TOKEN.lower()])
def test_res02_empty_or_exact_default_preserves_compatibility(default):
    engine = _res02_native_adapter([_res02_native_row(_RES02_NATIVE_TOKEN)], default)
    assert engine._native_voices(cancelled=lambda: False)[0]['default'] is True


def test_res02_filtered_online_default_is_not_replaced():
    rows = [_res02_native_row(_RES02_NATIVE_TOKEN),
            _res02_native_row(_RES02_OTHER_TOKEN, 'Fixture Online')]
    result = _res02_native_adapter(rows, _RES02_OTHER_TOKEN)._native_voices(cancelled=lambda: False)
    assert len(result) == 1 and result[0]['default'] is False


def test_res02_filtered_unrecognized_language_default_is_not_replaced():
    rows = [_res02_native_row(_RES02_NATIVE_TOKEN),
            _res02_native_row(_RES02_OTHER_TOKEN, lang='FFFF')]
    result = _res02_native_adapter(rows, _RES02_OTHER_TOKEN)._native_voices(cancelled=lambda: False)
    assert len(result) == 1 and result[0]['default'] is False


def _res02_native_identity(token, monkeypatch):
    engine = _res02_native_adapter([_res02_native_row(token)], token)
    record = engine._native_voices(cancelled=lambda: False)[0]
    engine._record = lambda *a, **k: record
    monkeypatch.setattr('carr_library.audio.engines.digest_file', lambda *a, **k: 'a' * 64)
    return engine.cache_identity('sapi5:fixture')


@pytest.mark.parametrize('token', [_RES02_NATIVE_TOKEN, _RES02_OTHER_TOKEN,
                                   _RES02_NATIVE_TOKEN.lower()])
def test_res02_native_identity_binds_full_token(token, monkeypatch):
    assert _res02_native_identity(token, monkeypatch)['native_token_sha256'] == sha256(token.encode()).hexdigest()


def test_res02_same_leaf_different_full_token_changes_cache_key(monkeypatch):
    a = _res02_native_identity(_RES02_NATIVE_TOKEN, monkeypatch)
    b = _res02_native_identity(_RES02_OTHER_TOKEN, monkeypatch)
    assert a['voice'] == b['voice']
    assert a != b


def test_res02_native_identity_stable_for_same_token(monkeypatch):
    assert _res02_native_identity(_RES02_NATIVE_TOKEN, monkeypatch) == _res02_native_identity(
        _RES02_NATIVE_TOKEN, monkeypatch)


def test_res02_powershell_identity_unchanged(monkeypatch):
    engine = _res02_native_adapter([], '')
    engine._record = lambda *a, **k: {'id': 'VOICE', 'version': 'fixture'}
    monkeypatch.setattr('carr_library.audio.engines.digest_file', lambda *a, **k: 'a' * 64)
    result = engine.cache_identity('sapi5:fixture')
    assert set(result) == {'adapter', 'engine', 'voice', 'version', 'binary_sha256'}
