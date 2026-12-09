"""Stable parser-assigned clip IDs through actual Studio editor operations."""
from dataclasses import replace
import struct
import wave

import pytest

from carr_library.audio.clips import ClipEditor, clip_directive, retain_pcm_asset


@pytest.mark.parametrize('ending', ['\n', '\r\n', '\u2028'])
@pytest.mark.parametrize('action', [
    'edit', 'split', 'remove', 'cut', 'join', 'reverse-join',
    'move', 'crossfade', 'explicit-only',
])
def test_implicit_ids_survive_montage(tmp_path, ending, action):
    root, source = tmp_path / 'audio', tmp_path / 'source.wav'
    root.mkdir()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 32000, 'NONE', 'PCM'))
        stream.writeframes(struct.pack('<h', 1234) * 32000)
    original = source.read_bytes()
    name, _ = retain_pcm_asset(source, root)
    pair = [f'[clip {name} start=0 trim_start=0 duration=1]',
            f'[clip {name} start=1 trim_start=1 duration=1]']
    if action == 'reverse-join':
        pair.reverse()
    script = ending.join([
        '[output sample_rate=8000]', '# First', 'Narrator: text',
        *pair, f'[clip {name} id=explicit start=3 duration=.5]',
        'Narrator: after', '# Later', f'[clip {name} duration=.5]',
        'Narrator: final',
    ])
    editor = ClipEditor(script, root)
    first, second, explicit = editor.plan.scenes[0].clips
    later = editor.plan.scenes[1].clips[0]
    request = {'action': action, 'clip_id': first.id}
    if action == 'edit':
        request['values'] = {'gain_db': -6}
    elif action == 'split':
        request['split_at'] = .5
    elif action in ('join', 'reverse-join'):
        request.update(action='join', other_id=second.id)
    elif action == 'move':
        request['scene_id'] = editor.plan.scenes[1].id
    elif action == 'crossfade':
        request.update(other_id=second.id, crossfade_seconds=.25)
    elif action == 'explicit-only':
        request.update(action='edit', clip_id=explicit.id, values={'gain_db': -6})
    result = editor.apply(request)
    actual = ClipEditor(result['script'], root).plan
    ids = [[clip.id for clip in scene.clips] for scene in actual.scenes]
    if action == 'split':
        assert result['clip_id'] not in {first.id, second.id, explicit.id, later.id}
        assert ids == [[first.id, result['clip_id'], second.id, explicit.id], [later.id]]
    elif action in ('remove', 'cut'):
        assert ids == [[second.id, explicit.id], [later.id]]
    elif action in ('join', 'reverse-join'):
        retained = second if action == 'reverse-join' else first
        assert result['clip_id'] == retained.id
        assert ids == [[retained.id, explicit.id], [later.id]]
    elif action == 'move':
        assert ids == [[second.id, explicit.id], [later.id, first.id]]
    else:
        assert ids == [[first.id, second.id, explicit.id], [later.id]]
    assert 'Narrator: text' + ending in result['script']
    assert 'Narrator: after' + ending in result['script']
    if action in ('edit', 'split', 'crossfade', 'explicit-only'):
        assert [[e.id for e in s.events] for s in actual.scenes] == [
            [e.id for e in s.events] for s in editor.plan.scenes]
        assert result['script'].split('# Later', 1)[1] == script.split('# Later', 1)[1]
    assert source.read_bytes() == original
    assert (root / 'assets' / name).read_bytes() == original


def test_rewrite_never_strips_id_like_text_from_quoted_asset(tmp_path):
    script = "[clip 'first id=clip-event-00000001.wav']\n[clip second.wav]\n"
    editor = ClipEditor(script, tmp_path)
    first, second = editor.plan.scenes[0].clips
    changed = replace(first, gain_db=-6)
    result = editor._replace([(0, 1, [clip_directive(changed) + '\n'])])
    actual = ClipEditor(result, tmp_path).plan.scenes[0].clips
    assert actual == (changed, second)
