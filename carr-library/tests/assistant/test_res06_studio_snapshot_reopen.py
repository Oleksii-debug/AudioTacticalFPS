"""Exercise the complete read-only saved-scene handoff on synthetic rows."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
from carr_library.assistant.studio_handoff import current_studio_result, studio_results


def report():
    rows = ({'production_plan': {'title': 'Діалог / Dialogue', 'scenes': [
        {'lines': [{'text': 'Привіт', 'voice': 'local:one', 'pause': 0.25}],
         'background': 'synthetic.wav'}]}, 'studio_defaults': {'language': 'uk'}, 'rendered': False},
        {'voices': ['local:one']},
        {'production_plan': {'title': 'Outro', 'scenes': []}, 'rendered': False})
    return SimpleNamespace(id='a'*32, status='complete', completed=3, total=3, results=rows)


class ReadOnlyService:
    def __init__(self, *reports):
        self.reports = iter(reports)
        self.reads = []

    def get(self, identity):
        self.reads.append(identity)
        return deepcopy(next(self.reports))


@pytest.mark.parametrize('status', ['queued', 'running', 'paused', 'attention', 'failed', 'cancelled'])
def test_noncomplete_reports_never_offer_scene(status):
    saved = report()
    saved.status = status
    assert studio_results(saved) == ()


@pytest.mark.parametrize('completed,total,count', [(2,3,3), (3,3,2), (3,3,4), (0,0,1)])
def test_inconsistent_completion_never_offers_scene(completed, total, count):
    saved = report()
    saved.completed, saved.total = completed, total
    saved.results = (saved.results * 2)[:count]
    assert studio_results(saved) == ()


@pytest.mark.parametrize('change', ['voice', 'pause', 'background', 'language', 'other-scene', 'job', 'row-order', 'removed-plan'])
def test_second_durable_read_cannot_reopen_changed_scene(change):
    first = report()
    later = deepcopy(first)
    row = later.results[0]
    scene = row['production_plan']['scenes'][0]
    if change == 'voice':
        scene['lines'][0]['voice'] = 'local:other'
    elif change == 'pause':
        scene['lines'][0]['pause'] = 1.0
    elif change == 'background':
        scene['background'] = 'replacement.wav'
    elif change == 'language':
        row['studio_defaults']['language'] = 'en'
    elif change == 'other-scene':
        later.results[2]['production_plan']['title'] = 'Changed outro'
    elif change == 'job':
        later.id = 'b'*32
    elif change == 'row-order':
        later.results = tuple(reversed(later.results))
    else:
        del row['production_plan']
    captured = studio_results(first)
    service = ReadOnlyService(first, later)
    with pytest.raises(ValueError, match='changed or needs attention'):
        current_studio_result(service, captured, 0)
    assert service.reads == [first.id, first.id]
    assert studio_results(first) == captured


@pytest.mark.parametrize('selected', [0, 1])
def test_manual_edit_then_reopen_does_not_change_persisted_scene(selected):
    saved = report()
    captured = studio_results(saved)
    expected = deepcopy(saved.results[(0, 2)[selected]])
    service = ReadOnlyService(saved, saved, saved, saved)
    editable = current_studio_result(service, captured, selected)
    assert editable == expected
    editable['production_plan']['title'] = 'Manual edit'
    editable['production_plan']['scenes'].append({'lines': []})
    assert current_studio_result(service, captured, selected) == expected
    assert studio_results(saved) == captured
    assert service.reads == [saved.id]*4
