"""Book-batch presentation and unchanged review ownership; native wx is a separate gate."""
from copy import deepcopy
from string import Formatter
import re
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio.book_audio import BookAudioService
from carr_library.ui import book_batch_dialog as ui
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.audio.test_book_plans import library, make_plan
from tests.ui.test_book_batch_dialog import shell
from tests.ui.test_voice_corpus_dialog_language import Control


def native_wx():
    wx = SimpleNamespace(
        DEFAULT_DIALOG_STYLE=1, RESIZE_BORDER=2, VSCROLL=4, TAB_TRAVERSAL=8,
        VERTICAL=16, HORIZONTAL=32, ALL=64, EXPAND=128, TE_READONLY=256, TE_MULTILINE=512,
        DD_DEFAULT_STYLE=1024, DD_DIR_MUST_EXIST=2048, FD_SAVE=4096,
        ID_ANY=-1, NOT_FOUND=-1, ID_OK=1, ID_CANCEL=5,
        EVT_TEXT='text', EVT_BUTTON='button', EVT_LISTBOX='listbox',
        EVT_CLOSE='close', EVT_WINDOW_DESTROY='destroy',
        picker_result=1, picker_selection=1, picker_path='Original {owner} & дані.zip',
        pickers=[],
    )

    class Widget(Control):
        def __init__(self, parent=None, identity=-1, label='', *, kind='control',
                     value='', choices=(), style=0, **kwargs):
            super().__init__(parent, label=label, value=value)
            self.kind, self.identity, self.style = kind, identity, style
            self.items, self.selection, self.children = list(choices), -1, []
            self.enabled, self.shown = True, False
            if hasattr(parent, 'children'):
                parent.children.append(self)
        def GetId(self): return self.identity
        def GetParent(self): return self.parent
        def GetName(self): return self.name
        def SetLabel(self, value): self.label = value
        def Enable(self, enabled): self.enabled = bool(enabled)
        def SetSelection(self, selected): self.selection = selected
        def GetSelection(self): return self.selection
        def GetStringSelection(self):
            return self.items[self.selection] if 0 <= self.selection < len(self.items) else ''
        def SetItems(self, items): self.items, self.selection = list(items), -1
        def SetScrollRate(self, *rates): self.scroll_rate = rates
        def SetMinSize(self, size): self.minimum = size
        def SetSizer(self, layout): self.layout = layout
        def Show(self): self.shown = True

    class Dialog(Widget):
        def __init__(self, parent, *, title, **kwargs):
            super().__init__(parent, kind='dialog', **kwargs)
            self.title = title

    class Picker(Dialog):
        def __init__(self, parent, title, *, message='', choices=(), **kwargs):
            super().__init__(parent, title=title, **kwargs)
            self.message, self.items, self.kwargs = message, list(choices), kwargs
            self.selection = wx.picker_selection
            self.buttons = {
                wx.ID_OK: Widget(self, wx.ID_OK, '&OK', kind='button'),
                wx.ID_CANCEL: Widget(self, wx.ID_CANCEL, '&Cancel', kind='button'),
            }
            self.GetPath = Mock(return_value=wx.picker_path)
            wx.pickers.append(self)
        def FindWindow(self, identity): return self.buttons.get(identity)
        def ShowModal(self): return wx.picker_result
        def GetSelections(self): return (self.selection,)

    def factory(kind):
        return lambda parent, **kwargs: Widget(parent, kind=kind, **kwargs)

    wx.Dialog = Dialog
    wx.ScrolledWindow, wx.StaticText = factory('scroller'), factory('static')
    wx.TextCtrl, wx.ListBox, wx.Choice = factory('text'), factory('list'), factory('choice')
    wx.CheckBox = lambda parent, **kwargs: Widget(parent, kind='check', value=False, **kwargs)
    wx.Button = lambda parent, identity, label: Widget(parent, identity, label, kind='button')
    wx.BoxSizer = wx.WrapSizer = lambda orientation: SimpleNamespace(Add=lambda *a, **k: None)
    wx.SingleChoiceDialog = lambda parent, message, title, choices: Picker(
        parent, title, message=message, choices=choices)
    wx.MultiChoiceDialog = wx.SingleChoiceDialog
    wx.DirDialog = wx.FileDialog = lambda parent, title, **kwargs: Picker(parent, title, **kwargs)
    wx.CallAfter = lambda callback, *args: callback(*args)
    return wx


