"""SAPI 4 parent contracts. The COM stand-in is NOT a real-voice qualification."""
import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import struct
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import sapi4, engines, sapi4_worker
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry


MODE = {'mode_id': 'ca141fd0-ac7f-11d1-97a3-006008273000',
        'engine_id': '11111111-2222-3333-4444-555555555555', 'name': 'Contract voice',
        'manufacturer': 'Contract only', 'product': 'No real engine', 'speaker': 'Voice',
        'style': '', 'dialect': '', 'language': 'en-US', 'lcid': 1033,
        'gender': 1, 'age': 30, 'features': 14, 'interfaces': 0, 'engine_features': 0}


def _wav(path, *, silent=False):
    with wave.open(str(path), 'wb') as output:
        output.setparams((1, 2, 24000, 1200, 'NONE', 'not compressed'))
        output.writeframes(struct.pack('<hh', 0 if silent else 2000, 0 if silent else -2000) * 600)


@pytest.fixture
def world(tmp_path, monkeypatch):
    root = tmp_path / 'voice'
    root.mkdir()
    driver = root / 'voice.dll'
    driver.write_bytes(b'contract voice provider bytes')
    (root / 'voice.dat').write_bytes(b'contract voice data')
    license_path = root / 'LICENSE.txt'
    license_path.write_text('Contract fixture, no real voice license granted.\n', encoding='utf-8')
    system = tmp_path / 'os'
    system.mkdir()
    host = system / 'powershell.exe'
    host.write_bytes(b'contract-only x86 host stand-in')
    runtime = system / 'speech.dll'
    runtime.write_bytes(b'contract-only speech runtime')
    library = tmp_path / 'library'
    library.mkdir()
    destination_parent = tmp_path / 'reviews'
    destination_parent.mkdir()
    mode = deepcopy(MODE)
    calls = []
    def record(path):
        return sapi4._file_record(path, cancelled=lambda: False)
    def records():
        return [record(host), record(runtime), record(driver)]
    def registrations():
        return [{'clsid': identity, **record(runtime)} for identity in sapi4.REGISTRATIONS]
    def call(request, staging, *, cancelled, timeout=300):
        engines._cancelled(cancelled)
        calls.append(deepcopy(request))
        if request['operation'] == 'voices':
            return [deepcopy(mode)]
        assert request['operation'] in {'probe', 'render'}
        assert Path(request['output']).parent == Path(staging)
        assert request['mode'] == mode
        if request['operation'] == 'render':
            assert request['runtime'] == records()
            assert request['registrations'] == registrations()
        _wav(request['output'])
        return {'complete': True, 'mode': deepcopy(mode),
                'controls': {'rate': 150, 'pitch': 100, 'volume': 0xffffffff}
                    if request['operation'] == 'probe' else deepcopy(request['controls']),
                'runtime': records(), 'registrations': registrations()}
    monkeypatch.setattr(sapi4, 'host32', lambda: host)
    monkeypatch.setattr(sapi4, '_current_registrations', lambda *, cancelled: registrations())
    monkeypatch.setattr(sapi4, '_call', call)
    def prepare(*, name='accepted', license_document=True, cancelled=lambda: False):
        return sapi4.prepare_profile(root, license_path if license_document else None,
            deepcopy(mode), 'An explicitly authorized contract test.', destination_parent / name,
            accepted=True, license_sha256=record(license_path)['sha256'] if license_document else None,
            cancelled=cancelled)
    return SimpleNamespace(root=root, host=host, runtime=runtime, driver=driver, license=license_path,
        library=library, parent=destination_parent, mode=mode, calls=calls, prepare=prepare,
        record=record, records=records, registrations=registrations, call=call)


def _rewrite_profile(path, mutate):
    manifest = json.loads(path.read_text('utf-8'))
    receipt_path = path.parent / 'verification.json'
    receipt = json.loads(receipt_path.read_text('utf-8'))
    mutate(receipt)
    raw = sapi4._json(receipt)
    receipt_path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    manifest['revision'] = digest
    manifest['files']['verification.json'] = digest
    path.write_bytes(sapi4._json(manifest))


