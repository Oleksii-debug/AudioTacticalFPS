"""Production dialog handlers with controlled Futures and wx test doubles.

These verify asynchronous job lifetimes and real export cancellation. Native
Windows widgets, keyboard traversal and screen readers are separate checks.
"""
from concurrent.futures import Future
import sys
from types import ModuleType, SimpleNamespace as N
from unittest.mock import Mock

import pytest

from carr_library.research.export_file import ExportReceipt, write_export
from carr_library.ui import citation_styles_dialog as style_dialog
from carr_library.ui.citation_styles_dialog import create_citation_styles_dialog


class Control:
    def __init__(self, *args, **kwargs):
        self.value = kwargs.get('value', '')
        self.label = kwargs.get('label', args[2] if len(args) > 2 else '')
        self.title = kwargs.get('title', '')
        self.parent = args[0] if args else None
        self.choices = list(kwargs.get('choices', ()))
        self.selection = -1
        self.enabled = True
        self.focused = self.destroyed = self.hidden = False
        self.bindings = {}
        self.modal_result = None

    def Bind(self, event, callback): self.bindings[event] = callback
    def SetName(self, value): self.name = value
    def SetValue(self, value): self.value = value
    def SetSelection(self, value): self.selection = value
    def GetSelection(self): return self.selection
    def GetParent(self): return self.parent
    def Append(self, value): self.choices.append(value)
    def SetString(self, index, value): self.choices[index] = value
    def Enable(self, value): self.enabled = value
    def SetFocus(self): self.focused = True
    def Destroy(self): self.destroyed = True
    def IsModal(self): return True
    def IsShown(self): return not self.hidden
    def EndModal(self, result): self.modal_result = result
    def Hide(self): self.hidden = True
    def SetReturnCode(self, result): self.modal_result = result
    def Add(self, *args, **kwargs): pass
    def AddGrowableCol(self, *args): pass
    def Wrap(self, *args): pass
    def SetMinSize(self, *args): pass
    def SetSizer(self, *args): pass
    def SetEscapeId(self, *args): pass
    def SetInsertionPoint(self, *args): pass


class DeferredExecutor:
    def __init__(self):
        self.calls = []
        self.shutdown = Mock()

    def submit(self, operation, *args, **kwargs):
        future = Future()
        # Cancellation must also handle work that is already running.
        assert future.set_running_or_notify_cancel()
        self.calls.append((operation, args, kwargs, future))
        return future

    def finish(self, index):
        operation, args, kwargs, future = self.calls[index]
        try:
            future.set_result(operation(*args, **kwargs))
        except Exception as exc:
            future.set_exception(exc)


@pytest.fixture
def form(tmp_path, monkeypatch, request):
    wx = ModuleType('wx')
    for name in ('Dialog', 'BoxSizer', 'FlexGridSizer', 'StaticText', 'Choice', 'Button', 'TextCtrl'):
        setattr(wx, name, Control)
    created = []
    def factory(kind):
        def make(*args, **kwargs):
            control = Control(*args, **kwargs)
            created.append((kind, control))
            return control
        return make
    for kind in ('StaticText', 'Choice', 'TextCtrl', 'Button'):
        setattr(wx, kind, factory(kind))
    constants = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
        'EXPAND', 'ALL', 'ALIGN_CENTER_VERTICAL', 'TE_MULTILINE', 'TE_READONLY',
        'LEFT', 'RIGHT', 'BOTTOM', 'ALIGN_RIGHT', 'ID_CANCEL', 'ID_OK', 'EVT_BUTTON',
        'EVT_CHOICE', 'EVT_CLOSE', 'EVT_WINDOW_DESTROY', 'FD_SAVE', 'FD_OVERWRITE_PROMPT',
        'FD_OPEN', 'FD_FILE_MUST_EXIST',
        'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'ID_YES', 'ID_NO')
    for index, name in enumerate(constants):
        setattr(wx, name, 1 << index)
    queued = []
    wx.CallAfter = lambda callback, *args: queued.append((callback, args))
    wx.SingleChoiceDialog = Mock(return_value=N(ShowModal=lambda: wx.ID_OK,
        GetSelection=lambda: 0, Destroy=Mock()))
    destination = tmp_path / 'bibliography.txt'
    wx.FileDialog = Mock(return_value=N(ShowModal=lambda: wx.ID_OK,
        GetPath=lambda: str(destination), Destroy=Mock()))
    wx.MessageDialog = Mock(return_value=N(ShowModal=lambda: wx.ID_YES, Destroy=Mock()))
    wx.TheClipboard = N(Open=Mock(return_value=True), SetData=Mock(return_value=True), Close=Mock())
    wx.TextDataObject = lambda value: value
    monkeypatch.setitem(sys.modules, 'wx', wx)
    executor = DeferredExecutor()
    dialog = create_citation_styles_dialog(N(ui_language=getattr(request, 'param', 'en')),
        N(workspace='selected-library', library=N(root=tmp_path / 'private')),
        selected_identity='selected-reference', executor=executor)
    dialog.workbench = N(preview=Mock(), check=Mock(),
                         export=Mock(return_value=ExportReceipt(destination)), copy_text=Mock())

    def drain():
        while queued:
            callback, args = queued.pop(0)
            callback(*args)

    return N(dialog=dialog, executor=executor, wx=wx, drain=drain, destination=destination,
             private=tmp_path / 'private', created=created)