@pytest.fixture
def build_view(library):
    views = []
    def create(language):
        app, workspace, *_ = library
        frame = SimpleNamespace(ui_language=language, library=app, active=(workspace, None),
            cancel_event=Event(), working=False, busy=False, _closing=False, book=None)
        wx = native_wx()
        view = ui.BookBatchDialog(frame, service=BookAudioService(app, workspace), wx_module=wx)
        views.append(view)
        return view, wx
    yield create
    for view in views:
        view.dispose()


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
def test_full_dialog_has_translated_native_sibling_captions_and_literal_defaults(build_view, language):
    view, wx = build_view(language)
    uk = language == 'uk'
    assert view.dialog.title == ('Перевірені книжки — впорядкований пакет озвучення'
        if uk else 'Reviewed books — ordered audio batch')
    assert view.dialog.name == ('Робоче місце перевірки озвучення кількох книжок'
        if uk else 'Reviewed multi-book audio workspace')
    assert view.selected.name == ('Перевірені книжки в порядку виконання'
        if uk else 'Reviewed books in execution order')
    assert view.report_box.name == ('Точний перегляд, перебіг і збережений результат'
        if uk else 'Exact review, progress and retained result')
    assert view.buttons['run'].label == ('Запустити або продовжити' if uk else 'Run or resume')
    assert view.buttons['close'].label == ('Закрити' if uk else 'Close')
    fields = (view.title, view.selected, view.voice, view.language, view.voice_rate, view.pitch,
        view.volume, view.pan, view.mode, view.characters, view.pattern, view.ignore_case,
        view.template, view.format, view.rate, view.first, view.last, view.duration_index,
        view.duration_ms, view.duration_template, view.duration_output, view.report_box)
    for control in fields:
        prior = view.body.children[view.body.children.index(control) - 1]
        assert prior.kind == 'static' and prior.parent is control.parent
        assert prior.label == control.name
    assert view.report_box.style == wx.TE_MULTILINE | wx.TE_READONLY
    assert view.report_box.value == (ui._UK[ui.HELP] if uk else ui.HELP)
    assert view.title.value == 'Book audio batch' and view.language.value == 'uk'
    assert view.voice.selection == wx.NOT_FOUND and view.voice.items == []
    assert view.mode.items == list(ui.MODES) and view.format.items == list(ui.FORMATS)
    assert view.template.value == view.duration_template.value == '{index:04d} - {book} - {part}'
    assert view.rate.GetStringSelection() == '48000'
    assert view.duration_output.value == '' and not view.ignore_case.value


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_busy_dialog_preserves_readable_raw_progress_and_edit_locks(build_view, language):
    view, wx = build_view(language)
    view.busy, view.operation_token, view.operation_finished = True, 4, False
    view.controls()
    assert not view.title.enabled and not view.selected.enabled and not view.duration_output.enabled
    assert all(button.enabled is (key in ('pause', 'cancel', 'close'))
        for key, button in view.buttons.items())
    assert view.report_box.enabled and view.report_box.style == wx.TE_READONLY | wx.TE_MULTILINE
    view._progress(4, 'Help')
    assert view.report_box.value == 'Help'
    view._progress(3, 'late original {raw}')
    assert view.report_box.value == 'Help'
    view.frame.library = object()
    view._progress(4, 'foreign original {raw}')
    assert view.report_box.value == 'Help'


