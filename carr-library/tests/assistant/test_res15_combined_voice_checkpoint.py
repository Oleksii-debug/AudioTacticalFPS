"""Combined local registry, typed plan and inert checkpoint contracts."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from carr_library.assistant.models import Plan, Scope, canonical
from carr_library.assistant.local_tools import execute, validate_admission
from carr_library.assistant.validation import validate_arguments, validate_state_document


def approved_plan():
    scope = Scope(max_steps=1, max_files=1, max_seconds=.25, max_bytes=1024**2)
    return Plan.from_dict({'steps': [{'tool': 'voice.list', 'arguments': {'limit': 1}}]}, scope=scope)


def saved(plan, tmp_path, result=None):
    status = 'queued' if result is None else 'complete'
    step_status = 'pending' if result is None else 'complete'
    return {'schema': 'carr-assistant-job/1', 'id': 'e'*32,
            'data_dir': str(tmp_path / 'private'), 'plan': plan.to_dict(),
            'plan_sha256': plan.digest, 'created': '2026-11-30T12:00:00+00:00',
            'updated': '2026-11-30T12:00:00+00:00', 'status': status,
            'message': '', 'workspace': None,
            'steps': [{'status': step_status, 'intent': {}, 'result': result, 'message': ''}]}


def reopen(record):
    return validate_state_document(record['id'] + '.json', canonical(record))


@pytest.mark.parametrize('count', [0, 257, 646, 1024])
def test_approved_registry_to_inert_checkpoint(tmp_path, count):
    plan = approved_plan()
    step = plan.steps[0]
    languages = [f'x-{i}' for i in range(count)]
    calls = []
    def inventory(**kwargs):
        calls.append('inventory')
        return iter([SimpleNamespace(id='fixture:local', name='Контроль', languages=languages)])
    service = SimpleNamespace(production=SimpleNamespace(voices=inventory))
    validate_arguments(step)
    assert reopen(saved(plan, tmp_path))['steps'][0]['status'] == 'pending'
    validate_admission(service, step, plan.scope)
    assert not calls
    result = execute(service, step, plan.scope, workspace=None, cancelled=lambda: False)
    assert calls == ['inventory']
    assert result['voices'][0]['languages'] == languages
    # The ordinary service adds the empty artifact inventory for voice.list.
    result['artifacts'] = []
    restored = reopen(saved(plan, tmp_path, result))
    assert restored['steps'][0]['result'] == result
    assert calls == ['inventory']
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('languages', [['uk']*1025, 'uk', {'uk': True}])
def test_invalid_registry_does_not_change_approved_plan_or_pending_record(tmp_path, languages):
    plan = approved_plan()
    original = saved(plan, tmp_path)
    before = canonical(original)
    service = SimpleNamespace(production=SimpleNamespace(voices=lambda **kwargs: iter([
        SimpleNamespace(id='fixture:local', name='Контроль', languages=languages)])))
    with pytest.raises(ValueError):
        execute(service, plan.steps[0], plan.scope, workspace=None, cancelled=lambda: False)
    assert canonical(original) == before
    assert reopen(original) == original
    assert not list(tmp_path.iterdir())


def test_modified_scope_cannot_reopen_as_same_plan(tmp_path):
    record = saved(approved_plan(), tmp_path)
    changed = deepcopy(record)
    changed['plan']['scope']['max_bytes'] *= 2
    with pytest.raises(ValueError, match='checksum changed'):
        reopen(changed)
    assert reopen(record) == record
