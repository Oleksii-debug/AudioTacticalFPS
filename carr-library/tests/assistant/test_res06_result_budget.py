"""A draft that exceeds its exact persisted result budget must not be approved."""
from types import SimpleNamespace
import copy

import pytest
from carr_library.assistant import local_tools as tools
from carr_library.assistant.models import Scope, Step, canonical


def fixture(monkeypatch, tool, source, defaults):
    plan_data = {'original_script': source, 'scenes': [{'lines': [source]}]}
    plan = SimpleNamespace(to_dict=lambda: copy.deepcopy(plan_data))
    if tool == 'audio.plan':
        monkeypatch.setattr(tools, 'plan_production',
                            lambda *a, **k: (plan, defaults))
        service = SimpleNamespace(production=SimpleNamespace(editable_plan=lambda: None))
        step = Step(tool, {'text': source, 'input_kind': 'script'})
    else:
        monkeypatch.setattr(tools, '_editable_effects',
                            lambda *a, **k: (source, plan, defaults))
        service = SimpleNamespace(production=None)
        step = Step(tool, {'script': source, 'target': None, 'effects': []})
    return service, step


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.effects'])
@pytest.mark.parametrize('source', ['Narrator: Hello.', 'Narrator: Привіт. 漢字 🎵'])
@pytest.mark.parametrize('delta', [-1, 0, 1])
def test_preview_and_execution_share_exact_utf8_result_boundary(monkeypatch, tool, source, delta):
    service, step = fixture(monkeypatch, tool, source, {'voice': 'fixture:voice', 'language': 'uk'})
    original = copy.deepcopy(step.arguments)
    execute = lambda scope: tools.execute(service, step, scope, workspace=None, cancelled=lambda: False)
    expected = execute(Scope())
    size = len(canonical(expected).encode('utf-8'))
    scope = Scope(max_bytes=size + delta)
    if delta < 0:
        with pytest.raises(ValueError, match='reviewed byte budget'):
            execute(scope)
        with pytest.raises(ValueError, match='reviewed byte budget'):
            tools.validate_admission(service, step, scope)
    else:
        tools.validate_admission(service, step, scope)
        assert execute(scope) == expected
    assert step.arguments == original
    assert expected['rendered'] is False


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.effects'])
def test_review_honors_global_result_cap(monkeypatch, tool):
    service, step = fixture(monkeypatch, tool, 'Narrator: Привіт.', None)
    expected = tools.execute(service, step, Scope(), workspace=None, cancelled=lambda: False)
    monkeypatch.setattr(tools, 'MAX_RESULT_BYTES', len(canonical(expected).encode('utf-8')) - 1)
    with pytest.raises(ValueError, match='reviewed byte budget'):
        tools.validate_admission(service, step, Scope())


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.effects'])
def test_cancelled_preflight_does_not_finish_admission(monkeypatch, tool):
    service, step = fixture(monkeypatch, tool, 'Narrator: Hello.', None)
    with pytest.raises(InterruptedError):
        tools.validate_admission(service, step, Scope(), cancelled=lambda: True)


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.effects'])
def test_real_studio_result_over_budget_cannot_enter_durable_queue(tmp_path, monkeypatch, tool):
    from carr_library.assistant.models import Plan
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.service import AssistantService

    private = tmp_path / 'private'
    private.mkdir()

    def forbidden(*args, **kwargs):
        pytest.fail('A draft must not enumerate voices or render.')

    adapter = LocalProduction(private, renderer=forbidden,
                              registry=SimpleNamespace(voices=forbidden))
    service = AssistantService(SimpleNamespace(root=private), production=adapter)
    source = 'Narrator: Привіт.'
    args = ({'text': source, 'input_kind': 'script', 'language': 'uk'}
            if tool == 'audio.plan' else
            {'script': source, 'target': None, 'effects': [], 'language': 'uk'})
    draft = Plan(Scope(max_bytes=2 * 1024**2), (Step(tool, args),))
    approved = service.review(draft)
    before = approved.digest
    result = tools.execute(service, approved.steps[0], approved.scope,
                           workspace=None, cancelled=lambda: False)
    assert result['rendered'] is False
    size = len(canonical(result).encode('utf-8'))
    monkeypatch.setattr(tools, 'MAX_RESULT_BYTES', size - 1)
    with pytest.raises(ValueError, match='reviewed byte budget'):
        service.review(draft)
    with pytest.raises(ValueError, match='reviewed byte budget'):
        service.submit(approved)
    assert service.store.identities() == ()
    assert approved.digest == before
    assert draft.steps[0].arguments == args

