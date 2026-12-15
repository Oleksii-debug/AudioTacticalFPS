from array import array
import hashlib
import json
from pathlib import Path
import struct
import sys
import wave

import pytest

from carr_library.audio.engines import EngineUnavailable
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.audio.music import (_wave_frames, generate_music, music_capabilities,
                                      render_music, render_sound_cue)


@pytest.fixture
def ffmpeg():
    executable = resolve_ffmpeg()
    if not executable:
        pytest.skip('Actual local music tests require FFmpeg.')
    return Path(executable).resolve()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize('cue', ['door', 'click', 'chime', 'noise'])
def test_actual_procedural_cues_publish_exact_frames_and_local_receipts(tmp_path, ffmpeg, cue):
    target = tmp_path / 'Звук.wav'
    result = render_sound_cue(target, cue=cue, duration=.25, seed=19, ffmpeg=ffmpeg)
    receipt = result['provenance']
    assert receipt['cue'] == cue and receipt['engine'] == 'procedural-sfx'
    assert receipt['sha256'] == digest(target)
    assert json.loads(result['manifest'].read_text(encoding='utf-8')) == receipt
    with wave.open(str(target)) as audio:
        assert (audio.getnframes(), audio.getframerate(), audio.getnchannels()) == (6000, 24000, 1)
        assert any(audio.readframes(6000))
    with pytest.raises(FileExistsError):
        render_sound_cue(target, cue=cue, duration=.25, seed=19, ffmpeg=ffmpeg)
    assert not list(tmp_path.glob('.carr-sound-cue-*'))


def test_actual_procedural_score_is_exact_reproducible_audio_with_midi(tmp_path, ffmpeg):
    settings = dict(duration=3.25, mood='suspense', tempo=91, seed=62, ffmpeg=ffmpeg)
    first = render_music(tmp_path/'first.wav', **settings)
    second = render_music(tmp_path/'second.wav', **settings)
    assert first['frames'] == 156000
    assert digest(first['path']) == digest(second['path'])
    assert first['midi'].read_bytes() == second['midi'].read_bytes()
    midi = first['midi'].read_bytes()
    assert midi[:14] == b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480)
    assert struct.unpack('>I', midi[18:22])[0] == len(midi)-22
    assert midi.endswith(b'\xff\x2f\x00')
    with wave.open(str(first['path']), 'rb') as audio:
        assert audio.getnchannels() == 1 and audio.getsampwidth() == 2
        assert audio.getframerate() == 48000 and audio.getnframes() == 156000
        samples = array('h', audio.readframes(audio.getnframes()))
        if sys.byteorder != 'little':
            samples.byteswap()
        assert 50 < max(abs(sample) for sample in samples) < 16000
    provenance = json.loads(first['manifest'].read_text())
    assert provenance['engine'] == 'procedural'
    assert 'not neural' not in provenance['kind']  # the actual kind is already explicit
    assert provenance['kind'] == 'procedural original notes / FFmpeg sine synthesis'
    assert provenance['sha256'] == digest(first['path'])


def test_actual_changed_seed_changes_composition(tmp_path, ffmpeg):
    first = generate_music(tmp_path/'first.wav', duration=4, seed=1, ffmpeg=ffmpeg)
    second = generate_music(tmp_path/'second.wav', duration=4, seed=2, ffmpeg=ffmpeg)
    assert digest(first) != digest(second)


def test_actual_cancel_resume_reuses_verified_chunk_and_recovers_corruption(tmp_path, ffmpeg):
    target = tmp_path/'resumable.wav'
    cancelled = False
    def progress(message):
        nonlocal cancelled
        cancelled = True
    options = dict(duration=20, sample_rate=8000, tempo=120, seed=13, ffmpeg=ffmpeg)
    with pytest.raises(InterruptedError):
        render_music(target, **options, cancelled=lambda: cancelled, on_status=progress)
    assert not target.exists()
    state = tmp_path/'resumable.music-work'/'state.json'
    value = json.loads(state.read_text())
    assert len(value['chunks']) == 1
    original = (state.parent/'part-00000000.wav').read_bytes()
    finished = render_music(target, **options)
    assert finished['provenance']['reused_chunks'] == 1
    assert (state.parent/'part-00000000.wav').read_bytes() == original
    # Simulate a lost final publication followed by a corrupt accepted chunk.
    target.unlink()
    target.with_suffix('.mid').unlink()
    target.with_suffix('.music.json').unlink()
    (state.parent/'part-00000000.wav').write_bytes(b'corrupted checkpoint')
    repaired = render_music(target, **options)
    assert repaired['provenance']['reused_chunks'] == 2
    assert (state.parent/'part-00000000.wav').read_bytes() == original