def test_unconfigured_startup_never_loads_sapi4_or_auto_selects_a_voice(world, monkeypatch):
    monkeypatch.setattr(sapi4, 'discover', lambda **_: pytest.fail('Implicit COM discovery.'))
    registry = configured_voice_registry(world.library)
    assert not any(engine.id == 'sapi4' for engine in registry.engines.values())
    notice = next(item for item in registry.notices if item['engine'] == 'sapi4')
    assert notice['available'] is False and 'explicitly verified' in notice['reason']
    assert not world.calls
    with pytest.raises(engines.EngineUnavailable, match='No substitute'):
        registry.synthesize('Text', world.library.parent / 'no.wav', voice='sapi4:' + MODE['mode_id'])


def test_discovery_requires_explicit_permission_and_does_not_register(world):
    with pytest.raises(ValueError, match='permission'):
        sapi4.discover()
    assert not world.calls
    assert sapi4.discover(consent=True) == (world.mode,)
    assert [row['operation'] for row in world.calls] == ['voices']
    assert EngineProfileStore(world.library).snapshot().profiles == ()


def test_real_pcm_producer_contract_requires_probe_then_fresh_admitted_render(world):
    path = world.prepare()
    assert [row['operation'] for row in world.calls] == ['probe', 'render']
    assert world.calls[0]['output'] != world.calls[1]['output']
    assert world.calls[0]['runtime'] is None
    assert world.calls[1]['runtime'] == world.records()
    manifest = LocalModelManifest.load(path, engine='sapi4')
    receipt = sapi4.review_profile(manifest)
    assert receipt['probe']['frames'] == 1200
    assert receipt['probe']['sample_width'] == 2
    assert receipt['probe']['discovery_wav_sha256'] == receipt['probe']['wav_sha256']
    assert receipt['mode']['mode_id'] != receipt['mode']['engine_id']
    assert sorted(item.name for item in path.parent.iterdir()) == ['local-model.json', 'verification.json']


def test_installed_owner_acknowledgement_does_not_require_a_separate_license_file(world):
    path = world.prepare(license_document=False)
    receipt = sapi4.review_profile(LocalModelManifest.load(path))
    assert receipt['license'] is None and receipt['direct_use_accepted'] is True
    assert len(world.calls) == 2


def test_changed_license_after_owner_review_refuses_before_worker(world):
    reviewed = world.record(world.license)['sha256']
    world.license.write_text('Changed terms, not the reviewed document.', encoding='utf-8')
    with pytest.raises(ModelManifestError, match='license changed'):
        sapi4.prepare_profile(world.root, world.license, world.mode, 'Test', world.parent / 'no',
                              accepted=True, license_sha256=reviewed)
    assert not world.calls and not (world.parent / 'no').exists()


@pytest.mark.parametrize('failure', ['exception', 'cancel', 'empty', 'silence', 'wrong_mode', 'unknown_module',
                                     'wrong_controls', 'wrong_registration'])
def test_failed_admitted_render_never_publishes_a_profile(world, monkeypatch, failure):
    def fail(request, staging, *, cancelled, timeout=300):
        result = world.call(request, staging, cancelled=cancelled, timeout=timeout)
        if request['operation'] != 'render':
            return result
        if failure == 'exception':
            raise engines.EngineUnavailable('The second process failed.')
        if failure == 'cancel':
            raise InterruptedError('The second process stopped.')
        if failure == 'empty':
            Path(request['output']).write_bytes(b'')
        elif failure == 'silence':
            _wav(request['output'], silent=True)
        elif failure == 'wrong_mode':
            result['mode']['mode_id'] = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
        elif failure == 'unknown_module':
            extra = world.parent.parent / 'unknown.dll'
            extra.write_bytes(b'unknown')
            result['runtime'].append(world.record(extra))
        elif failure == 'wrong_controls':
            result['controls']['rate'] += 1
        elif failure == 'wrong_registration':
            result['registrations'][0]['sha256'] = 'a' * 64
        return result
    monkeypatch.setattr(sapi4, '_call', fail)
    with pytest.raises((OSError, ValueError, RuntimeError, EOFError)):
        world.prepare(name='failed')
    assert not (world.parent / 'failed').exists()
    assert list(world.parent.iterdir()) == []


