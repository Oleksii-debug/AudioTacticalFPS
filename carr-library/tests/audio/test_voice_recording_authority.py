"""Real PCM and receipt identity; controlled recording/installed-engine boundary."""
from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import recording, voice_profiles as profiles


def wav(path, rate, channels, sample, seconds=1):
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(channels)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(struct.pack('<h', sample) * (rate * channels * seconds))
    return path


def mutate(path, mode):
    data = path.read_bytes()
    info = path.stat()
    changed = data[:-1] + bytes([data[-1] ^ 1])
    if mode == 'replace':
        other = path.with_suffix('.other')
        other.write_bytes(changed)
        os.utime(other, ns=(info.st_atime_ns, info.st_mtime_ns))
        os.replace(other, path)
    elif mode == 'edit':
        path.write_bytes(changed)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    elif mode == 'restore':
        path.write_bytes(changed)
        path.write_bytes(data)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    else:
        raise AssertionError(mode)


def store_peer(tmp_path):
    store = object.__new__(profiles.VoiceProfileStore)
    store.library_root = tmp_path
    store._root = lambda: None
    return store


def recording_peer(tmp_path, monkeypatch, rate, channels, sample, *, change=None):
    identity = 'a' * 32
    path = wav(tmp_path / (identity + '.wav'), rate, channels, sample)
    raw = path.read_bytes()
    receipt = path.with_suffix('.json')
    record = dict(id=identity, title='Synthetic recording — Україна', path=str(path),
                  audio=dict(sha256=sha256(raw).hexdigest(), size_bytes=len(raw)))
    receipt.write_text(json.dumps({key: value for key, value in record.items() if key != 'path'},
                                  ensure_ascii=False), encoding='utf-8')
    old = receipt.read_bytes()
    calls = []

    class Service:
        def __init__(self, root):
            assert root == tmp_path
            self.root = root
            calls.append('service')

        def get(self, identity_arg, *, cancelled):
            assert identity_arg == identity
            assert sha256(path.read_bytes()).hexdigest() == record['audio']['sha256']
            assert receipt.read_bytes() == old
            calls.append('get')
            if change:
                target, mode = change
                mutate(receipt if target == 'receipt' else path, mode)
            return deepcopy(record)

    monkeypatch.setattr(recording, 'RecordingService', Service)
    return store_peer(tmp_path), identity, path, receipt, record, calls


