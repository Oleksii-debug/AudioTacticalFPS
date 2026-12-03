"""Synthetic installed-helper contracts; no private voice data or neural models.

The subprocess uses the test interpreter. The hashed installation's interpreter
file is deliberately a marker: tests redirect only that executable selection.
All discovery, JSON parsing, package filtering and worker I/O then execute in
real isolated processes against original synthetic helper implementations.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
import wave

import pytest

from carr_library.audio import engines
from carr_library.audio.dordiai_discovery import (DISCOVERY_PROTOCOL, MAX_RESPONSE_BYTES,
    NATIVE_PROFILE_PROTOCOL, parse_discovery, parse_native_profile)
from carr_library.audio.engines import DordiaiVoicesEngine, EngineUnavailable
from carr_library.audio.model_manifest import ModelManifestError


POLICY = '''
def filter_voice_catalog(voices):
    return {identity: label for identity, label in voices.items() if identity != 'blocked-demo'}
'''

LANGUAGES = '''
import json
def canonical_code(code):
    return code.lower().replace('_', '-').split('-')[0]
def data(models):
    return json.loads((models / 'availability.json').read_text(encoding='utf-8'))
def installed_languages(models):
    return {code: code for code in data(models)['installed']}
def compatible_voice_ids(models, language, allowed_voice_ids):
    return tuple(identity for identity in data(models)['builtin'].get(language, [])
                 if identity in allowed_voice_ids)
'''

PACKAGES = '''
import json
def discover_voices(references, engine_id=None):
    assert engine_id == 'holos'
    return json.loads((references / 'packages.json').read_text(encoding='utf-8'))
def asset_path(references, profile, role, *, required=False):
    assert role == 'pocket_russian_prompt' and required is True
    documents = discover_voices(references, engine_id='holos')
    if profile not in documents:
        return None
    relative = documents[profile].get('native_path')
    if relative is None:
        raise ValueError('The selected managed profile lacks its required prompt.')
    return references / relative
'''

WORKER = '''
import base64,json,sys
request=json.loads(sys.stdin.readline())
assert request['mode']=='reference' and request['profile']=='fixture-alpha'
assert request['language']=='uk' and request['text']=='Original synthetic sentence.'
print(json.dumps({'chunk':base64.b64encode(b'\\x01\\x00'*48).decode(),
                  'engine':'baseline','profile':request['profile']}),flush=True)
assert json.loads(sys.stdin.readline())=={'mode':'next'}
print(json.dumps({'finished':True}),flush=True)
'''


def write_manifest(root, runtime, **settings):
    path = root / 'installation.json'
    files = {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
             for p in root.rglob('*') if p.is_file() and p != path}
    prefix = runtime.relative_to(root).as_posix()
    path.write_text(json.dumps({
        'schema_version': 1, 'engine': 'dordiai-voices', 'model_id': 'synthetic-runtime',
        'revision': 'a' * 40, 'license': 'synthetic-test-only', 'license_accepted': True,
        'files': files, 'settings': {
            'protocol': 'nvda-worker-jsonl-pcm24k-v1',
            'python': f'{prefix}/python/python.exe', 'worker': f'{prefix}/nvda_worker.py',
            'catalog': f'{prefix}/models/voices/catalog.json', **settings}}), encoding='utf-8')
    return path


@pytest.fixture
def installed(tmp_path, monkeypatch):
    root = tmp_path / 'Installed synthetic voices'
    runtime = root / 'runtime Україна'
    refs = runtime / 'models/voices'
    refs.mkdir(parents=True)
    (runtime / 'models/Holos').mkdir()
    (runtime / 'python').mkdir()
    interpreter = runtime / 'python/python.exe'
    interpreter.write_bytes(b'Synthetic marker; the fixture explicitly selects the test interpreter.')
    for name, source in (('voice_policy.py', POLICY), ('language_catalog.py', LANGUAGES),
                         ('voice_assets.py', PACKAGES), ('nvda_worker.py', WORKER)):
        (runtime / name).write_text(source, encoding='utf-8')
    (refs / 'catalog.json').write_text(json.dumps({
        'fixture-alpha': 'Synthetic Alpha', 'fixture-beta': 'Synthetic Beta',
        'fixture-uninstalled': 'Unavailable target', 'blocked-demo': 'Excluded synthetic entry'}), encoding='utf-8')
    (refs / 'packages.json').write_text('{}', encoding='utf-8')
    (runtime / 'models/availability.json').write_text(json.dumps({
        'installed': ['uk', 'sk'],
        'builtin': {'uk': ['fixture-alpha', 'blocked-demo'], 'sk': ['fixture-beta']}}), encoding='utf-8')
    original = engines._binary

    def test_interpreter(path):
        if Path(path) == interpreter:
            return Path(sys.executable).resolve()
        return original(path)

    monkeypatch.setattr(engines, '_binary', test_interpreter)
    return root, runtime


def engine(installed, **kwargs):
    root, runtime = installed
    return DordiaiVoicesEngine(write_manifest(root, runtime), **kwargs)


def package(identity, *, languages=('uk', 'sk'), roles=('holos_profile', 'target_embedding')):
    return {'id': identity, 'name': 'Synthetic installed package',
            'engine': {'id': 'holos', 'compatibility_version': 1},
            'languages': list(languages),
            'files': {f'synthetic-{number}.bin': {'role': role}
                      for number, role in enumerate(roles)}}


def test_constructor_and_real_discovery_accept_actual_flat_catalog_shape(installed):
    provider = engine(installed)
    rows = provider.voices()
    assert [(row.id, row.name, row.languages) for row in rows] == [
        ('dordiai-voices:fixture-alpha', 'Synthetic Alpha', ('uk',)),
        ('dordiai-voices:fixture-beta', 'Synthetic Beta', ('sk',))]
    assert provider._languages == ('uk', 'sk')
    assert provider.cache_identity(rows[0].id)['discovery'] == DISCOVERY_PROTOCOL
    assert not list(installed[0].rglob('*.pyc'))


def test_constructor_discovery_and_existing_pcm_transport_work_together(installed, tmp_path):
    provider = engine(installed)
    voice = provider.voices()[0]
    output = provider.synthesize('Original synthetic sentence.', tmp_path / 'actual-protocol.wav',
                                voice=voice.id, language='uk')
    with wave.open(str(output), 'rb') as data:
        assert data.getframerate() == 24000 and data.getnframes() == 48
        assert data.readframes(48) == b'\x01\x00' * 48


def renderer_worker(installed, metadata, *, language='en', mutate=False):
    """An actual child speaks the supplied runtime's metadata-bearing protocol."""
    _, runtime = installed
    (runtime / 'models/availability.json').write_text(json.dumps({
        'installed': [language], 'builtin': {language: ['fixture-alpha']}}), encoding='utf-8')
    source = '''import base64,json,sys
from pathlib import Path
request=json.loads(sys.stdin.readline())
assert request['mode']=='reference' and request['profile']=='fixture-alpha'
'''
    if mutate:
        source += "(Path(__file__).parent/'models/availability.json').write_text('{}',encoding='utf-8')\n"
    source += ("reply=" + repr(metadata) + "\n"
               "reply['chunk']=base64.b64encode(b'\\x01\\x00'*48).decode()\n"
               "print(json.dumps(reply),flush=True)\n"
               "assert json.loads(sys.stdin.readline())=={'mode':'next'}\n"
               "print(json.dumps({'finished':True}),flush=True)\n")
    (runtime / 'nvda_worker.py').write_text(source, encoding='utf-8')
    return engine(installed)