def review_values(prepared):
    role = SimpleNamespace(voice='Close', language='en-US', rate=-2, pitch=3,
        volume=.75, pan=-.2, effects=('literal-effect',))
    plan = SimpleNamespace(source=dict(title='Help', warnings=['Warning {original} & exact', 'Close']),
        role=role, format='wav', sample_rate=8000, options=SimpleNamespace(mode='characters'),
        parts=(SimpleNamespace(start=0, end=17),))
    batch = SimpleNamespace(title='Close')
    reviewed = SimpleNamespace(prepared=prepared, fingerprint='a' * 64,
        books=(SimpleNamespace(destinations=('Private {owner} & дані/Help.wav',)),))
    return batch, (plan,), reviewed


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
@pytest.mark.parametrize('prepared', [False, True])
def test_review_localizes_only_fixed_templates_and_preserves_exact_book_data(language, prepared):
    values = review_values(prepared)
    before = deepcopy(values)
    tr = dialog_translator(SimpleNamespace(ui_language=language), ui._UK)
    text = ui.review_text(*values, translate=tr)
    english = '\n'.join([
        'PREPARED — Run is a separate action.' if prepared else 'PREVIEW — no audio has started.',
        'Close', 'Review SHA-256: ' + 'a' * 64, '', '1. Help',
        'Voice: Close; language: en-US; format: wav; rate: 8000',
        'Speech rate: -2; pitch: 3; volume: 0.75; pan: -0.2; effects: 1',
        'Split: characters; exact parts: 1',
        '1. Characters 0..17; Private {owner} & дані/Help.wav',
        'Warning {original} & exact', 'Close',
    ])
    assert ui.review_text(*values) == english
    if language == 'uk':
        assert text.startswith('ПІДГОТОВЛЕНО —' if prepared else 'ПОПЕРЕДНІЙ ПЕРЕГЛЯД —')
        assert 'Голос: Close; мова: en-US; формат: wav; частота: 8000' in text
        assert 'Поділ: characters; точних частин: 1' in text
    else:
        assert text == english
    assert text.splitlines()[1] == 'Close' and '\n1. Help\n' in text
    assert text.endswith('Warning {original} & exact\nClose')
    assert 'a' * 64 in text and 'Private {owner} & дані/Help.wav' in text
    assert values == before


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
def test_measured_review_preserves_frame_boundaries_notice_and_output_identity(language):
    value = dict(approval_sha256='b' * 64, output='Private {owner}/Close.zip',
        content=dict(pcm=dict(frames=16001, sample_rate=8000), notice='Close',
            parts=[dict(index=1, start_frame=0, end_frame=9000, frames=9000, name='Help.wav'),
                   dict(index=2, start_frame=9000, end_frame=16001, frames=7001, name='Close.wav')]))
    before = deepcopy(value)
    tr = dialog_translator(SimpleNamespace(ui_language=language), ui._UK)
    text = ui.duration_text(value, translate=tr)
    english = '\n'.join([
        'MEASURED PREVIEW — no output has been published.',
        'Approval SHA-256: ' + 'b' * 64, 'Private {owner}/Close.zip',
        '16001 exact frames; 8000 Hz; stereo PCM16.', 'Close',
        '1. Frames 0..9000; 1.125000 seconds; Help.wav',
        '2. Frames 9000..16001; 0.875125 seconds; Close.wav',
    ])
    assert ui.duration_text(value) == english
    if language == 'uk':
        assert text.startswith('ПЕРЕГЛЯД ВИМІРЯНИХ ЧАСТИН —')
        assert '16001 точних кадрів; 8000 Гц; стерео PCM16.' in text
        assert '2. Кадри 9000..16001; 0.875125 секунди; Close.wav' in text
    else:
        assert text == english
    assert '\nClose\n' in text and 'Private {owner}/Close.zip' in text and 'b' * 64 in text
    assert value == before


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_real_plan_rows_keep_identity_selection_and_unreviewed_output_permission(build_view, library, language):
    view, wx = build_view(language)
    first = make_plan(library)
    app, workspace, *_ = library
    exact = app.add_text(workspace, 'Close', 'Help {original} & source.', language='en')
    second = make_plan(library, item=exact)
    before = (first.to_dict(), second.to_dict())
    view.state.add(first)
    view.state.add(second)
    view.render(second.id)
    assert view.displayed == (first.id, second.id) and view.selection() == second.id
    assert view.selected.items[1].startswith('2. Close; fixture:uk; wav;')
    assert all(row.endswith('; місце результатів не перевірено' if language == 'uk'
        else '; output not reviewed') for row in view.selected.items)
    assert all(row['output'] is None for row in view.state.rows)
    assert (first.to_dict(), second.to_dict()) == before
    view.state.move(second.id, -1)
    view.render(second.id)
    assert view.selection() == second.id and view.state.index(second.id) == 0


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
@pytest.mark.parametrize('accepted', [False, True])
def test_choice_dialog_translates_prompt_and_stock_buttons_without_touching_rows(build_view, language, accepted):
    view, wx = build_view(language)
    wx.picker_result = wx.ID_OK if accepted else wx.ID_CANCEL
    rows = ['Help', 'Close {original} & Книжка']
    assert view._choices('Saved ordered book batches', rows) == (1 if accepted else None)
    picker, = wx.pickers
    assert picker.title == ('Збережені впорядковані пакети книжок'
        if language == 'uk' else 'Saved ordered book batches')
    assert picker.message == ('Виберіть наявний перевірений елемент.'
        if language == 'uk' else 'Choose an existing reviewed item.')
    assert picker.items == rows and picker.destroyed
    assert picker.buttons[wx.ID_CANCEL].name == ('Скасувати' if language == 'uk' else 'Cancel')
    assert picker.buttons[wx.ID_OK].name == ('Гаразд' if language == 'uk' else 'OK')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('accepted', [False, True])
