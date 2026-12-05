"""Revalidate all captured Studio rows after the final Stop probe."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
from carr_library.assistant.studio_handoff import current_studio_result, studio_results


def report():
    return SimpleNamespace(id='a'*32, status='complete', completed=3, total=3,
        results=({'production_plan': {'title': 'Перша'}, 'rendered': False},
                 {'voices': []},
                 {'production_plan': {'title': 'Друга'}, 'rendered': False}))


class Service:
    def __init__(self):
        self.report = report()
        self.reads = []

    def get(self, identity):
        self.reads.append(identity)
        return deepcopy(self.report)


def mutate(service, change):
    if change == 'selected':
        service.report.results[0]['production_plan']['title'] = 'Changed'
    elif change == 'sibling':
        service.report.results[2]['production_plan']['title'] = 'Changed'
    elif change == 'attention':
        service.report.status = 'attention'
    elif change == 'incomplete':
        service.report.completed = 2
    elif change == 'other-job':
        service.report.id = 'b'*32
    elif change == 'typed-value':
        service.report.results[0]['rendered'] = 0
    else:
        raise AssertionError(change)


@pytest.mark.parametrize('change', ['selected', 'sibling', 'attention',
                                    'incomplete', 'other-job', 'typed-value'])
def test_false_stop_probe_cannot_accept_stale_job(change):
    service = Service()
    captured = studio_results(service.report)
    probes = 0

    def stopped():
        nonlocal probes
        probes += 1
        if probes == 2:
            mutate(service, change)
        return False

    with pytest.raises(ValueError, match='changed or needs attention'):
        current_studio_result(service, captured, 0, cancelled=stopped)
    assert probes == 2
    assert service.reads == ['a'*32, 'a'*32]


@pytest.mark.parametrize('selected, index', [(0, 0), (1, 2)])
def test_unchanged_selection_is_exact_and_detached(selected, index):
    service = Service()
    captured = studio_results(service.report)
    assert [row[0] for row in captured] == [1, 3]
    before = deepcopy(service.report.results)
    row = current_studio_result(service, captured, selected)
    assert row == before[index]
    row['production_plan']['title'] = 'Private edit'
    assert service.report.results == before
    assert studio_results(service.report) == captured


@pytest.mark.parametrize('stop_at', [1, 2])
def test_stop_refuses_without_further_reads(stop_at):
    service = Service()
    captured = studio_results(service.report)
    probes = 0

    def stopped():
        nonlocal probes
        probes += 1
        return probes == stop_at

    with pytest.raises(InterruptedError, match='stopped'):
        current_studio_result(service, captured, 0, cancelled=stopped)
    assert probes == stop_at
    assert len(service.reads) == stop_at - 1


@pytest.mark.parametrize('selected', [-1, 2, True, 0.0])
def test_invalid_selection_never_reads_job(selected):
    service = Service()
    with pytest.raises(ValueError, match='Choose a completed audio plan'):
        current_studio_result(service, studio_results(service.report), selected)
    assert service.reads == []


def test_already_changed_job_is_rejected_without_second_read():
    service = Service()
    captured = studio_results(service.report)
    mutate(service, 'sibling')
    with pytest.raises(ValueError, match='changed or needs attention'):
        current_studio_result(service, captured, 0)
    assert service.reads == ['a'*32]
