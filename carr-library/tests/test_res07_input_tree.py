"""Portable retained input geometry and cooperative definition verification."""
from hashlib import sha256
import json
from pathlib import Path

import pytest
from carr_library import transcription_state as state
from carr_library.transcription_receipt import DEFAULT_SETTINGS


def definition(*entries):
    rows, origins = [], []
    for root, relative in entries:
        row = dict(path=f'inputs/{root}/{relative}', root=f'inputs/{root}',
                   relative=relative, bytes=1, sha256=sha256(b'x').hexdigest())
        rows.append(row)
        origins.append(dict(row, path=f'/synthetic/{root}/{relative}', root=f'/synthetic/{root}'))
    return dict(schema=state.SCHEMA, id='a'*32, title='Синтетичний запис',
                created='2026-11-30T00:00:00+00:00', settings=dict(DEFAULT_SETTINGS),
                runtime_manifest_sha256='b'*64, model_sha256='c'*64,
                inputs=rows, source_provenance=origins)


@pytest.mark.parametrize('left,right', [
    ('part.wav', 'part.wav/child.mp3'),
    ('PART.WAV', 'part.wav/child.mp3'),
    ('café.wav', 'cafe\u0301.wav/child.mp3'),
    ('a/part.wav', 'a/part.wav/child.wav'),
    ('a/b/part.wav', 'a/B/part.wav/child.wav'),
    ('Case/a.wav', 'case/b.wav'),
    ('café/a.wav', 'cafe\u0301/b.wav'),
    ('тема/Розділ/a.wav', 'тема/розділ/b.wav'),
])
@pytest.mark.parametrize('reverse', [False, True])
def test_ambiguous_tree_rejected(left, right, reverse):
    entries = [('root-0', left), ('root-0', right)]
    if reverse:
        entries.reverse()
    with pytest.raises(ValueError, match='collide|ambiguous'):
        state.validate_definition(definition(*entries))


@pytest.mark.parametrize('entries', [
    [('root-0', 'Case/a.wav'), ('root-0', 'Case/b.MP3')],
    [('root-0', 'part.wav'), ('root-1', 'part.wav/child.mp3')],
    [('root-0', 'café/a.wav'), ('root-1', 'cafe\u0301/b.wav')],
    [('root-0', 'a.wav'), ('root-0', 'a.wav-extra/b.wav')],
    [('root-0', 'тема/a.wav'), ('root-0', 'тема/sub/b.wav')],
])
def test_valid_tree_preserves_exact_spelling(entries):
    value = definition(*entries)
    assert state.validate_definition(value) is value


@pytest.mark.parametrize('left,right', [('x.wav', 'x.wav'), ('X.WAV', 'x.wav'),
                                        ('café.wav', 'cafe\u0301.wav')])
def test_existing_duplicate_policy_retained(left, right):
    with pytest.raises(ValueError, match='Duplicate'):
        state.validate_definition(definition(('root-0', left), ('root-0', right)))


def test_cancelled_definition_does_not_validate_settings(monkeypatch):
    def forbidden(*args):
        pytest.fail('cancelled validation must not inspect settings')
    monkeypatch.setattr(state, 'validate_settings', forbidden)
    with pytest.raises(InterruptedError):
        state.validate_definition(definition(('root-0','a.wav')), cancelled=lambda: True)


def test_cancelled_definition_stops_between_rows(monkeypatch):
    from carr_library.reader import narration
    original = narration._original_path
    visits = []
    def inspect(path):
        visits.append(path)
        return original(path)
    monkeypatch.setattr(narration, '_original_path', inspect)
    value = definition(*[('root-0', f'{i}.wav') for i in range(5)])
    with pytest.raises(InterruptedError):
        state.validate_definition(value, cancelled=lambda: len(visits) >= 2)
    assert len(visits) == 2


@pytest.fixture
def job(tmp_path):
    value = definition(('root-0','тема/a.wav'))
    root = tmp_path / value['id']
    target = root / value['inputs'][0]['path']
    target.parent.mkdir(parents=True)
    target.write_bytes(b'x')
    (root/'job.json').write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    return root, value


def test_read_definition_real_bytes(job):
    root, value = job
    assert state.read_definition(root) == value


@pytest.mark.parametrize('phase', ['directory', 'snapshot', 'regular', 'input_hash', 'definition_hash'])
def test_read_definition_cancelled_at_boundary(job, monkeypatch, phase):
    root, _ = job
    stop = False
    calls = []
    def wrap(name):
        original = getattr(state, name)
        def call(*args, **kwargs):
            nonlocal stop
            result = original(*args, **kwargs)
            if name == 'digest_file':
                tag = 'definition_hash' if Path(args[0]).name == 'job.json' else 'input_hash'
            else:
                tag = {'checked_directory':'directory', '_read_json_snapshot':'snapshot', 'regular':'regular'}[name]
            calls.append(tag)
            if tag == phase:
                stop = True
            return result
        monkeypatch.setattr(state, name, call)
    for name in ('checked_directory', '_read_json_snapshot', 'regular', 'digest_file'):
        wrap(name)
    with pytest.raises(InterruptedError):
        state.read_definition(root, cancelled=lambda: stop)
    assert calls[-1] == phase


def test_read_definition_pre_cancel_before_io(job, monkeypatch):
    def forbidden(*args):
        pytest.fail('cancelled read must not open job directory')
    monkeypatch.setattr(state, 'checked_directory', forbidden)
    with pytest.raises(InterruptedError):
        state.read_definition(job[0], cancelled=lambda: True)
