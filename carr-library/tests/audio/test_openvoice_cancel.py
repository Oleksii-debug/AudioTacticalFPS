"""Named OpenVoice review must preserve the caller's cancellation callback."""
from hashlib import sha256
from struct import pack
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from carr_library.audio import kx47_named_voice as named
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.runtime_settings import EngineProfileStore


def _npy(descr, shape, payload):
    # NPY v1.0: the header ends in a newline and the full prefix is 64-byte aligned.
    header = repr(dict(descr=descr, fortran_order=False, shape=shape)).encode('ascii')
    header += b' ' * (-(10 + len(header) + 1) % 64) + b'\n'
    return b'\x93NUMPY\x01\x00' + pack('<H', len(header)) + header + payload


@pytest.fixture
def registered(tmp_path):
    root = tmp_path / 'profile'
    root.mkdir()
    toolkit = tmp_path / 'toolkit'
    toolkit.mkdir()
    embedding = root / 'profile.npz'
    with ZipFile(embedding, 'w') as archive:
        archive.writestr('version.npy', _npy('<i4', (), pack('<i', 1)))
        archive.writestr('speaker.npy', _npy('<f4', (1, 256, 1), pack('<256f', *([1.0] * 256))))
    checksum = sha256(embedding.read_bytes()).hexdigest()
    settings = {'toolkit_root': str(toolkit), 'owner_authorized': True,
                'carriers': {'uk': {'voice': 'base:uk', 'sha256': 'a' * 64},
                             'pl': {'voice': 'base:pl', 'sha256': 'b' * 64}},
                'runtime': {'weights': {named._ENCODER: 'c' * 64,
                                       named._CONVERTERS[0]: 'd' * 64},
                            'offline_optimized': False, 'script_sha256': 'e' * 64,
                            'interpreter_sha256': 'f' * 64}}
    path = root / 'manifest.json'
    named.atomic_json(path, dict(schema_version=1, engine=named.ENGINE, model_id='Fixture',
        revision=named.digest({'embedding': checksum, 'settings': settings}),
        license='Synthetic fixture', license_accepted=True, trusted_weights=True,
        personal_noncommercial=True, files={'profile.npz': checksum}, settings=settings))
    library = tmp_path / 'library'
    library.mkdir()
    store = EngineProfileStore(library)
    profile = store.register(path)
    return store, profile, LocalModelManifest.load(path)


def test_early_cancel_does_not_read_manifest():
    with pytest.raises(InterruptedError):
        named.profile_parameters(None, cancelled=lambda: True)


def test_cancel_between_carrier_rows(registered, monkeypatch):
    _, _, manifest = registered
    seen = []
    original = named._locale
    def locale(value):
        seen.append(value)
        return original(value)
    monkeypatch.setattr(named, '_locale', locale)
    with pytest.raises(InterruptedError):
        named.profile_parameters(manifest, cancelled=lambda: bool(seen))
    assert seen == [next(iter(manifest.settings['carriers']))]


def test_cancel_after_embedding_check(registered, monkeypatch):
    _, _, manifest = registered
    stopped = False
    original = named._check_profile
    def inspect(path):
        nonlocal stopped
        original(path)
        stopped = True
    monkeypatch.setattr(named, '_check_profile', inspect)
    with pytest.raises(InterruptedError):
        named.profile_parameters(manifest, cancelled=lambda: stopped)


def test_registry_forwards_callback(registered, monkeypatch):
    store, profile, _ = registered
    seen = []
    original = named.profile_parameters
    def inspect(manifest, *, cancelled=lambda: False):
        seen.append(cancelled)
        return original(manifest)
    monkeypatch.setattr(named, 'profile_parameters', inspect)
    cancel = lambda: False
    store.review(profile.id, cancelled=cancel)
    assert seen == [cancel]


def test_selected_stops_after_admission(registered, monkeypatch):
    store, profile, _ = registered
    engine = named.NamedOpenVoiceEngine(store, profile, None)
    original = store.admit
    stopped = False
    def admit(*args, **kwargs):
        nonlocal stopped
        result = original(*args, **kwargs)
        stopped = True
        return result
    monkeypatch.setattr(store, 'admit', admit)
    with pytest.raises(InterruptedError):
        engine._selected(engine.voice_id, lambda: stopped)


def test_cancel_before_carrier_discovery():
    registry = SimpleNamespace(_engine=lambda *_: pytest.fail('discovery started after cancellation'))
    with pytest.raises(InterruptedError):
        named._carrier(registry, 'base:voice', 'uk', lambda: True)


def test_cancel_after_carrier_discovery():
    stopped = False
    voice = SimpleNamespace(id='base:voice', available=True, languages=('uk',))
    def voices(**kwargs):
        nonlocal stopped
        stopped = True
        return [voice]
    registry = SimpleNamespace(_engine=lambda *_: SimpleNamespace(voices=voices),
        cache_identity=lambda *a, **k: pytest.fail('fingerprint started after cancellation'))
    with pytest.raises(InterruptedError):
        named._carrier(registry, voice.id, 'uk', lambda: stopped)


def test_cancel_after_carrier_identity():
    stopped = False
    voice = SimpleNamespace(id='base:voice', available=True, languages=('uk',))
    def cache(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return {'engine': 'fixture'}
    registry = SimpleNamespace(_engine=lambda *_: SimpleNamespace(voices=lambda **k: [voice]),
                               cache_identity=cache)
    with pytest.raises(InterruptedError):
        named._carrier(registry, voice.id, 'uk', lambda: stopped)


def test_uncancelled_multilingual_profile(registered):
    store, profile, manifest = registered
    toolkit, carriers, embedding = named.profile_parameters(manifest)
    assert toolkit.is_dir() and embedding.is_file()
    assert list(carriers) == ['pl', 'uk'] or list(carriers) == ['uk', 'pl']
    reopened = EngineProfileStore(store.library_root)
    engine = named.NamedOpenVoiceEngine(reopened, profile, None)
    assert engine._selected(engine.voice_id, lambda: False)[2] == carriers
    with ZipFile(embedding) as archive:
        assert archive.testzip() is None


def test_uncancelled_carrier_review():
    voice = SimpleNamespace(id='base:voice', available=True, languages=('uk',))
    registry = SimpleNamespace(_engine=lambda *_: SimpleNamespace(voices=lambda **k: [voice]),
                               cache_identity=lambda *a, **k: {'engine': 'fixture'})
    assert named._carrier(registry, voice.id, 'uk', lambda: False) == (voice, named.digest({'engine': 'fixture'}))