def preview(text):
    return N(explanation=text, result=N(entries=(text,)))


def test_options_change_invalidates_running_preview_before_new_completion(form):
    dialog, executor = form.dialog, form.executor
    old, current = preview('Old style'), preview('Current style')
    dialog.workbench.preview.side_effect = [old, current]
    dialog.on_preview()
    dialog.style_choice.SetSelection(2)
    dialog.on_options_changed()
    dialog.on_preview()
    current_job = dialog.pending
    executor.finish(0)
    form.drain()
    assert dialog.preview is None and dialog.pending is current_job
    assert dialog.output.value == ''
    dialog.workbench.check.assert_not_called()
    executor.finish(1)
    form.drain()
    assert dialog.preview is current and dialog.output.value == 'Current style'
    assert dialog.copy_bibliography.enabled and dialog.pending is None


def test_export_is_queued_and_does_not_render_in_native_event_handler(form):
    dialog = form.dialog
    selected = preview('Approved preview')
    dialog.preview = selected
    dialog.on_export()
    dialog.workbench.export.assert_not_called()
    assert dialog.pending is not None and not dialog.generate.enabled
    form.executor.finish(0)
    form.drain()
    assert dialog.workbench.export.call_args.args == (selected, str(form.destination))
    assert dialog.workbench.export.call_args.kwargs['return_receipt'] is True
    assert 'saved to' in dialog.status.value and dialog.pending is None
    assert dialog.generate.enabled and dialog.copy_bibliography.enabled


def test_new_job_does_not_clear_old_export_cancellation_or_publish_its_file(form):
    dialog = form.dialog
    form.private.mkdir()
    dialog.preview = preview('Previous preview')

    def export_file(selected, destination, *, format, cancelled, require_absent, approval, return_receipt):
        return write_export(destination, 'Obsolete export', private_root=form.private,
                     cancelled=cancelled, require_absent=require_absent, approval=approval)

    dialog.workbench.export.side_effect = export_file
    dialog.on_export()
    old_cancelled = form.executor.calls[0][2]['cancelled']
    dialog.on_options_changed()
    dialog.workbench.preview.return_value = preview('New preview')
    dialog.on_preview()
    assert old_cancelled() and not dialog.cancelled.is_set()
    current_job = dialog.pending
    form.executor.finish(0)
    form.drain()
    assert not form.destination.exists()
    assert dialog.pending is current_job and 'not exported' not in dialog.status.value
    form.executor.finish(1)
    form.drain()
    assert dialog.output.value == 'New preview'


@pytest.mark.parametrize('destroy', [False, True])
def test_closed_or_destroyed_dialog_ignores_late_preview_delivery(form, destroy):
    dialog = form.dialog
    dialog.workbench.preview.return_value = preview('Late preview must stay hidden')
    dialog.on_preview()
    if destroy:
        event = N(GetEventObject=lambda: dialog, Skip=Mock())
        dialog.on_destroy(event)
        event.Skip.assert_called_once_with()
        form.executor.shutdown.assert_not_called()  # The parent owns this executor.
    else:
        dialog.on_close()
        assert dialog.modal_result == form.wx.ID_CANCEL
    before = dialog.status.value
    form.executor.finish(0)
    form.drain()
    assert dialog.output.value == '' and dialog.status.value == before
    dialog.workbench.check.assert_not_called()


def test_completed_preview_is_reauthorized_before_controls_enable_copy(form):
    dialog = form.dialog
    dialog.workbench.preview.return_value = preview('Stale references')
    dialog.workbench.check.side_effect = ValueError('References changed before delivery')
    dialog.on_preview()
    form.executor.finish(0)
    form.drain()
    assert dialog.preview is None and dialog.output.value == ''
    assert not dialog.copy_bibliography.enabled and not dialog.export_button.enabled
    assert 'changed before delivery' in dialog.status.value


