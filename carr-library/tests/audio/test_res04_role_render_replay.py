"""Real source Studio role-edit replay across save/reopen and rendered stems.

Only the voice engine is synthetic. The Studio controller, cache, parser,
library project, procedural music, and FFmpeg are the production services.
"""
import hashlib
import math
import os
from pathlib import Path
import shutil

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import ffmpeg as audio
from carr_library.audio.effect_editing import RoleEffectEditor
from carr_library.audio.models import Effect
from carr_library.ui.audio_studio import StudioController
from tests.audio.test_production import ToneEngine
from tests.audio.test_res04_scene_native import read, tone


def stems(result):
    return {result['stem_labels'][Path(path).name]: Path(path)
            for path in result['stems']}


def pcm(path):
    return read(Path(path))[2]


def rms(path):
    _, samples, _ = read(Path(path))
    return math.sqrt(sum(v*v for v in samples) / len(samples))


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_role_gain_edit_bypass_remove_reopen_and_undo_real_scene(tmp_path, rate):
    ffmpeg = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
    assert ffmpeg.is_file(), 'This qualification requires actual FFmpeg'
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic role edit replay')
    engine = ToneEngine()
    source = (f'[output sample_rate={rate} stems=true]\n'
              '[role Alice pan=left]\n[role Bob pan=right]\n'
              '[music mood=calm tempo=90 seed=7]\n'
              'Alice: Alpha.\n[pause 0.6]\nBob: Beta.\n'
              '[sound reaction.wav]\n'
              '[clip ambience.wav id=bed start=0 duration=1.6 track=ambience gain_db=-12]\n'
              '[duration 2.5]')
    def controller():
        return StudioController(private_root=app.root, registry=engine, ffmpeg=ffmpeg)
    studio = controller()
    studio.new(source, title='Synthetic multitrack role replay', input_kind='script')
    studio.save_in_library()
    project = studio.project_path
    assets = studio.output_dir / 'assets'
    assets.mkdir(parents=True, exist_ok=True)
    tone(assets / 'reaction.wav', rate, rate//5, 1200, .08, .08)
    tone(assets / 'ambience.wav', rate, 2*rate, 200, .08, .08)
    source_hash = hashlib.sha256(source.encode('utf-8')).hexdigest()
    asset_hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in assets.iterdir()}
    results = {}
    saved_hashes = {}
    def render(label):
        result = studio.render()
        assert result['status'] == 'complete'
        assert studio.draft.source_sha256 == source_hash
        assert studio.draft.source_text == source
        info = audio.wav_info(result['output'])
        assert (info.rate, info.channels, info.frames) == (rate, 2, round(2.5*rate))
        tracks = stems(result)
        assert {'Alice', 'Bob', 'Music (dry)', 'Sound effects', 'Clip track: ambience'} <= set(tracks)
        assert all(audio.wav_info(p).frames == info.frames for p in tracks.values())
        assert not result['measurements']['clipped']
        for path in (Path(result['output']), *tracks.values(), Path(result['subtitles'])):
            saved_hashes.setdefault(path, hashlib.sha256(path.read_bytes()).hexdigest())
        results[label] = result
        return tracks
    dry = render('dry')
    assert rms(dry['Alice']) > 0
    history = [studio.script]
    for label, amount in [('add', -6), ('edit', -12), ('bypass', None), ('remove', None)]:
        editor = RoleEffectEditor(studio.script, voice=studio.voice, language=studio.language)
        if label == 'add':
            editor.add('Alice', Effect('gain', (('gain_db', amount),)))
        elif label == 'edit':
            editor.edit('Alice', 0, Effect('gain', (('gain_db', amount),)))
        elif label == 'bypass':
            editor.bypass('Alice', 0)
        else:
            editor.remove('Alice', 0)
        assert studio.edit_script(editor.script(), reason=label)
        history.append(studio.script)
        studio.save_in_library()
        studio = controller().open(project)
        assert studio.script == history[-1]
        tracks = render(label)
        for unchanged in set(dry) - {'Alice'}:
            assert pcm(tracks[unchanged]) == pcm(dry[unchanged]), unchanged
        if amount is not None:
            assert rms(tracks['Alice']) / rms(dry['Alice']) == pytest.approx(10**(amount/20), abs=.003)
        else:
            assert pcm(tracks['Alice']) == pcm(dry['Alice'])
            assert pcm(results[label]['output']) == pcm(results['dry']['output'])
        assert engine.calls == ['Alpha.', 'Beta.']
        assert Path(results[label]['subtitles']).read_bytes() == Path(results['dry']['subtitles']).read_bytes()
    assert history[-1] == history[0]
    assert results['remove']['run_key'] == results['dry']['run_key']
    # Undo the removal after reopening the persisted project. Re-enable the
    # edited effect by undoing bypass, then redo both changes and render again.
    for label, script in [('bypass', history[3]), ('edit', history[2])]:
        assert studio.draft.undo() and studio.script == script
        result = studio.render()
        assert result['run_key'] == results[label]['run_key']
        assert pcm(result['output']) == pcm(results[label]['output'])
    for label, script in [('bypass', history[3]), ('remove', history[4])]:
        assert studio.draft.redo() and studio.script == script
        result = studio.render()
        assert result['run_key'] == results[label]['run_key']
        assert pcm(result['output']) == pcm(results[label]['output'])
    assert engine.calls == ['Alpha.', 'Beta.']
    assert all(hashlib.sha256(p.read_bytes()).hexdigest() == value
               for p, value in saved_hashes.items())
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in assets.iterdir()} == asset_hashes


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('format', ['wav', 'mp3'])
def test_saved_scene_published_master_and_stems_play_exact_pcm(tmp_path, rate, format):
    """Controller render -> saved project -> cached render -> actual shared PCM player.

    The output peer and voice are synthetic; no physical driver or listening claim.
    Test the actual published stems, rather than recreating them with mix_tracks.
    """
    from types import SimpleNamespace
    from carr_library.audio.playback import PCMPlayer
    from carr_library.audio.player import WavePlayer
    from carr_library.ui.audio_studio import AudioStudioDialog
    from tests.audio.test_playback import SyntheticDevice, wait

    ffmpeg = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
    assert ffmpeg.is_file(), 'This qualification requires actual FFmpeg'
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Published scene player')
    engine = ToneEngine()
    source = (f'[output format={format} sample_rate={rate} stems=true]\n'
              '[role Alice pan=left]\n[role Bob pan=right]\n'
              '[music mood=calm tempo=90 seed=7]\n'
              'Alice: Alpha.\n[pause 0.6]\nBob: Beta.\n'
              '[sound reaction.wav]\n'
              '[clip ambience.wav id=bed start=0 duration=1.6 track=ambience gain_db=-12]\n'
              '[duration 2.5]')

    def controller():
        return StudioController(private_root=app.root, registry=engine, ffmpeg=ffmpeg)

    studio = controller()
    studio.new(source, title='Published scene player', input_kind='script')
    studio.save_in_library()
    project = studio.project_path
    assets = studio.output_dir / 'assets'
    assets.mkdir(parents=True, exist_ok=True)
    tone(assets / 'reaction.wav', rate, rate//5, 1200, .08, .08)
    tone(assets / 'ambience.wav', rate, 2*rate, 200, .08, .08)
    first = studio.render()
    assert first['status'] == 'complete'
    assert engine.calls == ['Alpha.', 'Beta.']
    encoded = Path(first['output'])
    assert encoded.suffix.lower() == '.' + format
    master = encoded if format == 'wav' else encoded.parent / 'master.wav'
    tracks = stems(first)
    assert {'Alice', 'Bob', 'Music (dry)', 'Sound effects', 'Clip track: ambience'} <= set(tracks)
    outputs = [master, *tracks.values()]
    assert len(set(outputs)) == len(outputs)
    expected, hashes = {}, {}
    frames = round(2.5*rate)
    for path in outputs:
        info = audio.wav_info(path)
        assert (info.frames, info.rate, info.channels) == (frames, rate, 2)
        with path.open('rb') as stream:
            stream.seek(info.data_offset)
            expected[path] = stream.read(info.data_size)
        assert len(expected[path]) == frames * 4
        assert any(expected[path]), path
    for path in set(outputs + [encoded, Path(first['subtitles']), project,
                              assets/'reaction.wav', assets/'ambience.wav']):
        hashes[path] = hashlib.sha256(path.read_bytes()).digest()

    studio = controller().open(project)
    assert studio.script == source and studio.result is None
    result = studio.render()
    assert result['run_key'] == first['run_key']
    assert Path(result['output']) == encoded and stems(result) == tracks
    assert engine.calls == ['Alpha.', 'Beta.']

    devices, requests, submitted = [], [], []

    def factory(info, device_id):
        device = SyntheticDevice(info, device_id)
        devices.append(device)
        requests.append(device_id)
        chunks = []
        submitted.append(chunks)
        submit = device.submit

        def record(data):
            chunks.append(bytes(data))
            return submit(data)

        device.submit = record
        return device

    player = WavePlayer()
    if player.native is not None:
        player.native.close()
    player.native = PCMPlayer(buffer_ms=250, buffer_count=8, _backend_factory=factory)
    errors, announcements = [], []
    dialog = SimpleNamespace(controller=studio, editing_dirty=False,
        playback_device=SimpleNamespace(GetSelection=lambda: 0), playback_device_ids=[7],
        playback=player, _refresh_playback_choices=lambda: None, refresh_playback=lambda: None,
        _message=lambda message, **kwargs: announcements.append(message), _error=errors.append)

    def complete(path, index, begin=0, end=frames):
        assert player.path == path.resolve()
        def advance(status):
            if status.state == 'playing' and len(devices) == index+1:
                assert (status.total_frames, status.sample_rate, status.channels) == (frames, rate, 2)
                devices[index].advance()
            return status.state == 'completed'
        status = wait(player.native, advance)
        assert (status.position_frames, status.total_frames, status.sample_rate, status.channels) == (end, frames, rate, 2)
        assert b''.join(submitted[index]) == expected[path][begin*4:end*4]
        assert devices[index].read_bytes == (end-begin)*4

    try:
        # The real Studio action resolves compressed output to the retained WAV.
        AudioStudioDialog._play_after_progress(dialog)
        assert not errors and announcements
        complete(master, 0)
        for index, path in enumerate(outputs[1:], 1):
            player.play(path, device_id=7)
            assert not player.segments
            complete(path, index)
        # Reopen an exact non-round subsection of the last published stem.
        begin, end = rate//4+1, rate//2+3
        player.play(outputs[-1], start_seconds=begin/rate, end_seconds=end/rate, device_id=7)
        complete(outputs[-1], len(outputs), begin, end)
        assert requests == [7] * (len(outputs)+1)
    finally:
        player.close()
    assert len(devices) == len(outputs)+1
    assert all(device.closed and not device.active for device in devices)
    assert all(hashlib.sha256(path.read_bytes()).digest() == digest for path, digest in hashes.items())
