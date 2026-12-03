"""Hold retained PCM across split/join preparation and final cancellation."""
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
    first = Clip('first', path.name, duration=(1000 if action == 'split' else 500)/rate)
    second = Clip('second', path.name, start=500/rate, trim_start=500/rate, duration=500/rate)
    rows = (first,) if action == 'split' else (first, second)
    editor = object.__new__(clips.ClipEditor)
    editor.root, editor.plan = root, SimpleNamespace(sample_rate=rate)
    editor.fingerprint, editor.newline = 'fixture', '\n'
    editor.lines = [clips.clip_directive(c)+'\n' for c in rows]
    editor.original = ''.join(editor.lines)
    editor._clip = lambda identity: (0, SimpleNamespace(clips=rows), next(c for c in rows if c.id == identity))
    editor._clip_line = lambda identity: next(i for i,c in enumerate(rows) if c.id == identity)
    def replace_lines(edits):
        lines = list(editor.lines)
        for start,end,replacement in sorted(edits, reverse=True):
            lines[start:end] = replacement
        return ''.join(lines)
    editor._replace = replace_lines
    request = dict(action=action, clip_id='first', other_id='second', split_at=500/rate)
    return editor, request


@pytest.mark.parametrize('action', ['split', 'join'])
@pytest.mark.parametrize('boundary', ['header', 'final'])
@pytest.mark.parametrize('mutation', ['replace', 'rewrite-restored-mtime'])
def test_source_change_refuses_edit(fixture, monkeypatch, action, boundary, mutation):
    root, path, _ = fixture
    editor, request = editor_for(fixture, action)
    original = path.read_bytes()
    state = dict(headers=0, prepared=False, attempted=False)
    real_info, real_replace = clips.audio.wav_info, editor._replace
    opened, real_open = [], jobs._open_payload_file
    @contextmanager
    def tracked(path):
        with real_open(path) as stream:
            opened.append(stream)
            yield stream
    def info(path):
        value = real_info(path)
        state['headers'] += 1
        return value
    def prepare(edits):
        value = real_replace(edits)
        state['prepared'] = True
        return value
    def cancelled():
        due = state['headers'] >= 1 if boundary == 'header' else state['prepared']
        if due and not state['attempted']:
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
    monkeypatch.setattr(clips.audio, 'wav_info', info)
    monkeypatch.setattr(editor, '_replace', prepare)
    with pytest.raises((RuntimeError, PermissionError)) as caught:
        editor.apply(request, cancelled=cancelled)
    assert state['attempted'] and opened and all(s.closed for s in opened)
    assert editor.original == ''.join(editor.lines)
    if isinstance(caught.value, PermissionError):
        assert os.name == 'nt' and path.read_bytes() == original
    else:
        assert 'changed' in str(caught.value).lower()
        assert path.read_bytes() != original


@pytest.mark.parametrize('action', ['split', 'join'])
def test_unchanged_source_edit_succeeds(fixture, monkeypatch, action):
    _, path, _ = fixture
    editor, request = editor_for(fixture, action)
    original = sha256(path.read_bytes()).digest()
    opened, real_open = [], jobs._open_payload_file
    @contextmanager
    def tracked(path):
        with real_open(path) as stream:
            opened.append(stream)
            yield stream
    monkeypatch.setattr(jobs, '_open_payload_file', tracked)
    result = editor.apply(request)
    assert result['script'].count('[clip ') == (2 if action == 'split' else 1)
    assert sha256(path.read_bytes()).digest() == original
    assert all(s.closed for s in opened)
