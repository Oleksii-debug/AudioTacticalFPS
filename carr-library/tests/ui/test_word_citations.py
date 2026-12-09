"""Actual Word dialog callbacks and one borrowed worker with synthetic transport."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import importlib.util
import os
from pathlib import Path
import sys
import threading
import time
from types import ModuleType, SimpleNamespace as N
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from carr_library.ui.academic_library_dialog import AcademicController
from carr_library.citations.bibliography_workbench import BibliographyWorkbench, StylePreview
from carr_library.citations.word_bridge import WordBridge, WordPreview, WordOutcome, _intent
from carr_library.citations.word_records import canonical, fingerprint
from carr_library.ui import word_citations_dialog as ui
from carr_library.ui.citation_styles_dialog import create_citation_styles_dialog

_spec = importlib.util.spec_from_file_location('word_ui_fixtures',
    Path(__file__).parents[1] / 'citations' / 'word_fixtures.py')
fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fixture)


class Control:
    def __init__(self, *args, **kwargs):
        self.parent = args[0] if args else None
        self.value, self.label = kwargs.get('value', ''), kwargs.get('label', '')
        self.choices = list(kwargs.get('choices', ()))
        self.selection, self.checked = -1, []
        self.enabled, self.focused, self.destroyed, self.hidden = True, False, False, False
        self.bindings, self.modal_result = {}, None
    def Bind(self, event, callback): self.bindings[event] = callback
    def SetName(self, name): self.name = name
    def GetName(self): return getattr(self, 'name', '')
    def GetId(self): return id(self)
    def SetValue(self, value): self.value = value
    def GetValue(self): return self.value
    def SetSelection(self, value): self.selection = value
    def GetSelection(self): return self.selection
    def GetCheckedItems(self): return tuple(self.checked)
    def Append(self, value): self.choices.append(value)
    def Clear(self): self.choices.clear(); self.selection = -1
    def Enable(self, value): self.enabled = value
    def SetFocus(self): self.focused = True
    def SetInsertionPoint(self, *args): pass
    def SetMinSize(self, *args): pass
    def SetSizer(self, *args): pass
    def SetEscapeId(self, *args): pass
    def Add(self, *args, **kwargs): pass
    def AddGrowableCol(self, *args): pass
    def Wrap(self, *args): pass
    def IsModal(self): return True
    def EndModal(self, result): self.modal_result = result
    def SetReturnCode(self, result): self.modal_result = result
    def Hide(self): self.hidden = True
    def Destroy(self): self.destroyed = True
    def GetParent(self): return self.parent


@pytest.fixture
def form(tmp_path, monkeypatch):
    wx = ModuleType('wx')
    for name in ('Dialog', 'BoxSizer', 'FlexGridSizer', 'StaticText', 'Choice', 'CheckListBox',
                 'CheckBox', 'Button', 'TextCtrl'):
        setattr(wx, name, Control)
    for index, name in enumerate(('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
        'EXPAND', 'ALL', 'ALIGN_CENTER_VERTICAL', 'TE_MULTILINE', 'TE_READONLY', 'ALIGN_RIGHT',
        'ID_CANCEL', 'ID_OK', 'ID_YES', 'ID_NO', 'EVT_BUTTON', 'EVT_CHOICE', 'EVT_CLOSE',
        'EVT_CHECKLISTBOX', 'EVT_TEXT', 'EVT_CHECKBOX',
        'EVT_WINDOW_DESTROY', 'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'LEFT', 'RIGHT', 'BOTTOM')):
        setattr(wx, name, 1 << index)
    queued = []
    wx.CallAfter = lambda callback, *args: queued.append((callback, args))
    answer = N(value=wx.ID_NO, during=lambda: None)
    questions = []
    def question(*args, **kwargs):
        questions.append((args, kwargs))
        def modal():
            answer.during()
            return answer.value
        return N(ShowModal=modal, Destroy=Mock())
    wx.MessageDialog = question
    wx.TheClipboard = N(Open=Mock(return_value=True), SetData=Mock(return_value=True), Close=Mock())
    wx.TextDataObject = lambda value: value
    monkeypatch.setitem(sys.modules, 'wx', wx)
    library = LibraryApp(tmp_path / 'private')
    workspace = library.create_workspace('Word sources')
    controller = AcademicController(library, workspace)
    row = controller.create(dict(title='Reviewed source', authors=('Smith, Jane',), year='2020'))
    workbench = BibliographyWorkbench(controller)
    snapshot = controller.export(identity=row.id, format='csl-json', include_notes=False)
    preview = StylePreview(workspace, row.id, sha256(snapshot.encode('utf-8')).hexdigest(),
                           'apa', 'en-US', 'literal', ('Reviewed source',), None)
    owner = N(current=True)
    def guard():
        if not owner.current:
            raise ValueError('The original owner is closed or changed.')
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='actual-word-ui-test-worker')
    shutdown = executor.shutdown
    executor.shutdown = Mock(wraps=shutdown)
    calls, approved = [], []
    held = threading.Event(); held.set()
    instances = []
    class SyntheticBridge(WordBridge):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            instances.append(self)
        def run(self, intent=None, *, decision=None, on_preview=None, cancelled=lambda: False, **kwargs):
            if intent is not None:
                _intent(intent)
            self._source()
            calls.append((threading.get_ident(), intent))
            if intent is None:
                return WordOutcome('INSPECTED', 'Synthetic read-only protocol inspection.', fixture.SESSION,
                    'Synthetic.docx', capture=fixture.installed_capture(fixture.proposal()))
            proposal = fixture.proposal()
            token = fingerprint(proposal)
            view = WordPreview(token, 'Synthetic.docx', intent['action'], 'Synthetic finite preview.',
                canonical(proposal['interchange']['references']).decode('ascii'), 60, canonical(proposal))
            decision.offer(token)
            on_preview(view)
            deadline = time.monotonic() + 5
            while not decision.state(token):
                if decision.closed or cancelled():
                    raise InterruptedError('Synthetic stop before a native grant.')
                self._source()
                if time.monotonic() >= deadline:
                    raise TimeoutError('Synthetic approval expired.')
                time.sleep(.005)
            approved.append(token)
            if not held.wait(5):
                raise TimeoutError('Synthetic completion barrier expired.')
            result = WordOutcome('COMPLETED', 'Verified synthetic completion; not actual Word.',
                fixture.SESSION, 'Synthetic.docx', receipt=fixture.receipt(proposal))
            self.last_outcome = result
            return result
    monkeypatch.setattr(ui, 'WordBridge', SyntheticBridge)
    dialog = ui.create_word_citation_dialog(None, workbench, preview, executor=executor, guard=guard)

    def drain():
        while queued:
            callback, args = queued.pop(0)
            callback(*args)

    def until(predicate, seconds=6):
        deadline = time.monotonic() + seconds
        while not predicate():
            drain()
            if time.monotonic() >= deadline:
                raise AssertionError('The actual borrowed-worker callback did not reach its bounded state.')
            time.sleep(.005)
        drain()

    yield N(dialog=dialog, executor=executor, wx=wx, drain=drain, until=until, answer=answer,
        questions=questions, calls=calls, approved=approved, owner=owner, held=held,
        library=library, controller=controller, row=row, workbench=workbench, preview=preview,
        instances=instances, guard=guard, queued=queued)
    held.set()
    dialog.on_destroy(N(GetEventObject=lambda: dialog, GetId=dialog.GetId, Skip=Mock()))
    shutdown(wait=True, cancel_futures=True)
    drain()


def start_preview(form):
    form.dialog.references.checked = [0]
    form.dialog.on_preview()
    form.until(lambda: form.dialog.view is not None)
    assert form.dialog.pending is not None and form.dialog.apply_button.enabled


def test_opening_and_closing_do_not_attach_or_mutate_word_or_shutdown_borrowed_worker(form):
    assert form.calls == [] and not form.dialog.apply_button.enabled
    form.dialog.on_close()
    assert not form.dialog.alive and form.dialog.modal_result == form.wx.ID_CANCEL
    form.executor.shutdown.assert_not_called()
    assert form.calls == []


def test_real_borrowed_worker_inspection_exposes_stable_ids_and_inert_references(form):
    gui_thread = threading.get_ident()
    form.dialog.on_inspect()
    form.until(lambda: form.dialog.pending is None)
    assert form.calls[0][0] != gui_thread and form.calls[0][1] is None
    assert form.dialog.target_ids == [fixture.CITATION]
    assert 'Protocol fixture' not in form.dialog.status.value
    assert 'ref' in form.dialog.references_output.value
    assert form.dialog.copy_button.enabled
    form.dialog.on_copy_references()
    assert form.wx.TheClipboard.SetData.call_count == 1
    assert 'no source or edit authority' in form.dialog.status.value
    form.executor.shutdown.assert_not_called()


def test_preview_never_applies_without_default_no_confirmation(form):
    start_preview(form)
    assert not form.approved
    form.dialog.on_apply()
    assert not form.approved
    assert form.questions[-1][1]['style'] & form.wx.NO_DEFAULT
    assert form.dialog.view is not None
    form.dialog.on_stop()
    form.until(lambda: form.dialog.pending is None)


def test_explicit_yes_keeps_exact_preview_and_actual_completion_visible(form):
    start_preview(form)
    token = form.dialog.view.token
    form.answer.value = form.wx.ID_YES
    form.dialog.on_apply()
    form.until(lambda: form.dialog.pending is None)
    assert form.approved == [token]
    assert 'Verified synthetic completion' in form.dialog.status.value
    assert form.dialog.status.focused and not form.dialog.apply_button.enabled
    assert form.dialog.target_ids == []
    assert form.instances[-1].last_outcome.status == 'COMPLETED'


@pytest.mark.parametrize('change', ['owner', 'root', 'decision', 'preview'])
def test_confirmation_return_rechecks_exact_owner_directory_and_preview(form, tmp_path, change):
    start_preview(form)
    form.answer.value = form.wx.ID_YES
    root_before = form.library.root.stat()
    rename_errors = []
    if change == 'owner':
        form.answer.during = lambda: setattr(form.owner, 'current', False)
    elif change == 'root':
        def replace():
            try:
                form.library.root.rename(tmp_path / 'old-root')
            except PermissionError as error:
                if os.name != 'nt' or getattr(error, 'winerror', None) != 5:
                    raise
                rename_errors.append(error)
                raise
            form.library.root.mkdir()
        form.answer.during = replace
    elif change == 'decision':
        form.answer.during = form.dialog.decision.close
    else:
        form.answer.during = lambda: setattr(form.dialog, 'view', None)
    form.dialog.on_apply()
    assert not form.approved
    if change == 'root':
        current = form.library.root.stat()
        if rename_errors:
            assert len(rename_errors) == 1 and not (tmp_path / 'old-root').exists()
            assert (current.st_dev, current.st_ino) == (root_before.st_dev, root_before.st_ino)
            assert 'approval was not granted' in form.dialog.status.value
        else:
            assert (tmp_path / 'old-root').is_dir()
            assert (current.st_dev, current.st_ino) != (root_before.st_dev, root_before.st_ino)
    form.dialog.cancelled.set()
    if form.dialog.decision is not None:
        form.dialog.decision.close()
    form.until(lambda: form.dialog.pending is None)


def test_stop_after_approval_does_not_erase_a_verified_late_completion(form):
    form.held.clear()
    start_preview(form)
    form.answer.value = form.wx.ID_YES
    form.dialog.on_apply()
    form.until(lambda: bool(form.approved))
    form.dialog.on_stop()
    assert form.dialog.pending is not None
    form.held.set()
    form.until(lambda: form.dialog.pending is None)
    assert 'Verified synthetic completion' in form.dialog.status.value
    assert 'cancelled' not in form.dialog.status.value.lower()


def test_busy_close_requests_stop_and_waits_for_outcome_before_native_destruction(form):
    start_preview(form)
    form.dialog.on_close()
    assert form.dialog.alive and form.dialog.modal_result is None
    form.until(lambda: form.dialog.pending is None)
    assert form.dialog.alive
    form.dialog.on_close()
    assert not form.dialog.alive and form.dialog.modal_result == form.wx.ID_CANCEL
    form.executor.shutdown.assert_not_called()


def test_destroyed_dialog_ignores_all_queued_callbacks_and_retains_worker_cleanup(form):
    start_preview(form)
    old_status, old_output = form.dialog.status.value, form.dialog.output.value
    form.dialog.on_destroy(N(GetEventObject=lambda: form.dialog, GetId=form.dialog.GetId, Skip=Mock()))
    form.until(lambda: form.dialog.pending is None)
    assert form.dialog.status.value == old_status and form.dialog.output.value == old_output
    assert not form.approved
    form.executor.shutdown.assert_not_called()


def test_queued_work_rechecks_original_scope_before_attaching(form):
    blocker, release = threading.Event(), threading.Event()
    def block():
        blocker.set()
        assert release.wait(5)
    first = form.executor.submit(block)
    assert blocker.wait(2)
    try:
        form.dialog.on_inspect()
        form.owner.current = False
    finally:
        release.set()
    first.result(timeout=5)
    form.until(lambda: form.dialog.pending is None)
    assert form.calls == []


@pytest.mark.parametrize('kind', ['none', 'unverified-pinpoint', 'multiple-pinpoints', 'unknown-edit'])
def test_invalid_selection_is_refused_without_attaching_or_mutating(form, kind):
    if kind != 'none':
        form.dialog.references.checked = [0]
    if kind == 'unverified-pinpoint':
        form.dialog.locator.SetValue('12')
    elif kind == 'multiple-pinpoints':
        # Out-of-range IDs never become a fallback to a different reference.
        form.dialog.references.checked = [0, 999]
        form.dialog.locator.SetValue('12')
    elif kind == 'unknown-edit':
        form.dialog.action.SetSelection(1)
    form.dialog.on_preview()
    if kind == 'unverified-pinpoint':
        # The service validates the explicit pinpoint envelope before native launch.
        form.until(lambda: form.dialog.pending is None)
    else:
        assert form.dialog.pending is None
    assert not form.approved and form.calls == []


def test_csl_workbench_hook_borrows_same_worker_and_preserves_exact_host_scope(form, monkeypatch):
    host = N(library=form.library, active=(form.controller.workspace, None), _closing=False, GetParent=lambda: None)
    parent = Control(host)
    style = create_citation_styles_dialog(parent, form.controller, executor=form.executor)
    style.preview = form.preview
    style.workbench = form.workbench
    captured = {}
    child = N(Destroy=Mock())
    def create(parent, workbench, preview, **kwargs):
        captured.update(parent=parent, workbench=workbench, preview=preview, **kwargs)
        def modal():
            kwargs['guard']()
            host.library = LibraryApp(form.library.root.parent / 'other-library')
            with pytest.raises(ValueError):
                kwargs['guard']()
        child.ShowModal = modal
        return child
    monkeypatch.setattr(ui, 'create_word_citation_dialog', create)
    style.on_word()
    assert captured['executor'] is form.executor and captured['preview'] is form.preview
    assert captured['workbench'] is form.workbench
    child.Destroy.assert_called_once()
    form.executor.shutdown.assert_not_called()
    assert 'unavailable' in style.status.value


def test_current_saved_document_regeneration_keeps_its_independent_default_no_boundary(form):
    host = N(library=form.library, active=(form.controller.workspace, None),
             _closing=False, GetParent=lambda: None)
    style = create_citation_styles_dialog(Control(host), form.controller, executor=form.executor)
    style.preview = form.preview
    style.workbench = form.workbench
    style.controls(pending=False)
    assert style.word_button.enabled and style.regenerate_button.enabled
    assert style.word_button.bindings[form.wx.EVT_BUTTON] == style.on_word
    assert style.regenerate_button.bindings[form.wx.EVT_BUTTON] == style.on_regenerate
    style.on_regenerate()
    assert form.questions[-1][0][2] == 'Regenerate citation document'
    assert form.questions[-1][1]['style'] & form.wx.NO_DEFAULT
    assert style.pending is None and form.calls == [] and form.approved == []
    form.executor.shutdown.assert_not_called()


def prepare_stale_pinpoints(form):
    snapshot = form.workbench.check(form.preview)
    records, _ = ui.records_for_style(snapshot, name_mode=form.preview.name_mode)
    form.dialog.capture = fixture.retained_pinpoint_pair(records[0])
    form.dialog.action.SetSelection(2)
    review = form.dialog.current_locator_review(form.dialog.intent())
    assert len(review.labels) == 2
    return review


def pinpoint_modal(form, monkeypatch, checked):
    dialogs = []
    monkeypatch.setattr(Control, 'SetLabel', lambda self, value: setattr(self, 'label', value), raising=False)
    def modal(dialog):
        assert dialog.parent is form.dialog
        assert dialog.pinpoints.GetCheckedItems() == ()
        assert 'current_reference' in dialog.details.value
        assert form.row.id in dialog.details.value
        assert 'snapshot_sha256' in dialog.details.value
        assert len(dialog.pinpoints.choices) == 2
        dialogs.append(dialog)
        dialog.pinpoints.checked = list(checked)
        dialog.confirm.bindings[form.wx.EVT_BUTTON]()
        return dialog.modal_result if dialog.modal_result is not None else form.wx.ID_CANCEL
    monkeypatch.setattr(Control, 'ShowModal', modal, raising=False)
    return dialogs


@pytest.mark.parametrize('checked', [[], [0]], ids=['none', 'only-one-of-two'])
def test_batch_pinpoint_review_never_accepts_an_incomplete_occurrence_check(form, monkeypatch, checked):
    prepare_stale_pinpoints(form)
    dialogs = pinpoint_modal(form, monkeypatch, checked)
    form.answer.value = form.wx.ID_YES
    form.dialog.on_review_locators()
    assert form.dialog.locator_review_token is None
    assert dialogs[0].modal_result is None and dialogs[0].destroyed
    assert 'Every listed pinpoint' in dialogs[0].notice.label
    assert form.questions == [] and form.calls == [] and form.approved == []


def test_all_checked_pinpoints_still_require_an_explicit_default_no_confirmation(form, monkeypatch):
    prepare_stale_pinpoints(form)
    dialogs = pinpoint_modal(form, monkeypatch, [0, 1])
    form.dialog.on_review_locators()
    assert dialogs[0].modal_result == form.wx.ID_OK and dialogs[0].destroyed
    assert form.questions[-1][1]['style'] & form.wx.NO_DEFAULT
    assert form.dialog.locator_review_token is None
    assert form.calls == [] and form.approved == []


def test_complete_batch_review_is_consumed_once_before_separate_preview_and_apply(form, monkeypatch):
    review = prepare_stale_pinpoints(form)
    pinpoint_modal(form, monkeypatch, [0, 1])
    form.answer.value = form.wx.ID_YES
    form.dialog.on_review_locators()
    assert form.dialog.locator_review_token == review.token
    assert form.calls == [] and form.approved == []
    passed = []
    real_run = ui.WordBridge.run
    def run(self, *args, **kwargs):
        passed.append(kwargs.get('reviewed_locators'))
        return real_run(self, *args, **kwargs)
    monkeypatch.setattr(ui.WordBridge, 'run', run)
    form.dialog.on_preview()
    form.until(lambda: form.dialog.view is not None)
    assert form.dialog.locator_review_token is None
    assert passed == [review.token] and form.approved == []
    form.dialog.on_apply()
    form.until(lambda: form.dialog.pending is None)
    assert len(form.approved) == 1 and len(form.questions) == 2
    assert 'Verified synthetic completion' in form.dialog.status.value
    assert form.dialog.locator_review_token is None


@pytest.mark.parametrize('change', ['owner', 'source', 'intent', 'document'])
def test_batch_confirmation_rechecks_every_live_binding_before_retaining_approval(form, monkeypatch, change):
    prepare_stale_pinpoints(form)
    pinpoint_modal(form, monkeypatch, [0, 1])
    form.answer.value = form.wx.ID_YES
    if change == 'owner':
        form.answer.during = lambda: setattr(form.owner, 'current', False)
    elif change == 'source':
        form.answer.during = lambda: form.controller.update(form.row, {'title': 'Changed while reviewing pinpoints'})
    elif change == 'intent':
        form.answer.during = lambda: form.dialog.action.SetSelection(0)
    else:
        form.answer.during = lambda: form.dialog.capture['document'].__setitem__('pid', 999)
    form.dialog.on_review_locators()
    assert form.dialog.locator_review_token is None
    assert form.calls == [] and form.approved == [] and form.dialog.pending is None


def test_each_editable_intent_control_revokes_a_live_pinpoint_review(form):
    dialog = form.dialog
    for control, event in (
        (dialog.action, form.wx.EVT_CHOICE), (dialog.targets, form.wx.EVT_CHOICE),
        (dialog.locator_label, form.wx.EVT_CHOICE), (dialog.references, form.wx.EVT_CHECKLISTBOX),
        (dialog.locator, form.wx.EVT_TEXT), (dialog.prefix, form.wx.EVT_TEXT),
        (dialog.suffix, form.wx.EVT_TEXT), (dialog.verified, form.wx.EVT_CHECKBOX),
        (dialog.suppress_author, form.wx.EVT_CHECKBOX),
    ):
        dialog.locator_review_token = 'a' * 64
        notification = N(Skip=Mock())
        control.bindings[event](notification)
        assert dialog.locator_review_token is None
        notification.Skip.assert_called_once()
    assert form.calls == [] and form.approved == []


def test_changed_source_after_batch_confirmation_is_refused_before_queueing(form, monkeypatch):
    prepare_stale_pinpoints(form)
    pinpoint_modal(form, monkeypatch, [0, 1])
    form.answer.value = form.wx.ID_YES
    form.dialog.on_review_locators()
    assert form.dialog.locator_review_token is not None
    form.controller.update(form.row, {'title': 'A later current source change'})
    form.dialog.on_preview()
    assert form.dialog.pending is None and form.dialog.locator_review_token is None
    assert form.calls == [] and form.approved == []


@pytest.mark.parametrize('boundary', ['inspect', 'stop', 'close', 'destroy'])
def test_inspection_stop_and_owner_end_do_not_retain_batch_pinpoint_authority(form, boundary):
    form.dialog.locator_review_token = 'a' * 64
    if boundary == 'inspect':
        form.dialog.on_inspect()
        form.until(lambda: form.dialog.pending is None)
    elif boundary == 'stop':
        form.dialog.on_stop()
    elif boundary == 'close':
        form.dialog.on_close()
    else:
        form.dialog.on_destroy(N(GetEventObject=lambda: form.dialog, GetId=form.dialog.GetId, Skip=Mock()))
    assert form.dialog.locator_review_token is None
    assert form.approved == []


def test_native_owner_destroy_id_revokes_review_even_with_a_replacement_python_wrapper(form):
    dialog = form.dialog
    captured_id = dialog._owner_window_id
    assert captured_id == dialog.GetId()
    dialog.locator_review_token = 'a' * 64
    dialog.decision = ui.WordDecision()
    dialog.decision.offer('b' * 64)
    replacement = N(GetId=lambda: captured_id)
    assert replacement is not dialog
    event = N(GetEventObject=lambda: replacement, GetId=lambda: captured_id, Skip=Mock())
    dialog.on_destroy(event)
    assert not dialog.alive and dialog.cancelled.is_set()
    assert dialog.decision.closed and dialog.locator_review_token is None
    event.Skip.assert_called_once()


def test_destroying_a_child_window_does_not_revoke_the_live_word_dialog(form):
    dialog = form.dialog
    child = Control(dialog)
    assert child.GetId() != dialog._owner_window_id
    dialog.locator_review_token = 'a' * 64
    dialog.decision = ui.WordDecision()
    dialog.decision.offer('b' * 64)
    event = N(GetEventObject=lambda: child, GetId=child.GetId, Skip=Mock())
    dialog.on_destroy(event)
    assert dialog.alive and not dialog.cancelled.is_set()
    assert not dialog.decision.closed and dialog.locator_review_token == 'a' * 64
    event.Skip.assert_called_once()
    assert form.calls == [] and form.approved == []


def test_queued_completion_after_native_owner_destruction_cannot_touch_word_controls(form):
    start_preview(form)
    dialog = form.dialog
    before = (dialog.status.value, dialog.output.value, dialog.references_output.value)
    dialog.locator_review_token = 'a' * 64
    replacement = N(GetId=lambda: dialog._owner_window_id)
    dialog.on_destroy(N(GetEventObject=lambda: replacement, GetId=replacement.GetId, Skip=Mock()))
    form.until(lambda: dialog.pending is None)
    assert (dialog.status.value, dialog.output.value, dialog.references_output.value) == before
    assert not dialog.alive and dialog.decision.closed and dialog.cancelled.is_set()
    assert dialog.locator_review_token is None and form.approved == []
    form.executor.shutdown.assert_not_called()


# RES-13: the nested Word UI inherits the existing frame language.
def _localized_word(form, language):
    parent = N(GetParent=lambda: N(ui_language=language))
    return ui.create_word_citation_dialog(parent, form.workbench, form.preview,
                                         executor=form.executor, guard=form.guard)


@pytest.mark.parametrize('language,operation,status,kinds', [
    ('en', 'Word operation', 'Word citation operation status',
     ['page', 'chapter', 'section', 'paragraph', 'volume']),
    ('uk', 'Операція Word', 'Стан операції цитування Word',
     ['сторінка', 'розділ книги', 'підрозділ', 'абзац', 'том']),
])
def test_res13_word_localized_controls_and_protocol_identities(form, language, operation, status, kinds):
    dialog = _localized_word(form, language)
    try:
        assert dialog.action.GetName() == operation
        assert dialog.status.GetName() == status
        assert dialog.locator_label.choices == kinds
        assert dialog.references.choices == form.dialog.references.choices
        dialog.references.checked = [0]
        dialog.locator.SetValue('12–14')
        dialog.prefix.SetValue('пор. {джерело}')
        dialog.suffix.SetValue('— дослівно')
        dialog.verified.SetValue(True)
        for index, key in enumerate(('page', 'chapter', 'section', 'paragraph', 'volume')):
            dialog.locator_label.SetSelection(index)
            intent = dialog.intent()
            assert intent['action'] == 'insert_citation'
            item, = intent['items']
            assert item['reference_id'] == form.row.id
            assert item['label'] == key
            assert item['locator'] == '12–14'
            assert item['prefix'] == 'пор. {джерело}'
            assert item['suffix'] == '— дослівно'
            assert item['locator_verified']
        dialog.action.SetSelection(2)
        assert dialog.intent() == {'action': 'regenerate_bibliography', 'citation_id': None, 'items': []}
        assert not form.calls
    finally:
        dialog.on_close()


def test_res13_uk_word_confirmation_is_default_no_and_preserves_document_identity(form):
    dialog = _localized_word(form, 'uk')
    try:
        dialog.references.checked = [0]
        dialog.on_preview()
        form.until(lambda: dialog.view is not None)
        dialog.on_apply()
        args, kwargs = form.questions[-1]
        assert 'Застосувати показану зміну' in args[1]
        assert 'Synthetic.docx' in args[1]
        assert args[2] == 'Застосувати перевірену зміну Word'
        assert kwargs['style'] & form.wx.NO_DEFAULT
        assert not form.approved
        assert dialog.view is not None
        dialog.on_stop()
        form.until(lambda: dialog.pending is None)
        assert not form.approved
    finally:
        dialog.cancelled.set()
        if dialog.decision is not None:
            dialog.decision.close()
        if dialog.pending is not None:
            form.until(lambda: dialog.pending is None)
        dialog.on_close()


def test_res13_uk_word_validation_and_source_diagnostics_are_separate(form):
    dialog = _localized_word(form, 'uk')
    try:
        dialog.on_preview()
        assert 'Зміну Word не поставлено в чергу' in dialog.status.value
        assert 'Виберіть щонайменше одне' in dialog.status.value
        assert not form.calls
        dialog.on_inspect()
        form.until(lambda: dialog.pending is None)
        assert 'Документ: Synthetic.docx' in dialog.output.value
        assert 'Керованих цитат:' in dialog.output.value
        assert 'Synthetic read-only protocol inspection.' in dialog.status.value
        assert dialog.references_output.value
        dialog.on_copy_references()
        assert 'пасивний CSL JSON' in dialog.status.value
        assert form.wx.TheClipboard.SetData.call_args.args[0] == dialog.references_output.value
    finally:
        dialog.on_close()


def test_res13_word_dictionary_preserves_format_fields_and_unique_modal_mnemonics():
    from string import Formatter
    from carr_library.ui.word_labels import WORD_UK
    from carr_library.ui.studio_dialog_language import dialog_translator

    def fields(text):
        return sorted(field for _, field, _, _ in Formatter().parse(text) if field is not None)
    for source, translation in WORD_UK.items():
        assert translation and source != translation
        assert fields(source) == fields(translation)
    buttons = ('I&nspect active Word document', '&Recheck retained pinpoints', '&Preview Word change',
               '&Apply reviewed change', '&Stop', 'Copy &document references as CSL JSON', '&Close')
    nested = ('Con&tinue with checked pinpoints', '&Cancel')
    for language in ('en', 'uk'):
        tr = dialog_translator(N(ui_language=language), WORD_UK)
        for group in (buttons, nested):
            keys = [tr(label).split('&')[1][0].casefold() for label in group]
            assert len(keys) == len(set(keys))
    name = 'Книга {1} — O’Neil.docx'
    template = next(key for key in WORD_UK if key.startswith('Apply the displayed change'))
    assert name in dialog_translator(N(ui_language='uk'), WORD_UK)(template, document=name)


@pytest.mark.parametrize('point', ['GetId', 'SetName', 'Bind', 'SetFocus'])
@pytest.mark.parametrize('destroy_failure', [False, True])
def test_res13_word_failed_construction_releases_only_owned_window(
        form, monkeypatch, point, destroy_failure):
    original_error = RuntimeError('synthetic construction failure')
    destroyed = []
    def fail(*args, **kwargs):
        raise original_error
    def destroy(window):
        destroyed.append(window)
        if destroy_failure:
            raise OSError('synthetic cleanup failure')
        window.destroyed = True
    with monkeypatch.context() as patch:
        patch.setattr(Control, point, fail)
        patch.setattr(Control, 'Destroy', destroy)
        with pytest.raises(RuntimeError) as caught:
            ui.create_word_citation_dialog(None, form.workbench, form.preview,
                executor=form.executor, guard=form.guard)
    assert caught.value is original_error
    assert len(destroyed) == 1
    assert destroyed[0] is not form.dialog
    assert not destroyed[0].alive
    assert not form.executor.shutdown.called
    assert form.calls == [] and form.approved == []


@pytest.mark.parametrize('first', ['accept', 'close'])
def test_res13_pinpoint_modal_settles_only_once_and_ignores_late_events(
        form, monkeypatch, first):
    review = prepare_stale_pinpoints(form)
    ends, dialogs = [], []
    def end(dialog, result):
        ends.append(result)
        dialog.modal_result = result
    monkeypatch.setattr(Control, 'EndModal', end)
    def show(dialog):
        dialogs.append(dialog)
        dialog.pinpoints.checked = list(range(len(review.labels)))
        accept = dialog.confirm.bindings[form.wx.EVT_BUTTON]
        close = dialog.bindings.get(form.wx.EVT_CLOSE,
            lambda event: dialog.EndModal(form.wx.ID_CANCEL))
        if first == 'accept':
            accept()
            close(None)
        else:
            close(None)
            accept()
        accept()
        return dialog.modal_result
    monkeypatch.setattr(Control, 'ShowModal', show, raising=False)
    assert ui._review_pinpoint_rows(form.wx, form.dialog, review) is (first == 'accept')
    dialog = dialogs[0]
    assert dialog.destroyed
    dialog.confirm.bindings[form.wx.EVT_BUTTON]()
    assert ends == [form.wx.ID_OK if first == 'accept' else form.wx.ID_CANCEL]
    assert form.calls == [] and form.approved == []


@pytest.mark.parametrize('command', ['on_inspect', 'on_preview', 'on_review_locators'])
def test_res13_modal_reentry_cannot_start_another_word_command(form, monkeypatch, command):
    review = prepare_stale_pinpoints(form)
    pinpoint_modal(form, monkeypatch, [0, 1])
    form.answer.value = form.wx.ID_YES
    def during():
        form.answer.during = lambda: None
        getattr(form.dialog, command)()
    form.answer.during = during
    form.dialog.on_review_locators()
    assert len(form.questions) == 1
    assert form.dialog.pending is None
    assert form.calls == [] and form.approved == []
    assert form.dialog.locator_review_token == review.token


@pytest.mark.parametrize('revocation', ['stop', 'edit'])
def test_res13_modal_reentry_review_cannot_restore_revoked_authority(form, monkeypatch, revocation):
    prepare_stale_pinpoints(form)
    pinpoint_modal(form, monkeypatch, [0, 1])
    form.answer.value = form.wx.ID_YES
    if revocation == 'stop':
        form.answer.during = form.dialog.on_stop
    else:
        # Even if the visible text ends up identical, the old review was revoked.
        form.answer.during = lambda: form.dialog.invalidate_locator_review(N(Skip=Mock()))
    form.dialog.on_review_locators()
    assert form.dialog.locator_review_token is None
    assert form.calls == [] and form.approved == [] and form.dialog.pending is None


def test_res13_modal_reentry_apply_never_opens_duplicate_confirmation(form):
    form.held.clear()
    start_preview(form)
    form.answer.value = form.wx.ID_YES
    def during():
        form.answer.during = lambda: None
        form.dialog.on_apply()
    form.answer.during = during
    form.dialog.on_apply()
    form.until(lambda: bool(form.approved))
    form.dialog.on_apply()  # A late queued button event while the worker is still held.
    assert len(form.questions) == 1
    assert len(form.approved) == 1
    assert not form.dialog.apply_button.enabled
    form.held.set()
    form.until(lambda: form.dialog.pending is None)
    assert 'Verified synthetic completion' in form.dialog.status.value
