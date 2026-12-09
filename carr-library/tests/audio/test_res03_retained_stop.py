"""Exercise cancellation at each retained book read or computation boundary."""
import hashlib
import json
import shutil
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from carr_library.audio import book_audio as module
from carr_library.audio import models, production

RUN = 'a' * 64
SOURCE = 'b' * 64
PLAN = {'source_sha256': SOURCE, 'input_kind': 'narration'}


@pytest.fixture
def context(tmp_path, monkeypatch):
    audio = tmp_path / 'audio'
    directory = audio / 'renders' / RUN
    directory.mkdir(parents=True)
    journal = audio / 'render-journal.json'
    stored = audio / ('plan-' + RUN + '.json')
    marker = directory / 'complete.json'
    journal.write_text(json.dumps({'schema_version': 1, 'state': 'complete',
                                   'run_key': RUN, 'source_sha256': SOURCE}))
    stored.write_text(json.dumps(PLAN))
    marker.write_text('{}')
    events = []
    control = {'stop': False, 'at': None}

    def hit(label):
        events.append(label)
        if control['at'] == label:
            control['stop'] = True

    def present(path):
        hit('probe-' + path.name)
        return path.exists()

    def read(path, *, limit):
        hit('read-' + path.name)
        return json.loads(path.read_text())

    def checked(path):
        hit('check-directory')
        assert path.is_dir()
        return path

    def digest(value):
        hit('digest-' + str(events.count('digest-1') + 1))
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()

    def project(index):
        hit('project')
        return SimpleNamespace(source_sha256=SOURCE, input_kind='narration', to_dict=lambda: PLAN)

    def job_id(index):
        hit('job-id')
        return 'c' * 32

    def cancelled():
        return control['stop']

    @contextmanager
    def reserve(*args, **kwargs):
        hit('reserve')
        yield SimpleNamespace(cancelled=cancelled)

    def verify(path, run_key, cancelled, **kwargs):
        hit('verify')
        return {'plan_sha256': hashlib.sha256(json.dumps(PLAN, sort_keys=True).encode()).hexdigest(),
                'source_sha256': SOURCE, 'input_kind': 'narration', 'run_key': RUN}

    def public(receipt, directory):
        hit('public')
        return dict(receipt, directory=str(directory))

    monkeypatch.setattr(module, 'optional_present', present)
    monkeypatch.setattr(module, 'read_json', read)
    monkeypatch.setattr(module, 'checked_directory', checked)
    monkeypatch.setattr(models, 'digest', digest)
    monkeypatch.setattr(production, '_verified_output', verify)
    monkeypatch.setattr(production, '_public_result', public)
    plan = SimpleNamespace(project=project, job_id=job_id)
    broker = SimpleNamespace(reserve=reserve)
    service = module.BookAudioService.__new__(module.BookAudioService)
    def run():
        return service._saved_completion(plan, 1, audio, broker=broker,
                                         cancelled=cancelled, source_guard=lambda: hit('guard'))
    return SimpleNamespace(run=run, control=control, events=events,
                           journal=journal, directory=directory, marker=marker, stored=stored)


@pytest.mark.parametrize('point', ['probe-render-journal.json', 'read-render-journal.json',
    'project', 'read-plan-' + RUN + '.json', 'digest-1', 'digest-2',
    'probe-' + RUN, 'check-directory', 'probe-complete.json', 'job-id', 'public'])
def test_stops_before_next_boundary(context, point):
    context.control['at'] = point
    with pytest.raises(InterruptedError):
        context.run()
    assert context.events[-1] == point


def test_pre_cancel_has_no_io(context):
    context.control['stop'] = True
    with pytest.raises(InterruptedError):
        context.run()
    assert context.events == []


@pytest.mark.parametrize(('point','missing'), [('probe-render-journal.json','journal'),
    ('probe-complete.json','marker'), ('probe-' + RUN,'directory')])
def test_stop_wins_over_missing_state(context, point, missing):
    path = getattr(context, missing)
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    context.control['at'] = point
    with pytest.raises(InterruptedError):
        context.run()
    assert context.events[-1] == point


@pytest.mark.parametrize('missing',['journal','marker','directory'])
def test_missing_without_stop_is_cache_miss(context, missing):
    path = getattr(context, missing)
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    assert context.run() is None
    assert 'reserve' not in context.events


def test_valid_receipt_is_reused(context):
    result = context.run()
    assert result['run_key'] == RUN
    assert result['directory'] == str(context.directory)
    assert context.events.count('verify') == 1


def test_malformed_state_still_fails(context):
    context.journal.write_text('[]')
    with pytest.raises(ValueError):
        context.run()
    assert 'reserve' not in context.events


def test_mismatched_typed_plan_still_fails(context):
    context.stored.write_text('{}')
    with pytest.raises(ValueError):
        context.run()
    assert 'reserve' not in context.events


def test_incomplete_state_still_cache_miss(context):
    context.journal.write_text(json.dumps({'state': 'rendering'}))
    assert context.run() is None
    assert context.events == ['probe-render-journal.json', 'read-render-journal.json']


@pytest.mark.parametrize('point', ['reserve','verify'])
def test_existing_resource_cancellation_preserved(context, point):
    context.control['at'] = point
    with pytest.raises(InterruptedError):
        context.run()
    assert context.events[-1] == point
