"""Real saved TXT batches and genuine workers through current Import Center actions.

The peer controls and callback queue model the native boundary only. They fail
if a worker touches a widget or a withdrawn peer. No wx/NVDA claim is made here.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Event, get_ident
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.extract.page_ocr import Config
from carr_library.ingest import worker
from carr_library.ingest.group_policy import AtomicImportGroup
from carr_library.ingest.source_profiles import OriginalTextProfile, LargeTextProfile
from carr_library.ingest.streamed_text import TextProfile
from carr_library.ui.import_center import ImportCenterActions


class Control:
    def __init__(self, owner, value='', selection=-1):
        self.owner, self.value, self.selection = owner, value, selection
        self.items, self.enabled = [], True

    def check(self):
        assert get_ident() == self.owner.main_thread, 'A worker touched a native control.'
        assert self.owner.peer and not self.owner.deleting, 'A dead control was accessed.'

    def GetValue(self):
        self.check()
        return self.value

    def SetValue(self, value):
        self.check()
        self.value = value

    def GetSelection(self):
        self.check()
        return self.selection

    def SetSelection(self, value):
        self.check()
        self.selection = value

    def SetItems(self, values):
        self.check()
        self.items, self.selection = list(values), -1

    def Enable(self):
        self.check()
        self.enabled = True

    def Disable(self):
        self.check()
        self.enabled = False

    def SetFocus(self):
        self.check()


class Frame:
    """The existing None-admission contract with one real retained executor."""
    def __init__(self, library):
        self.library, self.working, self._closing = library, False, False
        self.cancel_event = Event()
        self.book = None
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.jobs, self.next_start = [], None

    def run_job(self, title, operation, done, *, failed):
        assert not self.working
        self.working = True
        self.cancel_event.clear()
        start = self.next_start or Event()
        if self.next_start is None:
            start.set()
        self.next_start = None
        job = SimpleNamespace(title=title, done=done, failed=failed, start=start,
            returned=Event(), release=Event(), value=None, error=None)

        def execute():
            try:
                assert start.wait(90), 'The test did not release the admitted worker.'
                job.value = operation()
            except BaseException as error:
                job.error = error
            finally:
                job.returned.set()
                assert job.release.wait(90), 'The test did not release its genuine result.'

        self.jobs.append(job)
        job.future = self.executor.submit(execute)
        return None

    def ready(self, index=-1):
        job = self.jobs[index]
        assert job.returned.wait(90), 'The genuine current operation did not return.'
        assert not job.future.done(), 'The real result hold was lost.'
        return job

    def deliver(self, index=-1):
        job = self.ready(index)
        job.release.set()
        job.future.result(timeout=10)
        self.working = False
        if job.error is None:
            job.done(job.value)
        else:
            job.failed(job.error)
        return job

    def close(self):
        self.cancel_event.set()
        for job in self.jobs:
            job.start.set()
            job.release.set()
        self.executor.shutdown(wait=True, cancel_futures=True)


class Center(ImportCenterActions):
    def __init__(self, library, workspace):
        self.main_thread, self.peer, self.deleting = get_ident(), True, False
        self.frame = Frame(library)
        self.library, self.workspace = library, workspace
        self.closed = self.busy = False
        self.batch, self.summaries = None, ()
        self.collection_ids = [None]
        self.collection = Control(self, selection=0)
        self.languages, self.recursive = Control(self), Control(self, True)
        self.atomic_txt = Control(self, False)
        self.ocr_config = Config()
        self.scan_files, self.scan_timeout = Control(self, 10), Control(self, 60)
        self.batches, self.rows = Control(self), Control(self)
        self.details, self.status = Control(self), Control(self)
        self.cancel, self.continue_folder = Control(self), Control(self)
        self.cancel.Disable()
        self.continue_folder.Disable()
        self.mutable = [self.collection, self.recursive, self.atomic_txt,
            self.scan_files, self.scan_timeout, self.batches, self.continue_folder]

    def __bool__(self):
        assert get_ident() == self.main_thread, 'A worker queried a native peer.'
        return self.peer

    def IsBeingDeleted(self):
        assert get_ident() == self.main_thread, 'A worker queried a native peer.'
        return self.deleting


@pytest.fixture
def center(tmp_path, monkeypatch):
    pending = Queue()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        CallAfter=lambda function: pending.put(function), ID_CANCEL=5101))
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Explicit atomic original TXT')
    view = Center(app, workspace)
    view.pending = pending
    view.selected_root = tmp_path / 'selected'
    view.selected_root.mkdir()
    view.originals = {
        'one.txt': 'Railway original evidence.\r\n\f\fДругий фрагмент.'.encode('utf-8'),
        'two.txt': 'Druhý pôvodný text.\fSecond exact source.'.encode('utf-8'),
    }
    for name, raw in view.originals.items():
        (view.selected_root / name).write_bytes(raw)
    try:
        yield view
    finally:
        view.frame.close()
        assert app.close_search() is True


def pump(view):
    while True:
        try:
            callback = view.pending.get_nowait()
        except Empty:
            return
        callback()


def plan(view, *, atomic=True):
    view.atomic_txt.SetValue(atomic)
    view.plan((view.selected_root,))
    job = view.frame.deliver()
    assert job.error is None, repr(job.error)
    assert view.batch['counts']['queued'] == 2
    return deepcopy(view.batch)


def bytes_of_batch(view, batch):
    return (view.library.root / 'import-batches' / (batch['batch_id'] + '.json')).read_bytes()


def no_requests(root):
    path = root / 'import-requests'
    return not path.exists() or not any(path.iterdir())


def test_new_checked_plan_captures_profile_and_choices_without_starting_import(center):
    center.atomic_txt.SetValue(True)
    gate = center.frame.next_start = Event()
    center.plan((center.selected_root,))
    assert center.busy and not center.atomic_txt.enabled
    center.atomic_txt.SetValue(False)
    center.scan_files.SetValue(1)
    center.scan_timeout.SetValue(1)
    center.recursive.SetValue(False)
    gate.set()
    job = center.frame.deliver()
    assert job.error is None, repr(job.error)
    saved = center.batch
    assert saved['version'] == 3
    assert saved['source_profile'] == OriginalTextProfile(64*1024**2, 8*1024**2, 256).to_dict()
    assert saved['scan']['file_budget'] == 10 and saved['scan']['timeout'] == 60
    assert saved['recursive'] is True and saved['total'] == 2
    assert 'atomic_group' not in saved
    assert center.library.browse(center.workspace) == () and no_requests(center.library.root)
    assert all((center.selected_root / name).read_bytes() == raw
               for name, raw in center.originals.items())


@pytest.mark.parametrize('late', ['cancel', 'withdraw', 'root-rebound'])
def test_actual_group_keeps_captured_choice_and_committed_result_through_late_delivery(
        center, monkeypatch, tmp_path, late):
    before = plan(center)
    root = center.library.root
    executor = center.frame.executor
    actual_invoke, calls = worker._invoke, []

    def invoke(message, **options):
        value = actual_invoke(message, **options)
        calls.append((deepcopy(message), deepcopy(value)))
        return value

    monkeypatch.setattr(worker, '_invoke', invoke)
    center.run()
    center.atomic_txt.SetValue(False)
    job = center.frame.ready()
    assert job.error is None, repr(job.error)
    assert len(calls) == 1 and calls[0][0]['action'] == 'import_group'
    assert calls[0][0]['atomic_group'] == AtomicImportGroup().to_dict()
    assert {row['request_id'] for row in calls[0][0]['requests']} == {
        row['request_id'] for row in before['rows']}
    assert calls[0][1]['state'] == 'complete' and calls[0][1]['completed'] == 2
    assert job.value['counts']['complete'] == 2
    assert all(row['result']['isolated'] for row in job.value['rows'])
    with center.library.read(center.workspace) as db:
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 2
    displayed = deepcopy(center.batch)
    old_status = center.status.value
    if late == 'cancel':
        center.cancel_operation()
    elif late == 'withdraw':
        center._withdraw()
        center.peer = False
    else:
        center.library.root = tmp_path / 'different-root'
    pump(center)
    center.frame.deliver()
    after = (deepcopy(center.batch), center.status.value)
    job.done(job.value)
    job.failed(RuntimeError('duplicate late callback'))
    assert (center.batch, center.status.value) == after
    if late == 'cancel':
        assert center.batch['counts']['complete'] == 2
    else:
        assert center.batch == displayed
        if late == 'withdraw':
            assert center.status.value == old_status
    center.library.root = root
    reopened = LibraryApp(root)
    try:
        saved = reopened.import_batch(center.workspace, before['batch_id'])
        assert saved['counts']['complete'] == 2
        assert saved['source_profile'] == before['source_profile']
        assert [row['request_id'] for row in saved['rows']] == [
            row['request_id'] for row in before['rows']]
        assert center.frame.executor is executor
        first, = reopened.search(center.workspace, 'Railway original evidence')
        assert reopened.copy(center.workspace, first.ref, first.revision, 'quote') == 'Railway original evidence'
        assert all((center.selected_root / name).read_bytes() == raw
                   for name, raw in center.originals.items())
    finally:
        assert reopened.close_search() is True


def test_unchecked_plan_and_execution_keep_ordinary_public_defaults(center, monkeypatch):
    before = plan(center, atomic=False)
    assert before['version'] == 1 and 'source_profile' not in before
    actual, seen = center.library.run_import_batch, []

    def observed(*arguments, **options):
        seen.append(dict(options))
        return actual(*arguments, **options)

    monkeypatch.setattr(center.library, 'run_import_batch', observed)
    center.run()
    job = center.frame.deliver()
    assert job.error is None, repr(job.error)
    pump(center)
    assert 'atomic_group' not in seen[0]
    assert center.batch['counts']['complete'] == 2
    assert center.library.import_batch(center.workspace, before['batch_id'])['version'] == 1


@pytest.mark.parametrize('profile', [None, TextProfile(), LargeTextProfile(1024**2)],
                         ids=['ordinary', 'streamed', 'large-fragments'])
def test_checked_start_refuses_existing_nonoriginal_plan_without_worker_or_rewrite(center, profile):
    if profile is None:
        saved = center.library.plan_import_batch(center.workspace, [center.selected_root])
    else:
        saved = center.library.plan_import_batch_page(center.workspace, [center.selected_root],
                                                      source_profile=profile)
    center._display(saved)
    before = bytes_of_batch(center, saved)
    center.atomic_txt.SetValue(True)
    center.run()
    assert not center.frame.jobs and not center.busy
    assert 'saved original-TXT plan' in center.status.GetValue()
    assert bytes_of_batch(center, saved) == before and no_requests(center.library.root)


@pytest.mark.parametrize('change', ['non-txt', 'over-group-size'])
def test_changed_ui_snapshot_refuses_before_admission_without_rewriting_saved_plan(center, change):
    saved = plan(center)
    before = bytes_of_batch(center, saved)
    jobs = len(center.frame.jobs)
    row = center.batch['rows'][0]
    if change == 'non-txt':
        row['source'] = str(Path(row['source']).with_suffix('.pdf'))
        row['manifest']['mime'] = 'application/pdf'
    else:
        row['manifest']['size'] = 64*1024**2 + 1
    center.run()
    assert len(center.frame.jobs) == jobs and not center.busy
    assert bytes_of_batch(center, saved) == before and no_requests(center.library.root)


def test_cancel_before_admission_keeps_exact_plan_and_genuine_retry_uses_same_requests(center):
    saved = plan(center)
    before = bytes_of_batch(center, saved)
    gate = center.frame.next_start = Event()
    center.run()
    center.cancel_operation()
    gate.set()
    cancelled = center.frame.deliver()
    assert isinstance(cancelled.error, InterruptedError)
    assert bytes_of_batch(center, saved) == before and no_requests(center.library.root)
    center.run()
    result = center.frame.deliver()
    assert result.error is None, repr(result.error)
    assert center.batch['counts']['complete'] == 2
    assert [row['request_id'] for row in center.batch['rows']] == [
        row['request_id'] for row in saved['rows']]


@pytest.mark.parametrize('change', ['window', 'library', 'root', 'workspace'])
def test_changed_owner_before_admission_touches_no_new_library_or_dead_controls(
        center, tmp_path, change):
    saved = plan(center)
    root = center.library.root
    before = bytes_of_batch(center, saved)
    gate = center.frame.next_start = Event()
    center.run()
    other = tmp_path / 'not-admitted'
    if change == 'window':
        center._withdraw()
        center.peer = False
    elif change == 'library':
        center.frame.library = object()
    elif change == 'root':
        center.library.root = other
    else:
        center.workspace = 'different-workspace'
    gate.set()
    job = center.frame.deliver()
    assert isinstance(job.error, InterruptedError)
    assert not other.exists()
    assert (root / 'import-batches' / (saved['batch_id'] + '.json')).read_bytes() == before
    assert no_requests(root)
    center.library.root = root
