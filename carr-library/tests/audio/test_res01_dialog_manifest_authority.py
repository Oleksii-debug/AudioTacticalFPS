"""Headless dialog-to-registry tests with synthetic model pins and real WAV files."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.audio.models import digest
from carr_library.runtime_settings import EngineProfileStore
from carr_library.ui import kx47_omnivoice_dialog as dialog


def wav(path, amplitude=1000):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        audio.writeframes(amplitude.to_bytes(2, 'little', signed=True) * 72000)


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path / 'toolkit'
    pins = {}
    for component in omni._ASSETS:
        path = root / component
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = (b'language_id\tname\nja\tJapanese\npl\tPolish\nuk\tUkrainian\nen\tEnglish\n'
               if component == omni._CATALOG else b'synthetic fixture')
        path.write_bytes(raw)
        pins[component] = sha256(raw).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', pins)
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable).resolve())
    source = tmp_path / 'reference.wav'
    wav(source)
    library = tmp_path / 'library'
    library.mkdir()
    return root, source, library


class Modal:
    def __init__(self, result, path=None):
        self.result, self.path = result, path
    def ShowModal(self):
        return self.result
    def GetPath(self):
        return str(self.path)
    def Destroy(self):
        pass


class Broker:
    @contextmanager
    def reserve(self, request, *, operation_id, cancelled):
        assert request.cpu_slots == 1 and operation_id.startswith('register-omnivoice:')
        yield SimpleNamespace(cancelled=cancelled)


def studio_for(tmp_path, library):
    messages = []
    wx = SimpleNamespace(ID_OK=1, ID_YES=2, DD_DIR_MUST_EXIST=4, YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32,
        DirDialog=lambda *args, **kwargs: Modal(1, tmp_path), MessageDialog=lambda *args, **kwargs: Modal(2))
    def run(label, work, finished):
        finished(work())
    return SimpleNamespace(wx=wx, dialog=object(), cancelled=Event(),
        controller=SimpleNamespace(private_root=library, _resource_broker=lambda **kwargs: Broker()),
        _run=run, _message=lambda value, **kwargs: messages.append(value)), messages


def substitute(path, fault):
    data = json.loads(path.read_text(encoding='utf-8'))
    if fault == 'name':
        data['model_id'] = 'Unreviewed replacement'
    elif fault == 'license':
        data['license'] += ' changed'
    elif fault == 'reference':
        wav(path.parent / 'sample.wav', amplitude=2000)
        data['files']['sample.wav'] = sha256((path.parent / 'sample.wav').read_bytes()).hexdigest()
    elif fault == 'transcript':
        (path.parent / 'sample.txt').write_text('Different reviewed-looking transcript.', encoding='utf-8')
        data['files']['sample.txt'] = sha256((path.parent / 'sample.txt').read_bytes()).hexdigest()
    elif fault == 'languages':
        data['settings']['languages'].reverse()
    elif fault == 'device':
        data['settings']['device'] = 'Vulkan7'
    if fault in ('reference', 'transcript', 'languages', 'device'):
        data['revision'] = digest({'files': data['files'], 'settings': data['settings']})
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + ('\n' if fault == 'whitespace' else ''),
                    encoding='utf-8')


@pytest.mark.parametrize('languages', [('ja','pl'), ('uk','en'), ('pl','en'), ('en','ja')])
@pytest.mark.parametrize('fault', [None, 'name', 'license', 'reference', 'transcript', 'languages', 'device', 'whitespace'])
@pytest.mark.parametrize('timing', ['before-publication', 'after-publication'])
def test_dialog_registration_binds_prepared_bytes(tmp_path, inputs, monkeypatch, languages, fault, timing):
    root, source, library = inputs
    before = source.read_bytes()
    fields = {'name': 'Reviewed voice', 'folder': 'profile', 'transcript': 'Authorized reference text.',
              'languages': ', '.join(languages), 'device': 'CPU'}
    monkeypatch.setattr(dialog, 'NativeDialogs', lambda: SimpleNamespace(fields=lambda *args: fields))
    original_publish = omni.publish_noreplace
    def publish(stage, destination, *, cancelled, expected_parent_identity, expected_stage_identity):
        parent = tmp_path.stat()
        assert expected_parent_identity == (parent.st_dev, parent.st_ino)
        assert expected_stage_identity == omni._replacement_identity(stage.lstat())
        if fault and timing == 'before-publication':
            substitute(stage / 'manifest.json', fault)
        original_publish(stage, destination, cancelled=cancelled,
                         expected_parent_identity=expected_parent_identity,
                         expected_stage_identity=expected_stage_identity)
        if fault and timing == 'after-publication':
            substitute(destination / 'manifest.json', fault)
    monkeypatch.setattr(omni, 'publish_noreplace', publish)
    studio, messages = studio_for(tmp_path, library)
    if fault:
        with pytest.raises(ModelManifestError):
            dialog.show_omnivoice(studio, root, source)
        assert not EngineProfileStore(library).snapshot().profiles
        assert not messages
        if timing == 'before-publication':
            assert not (tmp_path / 'profile').exists()
    else:
        dialog.show_omnivoice(studio, root, source)
        profile, = EngineProfileStore(library).snapshot().profiles
        assert profile.manifest_sha256 == sha256(Path(profile.manifest_path).read_bytes()).hexdigest()
        assert profile.name == fields['name'] and len(messages) == 1
    assert source.read_bytes() == before
    assert not list(tmp_path.glob('.omnivoice-profile-*'))


@pytest.mark.parametrize('receipt', [False, True])
@pytest.mark.parametrize('languages', [('ja','pl'), ('uk','en')])
def test_legacy_path_and_opt_in_receipt(tmp_path, inputs, languages, receipt):
    root, source, _ = inputs
    result = omni.prepare_profile(source, 'Text.', root, tmp_path/'profile', name='Voice',
                                  languages=languages, device='CPU', authorized=True, return_manifest_sha=receipt)
    if receipt:
        path, expected = result
        assert expected == sha256(path.read_bytes()).hexdigest()
    else:
        assert isinstance(result, Path)
        path = result
    assert path.is_file()
