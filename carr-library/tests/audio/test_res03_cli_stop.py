"""CLI cancellation at passive reads must not discard accepted production receipts."""
from contextlib import contextmanager
from types import SimpleNamespace as NS
import sys

import pytest
from carr_library.audio import book_cli as cli

A = 'a' * 32
B = 'b' * 32
C = 'c' * 32


@pytest.fixture
def scenario(monkeypatch):
    state = NS(stopped=False, at=None, calls=[], reports=[])

    def record(event):
        state.calls.append(event)
        if event == state.at:
            state.stopped = True

    class Plan:
        def __init__(self, identity):
            self.id = identity
            self.role = NS(voice='fixture:uk', language='uk')
            self.options = NS(mode='chapters')
            self.format = 'wav'
            self.sample_rate = 24000
            self.parts = tuple(NS(start=i, end=i + 1, label=str(i)) for i in range(3))

        @property
        def source(self):
            record('source:' + self.id)
            return dict(title='Тест', source_anchor=dict(workspace='w', edition='e', revision='r'),
                        source_topic=None, text='abc', warnings=[])

        @property
        def fingerprint(self):
            record('hash:' + self.id)
            return '0' * 64

        def job_id(self, index):
            record(f'part:{self.id}:{index}')
            return f'{self.id}:{index}'

    plans = {x: Plan(x) for x in (A, B)}

    class Item:
        def __init__(self, identity):
            self.identity = identity

        @property
        def plan_id(self):
            record('row:' + self.identity)
            return self.identity

    class Batch:
        id = C
        title = 'Batch'
        items = tuple(Item(i) for i in (A, B))

        @property
        def fingerprint(self):
            record('batch_hash')
            return '1' * 64

    batch = Batch()

    def load(identity):
        record('load:' + identity)
        return plans[identity]

    def select(items, **kwargs):
        record('select')
        return batch

    def saved(**kwargs):
        record('saved')
        return tuple(plans.values())

    def saved_batches(**kwargs):
        record('saved_batches')
        return (batch,)

    def load_batch(identity):
        record('load_batch')
        return batch

    def save(*args, **kwargs):
        record('commit')

    def receipt(kind):
        record(kind)
        return {'status': 'complete', 'parts': [{'id': A, 'accepted': True}]}

    def publications(*args, **kwargs):
        record('publications')
        def rows():
            for i in range(3):
                record(f'receipt:{i}')
                yield {'index': i}
        return rows()

    @contextmanager
    def cancellation():
        yield lambda: state.stopped

    def library(*args, **kwargs):
        record('library')
        return NS(root='fixture')

    def book_service(*args, **kwargs):
        record('books')
        return NS(load=load, saved=saved, _validate=lambda *a: record('validate'),
                  store=NS(save=save), close=lambda: record('close'), duration_publications=publications)

    def batch_service(*args):
        record('groups')
        return NS(load=load_batch, saved=saved_batches, run=lambda *a, **k: receipt('run'),
                  prepare=lambda *a, **k: receipt('prepare'), review=lambda *a, **k: receipt('review'))

    monkeypatch.setattr(cli, '_cancellation', cancellation)
    monkeypatch.setattr(cli, 'open_existing_library', library)
    monkeypatch.setattr(cli, 'BookAudioService', book_service)
    monkeypatch.setattr(cli, 'BookBatchService', batch_service)
    monkeypatch.setattr(cli, 'select_books', select)
    monkeypatch.setattr(cli, '_review', lambda batch, result: result)
    monkeypatch.setattr(cli, '_write', lambda value, stream=None: state.reports.append((stream, value)))

    def invoke(command, at=None, *, batches=False):
        state.at = at
        state.stopped = at == 'initial'
        args = dict(command=command, workspace='w', data_dir='fixture', ffmpeg=None)
        if command == 'batch':
            args.update(plans=[A, B], title='Batch')
        elif command == 'list':
            args['batches'] = batches
        else:
            args['identity'] = C if command in ('review', 'prepare', 'run') else A
        if command in ('review', 'prepare', 'run'):
            args.update(outputs=['fixture'], reviewed_sha256='0'*64, cancel_on_interrupt=False)
        if command == 'publications':
            args['part'] = 1
        monkeypatch.setattr(cli, '_parser', lambda: NS(parse_args=lambda argv: NS(**args)))
        return getattr(cli.main, '__wrapped__', cli.main)([])

    state.invoke = invoke
    return state


