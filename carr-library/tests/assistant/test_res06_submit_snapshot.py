"""An approved typed plan must not change between validation and durable submit."""
from types import SimpleNamespace

import pytest

from carr_library.assistant.models import Plan, Scope, Step
from carr_library.assistant.service import AssistantService


@pytest.fixture
def submitted(tmp_path):
    service = AssistantService.__new__(AssistantService)
    service.app = SimpleNamespace(root=tmp_path)
    saved = []
    service.store = SimpleNamespace(save=saved.append)
    service.production = None
    service.validation_cancelled = lambda: False
    service.validate = lambda plan: None
    plan = Plan(Scope(), (Step('audio.plan', {'text': 'Original', 'input_kind': 'narration'}),))
    return service, plan, saved


def test_unchanged_reviewed_plan_is_saved_exactly(submitted):
    service, plan, saved = submitted
    identity = service.submit(plan)
    assert len(saved) == 1
    assert saved[0]['id'] == identity
    assert saved[0]['plan'] == plan.to_dict()
    assert saved[0]['plan_sha256'] == plan.digest
    assert len(saved[0]['steps']) == 1


@pytest.mark.parametrize('boundary', ['caller', 'validator', 'authority', 'last-probe'])
def test_mutated_plan_is_never_saved(submitted, boundary):
    service, plan, saved = submitted
    if boundary == 'caller':
        service.validate = lambda candidate: plan.steps[0].arguments.update(text='Changed')
    elif boundary == 'validator':
        service.validate = lambda candidate: candidate.steps[0].arguments.update(text='Changed')
    elif boundary == 'authority':
        service.production = SimpleNamespace(require_plan_authority=lambda args, **kw: args.update(text='Changed'))
    else:
        probes = iter((False, True))

        def cancelled():
            if next(probes):
                plan.steps[0].arguments['text'] = 'Changed'
            return False

        service.validation_cancelled = cancelled
    with pytest.raises(ValueError, match='changed'):
        service.submit(plan)
    assert saved == []


def test_caller_alias_cannot_change_candidate_even_temporarily(submitted):
    service, plan, saved = submitted

    def validate(candidate):
        plan.steps[0].arguments['text'] = 'Changed'
        try:
            assert candidate.steps[0].arguments['text'] == 'Original'
        finally:
            plan.steps[0].arguments['text'] = 'Original'

    service.validate = validate
    service.submit(plan)
    assert saved[0]['plan_sha256'] == plan.digest


def test_final_stop_still_prevents_save(submitted):
    service, plan, saved = submitted
    probes = iter((False, True))
    service.validation_cancelled = lambda: next(probes)
    with pytest.raises(InterruptedError):
        service.submit(plan)
    assert saved == []
