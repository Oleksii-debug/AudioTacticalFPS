"""Negative contracts for the narrow native audio-upload qualification peer."""
import ast
import importlib.util
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest


@pytest.fixture
def probe():
    path = Path(__file__).with_name('native_res14_audio_tasks_smoke.py')
    spec = importlib.util.spec_from_file_location('res14_audio_native_contract', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wire(probe, capability='transcription'):
    boundary = 'carr-audio-' + 'a' * 48
    cloning = capability == 'voice_cloning'
    fields = ([('name', probe.VOICE_NAME), ('remove_background_noise', 'false')]
              if cloning else [('model', probe.MODEL), ('response_format', 'json'), ('language', 'uk')])
    chunks = []
    for name, value in fields:
        chunks.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
                       f'{value}\r\n').encode())
    field = 'files' if cloning else 'file'
    chunks.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; '
                   'filename="sample-001.wav"\r\nContent-Type: audio/wav\r\n\r\n').encode())
    chunks.extend((probe.synthetic_pcm(), f'\r\n--{boundary}--\r\n'.encode()))
    content_type = 'multipart/form-data; boundary=' + boundary
    headers = {'Content-Type': content_type, **({'xi-api-key': 'synthetic-only'} if cloning else {})}
    return ('/v1/voices/add' if cloning else '/v1/audio/transcriptions'), headers, b''.join(chunks)


def profile(probe, **changes):
    fields = dict(fingerprint='bound-profile', provider='elevenlabs',
                  endpoint=probe.OFFICIAL_VOICE_ENDPOINT, local=False,
                  model='instant-voice-cloning', capabilities=('voice_cloning',))
    fields.update(changes)
    return SimpleNamespace(**fields)


def test_synthetic_audio_is_complete_owned_pcm_without_metadata(probe):
    data = probe.synthetic_pcm()
    assert data == probe.synthetic_pcm() and len(data) == 16044
    with wave.open(BytesIO(data), 'rb') as stream:
        assert stream.getparams()[:4] == (1, 2, 16000, 8000)
        assert len(stream.readframes(8001)) == 16000
    assert data[:4] == b'RIFF' and data[8:16] == b'WAVEfmt '
    assert data[36:40] == b'data'


@pytest.mark.parametrize('capability', ['transcription', 'voice_cloning'])
def test_peer_requires_exact_typed_multipart_and_selected_pcm(probe, capability):
    path, headers, raw = wire(probe, capability)
    assert probe.validate_audio_request(path, headers, raw, probe.synthetic_pcm(), 'synthetic-only') == capability


@pytest.mark.parametrize('path', ['/audio/transcriptions', '/v1/voices', '/v1/voices/add?key=x',
                                  '/v1/text-to-speech/native-fixture-voice'])
def test_peer_refuses_unreviewed_routes_including_followup_speech(probe, path):
    _, headers, raw = wire(probe)
    with pytest.raises(AssertionError, match='route'):
        probe.validate_audio_request(path, headers, raw, probe.synthetic_pcm(), 'synthetic-only')


@pytest.mark.parametrize('header', ['Authorization', 'Cookie', 'X-API-Key', 'xi-api-key'])
def test_local_asr_peer_refuses_credentials(probe, header):
    path, headers, raw = wire(probe)
    with pytest.raises(AssertionError, match='credentials'):
        probe.validate_audio_request(path, {**headers, header: 'synthetic-only'}, raw,
                                     probe.synthetic_pcm(), 'synthetic-only')


@pytest.mark.parametrize('before,after', [
    (b'name="model"', b'name="other"'),
    (b'native-synthetic-asr', b'unreviewed-model'),
    (b'name="language"\r\n\r\nuk', b'name="language"\r\n\r\nen'),
    (b'filename="sample-001.wav"', b'filename="private-name.wav"'),
    (b'Content-Type: audio/wav', b'Content-Type: audio/mpeg'),
    (b'WAVEfmt ', b'WAVEjunk'),
])
def test_peer_refuses_changed_metadata_or_audio(probe, before, after):
    path, headers, raw = wire(probe)
    assert before in raw
    with pytest.raises(AssertionError):
        probe.validate_audio_request(path, headers, raw.replace(before, after, 1),
                                     probe.synthetic_pcm(), 'synthetic-only')


@pytest.mark.parametrize('changes', [
    {'fingerprint': 'different'}, {'provider': 'openai-compatible'},
    {'endpoint': 'https://other.invalid/v1'}, {'endpoint': 'http://127.0.0.1:1234/v1'},
    {'local': True}, {'model': 'different'}, {'capabilities': ('tts',)},
])
def test_voice_fixture_never_generalizes_the_official_profile_binding(probe, changes):
    _, headers, raw = wire(probe, 'voice_cloning')
    content_type = headers.pop('Content-Type')
    with pytest.raises(AssertionError, match='unbound profile|nonofficial endpoint'):
        probe.require_voice_fixture_binding(profile(probe, **changes), '/voices/add', raw,
            headers, content_type, 'bound-profile', probe.synthetic_pcm(), 'synthetic-only', lambda: False)


@pytest.mark.parametrize('route,cancelled', [('/text-to-speech/native-fixture-voice', False),
                                            ('/voices/add', True)])