@pytest.mark.parametrize('defaults', [None, {'voice': 'fixture:voice', 'language': 'uk'}])
@pytest.mark.parametrize('delta', [-1, 0, 1])
def test_legacy_studio_adapter_result_budget(defaults, delta):
    source = 'Narrator: Привіт. 漢字 🎵'
    args = {'text': source, 'input_kind': 'script'}
    calls = []
    plan = SimpleNamespace(to_dict=lambda: {'original_script': source, 'scenes': [{'lines': [source]}]})

    def studio(arguments, *, max_bytes, cancelled):
        calls.append('studio')
        return plan, defaults

    def plain(arguments, *, max_bytes, cancelled):
        calls.append('plain')
        return plan

    service = SimpleNamespace(production=SimpleNamespace(plan=plain, plan_for_studio=studio))
    step = Step('audio.plan', args)
    execute = lambda scope: tools.execute(service, step, scope, workspace=None, cancelled=lambda: False)
    expected = execute(Scope())
    size = len(canonical(expected).encode('utf-8'))
    calls.clear()
    scope = Scope(max_bytes=size + delta)
    if delta < 0:
        with pytest.raises(ValueError, match='reviewed byte budget'):
            tools.validate_admission(service, step, scope)
        assert calls == ['studio']
        with pytest.raises(ValueError, match='reviewed byte budget'):
            execute(scope)
    else:
        tools.validate_admission(service, step, scope)
        assert calls == ['studio']
        assert execute(scope) == expected
    assert calls == ['studio', 'studio']
    assert step.arguments == args


def test_legacy_studio_adapter_rejects_queue_after_budget_change(tmp_path, monkeypatch):
    from carr_library.assistant.models import Plan
    from carr_library.assistant.service import AssistantService

    source = 'Narrator: Привіт.'
    args = {'text': source, 'input_kind': 'script'}
    plan = SimpleNamespace(to_dict=lambda: {'original_script': source})
    adapter = SimpleNamespace(
        plan=lambda *a, **k: plan,
        plan_for_studio=lambda *a, **k: (plan, {'voice': 'fixture:voice', 'language': 'uk'}))
    service = AssistantService(SimpleNamespace(root=tmp_path), production=adapter)
    draft = Plan(Scope(), (Step('audio.plan', args),))
    approved = service.review(draft)
    before = approved.digest
    result = tools.execute(service, approved.steps[0], approved.scope,
                           workspace=None, cancelled=lambda: False)
    monkeypatch.setattr(tools, 'MAX_RESULT_BYTES', len(canonical(result).encode('utf-8')) - 1)
    with pytest.raises(ValueError, match='reviewed byte budget'):
        service.review(draft)
    with pytest.raises(ValueError, match='reviewed byte budget'):
        service.submit(approved)
    assert service.store.identities() == ()
    assert approved.digest == before
    assert draft.steps[0].arguments == args


