"""Retain exact OmniVoice PCM through caller callbacks and final publication.

Registration, runtime files, leases, WAVs and publication are real. Native work
uses inert output/receipt fixtures. On POSIX only Windows stat's creation-time
shape is simulated; these results do not qualify native Windows inference.
"""
from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library import native_file_metadata
from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio import omnivoice_avx2 as avx2
from carr_library.audio import omnivoice_avx2_contract as contract
from carr_library.operations import ResourceRequest
from carr_library.runtime_settings import EngineProfileStore
from tests.audio.test_omnivoice_cpu_runtime import enrolled, runtime, _wave
from tests.audio.test_omnivoice_runtime_union import runtimes
from tests.audio.test_omnivoice_avx2_handoff import (
    local_toolkit, registered_language_profile, broker_for,
)
from tests.audio.test_omnivoice_avx2_admission import result as result_template
from tests.audio.test_res01_named_openvoice_output_authority import (
    windows_stat_contract, coincident_change_time, write_pcm, replace_pcm_preserving_stat,
)


@pytest.fixture(params=['sealed', 'toolkit', 'avx2'])
def voice_case(request, tmp_path, monkeypatch):
    stages = []
    broker = None
    if request.param == 'avx2':
        selected = request.getfixturevalue('local_toolkit')
        store, engine, _, _ = registered_language_profile(selected, tmp_path, ('en',))
        manifest = store.admit(engine.profile_id).manifest
        broker = broker_for(store.library_root)
        template, _, _ = result_template.__wrapped__(tmp_path)
        module, expected_adapter = avx2, 'omnivoice-avx2-fma-4'

        def worker(command, **options):
            assert options['cancelled']() is False
            assert len(broker.snapshot()['leases']) == 1
            target = Path(command[-1])
            write_pcm(target)
            stages.append(target)
            value = deepcopy(template)
            value.update(runtime=avx2.runtime_id(), language='en',
                         text_sha256=sha256(b'Test.').hexdigest(),
                         reference_sha256=dict(manifest.files)[avx2.WAV],
                         transcript_sha256=dict(manifest.files)[avx2.TRANSCRIPT],
                         inputs_before=deepcopy(contract.ASSETS), inputs_after=deepcopy(contract.ASSETS),
                         output={'bytes': target.stat().st_size,
                                 'sha256': sha256(target.read_bytes()).hexdigest(),
                                 'frames': 2400, 'sample_rate': 24000, 'channels': 1})
            return SimpleNamespace(stdout=b'OMNIVOICE_AVX2_RESULT ' +
                                   json.dumps(value, ensure_ascii=True).encode())

        monkeypatch.setattr(avx2, 'owned_call', worker)
    else:
        module = omni
        if request.param == 'sealed':
            _, _, library, profile, _ = request.getfixturevalue('enrolled')
            store = EngineProfileStore(library)
            engine = omni.OmniVoiceEngine(store, profile)
            original_run = omni._run
            expected_adapter = 'kx47-omnivoice-cpu-avx2-4'

            def worker(command, **options):
                result = original_run(command, **options)
                if command[6] == omni._PORTABLE_CPU_WORKER:
                    write_pcm(options['output'])
                    stages.append(Path(options['output']))
                return result
        else:
            toolkit, runtime_id, _, device = request.getfixturevalue('runtimes')['baseline']
            reference = tmp_path / 'reference.wav'
            _wave(reference)
            path = omni.prepare_profile(reference, 'Exact fixture text.', toolkit,
                tmp_path / 'voice', name='Retained toolkit voice', languages=('en',),
                device=device, runtime_sha=runtime_id, authorized=True)
            library = tmp_path / 'library'
            library.mkdir()
            store = EngineProfileStore(library)
            profile = store.register(path)
            engine = omni.OmniVoiceEngine(store, profile)
            expected_adapter = 'kx47-omnivoice-7'

            def worker(command, **options):
                assert command[command.index('-c') + 1] == omni._WORKER
                write_pcm(options['output'])
                stages.append(Path(options['output']))
                return b''

        monkeypatch.setattr(omni, '_run', worker)
        manifest = store.admit(engine.profile_id).manifest

    def render(target, *, volume, cancelled=lambda: False):
        reservation = (broker.reserve(ResourceRequest(cpu_slots=2,
            memory_bytes=broker.limits.memory_bytes), operation_id='output-authority', timeout=0)
            if broker is not None else nullcontext(None))
        try:
            with reservation as lease:
                return engine.synthesize('Test.', target, voice=engine.voice_id, language='en',
                                         volume=volume, cancelled=cancelled, resource_lease=lease)
        finally:
            if broker is not None:
                assert broker.snapshot()['leases'] == []

    return SimpleNamespace(engine=engine, module=module, stages=stages, render=render,
                           manifest=manifest, store=store, expected_adapter=expected_adapter)