def test_copy_authorization_failure_never_opens_clipboard(form):
    dialog = form.dialog
    dialog.preview = preview('Stale bibliography')
    dialog.workbench.copy_text.side_effect = ValueError('The selected library is archived')
    dialog.on_copy('bibliography')
    form.wx.TheClipboard.Open.assert_not_called()
    assert 'archived' in dialog.status.value


def use_real_writer(form):
    def publish(selected, destination, *, format, cancelled, require_absent, approval, return_receipt):
        return write_export(destination, selected.explanation, private_root=form.private,
                     cancelled=cancelled, require_absent=require_absent, approval=approval)
    form.dialog.workbench.export.side_effect = publish
    form.dialog.preview = preview('New approved bibliography')


def test_native_new_destination_preserves_file_created_while_export_is_queued(form):
    use_real_writer(form)
    form.dialog.on_export()
    assert form.executor.calls[0][2]['require_absent'] is True
    form.wx.MessageDialog.assert_not_called()
    form.destination.write_bytes(b'Another program created this after file selection')

    form.executor.finish(0)
    form.drain()

    assert form.destination.read_bytes() == b'Another program created this after file selection'
    assert 'not exported' in form.dialog.status.value
    assert 'changed' in form.dialog.status.value
    assert not list(form.destination.parent.glob('.research-export-*'))


def test_native_existing_destination_requires_confirmation_and_can_be_replaced(form):
    use_real_writer(form)
    form.destination.write_bytes(b'Existing bibliography')
    form.dialog.on_export()
    form.wx.MessageDialog.assert_called_once()
    assert form.wx.MessageDialog.call_args.kwargs['style'] & form.wx.NO_DEFAULT
    assert form.executor.calls[0][2]['require_absent'] is False
    assert form.executor.calls[0][2]['approval'].state is not None

    form.executor.finish(0)
    form.drain()

    assert form.destination.read_text() == 'New approved bibliography'
    assert 'saved to' in form.dialog.status.value
    form.wx.MessageDialog.return_value.Destroy.assert_called_once_with()


def test_native_declined_overwrite_does_not_submit_or_change_file(form):
    use_real_writer(form)
    form.destination.write_bytes(b'Keep existing bibliography')
    form.wx.MessageDialog.return_value.ShowModal = lambda: form.wx.ID_NO

    form.dialog.on_export()

    assert form.executor.calls == [] and form.dialog.pending is None
    form.dialog.workbench.export.assert_not_called()
    assert form.destination.read_bytes() == b'Keep existing bibliography'
    form.wx.MessageDialog.return_value.Destroy.assert_called_once_with()


@pytest.mark.parametrize('when', ('confirmation', 'queued'))
def test_native_existing_approval_is_bound_before_confirmation_and_async_work(form, when):
    use_real_writer(form)
    form.destination.write_bytes(b'Original file presented for replacement')
    changed = b'Newer work must survive the old approval'
    if when == 'confirmation':
        def confirm_while_another_program_writes():
            form.destination.write_bytes(changed)
            return form.wx.ID_YES
        form.wx.MessageDialog.return_value.ShowModal = confirm_while_another_program_writes

    form.dialog.on_export()
    if when == 'queued':
        form.destination.write_bytes(changed)
    form.executor.finish(0)
    form.drain()

    assert form.destination.read_bytes() == changed
    assert 'not exported' in form.dialog.status.value
    assert 'changed' in form.dialog.status.value
    assert not list(form.destination.parent.glob('.research-export-*'))


def test_custom_load_replaces_one_slot_and_invalidates_the_previous_preview(form, monkeypatch):
    dialog = form.dialog
    first, second = N(info=N(title='First local style')), N(info=N(title='Second local style'))
    loader = Mock(side_effect=(first, second))
    monkeypatch.setattr(style_dialog, 'load_style_file', loader)
    installed = tuple(dialog.style_choice.choices)
    dialog.preview = preview('Previous bibliography')
    dialog.output.SetValue('Previous bibliography')
    dialog.controls(pending=False)
    previous_event = dialog.cancelled
    dialog.style_choice.focused = False

    dialog.on_load_style()

    loader.assert_called_once_with(str(form.destination))
    assert dialog.custom_style is first
    assert tuple(dialog.style_choice.choices) == (*installed, 'Custom: First local style')
    assert dialog.style_choice.GetSelection() == len(installed)
    assert dialog.preview is None and dialog.output.value == ''
    assert not dialog.copy_bibliography.enabled and not dialog.export_button.enabled
    assert previous_event.is_set()
    assert dialog.style_choice.focused and dialog.custom_style_button.enabled
    assert '&' in dialog.custom_style_button.label
    assert dialog.custom_style_button.bindings[form.wx.EVT_BUTTON] == dialog.on_load_style

    dialog.on_load_style()

    assert dialog.custom_style is second
    assert tuple(dialog.style_choice.choices) == (*installed, 'Custom: Second local style')
    assert dialog.style_choice.GetSelection() == len(installed)
    assert form.wx.FileDialog.return_value.Destroy.call_count == 2
    assert 'loaded locally' in dialog.status.value


