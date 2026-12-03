"""Exercise exact nested translation UI handlers with synthetic controls.

This is not a native wx or provider qualification.
"""
import ast
import json
import os
from decimal import Decimal
from pathlib import Path
from threading import Event
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest


def handlers():
    default = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/translation_dialog.py'
    tree = ast.parse(Path(os.environ.get('RES15_TRANSLATION_SOURCE', default)).read_text(encoding='utf-8'))
    names = ('begin', 'jobs')
    found = {name: [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name] for name in names}
    assert all(len(v) == 1 for v in found.values())
    wrapper = ast.parse('''def factory():
    busy, alive = False, True
    current_job, source_codes, target_codes, structured_source = 'old', [], [], None
    def state(**changes):
        nonlocal busy, alive
        busy = changes.get('busy', busy)
        alive = changes.get('alive', alive)
        return busy, alive, current_job
    return begin, jobs, state
''')
    wrapper.body[0].body[-1:-1] = [found[n][0] for n in names]
    return compile(ast.fix_missing_locations(wrapper), '<production handlers>', 'exec')


@pytest.fixture
def ui(tmp_path):
    library = NS(root=tmp_path)
    job = dict(source_language='uk', target_language='en', title='Saved', source_text='Текст',
               receipts=[{'text': 'Text'}], approval={'profile_fingerprint': 'p', 'budget_micros': 1500000},
               profile={'name': 'Local', 'endpoint': 'local'})
    service = NS(root=tmp_path, list=Mock(return_value=[dict(id='new', title='Saved', status='ready', completed=1, total=2, target='en')]), jobs=NS(load=Mock(return_value=job)))
    chooser = NS(ShowModal=Mock(return_value=1), GetSelection=Mock(return_value=0), Destroy=Mock())
    frame = NS(library=library, working=False, _closing=False, run_job=Mock())
    cancel = Event()
    controller = NS(reviewed='old approval')
    controls = {n: Mock() for n in ('source', 'target', 'provider', 'job_title', 'glossary', 'selected', 'result_view', 'budget', 'rate')}
    env = dict(frame=frame, scoped_library=library, service=service, cancel=cancel, controller=controller,
               dialog=object(), wx=NS(ID_OK=1, NOT_FOUND=-1, SingleChoiceDialog=Mock(return_value=chooser),
                                     CallAfter=lambda function, *args: function(*args)),
               close_guard=NS(closing=False, settled=Mock()),
               profiles=[NS(fingerprint='p')], controls=Mock(), report=Mock(),
               t=lambda s, **kw: 'UK:' + s.format(**kw), Path=Path, Decimal=Decimal, json=json, **controls)
    exec(handlers(), env)
    begin, jobs, state = env['factory']()
    return NS(**env, begin=begin, jobs=jobs, state=state, chooser=chooser)


@pytest.mark.parametrize('terminal', ['done', 'failed'])
def test_old_callbacks_cannot_settle_new_job(ui, terminal):
    ui.frame.working = False
    def accept(*args, **kw):
        ui.frame.working = True
        return True
    ui.frame.run_job.side_effect = accept
    complete, error = Mock(), Mock()
    assert ui.begin('Translate', Mock(), complete, error)
    args, cb = ui.frame.run_job.call_args
    assert args[0] == 'UK:Translate'
    cb[terminal]('first')
    ui.frame.working = False
    assert ui.begin('Next', Mock(), Mock(), Mock())
    cb['done']('late')
    cb['failed']('late')
    assert ui.state()[0] is True
    assert complete.call_count + error.call_count == 1
    with pytest.raises(InterruptedError):
        args[1]()


@pytest.mark.parametrize('mode', ['reject', 'exception', 'cancel', 'close'])
def test_submission_guard(ui, mode):
    operation = Mock()
    def submit(*args, **kwargs):
        if mode == 'exception':
            raise RuntimeError('submission failed')
        if mode == 'reject':
            return False
        ui.frame.working = True
        return True
    ui.frame.run_job.side_effect = submit
    assert ui.begin('Translate', operation, Mock()) is (mode in ('cancel', 'close'))
    if mode == 'cancel':
        ui.cancel.set()
    if mode == 'close':
        ui.state(alive=False)
    with pytest.raises(InterruptedError):
        ui.frame.run_job.call_args.args[1]()
    operation.assert_not_called()
    if mode in ('reject', 'exception'):
        assert ui.state()[0] is False


