"""The actual Studio clip workflow shares its selected production geometry."""
from array import array
from dataclasses import replace
from pathlib import Path
import wave

import pytest

from carr_library.audio.clips import ClipEditor, clip_directive
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.models import Clip
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.ui.audio_studio import StudioController


def pcm(path, *, frames=800, rate=8000):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'PCM'))
        stream.writeframes(array('h', (1000 if index % 20 < 10 else -1000
                                      for index in range(frames))).tobytes())
    return path


def controller(tmp_path, *, sample_rate=8000, disk_budget_bytes=512 * 1024**2):
    root = tmp_path / 'library'
    project = tmp_path / 'audio'
    (project / 'assets').mkdir(parents=True)
    pcm(project / 'assets' / 'source.wav')
    first = Clip('first', 'source.wav', duration=.05)
    second = replace(first, id='second', start=.05, trim_start=.05)
    source = '[output sample_rate=48000 stems=false]\n' + '\n'.join(
        map(clip_directive, (first, second))) + '\n'
    result = StudioController(private_root=root, ffmpeg=resolve_ffmpeg())
    result.new(source, title='Selected output settings', input_kind='script')
    result.configure(output_dir=project, voice='local:reviewed', language='uk',
                     output_options={'sample_rate': sample_rate,
                                     'disk_budget_bytes': disk_budget_bytes})
    return result


@pytest.mark.parametrize('rate', [8000, 44100, 96000])
def test_clip_plan_uses_selected_output_overrides_and_keeps_source(tmp_path, rate):
    studio = controller(tmp_path, sample_rate=rate)
    original = studio.script
    editor = studio.clip_editor(studio.clip_snapshot())
    assert editor.plan == studio.plan()
    assert editor.plan.sample_rate == rate
    assert editor.plan.disk_budget_bytes == 512 * 1024**2
    assert editor.plan.roles[0].voice == 'local:reviewed'
    assert editor.plan.roles[0].language == 'uk'
    assert studio.script == studio.draft.source_text == editor.original == original


@pytest.mark.parametrize('field,value', [('sample_rate', 96000),
                                      ('disk_budget_bytes', 1024**2),
                                      ('output_format', 'flac'),
                                      ('export_stems', True)])
@pytest.mark.parametrize('stage', ['before_prepare', 'before_accept'])
def test_output_setting_change_invalidates_pending_clip_edit(tmp_path, field, value, stage):
    studio = controller(tmp_path)
    original = studio.script
    editor = studio.clip_editor(studio.clip_snapshot())
    request = {'action': 'duration', 'scene_id': editor.plan.scenes[0].id,
               'minimum_duration': 1}
    if stage == 'before_accept':
        result = studio.prepare_clip_edit(editor, request)
    studio.configure(output_options={**studio.output_settings, field: value})
    with pytest.raises(ValueError, match='draft changed'):
        if stage == 'before_prepare':
            studio.prepare_clip_edit(editor, request)
        else:
            studio.accept_clip_edit(result)
    assert studio.script == original


def test_actual_preview_uses_selected_sample_rate_and_exact_frames(tmp_path):
    studio = controller(tmp_path)
    assert studio.ffmpeg is not None, 'The native preview test requires FFmpeg.'
    editor = studio.clip_editor(studio.clip_snapshot())
    result = studio.prepare_clip_edit(editor, {'action': 'preview', 'clip_id': 'first'})
    info = wav_info(Path(result['preview']))
    assert (info.rate, info.frames, info.channels) == (8000, 400, 2)
    assert studio.script == studio.draft.source_text


def test_actual_consolidation_and_reopen_use_selected_sample_grid(tmp_path):
    studio = controller(tmp_path)
    assert studio.ffmpeg is not None, 'The native consolidation test requires FFmpeg.'
    original = studio.script
    editor = studio.clip_editor(studio.clip_snapshot())
    result = studio.prepare_clip_edit(editor, {'action': 'consolidate',
                                              'clip_id': 'first', 'other_id': 'second'})
    studio.accept_clip_edit(result)
    clip = studio.plan().scenes[0].clips[0]
    info = wav_info(studio.output_dir / 'assets' / clip.asset)
    assert (info.rate, info.frames, info.channels) == (8000, 800, 2)
    assert studio.draft.source_text == original
    path = tmp_path / 'studio.json'
    studio.save(path)
    reopened = StudioController(private_root=studio.private_root).open(path)
    assert reopened.plan() == studio.plan()
    assert reopened.draft.undo() and reopened.script == original
    assert reopened.draft.redo() and reopened.script == studio.script


def test_selected_disk_allowance_limits_clip_import_before_retaining_bytes(tmp_path):
    studio = controller(tmp_path, disk_budget_bytes=1024**2)
    source = pcm(tmp_path / 'new.wav', frames=80)
    before = tuple((studio.output_dir / 'assets').iterdir())
    editor = studio.clip_editor(studio.clip_snapshot())
    with pytest.raises(RuntimeError, match='disk budget'):
        studio.prepare_clip_edit(editor, {'action': 'add',
            'scene_id': editor.plan.scenes[0].id, 'source': source, 'values': {}})
    assert tuple((studio.output_dir / 'assets').iterdir()) == before
    assert studio.script == studio.draft.source_text


def test_unconfigured_clip_editor_retains_legacy_parser_defaults(tmp_path):
    editor = ClipEditor('[duration 1]\n', tmp_path)
    assert editor.plan.sample_rate == 48000
    assert editor.plan.disk_budget_bytes == 32 * 1024**3


@pytest.mark.parametrize('replacement', ['new_project', 'new_directory'])
def test_same_text_and_settings_do_not_authorize_another_project(tmp_path, replacement):
    studio = controller(tmp_path)
    editor = studio.clip_editor(studio.clip_snapshot())
    result = studio.prepare_clip_edit(editor, {'action': 'duration',
        'scene_id': editor.plan.scenes[0].id, 'minimum_duration': 1})
    if replacement == 'new_project':
        script, title, voice, language = studio.script, studio.title, studio.voice, studio.language
        output, settings = studio.output_dir, dict(studio.output_settings)
        studio.new(script, title=title, input_kind='script')
        studio.configure(output_dir=output, voice=voice, language=language,
                         output_options=settings)
    else:
        studio.output_dir.rename(tmp_path / 'old-audio')
        studio.output_dir.mkdir()
    with pytest.raises(ValueError, match='draft changed'):
        studio.accept_clip_edit(result)
    assert studio.script == studio.draft.source_text
