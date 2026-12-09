"""Passive paused journals and completion must not depend on Stop UI state."""
from contextlib import nullcontext
import json
from types import SimpleNamespace

import pytest
from carr_library.audio import book_batch, jobs


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    plan = SimpleNamespace(id='plan', parts=(1,), source={'title': 'Книга'}, job_id=lambda index: 'part')
    batch = SimpleNamespace(id='batch', fingerprint='batch-hash')
    review = SimpleNamespace(prepared=True, fingerprint='approval', books=(
        SimpleNamespace(output_parent=tmp_path, fingerprint='book-hash'),))
    service = object.__new__(book_batch.BookBatchService)
    service.load = lambda identity: batch
    service.plans = lambda batch, **kwargs: (plan,)
    service.review = lambda *args, **kwargs: review
    stopped = []
    result_items = [{'status': 'complete'}]
    def run(*args, **kwargs):
        if stopped == ['late']:
            stopped.append('stop')
        return result_items
    service.books = SimpleNamespace(library=SimpleNamespace(root=tmp_path), _stopping=lambda cb: cb(),
        run=run, _document=lambda *args: {}, managed=SimpleNamespace(paths=lambda identity: (
            tmp_path, tmp_path / 'project.json', tmp_path)))
    def check(cancelled, guard):
        if cancelled():
            raise InterruptedError('stop')
        guard()
    service._check = check
    monkeypatch.setattr(jobs, 'checked_directory', lambda path, **kwargs: path)
    monkeypatch.setattr(jobs, 'project_lock', lambda path: nullcontext())
    return SimpleNamespace(service=service, journal=tmp_path / 'render-journal.json',
        stopped=stopped, items=result_items, cancelled=lambda: 'stop' in stopped)


@pytest.mark.parametrize('state', ['paused', 'running', 'cancelled', 'failed', 'complete', 'unknown'])
def test_recorded_journal_state_is_not_verified(scenario, state):
    scenario.journal.write_text(json.dumps({'state': state}), encoding='utf-8')
    result = scenario.service.status('batch')
    assert result['books'][0]['parts'][0]['recorded_state'] == state
    assert result['verified_outputs'] is False


def test_paused_journal_without_project_is_unknown(scenario):
    scenario.journal.write_text('{"state":"paused"}', encoding='utf-8')
    scenario.service.books._document = lambda *args: None
    assert scenario.service.status('batch')['books'][0]['parts'][0]['recorded_state'] == 'unknown'


@pytest.mark.parametrize('late_stop', [False, True])
@pytest.mark.parametrize('action', ['pause', 'cancel', 'stale', None, 'raise'])
def test_completed_batch_does_not_consult_stop_action(scenario, late_stop, action):
    if late_stop:
        scenario.stopped.append('late')
    called = []
    def choice():
        called.append(True)
        if action == 'raise':
            raise RuntimeError('Stop UI is no longer available')
        return action
    result = scenario.service.run('batch', (), approval='approval', cancelled=scenario.cancelled, cancel_action=choice)
    assert result['status'] == 'complete'
    assert result['books'][0]['items'] == [{'status': 'complete'}]
    assert result['stored']['scan_completed'] is not late_stop
    assert called == []


@pytest.mark.parametrize('action, expected', [('pause', 'paused'), ('cancel', 'cancelled')])
def test_incomplete_batch_still_consults_stop_action(scenario, action, expected):
    scenario.items.clear()
    called = []
    def choice():
        called.append(True)
        return action
    result = scenario.service.run('batch', (), approval='approval', cancel_action=choice)
    assert result['status'] == expected
    assert called == [True]


def test_incomplete_batch_rejects_invalid_action(scenario):
    scenario.items.clear()
    with pytest.raises(ValueError, match='pause or cancel'):
        scenario.service.run('batch', (), approval='approval', cancel_action=lambda: 'stale')
