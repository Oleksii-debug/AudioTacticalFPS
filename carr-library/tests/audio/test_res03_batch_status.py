"""Synthetic status boundaries, not renderer or native UI qualification."""
import json
from types import SimpleNamespace

import pytest
from carr_library.audio import book_batch, jobs
from carr_library import backup_files


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    events = []
    stop = set()
    plans = tuple(SimpleNamespace(id=str(i), parts=(1,), source={'title': 'Книга ' + str(i)},
                  job_id=lambda index, i=i: str(i)) for i in range(2))
    batch = SimpleNamespace(id='batch', items=tuple(SimpleNamespace(plan_id=p.id) for p in plans))
    def observe(name, value):
        events.append(name)
        return value
    def load(identity):
        return observe('plan-' + identity, plans[int(identity)])
    def paths(identity):
        return observe('paths-' + identity, (tmp_path, tmp_path / identity / 'project.json', tmp_path / identity))
    def document(plan, index):
        return observe('doc-' + plan.id, {} if (tmp_path / plan.id / 'project.json').exists() else None)
    def journal_present(path):
        return observe('exists-' + path.parent.name, path.exists())
    def read(path, *, limit):
        with path.open('rb') as stream:
            data = stream.read(limit + 1)
        assert len(data) <= limit
        return observe('journal-' + path.parent.name, json.loads(data))
    service = object.__new__(book_batch.BookBatchService)
    service.books = SimpleNamespace(load=load, _document=document, managed=SimpleNamespace(paths=paths))
    service._scope = lambda batch: observe('scope', None)
    service.load = lambda identity: observe('batch', batch)
    monkeypatch.setattr(book_batch, 'validate_plans', lambda batch, plans: observe('validate', plans))
    monkeypatch.setattr(backup_files, 'optional_present', journal_present)
    monkeypatch.setattr(jobs, 'read_json', read)
    def write(i, value, *, present=True, journal=True):
        folder = tmp_path / str(i)
        folder.mkdir(exist_ok=True)
        if present:
            (folder / 'project.json').write_text('{}')
        if journal:
            (folder / 'render-journal.json').write_text(json.dumps(value))
    write(0, {'state': 'complete'})
    # Second plan is deliberately unprepared.
    return SimpleNamespace(service=service, batch=batch, events=events, write=write,
                           cancelled=lambda: bool(stop.intersection(events)), stop=stop)


@pytest.mark.parametrize('point', ['batch', 'scope', 'plan-0', 'plan-1', 'validate',
                                    'doc-0', 'paths-0', 'exists-0', 'journal-0',
                                    'doc-1', 'paths-1', 'exists-1'])
def test_stop_at_each_status_boundary(scenario, point):
    scenario.stop.add(point)
    with pytest.raises(InterruptedError):
        scenario.service.status('batch', cancelled=scenario.cancelled)
    assert scenario.events[-1] == point


def test_pre_cancel_has_no_io(scenario):
    with pytest.raises(InterruptedError):
        scenario.service.status('batch', cancelled=lambda: True)
    assert scenario.events == []


@pytest.mark.parametrize('value', [None, [], 'complete', 1, True, {'state': []}, {'state': True},
                                  {'state': 'future'}, {}, {'state': 'complete'}])
def test_existing_journal_without_project_is_unknown(scenario, value):
    scenario.write(1, value, present=False)
    result = scenario.service.status('batch')
    assert result['books'][1]['parts'][0]['recorded_state'] == 'unknown'
    assert result['verified_outputs'] is False


@pytest.mark.parametrize('value', [None, [], 'complete', 1, True, {'state': []}, {'state': True}, {}])
def test_present_project_with_malformed_journal_is_unknown(scenario, value):
    scenario.write(1, value)
    result = scenario.service.status('batch')
    assert result['books'][1]['parts'][0]['recorded_state'] == 'unknown'


@pytest.mark.parametrize('value', ['prepared', 'running', 'paused', 'cancelled', 'failed', 'complete', 'unknown'])
def test_recorded_states_remain_unverified(scenario, value):
    scenario.write(1, {'state': value})
    result = scenario.service.status('batch')
    assert result['books'][0]['parts'][0]['recorded_state'] == 'complete'
    assert result['books'][1]['parts'][0]['recorded_state'] == value
    assert result['verified_outputs'] is False


def test_missing_journal_is_distinct_from_corrupt_journal(scenario):
    result = scenario.service.status('batch')
    assert result['books'][1]['parts'][0]['recorded_state'] == 'not-prepared'
    scenario.write(1, None, journal=False)
    result = scenario.service.status('batch')
    assert result['books'][1]['parts'][0]['recorded_state'] == 'prepared'


@pytest.mark.parametrize('state', ['complete', 'paused', 'failed'])
def test_stop_after_final_journal_read(scenario, state):
    scenario.write(1, {'state': state})
    scenario.stop.add('journal-1')
    with pytest.raises(InterruptedError):
        scenario.service.status('batch', cancelled=scenario.cancelled)
    assert scenario.events[-1] == 'journal-1'