@pytest.mark.parametrize('metadata', [
    {'engine': 'baseline', 'profile': 'fixture-alpha'},
    {'engine': 'profile', 'profile': 'some-other-profile'},
    {'engine': 'profile'},
    {'profile': 'fixture-alpha'},
    {'engine': False, 'profile': 'fixture-alpha'},
    {'engine': 'native-locale:en', 'profile': 'fixture-alpha', 'speaker': 'fixture-alpha'},
])
def test_selected_native_voice_never_publishes_fallback_or_unbound_pcm(installed, tmp_path, metadata):
    provider = renderer_worker(installed, metadata)
    target = tmp_path / 'selected-voice.wav'
    with pytest.raises(EngineUnavailable, match='renderer|profile'):
        provider.synthesize('Original synthetic sentence.', target,
                            voice='dordiai-voices:fixture-alpha', language='en')
    assert not target.exists()
    assert not list(tmp_path.glob('.speech-*'))


@pytest.mark.parametrize(('language', 'metadata'), [
    ('uk', {'engine': 'baseline', 'profile': 'fixture-alpha'}),
    ('en', {'engine': 'profile', 'profile': 'fixture-alpha'}),
    ('sk', {'engine': 'native-locale:sk', 'profile': 'fixture-alpha', 'speaker': 'fixture-alpha'}),
    ('sk', {'engine': 'classmate-locale:sk', 'profile': 'fixture-alpha', 'speaker': 'fixture-alpha'}),
    ('ja', {'engine': 'wide:ja', 'profile': 'fixture-alpha', 'speaker': 'fixture-alpha'}),
])
def test_selected_renderer_and_voice_publish_measured_pcm(installed, tmp_path, language, metadata):
    provider = renderer_worker(installed, metadata, language=language)
    target = provider.synthesize('Original synthetic sentence.', tmp_path / 'selected-voice.wav',
                                voice='dordiai-voices:fixture-alpha', language=language)
    with wave.open(str(target), 'rb') as audio:
        assert (audio.getframerate(), audio.getnframes(), audio.getnchannels()) == (24000, 48, 1)
        assert audio.readframes(48) == b'\x01\x00' * 48


