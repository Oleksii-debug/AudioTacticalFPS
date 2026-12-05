"""Exercise the actual preview closure with synchronous, synthetic UI boundaries.

This is a source-level callback test, not a native wx or NVDA test. The AST
injection keeps the callback under test identical to the product source while
replacing only the surrounding controls, service and scheduling machinery.
"""
import ast
import json
from concurrent.futures import Future
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from carr_library.ui.studio_dialog_language import dialog_translator


HARNESS = '''
def exercise(fault, manual=False):
    alive, busy, plan, job_id, approved_inputs = True, False, None, None, None
    revision, input_version, library_ok = 0, 0, True
    model_goal = 'Read: Тихий ранок.'
    model_selection = None
    current_goal = 'Покажи бібліотеки' if manual else '{"schema":"carr-assistant-plan/1"}'
    cancel = Event()
    frame = SimpleNamespace(ui_language='en')
    # Mirror show_assistant's English interface translator in the extracted closure.
    _ = dialog_translator(frame, {})
    review = Mock()
    buttons = {'run': Mock(), 'schedule': Mock()}
    scope = {'output_root': '/synthetic/output'}
    document = {'schema': 'carr-assistant-plan/1', 'summary': 'Review', 'scope': scope,
                'steps': [{'tool': 'audio.plan', 'arguments': {'text': 'Tихий ранок.'}}]}
    candidate = SimpleNamespace(to_dict=lambda: document, steps=(SimpleNamespace(
        tool='audio.plan', arguments=document['steps'][0]['arguments']),))
    service = SimpleNamespace(preview=Mock(return_value=candidate))
    instruction = SimpleNamespace(GetValue=lambda: current_goal)
    observed, reports, enabled = [], [], []
    def invalidate():
        nonlocal revision, plan, job_id, approved_inputs
        revision += 1
        plan, job_id, approved_inputs = None, None, None
        buttons['run'].Disable()
        buttons['schedule'].Disable()
    def selected_scope():
        return scope
    def input_identity():
        return current_goal, input_version
    def stopped():
        return cancel.is_set() or not alive or not library_ok
    def change_busy(kind):
        nonlocal busy
        busy = kind is not None
        admitted = not busy and (plan is not None or job_id is not None)
        enabled.append(admitted)
        buttons['run'].Enable(admitted)
        buttons['schedule'].Enable(admitted)
    def report(message):
        nonlocal input_version, library_ok
        reports.append(message)
        if not message.startswith('LOCAL ONLY'):
            return
        observed.append((plan, approved_inputs, busy))
        if fault == 'projection':
            raise RuntimeError('Synthetic review projection failure')
        if fault == 'input':
            input_version += 1
        if fault == 'revision':
            invalidate()
        if fault == 'cancel':
            cancel.set()
        if fault == 'library':
            library_ok = False
    def submit_checked(work):
        future = Future()
        try:
            future.set_result(work())
        except Exception as exc:
            future.set_exception(exc)
        return future
    def post(callback):
        callback()
    def preview(event=None):
        pass
    preview()
    return SimpleNamespace(plan=plan, candidate=candidate, approved=approved_inputs,
                           observed=observed, reports=reports, enabled=enabled,
                           model_goal=model_goal, service=service, scope=scope,
                           current_goal=current_goal, stopped=stopped)
'''


def preview_harness():
    source = (Path(__file__).resolve().parents[2] / 'src' / 'carr_library' /
              'ui' / 'assistant_dialog.py').read_text(encoding='utf-8')
    show = next(node for node in ast.parse(source).body
                if isinstance(node, ast.FunctionDef) and node.name == 'show_assistant')
    preview = next(node for node in show.body
                   if isinstance(node, ast.FunctionDef) and node.name == 'preview')
    tree = ast.parse(HARNESS)
    body = tree.body[0].body
    index = next(i for i, node in enumerate(body)
                 if isinstance(node, ast.FunctionDef) and node.name == 'preview')
    body[index] = preview
    namespace = dict(globals(), __package__='carr_library.ui', __spec__=None)
    exec(compile(ast.fix_missing_locations(tree), '<actual preview closure>', 'exec'), namespace)
    return namespace['exercise']


@pytest.mark.parametrize('fault', ['none', 'projection', 'input', 'revision', 'cancel', 'library'])
def test_final_projection_precedes_authority_and_rechecks_current_inputs(fault):
    result = preview_harness()(fault)
    result.service.preview.assert_called_once_with(result.current_goal, result.scope,
                                                   cancelled=result.stopped)
    assert result.observed == [(None, None, True)]
    assert 'Original goal (unchanged):\nRead: Тихий ранок.' in result.reports[1]
    assert 'Text-fidelity warning:' in result.reports[1]
    assert result.reports[0] == ('Checking the proposed operations and configured local voices. '
                                 'Nothing has run.')
    if fault == 'none':
        assert result.plan is result.candidate and result.approved is not None
        assert result.enabled == [False, True]
    else:
        assert result.plan is None and result.approved is None
        assert True not in result.enabled
        assert len(result.reports) == 3


def test_new_guided_command_does_not_inherit_model_source():
    result = preview_harness()('none', manual=True)
    assert result.model_goal is None
    assert result.plan is result.candidate
    assert result.observed == [(None, None, True)]
    assert 'Original goal (unchanged):' not in result.reports[1]