@pytest.mark.parametrize('rate', [8000, 16000, 24000, 44100, 48000, 96000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('sample', [1, 8192, 32767, -32768])
def test_unchanged_recording_and_receipt(tmp_path, monkeypatch, rate, channels, sample):
    store, identity, path, receipt, record, calls = recording_peer(tmp_path, monkeypatch, rate, channels, sample)
    review = store.inspect_recording(identity)
    assert review.sha256 == record['audio']['sha256']
    assert review.size_bytes == record['audio']['size_bytes']
    assert review.source == dict(kind='recording', name=record['title'], recording_id=identity,
                                 receipt_sha256=sha256(receipt.read_bytes()).hexdigest())
    assert review.audio['sample_rate'] == rate and review.audio['channels'] == channels
    assert review.audio['peak'] == abs(sample) / 32768
    assert calls == ['service', 'get']


@pytest.mark.parametrize('rate', [8000, 16000, 24000, 44100, 48000, 96000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('change', [('receipt', 'replace'), ('receipt', 'edit'), ('receipt', 'restore'),
                                    ('audio', 'replace'), ('audio', 'edit')])
def test_changed_recording_or_receipt_is_not_reviewed(tmp_path, monkeypatch, rate, channels, change):
    store, identity, path, receipt, record, calls = recording_peer(tmp_path, monkeypatch, rate, channels, 8192, change=change)
    with pytest.raises((OSError, ValueError, RuntimeError)):
        store.inspect_recording(identity)
    assert calls == ['service', 'get']
    assert path.is_file() and receipt.is_file()


@pytest.mark.parametrize('identity', [None, 42, '', '../x', 'a'*31, 'a'*33, 'A'*32, 'g'*32, 'a'*32+'\n'])
def test_invalid_identity_does_not_open_recording_service(tmp_path, monkeypatch, identity):
    def forbidden(*args, **kwargs):
        pytest.fail('Recording service was constructed for invalid identity')
    monkeypatch.setattr(recording, 'RecordingService', forbidden)
    with pytest.raises(ValueError):
        store_peer(tmp_path).inspect_recording(identity)


def test_cancelled_review_does_not_open_recording_service(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('Recording service was constructed after cancellation')
    monkeypatch.setattr(recording, 'RecordingService', forbidden)
    with pytest.raises(InterruptedError):
        store_peer(tmp_path).inspect_recording('a'*32, cancelled=lambda: True)


def binding_peer(tmp_path, rate, channels, *, phase=None, mode=None):
    store = store_peer(tmp_path)
    path = wav(tmp_path / 'reference.wav', rate, channels, 8192)
    review = store.inspect_reference(path)
    identity = 'b'*32
    row = dict(version=1, languages=['uk'], reference=dict(sha256=review.sha256))
    profile = dict(id=identity, state='prepared', versions=[row])
    snapshot = profiles.ProfileSnapshot(1, (profile,), 'a'*64)
    writes = []
    store.writer = lambda **kwargs: nullcontext()
    store.snapshot = lambda: snapshot
    store._verified_version = lambda row, cancelled: review
    store._bindings = lambda: {}
    store._save_bindings = lambda value, **kwargs: writes.append(deepcopy(value))

    def step(name):
        if phase == name:
            mutate(path, mode)

    store._voice = lambda *args: step('enumerate')
    def engine_identity(*args, **kwargs):
        step('identity')
        return {'engine': 'fixture', 'revision': 1}
    registry = SimpleNamespace(cache_identity=engine_identity)
    return store, identity, registry, path, writes


@pytest.mark.parametrize('rate', [8000, 16000, 24000, 44100, 48000, 96000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('targets', [['uk'], ['ja', 'pl'], ['en-US', 'uk']])
def test_unchanged_reference_binds_explicit_languages(tmp_path, rate, channels, targets):
    store, identity, registry, path, writes = binding_peer(tmp_path, rate, channels)
    result = store.bind(identity, registry, 'fixture:voice', expected_revision=1,
                        consent_confirmed=True, reference_reviewed=True,
                        listened_languages=targets, output_languages=targets)
    assert result['state'] == 'bound' and result['cloning'] == 'NOT_CONFIGURED'
    assert len(writes) == 1 and writes[0][identity]['languages'] == [x.lower() for x in targets]
    assert path.is_file()


@pytest.mark.parametrize('rate', [8000, 24000, 48000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('phase', ['enumerate', 'identity'])
@pytest.mark.parametrize('mode', ['replace', 'edit', 'restore'])
def test_changed_reference_never_publishes_binding(tmp_path, rate, channels, phase, mode):
    store, identity, registry, path, writes = binding_peer(tmp_path, rate, channels, phase=phase, mode=mode)
    with pytest.raises((OSError, ValueError, RuntimeError)):
        store.bind(identity, registry, 'fixture:voice', expected_revision=1,
                   consent_confirmed=True, reference_reviewed=True,
                   listened_languages=['uk'])
    assert not writes and path.is_file()


@pytest.mark.parametrize('stop_probe', [1, 2, 3])
@pytest.mark.parametrize('mode', ['replace', 'edit', 'restore'])
def test_late_binding_observer_cannot_publish_changed_reference(tmp_path, monkeypatch, stop_probe, mode):
    from carr_library.audio.engines import VoiceRegistry
    from tests.audio.voice_profile_fixtures import InstalledEngine, prepared

    store, _, saved = prepared(tmp_path)
    identity = saved['profile']['id']
    reference = store.reference(identity).path
    registry = VoiceRegistry((InstalledEngine(),))
    save = store._save_bindings
    inside_save = False
    probes = 0

    def observed_save(bindings, *, cancelled, before_publish=lambda: None):
        nonlocal inside_save
        inside_save = True
        return save(bindings, cancelled=cancelled, before_publish=before_publish)

    def cancelled():
        nonlocal probes
        if inside_save:
            probes += 1
            if probes == stop_probe:
                mutate(reference, mode)
        return False

    monkeypatch.setattr(store, '_save_bindings', observed_save)
    with pytest.raises((OSError, ValueError, RuntimeError)):
        store.bind(identity, registry, 'fixture:installed',
                   expected_revision=saved['revision'], consent_confirmed=True,
                   reference_reviewed=True, listened_languages=['uk', 'en'],
                   cancelled=cancelled)
    assert probes == stop_probe
    assert not store.activation_path.exists()
    assert reference.is_file()


@pytest.mark.parametrize('stop_probe', [1, 2, 3])
@pytest.mark.parametrize('existing_binding', [False, True])
@pytest.mark.parametrize('change', ['identity', 'languages'])
def test_late_binding_observer_cannot_publish_changed_carrier(tmp_path, monkeypatch, stop_probe, existing_binding, change):
    from carr_library.audio.engines import VoiceRegistry
    from tests.audio.voice_profile_fixtures import InstalledEngine, prepared

    store, _, saved = prepared(tmp_path)
    identity = saved['profile']['id']
    engine = InstalledEngine()
    registry = VoiceRegistry((engine,))
    args = dict(expected_revision=saved['revision'], consent_confirmed=True,
                reference_reviewed=True, listened_languages=['uk', 'en'])
    if existing_binding:
        store.bind(identity, registry, 'fixture:installed', **args)
    original = store.activation_path.read_bytes() if existing_binding else None
    save = store._save_bindings
    inside_save = False
    probes = 0

    def observed_save(bindings, *, cancelled, **kwargs):
        nonlocal inside_save
        inside_save = True
        return save(bindings, cancelled=cancelled, **kwargs)

    def cancelled():
        nonlocal probes
        if inside_save:
            probes += 1
            if probes == stop_probe:
                if change == 'identity':
                    engine.revision = 'fixture-v2'
                else:
                    engine.languages = ('en',)
        return False

    monkeypatch.setattr(store, '_save_bindings', observed_save)
    with pytest.raises((ValueError, RuntimeError), match='changed|advertise'):
        store.bind(identity, registry, 'fixture:installed', cancelled=cancelled, **args)
    assert probes == 3
    if existing_binding:
        assert store.activation_path.read_bytes() == original
    else:
        assert not store.activation_path.exists()