@pytest.mark.parametrize('outcome', ('cancel', 'invalid'))
def test_cancelled_or_invalid_custom_load_preserves_the_valid_style_and_preview(form, monkeypatch, outcome):
    dialog = form.dialog
    custom = N(info=N(title='Previously loaded style'))
    loader = Mock(return_value=custom)
    monkeypatch.setattr(style_dialog, 'load_style_file', loader)
    dialog.on_load_style()
    completed = preview('Valid previous bibliography')
    dialog.workbench.preview.return_value = completed
    dialog.on_preview()
    form.executor.finish(0)
    form.drain()
    selection, choices = dialog.style_choice.GetSelection(), tuple(dialog.style_choice.choices)
    previous_event = dialog.cancelled
    loader.reset_mock()
    if outcome == 'cancel':
        form.wx.FileDialog.return_value.ShowModal = lambda: form.wx.ID_CANCEL
    else:
        loader.side_effect = ValueError('The selected CSL file is invalid')

    dialog.on_load_style()

    assert dialog.custom_style is custom and dialog.preview is completed
    assert dialog.output.value == completed.explanation
    assert dialog.style_choice.GetSelection() == selection
    assert tuple(dialog.style_choice.choices) == choices
    assert dialog.cancelled is previous_event and not previous_event.is_set()
    assert dialog.copy_bibliography.enabled and dialog.export_button.enabled
    assert dialog.pending is None and form.wx.FileDialog.return_value.Destroy.call_count == 2
    if outcome == 'cancel':
        loader.assert_not_called()
    else:
        assert 'invalid' in dialog.status.value and dialog.status.focused


@pytest.mark.parametrize('operation', ('preview', 'export'))
def test_pending_job_disables_custom_load_and_ignores_queued_load_events(form, monkeypatch, operation):
    dialog = form.dialog
    loader = Mock(return_value=N(info=N(title='Must not be loaded')))
    monkeypatch.setattr(style_dialog, 'load_style_file', loader)
    dialog.workbench.preview.return_value = preview('Completed bibliography')
    if operation == 'preview':
        dialog.on_preview()
    else:
        dialog.preview = preview('Previous bibliography')
        dialog.on_export()
    job = dialog.pending
    form.wx.FileDialog.reset_mock()

    assert not dialog.custom_style_button.enabled and dialog.close_button.enabled
    dialog.on_load_style()

    form.wx.FileDialog.assert_not_called()
    loader.assert_not_called()
    assert dialog.pending is job
    form.executor.finish(0)
    form.drain()
    assert dialog.pending is None and dialog.custom_style_button.enabled


def test_custom_jobs_capture_their_own_style_and_replaced_completion_stays_hidden(form, monkeypatch):
    dialog = form.dialog
    first, second = N(info=N(title='First custom style')), N(info=N(title='Second custom style'))
    monkeypatch.setattr(style_dialog, 'load_style_file', Mock(side_effect=(first, second)))
    obsolete, current = preview('Obsolete custom output'), preview('Current custom output')
    dialog.workbench.preview.side_effect = lambda **options: obsolete if options['style'] is first else current
    dialog.on_load_style()
    dialog.on_preview()
    old_event = dialog.cancelled
    assert form.executor.calls[0][2]['style'] is first

    dialog.on_options_changed()
    dialog.on_load_style()
    dialog.on_preview()

    assert form.executor.calls[1][2]['style'] is second
    assert old_event.is_set() and dialog.cancelled is not old_event and not dialog.cancelled.is_set()
    assert len(dialog.style_choice.choices) == len(dialog.styles) + 1
    # Deliver the replacement first; an older running completion must not
    # overwrite the already visible, freshly authorized custom bibliography.
    form.executor.finish(1)
    form.drain()
    assert dialog.preview is current and dialog.output.value == current.explanation
    form.executor.finish(0)
    form.drain()
    assert dialog.preview is current and dialog.output.value == current.explanation
    dialog.workbench.check.assert_called_once_with(current)


