"""Keep PCM identity through late settlement of retained clip edits."""
from contextlib import contextmanager
from hashlib import sha256
import os
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import clips, jobs
from carr_library.audio.models import Clip


@pytest.fixture(params=[8000, 48000])
def fixture(tmp_path, request):
    rate = request.param
    assets = tmp_path / 'assets'
    assets.mkdir()
    path = assets / 'source.wav'
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, 1000, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x01' * 1000)
    return tmp_path, path, rate


def editor_for(fixture, action):
    root, path, rate = fixture
    original = Clip('first', path.name, duration=1000/rate)
    scene = SimpleNamespace(id='first-scene', clips=(original,), events=(), minimum_duration=1)
    other = SimpleNamespace(id='second-scene', clips=(), events=(), minimum_duration=1)
    editor = object.__new__(clips.ClipEditor)
    editor.root, editor.plan = root, SimpleNamespace(sample_rate=rate)
    editor.fingerprint, editor.newline = 'fixture', '\n'
    editor.lines = [clips.clip_directive(original)+'\n', '# Other\n', '[duration 1]\n']
    editor.original = ''.join(editor.lines)
    editor._clip = lambda identity: (0, scene, original)
    editor._clip_line = lambda identity: 0
    editor._scene = lambda identity: (0, scene) if identity == scene.id else (1, other)
    editor._append = lambda index, directive: (1, 1, [directive+'\n']) if index == 0 else (3, 3, [directive+'\n'])
    def replace_lines(edits):
        lines = list(editor.lines)
        for start,end,replacement in sorted(edits, reverse=True):
            lines[start:end] = replacement
        return ''.join(lines)
    editor._replace = replace_lines
    request = dict(action=action, clip_id=original.id, scene_id=other.id if action == 'move' else scene.id,
                   position=1, values={'gain_db': -6})
    if action == 'paste':
        request['clipboard'] = editor._copy(original, cancelled=lambda: False)
    return editor, request


ACTIONS = ['copy', 'cut', 'paste', 'edit', 'move']


@pytest.mark.parametrize('action', ACTIONS)
@pytest.mark.parametrize('mutation', ['replace', 'rewrite-restored-mtime'])
def test_late_source_change_refuses_edit(fixture, monkeypatch, action, mutation):
    root, path, _ = fixture
    editor, request = editor_for(fixture, action)
    original = path.read_bytes()
    state = dict(prepared=False, attempted=False)
    real_replace, real_copy = editor._replace, editor._copy
    opened, real_open = [], jobs._open_payload_file
    @contextmanager
    def tracked(path):
        with real_open(path) as stream:
            opened.append(stream)
            yield stream
    def prepare(edits):
        value = real_replace(edits)
        state['prepared'] = True
        return value
    def copied(*args, **kwargs):
        value = real_copy(*args, **kwargs)
        if action == 'copy':
            state['prepared'] = True
        return value
    def cancelled():
        if state['prepared'] and not state['attempted']:
            state['attempted'] = True
            before = path.stat()
            changed = original[:-2] + b'\x00\x00'
            if mutation == 'replace':
                staging = root / 'replacement.wav'
                staging.write_bytes(changed)
                os.replace(staging, path)
            else:
                path.write_bytes(changed)
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        return False
    monkeypatch.setattr(jobs, '_open_payload_file', tracked)
    monkeypatch.setattr(editor, '_replace', prepare)
    monkeypatch.setattr(editor, '_copy', copied)
    with pytest.raises((RuntimeError, PermissionError)) as caught:
        editor.apply(request, cancelled=cancelled)
    assert state['attempted'] and opened and all(s.closed for s in opened)
    assert editor.original == ''.join(editor.lines)
    if isinstance(caught.value, PermissionError):
        assert os.name == 'nt' and path.read_bytes() == original
    else:
        assert 'changed' in str(caught.value).lower()
        assert path.read_bytes() != original


@pytest.mark.parametrize('action', ACTIONS)
def test_unchanged_source_settles_without_source_change(fixture, action):
    _, path, _ = fixture
    editor, request = editor_for(fixture, action)
    original = sha256(path.read_bytes()).digest()
    result = editor.apply(request)
    if action == 'copy':
        assert 'script' not in result and result['clipboard'].clip.id == 'first'
    else:
        assert result['script'].count('[clip ') == {'cut': 0, 'paste': 2, 'edit': 1, 'move': 1}[action]
    if action == 'cut':
        assert result['clipboard'].clip.id == 'first'
    if action == 'edit':
        assert 'gain_db=-6' in result['script']
    assert sha256(path.read_bytes()).digest() == original