@pytest.mark.parametrize('metadata', [
    {'engine': 'native-locale:sk', 'profile': 'fixture-alpha'},
    {'engine': 'native-locale:pl', 'profile': 'fixture-alpha', 'speaker': 'fixture-alpha'},
    {'engine': 'native-locale:sk', 'profile': 'fixture-alpha', 'speaker': 'another-speaker'},
])
def test_locale_renderer_cannot_substitute_language_or_speaker(installed, tmp_path, metadata):
    provider = renderer_worker(installed, metadata, language='sk')
    target = tmp_path / 'wrong-locale.wav'
    with pytest.raises(EngineUnavailable, match='renderer|profile|speaker'):
        provider.synthesize('Original synthetic sentence.', target,
                            voice='dordiai-voices:fixture-alpha', language='sk')
    assert not target.exists()


def test_runtime_changed_by_worker_cannot_publish_audio(installed, tmp_path):
    provider = renderer_worker(installed, {'engine': 'profile', 'profile': 'fixture-alpha'}, mutate=True)
    target = tmp_path / 'changed-runtime.wav'
    with pytest.raises(ModelManifestError, match='Checksum mismatch'):
        provider.synthesize('Original synthetic sentence.', target,
                            voice='dordiai-voices:fixture-alpha', language='en')
    assert not target.exists()


def test_missing_resources_do_not_advertise_catalog_targets(installed):
    _, runtime = installed
    (runtime / 'models/availability.json').write_text('{"installed":[],"builtin":{}}', encoding='utf-8')
    provider = engine(installed)
    with pytest.raises(EngineUnavailable, match='No installed.*compatible language resources'):
        provider.voices()
    assert provider._profiles == {}


def test_managed_package_overlays_and_required_roles_are_respected(installed):
    _, runtime = installed
    documents = {
        'fixture-package': package('fixture-package', languages=('uk', 'sk', 'en')),
        # Overrides the built-in uk profile, but lacks sk's target embedding.
        'fixture-alpha': package('fixture-alpha', languages=('sk',), roles=('holos_profile',)),
        'blocked-demo': package('blocked-demo'),
    }
    (runtime / 'models/voices/packages.json').write_text(json.dumps(documents), encoding='utf-8')
    rows = engine(installed).voices()
    assert {row.id: row.languages for row in rows} == {
        'dordiai-voices:fixture-beta': ('sk',), 'dordiai-voices:fixture-package': ('uk', 'sk')}


def test_unsupported_voice_language_fails_before_render(installed, tmp_path, monkeypatch):
    provider = engine(installed)
    provider.voices()
    monkeypatch.setattr(provider, '_stream', lambda *a, **k: pytest.fail('Unsupported language cannot render.'))
    with pytest.raises(EngineUnavailable, match='profile has no compatible'):
        provider.synthesize('Synthetic text', tmp_path / 'absent.wav',
                            voice='dordiai-voices:fixture-alpha', language='sk')
    assert not (tmp_path / 'absent.wav').exists()


def test_wrong_model_catalog_path_is_rejected_before_any_process(installed, monkeypatch):
    root, runtime = installed
    elsewhere = root / 'other-models'
    elsewhere.mkdir()
    (elsewhere / 'catalog.json').write_text('{}', encoding='utf-8')
    path = write_manifest(root, runtime, catalog='other-models/catalog.json')
    monkeypatch.setattr(engines, '_run', lambda *a, **k: pytest.fail('Invalid layout cannot start a process.'))
    with pytest.raises(ModelManifestError, match='worker model directory'):
        DordiaiVoicesEngine(path)