def test_installed_selection_after_custom_load_submits_the_installed_style_id(form, monkeypatch):
    dialog = form.dialog
    custom = N(info=N(title='Local style'))
    monkeypatch.setattr(style_dialog, 'load_style_file', Mock(return_value=custom))
    dialog.on_load_style()
    dialog.style_choice.SetSelection(2)
    dialog.on_options_changed()
    dialog.on_preview()
    assert dialog.custom_style is custom
    assert form.executor.calls[0][2]['style'] == dialog.styles[2].id


@pytest.mark.parametrize('loaded', (False, True))
def test_unavailable_custom_selection_does_not_submit_a_formatting_job(form, monkeypatch, loaded):
    dialog = form.dialog
    if loaded:
        monkeypatch.setattr(style_dialog, 'load_style_file', Mock(return_value=N(info=N(title='Local style'))))
        dialog.on_load_style()
    dialog.style_choice.SetSelection(len(dialog.styles) + int(loaded))
    dialog.on_preview()
    assert form.executor.calls == [] and dialog.pending is None
    assert dialog.preview is None and not dialog.copy_bibliography.enabled
    assert dialog.generate.enabled and dialog.custom_style_button.enabled
    assert 'load a custom CSL file' in dialog.status.value


def test_regeneration_is_an_explicit_background_job_with_new_output(form):
    form.dialog.workbench.regenerate_document = Mock()
    form.dialog.on_regenerate()
    assert form.dialog.pending is not None
    assert not form.dialog.regenerate_button.enabled
    assert not form.dialog.generate.enabled
    approved = form.executor.calls[0][2]['approval']
    assert approved.require_absent and approved.requested == form.destination.absolute()
    form.dialog.workbench.regenerate_document.assert_not_called()
    form.executor.finish(0)
    form.drain()
    form.dialog.workbench.regenerate_document.assert_called_once()
    assert form.dialog.regenerate_button.enabled
    assert 'Original document' in form.dialog.status.value


def test_regeneration_decline_does_not_open_a_file_or_queue_work(form):
    form.wx.MessageDialog.return_value.ShowModal = lambda: form.wx.ID_NO
    form.dialog.on_regenerate()
    assert not form.executor.calls
    form.wx.FileDialog.assert_not_called()


def test_regeneration_refuses_existing_file_and_keeps_its_bytes(form):
    form.destination.write_bytes(b'Existing Word document')
    form.dialog.on_regenerate()
    assert not form.executor.calls
    assert form.destination.read_bytes() == b'Existing Word document'
    assert 'Choose a new filename' in form.dialog.status.value


def test_closed_regeneration_keeps_worker_cancellation_and_ignores_delivery(form):
    form.dialog.workbench.regenerate_document = Mock()
    form.dialog.on_regenerate()
    cancelled = form.executor.calls[0][2]['cancelled']
    form.dialog.on_close()
    assert cancelled()
    before = form.dialog.status.value
    form.executor.finish(0)
    form.drain()
    assert form.dialog.status.value == before


def test_saved_export_with_cleanup_warning_remains_successful_and_accessible(form):
    dialog = form.dialog
    dialog.preview = preview('Approved preview')
    warning = 'The file is saved. Temporary-file cleanup is still pending.'
    dialog.workbench.export.return_value = ExportReceipt(form.destination, warning)
    dialog.on_export()
    form.executor.finish(0)
    form.drain()
    assert 'saved to' in dialog.status.value
    assert warning in dialog.status.value and 'not exported' not in dialog.status.value
    assert dialog.status.focused and dialog.pending is None
    assert dialog.generate.enabled and dialog.export_button.enabled


@pytest.mark.parametrize('form,title,scope,name', [
    ('en', 'Citation styles and bibliography', 'Selected reference only', 'Preview formatting'),
    ('uk', 'Стилі цитування та бібліографія', 'Лише вибране джерело', 'Переглянути оформлення'),
], indirect=['form'])
def test_interface_language_preserves_csl_language_and_identity(form, title, scope, name):
    dialog = form.dialog
    assert dialog.title == title and dialog.name == title
    assert dialog.scope_choice.choices[1] == scope
    assert dialog.generate.name == name
    assert dialog.style_choice.choices == [style.title for style in dialog.styles]
    dialog.on_preview()
    kwargs = form.executor.calls[0][2]
    assert kwargs == {'identity': 'selected-reference', 'style': dialog.styles[0].id,
                      'locale': 'en-US', 'name_mode': 'literal'}