def test_cancel_before_discovery_and_proof_never_starts_worker(world):
    with pytest.raises(InterruptedError):
        sapi4.discover(consent=True, cancelled=lambda: True)
    with pytest.raises(InterruptedError):
        world.prepare(cancelled=lambda: True)
    assert not world.calls and not list(world.parent.iterdir())


@pytest.mark.parametrize('mutation', ['missing_runtime_registration', 'missing_voice_module',
                                      'false_acceptance', 'old_worker', 'wrong_architecture', 'zero_pcm'])
def test_self_consistent_but_inadmissible_receipt_never_reaches_worker(world, mutation):
    path = world.prepare()
    world.calls.clear()
    def change(row):
        if mutation == 'missing_runtime_registration':
            row['runtime'] = [item for item in row['runtime'] if item['path'] != str(world.runtime)]
        elif mutation == 'missing_voice_module':
            row['runtime'] = [item for item in row['runtime'] if item['path'] != str(world.driver)]
        elif mutation == 'false_acceptance':
            row['direct_use_accepted'] = False
        elif mutation == 'old_worker':
            row['worker_sha256'] = '0' * 64
        elif mutation == 'wrong_architecture':
            row['architecture'] = 64
        elif mutation == 'zero_pcm':
            row['probe']['frames'] = 0
    _rewrite_profile(path, change)
    with pytest.raises(ModelManifestError):
        sapi4.SAPI4Engine(path).synthesize('Text', world.parent / 'no.wav',
            voice='sapi4:' + MODE['mode_id'], language='en-US')
    assert not world.calls and not (world.parent / 'no.wav').exists()


@pytest.mark.parametrize('asset', ['driver', 'runtime', 'host', 'license'])
def test_cache_identity_refuses_changed_reviewed_bytes(world, asset):
    path = world.prepare()
    adapter = sapi4.SAPI4Engine(path)
    first = adapter.cache_identity('sapi4:' + MODE['mode_id'])
    target = getattr(world, asset)
    original = target.read_bytes()
    target.write_bytes(bytes([original[0] ^ 1]) + original[1:])
    world.calls.clear()
    with pytest.raises(ModelManifestError):
        adapter.cache_identity('sapi4:' + MODE['mode_id'])
    assert first['verification_sha256'] and not world.calls


def test_cache_identity_refuses_com_redirect_without_executing_it(world, monkeypatch):
    path = world.prepare()
    changed = world.parent.parent / 'redirect.dll'
    changed.write_bytes(b'not approved')
    records = world.registrations()
    records[0] = {'clsid': records[0]['clsid'], **world.record(changed)}
    monkeypatch.setattr(sapi4, '_current_registrations', lambda **_: records)
    world.calls.clear()
    with pytest.raises(ModelManifestError, match='registration changed'):
        sapi4.SAPI4Engine(path).cache_identity('sapi4:' + MODE['mode_id'])
    assert not world.calls


@pytest.mark.parametrize('changed', ['unlisted_file', 'missing_file'])
def test_voice_directory_inventory_is_exact_on_each_admission(world, changed):
    path = world.prepare()
    if changed == 'unlisted_file':
        (world.root / 'new.dat').write_bytes(b'new')
    else:
        (world.root / 'voice.dat').unlink()
    world.calls.clear()
    expected = FileNotFoundError if changed == 'missing_file' else ModelManifestError
    with pytest.raises(expected):
        sapi4.SAPI4Engine(path).voices()
    assert not world.calls