def at_boundary(case, volume, boundary, monkeypatch, action):
    armed, events = [], []

    def ready():
        return case.stages[0] if volume == 1 else case.stages[0].with_name('gain.wav')

    if boundary == 'after-reader-close':
        original = case.engine._selected
        reviews = []

        def selected(*args):
            result = original(*args)
            reviews.append(result)
            if len(reviews) == 2:
                armed.append(True)
            return result

        case.engine._selected = selected
    elif boundary == 'publisher-admission':
        original = case.module.publish_noreplace

        def publish(*args, **kwargs):
            armed.append(True)
            return original(*args, **kwargs)

        monkeypatch.setattr(case.module, 'publish_noreplace', publish)
    else:
        assert boundary == 'post-flush'
        original = os.fsync

        def flushed(descriptor):
            original(descriptor)
            if case.stages and ready().exists() and os.path.samestat(os.fstat(descriptor), ready().stat()):
                armed.append(True)

        monkeypatch.setattr(os, 'fsync', flushed)

    def cancelled():
        if armed and not events:
            events.append(ready())
            return action(ready())
        return False

    return cancelled, events


@pytest.fixture
def native_identity(windows_stat_contract, monkeypatch):
    if os.name != 'nt':
        # Preserve the original fixture's independent native change-time seam
        # for both direct imports used by the publication guards.
        monkeypatch.setattr(omni, 'stream_change_time', native_file_metadata.stream_change_time)
        monkeypatch.setattr(avx2, 'stream_change_time', native_file_metadata.stream_change_time)


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_changed_pcm_with_restored_mtime_is_never_published(
        voice_case, tmp_path, monkeypatch, native_identity, volume, boundary):
    cancelled, events = at_boundary(
        voice_case, volume, boundary, monkeypatch, replace_pcm_preserving_stat)
    target = tmp_path / 'take.wav'
    with pytest.raises((RuntimeError, ValueError), match='changed'):
        voice_case.render(target, volume=volume, cancelled=cancelled)
    assert len(events) == 1 and not target.exists()
    assert not voice_case.stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_primary_stop_survives_changed_output(
        voice_case, tmp_path, monkeypatch, native_identity, volume, boundary):
    stopped = InterruptedError('The caller stopped this voice operation.')

    def stop(path):
        replace_pcm_preserving_stat(path)
        raise stopped

    cancelled, events = at_boundary(voice_case, volume, boundary, monkeypatch, stop)
    target = tmp_path / 'take.wav'
    with pytest.raises(InterruptedError) as caught:
        voice_case.render(target, volume=volume, cancelled=cancelled)
    assert caught.value is stopped
    assert len(events) == 1 and not target.exists()
    assert not voice_case.stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_changed_pcm_with_coincident_native_time_is_never_published(
        voice_case, tmp_path, monkeypatch, coincident_change_time, volume, boundary):
    monkeypatch.setattr(voice_case.module, 'stream_change_time', native_file_metadata.stream_change_time)
    test_changed_pcm_with_restored_mtime_is_never_published(
        voice_case, tmp_path, monkeypatch, None, volume, boundary)


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_primary_stop_survives_coincident_native_time(
        voice_case, tmp_path, monkeypatch, coincident_change_time, volume, boundary):
    monkeypatch.setattr(voice_case.module, 'stream_change_time', native_file_metadata.stream_change_time)
    test_primary_stop_survives_changed_output(
        voice_case, tmp_path, monkeypatch, None, volume, boundary)


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('mode', ['requested', 'raised'])
def test_initial_content_digest_preserves_speech_stop(
        voice_case, tmp_path, monkeypatch, volume, mode):
    original = voice_case.module.sha256_file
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

    monkeypatch.setattr(voice_case.module, 'sha256_file', admitted_hash)
    target = tmp_path / 'take.wav'
    with pytest.raises(InterruptedError) as caught:
        voice_case.render(target, volume=volume, cancelled=cancelled)
    if mode == 'raised':
        assert caught.value is stopped
    assert hashing == [True]
    assert not target.exists() and not voice_case.stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
def test_competing_destination_is_retained(
        voice_case, tmp_path, monkeypatch, native_identity, volume, boundary):
    target = tmp_path / 'take.wav'
    foreign = b'This destination belongs to another operation.'

    def competing_output(path):
        target.write_bytes(foreign)
        return False

    cancelled, events = at_boundary(voice_case, volume, boundary, monkeypatch, competing_output)
    with pytest.raises(FileExistsError):
        voice_case.render(target, volume=volume, cancelled=cancelled)
    assert len(events) == 1 and target.read_bytes() == foreign
    assert not voice_case.stages[0].parent.exists()


@pytest.mark.parametrize('volume', [1, .5, 0])
def test_unchanged_output_keeps_saved_profile_and_uses_new_cache_authority(
        voice_case, tmp_path, native_identity, volume):
    original = voice_case.manifest.path.read_bytes()
    registration = voice_case.store.snapshot()
    target = tmp_path / 'take.wav'
    assert voice_case.render(target, volume=volume) == target
    assert omni._wave_info(target)['frames'] == 2400
    identity = voice_case.engine.cache_identity(voice_case.engine.voice_id)
    assert identity['adapter'] == voice_case.expected_adapter
    # Identical saved profiles must not reuse an older PCM publication.
    previous = {'kx47-omnivoice-cpu-avx2-4': 'kx47-omnivoice-cpu-avx2-3',
                'kx47-omnivoice-7': 'kx47-omnivoice-6',
                'omnivoice-avx2-fma-4': 'omnivoice-avx2-fma-3'}
    prior = dict(identity, adapter=previous[identity['adapter']])
    assert omni.digest(prior) != omni.digest(identity)
    assert identity['manifest_sha256'] == voice_case.manifest.manifest_sha256
    assert voice_case.manifest.path.read_bytes() == original
    assert voice_case.store.snapshot() == registration
    assert not voice_case.stages[0].parent.exists()