@pytest.mark.parametrize('form', ['uk'], indirect=True)
def test_ukrainian_preview_and_copy_preserve_literal_formatted_text(form):
    text = 'Source {name}: Ångström & Джерело\nCitation {error}.'
    form.dialog.workbench.preview.return_value = preview(text)
    form.dialog.on_preview()
    form.executor.finish(0)
    form.drain()
    assert form.dialog.output.value == text
    assert form.dialog.status.value.startswith('Оформлено джерел: 1.')
    form.dialog.workbench.copy_text.return_value = text
    form.dialog.on_copy('citations')
    form.dialog.workbench.copy_text.assert_called_once_with(form.dialog.preview, part='citations')
    form.wx.TheClipboard.SetData.assert_called_once_with(text)
    assert form.dialog.status.value == 'Приклади посилань скопійовано.'


@pytest.mark.parametrize('form', ['uk'], indirect=True)
def test_ukrainian_export_keeps_format_extension_and_exact_destination(form):
    form.dialog.preview = preview('Exact citations')
    form.wx.SingleChoiceDialog.return_value.GetSelection = lambda: 2
    destination = form.destination.with_name('Автор {name}.docx')
    form.wx.FileDialog.return_value.GetPath = lambda: str(destination)
    form.dialog.on_export()
    assert form.executor.calls[0][2]['format'] == 'docx'
    assert form.executor.calls[0][1] == (form.dialog.preview, str(destination))
    picker = form.wx.FileDialog.call_args
    assert picker.args[1] == 'Зберегти оформлену бібліографію'
    assert picker.kwargs['defaultFile'] == 'bibliography.docx'
    assert picker.kwargs['wildcard'] == 'Документ Word (*.docx)|*.docx'
    assert form.executor.calls[0][2]['approval'].requested == destination.absolute()


@pytest.mark.parametrize('form', ['uk'], indirect=True)
def test_ukrainian_overwrite_question_keeps_no_default_and_decline(form):
    form.dialog.preview = preview('New citation output')
    form.destination.write_bytes(b'Keep original')
    form.wx.MessageDialog.return_value.ShowModal = lambda: form.wx.ID_NO
    form.dialog.on_export()
    question = form.wx.MessageDialog.call_args
    assert question.args[1] == 'Замінити наявний файл бібліографії?\n' + str(form.destination)
    assert question.kwargs['style'] & form.wx.NO_DEFAULT
    assert not form.executor.calls and form.destination.read_bytes() == b'Keep original'


@pytest.mark.parametrize('form', ['uk'], indirect=True)
def test_ukrainian_error_chrome_preserves_unknown_diagnostic(form):
    diagnostic = 'Untranslated worker detail {path}: Ångström & literal'
    form.dialog.workbench.preview.side_effect = RuntimeError(diagnostic)
    form.dialog.on_preview()
    form.executor.finish(0)
    form.drain()
    assert form.dialog.status.value == 'Оформлення не завершено: ' + diagnostic
    assert form.dialog.preview is None and not form.dialog.copy_bibliography.enabled


@pytest.mark.parametrize('form', ['uk'], indirect=True)
def test_ukrainian_invalid_selection_is_localized_without_submission(form):
    form.dialog.style_choice.SetSelection(-1)
    form.dialog.on_preview()
    assert not form.executor.calls
    assert form.dialog.status.value == (
        'Оформлення не завершено: Виберіть установлений стиль або явно завантажте власний файл CSL.')


@pytest.mark.parametrize('form', ['uk'], indirect=True)
def test_ukrainian_regeneration_still_requires_explicit_new_document_consent(form):
    form.wx.MessageDialog.return_value.ShowModal = lambda: form.wx.ID_NO
    form.dialog.on_regenerate()
    question = form.wx.MessageDialog.call_args
    assert question.args[1].startswith('Створити НОВИЙ документ Word')
    assert 'Ця дія не перевіряє цитати з джерел.' in question.args[1]
    assert question.args[2] == 'Повторно створити документ із посиланнями'
    assert question.kwargs['style'] & form.wx.NO_DEFAULT
    form.wx.FileDialog.assert_not_called()
    assert not form.executor.calls


@pytest.mark.parametrize('form', ['en', 'uk'], indirect=True)
@pytest.mark.parametrize('field', ['style_choice', 'scope_choice', 'names_choice',
                                   'locale_choice', 'output', 'status'])
