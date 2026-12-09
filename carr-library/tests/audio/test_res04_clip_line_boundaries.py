"""Clip script line-boundary regressions on real parsed plans and retained PCM."""
from pathlib import Path
import wave

import pytest

from carr_library.audio.clips import ClipEditor, clip_directive, retain_pcm_asset
from carr_library.audio.models import Clip
from carr_library.audio.production import parse_script

# These separators are accepted by the production parser's text validator.
SEPARATORS = ['\n', '\r\n', '\r', '\x85', '\u2028', '\u2029']


@pytest.fixture
def retained(tmp_path):
    root = tmp_path / 'Проєкт'
    root.mkdir()
    source = tmp_path / 'Голос.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
        stream.writeframes(b'\x01\x00' * 8000)
    name, _ = retain_pcm_asset(source, root)
    return root, source, name


@pytest.mark.parametrize('sep', SEPARATORS)
@pytest.mark.parametrize('action', ['edit', 'split', 'join', 'crossfade', 'remove', 'move', 'duration', 'paste'])
def test_preserve_clip_lines_and_chapter_boundaries(retained, sep, action):
    root, source, name = retained
    before = source.read_bytes()
    pair = action in ('join', 'crossfade')
    first = Clip('first', name, duration=.5 if pair else 1)
    second = Clip('second', name, start=.5, trim_start=.5, duration=.5)
    prefix = '[output sample_rate=8000]'
    suffix = ['# Second', 'Narrator: Незмінний текст.']
    rows = [prefix, clip_directive(first)]
    if pair:
        rows.append(clip_directive(second))
    if action == 'duration':
        rows.append('[duration 1]')
    script = sep.join(rows + suffix)
    editor = ClipEditor(script, root)
    request = {'action': action, 'clip_id': 'first', 'other_id': 'second',
               'scene_id': 'scene-000001', 'minimum_duration': 3,
               'split_at': .5, 'crossfade_seconds': .25, 'values': {'gain_db': -6}}
    if action == 'move':
        request['scene_id'] = 'scene-000002'
    if action == 'paste':
        request.update(clipboard=editor.apply({'action': 'copy', 'clip_id': 'first'})['clipboard'],
                       position=1)
    result = editor.apply(request)
    reopened = parse_script(result['script'])
    first_scene, second_scene = reopened.scenes
    assert second_scene.events[0].text == 'Незмінний текст.'
    if action == 'edit':
        assert first_scene.clips[0].gain_db == -6
    elif action == 'split':
        assert [c.duration for c in first_scene.clips] == [.5, .5]
        assert [c.trim_start for c in first_scene.clips] == [0, .5]
    elif action == 'join':
        assert len(first_scene.clips) == 1 and first_scene.clips[0].duration == 1
    elif action == 'crossfade':
        assert first_scene.clips[0].fade_out == first_scene.clips[1].fade_in == .25
        assert first_scene.clips[1].start == .25 and first_scene.minimum_duration == 1
    elif action in ('move', 'remove'):
        assert not first_scene.clips and first_scene.minimum_duration == 1
    elif action == 'duration':
        assert first_scene.minimum_duration == 3
    elif action == 'paste':
        assert len(first_scene.clips) == 2 and first_scene.clips[1].start == 1
    if action == 'move':
        assert len(second_scene.clips) == 1 and second_scene.clips[0] == first
    else:
        assert not second_scene.clips
    expected = [prefix]
    expected.extend(clip_directive(c) for c in first_scene.clips)
    if action in ('remove', 'move'):
        expected.append('[duration 1]')
    elif action == 'crossfade':
        expected.append('[duration 1.0]')
    elif action == 'duration':
        expected.append('[duration 3]')
    expected.extend(suffix)
    if action == 'move':
        expected.extend([clip_directive(first), ''])
    # For actions with unchanged clip lines use the original directive's
    # numeric spelling rather than demanding reserialization of unrelated lines.
    if action in ('duration', 'paste'):
        expected[1] = rows[1]
    # Parsed clips coerce numeric options to floats. Re-read serialized
    # directives separately rather than conflating spelling with line endings.
    actual_lines = result['script'].splitlines(keepends=True)
    assert len(actual_lines) == len(expected) - (action == 'move')
    assert all(line.endswith(sep) for line in actual_lines[:-1])
    if action == 'move':
        assert actual_lines[-1].endswith(sep)
    else:
        assert actual_lines[-1] == suffix[-1]
    assert [line.rstrip(sep) for line in actual_lines if line.startswith('# ')] == [suffix[0]]
    assert result['script'].startswith(prefix + sep)
    assert editor.original == script and source.read_bytes() == before
    assert (root / 'assets' / name).read_bytes() == before


@pytest.mark.parametrize('sep', SEPARATORS)
def test_edit_last_duration_preserves_unterminated_source_line(retained, sep):
    root, _, name = retained
    script = sep.join(['[output sample_rate=8000]', clip_directive(Clip('first', name)), '[duration 1]'])
    editor = ClipEditor(script, root)
    result = editor.apply({'action': 'duration', 'scene_id': 'scene-000001', 'minimum_duration': 3})
    assert result['script'] == script.removesuffix('[duration 1]') + '[duration 3]'
