"""Named OpenVoice: bind the admitted PCM to final no-replace publication."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import jobs
from carr_library.audio import kx47_named_voice as named


def write_pcm(path, *, frames=2400, channels=1, sample=b'\x11\x12'):
    # Open the file before constructing Wave_write: denied opens on Windows
    # otherwise leave a partially initialized object with a failing destructor.
    with open(path, 'wb') as handle, wave.open(handle, 'wb') as stream:
        stream.setparams((channels, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(sample * frames * channels)


@pytest.fixture
def local_voice(tmp_path, monkeypatch):
    engine = object.__new__(named.NamedOpenVoiceEngine)
    engine.profile_id = 'fixture'
    engine.voice_id = 'local-fixture:voice'
    runtime = {'fixture': True}
    manifest = SimpleNamespace(settings={'runtime': runtime},
                               files={named._PROFILE: 'a' * 64},
                               manifest_sha256='b' * 64,
                               cache_identity=lambda: {})
    registration = SimpleNamespace(enabled=True, engine=named.ENGINE, manifest_sha256=manifest.manifest_sha256)
    engine.store = SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=lambda _: registration))
    carrier = SimpleNamespace(id='carrier:fixture')
    carriers = {'uk': (carrier.id, 'c' * 64)}
    engine.carriers = SimpleNamespace(synthesize=lambda text, output, **kw: write_pcm(output))
    engine._selected = lambda voice, cancelled: (manifest, tmp_path, carriers, tmp_path / 'fixture.npz')
    engine._verified_carrier = lambda *args: carrier
    monkeypatch.setattr(named, 'openvoice_transfer_identity', lambda *args, **kw: runtime)
    stages = []

    def transfer(toolkit, recording, embedding, output, **kw):
        assert kw['expected_runtime'] == runtime
        assert kw['expected_profile_sha256'] == 'a' * 64
        write_pcm(output)
        stages.append(output)

    monkeypatch.setattr(named, 'transfer_voice_profile', transfer)
    return engine, stages


@pytest.mark.parametrize('volume', [1, .5, 0])
def test_named_output_unchanged_control(local_voice, tmp_path, volume):
    engine, stages = local_voice
    target = tmp_path / 'take.wav'
    assert engine.synthesize('Тест', target, voice=engine.voice_id, language='uk', volume=volume) == target
    assert named._wave_info(target)['frames'] == 2400
    assert not stages[0].parent.exists()
    assert engine.cache_identity(engine.voice_id)['adapter'] == 'kx47-registered-voice-5'


@pytest.mark.parametrize('volume', [1, .5])
def test_named_rejects_late_stage_substitution(local_voice, tmp_path, monkeypatch, volume):
    engine, stages = local_voice
    original = jobs.publish_noreplace

    def replace_before_publication(source, destination, **kwargs):
        replacement = Path(source).with_name('substitute.wav')
        write_pcm(replacement, sample=b'\x21\x22')
        replacement.replace(source)
        return original(source, destination, **kwargs)

    # The previous adapter delegated to jobs via engines._publish, while the
    # corrected adapter calls the same publisher through its direct import.
    monkeypatch.setattr(jobs, 'publish_noreplace', replace_before_publication)
    monkeypatch.setattr(named, 'publish_noreplace', replace_before_publication)
    target = tmp_path / 'take.wav'
    with pytest.raises(ValueError, match='Publication stage changed'):
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk', volume=volume)
    assert not target.exists()
    assert not stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5])
def test_named_rejects_stage_mutation_during_final_review(local_voice, tmp_path, volume):
    engine, stages = local_voice
    selected = engine._selected
    calls = []

    def changed(voice, cancelled):
        calls.append(voice)
        if len(calls) == 2:
            ready = stages[0] if volume == 1 else stages[0].with_name('gain.wav')
            # Windows may refuse the write due to the reader fence; on POSIX
            # the fence detects the changed identity when the context exits.
            write_pcm(ready, sample=b'\x21\x22')
        return selected(voice, cancelled)

    engine._selected = changed
    target = tmp_path / 'take.wav'
    with pytest.raises((OSError, RuntimeError, ValueError)):
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk', volume=volume)
    assert not target.exists()
    assert not stages[0].parent.exists()


@pytest.mark.parametrize('frames,channels', [(2399, 1), (2401, 1), (2400, 2)])
def test_named_gain_must_preserve_geometry(local_voice, tmp_path, monkeypatch, frames, channels):
    engine, stages = local_voice
    monkeypatch.setattr(named, '_apply_pcm16_gain',
                        lambda source, target, volume, cancelled: write_pcm(target, frames=frames, channels=channels))
    target = tmp_path / 'take.wav'
    with pytest.raises(ValueError, match='gain changed output geometry'):
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk', volume=.5)
    assert not target.exists()
    assert not stages[0].parent.exists()


def test_named_refuses_stereo_transfer(local_voice, tmp_path, monkeypatch):
    engine, stages = local_voice

    def stereo(toolkit, recording, embedding, output, **kwargs):
        write_pcm(output, channels=2)
        stages.append(output)

    monkeypatch.setattr(named, 'transfer_voice_profile', stereo)
    target = tmp_path / 'take.wav'
    with pytest.raises(ValueError, match='Unexpected OpenVoice output geometry'):
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk')
    assert not target.exists()
    assert not stages[0].parent.exists()


@pytest.mark.parametrize('phase', [1, 2])
@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('component', ['encoder', 'converter', 'script', 'interpreter'])
def test_named_output_rejects_runtime_mutated_by_publication_callback(
        local_voice, tmp_path, monkeypatch, phase, volume, component):
    engine, stages = local_voice
    names = ('encoder', 'converter', 'script', 'interpreter')
    for name in names:
        (tmp_path / name).write_bytes(name.encode())

    def identity(toolkit, *, cancelled):
        named._stopped(cancelled)
        return {name: sha256((toolkit / name).read_bytes()).hexdigest() for name in names}

    manifest, _, _, _ = engine._selected(engine.voice_id, lambda: False)
    manifest.settings['runtime'].clear()
    manifest.settings['runtime'].update(identity(tmp_path, cancelled=lambda: False))
    monkeypatch.setattr(named, 'openvoice_transfer_identity', identity)
    original_publish = named.publish_noreplace
    state = SimpleNamespace(active=False, probes=0)

    def publish(source, destination, **kwargs):
        state.active = True
        return original_publish(source, destination, **kwargs)

    def cancelled():
        if state.active:
            state.probes += 1
            if state.probes == phase:
                path = tmp_path / component
                data = path.read_bytes()
                path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
        return False

    monkeypatch.setattr(named, 'publish_noreplace', publish)
    target = tmp_path / 'take.wav'
    with pytest.raises(named.EngineUnavailable, match='OpenVoice model changed'):
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk',
                          volume=volume, cancelled=cancelled)
    assert state.probes == phase
    assert not target.exists()
    assert not stages[0].parent.exists()