def test_measured_picker_preserves_literal_path_filter_and_cancel(build_view, language, accepted):
    view, wx = build_view(language)
    view.duration_output.SetValue('Prior {literal}.zip')
    wx.picker_result = wx.ID_OK if accepted else wx.ID_CANCEL
    view.dispatch('duration_choose')
    picker, = wx.pickers
    assert picker.title == ('Виберіть новий архів виміряних частин PCM'
        if language == 'uk' else 'Choose a new measured PCM archive')
    assert picker.kwargs['style'] == wx.FD_SAVE
    assert picker.kwargs['wildcard'].split('|')[1::2] == ['*.zip']
    assert picker.destroyed and picker.GetPath.call_count == int(accepted)
    assert view.duration_output.value == (wx.picker_path if accepted else 'Prior {literal}.zip')
    assert view.state.rows == [] and view.state.reviewed is None


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_empty_selection_reports_localized_error_without_retargeting(build_view, language):
    view, wx = build_view(language)
    view.dispatch('remove')
    assert view.report_box.value == ('Виберіть перевірену книжку.'
        if language == 'uk' else 'Choose a reviewed book.')
    assert view.state.rows == [] and not view.busy


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_open_refusal_preserves_busy_gate_and_localizes_only_the_message(monkeypatch, language):
    frame = SimpleNamespace(ui_language=language, working=True, busy=False, _closing=False, report=Mock())
    construct = Mock(side_effect=AssertionError('busy opening must be refused'))
    monkeypatch.setattr(ui, 'BookBatchDialog', construct)
    actions = ui.BookBatchActions(frame)
    assert actions.open() is None and actions.views == []
    construct.assert_not_called()
    assert frame.report.call_args.args == (('Не вдалося відкрити пакет книжок: '
        'Спочатку завершіть поточну операцію програми.' if language == 'uk'
        else 'Book batch could not open: Finish the current desktop operation first.'),)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_actual_owned_callback_contract_keeps_job_result_and_raw_progress(language):
    view = shell()
    view.frame.ui_language = language
    captured, completed = {}, []
    def run_job(label, work, done, failed):
        captured.update(label=label, work=work, done=done, failed=failed)
        return True
    view.frame.run_job = run_job
    result = {'id': 'Close {original}', 'output': 'Help & exact'}
    operation = Mock(return_value=result)
    view.begin('Preparing managed book parts', operation, completed.append)
    assert captured['label'] == ('Підготовка керованих частин книжок'
        if language == 'uk' else 'Preparing managed book parts')
    assert view.busy and not view.cancel.is_set()
    view._progress(view.operation_token, 'Help')
    assert view.messages == ['Help']
    captured['done'](captured['work']())
    operation.assert_called_once_with()
    assert completed == [result] and completed[0] is result
    assert not view.busy and view.operation_finished


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_declined_submission_keeps_settlement_state_and_localizes_explanation(language):
    view = shell()
    view.frame.ui_language = language
    view.frame.run_job = Mock(return_value=False)
    operation, done = Mock(), Mock()
    view.begin('Preparing managed book parts', operation, done)
    operation.assert_not_called()
    done.assert_not_called()
    assert not view.busy and view.operation_finished and not view.cancel.is_set()
    assert view.messages == [('Не вдалося розпочати операцію з книжками. '
        'Дочекайтеся завершення поточної операції програми.' if language == 'uk'
        else 'Book operation could not start. Wait for the current desktop operation.')]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('key', ['pause', 'cancel'])
def test_translated_stop_keeps_original_action_token_and_retained_state(build_view, language, key):
    view, wx = build_view(language)
    view.busy, view.operation_token = True, 7
    before = (view.state.generation, view.state.batch, view.state.reviewed, list(view.state.rows))
    view.dispatch(key)
    assert view.action == key and view.cancel.is_set() and view.busy and view.operation_token == 7
    assert (view.state.generation, view.state.batch, view.state.reviewed, view.state.rows) == before
    assert view.report_box.value == ('Запитано зупинку; очікування завершення керованого працівника '
        'й поточної публікації.' if language == 'uk'
        else 'Stop requested; waiting for the owned worker and current publication to settle.')


def test_fixed_translation_templates_preserve_fields_percent_formats_and_file_patterns():
    formatter = Formatter()
    fields = lambda value: sorted((name, spec, conversion)
        for _, name, spec, conversion in formatter.parse(value) if name is not None)
    percent = lambda value: re.findall(r'%(?:\.\d+)?[dsf]', value)
    english = dialog_translator(SimpleNamespace(ui_language='en'), ui._UK)
    ukrainian = dialog_translator(SimpleNamespace(ui_language='uk'), ui._UK)
    for original, translated in ui._UK.items():
        assert english(original) == original
        assert fields(original) == fields(translated), original
        assert percent(original) == percent(translated), original
        if '|' in original:
            assert original.split('|')[1::2] == translated.split('|')[1::2]
    assert ukrainian('User {original} & exact') == 'User {original} & exact'
