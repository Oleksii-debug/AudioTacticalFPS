"""Regression coverage for generated/imported PCM source admission."""
from hashlib import sha256
from pathlib import Path
import struct
import wave

import pytest

from carr_library.audio import clips
from carr_library.audio.clips import ClipEditor, retain_pcm_asset
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.music import render_sound_cue
from carr_library.audio.runtime import resolve_ffmpeg


def pcm(path, frames=8000, amplitude=3000):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 8000, frames, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<h', amplitude) * frames)


def request(editor, source, values=None):
    return {'action': 'add', 'scene_id': editor.plan.scenes[0].id,
            'source': source, 'values': values or {}}


@pytest.mark.parametrize('replacement_frames', [8000, 1000])
def test_add_rejects_replaced_source_without_retaining_bytes(tmp_path, monkeypatch, replacement_frames):
    root, source, replacement = tmp_path / 'project', tmp_path / 'source.wav', tmp_path / 'replacement.wav'
    root.mkdir()
    pcm(source)
    pcm(replacement, replacement_frames, -4000)
    editor = ClipEditor('[duration 1]', root)
    actual = clips.audio.wav_info

    def swap(path):
        info = actual(path)
        if Path(path) == source and replacement.exists():
            # A native Windows no-write lease may reject the rename itself.
            replacement.replace(source)
        return info

    monkeypatch.setattr(clips.audio, 'wav_info', swap)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        editor.apply(request(editor, source, {'duration': .5}))
    assert not list(root.glob('assets/*.wav'))
    assert editor.original == '[duration 1]'


def test_add_checks_geometry_once_and_retains_independent_copy(tmp_path, monkeypatch):
    root, source = tmp_path / 'project', tmp_path / 'source.wav'
    root.mkdir()
    pcm(source)
    original = source.read_bytes()
    actual, calls = clips.audio.wav_info, []

    def count(path):
        calls.append(Path(path))
        return actual(path)

    monkeypatch.setattr(clips.audio, 'wav_info', count)
    editor = ClipEditor('[duration 1]', root)
    result = editor.apply(request(editor, source, {'duration': .5, 'fade_in': .1, 'pan': -.5}))
    asset = root / 'assets' / (sha256(original).hexdigest() + '.wav')
    assert asset.read_bytes() == original == source.read_bytes()
    assert asset.stat().st_nlink == 1
    assert calls == [source]
    clip = ClipEditor(result['script'], root).plan.scenes[0].clips[0]
    assert (clip.asset, clip.duration, clip.fade_in, clip.pan) == (asset.name, .5, .1, -.5)


def test_invalid_interval_leaves_no_asset(tmp_path):
    root, source = tmp_path / 'project', tmp_path / 'source.wav'
    root.mkdir()
    pcm(source)
    editor = ClipEditor('[duration 1]', root)
    with pytest.raises(ValueError, match='samples'):
        editor.apply(request(editor, source, {'duration': 2}))
    assert not list(root.glob('assets/*.wav'))


def test_cancelled_retention_does_not_read_header(tmp_path, monkeypatch):
    root, source = tmp_path / 'project', tmp_path / 'source.wav'
    root.mkdir()
    pcm(source)

    def unexpected(path):
        pytest.fail('A cancelled retention must not read the PCM header.')

    monkeypatch.setattr(clips.audio, 'wav_info', unexpected)
    with pytest.raises(RenderCancelled):
        retain_pcm_asset(source, root, cancelled=lambda: True)
    assert not list(root.glob('assets/*.wav'))


@pytest.mark.parametrize('cue', ['door', 'click', 'chime', 'noise'])
def test_generated_cue_import_retains_source_then_edits_clip(tmp_path, cue):
    ffmpeg = resolve_ffmpeg()
    if not ffmpeg:
        pytest.skip('Installed local FFmpeg required for real sound cue generation.')
    root, source = tmp_path / 'project', tmp_path / 'original.wav'
    root.mkdir()
    rendered = render_sound_cue(source, cue=cue, duration=1, seed=42, ffmpeg=ffmpeg)
    original = source.read_bytes()
    digest = sha256(original).hexdigest()
    assert rendered['provenance']['sha256'] == digest
    editor = ClipEditor('[duration 2]', root)
    result = editor.apply(request(editor, source, {'start': .25, 'trim_start': .1,
                            'duration': .5, 'fade_in': .05, 'gain_db': -3, 'title': cue}))
    changed = ClipEditor(result['script'], root)
    clip = changed.plan.scenes[0].clips[0]
    assert clip.asset == digest + '.wav'
    assert (root / 'assets' / clip.asset).read_bytes() == original
    edited = changed.apply({'action': 'edit', 'clip_id': clip.id, 'values': {'pan': .5}})
    reopened = ClipEditor(edited['script'], root).plan.scenes[0].clips[0]
    assert (reopened.start, reopened.trim_start, reopened.duration, reopened.pan) == (.25, .1, .5, .5)
    assert source.read_bytes() == original
    assert (root / 'assets' / clip.asset).read_bytes() == original