@pytest.mark.parametrize('phase', ['busy', 'closed', 'library-before', 'library-modal', 'busy-modal', 'closed-modal', 'cancel', 'invalid'])
def test_saved_job_rejects_stale_context(ui, phase):
    if phase == 'busy':
        ui.state(busy=True)
    elif phase == 'closed':
        ui.state(alive=False)
    elif phase == 'library-before':
        ui.frame.library = NS(root=ui.service.root)
    elif phase.endswith('-modal'):
        def modal():
            if phase == 'library-modal':
                ui.frame.library = NS(root=ui.service.root)
            elif phase == 'busy-modal':
                ui.state(busy=True)
            else:
                ui.state(alive=False)
            return 1
        ui.chooser.ShowModal.side_effect = modal
    elif phase == 'cancel':
        ui.chooser.ShowModal.return_value = 0
    else:
        ui.chooser.GetSelection.return_value = -1
    ui.jobs(None)
    ui.service.jobs.load.assert_not_called()
    assert ui.state()[2] == 'old'
    assert ui.controller.reviewed == 'old approval'
    ui.selected.ChangeValue.assert_not_called()
    if phase in ('busy', 'closed', 'library-before'):
        ui.service.list.assert_not_called()
    else:
        ui.chooser.Destroy.assert_called_once()
    if phase in ('busy-modal', 'closed-modal', 'cancel'):
        ui.chooser.GetSelection.assert_not_called()


def test_saved_job_load_error_preserves_old_identity(ui):
    ui.service.jobs.load.side_effect = ValueError('bad receipt')
    ui.jobs(None)
    assert ui.state()[2] == 'old'
    assert ui.controller.reviewed == 'old approval'
    ui.selected.ChangeValue.assert_not_called()
    ui.chooser.Destroy.assert_called_once()


def test_saved_job_success_preserves_text_and_invalidates_approval(ui):
    ui.jobs(None)
    assert ui.state()[2] == 'new'
    assert ui.controller.reviewed is None
    ui.selected.ChangeValue.assert_called_once_with('Текст')
    ui.result_view.ChangeValue.assert_called_once_with('Text')
    ui.rate.ChangeValue.assert_called_once_with('')
    ui.budget.ChangeValue.assert_called_once_with('1.5')
    ui.chooser.Destroy.assert_called_once()
    assert ui.chooser.GetSelection.call_count == 1
    assert ui.wx.SingleChoiceDialog.call_args.args[2] == 'UK:Translation jobs'


def test_completed_future_with_dropped_frame_result_releases_busy_before_later_close(ui):
    from concurrent.futures import Future
    queued, future = [], Future()
    ui.wx.CallAfter = lambda callback, *args: queued.append((callback, args))
    def submit(*args, **kwargs):
        ui.frame.working = True
        # The frame's result observer may legitimately refuse a changed library.
        # The real Future still completes and must settle this modal independently.
        future.add_done_callback(lambda done: None)
        return future
    ui.frame.run_job.side_effect = submit
    complete = Mock()
    assert ui.begin('Translate', Mock(), complete)
    future.set_result('not admitted to this changed view')
    assert ui.state()[0] is True and not ui.close_guard.closing
    callback, args = queued.pop(0)
    callback(*args)
    assert ui.state()[0] is False and not ui.close_guard.closing
    complete.assert_not_called()
    ui.close_guard.settled.assert_called_once()


def test_future_cancelled_before_worker_entry_still_settles_close(ui):
    from concurrent.futures import Future
    queued, future = [], Future()
    ui.wx.CallAfter = lambda callback, *args: queued.append((callback, args))
    def submit(*args, **kwargs):
        ui.frame.working = True
        return future
    ui.frame.run_job.side_effect = submit
    operation, complete = Mock(), Mock()
    assert ui.begin('Translate', operation, complete)
    ui.close_guard.closing = True
    assert future.cancel()
    assert ui.state()[0] is True
    callback, args = queued.pop(0)
    callback(*args)
    assert ui.state()[0] is False
    operation.assert_not_called()
    complete.assert_not_called()
    ui.close_guard.settled.assert_called_once()


@pytest.mark.parametrize('terminal', ['done', 'failed'])
def test_real_future_fallback_preserves_normal_result_order_and_next_job(ui, terminal):
    from concurrent.futures import Future
    queued, first = [], Future()
    ui.wx.CallAfter = lambda callback, *args: queued.append((callback, args))
    def submit(*args, **kwargs):
        ui.frame.working = True
        first.add_done_callback(lambda finished: ui.wx.CallAfter(kwargs[terminal], 'original outcome'))
        return first
    ui.frame.run_job.side_effect = submit
    complete, error = Mock(), Mock()
    assert ui.begin('Translate', Mock(), complete, error)
    first.set_result('finished')
    assert len(queued) == 2
    callback, args = queued.pop(0)
    callback(*args)
    (complete if terminal == 'done' else error).assert_called_once_with('original outcome')
    assert ui.state()[0] is False
    ui.frame.working = False
    second = Future()
    def next_job(*args, **kwargs):
        ui.frame.working = True
        return second
    ui.frame.run_job.side_effect = next_job
    assert ui.begin('Next', Mock(), Mock())
    callback, args = queued.pop(0)
    callback(*args)  # the first Future's fallback cannot clear a later job
    assert ui.state()[0] is True