def test_missing_required_installed_helper_fails_before_discovery(installed):
    root, runtime = installed
    (runtime / 'voice_policy.py').unlink()
    with pytest.raises(ModelManifestError, match='not in the verified manifest'):
        DordiaiVoicesEngine(write_manifest(root, runtime))


@pytest.mark.parametrize('payload', [
    b'not-json', b'[]', b'{"protocol":"other","voices":[]}',
    b'{"protocol":"carr.dordiai-installed-voices.v1","voices":[],"voices":[]}',
    json.dumps({'protocol': DISCOVERY_PROTOCOL, 'voices': [
        {'id': '../escape', 'name': 'Synthetic', 'languages': ['uk']}]}).encode(),
    json.dumps({'protocol': DISCOVERY_PROTOCOL, 'voices': [
        {'id': 'demo', 'name': 'Synthetic', 'languages': ['https://remote.invalid']}]}).encode(),
    json.dumps({'protocol': DISCOVERY_PROTOCOL, 'voices': [
        {'id': 'demo', 'name': 'Synthetic', 'languages': []}]}).encode(),
    b'x' * (MAX_RESPONSE_BYTES + 1),
], ids=[
    'non-json', 'array-root', 'wrong-protocol', 'duplicate-voices',
    'invalid-voice-id', 'invalid-language', 'empty-languages', 'oversized-response',
])
def test_malformed_discovery_response_never_publishes_voices(installed, monkeypatch, payload):
    provider = engine(installed)
    monkeypatch.setattr(engines, '_run', lambda *a, **k: payload)
    with pytest.raises(ModelManifestError, match='discovery response'):
        provider.voices()
    assert provider._profiles == {}


def test_discovery_cancels_a_real_hung_helper_process(installed):
    _, runtime = installed
    (runtime / 'voice_policy.py').write_text('import time\ntime.sleep(20)\n' + POLICY, encoding='utf-8')
    provider = engine(installed)
    started = time.monotonic()
    with pytest.raises(InterruptedError):
        provider.voices(cancelled=lambda: time.monotonic() - started > .15)
    assert time.monotonic() - started < 4


def test_discovery_timeout_is_bounded(installed):
    _, runtime = installed
    (runtime / 'voice_policy.py').write_text('import time\ntime.sleep(20)\n' + POLICY, encoding='utf-8')
    provider = engine(installed, timeout=.1)
    with pytest.raises(TimeoutError):
        provider.voices()


@pytest.mark.parametrize('attempt', [
    'import socket; socket.socket()',
    'import subprocess; subprocess.Popen(["unexpected-child"] )',
])
def test_discovery_does_not_allow_network_or_child_processes(installed, attempt):
    _, runtime = installed
    (runtime / 'voice_policy.py').write_text(attempt + '\n' + POLICY, encoding='utf-8')
    provider = engine(installed)
    with pytest.raises(EngineUnavailable, match='exit code'):
        provider.voices()


def test_discovery_redacts_helper_errors(installed):
    _, runtime = installed
    (runtime / 'voice_policy.py').write_text('raise RuntimeError("PRIVATE TEST LABEL")', encoding='utf-8')
    with pytest.raises(EngineUnavailable) as caught:
        engine(installed).voices()
    assert 'PRIVATE TEST LABEL' not in str(caught.value)


def test_oversized_real_process_output_is_stopped(installed):
    _, runtime = installed
    (runtime / 'voice_policy.py').write_text('print("x" * (1024 * 1024 + 4096))\n' + POLICY, encoding='utf-8')
    with pytest.raises(RuntimeError, match='byte budget'):
        engine(installed).voices()


def test_source_runtime_change_after_discovery_does_not_leave_usable_cached_voice(installed, monkeypatch):
    _, runtime = installed
    provider = engine(installed)
    original = engines._run

    def change_after_process(*args, **kwargs):
        output = original(*args, **kwargs)
        (runtime / 'models/availability.json').write_text('{}', encoding='utf-8')
        return output

    monkeypatch.setattr(engines, '_run', change_after_process)
    with pytest.raises(ModelManifestError, match='Checksum mismatch'):
        provider.voices()
    assert provider._profiles == {}