@pytest.mark.parametrize('fades', [False, True])
def test_res05_resume_does_not_budget_already_verified_chunks(tmp_path, ffmpeg, monkeypatch, fades):
    from carr_library.audio import music
    from carr_library.audio.models import MusicDirection

    target = tmp_path / 'resumed.wav'
    options = dict(duration=20, sample_rate=8000, tempo=120, seed=13, ffmpeg=ffmpeg)
    if fades:
        options['direction'] = MusicDirection(fade_in=.1, fade_out=.2)
    reference = render_music(tmp_path / 'reference.wav', **options)

    def stop_after_last(message):
        if 'chunk 3 of 3' in message:
            raise InterruptedError('stop before assembly')

    with pytest.raises(InterruptedError, match='stop before assembly'):
        render_music(target, on_status=stop_after_last, **options)
    state_path = target.with_name('resumed.music-work') / 'state.json'
    state = json.loads(state_path.read_text())
    assert len(state['chunks']) == 3
    usage = music.shutil.disk_usage(tmp_path)
    assembly_bytes = 160000 * (4 if fades else 2) + 8 * 1024**2
    # Sufficient for the final WAV (and fade scratch, if selected), but not
    # for allocating a duplicate set of already retained score chunks.
    with monkeypatch.context() as m:
        m.setattr(music.shutil, 'disk_usage', lambda path: usage._replace(free=assembly_bytes))

        def unexpected(*args, **kwargs):
            pytest.fail('A verified music chunk was rendered again')

        m.setattr(music, '_render_procedural_chunk', unexpected)
        result = render_music(target, **options)
    assert result['provenance']['reused_chunks'] == 3
    assert digest(target) == digest(reference['path'])
    assert result['midi'].read_bytes() == reference['midi'].read_bytes()
    assert json.loads(state_path.read_text()) == state


def test_res05_low_disk_before_missing_chunk_preserves_checkpoint(tmp_path, ffmpeg, monkeypatch):
    from carr_library.audio import music

    target = tmp_path / 'resume.wav'
    options = dict(duration=20, sample_rate=8000, tempo=120, seed=13, ffmpeg=ffmpeg)

    def stop(message):
        raise InterruptedError('stop after first chunk')

    with pytest.raises(InterruptedError, match='stop after first chunk'):
        render_music(target, on_status=stop, **options)
    work = target.with_name('resume.music-work')
    state = (work / 'state.json').read_bytes()
    first = (work / 'part-00000000.wav').read_bytes()
    incomplete = work / 'part-00000001.wav'
    incomplete.write_bytes(b'old incomplete chunk')
    usage = music.shutil.disk_usage(tmp_path)
    assembly_bytes = 160000 * 2 + 8 * 1024**2
    with monkeypatch.context() as m:
        m.setattr(music.shutil, 'disk_usage',
                  lambda path: usage._replace(free=assembly_bytes + 64000 * 2 - 1))

        def unexpected(*args, **kwargs):
            pytest.fail('Insufficient capacity reached the renderer')

        m.setattr(music, '_render_procedural_chunk', unexpected)
        with pytest.raises(OSError, match='next music chunk'):
            render_music(target, **options)
    assert (work / 'state.json').read_bytes() == state
    assert (work / 'part-00000000.wav').read_bytes() == first
    assert incomplete.read_bytes() == b'old incomplete chunk'
    assert not target.exists()
    resumed = render_music(target, **options)
    assert resumed['provenance']['reused_chunks'] == 1
    assert (work / 'part-00000000.wav').read_bytes() == first


def test_res05_disk_loss_at_assembly_retains_all_chunks(tmp_path, ffmpeg, monkeypatch):
    from carr_library.audio import music

    target = tmp_path / 'resume.wav'
    options = dict(duration=20, sample_rate=8000, tempo=120, seed=13, ffmpeg=ffmpeg)
    usage = music.shutil.disk_usage(tmp_path)
    free = usage.free

    def exhaust_after_last(message):
        nonlocal free
        if 'chunk 3 of 3' in message:
            free = 0

    with monkeypatch.context() as m:
        m.setattr(music.shutil, 'disk_usage', lambda path: usage._replace(free=free))

        def unexpected(*args, **kwargs):
            pytest.fail('Insufficient capacity reached concat')

        m.setattr(music, '_assemble_music_chunks', unexpected)
        with pytest.raises(OSError, match='music assembly'):
            render_music(target, on_status=exhaust_after_last, **options)
    work = target.with_name('resume.music-work')
    assert len(json.loads((work / 'state.json').read_text())['chunks']) == 3
    assert not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert not list(work.glob('*.partial.wav'))
    assert render_music(target, **options)['provenance']['reused_chunks'] == 3