def test_library_profile_uses_exact_mode_id_and_interface_language_does_not_reselect(world):
    path = world.prepare()
    store = EngineProfileStore(world.library)
    profile = store.register(path, name='Owner voice')
    registry = configured_voice_registry(world.library)
    adapter = registry.engines['local-' + profile.id]
    voice = adapter.voices()[0]
    first = adapter.cache_identity(voice.id)
    assert voice.id == 'local-' + profile.id + ':' + MODE['mode_id']
    assert voice.languages == ('en-US',) and voice.name.endswith('Contract voice')
    # Presentation names do not enter selection; the registered ModeID remains exact.
    row = store.snapshot().profile(profile.id)
    assert row.engine == 'sapi4'
    assert adapter.cache_identity(voice.id) == first
    with pytest.raises((ValueError, engines.EngineUnavailable)):
        adapter.synthesize('Test', world.parent / 'wrong.wav', voice='local-' + profile.id + ':' + MODE['engine_id'])
    assert not (world.parent / 'wrong.wav').exists()


def test_portable_or_copied_registry_cannot_activate_on_another_library_root(world):
    path = world.prepare()
    store = EngineProfileStore(world.library)
    store.register(path)
    another = world.library.parent / 'restored'
    (another / 'state/audio').mkdir(parents=True)
    shutil.copyfile(store.path, another / 'state/audio/engines.json')
    world.calls.clear()
    registry = configured_voice_registry(another)
    assert not any(getattr(row, 'engine', None) == 'sapi4' for row in registry.engines.values())
    assert not world.calls
    assert any(item['engine'] == 'local-profiles' and item['available'] is False for item in registry.notices)


@pytest.mark.parametrize('kwargs', [{'language': 'uk'}, {'language': 'en-GB'},
    {'voice': 'sapi4:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'}, {'rate': 11}, {'pitch': 13}, {'volume': float('nan')}])
def test_unknown_mode_language_or_out_of_range_control_never_dispatches(world, kwargs):
    path = world.prepare()
    world.calls.clear()
    values = {'voice': 'sapi4:' + MODE['mode_id'], 'language': 'en-US', **kwargs}
    with pytest.raises((ValueError, engines.EngineUnavailable)):
        sapi4.SAPI4Engine(path).synthesize('Literal text', world.parent / 'refused.wav', **values)
    assert not world.calls and not (world.parent / 'refused.wav').exists()


@pytest.mark.parametrize('name,value', [('rate', 1), ('pitch', 1), ('volume', .5)])
def test_unadvertised_native_control_is_not_silently_emulated(world, monkeypatch, name, value):
    world.mode['features'] = 0
    original = world.call
    def no_controls(request, staging, **kwargs):
        result = original(request, staging, **kwargs)
        result['controls'] = {}
        return result
    monkeypatch.setattr(sapi4, '_call', no_controls)
    path = world.prepare()
    world.calls.clear()
    with pytest.raises(engines.EngineUnavailable, match='does not support'):
        sapi4.SAPI4Engine(path).synthesize('Text', world.parent / 'no.wav',
            voice='sapi4:' + MODE['mode_id'], language='en', **{name: value})
    assert not world.calls and not (world.parent / 'no.wav').exists()


def test_literal_text_and_explicit_controls_reach_only_the_exact_registered_worker(world):
    path = world.prepare()
    world.calls.clear()
    text = r'\rst\ <speak>literal</speak> $(not a command)' + '\nUnicode: Привіт.'
    target = world.parent / 'speech.wav'
    sapi4.SAPI4Engine(path).synthesize(text, target, voice='sapi4:' + MODE['mode_id'],
                                     language='en', rate=10, pitch=12, volume=.5)
    assert len(world.calls) == 1
    request = world.calls[0]
    assert request['operation'] == 'render' and request['text'] == text
    assert request['mode'] == world.mode
    assert request['controls'] == {'rate': 300, 'pitch': 200, 'volume': 0x80008000}
    assert Path(request['output']) != target
    assert engines._wave_info(target)['frames'] == 1200