def prepare_native_selector(installed, *, managed):
    _, runtime = installed
    model = runtime / 'models/PocketTTS/ru'
    model.mkdir(parents=True)
    (model / 'pocket-ru.exe').write_bytes(b'Protocol-fixture marker; native execution has separate compiled-child tests.')
    (model / 'config.yaml').write_text('synthetic\n', encoding='utf-8')
    refs = runtime / 'models/voices'
    (refs / 'native_profiles').mkdir()
    (refs / 'native_profiles/legacy.bin').write_bytes(b'original synthetic native state')
    (runtime / 'models/availability.json').write_text(json.dumps({
        'installed': ['ru'], 'builtin': {'ru': ['fixture-alpha']}}), encoding='utf-8')
    if managed:
        relative = 'packages/fixture-package/1/prompt.safetensors'
        target = refs / relative
        target.parent.mkdir(parents=True)
        target.write_bytes(b'original synthetic managed state')
        document = package('fixture-package', languages=('ru',), roles=('pocket_russian_prompt',))
        document['native_path'] = relative
        (refs / 'packages.json').write_text(json.dumps({'fixture-package': document}), encoding='utf-8')
    return engine(installed)


def test_actual_native_selector_preserves_the_builtin_profile_directory(installed):
    provider = prepare_native_selector(installed, managed=False)
    provider.voices()
    policy = provider._native_policy('dordiai-voices:fixture-alpha', 'ru', lambda: False)
    assert set(policy) == {'executable_sha256', 'config_sha256'}


def test_actual_native_selector_pins_the_exact_managed_prompt(installed):
    provider = prepare_native_selector(installed, managed=True)
    provider.voices()
    policy = provider._native_policy('dordiai-voices:fixture-package', 'ru', lambda: False)
    expected = 'models/voices/packages/fixture-package/1/prompt.safetensors'
    assert policy['profile_asset'] == expected
    assert policy['profile_sha256'] == sha256((installed[1] / expected).read_bytes()).hexdigest()
    assert set(policy) == {'executable_sha256', 'config_sha256', 'profile_asset', 'profile_sha256'}


def test_native_selector_cannot_leave_reviewed_voice_resources(installed):
    provider = prepare_native_selector(installed, managed=True)
    root, runtime = installed
    records = json.loads((runtime / 'models/voices/packages.json').read_text(encoding='utf-8'))
    records['fixture-package']['native_path'] = '../availability.json'
    (runtime / 'models/voices/packages.json').write_text(json.dumps(records), encoding='utf-8')
    provider = engine(installed)
    provider.voices()
    with pytest.raises(EngineUnavailable):
        provider._native_policy('dordiai-voices:fixture-package', 'ru', lambda: False)


def test_changed_asset_after_native_metadata_discovery_stops_before_synthesis(installed):
    prepare_native_selector(installed, managed=True)
    root, runtime = installed
    source = (runtime / 'voice_assets.py').read_text(encoding='utf-8')
    source = source.replace('    return references / relative',
        "    result = references / relative\n    result.write_bytes(b'changed by metadata helper')\n    return result")
    (runtime / 'voice_assets.py').write_text(source, encoding='utf-8')
    provider = engine(installed)
    provider.voices()
    with pytest.raises(ModelManifestError, match='Checksum mismatch'):
        provider._native_policy('dordiai-voices:fixture-package', 'ru', lambda: False)


@pytest.mark.parametrize('asset', [
    '/models/voices/prompt', 'models/voices/../prompt', 'models/voices//prompt',
    'models/voices/./prompt', 'models/voices\\prompt', 'models/voices/C:prompt',
    'models/other/prompt', 'models/voices', '', False,
])
def test_native_selector_reply_rejects_unbounded_or_redirected_asset_paths(asset):
    raw = json.dumps({'protocol': NATIVE_PROFILE_PROTOCOL, 'profile': 'fixture-alpha', 'asset': asset}).encode()
    with pytest.raises(ValueError):
        parse_native_profile(raw)


def test_native_selector_reply_retains_selected_profile_and_no_command_data():
    for asset in (None, 'models/voices/packages/fixture-alpha/1/prompt.bin'):
        assert parse_native_profile(json.dumps({
            'protocol': NATIVE_PROFILE_PROTOCOL, 'profile': 'fixture-alpha', 'asset': asset}).encode()
        ) == ('fixture-alpha', asset)
    with pytest.raises(ValueError):
        parse_native_profile(json.dumps({'protocol': NATIVE_PROFILE_PROTOCOL,
            'profile': 'fixture-alpha', 'asset': None, 'command': 'unreviewed'}).encode())
