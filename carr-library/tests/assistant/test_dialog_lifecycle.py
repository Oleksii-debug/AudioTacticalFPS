"""Execute native callback logic with boundary doubles, not Windows acceptance."""
import ast
from concurrent.futures import Future
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from carr_library.ui.assistant_dialog_labels import assistant_translator


def test_close_signals_worker_without_competing_write_and_ignores_late_callbacks():
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/assistant_dialog.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    show = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                and node.name == 'show_assistant')
    helpers = {node.name: node for node in show.body if isinstance(node, ast.FunctionDef)}
    finish = next(node for node in helpers['run'].body if isinstance(node, ast.FunctionDef)
                  and node.name == 'finish')
    factory = ast.parse('''
def callbacks(cancel, executor, dialog, wx, service, review, progress, frame, schedule_session, schedule_timer):
    alive, busy, job_id = True, True, 'active-backup'
    token = progress_token = 'synthetic-progress-token'
    bound_library = frame.library
    return close, report, finish
''').body[0]
    factory.body[1:1] = [helpers['close'], helpers['report'], finish]
    namespace = {'tr': assistant_translator(SimpleNamespace(ui_language='en'))}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[])),
                 str(source), 'exec'), namespace)
    queued = []
    cancel, executor, dialog, review = Event(), Mock(), Mock(), Mock()
    service = Mock()
    service.pause.side_effect = RuntimeError('Assistant snapshot holds the state write guard.')
    wx = SimpleNamespace(ID_CLOSE=42, CallAfter=queued.append)
    from carr_library.progress import ProgressHub, finish_result
    reporter = ProgressHub().start('Synthetic assistant backup')
    progress = SimpleNamespace(request_cancel=Mock(), fail=Mock(), cancel=Mock(),
        finish_result=lambda result, **kwargs: finish_result(reporter, result,
            cancelled=kwargs.get('cancelled', False)))
    frame = SimpleNamespace(library=object())
    schedule_session, schedule_timer = Mock(), Mock()
    close, report, finish = namespace['callbacks'](
        cancel, executor, dialog, wx, service, review, progress, frame, schedule_session, schedule_timer)

    # A completion callback may already be queued before the user closes.
    completed = Mock()
    completed.result.return_value = {'status': 'paused'}
    finish(completed)
    close()
    close()
    assert cancel.is_set()
    schedule_session.close.assert_called_once()
    schedule_timer.Stop.assert_called_once()
    service.pause.assert_not_called()
    executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)
    dialog.EndModal.assert_called_once_with(wx.ID_CLOSE)
    report('Late worker progress')
    finish(completed)
    for apply in queued:
        apply()
    assert reporter.event.state == 'paused' and reporter.event.percent is None
    progress.request_cancel.assert_called_once()
    assert not review.mock_calls


@pytest.mark.parametrize('status', ['complete', 'attention'])
@pytest.mark.parametrize('late_cancel', [False, True])
def test_completed_steps_keep_the_actual_receipt_status_and_studio_authority(status, late_cancel):
    """Run the real completion callback; counts cannot grant Studio authority."""
    from carr_library.assistant.studio_handoff import studio_results
    from carr_library.progress import ProgressHub, finish_result

    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/assistant_dialog.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    show = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                and node.name == 'show_assistant')
    helpers = {node.name: node for node in show.body if isinstance(node, ast.FunctionDef)}
    finish = next(node for node in helpers['run'].body if isinstance(node, ast.FunctionDef)
                  and node.name == 'finish')
    factory = ast.parse('''
def callbacks(cancel, wx, progress, review, buttons, library_current, changes):
    alive, busy = True, True
    token = progress_token = 'synthetic-result-token'
    studio_results = ()
    def change_busy(kind):
        nonlocal busy
        busy = kind is not None
        changes.append(kind)
    def observed():
        return busy, studio_results
    return finish, observed
''').body[0]
    factory.body[-1:-1] = [helpers['report'], helpers['offer_studio_results'], finish]
    namespace = {'json': json, 'studio_result_snapshot': studio_results,
                 'tr': assistant_translator(SimpleNamespace(ui_language='en'))}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[])),
                 str(source), 'exec'), namespace)
    queued, changes = [], []
    cancel, review, studio = Event(), Mock(), Mock()
    reporter = ProgressHub().start('Synthetic result receipt', total=1, unit='operations')
    reporter.update(completed=1, total=1)
    progress = SimpleNamespace(
        finish_result=lambda result, **kwargs: finish_result(
            reporter, result, cancelled=kwargs.get('cancelled', False)),
        fail=Mock(), cancel=Mock())
    finish, observed = namespace['callbacks'](
        cancel, SimpleNamespace(CallAfter=queued.append), progress, review,
        {'studio': studio}, lambda: True, changes)
    reason = 'Saved output requires review.' if status == 'attention' else 'Saved output verified.'
    result = SimpleNamespace(
        id='synthetic-receipt', status=status, completed=1, total=1,
        results=[{'production_plan': {'id': 'synthetic-plan'}}], message=reason)
    future = Future()
    future.set_result(result)
    finish(future)
    assert len(queued) == 1
    assert not review.mock_calls and not studio.mock_calls
    if late_cancel:
        cancel.set()
    queued.pop()()
    assert changes == [None] and observed()[0] is False
    displayed = review.ChangeValue.call_args.args[0]
    assert displayed.startswith(f'{status}: 1 of 1 completed steps.\n')
    assert reason in displayed
    assert 'verified operations' not in displayed
    review.SetFocus.assert_called_once()
    studio.Enable.assert_called_once_with(status == 'complete')
    assert bool(observed()[1]) is (status == 'complete')
    assert reporter.event.state == ('complete' if status == 'complete' else 'paused')
    assert reporter.event.verified is (status == 'complete')
    assert reporter.event.percent == (100 if status == 'complete' else 99)
    progress.fail.assert_not_called()
    progress.cancel.assert_not_called()