@pytest.mark.parametrize('point,forbidden', [('initial', 'library'), ('library', 'books'),
                                             ('books', 'groups'), ('groups', 'load:'+A)])
def test_stop_at_service_admission(scenario, point, forbidden):
    assert scenario.invoke('show', point) == 130
    assert forbidden not in scenario.calls
    assert scenario.reports[-1][1]['status'] == 'interrupted'


def test_batch_stops_before_next_load(scenario):
    assert scenario.invoke('batch', 'load:'+A) == 130
    assert 'load:'+B not in scenario.calls and 'select' not in scenario.calls


@pytest.mark.parametrize('point,forbidden', [('load:'+A, 'source:'+A), ('source:'+A, 'hash:'+A),
    ('hash:'+A, 'part:'+A+':1'), ('part:'+A+':1', 'part:'+A+':2'), ('part:'+A+':3', None)])
def test_show_stops_at_summary_boundary(scenario, point, forbidden):
    assert scenario.invoke('show', point) == 130
    if forbidden:
        assert forbidden not in scenario.calls
    assert scenario.reports[-1][0] is sys.stderr


@pytest.mark.parametrize('point,forbidden', [('saved', 'source:'+A), ('part:'+A+':1', 'part:'+A+':2'),
    ('part:'+A+':3', 'source:'+B)])
def test_list_stops_before_next_plan_or_part(scenario, point, forbidden):
    assert scenario.invoke('list', point) == 130
    assert forbidden not in scenario.calls


@pytest.mark.parametrize('point,forbidden', [('saved_batches', 'batch_hash'), ('batch_hash', 'row:'+A), ('row:'+A, 'row:'+B)])
def test_batch_list_stops_before_next_receipt(scenario, point, forbidden):
    assert scenario.invoke('list', point, batches=True) == 130
    assert forbidden not in scenario.calls


@pytest.mark.parametrize('command', ['review', 'prepare', 'run'])
def test_stop_after_batch_load_prevents_operation(scenario, command):
    assert scenario.invoke(command, 'load_batch') == 130
    assert command not in scenario.calls


@pytest.mark.parametrize('point,forbidden', [('publications', 'receipt:0'), ('receipt:0', 'receipt:1')])
def test_publication_listing_stops_before_next_receipt(scenario, point, forbidden):
    assert scenario.invoke('publications', point) == 130
    assert forbidden not in scenario.calls


def test_saved_batch_identity_retained_if_summary_interrupted(scenario):
    assert scenario.invoke('batch', 'commit') == 130
    report = scenario.reports[-1][1]
    assert report['saved_batch'] == C and report['candidate_batch'] == C
    assert 'source:'+A not in scenario.calls


@pytest.mark.parametrize('command', ['run', 'prepare'])
def test_completed_receipt_not_discarded_by_late_stop(scenario, command):
    assert scenario.invoke(command, command) == 0
    assert scenario.reports[-1][1]['parts'] == [{'id': A, 'accepted': True}]


@pytest.mark.parametrize('command', ['show', 'list', 'batch', 'publications'])
def test_successful_command_unchanged(scenario, command):
    assert scenario.invoke(command) == 0
    report = scenario.reports[-1][1]
    if command == 'show':
        assert [p['project'] for p in report['parts']] == [f'{A}:{i}' for i in range(1,4)]
    elif command == 'list':
        assert [p['id'] for p in report['plans']] == [A,B]
    elif command == 'batch':
        assert report['batch'] == C and [p['id'] for p in report['books']] == [A,B]
    else:
        assert report['receipts'] == [{'index': i} for i in range(3)]