def test_native_label_has_preceding_static_sibling(form, field):
    control = getattr(form.dialog, field)
    siblings = [(kind, item) for kind, item in form.created
                if item.parent is control.parent]
    index = next(i for i, (_, item) in enumerate(siblings) if item is control)
    assert index > 0
    kind, label = siblings[index - 1]
    assert kind == 'StaticText'
    assert label.label == control.name


@pytest.mark.parametrize('point', ('name', 'focus'))
@pytest.mark.parametrize('owned', (False, True))
def test_constructor_failure_releases_dialog_and_only_owned_executor(form, monkeypatch, point, owned):
    destroyed = []
    executor = DeferredExecutor()
    monkeypatch.setattr(style_dialog, 'ThreadPoolExecutor', lambda **kwargs: executor)
    monkeypatch.setattr(Control, 'Destroy', lambda self: destroyed.append(self))
    def fail(*args):
        raise RuntimeError('construction failed')
    monkeypatch.setattr(Control, 'SetName' if point == 'name' else 'SetFocus', fail)
    with pytest.raises(RuntimeError, match='construction failed'):
        create_citation_styles_dialog(N(ui_language='en'),
            N(workspace='selected-library', library=N(root=form.private)),
            executor=None if owned else executor)
    assert len(destroyed) == 1
    assert not destroyed[0].alive
    if owned:
        executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)
    else:
        executor.shutdown.assert_not_called()


def test_close_is_single_settlement_and_rejects_all_late_commands(form):
    dialog = form.dialog
    dialog.EndModal = Mock()
    dialog.preview = preview('Previously reviewed')
    before = dialog.status.value
    dialog.on_close()
    original_event = dialog.cancelled
    dialog.on_close()
    dialog.on_options_changed()
    dialog.on_preview()
    dialog.on_load_style()
    dialog.on_copy('bibliography')
    dialog.on_export()
    dialog.on_regenerate()
    dialog.on_word()
    assert dialog.cancelled is original_event and original_event.is_set()
    dialog.EndModal.assert_called_once_with(form.wx.ID_CANCEL)
    assert not dialog.alive and dialog.pending is None
    assert not form.executor.calls
    assert dialog.status.value == before
    form.wx.TheClipboard.Open.assert_not_called()
    form.wx.FileDialog.assert_not_called()
    form.wx.SingleChoiceDialog.assert_not_called()
    form.wx.MessageDialog.assert_not_called()


@pytest.mark.parametrize('stage', ('format', 'destination', 'overwrite'))
@pytest.mark.parametrize('change', ('close', 'preview'))
def test_export_rejects_nested_modal_scope_change(form, stage, change):
    dialog = form.dialog
    dialog.preview = preview('Approved original')
    if stage == 'overwrite':
        form.destination.write_bytes(b'Keep original')
    picker = {'format': form.wx.SingleChoiceDialog, 'destination': form.wx.FileDialog,
              'overwrite': form.wx.MessageDialog}[stage].return_value
    def accept():
        if change == 'close':
            dialog.on_close()
        else:
            dialog.preview = preview('Unreviewed replacement')
        return form.wx.ID_YES if stage == 'overwrite' else form.wx.ID_OK
    picker.ShowModal = accept
    dialog.on_export()
    picker.Destroy.assert_called_once_with()
    assert not form.executor.calls
    if stage == 'overwrite':
        assert form.destination.read_bytes() == b'Keep original'


def test_close_during_custom_picker_does_not_read_file(form, monkeypatch):
    loader = Mock()
    monkeypatch.setattr(style_dialog, 'load_style_file', loader)
    def accept():
        form.dialog.on_close()
        return form.wx.ID_OK
    form.wx.FileDialog.return_value.ShowModal = accept
    form.dialog.on_load_style()
    loader.assert_not_called()
    assert form.dialog.custom_style is None
    form.wx.FileDialog.return_value.Destroy.assert_called_once_with()


@pytest.mark.parametrize('stage', ('consent', 'source', 'destination'))
def test_close_during_regeneration_never_submits(form, stage):
    dialog = form.dialog
    dialog.workbench.regenerate_document = Mock()
    calls = []
    def file_picker(*args, **kwargs):
        picker = N(GetPath=lambda: str(form.destination), Destroy=Mock())
        calls.append(picker)
        def accept():
            if (stage == 'source' and len(calls) == 1) or (stage == 'destination' and len(calls) == 2):
                dialog.on_close()
            return form.wx.ID_OK
        picker.ShowModal = accept
        return picker
    form.wx.FileDialog.side_effect = file_picker
    def consent():
        if stage == 'consent':
            dialog.on_close()
        return form.wx.ID_YES
    form.wx.MessageDialog.return_value.ShowModal = consent
    dialog.on_regenerate()
    assert not form.executor.calls
    assert len(calls) == {'consent': 0, 'source': 1, 'destination': 2}[stage]
    for picker in calls:
        picker.Destroy.assert_called_once_with()


