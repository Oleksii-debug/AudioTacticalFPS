"""The explicit review cancellation signal must reach both validation passes."""
from types import SimpleNamespace

import pytest
from carr_library.assistant.models import Plan, Scope, Step
from carr_library.assistant.service import AssistantService


class Stop:
    def __init__(self):
        self.active = False

    def __call__(self):
        return self.active


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
@pytest.mark.parametrize('validation_pass', [1, 2])
@pytest.mark.parametrize('signal', ['caller', 'service'])
def test_review_stop_reaches_active_shared_planner(tmp_path, tool, validation_pass, signal):
    root = tmp_path / 'private'
    root.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    caller_stop, service_stop = Stop(), Stop()
    calls, continued = [], []

    def plan(arguments, *, max_bytes, cancelled):
        calls.append(dict(arguments))
        if len(calls) == validation_pass:
            (caller_stop if signal == 'caller' else service_stop).active = True
            if cancelled():
                raise InterruptedError('Fixture planner stopped')
            continued.append('work after cancellation')
        return object()

    def bind(arguments, *, max_bytes, render, cancelled):
        return {**arguments, 'language': 'uk'}

    adapter = AssistantService.__new__(AssistantService)
    adapter.app = SimpleNamespace(root=root)
    adapter.production = SimpleNamespace(plan=plan, review_audio_choices=bind)
    adapter.validation_cancelled = service_stop
    proposal = Plan(Scope(output_root=output, max_bytes=2 * 1024**2),
                    (Step(tool, {'text': 'Hello', 'language': 'en'}),))
    original = proposal.to_dict()
    with pytest.raises(InterruptedError):
        adapter.review(proposal, cancelled=caller_stop)
    assert len(calls) == validation_pass
    assert continued == []
    assert proposal.to_dict() == original
    assert not list(root.iterdir()) and not list(output.iterdir())


def test_review_with_legacy_validate_signature(tmp_path):
    calls = []

    class Legacy(AssistantService):
        def validate(self, plan):
            calls.append(plan)
            return plan

    adapter = Legacy.__new__(Legacy)
    adapter.production = None
    adapter.validation_cancelled = lambda: False
    proposal = Plan(Scope(output_root=tmp_path),
                    (Step('audio.plan', {'text': 'Hello', 'language': 'en'}),))
    assert adapter.review(proposal, cancelled=lambda: False) is proposal
    assert calls == [proposal]


def test_validate_without_override_retains_exact_configured_signal(tmp_path):
    root = tmp_path / 'private'
    root.mkdir()
    stop = Stop()
    observed = []

    def plan(arguments, *, max_bytes, cancelled):
        observed.append(cancelled)
        return object()

    adapter = AssistantService.__new__(AssistantService)
    adapter.app = SimpleNamespace(root=root)
    adapter.production = SimpleNamespace(plan=plan)
    adapter.validation_cancelled = stop
    proposal = Plan(Scope(output_root=tmp_path),
                    (Step('audio.plan', {'text': 'Hello', 'language': 'en'}),))
    assert adapter.validate(proposal) is proposal
    assert observed == [stop]