@pytest.mark.parametrize('point', ['worker', 'after_worker', 'lease_exit'])
def test_stop_preserves_existing_files_and_never_publishes_partial_pcm(world, monkeypatch, point):
    path = world.prepare()
    stopped = [False]
    original = world.call
    def cancel(request, staging, **kwargs):
        value = original(request, staging, **kwargs)
        if point == 'worker':
            raise InterruptedError('Worker stopped.')
        if point == 'after_worker':
            stopped[0] = True
        return value
    monkeypatch.setattr(sapi4, '_call', cancel)
    if point == 'lease_exit':
        original_folder = sapi4._folder
        count = [0]
        def folder(*args, **kwargs):
            value = original_folder(*args, **kwargs)
            count[0] += 1
            if count[0] == 2:
                stopped[0] = True
            return value
        monkeypatch.setattr(sapi4, '_folder', folder)
    target = world.parent / 'stopped.wav'
    sentinel = world.parent / 'keep.txt'
    sentinel.write_bytes(b'untouched')
    with pytest.raises(InterruptedError):
        sapi4.SAPI4Engine(path).synthesize('Text', target, voice='sapi4:' + MODE['mode_id'],
                                         language='en', cancelled=lambda: stopped[0])
    assert not target.exists() and sentinel.read_bytes() == b'untouched'
    assert not list(world.parent.glob('.sapi4-*'))


def test_publication_refuses_existing_destination_without_dispatch(world):
    path = world.prepare()
    target = world.parent / 'existing.wav'
    target.write_bytes(b'owned by somebody else')
    world.calls.clear()
    with pytest.raises(FileExistsError):
        sapi4.SAPI4Engine(path).synthesize('Text', target, voice='sapi4:' + MODE['mode_id'])
    assert target.read_bytes() == b'owned by somebody else' and not world.calls


def test_changed_publication_parent_preserves_replacement_and_creates_no_profile(world, monkeypatch):
    original = sapi4._cancelled
    displaced = world.parent.with_name('original-reviews')
    changed = [False]
    def after_proof(cancelled):
        original(cancelled)
        if (len(world.calls) == 2 and not changed[0]
                and not list(world.parent.glob('.sapi4-*'))):
            changed[0] = True
            world.parent.rename(displaced)
            world.parent.mkdir()
            (world.parent / 'foreign.txt').write_bytes(b'foreign owner')
    monkeypatch.setattr(sapi4, '_cancelled', after_proof)
    with pytest.raises(ModelManifestError, match='publication parent changed'):
        world.prepare(name='must-not-publish')
    assert changed[0] and not (world.parent / 'must-not-publish').exists()
    assert (world.parent / 'foreign.txt').read_bytes() == b'foreign owner'

def test_manifest_receipt_substitution_is_refused_before_any_worker(world, monkeypatch):
    path = world.prepare()
    manifest = LocalModelManifest.load(path)
    original_verify = LocalModelManifest.verify
    def change_after_verification(self, **kwargs):
        result = original_verify(self, **kwargs)
        if self.path == path:
            receipt = path.parent / 'verification.json'
            raw = receipt.read_bytes()
            receipt.write_bytes(raw.replace(b'Contract voice', b'Changed! voice'))
        return result
    monkeypatch.setattr(LocalModelManifest, 'verify', change_after_verification)
    world.calls.clear()
    with pytest.raises(ModelManifestError, match='receipt changed'):
        sapi4.review_profile(manifest)
    assert not world.calls


def test_profile_directory_limit_is_applied_before_unbounded_traversal(world):
    for index in range(2 * sapi4.MAX_FILES + 1):
        (world.root / ('folder-' + str(index))).mkdir()
    with pytest.raises(ModelManifestError, match='budget|many'):
        world.prepare()
    assert not world.calls