@pytest.mark.parametrize('stage', ['consent', 'source', 'destination'])
@pytest.mark.parametrize('change', ['different', 'restored'])
def test_superseded_regeneration_requires_new_consent(form, tmp_path, stage, change):
    from zipfile import ZipFile
    from carr_library.application import LibraryApp
    from carr_library.citations.bibliography_workbench import BibliographyWorkbench
    from carr_library.citations.documents import read_citation_docx
    from tests.citations.test_regeneration import make_document

    style = 'harvard' if change == 'different' else 'chicago-note'
    source, _ = make_document(tmp_path, style=style, locator='12')
    before, snapshot = source.read_bytes(), read_citation_docx(source)
    target = tmp_path / 'regenerated.docx'
    app = LibraryApp(form.private)
    workspace = app.create_workspace('Retained citation library')
    dialog = form.dialog
    dialog.workbench.regenerate_document = BibliographyWorkbench(
        N(workspace=workspace, library=app)).regenerate_document
    old_selection = dialog.style_choice.GetSelection()
    stale, pickers = True, []

    def mutate(name):
        if stale and name == stage:
            dialog.style_choice.SetSelection((old_selection + 1) % len(dialog.styles))
            dialog.on_options_changed()
            if change == 'restored':
                dialog.style_choice.SetSelection(old_selection)
                dialog.on_options_changed()

    def question(*args, **kwargs):
        def accept():
            mutate('consent')
            return form.wx.ID_YES
        picker = N(ShowModal=accept, Destroy=Mock())
        pickers.append(picker)
        return picker

    def file_picker(*args, **kwargs):
        name = 'source' if kwargs['style'] == (form.wx.FD_OPEN | form.wx.FD_FILE_MUST_EXIST) else 'destination'
        def accept():
            mutate(name)
            return form.wx.ID_OK
        picker = N(ShowModal=accept, GetPath=lambda: str(source if name == 'source' else target),
                   Destroy=Mock())
        pickers.append(picker)
        return picker

    form.wx.MessageDialog.side_effect = question
    form.wx.FileDialog.side_effect = file_picker
    dialog.on_regenerate()
    for picker in pickers:
        picker.Destroy.assert_called_once_with()
    # Observe the real consumer if the obsolete request was incorrectly queued.
    if form.executor.calls:
        form.executor.finish(0)
        form.drain()
    assert not target.exists(), 'superseded modal actually published DOCX'
    assert not form.executor.calls and dialog.pending is None and dialog.regenerate_button.enabled
    assert source.read_bytes() == before

    stale = False
    pickers.clear()
    dialog.on_regenerate()
    assert len(form.executor.calls) == 1
    form.executor.finish(0)
    form.drain()
    assert target.exists() and dialog.pending is None and dialog.regenerate_button.enabled
    assert source.read_bytes() == before and read_citation_docx(target) == snapshot
    with ZipFile(source) as old, ZipFile(target) as new:
        assert old.read('word/document.xml') == new.read('word/document.xml')
        if style == 'chicago-note':
            assert old.read('word/endnotes.xml') == new.read('word/endnotes.xml')
    for picker in pickers:
        picker.Destroy.assert_called_once_with()


def test_old_regeneration_picker_failure_preserves_new_preview(form):
    dialog = form.dialog
    accepted = N(ShowModal=lambda: form.wx.ID_YES, Destroy=Mock())
    form.wx.MessageDialog.return_value = accepted

    def fail():
        dialog.style_choice.SetSelection(1)
        dialog.on_options_changed()
        dialog.on_preview()
        raise RuntimeError('Old native picker failed')

    picker = N(ShowModal=fail, Destroy=Mock())
    form.wx.FileDialog.return_value = picker
    dialog.on_regenerate()
    assert len(form.executor.calls) == 1 and dialog.pending is form.executor.calls[0][3]
    assert not dialog.generate.enabled and 'Old native picker failed' not in dialog.status.value
    picker.Destroy.assert_called_once_with()
    accepted.Destroy.assert_called_once_with()
