"""Exercise the existing OmniVoice profile and output publication boundaries."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest
from carr_library.audio import kx47_omnivoice as omni
from carr_library.runtime_settings import EngineProfileStore
from tests.audio.test_speech_pcm_container_contract import fmt, chunk, riff, make_pcm

BAD = ['duplicate-data', 'duplicate-format', 'partial-frame', 'bad-align',
       'bad-byte-rate', 'tail-outside-riff', 'truncated-tail-chunk', 'oversized-riff']


@pytest.fixture
def toolkit(tmp_path, monkeypatch):
    root = tmp_path / 'toolkit'
    hashes = {}
    for component in omni._ASSETS:
        path = root / component
        path.parent.mkdir(parents=True, exist_ok=True)
        content = (b'language_id\tname\nja\tJapanese\npl\tPolish\n'
                   if component == omni._CATALOG else b'synthetic fixture')
        path.write_bytes(content)
        hashes[component] = sha256(content).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', hashes)
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable).resolve())
    return root


def prepare(tmp_path, toolkit, wav):
    source = tmp_path / 'reference.wav'
    source.write_bytes(wav)
    return omni.prepare_profile(source, 'Synthetic authorized reference.', toolkit,
        tmp_path / 'profile', name='Synthetic profile', languages=['ja', 'pl'],
        device='CPU', authorized=True)


@pytest.mark.parametrize('shape', BAD)
def test_ambiguous_reference_never_publishes_profile(tmp_path, toolkit, shape):
    wav = make_pcm(24000, 1, shape)
    with pytest.raises(ValueError):
        prepare(tmp_path, toolkit, wav)
    assert (tmp_path / 'reference.wav').read_bytes() == wav
    assert not (tmp_path / 'profile').exists()
    assert not list(tmp_path.glob('.omnivoice-profile-*'))


@pytest.mark.parametrize('language', ['ja', 'pl'])
@pytest.mark.parametrize('shape', BAD)
def test_ambiguous_worker_wav_never_publishes_take(tmp_path, toolkit, monkeypatch, language, shape):
    manifest = prepare(tmp_path, toolkit, make_pcm(24000, 1, 'valid'))
    library = tmp_path / 'library'
    library.mkdir()
    store = EngineProfileStore(library)
    profile = store.register(manifest)
    engine = omni.OmniVoiceEngine(store, profile)
    before = manifest.read_bytes()
    calls = []
    def worker(command, *, output, **kwargs):
        calls.append(command[-3])
        output.write_bytes(make_pcm(24000, 1, shape))
    monkeypatch.setattr(omni, '_run', worker)
    target = tmp_path / 'take.wav'
    with pytest.raises(ValueError):
        engine.synthesize('Synthetic dialogue.', target, voice=engine.voice_id, language=language)
    assert calls == [language]
    assert manifest.read_bytes() == before
    assert not target.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('frames,accepted', [(71999, False), (72000, True), (72001, True),
    (719999, True), (720000, True), (720001, False)])
@pytest.mark.parametrize('metadata', [False, True])
def test_reference_duration_edges_survive_strict_pcm(tmp_path, toolkit, frames, accepted, metadata):
    chunks = [fmt(24000, 1), chunk(b'data', b'\x11\x12' * frames)]
    if metadata:
        chunks.insert(0, chunk(b'JUNK', b'abc'))
    wav = riff(*chunks)
    if accepted:
        manifest = prepare(tmp_path, toolkit, wav)
        assert manifest.is_file()
        assert (manifest.parent / 'sample.wav').read_bytes() == wav
    else:
        with pytest.raises(ValueError, match='3–30 second'):
            prepare(tmp_path, toolkit, wav)
        assert not (tmp_path / 'profile').exists()
