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


@pytest.mark.parametrize('rate', [8000, 48000])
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
