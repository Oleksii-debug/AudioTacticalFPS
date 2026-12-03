"""Cancellation stays attached to the existing shared planner at every entry."""
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from carr_library.assistant import local_tools, production, service
from carr_library.assistant.models import Plan, Scope, Step


@dataclass(frozen=True)
class Draft:
    disk_budget_bytes: int = 2 * 1024 ** 2
    output_format: str = 'wav'
    export_stems: bool = True
    title: str = 'Original'
    roles: tuple = ()
    scenes: tuple = ()

    def to_dict(self):
        return {'disk_budget_bytes': self.disk_budget_bytes, 'title': self.title}


class Stop:
    active = False

    def __call__(self):
        return self.active


@pytest.mark.parametrize('arguments', [
    {'script': {}},
    {'text': 'Український текст', 'language': 'uk'},
    {'text': 'Scene', 'input_kind': 'script', 'language': 'en'},
])
@pytest.mark.parametrize('explicit', [True, False])
def test_cancelled_before_parsing(tmp_path, monkeypatch, arguments, explicit):
    stop = Stop()
    stop.active = True
    calls = []

    def parser(*args, **kwargs):
        calls.append(1)
        return Draft()

    monkeypatch.setattr(production, 'ProductionPlan', SimpleNamespace(from_dict=parser))
    monkeypatch.setattr(production, 'plan_narration', parser)
    monkeypatch.setattr(production, 'parse_script', parser)
    adapter = production.LocalProduction(tmp_path, cancelled=(lambda: False) if explicit else stop)
    with pytest.raises(InterruptedError):
        adapter.plan(arguments, max_bytes=1024**2, **({'cancelled': stop} if explicit else {}))
    assert calls == []


@pytest.mark.parametrize('arguments', [
    {'script': {}},
    {'text': 'Hello', 'language': 'en'},
    {'text': 'Scene', 'input_kind': 'script', 'language': 'en'},
])
def test_stop_during_shared_parser(tmp_path, monkeypatch, arguments):
    stop = Stop()

    def parser(*args, **kwargs):
        stop.active = True
        return Draft()

    monkeypatch.setattr(production, 'ProductionPlan', SimpleNamespace(from_dict=parser))
    monkeypatch.setattr(production, 'plan_narration', parser)
    monkeypatch.setattr(production, 'parse_script', parser)
    adapter = production.LocalProduction(tmp_path)
    with pytest.raises(InterruptedError):
        adapter.plan(arguments, max_bytes=1024**2, cancelled=stop)


def test_stop_during_override(tmp_path, monkeypatch):
    stop = Stop()
    monkeypatch.setattr(production, 'plan_narration', lambda *args, **kwargs: Draft())
    replace = production.replace

    def replacing(*args, **kwargs):
        result = replace(*args, **kwargs)
        stop.active = True
        return result

    monkeypatch.setattr(production, 'replace', replacing)
    adapter = production.LocalProduction(tmp_path)
    with pytest.raises(InterruptedError):
        adapter.plan({'text': 'Hello', 'language': 'en'}, max_bytes=1024**2, cancelled=stop)


@pytest.mark.parametrize('explicit', [True, False])
def test_voice_discovery_does_not_initialize_registry_after_stop(tmp_path, monkeypatch, explicit):
    stop = Stop()
    stop.active = True
    adapter = production.LocalProduction(tmp_path, cancelled=(lambda: False) if explicit else stop)
    initialized = []

    def registry():
        initialized.append(True)
        return SimpleNamespace(voices=lambda: ())

    monkeypatch.setattr(adapter, '_registry', registry)
    with pytest.raises(InterruptedError):
        adapter.voices(**({'cancelled': stop} if explicit else {}))
    assert initialized == []


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
@pytest.mark.parametrize('legacy', [True, False])
def test_service_review_forwards_cancellation_without_breaking_legacy(tmp_path, tool, legacy):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    stop = Stop()
    calls = []
    args = {'text': 'Hello', 'language': 'en'}

    def legacy_plan(arguments, *, max_bytes):
        calls.append((arguments, max_bytes, None))
        return Draft()

    def modern_plan(arguments, *, max_bytes, cancelled):
        calls.append((arguments, max_bytes, cancelled))
        return Draft()

    adapter = service.AssistantService.__new__(service.AssistantService)
    adapter.app = SimpleNamespace(root=private)
    adapter.production = SimpleNamespace(plan=legacy_plan if legacy else modern_plan)
    adapter.validation_cancelled = stop
    scope = Scope(output_root=output, max_bytes=2*1024**2)
    plan = Plan(scope, (Step(tool, args),))
    before = plan.digest
    assert adapter.validate(plan) is plan
    assert calls == [(args, scope.max_bytes, None if legacy else stop)]
    assert plan.digest == before
    assert list(output.iterdir()) == [] and list(private.iterdir()) == []


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
def test_service_review_cancels_inside_planner(tmp_path, tool):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    stop = Stop()
    calls = []

    def planner(arguments, *, max_bytes, cancelled=lambda: False):
        stop.active = True
        calls.append(cancelled())
        if cancelled():
            raise InterruptedError('Fixture planner stopped')
        return Draft()

    adapter = service.AssistantService.__new__(service.AssistantService)
    adapter.app = SimpleNamespace(root=private)
    adapter.production = SimpleNamespace(plan=planner)
    adapter.validation_cancelled = stop
    plan = Plan(Scope(output_root=output, max_bytes=2*1024**2),
                (Step(tool, {'text': 'Hello', 'language': 'en'}),))
    before = plan.digest
    with pytest.raises(InterruptedError):
        adapter.validate(plan)
    assert calls == [True]
    assert plan.digest == before
    assert list(output.iterdir()) == [] and list(private.iterdir()) == []


def test_typed_execution_supports_existing_legacy_adapter(tmp_path):
    calls = []

    def old_plan(arguments, *, max_bytes):
        calls.append((arguments, max_bytes))
        return Draft()

    scope = Scope(output_root=tmp_path, max_bytes=2*1024**2)
    step = Step('audio.plan', {'text': 'Hello', 'language': 'en'})
    result = local_tools.execute(SimpleNamespace(production=SimpleNamespace(plan=old_plan)),
                                 step, scope, workspace=None, cancelled=lambda: False)
    assert result == {'production_plan': Draft().to_dict(), 'rendered': False}
    assert calls == [(step.arguments, scope.max_bytes)]
    assert list(tmp_path.iterdir()) == []


def test_successful_planning_keeps_explicit_budget_and_copy(tmp_path, monkeypatch):
    draft = Draft()
    monkeypatch.setattr(production, 'ProductionPlan', SimpleNamespace(from_dict=lambda value: draft))
    adapter = production.LocalProduction(tmp_path, cancelled=lambda: True)
    planned = adapter.plan({'script': {}, 'title': 'Edited', 'format': 'mp3', 'stems': False},
                           max_bytes=1024**2, cancelled=lambda: False)
    assert planned == Draft(1024**2, 'mp3', False, 'Edited')
    assert draft == Draft()
