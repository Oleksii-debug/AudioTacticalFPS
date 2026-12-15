"""Headless OpenVoice preparation and exact registration, synthetic runtime and carrier."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import kx47_named_voice as named
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.runtime_settings import EngineProfileStore
from carr_library.ui import kx47_named_voice_dialog as dialog


def embedding(path, value=1):
    np = pytest.importorskip('numpy')
    np.savez(path, version=np.array(1, dtype=np.int32),
             speaker=np.full((1, 256, 1), value, dtype=np.float32))


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    toolkit = tmp_path / 'toolkit'
    toolkit.mkdir()
    library = tmp_path / 'library'
    library.mkdir()
    source = tmp_path / 'reference.npz'
    embedding(source)
    recording = tmp_path / 'reference.wav'
    with wave.open(str(recording), 'wb') as audio:
        audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        audio.writeframes(b'\x11\x01' * 72000)
    runtime = {'weights': {named._ENCODER: 'a'*64, named._CONVERTERS[0]: 'b'*64},
               'offline_optimized': False, 'script_sha256': 'c'*64, 'interpreter_sha256': 'd'*64}
    monkeypatch.setattr(named, 'openvoice_transfer_identity', lambda *args, **kwargs: runtime)
    monkeypatch.setattr(named, '_carrier', lambda registry, voice, language, cancelled:
                        (None, sha256((voice+language).encode()).hexdigest()))
    def enroll(root, recordings, output, **kwargs):
        assert root == toolkit and recordings == [recording]
        embedding(output)
        return {'sha256': sha256(output.read_bytes()).hexdigest()}
    monkeypatch.setattr(named, 'create_voice_profile', enroll)
    return toolkit, library, source, recording


class Modal:
    def __init__(self, result, path=None, selections=()):
        self.result, self.path, self.selections = result, path, selections
    def ShowModal(self):
        return self.result
    def GetPath(self):
        return str(self.path)
    def GetSelections(self):
        return self.selections
    def Destroy(self):
        pass


class Broker:
    limits = SimpleNamespace(memory_bytes=1024**3)
    @contextmanager
    def reserve(self, request, *, operation_id, cancelled):
        assert request.cpu_slots == 1 and operation_id.startswith('register-kx47:')
        yield SimpleNamespace(cancelled=cancelled)


def studio_for(tmp_path, library, languages):
    messages = []
    wx = SimpleNamespace(ID_OK=1, ID_YES=2, DD_DIR_MUST_EXIST=4, YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32,
        DirDialog=lambda *args, **kwargs: Modal(1, tmp_path), MessageDialog=lambda *args, **kwargs: Modal(2),
        MultiChoiceDialog=lambda *args, **kwargs: Modal(1, selections=tuple(range(len(languages)))))
    voices = tuple(SimpleNamespace(id='base:'+language, name='Carrier '+language, engine='base',
                                   available=True, languages=(language,)) for language in languages)
    registry = SimpleNamespace(voices=lambda **kwargs: voices, engines={'base': object()})
    def run(label, work, finished):
        finished(work())
    return SimpleNamespace(wx=wx, dialog=object(), cancelled=Event(), close_pending=False,
        controller=SimpleNamespace(private_root=library, _registry=lambda: registry,
                                   _resource_broker=lambda **kwargs: Broker()),
        _run=run, _message=lambda value, **kwargs: messages.append(value)), messages


def substitute(path, fault):
    data = json.loads(path.read_text(encoding='utf-8'))
    settings = data['settings']
    if fault == 'name':
        data['model_id'] = 'Unreviewed replacement'
    elif fault == 'license':
        data['license'] += ' changed'
    elif fault == 'embedding':
        embedding(path.parent / 'profile.npz', value=2)
        data['files']['profile.npz'] = sha256((path.parent / 'profile.npz').read_bytes()).hexdigest()
    elif fault == 'carrier':
        if 'carriers' in settings:
            next(iter(settings['carriers'].values()))['voice'] = 'base:other'
        else:
            settings['carrier_voice'] = 'base:other'
    elif fault == 'runtime':
        settings['runtime']['interpreter_sha256'] = 'e'*64
    if fault in ('embedding', 'carrier', 'runtime'):
        data['revision'] = named.digest({'embedding': data['files']['profile.npz'], 'settings': settings})
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + ('\n' if fault == 'whitespace' else ''),
                    encoding='utf-8')


@pytest.mark.parametrize('languages', [('uk',), ('ja', 'pl')])
@pytest.mark.parametrize('source_kind', ['npz', 'wav'])
@pytest.mark.parametrize('fault', [None, 'name', 'license', 'embedding', 'carrier', 'runtime', 'whitespace'])
@pytest.mark.parametrize('timing', ['before-publication', 'after-publication'])
def test_named_dialog_registers_exact_prepared_manifest(tmp_path, inputs, monkeypatch, languages, source_kind, fault, timing):
    toolkit, library, source, recording = inputs
    before = source.read_bytes(), recording.read_bytes()
    fields = {'name': 'Reviewed OpenVoice', 'folder': 'profile'}
    monkeypatch.setattr(dialog, 'NativeDialogs', lambda: SimpleNamespace(fields=lambda *args: fields))
    original_publish = named.publish_noreplace
    def publish(stage, destination, *, cancelled, **kwargs):
        if fault and timing == 'before-publication':
            substitute(stage / 'manifest.json', fault)
        original_publish(stage, destination, cancelled=cancelled, **kwargs)
        if fault and timing == 'after-publication':
            substitute(destination / 'manifest.json', fault)
    monkeypatch.setattr(named, 'publish_noreplace', publish)
    studio, messages = studio_for(tmp_path, library, languages)
    args = (studio, toolkit, source if source_kind == 'npz' else None)
    kwargs = {'recordings': [recording]} if source_kind == 'wav' else {}
    if fault:
        with pytest.raises(ModelManifestError):
            dialog.show_named_voice(*args, **kwargs)
        assert not EngineProfileStore(library).snapshot().profiles
        assert not messages
    else:
        dialog.show_named_voice(*args, **kwargs)
        profile, = EngineProfileStore(library).snapshot().profiles
        assert profile.manifest_sha256 == sha256(Path(profile.manifest_path).read_bytes()).hexdigest()
        assert profile.name == fields['name'] and len(messages) == 1
    assert (source.read_bytes(), recording.read_bytes()) == before
    assert not list(tmp_path.glob('.kx47-named-voice-*'))


@pytest.mark.parametrize('receipt', [False, True])
@pytest.mark.parametrize('languages', [('uk',), ('ja', 'pl')])
@pytest.mark.parametrize('source_kind', ['npz', 'wav'])
def test_named_prepare_keeps_legacy_path_and_opt_in_receipt(tmp_path, inputs, languages, source_kind, receipt):
    toolkit, _, source, recording = inputs
    result = named.prepare_named_voice(source if source_kind == 'npz' else None, toolkit, tmp_path/'profile',
        name='Voice', registry=None, authorized=True, carriers={language:'base:'+language for language in languages},
        recordings=[recording] if source_kind == 'wav' else None, return_manifest_sha=receipt)
    if receipt:
        path, expected = result
        assert expected == sha256(path.read_bytes()).hexdigest()
    else:
        assert isinstance(result, Path)
        path = result
    assert path.is_file()


@pytest.mark.parametrize('route', ['voices', 'cache_identity'])
@pytest.mark.parametrize('boundary', ['carrier', 'profile'])
def test_named_metadata_final_review_excludes_bound_progress_observer(
        tmp_path, inputs, monkeypatch, route, boundary):
    from carr_library.progress import ProgressHub, current_progress, report_progress

    toolkit, library, source, _ = inputs
    encoder = toolkit / 'encoder.fixture'
    original = b'reviewed encoder'
    encoder.write_bytes(original)
    template = named.openvoice_transfer_identity(toolkit)
    state = SimpleNamespace(armed=False, verified=False)
    early, late = [], []

    def identity(root, *, cancelled):
        named._stopped(cancelled)
        result = {**template, 'weights': {**template['weights'],
                  named._ENCODER: sha256(encoder.read_bytes()).hexdigest()}}
        if state.armed:
            state.verified = True
        return result

    def carrier(registry, voice, language, cancelled):
        named._stopped(cancelled)
        if boundary == 'carrier':
            report_progress(phase='Reviewing carrier identity')
        return SimpleNamespace(controls=('volume',)), sha256((voice+language).encode()).hexdigest()

    monkeypatch.setattr(named, 'openvoice_transfer_identity', identity)
    monkeypatch.setattr(named, '_carrier', carrier)
    path, receipt = named.prepare_named_voice(source, toolkit, tmp_path / 'profile',
        name='Voice', registry=None, authorized=True, carrier='base:uk', language='uk',
        return_manifest_sha=True)
    store = EngineProfileStore(library)
    profile = store.register(path, expected_sha256=receipt)
    engine = named.NamedOpenVoiceEngine(store, profile, None)
    if boundary == 'profile':
        original_admit = store.admit

        def admit(*args, **kwargs):
            report_progress(phase='Reviewing registered profile')
            return original_admit(*args, **kwargs)

        monkeypatch.setattr(store, 'admit', admit)

    def clock():
        if state.armed and state.verified:
            late.append(True)
            encoder.write_bytes(b'changed encoder!')
        else:
            early.append(True)
        return float(len(early) + len(late))

    reporter = ProgressHub(clock=clock).start('Review OpenVoice')
    with reporter.bind():
        initial = len(early)
        state.armed = True
        if route == 'voices':
            voice, = engine.voices()
            assert voice.id == engine.voice_id and voice.controls == ('volume',)
        else:
            assert engine.cache_identity(engine.voice_id)['adapter'] == 'kx47-registered-voice-8'
        assert len(early) > initial
        state.armed = False
        assert current_progress() is reporter
        before = len(early)
        report_progress(phase='Review returned')
        assert len(early) > before
    assert not late
    assert encoder.read_bytes() == original
    assert identity(toolkit, cancelled=lambda: False) == named.LocalModelManifest.load(path).settings['runtime']


@pytest.mark.parametrize('route', ['voices', 'cache_identity'])
def test_named_metadata_final_review_keeps_runtime_stop(tmp_path, inputs, monkeypatch, route):
    toolkit, library, source, _ = inputs
    path = named.prepare_named_voice(source, toolkit, tmp_path / 'profile',
        name='Voice', registry=None, authorized=True, carrier='base:uk', language='uk')
    store = EngineProfileStore(library)
    profile = store.register(path)
    engine = named.NamedOpenVoiceEngine(store, profile, None)
    monkeypatch.setattr(named, '_carrier', lambda registry, voice, language, cancelled:
                        (SimpleNamespace(controls=('volume',)), sha256((voice+language).encode()).hexdigest()))
    runtime = named.openvoice_transfer_identity(toolkit)
    active = Event()

    def identity(root, *, cancelled):
        active.set()
        named._stopped(cancelled)
        return runtime

    monkeypatch.setattr(named, 'openvoice_transfer_identity', identity)
    with pytest.raises(InterruptedError):
        if route == 'voices':
            engine.voices(cancelled=active.is_set)
        else:
            engine.cache_identity(engine.voice_id, cancelled=active.is_set)
