"""Initial manual preview must honor cancellation before and during review."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.assistant import service as module
from carr_library.assistant.models import Plan, Scope, Step
from carr_library.assistant.service import AssistantService
from carr_library.ui.assistant_labels import UK
from carr_library.ui.studio_dialog_language import dialog_translator


@pytest.mark.parametrize('boundary', ['before_parse', 'after_parse', 'inside_validation'])
@pytest.mark.parametrize('signal', ['caller', 'service'])
def test_preview_stops_without_approving(monkeypatch, tmp_path, boundary, signal):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    proposal = Plan(Scope(output_root=output), (Step('audio.plan', {'text': 'Hello', 'language': 'en'}),))
    original = proposal.to_dict()
    flags = {'caller': False, 'service': False}
    events = []

    def parse(instruction, scope):
        events.append('parse')
        if boundary == 'after_parse':
            flags[signal] = True
        return proposal

    def plan(arguments, *, max_bytes, cancelled):
        events.append('validate')
        if boundary == 'inside_validation':
            flags[signal] = True
            if cancelled():
                raise InterruptedError('fixture stopped')
            events.append('continued')
        return object()

    def bind(*args, **kwargs):
        events.append('bind')
        return args[0]

    monkeypatch.setattr(module, 'preview', parse)
    service = AssistantService.__new__(AssistantService)
    service.app = SimpleNamespace(root=private)
    service.validation_cancelled = lambda: flags['service']
    service.production = SimpleNamespace(plan=plan, review_audio_choices=bind)
    if boundary == 'before_parse':
        flags[signal] = True
    with pytest.raises(InterruptedError):
        service.preview('fixture', proposal.scope, cancelled=lambda: flags['caller'])
    expected = {'before_parse': [], 'after_parse': ['parse'], 'inside_validation': ['parse', 'validate']}
    assert events == expected[boundary]
    assert proposal.to_dict() == original
    assert not list(private.iterdir()) and not list(output.iterdir())


def test_preview_legacy_review_signature(monkeypatch, tmp_path):
    proposal = Plan(Scope(output_root=tmp_path), (Step('audio.plan', {'text': 'Hello', 'language': 'en'}),))
    monkeypatch.setattr(module, 'preview', lambda *args: proposal)
    class Legacy(AssistantService):
        def review(self, plan):
            return plan
    assert Legacy.__new__(Legacy).preview('fixture', proposal.scope) is proposal


def test_preview_rejects_noncallable_signal(monkeypatch, tmp_path):
    monkeypatch.setattr(module, 'preview', lambda *args: pytest.fail('must not parse'))
    service = AssistantService.__new__(AssistantService)
    with pytest.raises(TypeError, match='callable'):
        service.preview('fixture', Scope(output_root=tmp_path), cancelled=True)


def _preview_work(namespace):
    path = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/assistant_dialog.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    show = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'show_assistant')
    preview = next(n for n in show.body if isinstance(n, ast.FunctionDef) and n.name == 'preview')
    work = next(n for n in ast.walk(preview) if isinstance(n, ast.FunctionDef) and n.name == 'work')
    namespace['t'] = dialog_translator(None, UK)
    exec(compile(ast.Module(body=[work], type_ignores=[]), str(path), 'exec'), namespace)
    return namespace['work']


@pytest.mark.parametrize('stop_after_preview', [False, True])
def test_manual_preview_worker_forwards_stop(stop_after_preview):
    flags = {'stopped': False}
    calls = []
    stopped = lambda: flags['stopped']
    candidate = SimpleNamespace(steps=())

    def preview(goal, scope, *, cancelled):
        assert cancelled is stopped
        calls.append((goal, scope))
        flags['stopped'] = stop_after_preview
        return candidate

    work = _preview_work({'service': SimpleNamespace(preview=preview), 'goal': 'goal', 'scope': 'scope',
                          'stopped': stopped, '__package__': 'carr_library.ui'})
    if stop_after_preview:
        with pytest.raises(InterruptedError):
            work()
    else:
        assert work() == (candidate, None)
    assert calls == [('goal', 'scope')]