def test_res05_disk_loss_before_fade_retains_all_chunks(tmp_path, ffmpeg, monkeypatch):
    from carr_library.audio import music
    from carr_library.audio.models import MusicDirection

    target = tmp_path / 'resume.wav'
    options = dict(duration=1, sample_rate=8000, tempo=120, seed=13, ffmpeg=ffmpeg,
                   direction=MusicDirection(fade_in=.1, fade_out=.2))
    usage = music.shutil.disk_usage(tmp_path)
    free = usage.free
    real_assemble = music._assemble_music_chunks

    def assemble_then_exhaust(*args, **kwargs):
        nonlocal free
        real_assemble(*args, **kwargs)
        free = 0

    with monkeypatch.context() as m:
        m.setattr(music.shutil, 'disk_usage', lambda path: usage._replace(free=free))
        m.setattr(music, '_assemble_music_chunks', assemble_then_exhaust)
        with pytest.raises(OSError, match='music fades'):
            render_music(target, **options)
    work = target.with_name('resume.music-work')
    assert len(json.loads((work / 'state.json').read_text())['chunks']) == 1
    assert not target.exists()
    assert not list(work.glob('*.partial.wav'))
    assert render_music(target, **options)['provenance']['reused_chunks'] == 1


def test_res05_insufficient_disk_for_new_score_does_not_claim_workspace(tmp_path, ffmpeg, monkeypatch):
    from carr_library.audio import music

    target = tmp_path / 'new.wav'
    usage = music.shutil.disk_usage(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(music.shutil, 'disk_usage', lambda path: usage._replace(free=0))
        with pytest.raises(OSError, match='music chunks and the final output'):
            render_music(target, duration=1, sample_rate=8000, ffmpeg=ffmpeg)
    # The stable empty lock inode intentionally survives release; unlinking
    # it could let two workers lock different inodes for the same cue stem.
    lock = target.with_name('new.wav.music.lock')
    assert set(tmp_path.iterdir()) == {lock}
    assert lock.is_file() and lock.stat().st_nlink == 1 and lock.stat().st_size == 0
    assert not target.with_name('new.music-work').exists()
    # Restoring capacity must allow the same stem to be rendered normally.
    result = render_music(target, duration=1, sample_rate=8000, ffmpeg=ffmpeg)
    assert result['frames'] == 8000
    assert lock.stat().st_size == 0


def test_actual_more_than_ten_minutes_has_no_total_duration_ceiling(tmp_path, ffmpeg):
    result = render_music(tmp_path/'extended.wav', duration=601.125, sample_rate=8000,
                          mood='calm', tempo=30, seed=91, ffmpeg=ffmpeg)
    assert result['frames'] == 4_809_000
    assert _wave_frames(result['path'])['frames'] == 4_809_000
    assert result['provenance']['chunks'] == 19
    assert 'neural' not in result['provenance']['kind']


def test_actual_output_and_companions_cannot_be_overwritten(tmp_path, ffmpeg):
    target = generate_music(tmp_path/'once.wav', duration=.5, ffmpeg=ffmpeg)
    previous = target.read_bytes()
    with pytest.raises(FileExistsError):
        generate_music(target, duration=.5, ffmpeg=ffmpeg)
    assert target.read_bytes() == previous
    (tmp_path/'other.mid').write_bytes(b'owned by another project')
    with pytest.raises(FileExistsError):
        generate_music(tmp_path/'other.wav', duration=.5, ffmpeg=ffmpeg)
    assert (tmp_path/'other.mid').read_bytes() == b'owned by another project'
    assert not (tmp_path/'other.wav').exists()


def test_actual_resume_recovers_already_published_identical_companions(tmp_path, ffmpeg):
    target = generate_music(tmp_path/'recovered.wav', duration=1, ffmpeg=ffmpeg)
    expected = digest(target)
    midi = target.with_suffix('.mid').read_bytes()
    metadata = target.with_suffix('.music.json').read_bytes()
    target.unlink()  # a completed companion publication with missing final WAV
    result = render_music(target, duration=1, ffmpeg=ffmpeg)
    assert digest(result['path']) == expected
    assert result['provenance']['reused_chunks'] == 1
    assert target.with_suffix('.mid').read_bytes() == midi
    assert target.with_suffix('.music.json').read_bytes() == metadata


def test_changed_checkpoint_settings_need_new_destination(tmp_path, ffmpeg):
    def stop(message):
        raise InterruptedError('synthetic interruption')
    with pytest.raises(InterruptedError):
        render_music(tmp_path/'cue.wav', duration=1, ffmpeg=ffmpeg, on_status=stop)
    with pytest.raises(ValueError, match='another score'):
        render_music(tmp_path/'cue.wav', duration=1, seed=2, ffmpeg=ffmpeg)


@pytest.mark.parametrize('parameter,value', [('duration',float('nan')), ('duration',0),
    ('tempo',0), ('gain',-1), ('seed',True), ('sample_rate',12345), ('mood','sine;amovie=https://invalid.test')])
def test_untrusted_scene_settings_cannot_become_filters(tmp_path, ffmpeg, parameter, value):
    settings = dict(duration=1, ffmpeg=ffmpeg)
    settings[parameter] = value
    with pytest.raises(ValueError):
        render_music(tmp_path/'invalid.wav', **settings)
    assert not (tmp_path/'invalid.wav').exists()


def test_models_and_disk_budgets_fail_before_generation(tmp_path, ffmpeg):
    with pytest.raises(EngineUnavailable, match='manifest'):
        render_music(tmp_path/'neural.wav', duration=1, engine='musicgen', ffmpeg=ffmpeg)
    with pytest.raises(EngineUnavailable, match='manifest'):
        render_music(tmp_path/'ace.wav', duration=1, engine='ace-step', ffmpeg=ffmpeg)
    with pytest.raises(ValueError, match='disk budget'):
        render_music(tmp_path/'large.wav', duration=100, ffmpeg=ffmpeg, max_output_bytes=10)
    assert not list(tmp_path.glob('*.wav'))
    capability = next(x for x in music_capabilities() if x['engine'] == 'musicgen')
    assert capability['implemented'] is True
    assert 'must be verified' in capability['acceptance']


def test_rf64_parser_validates_large_frame_count_without_reading_audio(tmp_path):
    # Sparse PCM fixture, not a claim of generated multi-hour neural music.
    frames = 2_200_000_000
    data_bytes = frames * 2
    path = tmp_path/'sparse-rf64.wav'
    with path.open('wb') as stream:
        stream.write(b'RF64\xff\xff\xff\xffWAVE')
        stream.write(b'ds64' + struct.pack('<IQQQI',28,data_bytes+72,data_bytes,frames,0))
        stream.write(b'fmt ' + struct.pack('<IHHIIHH',16,1,1,48000,96000,2,16))
        stream.write(b'data\xff\xff\xff\xff')
        stream.seek(data_bytes-1,1)
        stream.write(b'\x00')
    assert _wave_frames(path)['frames'] == frames
    with path.open('r+b') as stream:
        stream.truncate(100)
    with pytest.raises(ValueError, match='truncated'):
        _wave_frames(path)


def test_actual_graph_file_handles_unicode_and_spaces_without_leaving_temporary_input(tmp_path, ffmpeg):
    folder = tmp_path / 'Музична сцена with spaces'
    folder.mkdir()
    output = folder / 'Готова музика.wav'
    result = render_music(output, duration=1.25, mood='calm', tempo=90, seed=62, ffmpeg=ffmpeg)
    assert result['frames'] == 60000
    with wave.open(str(output), 'rb') as audio:
        assert audio.getnframes() == 60000 and audio.getframerate() == 48000
    assert not list(folder.rglob('*.filters'))

@pytest.mark.parametrize('tempo,rate', [(91, 8000), (137, 16000), (173, 22050)])
def test_rounded_final_music_boundary_never_creates_empty_chunk(tmp_path, ffmpeg, tempo, rate):
    # Select the first rounded bar-window boundary. Some fractional boundaries
    # previously produced a second zero-frame render because ceil used seconds.
    frames = round(rate * 16 * 60 / tempo)
    result = render_music(tmp_path / 'boundary.wav', duration=frames / rate,
                          sample_rate=rate, tempo=tempo, ffmpeg=ffmpeg)
    assert result['frames'] == frames
    assert result['provenance']['chunks'] == 1
    assert _wave_frames(result['path'])['frames'] == frames


def test_cancel_during_checkpoint_digest_preserves_accepted_audio(tmp_path, ffmpeg, monkeypatch):
    from carr_library.audio import music
    target = tmp_path / 'cancelled.wav'
    def stop(message):
        raise InterruptedError('Stop after first accepted chunk.')
    options = dict(duration=10, sample_rate=8000, tempo=120, seed=19, ffmpeg=ffmpeg)
    with pytest.raises(InterruptedError):
        render_music(target, **options, on_status=stop)
    work = tmp_path / 'cancelled.music-work'
    chunk = work / 'part-00000000.wav'
    original = chunk.read_bytes()
    state = (work / 'state.json').read_bytes()
    original_digest = music.digest_file
    def cancelled_digest(path, *args, **kwargs):
        if Path(path) == chunk:
            raise InterruptedError('Cancel while hashing accepted chunk.')
        return original_digest(path, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(music, 'digest_file', cancelled_digest)
        patch.setattr(music, '_render_procedural_chunk',
                      lambda *args, **kwargs: pytest.fail('Cancelled cache must not be rerendered.'))
        with pytest.raises(InterruptedError, match='while hashing'):
            render_music(target, **options)
    assert chunk.read_bytes() == original
    assert (work / 'state.json').read_bytes() == state
    assert not target.exists()
    resumed = render_music(target, **options)
    assert resumed['provenance']['reused_chunks'] == 1
    assert resumed['frames'] == 80000


# Cancellation admission must precede target inspection and worker dispatch.
from contextlib import contextmanager
from threading import Event
from carr_library.audio import music

CASES = [('music', engine) for engine in ('procedural', 'fluidsynth', 'musicgen', 'ace-step')]
CASES += [('sound', cue) for cue in ('door', 'click', 'chime', 'noise')]


def invoke(kind, choice, target, stopped):
    options = dict(duration=1, ffmpeg='not-resolved-by-cancelled-job', cancelled=stopped.is_set)
    if kind == 'music':
        return music.render_music(target, engine=choice, **options)
    return music.render_sound_cue(target, cue=choice, seed=0, **options)


def forbidden(*args, **kwargs):
    pytest.fail('A cancelled operation reached a later admission or dispatch boundary.')


@pytest.mark.parametrize('kind,choice', CASES)
def test_pre_cancelled_generation_does_not_inspect_destination(tmp_path, monkeypatch, kind, choice):
    stopped = Event()
    stopped.set()
    monkeypatch.setattr(music, '_output', forbidden)
    monkeypatch.setattr(music, '_audio_cue_lock', forbidden)
    with pytest.raises(InterruptedError, match='generation cancelled'):
        invoke(kind, choice, tmp_path / 'Звук.wav', stopped)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('kind,choice', CASES)
def test_cancelled_on_cue_lock_acquisition_never_dispatches(tmp_path, monkeypatch, kind, choice):
    stopped = Event()
    target = tmp_path / 'Звук.wav'

    @contextmanager
    def lock(path):
        assert path == target
        stopped.set()
        yield

    monkeypatch.setattr(music, '_audio_cue_lock', lock)
    monkeypatch.setattr(music, '_reject_other_cue_family', forbidden)
    monkeypatch.setattr(music, '_render_music', forbidden)
    monkeypatch.setattr(music, '_render_sound_cue_bound', forbidden)
    with pytest.raises(InterruptedError, match='generation cancelled'):
        invoke(kind, choice, target, stopped)
    assert list(tmp_path.iterdir()) == []



@pytest.mark.parametrize('cue', ['door', 'click', 'chime', 'noise'])
def test_res05_actual_sound_cue_maximum_duration(tmp_path, ffmpeg, cue):
    """The full ten-minute SFX boundary uses a real renderer, not a duration stub."""
    target = tmp_path / 'Звук 600.wav'
    result = render_sound_cue(target, cue=cue, duration=600, seed=0, ffmpeg=ffmpeg)
    receipt = json.loads(result['manifest'].read_text(encoding='utf-8'))
    assert receipt == result['provenance']
    assert (receipt['cue'], receipt['frames'], receipt['sample_rate'], receipt['seed']) == (
        cue, 14400000, 24000, 0)
    with target.open('rb') as stream:
        assert receipt['sha256'] == hashlib.file_digest(stream, 'sha256').hexdigest()
    with wave.open(str(target), 'rb') as audio:
        assert (audio.getnframes(), audio.getframerate(), audio.getnchannels(),
                audio.getsampwidth()) == (14400000, 24000, 1, 2)
        # Read all PCM in bounded pieces rather than retaining the entire cue.
        count = peak = 0
        while payload := audio.readframes(65536):
            samples = array('h', payload)
            if sys.byteorder != 'little':
                samples.byteswap()
            count += len(samples)
            peak = max(peak, abs(min(samples)), abs(max(samples)))
        assert count == 14400000
        assert 0 < peak < 32768
    assert not list(tmp_path.glob('.carr-sound-cue-*'))


@pytest.mark.parametrize('cue', ['door', 'click', 'chime', 'noise'])
@pytest.mark.parametrize('duration', [.009999, 600.000001], ids=['below-minimum', 'above-maximum'])
def test_res05_sound_cue_outside_duration_range_never_claims_stem(tmp_path, monkeypatch, cue, duration):
    from carr_library.audio import music

    def unexpected(*args, **kwargs):
        pytest.fail('Out-of-range duration reached disk admission or renderer')

    monkeypatch.setattr(music, '_check_sound_cue_capacity', unexpected)
    monkeypatch.setattr(music, '_render_sound_cue_bound', unexpected)
    with pytest.raises(ValueError, match='Sound cue duration'):
        render_sound_cue(tmp_path / 'invalid.wav', cue=cue, duration=duration,
                         seed=0, ffmpeg=None)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('fades', [False, True])
def test_res05_manual_resume_credit_real_broker_and_ffmpeg(tmp_path, ffmpeg, fades):
    from carr_library.audio.music import procedural_resume_admission
    from carr_library.audio.models import MusicDirection
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceUnavailable
    from carr_library.operations.admission import generation_request

    target = tmp_path / 'resumed.wav'
    options = dict(duration=9, tempo=240, seed=13)
    if fades:
        options['direction'] = MusicDirection(fade_in=.1, fade_out=.2)
    assert procedural_resume_admission(target, **options) == (0, ())
    def stop(message):
        raise InterruptedError('stop after first chunk')
    with pytest.raises(InterruptedError, match='stop after first chunk'):
        render_music(target, ffmpeg=ffmpeg, on_status=stop, **options)
    work = target.with_name('resumed.music-work')
    part = work / 'part-00000000.wav'
    original = part.read_bytes()
    credit, chunks = procedural_resume_admission(target, **options)
    assert credit == 4 * 48000 * 2 and chunks == ((0, digest(part)),)
    old = generation_request(9, tmp_path, ResourceLimits())
    limits = ResourceLimits(disk_bytes=old.disk_bytes-credit, min_free_disk_bytes=0)
    broker = ResourceBroker.for_app(tmp_path, limits=limits)
    with pytest.raises(ResourceUnavailable, match='disk_bytes'):
        with broker.reserve(old, operation_id='res05-old-resume'):
            pytest.fail('Full estimate exceeded declared policy')
    request = generation_request(9, tmp_path, limits, resume_pcm_bytes=credit)
    with broker.reserve(request, operation_id='res05-credited-resume') as lease:
        result = render_music(target, ffmpeg=ffmpeg, cancelled=lease.cancelled,
                              resume_chunks=chunks, **options)
    reference = render_music(tmp_path / 'reference.wav', ffmpeg=ffmpeg, **options)
    assert result['provenance']['reused_chunks'] == 1
    assert target.read_bytes() == reference['path'].read_bytes()
    assert result['midi'].read_bytes() == reference['midi'].read_bytes()
    assert part.read_bytes() == original
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('change', ['missing', 'corrupt', 'state-missing', 'foreign-score'])
def test_res05_credited_chunk_cannot_be_regenerated_under_reduced_reservation(tmp_path, ffmpeg, monkeypatch, change):
    from carr_library.audio import music
    target = tmp_path / 'resumed.wav'
    options = dict(duration=9, tempo=240, seed=13)
    def stop(message):
        raise InterruptedError('stop after first chunk')
    with pytest.raises(InterruptedError, match='stop after first chunk'):
        render_music(target, ffmpeg=ffmpeg, on_status=stop, **options)
    credit, chunks = music.procedural_resume_admission(target, **options)
    assert credit > 0
    work = target.with_name('resumed.music-work')
    part, state = work / 'part-00000000.wav', work / 'state.json'
    if change == 'missing':
        part.unlink()
    elif change == 'corrupt':
        part.write_bytes(b'changed')
    elif change == 'state-missing':
        state.unlink()
    else:
        options['seed'] += 1
    assert music.procedural_resume_admission(target, **options) == (0, ())
    before = {p.name: p.read_bytes() for p in work.iterdir() if p.is_file()}
    with monkeypatch.context() as m:
        m.setattr(music, '_render_procedural_chunk',
                  lambda *a, **k: pytest.fail('Credited chunk must not be regenerated'))
        with pytest.raises(ValueError, match='Credited music checkpoints changed|another score'):
            render_music(target, ffmpeg=ffmpeg, resume_chunks=chunks, **options)
    assert not target.exists()
    assert {p.name: p.read_bytes() for p in work.iterdir() if p.is_file()} == before


def test_res05_resume_credit_is_cancelled_before_inspection(tmp_path):
    from carr_library.audio.music import procedural_resume_admission
    with pytest.raises(InterruptedError, match='Local audio generation cancelled'):
        procedural_resume_admission(tmp_path/'new.wav', duration=1, cancelled=lambda: True)
    assert not list(tmp_path.iterdir())


def test_res05_two_hour_stream_copy_assembly(tmp_path, ffmpeg):
    """Actual FFmpeg PCM concatenation, not two hours of model inference."""
    import math
    from carr_library.audio.music import _assemble_music_chunks

    rate, seconds_per_chunk, chunks = 8000, 30, 240
    frames = rate * seconds_per_chunk * chunks
    expected = hashlib.sha256()
    for number in range(chunks):
        # Distinct bounded signals expose incorrect order or dropped chunks.
        period = struct.pack('<20h', *(round((1000 + number) *
                             math.sin(2 * math.pi * i / 20)) for i in range(20)))
        payload = period * (rate * seconds_per_chunk // 20)
        expected.update(payload)
        with wave.open(str(tmp_path / f'part-{number:08d}.wav'), 'wb') as audio:
            audio.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
            audio.writeframes(payload)

    target = tmp_path / 'assembled.wav'
    _assemble_music_chunks(ffmpeg, tmp_path, chunks, target, frames, rate, lambda: False)
    assert _wave_frames(target) == {'frames': frames, 'sample_rate': rate,
                                    'channels': 1, 'sample_width': 2}
    actual = hashlib.sha256()
    with wave.open(str(target), 'rb') as audio:
        while block := audio.readframes(32768):
            actual.update(block)
    assert actual.digest() == expected.digest()
    assert not list(tmp_path.glob('.music-*.concat'))


@pytest.mark.parametrize('seed,expected', [(0, 0), (1, 1), (2**31 - 1, 2**31 - 1),
    (2**31, 0), (2**31 + 1, 1), (2**63 - 1, 2**31 - 1)])
def test_neural_worker_seed_preserves_existing_mapping(seed, expected):
    from carr_library.audio.music import _neural_worker_seed
    assert _neural_worker_seed(seed) == expected


@pytest.mark.parametrize('probe', [1, 2], ids=['before-lock', 'under-lock'])
@pytest.mark.parametrize('stop,free,expected,match', [
    (True, 0, InterruptedError, 'generation cancelled'),
    (True, 1024**3, InterruptedError, 'generation cancelled'),
    (False, 0, OSError, 'Insufficient free disk'),
], ids=['stop-low-capacity', 'stop-sufficient-capacity', 'ordinary-low-capacity'])
def test_res05_sound_cue_disk_observation_settles_before_work(
        tmp_path, ffmpeg, monkeypatch, probe, stop, free, expected, match):
    from threading import Event
    from carr_library.audio import music

    target = tmp_path / 'Звук.wav'
    stopped = Event()
    calls = []
    real_usage = music.shutil.disk_usage
    real_regular = music.regular_file

    def observe(path):
        result = real_usage(path)
        calls.append(path)
        if len(calls) == probe:
            if stop:
                stopped.set()
            return result._replace(free=free)
        return result._replace(free=1024**3)

    def regular(*args, **kwargs):
        if stopped.is_set():
            pytest.fail('A new file inspection followed Stop during disk observation')
        return real_regular(*args, **kwargs)

    def render(*args, **kwargs):
        pytest.fail('An unadmitted cue reached FFmpeg')

    settings = dict(cue='click', duration=.025, seed=19, ffmpeg=ffmpeg)
    with monkeypatch.context() as m:
        m.setattr(music.shutil, 'disk_usage', observe)
        m.setattr(music, 'regular_file', regular)
        m.setattr(music, '_run', render)
        with pytest.raises(expected, match=match):
            render_sound_cue(target, cancelled=stopped.is_set, **settings)
    assert len(calls) == probe
    assert not target.exists()
    assert not target.with_suffix('.sfx.json').exists()
    assert not list(tmp_path.glob('.carr-sound-cue-*'))
    lock = target.with_name(target.stem + '.wav.music.lock')
    assert lock.exists() == (probe == 2)
    if lock.exists():
        assert lock.stat().st_size == 0

    stopped.clear()
    result = render_sound_cue(target, cancelled=stopped.is_set, **settings)
    assert result['provenance']['sha256'] == digest(target)
    assert json.loads(result['manifest'].read_text(encoding='utf-8')) == result['provenance']
    with wave.open(str(target), 'rb') as audio:
        assert (audio.getnframes(), audio.getframerate(), audio.getnchannels()) == (600, 24000, 1)
    assert not list(tmp_path.glob('.carr-sound-cue-*'))


@pytest.mark.parametrize('probe', [1, 2, 3, 4, 5],
    ids=['workspace', 'initial-assembly-budget', 'missing-chunk', 'concat', 'fade'])
@pytest.mark.parametrize('free', [0, 1024**3], ids=['low-capacity', 'sufficient-capacity'])
def test_res05_music_stop_during_disk_observation_preserves_checkpoint(
        tmp_path, ffmpeg, monkeypatch, probe, free):
    from threading import Event
    from carr_library.audio import music
    from carr_library.audio.models import MusicDirection

    target = tmp_path / 'music.wav'
    work = tmp_path / 'music.music-work'
    stopped = Event()
    calls = []
    observed = {}
    real_usage = music.shutil.disk_usage
    real_run = music._run

    def snapshot():
        return {p.name: p.read_bytes() for p in work.iterdir()
                if p.name == 'state.json' or
                (p.name.startswith('part-') and p.name.endswith('.wav')
                 and not p.name.endswith('.partial.wav'))} if work.exists() else {}

    def observe(path):
        result = real_usage(path)
        calls.append(path)
        if len(calls) == probe:
            if probe == 3:
                # The missing-chunk decision has already been made. Stop must
                # preserve even an unaccepted older file until the next attempt.
                (work / 'part-00000000.wav').write_bytes(b'unaccepted old chunk')
            observed.update(snapshot())
            stopped.set()
            return result._replace(free=free)
        return result._replace(free=1024**3)

    def dispatch(*args, **kwargs):
        assert not stopped.is_set(), 'FFmpeg dispatch followed Stop during disk observation'
        return real_run(*args, **kwargs)

    settings = dict(duration=1, sample_rate=8000, tempo=120, seed=13, ffmpeg=ffmpeg,
                    direction=MusicDirection(fade_in=.1, fade_out=.2))
    with monkeypatch.context() as m:
        m.setattr(music.shutil, 'disk_usage', observe)
        m.setattr(music, '_run', dispatch)
        with pytest.raises(InterruptedError, match='Music generation cancelled'):
            render_music(target, cancelled=stopped.is_set, **settings)
    assert len(calls) == probe
    assert work.exists() == (probe != 1)
    assert snapshot() == observed
    assert not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert not list(work.glob('*.partial.wav'))

    stopped.clear()
    result = render_music(target, cancelled=stopped.is_set, **settings)
    assert result['frames'] == 8000
    assert result['provenance']['sha256'] == digest(target)
    assert result['provenance']['reused_chunks'] == (1 if probe >= 4 else 0)
    if probe >= 4:
        assert snapshot() == observed
    with wave.open(str(target), 'rb') as audio:
        assert (audio.getnframes(), audio.getframerate(), audio.getnchannels()) == (8000, 8000, 1)


@pytest.mark.parametrize('free', [0, 1024**3], ids=['low-capacity', 'sufficient-capacity'])
def test_res05_neural_peak_capacity_stop_preserves_unpublished_assembly(
        tmp_path, ffmpeg, monkeypatch, free):
    from threading import Event
    from carr_library.audio import music

    assembled = tmp_path / 'assembled.partial.wav'
    with wave.open(str(assembled), 'wb') as audio:
        audio.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
        audio.writeframes(struct.pack('<h', 30000) * 8000)
    original = assembled.read_bytes()
    staged = tmp_path / 'guarded.partial.wav'
    staged.write_bytes(b'older private stage')
    stopped = Event()
    real_usage = music.shutil.disk_usage

    def observe(path):
        result = real_usage(path)
        stopped.set()
        return result._replace(free=free)

    with monkeypatch.context() as m:
        # Force the correction branch, not a claim of actual neural inference.
        m.setattr(music, '_measure_music_true_peak', lambda *a, **k: 0.0)
        m.setattr(music.shutil, 'disk_usage', observe)
        m.setattr(music, '_run', lambda *a, **k: pytest.fail('Peak correction dispatched after Stop'))
        with pytest.raises(InterruptedError, match='Music generation cancelled'):
            music._guard_neural_assembly(assembled, frames=8000, sample_rate=8000,
                ffmpeg=ffmpeg, cancelled=stopped.is_set, expected_sha256=digest(assembled))
    assert assembled.read_bytes() == original
    assert staged.read_bytes() == b'older private stage'