def test_fixed_command_contains_no_speech_or_json_and_binds_worker_source(tmp_path):
    source = tmp_path / "source 'quoted'.cs"
    command = sapi4_worker.command(tmp_path / 'host.exe', source)
    assert command[1:5] == ['-NoLogo', '-NoProfile', '-NonInteractive', '-Sta']
    script = base64.b64decode(command[-1]).decode('utf-16-le')
    assert sapi4_worker.SOURCE_SHA256 in script
    assert str(source).replace("'", "''") in script
    assert 'Invoke-Expression' not in script and 'ReadToEnd' in script
    assert len(command[-1]) < 32700


@pytest.mark.parametrize('field,value', [('architecture', True), ('architecture', 64),
    ('operation', 'probe'), ('protocol', 'sapi5')])
def test_parent_rejects_wrong_native_response_identity(tmp_path, monkeypatch, field, value):
    stage = tmp_path / 'stage'
    stage.mkdir()
    host = tmp_path / 'host.exe'
    host.write_bytes(b'host')
    monkeypatch.setattr(sapi4, 'host32', lambda: host)
    response = {'protocol': sapi4.PROTOCOL, 'architecture': 32, 'operation': 'voices', 'result': []}
    response[field] = value
    monkeypatch.setattr(sapi4, '_run', lambda *a, **k: json.dumps(response).encode())
    with pytest.raises(engines.EngineUnavailable, match='identity|binding'):
        sapi4._call({'operation': 'voices'}, stage, cancelled=lambda: False)


def test_only_fixed_first_party_diagnostic_is_exposed(tmp_path, monkeypatch):
    host = tmp_path / 'host.exe'
    host.write_bytes(b'host')
    monkeypatch.setattr(sapi4, 'host32', lambda: host)
    reason = 'The selected voice folder contains no loaded engine module.'
    assert reason in sapi4_worker.SAFE_REASONS
    def failed(command, **kwargs):
        (Path(kwargs['cwd']) / 'failure.json').write_text(json.dumps(
            {'protocol': sapi4.PROTOCOL, 'reason': reason, 'hresult': '80004005'}))
        raise engines.EngineUnavailable('Local engine failed with exit code 1.')
    monkeypatch.setattr(sapi4, '_run', failed)
    with pytest.raises(engines.EngineUnavailable, match='no loaded engine module'):
        sapi4._call({'operation': 'voices'}, tmp_path, cancelled=lambda: False)


def test_arbitrary_driver_message_is_never_exposed(tmp_path, monkeypatch):
    host = tmp_path / 'host.exe'
    host.write_bytes(b'host')
    monkeypatch.setattr(sapi4, 'host32', lambda: host)
    secret = 'arbitrary private source or path'
    def failed(command, **kwargs):
        (Path(kwargs['cwd']) / 'failure.json').write_text(json.dumps(
            {'protocol': sapi4.PROTOCOL, 'reason': secret, 'hresult': '80004005'}))
        raise engines.EngineUnavailable('Local engine failed with exit code 1.')
    monkeypatch.setattr(sapi4, '_run', failed)
    with pytest.raises(engines.EngineUnavailable) as error:
        sapi4._call({'operation': 'voices'}, tmp_path, cancelled=lambda: False)
    assert secret not in str(error.value)


