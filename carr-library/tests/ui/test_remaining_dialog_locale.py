"""Presentation/focus regressions with explicit wx doubles; native proof is separate."""
from dataclasses import replace
from hashlib import sha256
import importlib.util
from pathlib import Path
import sys
from threading import Event
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from carr_library.audio.book_audio import BookAudioService
from carr_library.audio.book_batch import BookBatchService, select_books
from carr_library.ui import book_batch_dialog as books
from carr_library.ui import portable_sync as snapshots
from carr_library.ui import source_review as reviews
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.audio.test_book_plans import library, make_plan
from tests.ui.test_source_review import pdf_case, frame_for, session, reviews as stored_reviews


def native_double():
    wx = ModuleType('wx')
    for index, name in enumerate(('ID_OK', 'ID_CANCEL', 'ID_YES', 'ID_NO', 'ID_CLOSE', 'ID_ANY',
            'VERTICAL', 'HORIZONTAL', 'TE_MULTILINE', 'TE_READONLY', 'EXPAND', 'ALL', 'LEFT',
            'RIGHT', 'TOP', 'BOTTOM', 'ALIGN_RIGHT', 'DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER',
            'VSCROLL', 'TAB_TRAVERSAL', 'YES_NO', 'NO_DEFAULT', 'ICON_WARNING', 'FD_OPEN',
            'FD_FILE_MUST_EXIST', 'OK', 'CANCEL')):
        setattr(wx, name, 1 << index)
    for name in ('EVT_BUTTON', 'EVT_TEXT', 'EVT_CHECKBOX', 'EVT_CHOICE', 'EVT_LISTBOX', 'EVT_CLOSE', 'EVT_WINDOW_DESTROY'):
        setattr(wx, name, name)
    wx.NOT_FOUND = -1
    wx.created, wx.events, wx.focus = [], [], None
    wx.dialog_result, wx.selected_path = wx.ID_CANCEL, ''
    wx.CallAfter = lambda callback, *args: callback(*args)
    wx.Window = NS(FindFocus=lambda: wx.focus)

    class Control:
        def __init__(self, parent=None, *args, **kwargs):
            self.parent, self.children, self.bindings = parent, [], {}
            if isinstance(parent, Control):
                parent.children.append(self)
            self.label = kwargs.get('label', args[1] if len(args) > 1 else '')
            self.title = kwargs.get('title', '')
            self.value = kwargs.get('value', False if self.kind == 'CheckBox' else '')
            self.style, self.name = kwargs.get('style', 0), ''
            self.items, self.selection = list(kwargs.get('choices', [])), wx.NOT_FOUND
            self.enabled, self.destroyed, self.default = True, False, False
            self.id = kwargs.get('id', args[0] if args else len(wx.created) + 100)
            wx.created.append(self)

        def GetParent(self): return self.parent
        def GetChildren(self): return self.children
        def GetId(self): return self.id
        def SetName(self, value): self.name = value
        def GetName(self): return self.name
        def SetLabel(self, value): self.label = value
        def GetLabel(self): return self.label
        def GetTitle(self): return self.title
        def GetValue(self): return self.value
        def SetValue(self, value): self.value = value
        def ChangeValue(self, value): self.value = value
        def IsEnabled(self): return self.enabled
        def IsShown(self): return not self.destroyed
        def Enable(self, value=True):
            wx.events.append(('enable', self, value, self.HasFocus()))
            self.enabled = bool(value)
        def Disable(self): self.Enable(False)
        def SetFocus(self):
            assert self.enabled and not self.destroyed
            wx.events.append(('focus', self))
            wx.focus = self
        def HasFocus(self): return wx.focus is self
        def Bind(self, event, callback): self.bindings[event] = callback
        def SetDefault(self): self.default = True
        def SetEscapeId(self, value): self.escape = value
        def EndModal(self, value): wx.dialog_result = value
        def ShowModal(self): return wx.dialog_result
        def GetPath(self): return wx.selected_path
        def Destroy(self): self.destroyed = True
        def SetSizer(self, value): self.sizer = value
        def SetMinSize(self, value): pass
        def SetScrollRate(self, *args): pass
        def SetMaxLength(self, value): pass
        def SetInsertionPoint(self, value): pass
        def Add(self, *args, **kwargs): pass
        def SetSelection(self, index): self.selection = index
        def GetSelection(self): return self.selection
        def GetStringSelection(self): return self.items[self.selection]
        def SetItems(self, items): self.items = list(items)
        def SetYesNoLabels(self, yes, no): self.answers = yes, no
        def FindWindow(self, identity):
            for child in self.children:
                if child.id == identity:
                    return child
            raise AssertionError('The fixture has no declared standard button.')
        def CreateStdDialogButtonSizer(self, flags):
            wx.Button(self, wx.ID_OK, label='OK')
            wx.Button(self, wx.ID_CANCEL, label='Cancel')
            return wx.BoxSizer(wx.HORIZONTAL)
        def __enter__(self): return self
        def __exit__(self, *args): self.Destroy()

    for name in ('Frame', 'Dialog', 'MessageDialog', 'FileDialog', 'DirDialog', 'TextCtrl', 'StaticText',
                 'Button', 'CheckBox', 'BoxSizer', 'GridSizer', 'WrapSizer', 'ScrolledWindow', 'ListBox', 'Choice'):
        setattr(wx, name, type(name, (Control,), {'kind': name}))
    return wx


