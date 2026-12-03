"""Clipboard admission must keep the existing Studio project/source scope."""
from dataclasses import replace
import struct
import wave

import pytest

from carr_library.audio.clips import ClipEditor, clip_directive, retain_pcm_asset
from carr_library.audio.models import Clip


@pytest.mark.parametrize('source_scope,destination_scope', [
    (None, None), ('project-a', 'project-a'), ('project-a', 'project-b'),
    ('project-a', None), (None, 'project-a'), ('source-one', 'source-two'),
])
@pytest.mark.parametrize('position', [0, .25, 2])
def test_shared_directory_does_not_authorize_another_project(
        tmp_path, monkeypatch, source_scope, destination_scope, position):
    root, source = tmp_path / 'audio', tmp_path / 'source.wav'
    root.mkdir()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 800, 'NONE', 'PCM'))
        stream.writeframes(struct.pack('<h', 1234) * 800)
    original = source.read_bytes()
    name, _ = retain_pcm_asset(source, root)
    clip = Clip('original', name)
    editor = ClipEditor('[output sample_rate=8000]\n' + clip_directive(clip), root,
                        scope=source_scope)
    clipboard = editor.apply({'action': 'copy', 'clip_id': clip.id})['clipboard']
    # A legitimate cut/edit/reopen changes the script fingerprint, not scope.
    script = '[output sample_rate=8000]\n[duration 3]'
    target = ClipEditor(script, root, scope=destination_scope)
    request = {'action': 'paste', 'scene_id': 'scene-000001',
               'position': position, 'clipboard': clipboard}
    if source_scope != destination_scope:
        def unexpected(*args, **kwargs):
            pytest.fail('A foreign clipboard reached the retained asset reader')
        monkeypatch.setattr(target, '_retained', unexpected)
        with pytest.raises(ValueError, match='this project'):
            target.apply(request)
        assert target.original == script
    else:
        result = target.apply(request)
        pasted = ClipEditor(result['script'], root, scope=destination_scope).plan.scenes[0].clips[0]
        assert pasted.id != clip.id
        assert replace(pasted, id=clip.id, start=clip.start) == clip
        assert pasted.start == position
    assert (root / 'assets' / name).read_bytes() == original
    assert source.read_bytes() == original
