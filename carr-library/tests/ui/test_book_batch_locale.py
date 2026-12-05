"""Constructed Book dialog EN/UK contracts with inert native widgets.

The real local library, typed plans, review and preparation services are used.
The audio run boundary is explicit and inert; no voice, media executable,
physical wx window or installed-product acceptance is inferred here.
"""
from collections import deque
from copy import deepcopy
from pathlib import Path
from threading import Event, Thread, get_ident
from types import SimpleNamespace as N
from unittest.mock import Mock
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.book_audio import BookAudioService, _retain_book_error_receipts
from carr_library.audio.book_plan import FORMATS, MODES, Role, SplitOptions, capture_plan
from carr_library.audio.measured_audio import NOTICE
from carr_library.ui import book_batch_dialog as ui
from carr_library.ui.book_batch_labels import UK, caption


class Widget:
    def __init__(self, wx, kind, parent=None, *args, **kwargs):
        self.wx, self.kind, self.parent = wx, kind, parent
        self.label = kwargs.get('label', args[1] if kind == 'Button' and len(args) > 1 else '')
        self.title = kwargs.get('title', '')
        self.value = kwargs.get('value', False if kind == 'CheckBox' else '')
        self.choices = list(kwargs.get('choices', ()))
        self.selected, self.name, self.bindings = wx.NOT_FOUND, '', {}
        self.enabled, self.destroyed, self.focused, self.shown = True, False, False, False
        self.destroy_count = 0
        wx.widgets.append(self)
        self.identity = len(wx.widgets)

    def SetName(self, value): self.name = value
    def GetId(self): return self.identity
    def SetScrollRate(self, *args): self.scroll = args
    def SetSizer(self, value): self.sizer = value
    def SetMinSize(self, value): self.minimum = value
    def SetMaxLength(self, value): self.maximum = value
    def Bind(self, event, callback): self.bindings[event] = callback
    def SetSelection(self, value): self.selected = value
    def GetSelection(self): return self.selected
    def SetItems(self, values):
        self.choices, self.selected = list(values), self.wx.NOT_FOUND
    def GetStringSelection(self):
        return self.choices[self.selected] if 0 <= self.selected < len(self.choices) else ''
    def GetValue(self): return self.value
    def ChangeValue(self, value): self.value = value
    def SetValue(self, value):
        self.value = value
        if self.wx.EVT_TEXT in self.bindings:
            self.bindings[self.wx.EVT_TEXT](N(Skip=lambda: None))
    def Enable(self, enabled=True): self.enabled = bool(enabled)
    def Disable(self): self.enabled = False
    def SetFocus(self): self.focused = True
    def Show(self): self.shown = True
    def Destroy(self):
        self.destroyed = True
        self.destroy_count += 1


class Sizer:
    def __init__(self, *args): self.items = []
    def Add(self, *args): self.items.append(args)


class Picker(Widget):
    def __init__(self, wx, kind, parent, *args, **kwargs):
        super().__init__(wx, kind, parent, *args, **kwargs)
        assert wx.answers, 'An unexpected native prompt was reached.'
        self.answer = wx.answers.popleft()
        self.message = args[0]
        if kind in ('SingleChoiceDialog', 'MultiChoiceDialog'):
            self.title, self.choices = args[1], list(args[2])
        self.wildcard = kwargs.get('wildcard')
        wx.prompts.append(self)

    def ShowModal(self):
        hook = self.answer.get('hook')
        if hook is not None:
            hook()
        return self.answer.get('result', self.wx.ID_OK)

    def GetPath(self): return self.answer['path']
    def GetSelection(self): return self.answer.get('selection', 0)
    def GetSelections(self): return self.answer.get('selections', ())


