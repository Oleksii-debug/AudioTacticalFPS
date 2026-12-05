from types import SimpleNamespace
import copy

import pytest

from carr_library.assistant.studio_handoff import current_studio_result, studio_results


def report(*rows, identity='job-a', status='complete', completed=None, total=None):
    return SimpleNamespace(id=identity, status=status, results=rows,
                           completed=len(rows) if completed is None else completed,
                           total=len(rows) if total is None else total)


def result():
    return {'production_plan': {'original_script': 'Привіт\r\nHello\fNext',
                                'export_stems': True},
            'studio_defaults': {'voice': 'local:a', 'language': 'uk'}, 'rendered': False}


class Service:
    def __init__(self, value):
        self.value = value
        self.reads = []

    def get(self, identity):
        self.reads.append(identity)
        return self.value


@pytest.mark.parametrize('status', ['queued', 'running', 'paused', 'cancelled', 'failed', 'attention'])
def test_incomplete_states_are_never_offered(status):
    assert studio_results(report(result(), status=status)) == ()


@pytest.mark.parametrize('counts', [(0, 1), (1, 2), (2, 2)])
def test_inconsistent_completed_counts_are_not_offered(counts):
    assert studio_results(report(result(), completed=counts[0], total=counts[1])) == ()


def test_reopen_reads_same_job_and_returns_detached_exact_copy():
    row = result()
    captured = studio_results(report({'voices': []}, row))
    assert captured[0][:2] == (2, 'job-a')
    service = Service(report({'voices': []}, copy.deepcopy(row)))
    reopened = current_studio_result(service, captured, 0)
    # The successful route re-reads after the final Stop probe.
    assert service.reads == ['job-a', 'job-a']
    assert reopened == row
    reopened['production_plan']['original_script'] = 'edited'
    assert row['production_plan']['original_script'] == 'Привіт\r\nHello\fNext'
    assert current_studio_result(service, captured, 0) == row


@pytest.mark.parametrize('change', ['text', 'voice', 'language', 'boolean', 'identity', 'status', 'removed', 'extra-plan', 'order'])
def test_reject_stale_or_replaced_result(change):
    row = result()
    captured = studio_results(report({'voices': []}, row))
    changed = copy.deepcopy(row)
    current = report({'voices': []}, changed)
    if change == 'text':
        changed['production_plan']['original_script'] = 'new text'
    elif change == 'voice':
        changed['studio_defaults']['voice'] = 'local:b'
    elif change == 'language':
        changed['studio_defaults']['language'] = 'en'
    elif change == 'boolean':
        changed['production_plan']['export_stems'] = 1
    elif change == 'identity':
        current.id = 'job-b'
    elif change == 'status':
        current.status = 'attention'
    elif change == 'removed':
        current = report({'voices': []})
    elif change == 'extra-plan':
        current = report({'voices': []}, changed, result())
    elif change == 'order':
        current = report(changed, {'voices': []})
    with pytest.raises(ValueError, match='changed or needs attention'):
        current_studio_result(Service(current), captured, 0)


def test_snapshot_is_not_changed_by_mutation_of_report():
    row = result()
    value = report(row)
    captured = studio_results(value)
    row['studio_defaults']['voice'] = 'changed'
    with pytest.raises(ValueError, match='changed or needs attention'):
        current_studio_result(Service(value), captured, 0)


@pytest.mark.parametrize('index', [-1, 1, True, None])
def test_invalid_selection_does_not_read_checkpoint(index):
    value = report(result())
    service = Service(value)
    with pytest.raises(ValueError, match='Choose'):
        current_studio_result(service, studio_results(value), index)
    assert service.reads == []


@pytest.mark.parametrize('after_read', [False, True])
def test_cancellation_before_and_after_read(after_read):
    value = report(result())
    service = Service(value)
    with pytest.raises(InterruptedError):
        current_studio_result(service, studio_results(value), 0,
                              cancelled=lambda: bool(service.reads) if after_read else True)
    assert service.reads == (['job-a'] if after_read else [])


def test_legacy_plan_without_defaults_remains_supported():
    row = {'production_plan': {'original_script': 'legacy'}, 'rendered': False}
    value = report(row)
    assert current_studio_result(Service(value), studio_results(value), 0) == row


def test_non_audio_results_do_not_create_studio_actions():
    assert studio_results(report({'voices': []}, {'script': 'untyped'})) == ()