def preceding_label(control):
    siblings = control.parent.children
    previous = siblings[siblings.index(control) - 1]
    assert previous.kind == 'StaticText'
    assert previous.label == control.GetName()
    return previous


def assert_enabled_focus_handoff(wx, expected):
    assert wx.focus is expected and expected.IsEnabled()
    assert not any(event[0] == 'enable' and event[2] is False and event[3] for event in wx.events)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_review_chrome_changes_without_changing_full_source_or_recording_review(pdf_case, language):
    wx = native_double()
    parent = NS(ui_language=language)
    current = session(pdf_case)
    original = current.page.preview
    dialog = reviews.ReviewDialog(wx, parent, current, Mock())
    fields = [control for control in dialog.dialog.children if control.kind == 'TextCtrl']
    assert len(fields) == 4
    for field in fields:
        preceding_label(field)
    guidance, source, reviewer, status = fields
    assert source.GetValue() == original
    assert source.style & wx.TE_READONLY
    assert source.GetName() == ('Full extracted PDF page text' if language == 'en' else 'Повний вилучений текст сторінки PDF')
    assert status.GetValue() == ('Unverified. No independent text review is recorded.' if language == 'en'
                                 else 'Не перевірено. Незалежну перевірку тексту не записано.')
    # wxMSW omits a readonly single-line EDIT from keyboard traversal.
    assert status.style & wx.TE_READONLY and status.style & wx.TE_MULTILINE
    assert guidance.HasFocus() and not dialog.confirmed.GetValue() and not dialog.record.IsEnabled()
    assert dialog.show() is None and stored_reviews(pdf_case) == ()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_review_keeps_reviewer_literal_and_captured_locale_in_validation(pdf_case, language):
    wx = native_double()
    parent = NS(ui_language=language)
    current = session(pdf_case)
    reviewer = 'Reviewer {source} & Україна — Independent text review recorded by'
    page = replace(current.page, review=('raw', None, None, reviewer, 1))
    tr = dialog_translator(parent, reviews._REVIEW_UK)
    assert reviewer in reviews._review_status(page, tr)
    if language == 'en':
        assert reviews._review_status(page, tr) == page.status
    dialog = reviews.ReviewDialog(wx, parent, current, Mock())
    parent.ui_language = 'en' if language == 'uk' else 'uk'
    dialog._accept()
    assert dialog.status.GetValue() == ("Enter the independent reviewer's name or reference." if language == 'en'
                                        else 'Введіть ім’я або посилання на незалежного рецензента.')
    assert dialog.status.HasFocus() and dialog.decision is None and stored_reviews(pdf_case) == ()
    opaque = 'Opaque {error} & C:/Дані/Original.pdf'
    dialog._error(ValueError(opaque))
    assert dialog.status.GetValue() == opaque


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_review_worker_uses_same_scope_and_literal_identity_with_captured_messages(pdf_case, language):
    frame, panel = frame_for(pdf_case)
    frame.ui_language = language
    reviewer = 'Synthetic reviewer {literal} & Україна'
    actions = reviews.SourceReviewActions(frame, native_double(),
        dialog_factory=lambda *args: NS(show=lambda: reviewer))
    actions.review()
    title, operation, done = frame.run_job.call_args.args
    failed = frame.run_job.call_args.kwargs['failed']
    assert title == ('Recording independent PDF text review' if language == 'en' else 'Запис незалежної перевірки тексту PDF')
    frame.ui_language = 'en' if language == 'uk' else 'uk'
    done(operation())
    assert stored_reviews(pdf_case) == ((reviewer, 1),)
    assert ('Printed page numbering was not approved.' if language == 'en'
            else 'Друковану нумерацію сторінок не схвалено.') in frame.report.call_args.args[0]
    failed(ValueError('The library or topic changed before the operation started.'))
    assert frame.report.call_args.args[0] == ('Review not recorded: The library or topic changed before the operation started.' if language == 'en'
        else 'Перевірку не записано: Бібліотека або тема змінилися до початку операції.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_revoke_decline_preserves_review_and_localizes_owned_confirmation(pdf_case, language):
    session(pdf_case).approve('Synthetic reviewer', confirmed=True)
    frame, panel = frame_for(pdf_case)
    frame.ui_language = language
    wx = native_double()
    wx.dialog_result = wx.ID_NO
    actions = reviews.SourceReviewActions(frame, wx)
    actions.revoke()
    prompt = next(item for item in wx.created if item.kind == 'MessageDialog')
    assert prompt.destroyed and not frame.run_job.called
    assert stored_reviews(pdf_case) == (('Synthetic reviewer', 1),)
    assert frame.report.call_args.args[0] == ('Review left unchanged.' if language == 'en' else 'Перевірку залишено без змін.')
    if language == 'uk':
        assert prompt.answers == ('Так', 'Ні')
    panel.grid.control.SetFocus.assert_called_once()


@pytest.fixture
def trust_ui(monkeypatch):
    wx = native_double()
    monkeypatch.setitem(sys.modules, 'wx', wx)
    source = Path(reviews.__file__).with_name('trust_status.py')
    name = 'carr_library.ui._remaining_trust_probe'
    spec = importlib.util.spec_from_file_location(name, source)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return wx, module


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_signed_permission_text_and_identity_stay_literal_until_explicit_acceptance(trust_ui, language):
    wx, ui = trust_ui
    original = 'Product: literal {product}\nTerms supplied by the owner:\nThe signed entitlement is valid.\n\nGrant sequence: 99\nУмови & {literal}'
    review = NS(description=original, raw=original.encode(), digest=sha256(original.encode()).hexdigest())
    dialog = ui.GrantReviewDialog(NS(ui_language=language), review)
    preceding_label(dialog.text)
    assert dialog.review is review and dialog.text.GetValue() == original
    assert dialog.text.HasFocus() and not dialog.import_button.IsEnabled()
    assert not dialog.accepted.GetValue()
    dialog.accepted.SetFocus()
    dialog.accepted.SetValue(True)
    dialog.accepted.bindings[wx.EVT_CHECKBOX](None)
    assert dialog.import_button.IsEnabled() and dialog.text.GetValue() == original
    assert dialog.GetTitle() == ('Review signed permission' if language == 'en' else 'Перегляд підписаного дозволу')
    assert dialog.text.GetName() == ('Signed permission and owner terms' if language == 'en' else 'Підписаний дозвіл та умови власника')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_trust_status_localizes_only_owned_paragraphs_and_keeps_source_details(trust_ui, language):
    wx, ui = trust_ui
    tr = dialog_translator(NS(ui_language=language), ui._TRUST_UK)
    opaque = 'Provider {literal} & C:/Дані\nValid until: keep exactly'
    raw = 'The signed entitlement is valid.\n\nGrant sequence: 17\n\nValid until: 2030-01-02T03:04:05+00:00\n\n' + opaque
    output = ui._status_text(raw, tr)
    assert output.endswith(opaque)
    assert '17' in output and '2030-01-02T03:04:05+00:00' in output
    assert output.startswith('The signed entitlement is valid.' if language == 'en' else 'Підписаний дозвіл чинний.')
    if language == 'en':
        assert output == raw
    controller = NS(entitlement=None, refresh=None, updates=None, status_text=lambda: raw)
    dialog = ui.TrustStatusDialog(NS(ui_language=language), controller)
    preceding_label(dialog.text)
    assert dialog.text.GetValue() == output and dialog.text.HasFocus() and not dialog.buttons
    assert dialog.text.GetName() == ('License and update status' if language == 'en' else 'Стан ліцензії та оновлень')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('route', ['permission', 'update'])
def test_trust_picker_cancel_preserves_controller_and_modal(trust_ui, language, route):
    wx, ui = trust_ui
    frame = NS(ui_language=language, run_job=Mock())
    controller = NS(entitlement=object(), refresh=None, updates=object())
    dialog = ui.TrustStatusDialog(frame, controller, status_text='Opaque {status}')
    (dialog.on_import if route == 'permission' else dialog.on_update)()
    assert not frame.run_job.called and not dialog.destroyed and wx.dialog_result == wx.ID_CANCEL
    chooser = next(item for item in wx.created if item.kind == ('FileDialog' if route == 'permission' else 'DirDialog'))
    assert chooser.destroyed and dialog.controller is controller


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_trust_worker_captures_locale_without_changing_review_object(trust_ui, language):
    wx, ui = trust_ui
    frame = NS(ui_language=language, run_job=Mock(), report=Mock(), cancel_event=Event())
    controller = NS(preview_file=Mock(return_value=object()), entitlement=object(), refresh=None, updates=None)
    view = ui.TrustStatusDialog(frame, controller, status_text='Literal {status}')
    wx.dialog_result, wx.selected_path = wx.ID_OK, 'C:/Дані/{literal} & signed.json'
    view.on_import()
    title, operation = frame.run_job.call_args.args
    assert title == ('Verify signed permission file' if language == 'en' else 'Перевірка файлу підписаного дозволу')
    frame.ui_language = 'en' if language == 'uk' else 'uk'
    result = operation()
    assert result is controller.preview_file.return_value
    controller.preview_file.assert_called_once_with(wx.selected_path)
    frame.run_job.call_args.kwargs['failed'](ValueError('Opaque rejected detail'))
    assert frame.report.call_args.args[0].startswith('The signed permission could not be verified.' if language == 'en'
                                                  else 'Не вдалося перевірити підписаний дозвіл.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_signed_update_review_displays_the_exact_release_document_and_cancel_writes_nothing(trust_ui, language):
    wx, ui = trust_ui
    frame = NS(ui_language=language, run_job=Mock())
    release = NS(product='literal {product}', channel='stable', version='1.2', build=3,
        source_commit='a' * 40, data_schema=1, target='windows-x64', length=123, sha256='b' * 64,
        notes='Notes {literal} & Україна')
    original = ui.release_text(release)
    ui.show_update_review(frame, object(), 'C:/repository', release)
    dialog = next(item for item in wx.created if item.kind == 'Dialog')
    text = next(item for item in dialog.children if item.kind == 'TextCtrl')
    preceding_label(text)
    assert text.GetValue() == original and release.notes in text.GetValue()
    assert dialog.destroyed and not frame.run_job.called


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_book_review_localizes_chrome_and_keeps_exact_source_output_and_fingerprints(library, tmp_path, language):
    app, workspace, *_ = library
    plans = (make_plan(library), make_plan(library, item=library[3]))
    batch = select_books(plans, title='Batch {literal} & Україна')
    output = tmp_path / 'Output {literal} & Україна'
    output.mkdir()
    service = BookBatchService(BookAudioService(app, workspace))
    reviewed = service.review(batch, (output, output), plans=plans)
    before = tuple(plan.to_dict() for plan in plans), batch.to_dict(), reviewed.fingerprint
    tr = dialog_translator(NS(ui_language=language), books._BOOK_UK)
    text = books.review_text(batch, plans, reviewed, tr=tr)
    assert text.startswith('PREVIEW — no audio has started.' if language == 'en' else 'ПОПЕРЕДНІЙ ПЕРЕГЛЯД — аудіо не запущено.')
    for literal in (batch.title, reviewed.fingerprint, str(output), *(plan.source['title'] for plan in plans), *(plan.role.voice for plan in plans)):
        assert literal in text
    assert before == (tuple(plan.to_dict() for plan in plans), batch.to_dict(), reviewed.fingerprint)
    if language == 'en':
        assert text == books.review_text(batch, plans, reviewed)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_book_measured_formatter_keeps_literal_notice_names_and_exact_frame_mapping(language):
    value = dict(approval_sha256='a' * 64, output='C:/Вивід/{literal}.zip',
        content=dict(pcm=dict(frames=16000, sample_rate=8000), notice='Original {notice} & provenance',
            parts=[dict(index=1, start_frame=0, end_frame=16000, frames=16000, name='Part {literal}.wav')]))
    tr = dialog_translator(NS(ui_language=language), books._BOOK_UK)
    text = books.duration_text(value, tr=tr)
    assert value['output'] in text and value['content']['notice'] in text and 'Part {literal}.wav' in text
    assert '16000' in text and '8000' in text and '2.000000' in text
    if language == 'en':
        assert text == books.duration_text(value)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_book_constructor_names_progress_and_state_are_localized_without_protocol_rewrites(library, language):
    wx = native_double()
    app, workspace, *_ = library
    frame = NS(library=app, active=(workspace, None), ui_language=language, _closing=False,
        cancel_event=Event(), run_job=Mock(return_value=True), working=False, busy=False)
    view = books.BookBatchDialog(frame, wx_module=wx)
    try:
        assert view.title.GetValue() == 'Book audio batch'
        assert view.template.GetValue() == '{index:04d} - {book} - {part}'
        assert tuple(view.mode.items) == books.MODES and tuple(view.format.items) == books.FORMATS
        assert view.voice.GetSelection() == wx.NOT_FOUND
        for field in (view.title, view.selected, view.voice, view.language, view.report_box):
            preceding_label(field)
        assert view.title.GetName() == ('Batch title' if language == 'en' else 'Назва добірки')
        assert view.buttons['cancel'].GetLabel() == ('Cancel invocation' if language == 'en' else 'Скасувати запуск')
        view.selected.SetFocus()
        view.begin('Running reviewed book batch', lambda: 'literal result', lambda result: None)
        assert frame.run_job.call_args.args[0] == ('Running reviewed book batch' if language == 'en' else 'Виконання переглянутої добірки книг')
        assert_enabled_focus_handoff(wx, view.report_box)
        frame.ui_language = 'en' if language == 'uk' else 'uk'
        view.dispatch('cancel')
        assert view.action == 'cancel' and view.cancel.is_set()
        assert view.report_box.GetValue().startswith('Stop requested;' if language == 'en' else 'Запитано зупинку;')
        view.buttons['cancel'].SetFocus()
        wx.events.clear()
        frame.run_job.call_args.kwargs['failed'](ValueError('Book operation stopped before starting.'))
        assert_enabled_focus_handoff(wx, view.report_box)
        assert view.report_box.GetValue() == ('Book operation stopped before starting.' if language == 'en' else 'Операцію з книгою зупинено до початку.')
    finally:
        view.dispose()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('focused', ['report_box', 'close'])
def test_book_busy_controls_preserve_usable_focus(library, language, focused):
    wx = native_double()
    app, workspace, *_ = library
    frame = NS(library=app, active=(workspace, None), ui_language=language, _closing=False)
    view = books.BookBatchDialog(frame, wx_module=wx)
    try:
        control = view.report_box if focused == 'report_box' else view.buttons['close']
        control.SetFocus()
        wx.events.clear()
        view.busy = True
        view.controls()
        assert control.HasFocus()
        assert not any(event[0] == 'focus' for event in wx.events)
    finally:
        view.dispose()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('focused', ['preview', 'report_box', 'close'])
def test_book_accepted_submission_preserves_owned_focus_after_shared_status(library, language, focused):
    wx = native_double()
    app, workspace, *_ = library
    frame = NS(library=app, active=(workspace, None), ui_language=language, _closing=False,
        cancel_event=Event(), working=False, busy=False, status=wx.TextCtrl())
    def run_job(label, operation, done, failed):
        frame.status.SetFocus()  # The real DesktopFrame.run_job reports its title here.
        return True
    frame.run_job = run_job
    view = books.BookBatchDialog(frame, wx_module=wx)
    try:
        selected = view.report_box if focused == 'report_box' else view.buttons[focused]
        selected.SetFocus()
        wx.events.clear()
        view.begin('Reviewing exact ordered book destinations', lambda: None, lambda result: None)
        expected = view.buttons['close'] if focused == 'close' else view.report_box
        assert_enabled_focus_handoff(wx, expected)
        assert view.busy and view.buttons['cancel'].IsEnabled() and not view.buttons['preview'].IsEnabled()
        assert ('focus', frame.status) in wx.events
    finally:
        view.dispose()


@pytest.mark.parametrize('boundary', ['scope', 'closing', 'new_token', 'completed', 'other_focus'])
def test_book_submission_focus_never_overrides_changed_owner_or_newer_result(library, boundary):
    wx = native_double()
    app, workspace, *_ = library
    frame = NS(library=app, active=(workspace, None), ui_language='en', _closing=False,
        cancel_event=Event(), working=False, busy=False, status=wx.TextCtrl())
    external = wx.TextCtrl()
    view = books.BookBatchDialog(frame, wx_module=wx)
    def run_job(label, operation, done, failed):
        frame.status.SetFocus()
        if boundary == 'scope':
            frame.active = ('another-library', None)
        elif boundary == 'closing':
            view.closing = True
        elif boundary == 'new_token':
            view.operation_token += 1
        elif boundary == 'completed':
            done('literal result')
            frame.status.SetFocus()
        else:
            external.SetFocus()
        return True
    frame.run_job = run_job
    try:
        view.buttons['preview'].SetFocus()
        view.begin('Reviewing exact ordered book destinations', lambda: None, lambda result: None)
        assert wx.focus is (external if boundary == 'other_focus' else frame.status)
    finally:
        view.dispose()


def test_book_progress_translates_only_known_envelopes_and_preserves_opaque_detail():
    tr = dialog_translator(NS(ui_language='uk'), books._BOOK_UK)
    assert books._progress_text('Book 2/3: Part 4/5: checking the current managed production.', tr) == 'Книга 2/3: Частина 4/5: перевірка поточного керованого результату.'
    detail = 'Path C:/Україна/{literal} & unchanged'
    assert books._progress_text('Book 2/3: ' + detail, tr) == 'Книга 2/3: ' + detail
    assert books._progress_text(detail, tr) == detail


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_book_partial_export_receipt_keeps_captured_dialog_language_and_literal_destinations(language):
    from carr_library.audio.book_audio import _retain_book_error_receipts
    from tests.ui.test_book_batch_dialog import shell
    view = shell()
    view.frame.ui_language = language
    view.tr = dialog_translator(view.frame, books._BOOK_UK)
    failures = []
    view.frame.run_job = lambda label, work, done, failed: (failures.append(failed), True)[1]
    view.begin('Running reviewed book batch', lambda: None, lambda result: None, accept_after_stop=True)
    view.frame.ui_language = 'en' if language == 'uk' else 'uk'
    destination = 'C:/Експорт/{literal} & completed'
    error = OSError('Original {diagnostic} & retained')
    _retain_book_error_receipts(error, ({'plan': 'selected-book', 'items': ({
        'index': 1, 'status': 'complete', 'destination': destination},)},))
    failures.pop()(error)
    message = view.messages[-1]
    assert str(error) in message and destination in message
    assert ('1 confirmed part exports' if language == 'en' else 'Підтверджених експортів частин: 1') in message
    assert ('Completed files remain available.' if language == 'en' else 'Готові файли залишаються доступними.') in message
    assert not view.busy


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_portable_labels_precede_readonly_text_and_keep_full_literal_values(monkeypatch, library, language):
    wx = native_double()
    monkeypatch.setitem(sys.modules, 'wx', wx)
    app, _, *_ = library
    native = snapshots.NativePortableSync(NS(library=app, ui_language=language, _closing=False), service=object())
    try:
        fields = [item for item in native.window.children if item.kind == 'TextCtrl' and item.style & wx.TE_READONLY]
        assert len(fields) == 3
        for field in fields:
            preceding_label(field)
        literal = 'Original {receipt} & Україна\nC:/snapshot/{literal}'
        native.show_preview(literal, verified=False)
        assert native.preview.GetValue() == literal
        assert native.status.GetName() == ('Portable snapshot operation status' if language == 'en' else 'Стан операції перенесення знімка')
    finally:
        native.controller.dispose()


@pytest.mark.parametrize('focused', ['publish_button', 'restore_button', 'cancel_button'])
def test_portable_capability_changes_move_focus_before_disabling(monkeypatch, library, focused):
    wx = native_double()
    monkeypatch.setitem(sys.modules, 'wx', wx)
    app, _, *_ = library
    native = snapshots.NativePortableSync(NS(library=app, ui_language='uk', _closing=False), service=object())
    try:
        if focused == 'restore_button':
            native.controller.inspection = object()
            native.set_busy(False)
            native.restore_button.SetFocus()
            wx.events.clear()
            native.show_preview('Literal retained preview', verified=False)
        else:
            native.set_busy(focused == 'cancel_button')
            getattr(native, focused).SetFocus()
            wx.events.clear()
            native.set_busy(focused != 'cancel_button')
        assert_enabled_focus_handoff(wx, native.status)
        assert not getattr(native, focused).IsEnabled()
    finally:
        native.controller.dispose()


@pytest.mark.parametrize('focused', ['preview', 'status', 'close_button'])
def test_portable_busy_state_preserves_usable_text_and_close_focus(monkeypatch, library, focused):
    wx = native_double()
    monkeypatch.setitem(sys.modules, 'wx', wx)
    app, _, *_ = library
    native = snapshots.NativePortableSync(NS(library=app, ui_language='uk', _closing=False), service=object())
    try:
        control = getattr(native, focused)
        control.SetFocus()
        wx.events.clear()
        native.set_busy(True)
        assert control.HasFocus() and not any(event[0] == 'focus' for event in wx.events)
    finally:
        native.controller.dispose()