class NativeBoundary:
    NOT_FOUND = -1

    def __init__(self):
        for index, name in enumerate((
                'DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VSCROLL', 'TAB_TRAVERSAL',
                'VERTICAL', 'HORIZONTAL', 'ALL', 'EXPAND', 'TE_MULTILINE', 'TE_READONLY',
                'ID_CANCEL', 'ID_ANY', 'ID_OK', 'DD_DEFAULT_STYLE', 'DD_DIR_MUST_EXIST',
                'FD_SAVE')):
            setattr(self, name, 1 << index)
        self.EVT_BUTTON, self.EVT_TEXT, self.EVT_LISTBOX = 'button', 'text', 'listbox'
        self.EVT_CLOSE, self.EVT_WINDOW_DESTROY = 'close', 'destroy'
        self.widgets, self.prompts = [], []
        self.answers, self.posted = deque(), deque()
        for kind in ('Dialog', 'ScrolledWindow', 'StaticText', 'TextCtrl', 'ListBox',
                     'Choice', 'CheckBox', 'Button'):
            setattr(self, kind, self.factory(kind))
        for kind in ('DirDialog', 'FileDialog', 'SingleChoiceDialog', 'MultiChoiceDialog'):
            setattr(self, kind, self.picker(kind))
        self.BoxSizer = self.WrapSizer = Sizer

    def factory(self, kind):
        return lambda parent, *args, **kwargs: Widget(self, kind, parent, *args, **kwargs)

    def picker(self, kind):
        return lambda parent, *args, **kwargs: Picker(self, kind, parent, *args, **kwargs)

    def CallAfter(self, callback, *args): self.posted.append((callback, args))

    def pump(self):
        while self.posted:
            callback, args = self.posted.popleft()
            callback(*args)


class Frame:
    def __init__(self, app, workspace, wx):
        self.library, self.active = app, (workspace, None)
        self.cancel_event = Event()
        self.working = self.busy = self._closing = False
        self.calls, self.pending, self.reports = [], deque(), []
        self.ui_language, self.owner = 'en', None
        self.parent_reads, self.ui_thread = 0, get_ident()
        self.wx, self.last_error = wx, None

    def GetParent(self):
        assert get_ident() == self.ui_thread, 'Native parent access from a worker.'
        self.parent_reads += 1
        return self.owner

    def report(self, message): self.reports.append(message)

    def run_job(self, label, operation, done=None, failed=None):
        assert not self.working
        self.working = True
        call = N(label=label, operation=operation, done=done, failed=failed)
        self.calls.append(call)
        self.pending.append(call)
        return True

    def finish(self, after=None):
        call = self.pending.popleft()
        try:
            result = call.operation()
        except Exception as error:
            self.working = False
            self.last_error = error
            self.wx.pump()
            call.failed(error)
            return error
        self.working = False
        self.wx.pump()
        if after is not None:
            after(result)
        call.done(result)
        return result


@pytest.fixture
def scene(tmp_path, monkeypatch):
    base = tmp_path.resolve(strict=True)
    app = LibraryApp(base / 'library')
    workspace = app.create_workspace('Literal library {name} ü')
    source = app.add_text(workspace, 'Авторська назва {book} / ü',
                          'Original first line.\n\nДругий незмінний абзац {literal}.',
                          authors=('Автор {name}',), language='uk')
    wx = NativeBoundary()
    frame = Frame(app, workspace, wx)
    panel = N(workspace=workspace, ready=True,
              _selection=lambda: ('literal', 'selection', source['edition']))
    frame.book = N(GetPage=lambda index: panel if index == 1 else None)
    books = BookAudioService(app, workspace)
    monkeypatch.setattr(books, '_engine', lambda: pytest.fail('No native voice is allowed in UI contracts.'))
    import carr_library.audio.book_audio as audio
    monkeypatch.setattr(audio, 'resolve_ffmpeg', lambda *a, **k: pytest.fail('No media executable is allowed.'))
    views = []

    def open_view(language='en', *, nested=False):
        frame.ui_language = None if nested else language
        frame.owner = N(ui_language=language) if nested else None
        view = ui.BookBatchDialog(frame, service=books, wx_module=wx)
        views.append(view)
        return view

    yield N(base=base, app=app, workspace=workspace, source=source, wx=wx,
            frame=frame, books=books, open=open_view, views=views, panel=panel)
    for view in views:
        assert not view.busy, 'Every ordinary worker must settle before fixture teardown.'
        if view.alive:
            view.dispose()
    books.close()