@pytest.mark.parametrize('replacement', ['parent', 'stage', 'pcm'])
def test_synthesis_publication_retains_original_parent_stage_and_pcm(world, monkeypatch, replacement):
    path = world.prepare()
    output_parent = world.parent.parent / 'outputs'
    output_parent.mkdir()
    target = output_parent / 'no-publication.wav'
    original_folder = sapi4._folder
    folder_reads = [0]
    foreign = []
    displaced = output_parent.with_name('displaced-render')
    def after_pcm(*args, **kwargs):
        result = original_folder(*args, **kwargs)
        folder_reads[0] += 1
        if folder_reads[0] == 2:
            # The second inventory read is the admission context exit, after PCM
            # validation. Substitute ordinary directories/files, never symlinks.
            stage = next(output_parent.glob('.sapi4-*'))
            if replacement == 'parent':
                output_parent.rename(displaced)
                output_parent.mkdir()
                (output_parent / stage.name).mkdir()
                marker = output_parent / stage.name / 'speech.wav'
                marker.write_bytes(b'foreign parent payload')
            elif replacement == 'stage':
                stage.rename(output_parent / 'displaced-stage')
                stage.mkdir()
                marker = stage / 'speech.wav'
                marker.write_bytes(b'foreign stage payload')
            else:
                marker = stage / 'speech.wav'
                marker.rename(stage / 'original.wav')
                marker.write_bytes(b'foreign PCM payload')
            foreign.append((marker, marker.read_bytes()))
        return result
    monkeypatch.setattr(sapi4, '_folder', after_pcm)
    with pytest.raises((ValueError, RuntimeError)):
        sapi4.SAPI4Engine(path).synthesize('Text', target,
            voice='sapi4:' + MODE['mode_id'], language='en')
    assert folder_reads[0] == 2 and len(foreign) == 1
    assert not target.exists() and path.is_file()
    # Neither a replaced directory nor a substituted PCM becomes cleanup-owned.
    assert foreign[0][0].read_bytes() == foreign[0][1]


@pytest.mark.parametrize('bad', [b'1e9999', b'-1e9999', b'NaN', b'Infinity',
    b'-Infinity', b'{"x":1,"x":2}', b'"\xff"'])
def test_sapi4_parent_rejects_malformed_response(tmp_path, monkeypatch, bad):
    host = tmp_path / 'host.exe'
    host.write_bytes(b'host')
    monkeypatch.setattr(sapi4, 'host32', lambda: host)
    prefix = json.dumps(dict(protocol=sapi4.PROTOCOL, architecture=32,
                             operation='voices')).encode()[:-1] + b',"result":'
    monkeypatch.setattr(sapi4, '_run', lambda *a, **k: prefix + bad + b'}')
    with pytest.raises(engines.EngineUnavailable, match='invalid response'):
        sapi4._call({'operation': 'voices'}, tmp_path, cancelled=lambda: False)


@pytest.mark.parametrize('value', [[], ['Київ', 'Voice 🎵'], [1, 0.125, -0.5]])
@pytest.mark.parametrize('bom', [b'', b'\xef\xbb\xbf'])
def test_sapi4_parent_preserves_valid_response(tmp_path, monkeypatch, value, bom):
    host = tmp_path / 'host.exe'
    host.write_bytes(b'host')
    monkeypatch.setattr(sapi4, 'host32', lambda: host)
    response = dict(protocol=sapi4.PROTOCOL, architecture=32, operation='voices', result=value)
    monkeypatch.setattr(sapi4, '_run', lambda *a, **k: bom + json.dumps(
        response, ensure_ascii=False).encode('utf-8'))
    assert sapi4._call({'operation': 'voices'}, tmp_path, cancelled=lambda: False) == value


@pytest.mark.parametrize('value', ['\ud800', '\udfff', 'voice\udc00'])
def test_sapi4_rejects_invalid_unicode_metadata(value):
    with pytest.raises(sapi4.ModelManifestError, match='Invalid SAPI 4 review text'):
        sapi4._plain(value, 261)


@pytest.mark.parametrize('value', ['Українська', 'English', 'Голос 🎵', 'e\u0301'])
def test_sapi4_preserves_valid_unicode_metadata(value):
    assert sapi4._plain(value, 261) == value


def test_sapi4_parent_normalizes_parser_recursion_failure(tmp_path, monkeypatch):
    host = tmp_path / 'host.exe'
    host.write_bytes(b'host')
    monkeypatch.setattr(sapi4, 'host32', lambda: host)
    monkeypatch.setattr(sapi4, '_run', lambda *a, **k: b'[]')

    def too_deep(*args, **kwargs):
        raise RecursionError('synthetic parser depth failure')

    monkeypatch.setattr(sapi4.json, 'loads', too_deep)
    with pytest.raises(engines.EngineUnavailable, match='invalid response'):
        sapi4._call({'operation': 'voices'}, tmp_path, cancelled=lambda: False)
