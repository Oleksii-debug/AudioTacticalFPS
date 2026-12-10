"""Whole-attempt cooperative deadline, not model or acoustic qualification."""
import json
from dataclasses import replace
from threading import Event

import pytest

from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.operations.policy_backup import decode_policy
from carr_library.operations.thermal import ThermalPolicy
from carr_library.ui.operations_dialog import policy_fields, policy_from_fields
from carr_library.ui.operations_labels import task_text


@pytest.mark.parametrize('bad', [-1, 86401, True, 1.5, '10', None])
def test_invalid_deadline(bad):
    with pytest.raises(ValueError):
        ResourceLimits(production_seconds=bad)


def test_portable_deadline_coexists_with_thermal_and_legacy(tmp_path):
    old = ResourceLimits()
    assert 'production_seconds' not in old.to_dict()
    policy = replace(old, production_seconds=60,
                     thermal=ThermalPolicy('GPU-01234567-89ab-cdef-0123-456789abcdef', 78))
    assert decode_policy(json.dumps({'schema': 'carr-resource-policy/1',
                                    'limits': policy.to_dict()})) == policy
    assert policy_from_fields(**policy_fields(policy), previous=policy) == policy
    fields = policy_fields(policy)
    fields.pop('production_seconds')
    assert policy_from_fields(**fields, previous=policy) == policy
    fields['production_seconds'] = 0
    assert policy_from_fields(**fields, previous=policy) == replace(policy, production_seconds=0)
    broker = ResourceBroker(tmp_path / 'broker', limits=old)
    broker.configure(policy)
    assert ResourceBroker(tmp_path / 'broker').limits == policy
    label = 'Whole audio production time limit in seconds (0 disables)'
    assert task_text('uk', label) != label


def test_preflight_consumes_deadline_before_any_project_publication(tmp_path, monkeypatch):
    clock = [100.]
    monkeypatch.setattr(production, '_production_clock', lambda: clock[0])
    broker = ResourceBroker(tmp_path / 'broker', limits=ResourceLimits(production_seconds=5))
    plan = production.parse_script('Narrator: Test.')
    def source_guard():
        clock[0] = 105.
    project = tmp_path / 'project'
    with pytest.raises(RenderCancelled):
        production.render_project(plan, project, engine=object_with_synth(), ffmpeg=None,
                                  broker=broker, source_guard=source_guard)
    assert not project.exists()
    assert broker.snapshot()['leases'] == []


def object_with_synth():
    class Engine:
        def synthesize(self, *args, **kwargs):
            pytest.fail('synthetic engine must not be invoked')
    return Engine()


@pytest.mark.parametrize('disabled', [False, True])
def test_admission_and_final_pure_query_share_original_deadline(tmp_path, monkeypatch, disabled):
    from carr_library.operations import ResourceRequest
    from carr_library.operations import admission
    clock = [100.]
    monkeypatch.setattr(production, '_production_clock', lambda: clock[0])
    broker = ResourceBroker(tmp_path / 'broker', limits=ResourceLimits(
        production_seconds=0 if disabled else 5))
    stop = Event()
    observer_calls = []
    def observer():
        observer_calls.append(True)
        return stop.is_set()
    def request(*args, **kwargs):
        clock[0] = 104.
        return ResourceRequest()
    monkeypatch.setattr(admission, 'production_request', request)
    def render(plan, root, **kwargs):
        assert not kwargs['cancelled']()
        before = len(observer_calls)
        assert not kwargs['content_cancelled']()
        clock[0] = 105.
        assert bool(kwargs['content_cancelled']()) is not disabled
        assert len(observer_calls) == before
        assert bool(kwargs['cancelled']()) is not disabled
        if not disabled:
            raise RenderCancelled('deadline')
        return 'finished'
    monkeypatch.setattr(production, '_render_locked', render)
    args = (production.parse_script('Narrator: Test.'), tmp_path / 'project')
    options = dict(engine=object_with_synth(), ffmpeg=None, broker=broker,
                   cancelled=observer, content_cancelled=stop.is_set)
    if disabled:
        assert production.render_project(*args, **options) == 'finished'
    else:
        with pytest.raises(RenderCancelled):
            production.render_project(*args, **options)
    assert broker.snapshot()['leases'] == []
