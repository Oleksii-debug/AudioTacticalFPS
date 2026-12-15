"""Named OpenVoice: bind the admitted PCM to final no-replace publication."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import os
import wave

import pytest

from carr_library.audio import jobs
from carr_library.audio import kx47_named_voice as named
from carr_library import native_file_metadata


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
        return {'sha256': sha256(output.read_bytes()).hexdigest()}

    monkeypatch.setattr(named, 'transfer_voice_profile', transfer)
    return engine, stages


@pytest.fixture
def windows_stat_contract(monkeypatch):
    """Use native Windows metadata there, its creation-time shape on POSIX.

    The portable case retains real files, writes, readers and publication. Only
    ordinary stat's creation-time field is held stable; a separate real POSIX
    change time models the native Windows ChangeTime query. It is not a native
    Windows execution claim.
    """
    if os.name != 'nt':
        creation_times = {}
        monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info:
                            creation_times.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns))
        change_time = lambda stream: os.fstat(stream.fileno()).st_ctime_ns
        monkeypatch.setattr(native_file_metadata, 'stream_change_time', change_time)
        monkeypatch.setattr(named, 'stream_change_time', change_time, raising=False)


def at_publication_boundary(engine, stages, volume, boundary, monkeypatch, action):
    """Run caller code after readers close, at admission, or after actual fsync."""
    armed, events = [], []

    def ready():
        return stages[0] if volume == 1 else stages[0].with_name('gain.wav')

    if boundary == 'after-reader-close':
        original = engine._verified_carrier
        reviews = []

        def reviewed(*args):
            result = original(*args)
            reviews.append(result)
            if len(reviews) == 2:
                armed.append(True)
            return result

        engine._verified_carrier = reviewed
    elif boundary == 'publisher-admission':
        original = named.publish_noreplace

        def publishing(*args, **kwargs):
            armed.append(True)
            return original(*args, **kwargs)

        monkeypatch.setattr(named, 'publish_noreplace', publishing)
    else:
        assert boundary == 'post-flush'
        original = os.fsync

        def flushed(descriptor):
            original(descriptor)
            if stages and ready().exists() and os.path.samestat(os.fstat(descriptor), ready().stat()):
                armed.append(True)

        monkeypatch.setattr(os, 'fsync', flushed)

    def cancelled():
        if armed and not events:
            events.append(ready())
            return action(ready())
        return False

    return cancelled, events


def replace_pcm_preserving_stat(path):
    """Change actual PCM without assuming native ChangeTime must advance."""
    before = path.stat()
    identity = jobs.file_identity(before)
    original = path.read_bytes()
    write_pcm(path, sample=b'\x21\x22')
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.read_bytes() != original
    assert jobs.file_identity(path.stat()) == identity


@pytest.fixture
def coincident_change_time(windows_stat_contract, monkeypatch):
    """Model a real Windows rapid-write collision without changing file bytes.

    Native timestamps may coincide even after an actual write. Keep the real
    readers, replacement, publication and restored ordinary stat; only the
    freshness observation is frozen so rejection must bind the content.
    """
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(named, 'stream_change_time', native_file_metadata.stream_change_time)


@pytest.mark.parametrize('volume', [1, .5])
def test_named_windows_stat_unchanged_control(local_voice, tmp_path, windows_stat_contract, volume):
    engine, stages = local_voice
    target = tmp_path / 'take.wav'
    assert engine.synthesize('Тест', target, voice=engine.voice_id, language='uk', volume=volume) == target
    assert named._wave_info(target)['frames'] == 2400
    assert not stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_named_rejects_restored_mtime_after_reader_close(
        local_voice, tmp_path, monkeypatch, windows_stat_contract, volume, boundary):
    engine, stages = local_voice
    cancelled, events = at_publication_boundary(
        engine, stages, volume, boundary, monkeypatch, replace_pcm_preserving_stat)
    target = tmp_path / 'take.wav'
    with pytest.raises((RuntimeError, ValueError), match='changed'):
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk',
                          volume=volume, cancelled=cancelled)
    assert len(events) == 1
    assert not target.exists()
    assert not stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_named_keeps_primary_stop_after_output_mutation(
        local_voice, tmp_path, monkeypatch, windows_stat_contract, volume, boundary):
    engine, stages = local_voice
    stopped = InterruptedError('The caller stopped this voice operation.')

    def stop(path):
        replace_pcm_preserving_stat(path)
        raise stopped

    cancelled, events = at_publication_boundary(engine, stages, volume, boundary, monkeypatch, stop)
    target = tmp_path / 'take.wav'
    with pytest.raises(InterruptedError) as caught:
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk',
                          volume=volume, cancelled=cancelled)
    assert caught.value is stopped
    assert len(events) == 1
    assert not target.exists()
    assert not stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_named_rejects_changed_pcm_when_native_time_coincides(
        local_voice, tmp_path, monkeypatch, coincident_change_time, volume, boundary):
    test_named_rejects_restored_mtime_after_reader_close(
        local_voice, tmp_path, monkeypatch, None, volume, boundary)


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_named_preserves_primary_stop_when_native_time_coincides(
        local_voice, tmp_path, monkeypatch, coincident_change_time, volume, boundary):
    test_named_keeps_primary_stop_after_output_mutation(
        local_voice, tmp_path, monkeypatch, None, volume, boundary)


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('mode', ['requested', 'raised'])
def test_named_initial_content_digest_preserves_speech_stop(
        local_voice, tmp_path, monkeypatch, volume, mode):
    engine, stages = local_voice
    original = named.sha256_file
    hashing = []
    stopped = InterruptedError('The caller stopped during output content admission.')

    def admitted_hash(*args, **kwargs):
        hashing.append(True)
        return original(*args, **kwargs)

    def cancelled():
        if hashing:
            if mode == 'raised':
                raise stopped
            return True
        return False

    monkeypatch.setattr(named, 'sha256_file', admitted_hash)
    target = tmp_path / 'take.wav'
    with pytest.raises(InterruptedError) as caught:
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk',
                          volume=volume, cancelled=cancelled)
    if mode == 'raised':
        assert caught.value is stopped
    assert hashing == [True]
    assert not target.exists() and not stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_named_preserves_foreign_output_at_publication_boundary(
        local_voice, tmp_path, monkeypatch, windows_stat_contract, volume, boundary):
    engine, stages = local_voice
    target = tmp_path / 'take.wav'
    foreign = b'This destination belongs to another operation.'

    def competing_output(path):
        target.write_bytes(foreign)
        return False

    cancelled, events = at_publication_boundary(
        engine, stages, volume, boundary, monkeypatch, competing_output)
    with pytest.raises(FileExistsError):
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk',
                          volume=volume, cancelled=cancelled)
    assert len(events) == 1
    assert target.read_bytes() == foreign
    assert not stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5, 0])
def test_named_output_unchanged_control(local_voice, tmp_path, volume):
    engine, stages = local_voice
    target = tmp_path / 'take.wav'
    assert engine.synthesize('Тест', target, voice=engine.voice_id, language='uk', volume=volume) == target
    assert named._wave_info(target)['frames'] == 2400
    assert not stages[0].parent.exists()
    assert engine.cache_identity(engine.voice_id)['adapter'] == 'kx47-registered-voice-8'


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
        return {'sha256': sha256(output.read_bytes()).hexdigest()}

    monkeypatch.setattr(named, 'transfer_voice_profile', stereo)
    target = tmp_path / 'take.wav'
    with pytest.raises(ValueError, match='Unexpected OpenVoice output geometry'):
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk')
    assert not target.exists()
    assert not stages[0].parent.exists()


@pytest.mark.parametrize('stop', [False, True])
@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_named_equal_change_time_mutation(
        local_voice, tmp_path, monkeypatch, windows_stat_contract, volume, boundary, stop):
    """A collided native timestamp cannot admit changed PCM or mask Stop."""
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(named, 'stream_change_time', lambda stream: 1)
    engine, stages = local_voice
    target = tmp_path / 'take.wav'
    stopped = InterruptedError('The caller stopped this voice operation.')

    def action(path):
        before = path.stat()
        identity = jobs.file_identity(before)
        original = path.read_bytes()
        write_pcm(path, sample=b'\x21\x22')
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert path.read_bytes() != original
        assert jobs.file_identity(path.stat()) == identity
        if stop:
            raise stopped
        return False

    cancelled, events = at_publication_boundary(engine, stages, volume, boundary, monkeypatch, action)
    with pytest.raises(InterruptedError if stop else ValueError) as caught:
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk',
                          volume=volume, cancelled=cancelled)
    if stop:
        assert caught.value is stopped
    else:
        assert 'digest changed' in str(caught.value)
    assert len(events) == 1 and not target.exists() and not stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5])
def test_named_content_binding_reaches_the_last_pcm_block(
        local_voice, tmp_path, monkeypatch, coincident_change_time, volume):
    engine, stages = local_voice

    def transfer(toolkit, recording, embedding, output, **kwargs):
        # Exceeds a verification block; checking only a prefix must not pass.
        write_pcm(output, frames=600000)
        stages.append(output)
        return {'sha256': sha256(output.read_bytes()).hexdigest()}

    monkeypatch.setattr(named, 'transfer_voice_profile', transfer)

    def replace_tail(path):
        before = path.stat()
        with path.open('r+b') as stream:
            stream.seek(-1, os.SEEK_END)
            last = stream.read(1)
            stream.seek(-1, os.SEEK_END)
            stream.write(bytes([last[0] ^ 1]))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert jobs.file_identity(path.stat()) == jobs.file_identity(before)
        return False

    cancelled, events = at_publication_boundary(
        engine, stages, volume, 'post-flush', monkeypatch, replace_tail)
    target = tmp_path / 'take.wav'
    with pytest.raises((RuntimeError, ValueError), match='changed'):
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk',
                          volume=volume, cancelled=cancelled)
    assert len(events) == 1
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


@pytest.mark.parametrize('volume', [1, .5])
def test_named_pcm_final_authority_excludes_bound_progress_observer(local_voice, tmp_path, monkeypatch, volume):
    from carr_library.progress import ProgressHub, current_progress, report_progress

    engine, stages = local_voice
    original_select = engine._selected
    original_publish = named.publish_noreplace
    state = SimpleNamespace(active=False, stage=None)
    outside, inside = [], []

    def select(voice, cancelled):
        # The real EngineProfileStore.admit verifies a manifest and reports
        # its asset phase. Preserve that synchronous observer boundary here.
        report_progress(phase='Checking local runtime file 1 of 1')
        return original_select(voice, cancelled)

    def publish(source, destination, **kwargs):
        state.active, state.stage = True, source
        try:
            return original_publish(source, destination, **kwargs)
        finally:
            state.active = False

    def clock():
        if state.active:
            inside.append(True)
            replace_pcm_preserving_stat(state.stage)
        else:
            outside.append(True)
        return float(len(outside) + len(inside))

    engine._selected = select
    monkeypatch.setattr(named, 'publish_noreplace', publish)
    reporter = ProgressHub(clock=clock).start('OpenVoice speech')
    target = tmp_path / 'take.wav'
    with reporter.bind():
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk', volume=volume)
        assert current_progress() is reporter
        report_progress(phase='After publication')
    assert not inside
    assert len(outside) >= 3
    assert target.is_file()
    assert not stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5])
def test_named_rejects_changed_transfer_before_first_reader(local_voice, tmp_path, monkeypatch, volume):
    """The receipt from the direct adapter must survive the named admission gap."""
    engine, stages = local_voice
    original = named.regular_file
    changed = []

    def substitute_before_admission(path):
        if stages and Path(path) == stages[0] and not changed:
            digest = sha256(path.read_bytes()).hexdigest()
            write_pcm(path, sample=b'\x21\x22')
            assert sha256(path.read_bytes()).hexdigest() != digest
            changed.append(path)
        return original(path)

    monkeypatch.setattr(named, 'regular_file', substitute_before_admission)
    target = tmp_path / 'take.wav'
    with pytest.raises(ValueError, match='transfer output differs from its reviewed digest'):
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk', volume=volume)
    assert len(changed) == 1
    assert not target.exists() and not stages[0].parent.exists()