def test_voice_fixture_refuses_followup_or_cancelled_calls(probe, route, cancelled):
    _, headers, raw = wire(probe, 'voice_cloning')
    content_type = headers.pop('Content-Type')
    with pytest.raises(AssertionError, match='unapproved or cancelled'):
        probe.require_voice_fixture_binding(profile(probe), route, raw, headers,
            content_type, 'bound-profile', probe.synthetic_pcm(), 'synthetic-only', lambda: cancelled)


def test_voice_fixture_only_opens_owned_loopback_after_binding_and_closes_it(probe, monkeypatch):
    observed = []

    class Connection:
        def __init__(self, host, port, *, timeout):
            observed.append(('open', host, port, timeout))

        def request(self, method, path, *, body, headers):
            assert method == 'POST' and path == '/v1/voices/add'
            assert body == raw and headers['Content-Type'] == content_type
            observed.append(('request', method, path))

        def getresponse(self):
            return SimpleNamespace(status=200, read=lambda maximum: probe.CLONE_RESPONSE if maximum == 4097 else b'')

        def close(self):
            observed.append(('close',))

    monkeypatch.setattr(probe.http.client, 'HTTPConnection', Connection)
    peer = object.__new__(probe.LocalAudioPeer)
    peer.port, peer.voice_fingerprint = 1234, 'bound-profile'
    peer.sample, peer.secret = probe.synthetic_pcm(), 'synthetic-only'
    _, headers, raw = wire(probe, 'voice_cloning')
    content_type = headers.pop('Content-Type')
    with pytest.raises(AssertionError, match='unbound profile'):
        peer.voice_post(profile(probe, fingerprint='different'), '/voices/add', raw, headers,
                        cancelled=lambda: False, content_type=content_type)
    assert not observed
    assert peer.voice_post(profile(probe), '/voices/add', raw, headers,
                           cancelled=lambda: False, content_type=content_type) == probe.CLONE_RESPONSE
    assert observed == [('open', '127.0.0.1', 1234, 3), ('request', 'POST', '/v1/voices/add'), ('close',)]


@pytest.mark.parametrize('address', [('api.elevenlabs.io', 443), ('127.0.0.1', 1235), ('::1', 1234, 0, 0)])
def test_native_audit_rejects_all_unowned_destinations(probe, address):
    peer = object.__new__(probe.LocalAudioPeer)
    peer.port, peer.connections = 1234, []
    with pytest.raises(AssertionError, match='unowned destination'):
        peer.audit('socket.connect', (None, address))
    assert peer.connections == [{'allowed': False}]


def test_native_audit_allows_only_literal_owned_peer_and_never_dns(probe):
    peer = object.__new__(probe.LocalAudioPeer)
    peer.port, peer.connections = 1234, []
    peer.audit('socket.connect', (None, ('127.0.0.1', 1234)))
    peer.audit('socket.getaddrinfo', ('127.0.0.1', 1234, 0, 0, 0))
    assert peer.connections == [{'allowed': True}]
    with pytest.raises(AssertionError, match='name resolution'):
        peer.audit('socket.getaddrinfo', ('api.elevenlabs.io', 443, 0, 0, 0))


@pytest.mark.parametrize('capability', ['transcription', 'voice_cloning'])
def test_native_driver_follows_the_actual_pinned_profile_prompt_sequence(probe, capability):
    # Execute the actual nested journey as a generator with recorded prompts.
    # This prevents waiting for an endpoint prompt that the pinned voice UI
    # intentionally never displays. It is a driver contract, not native PASS.
    module = ast.parse(Path(probe.__file__).read_text(encoding='utf-8'))
    function = next(node for node in ast.walk(module)
                    if isinstance(node, ast.FunctionDef) and node.name == 'configure_audio')
    peer = SimpleNamespace(endpoint='http://127.0.0.1:1234/v1')
    cloning = capability == 'voice_cloning'
    selected = SimpleNamespace(id='owned-fixture', fingerprint='bound-fixture',
        name=probe.CLONE_NAME if cloning else probe.ASR_NAME, capabilities=(capability,),
        endpoint=probe.OFFICIAL_VOICE_ENDPOINT if cloning else peer.endpoint,
        model='instant-voice-cloning' if cloning else probe.MODEL,
        local=not cloning, credential_ref='owned-vault' if cloning else None)

    def recorder(kind):
        def action(*args):
            yield kind, args
        return action

    namespace = dict(vars(probe), peer=peer, secret='synthetic-key',
        state={'dialog': object()}, report={'audio_cases': {}},
        store=SimpleNamespace(profiles=lambda: [selected]),
        button=recorder('button'), choice=recorder('choice'),
        text_dialog=recorder('text'), read_status=recorder('status'))
    exec(compile(ast.Module(body=[function], type_ignores=[]), '<actual-native-profile-driver>', 'exec'), namespace)
    observed = list(namespace['configure_audio'](capability))
    prompts = [args for kind, args in observed if kind == 'text']
    assert prompts == ([('Connection profile', probe.CLONE_NAME), ('API key', 'synthetic-key')]
        if cloning else [('Connection profile', probe.ASR_NAME), ('Connection profile', peer.endpoint),
                         ('Connection profile', probe.MODEL), ('API key', '')])
    choices = [args for kind, args in observed if kind == 'choice']
    assert choices[0][1] == (8 if cloning else 7)
    assert [args[0] for args in choices] == (['Provider adapter'] if cloning
                                           else ['Provider adapter', 'Network location'])
    assert namespace['state'][capability + '-profile'] is selected
