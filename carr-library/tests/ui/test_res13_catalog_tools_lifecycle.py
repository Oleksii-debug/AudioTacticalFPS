"""Exercise the exact dialog job-settlement method without a native wx runtime.

The full UI tests and native probes remain separate. The optional fragment
path supports an isolated replay when the checkout is unavailable.
"""
import ast
import os
from pathlib import Path
import textwrap
from threading import Event
from types import SimpleNamespace

import pytest


@pytest.fixture
def dialog():
    source = os.environ.get('RES13_CATALOG_FRAGMENT')
    if source:
        tree = ast.parse(textwrap.dedent(Path(source).read_text(encoding='utf-8')))
        method = tree.body[0]
    else:
        path = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/catalog_tools_dialog.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                   and node.name == 'LibraryToolsDialog')
        method = next(node for node in cls.body if isinstance(node, ast.FunctionDef)
                      and node.name == '_start')
    namespace = {'wx': SimpleNamespace(ID_CANCEL=7)}
    exec(compile(ast.Module(body=[method], type_ignores=[]), '<catalog _start>', 'exec'), namespace)
    form = SimpleNamespace(_closed=False, pending=False, _request=0, _collection=None,
                           _close_when_idle=False, messages=[], enabled=[], displayed=[],
                           modal=[], same=True, rejected=False)
    form.frame = SimpleNamespace(cancel_event=Event(), working=False, jobs=[])
    form.report = SimpleNamespace(SetValue=lambda value: form.displayed.append(value))
    form._available = lambda: not form.pending and not form._closed and not form.frame.working
    form._enabled = form.enabled.append
    form._message = form.messages.append
    form._same_host = lambda: form.same
    form._tr = lambda message, **values: message.format(**values) if values else message
    form.EndModal = form.modal.append

    def run_job(title, work, done, failed):
        if form.rejected:
            return
        form.frame.cancel_event.clear()
        form.frame.working = True
        form.frame.jobs.append((work, done, failed))

    form.frame.run_job = run_job
    form.start = lambda operation, complete, **kwargs: namespace['_start'](
        form, 'Test', 'c1', operation, complete, **kwargs)
    return form


def begin(form, **kwargs):
    assert form.start(lambda cancelled: 'result', form.displayed.append, **kwargs)
    return form.frame.jobs[-1]


def test_duplicate_success_is_ignored(dialog):
    work, done, failed = begin(dialog)
    done(work())
    done('duplicate')
    assert dialog.displayed == ['result']
    assert dialog.enabled == [False, True]


def test_duplicate_failure_cannot_replace_success(dialog):
    work, done, failed = begin(dialog)
    done(work())
    failed(RuntimeError('late failure'))
    assert not any('late failure' in message for message in dialog.messages)


def test_duplicate_success_cannot_replace_failure(dialog):
    work, done, failed = begin(dialog)
    failed(RuntimeError('first failure'))
    done('unexpected')
    assert dialog.displayed == []
    assert 'first failure' in dialog.messages[-1]


def test_settled_worker_cannot_reenter_service(dialog):
    work, done, failed = begin(dialog)
    done(work())
    with pytest.raises(TimeoutError):
        work()


def test_cancel_after_report_worker_before_ui_delivery(dialog):
    work, done, failed = begin(dialog)
    result = work()
    dialog.frame.cancel_event.set()
    done(result)
    assert dialog.displayed == ['']
    assert 'Report cancelled' in dialog.messages[-1]


def test_cancel_before_work_prevents_service_entry(dialog):
    work, done, failed = begin(dialog)
    dialog.frame.cancel_event.set()
    with pytest.raises(TimeoutError):
        work()


def test_committed_export_survives_late_cancellation(dialog):
    work, done, failed = begin(dialog, committed=True)
    receipt = work()
    dialog.frame.cancel_event.set()
    done(receipt)
    assert dialog.displayed == ['result']


def test_committed_export_scope_change_is_not_retry_notice(dialog):
    work, done, failed = begin(dialog, committed=True)
    receipt = work()
    dialog.same = False
    done(receipt)
    assert dialog.displayed == ['']
    assert 'Export completed' in dialog.messages[-1]
    assert 'Refresh before another operation' not in dialog.messages[-1]


def test_uncommitted_report_scope_change_drops_result(dialog):
    work, done, failed = begin(dialog)
    receipt = work()
    dialog.same = False
    done(receipt)
    assert dialog.displayed == ['']
    assert 'scope changed' in dialog.messages[-1]


def test_committed_export_presentation_failure_is_not_write_failure(dialog):
    def broken(receipt):
        raise RuntimeError('presentation unavailable')
    assert dialog.start(lambda cancelled: 'receipt', broken, committed=True)
    work, done, failed = dialog.frame.jobs[-1]
    done(work())
    assert 'Export completed' in dialog.messages[-1]
    assert 'presentation unavailable' in dialog.messages[-1]


def test_rejected_submission_returns_false_and_reenables(dialog):
    dialog.rejected = True
    assert dialog.start(lambda cancelled: 'result', dialog.displayed.append) is False
    assert dialog.pending is False and dialog.enabled == [False, True]


def test_old_callbacks_do_not_mutate_new_request(dialog):
    work, done, failed = begin(dialog)
    done(work())
    dialog.frame.working = False
    new_work, new_done, new_failed = begin(dialog)
    done('old')
    failed(RuntimeError('old failure'))
    assert dialog.pending and dialog.displayed == ['result']
    new_done(new_work())
    assert dialog.displayed == ['result', 'result']


def test_close_waits_for_acknowledgement_and_suppresses_duplicate(dialog):
    work, done, failed = begin(dialog)
    dialog._close_when_idle = True
    dialog.frame.cancel_event.set()
    failed(TimeoutError('cancelled'))
    done('late')
    assert dialog.modal == [7] and dialog._closed and not dialog.pending