def click(view, key):
    button = view.buttons[key]
    assert button.enabled, key
    button.bindings[view.wx.EVT_BUTTON](None)


def selected_voice(view):
    value = {'name': 'Literal voice {name} ü', 'id': 'fixture:voice-{id}-ü', 'available': True}
    view.voices = (value,)
    view.voice.SetItems([value['name'] + ' — ' + value['id']])
    view.voice.SetSelection(0)
    return value


def add_plan(scene, view, *, title='Добірка {batch} ü'):
    voice = selected_voice(view)
    plan = capture_plan(scene.app, scene.workspace, scene.source['edition'],
        options=SplitOptions(mode='paragraphs'), role=Role('Narrator', voice=voice['id'], language='uk'),
        sample_rate=24000)
    view.title.SetValue(title)
    view.state.add(plan)
    output = scene.base / 'Exports {output} ü'
    output.mkdir(exist_ok=True)
    view.state.output(output)
    view.render(plan.id)
    return plan, output


@pytest.mark.parametrize('language,nested', [('en', False), ('uk', False), ('uk', True)])
def test_constructed_dialog_localizes_chrome_and_help_without_changing_saved_values(scene, language, nested):
    view = scene.open(language, nested=nested)
    expected = lambda message: caption(language, message)
    assert view.dialog.title == expected('Reviewed books — ordered audio batch')
    assert view.dialog.name == expected('Reviewed multi-book audio workspace')
    assert view.report_box.GetValue() == expected(ui.HELP)
    assert '32' in view.report_box.GetValue() and '256' in view.report_box.GetValue()
    assert view.title.GetValue() == view.state.title == 'Book audio batch'
    assert view.template.GetValue() == '{index:04d} - {book} - {part}'
    assert view.duration_template.GetValue() == view.template.GetValue()
    assert view.language.GetValue() == 'uk'
    assert view.mode.choices == [expected(value) for value in MODES]
    assert tuple(view.format.choices) == FORMATS
    assert view.rate.GetStringSelection() == '48000'
    assert view.duration_ms.GetValue() == '600000'
    assert view.ignore_case.label == expected('Explicit case-insensitive matching')
    for key, label in (('preview', 'Preview exact batch'), ('run', 'Run or resume'),
                       ('cancel', 'Cancel invocation'), ('close', 'Close')):
        assert view.buttons[key].label == view.buttons[key].name == expected(label)
    assert not view.buttons['prepare'].enabled and not view.buttons['run'].enabled
    assert not scene.frame.calls and view.voice.GetSelection() == scene.wx.NOT_FOUND
    assert not view.state.rows and view.state.reviewed is None
    reads = scene.frame.parent_reads
    scene.frame.ui_language = 'en' if language == 'uk' else 'uk'
    click(view, 'help')
    assert view.report_box.GetValue() == expected(ui.HELP)
    assert scene.frame.parent_reads == reads
    view.show()
    assert view.dialog.shown and view.selected.focused


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_translated_modes_dispatch_only_canonical_ids_and_refuse_missing_selection(scene, language):
    view = scene.open(language)
    voice = selected_voice(view)
    view.pattern.ChangeValue(r'(?m)^Chapter \d+$')
    view.characters.ChangeValue('1234')
    view.voice_rate.ChangeValue('2')
    view.pitch.ChangeValue('-1')
    view.volume.ChangeValue('0.75')
    view.pan.ChangeValue('-0.25')
    view.first.ChangeValue('1')
    view.last.ChangeValue('2')
    view.template.ChangeValue('{index:03d} - {book} - {part}')
    for index, mode in enumerate(MODES):
        view.mode.SetSelection(index)
        for format_index, format in enumerate(FORMATS):
            view.format.SetSelection(format_index)
            value = view.settings()
            assert value['options'].mode == mode
            assert value['options'].pattern == r'(?m)^Chapter \d+$'
            assert value['options'].name_template == '{index:03d} - {book} - {part}'
            assert value['options'].characters == 1234
            assert value['format'] == format and value['sample_rate'] == 48000
            assert value['first'] == 1 and value['last'] == 2
            assert value['role'] == Role('Narrator', voice=voice['id'], language='uk',
                                         rate=2, pitch=-1, volume=.75, pan=-.25)
    for missing in (-1, len(MODES)):
        view.mode.SetSelection(missing)
        with pytest.raises(ValueError) as error:
            view.settings()
        assert str(error.value) == caption(language, 'Choose a split mode for the next review.')
    assert not scene.frame.calls and not view.state.rows


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_real_preview_and_prepare_keep_exact_approval_and_do_not_start_audio(scene, monkeypatch, language):
    view = scene.open(language)
    plan, output = add_plan(scene, view)
    original = deepcopy(plan.to_dict())
    original_title = view.state.title
    calls, result = [], {'status': 'complete', 'books': [{'items': [
        {'retained_completion': True, 'destination': str(output / 'literal.wav')}]}],
        'stored': str(scene.base / 'Literal stored result {id}.json')}

    def run(identity, outputs, **kwargs):
        calls.append((identity, tuple(outputs), dict(kwargs)))
        kwargs['guard']()
        assert not kwargs['cancelled']()
        assert kwargs['cancel_action']() == 'pause'
        kwargs['progress']('Literal provider progress {token} / Кирилиця')
        return result

    monkeypatch.setattr(view.groups, 'run', run)
    click(view, 'preview')
    assert view.busy and view.state.reviewed is None and not calls
    preview = scene.frame.finish()
    assert view.state.reviewed is preview and not preview.prepared
    assert view.buttons['prepare'].enabled and not view.buttons['run'].enabled
    assert original_title in view.report_box.GetValue()
    assert plan.source['title'] in view.report_box.GetValue()
    assert plan.role.voice in view.report_box.GetValue()
    assert preview.fingerprint in view.report_box.GetValue()
    assert str(output) in view.report_box.GetValue()
    click(view, 'prepare')
    prepared = scene.frame.finish()
    assert prepared.prepared and view.state.reviewed is prepared and not calls
    assert view.buttons['run'].enabled
    assert scene.books.load(plan.id).to_dict() == original
    assert view.groups.load(view.state.batch.id).title == original_title
    click(view, 'run')
    assert calls == []  # the handler queues work; native inference is not performed
    returned = scene.frame.finish()
    assert returned is result and calls[0][0] == view.state.batch.id
    assert calls[0][1] == (output,)
    assert calls[0][2]['approval'] == prepared.fingerprint
    assert result['status'] == 'complete' and result['stored'] in view.report_box.GetValue()
    assert (caption(language, 'Invocation %s. Completed parts keep their verified receipts.\n') %
            caption(language, 'complete')) in view.report_box.GetValue()
    assert plan.to_dict() == original and view.state.title == original_title
    view.state.output(output, plan.id)
    assert view.state.reviewed is None
    view.dispatch('run')
    assert len(calls) == 1 and not scene.frame.pending
    assert view.report_box.GetValue() == caption(language, 'Preview the exact current batch first.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_review_helpers_keep_all_dynamic_values_and_the_default_english_output(scene, language):
    view = scene.open(language)
    plan, output = add_plan(scene, view)
    snapshot = view.state.snapshot()
    _, batch, plans, outputs = snapshot
    reviewed = view.groups.review(batch, outputs, plans=plans)
    original = (deepcopy(batch.to_dict()), deepcopy(plan.to_dict()), deepcopy(reviewed.books))
    text = ui.review_text(batch, plans, reviewed, tr=view._text)
    assert batch.title in text and plan.source['title'] in text and plan.role.voice in text
    assert reviewed.fingerprint in text
    for part, destination in zip(plan.parts, reviewed.books[0].destinations):
        assert destination in text and '%d..%d' % (part.start, part.end) in text
    assert original == (batch.to_dict(), plan.to_dict(), reviewed.books)
    default = ui.review_text(batch, plans, reviewed)
    assert default.startswith('PREVIEW — no audio has started.\n' + batch.title)
    assert 'Split: paragraphs;' in default
    measured = {'approval_sha256': 'a' * 64, 'output': str(output / 'literal {zip}.zip'),
                'content': {'pcm': {'frames': 48000, 'sample_rate': 24000}, 'notice': NOTICE,
                            'parts': [{'index': 1, 'start_frame': 0, 'end_frame': 48000,
                                       'frames': 48000, 'name': 'Literal {part} ü.wav'}]}}
    before = deepcopy(measured)
    shown = ui.duration_text(measured, tr=view._text)
    for literal in ('a' * 64, measured['output'], 'Literal {part} ü.wav', '0..48000', '2.000000'):
        assert literal in shown
    assert caption(language, '%d exact frames; %d Hz; stereo PCM16.') % (48000, 24000) in shown
    assert measured == before
    assert ui.duration_text(measured).endswith('1. Frames 0..48000; 2.000000 seconds; Literal {part} ü.wav')
    measured['content']['notice'] = 'Unknown literal notice {placeholder} / 漢字'
    assert measured['content']['notice'] in ui.duration_text(measured, tr=view._text)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_actual_picker_handlers_localize_prompts_but_keep_paths_and_item_labels(scene, language):
    view = scene.open(language)
    plan, output = add_plan(scene, view)
    new_parent = scene.base / 'Different export {folder} ü'
    new_parent.mkdir()
    scene.wx.answers.append({'path': str(new_parent)})
    click(view, 'output')
    prompt = scene.wx.prompts[-1]
    assert prompt.message == caption(language, 'Choose an existing external export parent')
    assert prompt.destroy_count == 1 and view.state.rows[0]['output'] == new_parent
    archive = str(scene.base / 'Literal measured {archive} ü.zip')
    scene.wx.answers.append({'path': archive})
    click(view, 'duration_choose')
    prompt = scene.wx.prompts[-1]
    assert prompt.message == caption(language, 'Choose a new measured PCM archive')
    assert prompt.wildcard == caption(language, 'Measured PCM ZIP (*.zip)|*.zip')
    assert prompt.wildcard.endswith('|*.zip') and prompt.destroy_count == 1
    assert view.duration_output.GetValue() == archive
    scene.wx.answers.append({'result': scene.wx.ID_CANCEL, 'path': str(output)})
    click(view, 'output')
    assert view.state.rows[0]['output'] == new_parent
    labels = ['Авторська назва {id} ü', 'Another literal item']
    scene.wx.answers.append({'selection': 1})
    assert view._choices('Saved ordered book batches', labels) == 1
    prompt = scene.wx.prompts[-1]
    assert prompt.message == caption(language, 'Choose an existing reviewed item.')
    assert prompt.title == caption(language, 'Saved ordered book batches')
    assert prompt.choices == labels and prompt.destroy_count == 1
    assert view.selection() == plan.id


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_discovery_action_retains_explicit_selection_and_literal_voice_ids(scene, monkeypatch, language):
    view = scene.open(language)
    calls = []
    values = [{'id': 'local:UK-{voice}', 'name': 'Назва {voice} ü', 'available': True},
              {'id': 'disabled:voice', 'name': 'Not available', 'available': False}]

    class Controller:
        def __init__(self, **kwargs):
            calls.append(kwargs)
            self._owns_registry = False
        def voices(self, *, cancelled):
            assert not cancelled()
            return values

    monkeypatch.setitem(sys.modules, 'carr_library.ui.audio_studio', N(StudioController=Controller))
    click(view, 'voices')
    assert not view.voices and scene.frame.pending
    scene.frame.finish()
    assert calls == [{'private_root': scene.app.root, 'registry': scene.books.engine}]
    assert view.voices == (values[0],) and view.voice.GetSelection() == scene.wx.NOT_FOUND
    assert view.voice.choices == ['Назва {voice} ü — local:UK-{voice}']
    assert view.report_box.GetValue() == caption(language,
        'Explicitly choose a local voice and language. No first voice is selected automatically.')
    view.dispatch('add')
    assert view.report_box.GetValue() == caption(language,
        'Refresh local voices and explicitly select one before capture.')
    assert len(scene.frame.calls) == 1 and not view.state.rows


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_cancellation_uses_captured_locale_in_actual_finite_worker_without_parent_lookup(scene, language):
    view = scene.open(language, nested=True)
    reads, outcomes, invoked = scene.frame.parent_reads, [], []
    view.begin('Reviewing exact ordered book destinations',
               lambda: invoked.append('must not run'), lambda result: pytest.fail('Cancelled worker accepted.'))
    call = scene.frame.pending.popleft()
    click(view, 'cancel')
    assert view.cancel.is_set() and view.action == 'cancel'
    assert view.report_box.GetValue() == caption(language,
        'Stop requested; waiting for the owned worker and current publication to settle.')
    scene.frame.owner.ui_language = 'en' if language == 'uk' else 'uk'

    def worker():
        try:
            call.operation()
        except BaseException as error:
            outcomes.append(error)

    thread = Thread(target=worker)
    thread.start()
    thread.join(5)
    assert not thread.is_alive() and len(outcomes) == 1 and not invoked
    error = outcomes[0]
    assert isinstance(error, InterruptedError)
    assert str(error) == caption(language, 'Book operation stopped before starting.')
    assert scene.frame.parent_reads == reads
    scene.frame.working = False
    scene.wx.pump()
    call.failed(error)
    assert not view.busy and view.alive and view.report_box.GetValue() == str(error)
    click(view, 'close')
    assert not view.alive and view.dialog.destroy_count == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_close_waits_for_constructed_worker_and_does_not_accept_late_result(scene, language):
    view = scene.open(language)
    entered, release = Event(), Event()
    outcomes, accepted = [], []
    def operation():
        entered.set()
        assert release.wait(5)
        return 'Literal result {id}'
    view.begin('Running reviewed book batch', operation, accepted.append)
    call = scene.frame.pending.popleft()
    thread = Thread(target=lambda: outcomes.append(call.operation()))
    thread.start()
    try:
        assert entered.wait(3)
        vetoed = []
        view.close(N(CanVeto=lambda: True, Veto=lambda: vetoed.append(True)))
        assert vetoed and view.alive and view.busy and not view.dialog.destroyed
        assert view.report_box.GetValue() == caption(language,
            'Closing after the owned book operation settles; existing receipts are retained.')
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive() and outcomes == ['Literal result {id}']
    scene.frame.working = False
    scene.wx.pump()
    call.done(outcomes[0])
    assert not view.alive and not view.busy and view.dialog.destroy_count == 1
    assert not accepted and scene.books._closed.is_set()
    last = view.report_box.GetValue()
    view._progress(view.operation_token, 'Late raw text')
    assert view.report_box.GetValue() == last


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_failure_receipt_display_keeps_original_error_count_paths_and_receipt_object(scene, language):
    view = scene.open(language)
    completed = []
    error = OSError('Raw native error {token} / Кирилиця / 漢字')
    retained = ({'plan': 'literal-plan-id', 'items': (
        {'index': 1, 'status': 'complete', 'destination': str(scene.base / 'Export {a} ü.wav')},
        {'index': 2, 'status': 'complete', 'destination': str(scene.base / 'Export {b} ü.wav')})},)
    _retain_book_error_receipts(error, retained)
    before = deepcopy(error.book_audio_receipts)
    def fail():
        raise error
    view.begin('Running reviewed book batch', fail, completed.append, accept_after_stop=True)
    scene.frame.ui_language = 'en' if language == 'uk' else 'uk'
    returned = scene.frame.finish()
    assert returned is error and scene.frame.last_error is error
    assert not completed and not view.busy and view.alive
    message = view.report_box.GetValue()
    assert message.startswith(str(error) + '\n')
    assert caption(language, 'The invocation failed after {count} confirmed part exports.', count=2) in message
    assert caption(language, 'Completed files remain available. Review the batch before retrying.') in message
    for item in retained[0]['items']:
        assert item['destination'] in message
    assert error.book_audio_receipts == before
    view.report('Unknown literal backend message {placeholder} / 漢字')
    assert view.report_box.GetValue() == 'Unknown literal backend message {placeholder} / 漢字'

    # A raw backend message may equal a known caption or status key. The
    # received exception and progress text must still remain literal.
    for raw in ('failed', 'Close'):
        collision = OSError(raw)

        def fail_collision(error=collision):
            raise error

        view.begin('Running reviewed book batch', fail_collision, completed.append)
        assert scene.frame.finish() is collision
        assert scene.frame.last_error is collision
        assert view.report_box.GetValue() == raw
        assert not completed and not view.busy

        delivered = []

        def progress_only(value=raw):
            scene.wx.CallAfter(view._progress, view.operation_token, value)
            return value

        view.begin('Running reviewed book batch', progress_only, delivered.append)
        assert scene.frame.finish() == raw
        assert delivered == [raw] and view.report_box.GetValue() == raw
        assert not view.busy

    # Owned workspace validation still uses the dialog's captured locale,
    # including a New batch after the frame language changes.
    owned = 'Add reviewed books and explicitly choose every output parent first.'
    view.dispatch('preview')
    assert view.report_box.GetValue() == caption(language, owned)
    click(view, 'new')
    assert view.report_box.GetValue() == caption(language, ui.HELP)
    view.dispatch('preview')
    assert view.report_box.GetValue() == caption(language, owned)
    with pytest.raises(ValueError) as default_error:
        ui.BookWorkspace(view.groups).snapshot()
    assert str(default_error.value) == owned


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_changed_scope_refuses_all_actions_and_stale_modal_destination(scene, language):
    view = scene.open(language)
    plan, output = add_plan(scene, view)
    original_rows = deepcopy(tuple(view.state.rows))
    generation = view.state.generation
    candidate = scene.base / 'New export after changed scope'
    candidate.mkdir()
    scene.wx.answers.append({'path': str(candidate),
                             'hook': lambda: setattr(scene.frame, 'active', ('other', None))})
    click(view, 'output')
    assert view.report_box.GetValue() == caption(language,
        'The active library changed. Reopen the book review in its original scope.')
    assert tuple(view.state.rows) == original_rows and scene.wx.prompts[-1].destroy_count == 1
    assert view.state.generation == generation
    view.dispatch('preview')
    assert not scene.frame.calls and view.state.reviewed is None
    assert view.selection() == plan.id


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_action_open_failure_uses_plain_localized_chrome_without_rewriting_raw_error(scene, language):
    view = scene.open(language)
    scene.frame.working = True
    actions = ui.BookBatchActions(scene.frame)
    assert actions.open() is None and not actions.views
    error = caption(language, 'Finish the current desktop operation first.')
    assert scene.frame.reports == [caption(language, 'Book batch could not open: {error}', error=error)]
    assert view.alive and not scene.frame.calls
    scene.frame.working = False


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('changed', [False, True])
def test_add_handler_captures_real_literal_source_and_refuses_changed_selected_book(scene, language, changed):
    view = scene.open(language)
    voice = selected_voice(view)
    view.language.ChangeValue('uk')
    click(view, 'add')
    assert view.busy and not view.state.rows and len(scene.frame.pending) == 1
    before_selection = scene.panel._selection()
    def after(plan):
        if changed:
            scene.panel._selection = lambda: ('literal', 'selection', 'different-book')
    plan = scene.frame.finish(after=after)
    assert plan.source['title'] == 'Авторська назва {book} / ü'
    assert plan.source['text'] == 'Original first line.\n\nДругий незмінний абзац {literal}.'
    assert plan.role.voice == voice['id'] and plan.role.language == 'uk'
    assert plan.options.mode == 'document' and plan.sample_rate == 48000 and plan.format == 'wav'
    if changed:
        assert not view.state.rows and view.state.reviewed is None
        assert view.report_box.GetValue() == caption(language,
            'The selected book changed during capture. Select and review it again.')
    else:
        assert scene.panel._selection() == before_selection
        assert view.state.rows[0]['plan'] is plan and view.state.rows[0]['output'] is None
        assert view.selection() == plan.id
        assert view.report_box.GetValue() == caption(language,
            'Retained source preview: %d exact parts. Choose an output parent and Preview entire batch.') % len(plan.parts)
    assert not view.busy and not view.buttons['run'].enabled


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_measured_actions_keep_separate_exact_approval_and_literal_receipt_paths(scene, monkeypatch, language):
    view = scene.open(language)
    plan, output = add_plan(scene, view)
    archive = str(output / 'Literal measured {receipt} ü.zip')
    view.duration_output.SetValue(archive)
    reviews, publications, verifications = [], [], []
    review = {'approval_sha256': 'b' * 64, 'output': archive,
              'content': {'pcm': {'frames': 24000, 'sample_rate': 24000}, 'notice': NOTICE,
                          'parts': [{'index': 1, 'start_frame': 0, 'end_frame': 24000,
                                     'frames': 24000, 'name': 'Literal {name} ü.wav'}]}}
    receipt = {'id': 'raw-{receipt}-id', 'status': 'complete', 'output': archive,
               'notice': NOTICE, 'cleanup_warning': 'Literal cleanup warning {name} / 漢字'}
    originals = deepcopy((review, receipt))

    def inspect(identity, index, path, **kwargs):
        reviews.append((identity, index, path, kwargs))
        kwargs['guard']()
        assert not kwargs['cancelled']()
        return review

    def publish(identity, index, path, **kwargs):
        publications.append((identity, index, path, kwargs))
        kwargs['guard']()
        assert not kwargs['cancelled']()
        return receipt

    def verify(identity, index, receipt_id, **kwargs):
        verifications.append((identity, index, receipt_id, kwargs))
        assert not kwargs['cancelled']()
        return receipt

    monkeypatch.setattr(scene.books, 'review_duration', inspect)
    monkeypatch.setattr(scene.books, 'publish_duration', publish)
    monkeypatch.setattr(scene.books, 'duration_publications',
        lambda identity, index: [{'id': receipt['id'], 'status': 'complete', 'created': 'literal timestamp'}])
    monkeypatch.setattr(scene.books, 'verify_duration', verify)
    click(view, 'duration_review')
    scene.frame.finish()
    assert len(reviews) == 1 and not publications and view.measured[2] is review
    assert view.buttons['duration_publish'].enabled
    prior_approval = view.measured[1]
    view.duration_ms.SetValue('600001')
    view.dispatch('duration_publish')
    assert not publications and not scene.frame.pending and view.measured is None
    assert view.report_box.GetValue() == caption(language,
        'Preview these exact measured frames and destination before Publish.')
    click(view, 'duration_review')
    scene.frame.finish()
    current_approval = view.measured[1]
    assert current_approval is not prior_approval
    click(view, 'duration_publish')
    scene.frame.finish()
    assert len(publications) == 1 and publications[0][:3] == (plan.id, 1, archive)
    args = publications[0][3]
    assert args['review_sha256'] == 'b' * 64
    assert args['maximum_ms'] == 600001 and args['name_template'] == '{index:04d} - {book} - {part}'
    assert args['destination_approval'] is current_approval
    assert view.measured is None and not Path(archive).exists()
    shown = view.report_box.GetValue()
    assert receipt['id'] in shown and archive in shown and receipt['cleanup_warning'] in shown
    assert caption(language, 'Measured PCM publication %s. Receipt: %s') % (
        caption(language, 'complete'), receipt['id']) in shown
    scene.wx.answers.append({'selection': 0})
    click(view, 'duration_verify')
    scene.frame.finish()  # listing opens the actual choice and queues verification
    prompt = scene.wx.prompts[-1]
    assert prompt.title == caption(language, 'Saved measured publication receipts')
    assert prompt.choices == ['literal timestamp — ' + caption(language, 'complete') + ' — raw-{receipt}-id']
    scene.frame.finish()
    assert verifications[0][:3] == (plan.id, 1, 'raw-{receipt}-id')
    assert verifications[0][3]['output'] == archive
    assert view.report_box.GetValue() == caption(language,
        'Exact measured publication verified: %s\n%s\nNo new synthesis or runtime qualification.') % (
            receipt['id'], archive)
    assert (review, receipt) == originals and not Path(archive).exists()