def test_legacy_studio_adapter_cancellation_after_planning():
    plan = SimpleNamespace(to_dict=lambda: pytest.fail('Cancelled plan must not be serialized.'))
    stopped = False

    def studio(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return plan, None

    service = SimpleNamespace(production=SimpleNamespace(
        plan=lambda *a, **k: plan, plan_for_studio=studio))
    step = Step('audio.plan', {'text': 'Narrator: Hello.', 'input_kind': 'script'})
    with pytest.raises(InterruptedError):
        tools.validate_admission(service, step, Scope(), cancelled=lambda: stopped)
    assert stopped


def test_modern_studio_adapter_has_priority_over_legacy():
    plan = SimpleNamespace(to_dict=lambda: {'original_script': 'Narrator: Hello.'})
    def forbidden(*args, **kwargs):
        pytest.fail('Must use the current editable planner.')
    service = SimpleNamespace(production=SimpleNamespace(
        plan=forbidden, plan_for_studio=forbidden, editable_plan=lambda *a, **k: (plan, None)))
    step = Step('audio.plan', {'text': 'Narrator: Hello.', 'input_kind': 'script'})
    tools.validate_admission(service, step, Scope())
    assert tools.execute(service, step, Scope(), workspace=None, cancelled=lambda: False) == {
        'production_plan': plan.to_dict(), 'rendered': False}


def test_plain_plan_only_adapter_preserves_validation_contract():
    calls = []
    def plan(arguments, *, max_bytes, cancelled):
        calls.append(arguments)
        return None
    service = SimpleNamespace(production=SimpleNamespace(plan=plan))
    step = Step('audio.plan', {'text': 'Narrator: Hello.', 'input_kind': 'script'})
    tools.validate_admission(service, step, Scope())
    assert calls == [step.arguments]


@pytest.mark.parametrize('delta', [-1, 0, 1])
def test_serializable_plan_only_adapter_result_budget(delta):
    source = 'Narrator: Привіт. 漢字 🎵'
    plan = SimpleNamespace(to_dict=lambda: {'original_script': source, 'scenes': [{'lines': [source]}]})
    service = SimpleNamespace(production=SimpleNamespace(plan=lambda *a, **k: plan))
    step = Step('audio.plan', {'text': source, 'input_kind': 'script'})
    execute = lambda scope: tools.execute(service, step, scope, workspace=None, cancelled=lambda: False)
    expected = execute(Scope())
    size = len(canonical(expected).encode('utf-8'))
    scope = Scope(max_bytes=size + delta)
    if delta < 0:
        with pytest.raises(ValueError, match='reviewed byte budget'):
            tools.validate_admission(service, step, scope)
        with pytest.raises(ValueError, match='reviewed byte budget'):
            execute(scope)
    else:
        tools.validate_admission(service, step, scope)
        assert execute(scope) == expected


@pytest.fixture(params=['audio.plan', 'audio.effects'])
def draft(request, monkeypatch):
    source = 'Narrator: Привіт.'
    data = {'original_script': source}
    plan = SimpleNamespace(to_dict=lambda: data.copy())
    defaults = {'voice': 'fixture:voice', 'language': 'uk'}
    service = SimpleNamespace(production=SimpleNamespace(
        editable_plan=lambda *a, **k: (plan, defaults)))
    if request.param == 'audio.plan':
        step = Step('audio.plan', {'text': source, 'input_kind': 'script'})
    else:
        monkeypatch.setattr(tools, '_editable_effects', lambda *a, **k: (source, plan, defaults))
        step = Step('audio.effects', {'script': source, 'target': None, 'effects': []})
    return service, step, plan


def test_stop_during_result_budget_does_not_return_completed_draft(monkeypatch, draft):
    service, step, _ = draft
    stopped = False
    original = tools.bounded_result

    def budget(result, scope):
        nonlocal stopped
        checked = original(result, scope)
        stopped = True
        return checked

    monkeypatch.setattr(tools, 'bounded_result', budget)
    with pytest.raises(InterruptedError):
        tools.execute(service, step, Scope(), workspace=None, cancelled=lambda: stopped)
    assert stopped


def test_stop_during_plan_serialization_never_checks_result_budget(monkeypatch, draft):
    service, step, plan = draft
    stopped = False
    budget_calls = []
    original = plan.to_dict
    check_budget = tools.bounded_result

    def serialize():
        nonlocal stopped
        data = original()
        stopped = True
        return data

    def budget(result, scope):
        budget_calls.append(result)
        return check_budget(result, scope)

    monkeypatch.setattr(plan, 'to_dict', serialize)
    monkeypatch.setattr(tools, 'bounded_result', budget)
    with pytest.raises(InterruptedError):
        tools.validate_admission(service, step, Scope(), cancelled=lambda: stopped)
    assert stopped
    assert budget_calls == []


def test_ordinary_draft_returns_same_reviewed_result(draft):
    service, step, _ = draft
    args = step.arguments.copy()
    tools.validate_admission(service, step, Scope())
    result = tools.execute(service, step, Scope(), workspace=None, cancelled=lambda: False)
    assert result['rendered'] is False
    assert result['production_plan']['original_script'] == 'Narrator: Привіт.'
    assert step.arguments == args


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.effects'])
def test_stop_during_budget_keeps_durable_job_unfinished_until_explicit_resume(
        tmp_path, monkeypatch, tool):
    from carr_library.assistant.models import Plan
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.service import AssistantService

    def forbidden(*args, **kwargs):
        pytest.fail('A pure draft must never enumerate voices or render.')

    app = SimpleNamespace(root=tmp_path)
    adapter = LocalProduction(tmp_path, renderer=forbidden,
                              registry=SimpleNamespace(voices=forbidden))
    service = AssistantService(app, production=adapter)
    source = 'Narrator: Привіт.'
    args = ({'text': source, 'input_kind': 'script', 'language': 'uk'}
            if tool == 'audio.plan' else
            {'script': source, 'target': None, 'effects': [], 'language': 'uk'})
    approved = service.review(Plan(Scope(), (Step(tool, args),)))
    digest = approved.digest
    identity = service.submit(approved)
    stopped = False
    original = tools.bounded_result

    def budget(result, scope):
        nonlocal stopped
        result = original(result, scope)
        stopped = True
        return result

    with monkeypatch.context() as patch:
        patch.setattr(tools, 'bounded_result', budget)
        report = service.run(identity, cancelled=lambda: stopped)
    assert stopped
    assert report.status == 'paused'
    assert report.completed == 0
    assert report.results == ()
    record = service.store.load(identity)
    assert record['steps'][0]['result'] is None
    assert record['plan_sha256'] == digest

    reopened = AssistantService(app, production=adapter)
    assert reopened.get(identity).status == 'paused'
    complete = reopened.resume(identity)
    assert complete.status == 'complete', complete.message
    assert complete.completed == 1
    assert complete.results[0]['rendered'] is False
    assert complete.results[0]['artifacts'] == []
    assert reopened.store.load(identity)['plan_sha256'] == digest
    assert approved.digest == digest
    assert approved.steps[0].arguments == args
