"""Portable UI contract: fake wx, real dialog callbacks, no native accessibility claims."""
import sys
from types import SimpleNamespace
import pytest
from carr_library.audio.models import Clip, Marker, ProductionPlan
from carr_library.ui.audio_clips import show_clip_editor, FIELDS
from carr_library.ui.audio_markers import show_marker_editor
from carr_library.ui.audio_publication import show_publication_options


class Widget:
    def __init__(self, parent=None, id=None, label='', title='', value='', choices=(), **kw):
        self.parent, self.id, self.label, self.title = parent, id, label, title
        self.value, self.items, self.name = value, list(choices), ''
        self.selection, self.enabled, self.focused = -1, True, False
        self.handlers, self.children = {}, []
        self.result, self.destroyed, self.escape = None, False, None
        self.modal = False
        if hasattr(parent, 'children'):
            parent.children.append(self)

    def SetName(self, value): self.name = value
    def SetLabel(self, value): self.label = value
    def SetSelection(self, value): self.selection = value
    def GetSelection(self): return self.selection
    def SetItems(self, value): self.items = list(value)
    def ChangeValue(self, value): self.value = value
    def GetValue(self): return self.value
    def SetMaxLength(self, value): self.maximum = value
    def SetSizer(self, value): self.sizer = value
    def SetScrollRate(self, *args): pass
    def FitInside(self): pass
    def Enable(self, value): self.enabled = value
    def SetFocus(self): self.focused = True
    def SetEscapeId(self, value): self.escape = value
    def GetParent(self): return self.parent
    def Bind(self, event, handler, id=None): self.handlers[event, id] = handler
    def Unbind(self, event, handler=None): self.handlers.pop((event, None), None)
    def IsModal(self): return self.modal
    def IsShown(self): return self.modal
    def EndModal(self, value):
        assert self.modal and not self.destroyed, 'EndModal requires a live modal dialog'
        self.result = value
        self.modal = False
    def Destroy(self):
        self.modal = False
        self.destroyed = True
    def FindWindow(self, identifier): return next((child for child in self.children if child.id == identifier), None)
    def CreateStdDialogButtonSizer(self, flags):
        Widget(self, wx.ID_OK, label='System OK')
        Widget(self, wx.ID_CANCEL, label='System Cancel')
        return Sizer()

    def ShowModal(self):
        assert not self.modal and not self.destroyed
        self.modal = True
        try:
            callback = self.handlers.get((wx.EVT_SHOW, None))
            if callback:
                callback(SimpleNamespace(IsShown=lambda: True, Skip=lambda: None))
            while wx.pending:
                func, args = wx.pending.pop(0)
                func(*args)
            return wx.ID_CANCEL if self.result is None else self.result
        finally:
            self.modal = False

    def click(self, identifier=None):
        self.handlers[wx.EVT_BUTTON, identifier](None)


class Sizer:
    def __init__(self, *args, **kw): pass
    def Add(self, *args, **kw): pass
    def AddGrowableCol(self, *args): pass


wx = SimpleNamespace()


@pytest.fixture(autouse=True)
def fake_wx(monkeypatch):
    wx.pending = []
    for key in ('Dialog', 'StaticText', 'Choice', 'TextCtrl', 'Button', 'ScrolledWindow'):
        setattr(wx, key, Widget)
    wx.BoxSizer = wx.FlexGridSizer = Sizer
    for i, key in enumerate(('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
                              'EXPAND', 'ALL', 'ALIGN_CENTER_VERTICAL', 'TE_READONLY', 'TE_MULTILINE',
                              'ALIGN_RIGHT', 'OK', 'CANCEL', 'VSCROLL', 'LEFT', 'RIGHT')):
        setattr(wx, key, 1 << i)
    wx.ID_OK, wx.ID_CANCEL = 100, 101
    wx.EVT_BUTTON, wx.EVT_CHOICE, wx.EVT_SHOW = 'button', 'choice', 'show'
    wx.CallAfter = lambda fn, *args: wx.pending.append((fn, args))
    monkeypatch.setitem(sys.modules, 'wx', wx)


def owner(language):
    return Widget(Widget(SimpleNamespace(ui_language=language)))


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action', ['favorite', 'browse_favorites', 'remove_favorite'])
def test_audio_favorite_actions_are_named_native_requests(monkeypatch, language, action):
    from carr_library.ui.research_actions import NativeDialogs
    metadata = {'name': 'Мотив & 1', 'rights': 'Test only', 'provenance': 'Original test PCM', 'recipe_path': ''}
    monkeypatch.setattr(NativeDialogs, 'fields', lambda *args, **kwargs: metadata)
    monkeypatch.setattr(NativeDialogs, 'choose', lambda *args, **kwargs: 0)
    def ready(dialog, fields, buttons, status):
        for key, mnemonic in (('favorite', 'V'), ('browse_favorites', 'U'), ('remove_favorite', 'E')):
            assert buttons[key].enabled
            assert '&' not in buttons[key].name and buttons[key].name
            assert mnemonic.lower() in buttons[key].label.lower()
            if language == 'uk':
                assert buttons[key].label.endswith('(&' + mnemonic + ')')
        fields['start'].ChangeValue('0.25')
        buttons[action].click()
    result = show_clip_editor(owner(language), clip_plan(), selected_id='clip-one',
        local_favorites=[{'id': 'saved-one', 'name': 'Мотив & 1'}], on_ready=ready)
    assert result['action'] == action
    if action == 'favorite':
        assert result['clip_id'] == 'clip-one' and result['fields'] == metadata
    elif action == 'browse_favorites':
        assert result['position'] == .25
    else:
        assert result['favorite_id'] == 'saved-one'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('cancel', ['fields', 'owner'])
def test_audio_favorite_nested_cancel_cannot_commit_a_late_request(monkeypatch, language, cancel):
    from carr_library.ui.research_actions import NativeDialogs
    def fields(self, parent, *args, **kwargs):
        if cancel == 'owner':
            parent.EndModal(wx.ID_CANCEL)
            return {'name': 'late', 'rights': 'test', 'provenance': 'test', 'recipe_path': ''}
        return None
    monkeypatch.setattr(NativeDialogs, 'fields', fields)
    def ready(dialog, controls, buttons, status):
        buttons['favorite'].click()
        assert dialog.result != wx.ID_OK
    assert show_clip_editor(owner(language), clip_plan(), selected_id='clip-one', on_ready=ready) is None


def marker_plan():
    # The dialog consumes a validated plan; isolate only this boundary, not marker_values.
    plan = object.__new__(ProductionPlan)
    for key, value in dict(input_kind='script', sample_rate=48000,
                           scenes=(SimpleNamespace(id='scene-a', title='Épisode {1}'),),
                           markers=(Marker('marker-a', 'scene-a', 0.5, 'Мітка {A}&'),)).items():
        object.__setattr__(plan, key, value)
    return plan


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_marker_names_mnemonics_and_unchanged_request(language):
    plan = marker_plan()
    seen = []
    def ready(dialog, fields, buttons, status):
        seen.append(dialog)
        assert dialog.title == dialog.name == ('Мітки сцен' if language == 'uk' else 'Scene markers')
        assert fields['scene'].items == ['1. Épisode {1}']
        assert fields['scene'].focused
        assert fields['label'].value == 'Мітка {A}&'
        assert fields['marker'].items == ['Мітка {A}& — 0.5 ' + ('с' if language == 'uk' else 'seconds')]
        assert fields['label'].name == ('Назва мітки' if language == 'uk' else 'Marker name')
        for action, key in [('add', 'A'), ('edit', 'S'), ('remove', 'R')]:
            button = buttons[action]
            assert ('&' + key) in button.label and '&' not in button.name
            if language == 'uk':
                assert button.label.endswith('(&' + key + ')') and '(' not in button.name
        fields['label'].ChangeValue('Нова {назва}&')
        fields['position'].ChangeValue('0.00003')
        buttons['edit'].click()
    result = show_marker_editor(owner(language), plan, selected_id='marker-a', on_ready=ready)
    assert result == {'action':'edit', 'marker_id':'marker-a', 'label':'Нова {назва}&', 'position':1/48000}
    assert plan.markers[0].label == 'Мітка {A}&' and seen[0].destroyed


@pytest.mark.parametrize('position,label,expected', [
    ('abc','Name','Введіть позицію мітки як скінченне число.'),
    ('nan','Name','Позиція мітки має бути скінченним числом'),
    ('-1','Name','Позиція мітки має бути скінченним числом'),
    ('1','','Назва мітки має містити'),
    ('1','a\nb','Назва мітки має бути в одному рядку.'),
    ('1','a\x01b','Назва мітки містить керівний символ.'),
])
def test_marker_invalid_form_reports_and_does_not_accept(position, label, expected):
    def ready(dialog, fields, buttons, status):
        fields['position'].ChangeValue(position)
        fields['label'].ChangeValue(label)
        buttons['add'].click()
        assert expected in status.value and status.focused and dialog.result is None
    assert show_marker_editor(owner('uk'), marker_plan(), on_ready=ready) is None


@pytest.mark.parametrize('language', ['en','uk'])
@pytest.mark.parametrize('book_format', ['epub','daisy-2.02'])
def test_publication_interface_language_independent_of_book_language(language, book_format):
    seen = []
    def ready(dialog, fields, status):
        seen.append(dialog)
        assert dialog.title == dialog.name == ('Метадані синхронізованої аудіокнижки' if language == 'uk' else 'Synchronized audiobook metadata')
        assert fields['language'].value == 'sk-SK' and fields['language'].focused
        assert fields['language'].name == ('Код мови видання' if language == 'uk' else 'Publication language code')
        assert dialog.escape == wx.ID_CANCEL
        for identifier, caption in [(wx.ID_OK, 'Підтвердити' if language == 'uk' else 'OK'), (wx.ID_CANCEL, 'Скасувати' if language == 'uk' else 'Cancel')]:
            button = dialog.FindWindow(identifier)
            assert button.name == caption
            assert caption in button.label
        fields['creator'].ChangeValue('Author {1} & Автор')
        if book_format == 'daisy-2.02':
            fields['publisher'].ChangeValue('Vydavateľstvo')
        else:
            assert 'publisher' not in fields
        dialog.click(wx.ID_OK)
    result = show_publication_options(owner(language), book_format, language='sk-SK', on_ready=ready)
    expected = {'language':'sk-SK','creator':'Author {1} & Автор'}
    if book_format == 'daisy-2.02': expected['publisher'] = 'Vydavateľstvo'
    assert result == expected and seen[0].destroyed


@pytest.mark.parametrize('book_format,code,creator,publisher,expected', [
    ('epub','not a tag','','','Виберіть код мови'),
    ('epub','uk','a\x01b','','Ім’я автора неможливо'),
    ('daisy-2.02','zh-Hant','','Publisher','DAISY 2.02 потребує'),
    ('daisy-2.02','uk','','','Вкажіть видавця для DAISY 2.02.'),
    ('daisy-2.02','uk','','  ','Вкажіть видавця для DAISY 2.02.'),
    ('daisy-2.02','uk','','a\x01b','Назву видавця неможливо'),
])
def test_publication_invalid_form_no_output(book_format, code, creator, publisher, expected):
    def ready(dialog, fields, status):
        fields['language'].ChangeValue(code)
        fields['creator'].ChangeValue(creator)
        if 'publisher' in fields: fields['publisher'].ChangeValue(publisher)
        dialog.click(wx.ID_OK)
        assert dialog.result is None and status.focused and expected in status.value
    assert show_publication_options(owner('uk'), book_format, on_ready=ready) is None


def test_cancel_keeps_original_marker_and_no_publication():
    plan = marker_plan()
    assert show_marker_editor(owner('uk'), plan) is None
    assert plan.markers[0].position == 0.5
    assert show_publication_options(owner('uk'), 'epub') is None


def test_reopen_reads_current_frame_language():
    root = SimpleNamespace(ui_language='uk')
    parent = Widget(root)
    seen = []
    show_publication_options(parent, 'epub', on_ready=lambda d, *_: seen.append(d.title))
    root.ui_language = 'en'
    show_publication_options(parent, 'epub', on_ready=lambda d, *_: seen.append(d.title))
    assert seen == ['Метадані синхронізованої аудіокнижки','Synchronized audiobook metadata']


def test_parent_chain_cycle_or_missing_language_falls_back_to_english():
    parent = Widget()
    parent.parent = parent
    for p in (parent, None, SimpleNamespace(ui_language='sk')):
        seen = []
        show_publication_options(p, 'epub', on_ready=lambda d, *_: seen.append(d.title))
        assert seen == ['Synchronized audiobook metadata']


def assert_native_creation_order(control):
    """The fake records construction, not sizer order or OS accessibility."""
    children = control.parent.children
    index = children.index(control)
    assert index > 0
    assert control.name
    assert children[index - 1].label == control.name, (control.name, children[index - 1].label)


def clip_plan():
    clip = Clip('clip-one', 'retained.wav', title='Мікрофон {A}&', duration=.5)
    return SimpleNamespace(scenes=(SimpleNamespace(
        id='scene-a', title='Глава {A}&', clips=(clip,), minimum_duration=1),))


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('kind', ['clip', 'marker', 'epub', 'daisy-2.02'])
def test_res13_native_label_creation_order_and_status(language, kind):
    seen = []
    def ready(dialog, controls, *tail):
        status = tail[-1]
        seen.append(dialog)
        for control in controls.values():
            assert_native_creation_order(control)
        assert_native_creation_order(status)
        assert dialog.escape == wx.ID_CANCEL
        assert status.value
    if kind == 'clip':
        result = show_clip_editor(owner(language), clip_plan(),
                                  selected_id='clip-one', on_ready=ready)
    elif kind == 'marker':
        result = show_marker_editor(owner(language), marker_plan(),
                                    selected_id='marker-a', on_ready=ready)
    else:
        result = show_publication_options(owner(language), kind, on_ready=ready)
    assert result is None and seen[0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_res13_clip_fields_and_mnemonics_keep_canonical_edit(language):
    plan = clip_plan()
    seen = []
    def ready(dialog, controls, buttons, status):
        seen.append(dialog)
        assert len(controls) == 9 + len(FIELDS)
        assert controls['scene'].focused
        assert controls['title'].value == 'Мікрофон {A}&'
        assert controls['scene'].items == ['Глава {A}&']
        expected = dict(zip(
            ('add', 'edit', 'remove', 'move', 'duration', 'preview', 'copy',
             'cut', 'paste', 'split', 'join', 'consolidate', 'crossfade',
             'favorite', 'browse_favorites', 'remove_favorite'),
            'ASRMDPCTLIJNFVUE'))
        assert set(buttons) == set(expected)
        for action, mnemonic in expected.items():
            caption = buttons[action].label
            assert caption.count('&') == 1
            assert caption[caption.index('&') + 1].upper() == mnemonic
            assert '&' not in buttons[action].name
        assert not buttons['paste'].enabled
        controls['title'].ChangeValue('Нова {назва}&')
        controls['gain_db'].ChangeValue('-6')
        buttons['edit'].click()
    result = show_clip_editor(owner(language), plan, selected_id='clip-one',
                              on_ready=ready)
    assert result['action'] == 'edit' and result['clip_id'] == 'clip-one'
    assert result['scene_id'] == 'scene-a'
    assert result['values']['title'] == 'Нова {назва}&'
    assert result['values']['gain_db'] == -6
    assert result['values']['track'] == 'sfx'
    assert plan.scenes[0].clips[0].title == 'Мікрофон {A}&'
    assert seen[0].destroyed


@pytest.mark.parametrize('book_format', ['epub', 'daisy-2.02'])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_publication_duplicate_confirm_cannot_replace_settled_metadata(book_format, language):
    seen = []
    def ready(dialog, fields, status):
        assert dialog.IsModal()
        seen.append(dialog)
        fields['language'].ChangeValue('uk')
        fields['creator'].ChangeValue('First author')
        if book_format == 'daisy-2.02':
            fields['publisher'].ChangeValue('First publisher')
        dialog.click(wx.ID_OK)
        assert not dialog.IsModal()
        fields['creator'].ChangeValue('Late author')
        if book_format == 'daisy-2.02':
            fields['publisher'].ChangeValue('Late publisher')
        dialog.click(wx.ID_OK)
    result = show_publication_options(owner(language), book_format, on_ready=ready)
    expected = {'language': 'uk', 'creator': 'First author'}
    if book_format == 'daisy-2.02':
        expected['publisher'] = 'First publisher'
    assert result == expected and seen[0].destroyed and not seen[0].IsModal()


@pytest.mark.parametrize('book_format', ['epub', 'daisy-2.02'])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_publication_deferred_confirm_after_cancel_is_inert(book_format, language):
    seen = []
    def ready(dialog, fields, status):
        seen.append(dialog)
        fields['language'].ChangeValue('uk')
        fields['creator'].ChangeValue('Unapproved')
        if book_format == 'daisy-2.02':
            fields['publisher'].ChangeValue('Unapproved publisher')
        dialog.EndModal(wx.ID_CANCEL)
        wx.CallAfter(dialog.click, wx.ID_OK)
    assert show_publication_options(owner(language), book_format, on_ready=ready) is None
    assert seen[0].result == wx.ID_CANCEL and seen[0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('book_format', ['epub', 'daisy-2.02'])
def test_publication_delayed_ready_after_destroy_is_inert(monkeypatch, language, book_format):
    captured, seen = [], []
    def cancel_before_dispatch(dialog):
        captured.append(dialog)
        return wx.ID_CANCEL
    monkeypatch.setattr(Widget, 'ShowModal', cancel_before_dispatch)
    assert show_publication_options(owner(language), book_format,
                                    on_ready=lambda *args: seen.append(args)) is None
    assert captured[0].destroyed and not captured[0].IsModal()
    assert len(wx.pending) == 1
    callback, args = wx.pending.pop()
    callback(*args)
    assert not seen and captured[0].result is None


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('first', ['add', 'edit', 'remove'])
def test_marker_single_settlement_duplicate_command(language, first):
    plan = marker_plan()
    seen = []
    def ready(dialog, fields, buttons, status):
        seen.append(dialog)
        fields['label'].ChangeValue('First {marker}&')
        fields['position'].ChangeValue('1')
        buttons[first].click()
        assert not dialog.IsModal()
        fields['label'].ChangeValue('Late marker')
        fields['position'].ChangeValue('2')
        buttons['edit' if first == 'remove' else 'remove'].click()
    actual = show_marker_editor(owner(language), plan, selected_id='marker-a', on_ready=ready)
    expected = {'action': first}
    expected.update({'scene_id': 'scene-a'} if first == 'add' else {'marker_id': 'marker-a'})
    if first != 'remove':
        expected.update(label='First {marker}&', position=1.0)
    assert actual == expected and seen[0].destroyed
    assert plan.markers[0].label == 'Мітка {A}&'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action', ['add', 'edit', 'remove'])
def test_marker_single_settlement_deferred_command_after_cancel(language, action):
    seen = []
    def ready(dialog, fields, buttons, status):
        seen.append(dialog)
        fields['label'].ChangeValue('Unapproved')
        fields['position'].ChangeValue('1')
        dialog.EndModal(wx.ID_CANCEL)
        wx.CallAfter(buttons[action].click)
    assert show_marker_editor(owner(language), marker_plan(),
                              selected_id='marker-a', on_ready=ready) is None
    assert seen[0].result == wx.ID_CANCEL and seen[0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_marker_single_settlement_delayed_ready_after_destroy(monkeypatch, language):
    captured, seen = [], []
    def cancel_before_dispatch(dialog):
        captured.append(dialog)
        return wx.ID_CANCEL
    monkeypatch.setattr(Widget, 'ShowModal', cancel_before_dispatch)
    assert show_marker_editor(owner(language), marker_plan(),
                              on_ready=lambda *args: seen.append(args)) is None
    assert captured[0].destroyed and not captured[0].IsModal()
    assert len(wx.pending) == 1
    callback, args = wx.pending.pop()
    callback(*args)
    assert not seen


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('raise_error', [False, True])
def test_marker_single_settlement_cancel_during_current_check(language, raise_error):
    captured = []
    armed = False
    def current():
        if armed and captured[0].IsModal():
            captured[0].EndModal(wx.ID_CANCEL)
            if raise_error:
                raise InterruptedError('Cancelled')
    def ready(dialog, fields, buttons, status):
        nonlocal armed
        captured.append(dialog)
        fields['label'].ChangeValue('Unapproved')
        fields['position'].ChangeValue('1')
        before = status.value
        armed = True
        buttons['edit'].click()
        assert status.value == before and not status.focused
    assert show_marker_editor(owner(language), marker_plan(), selected_id='marker-a',
                              current=current, on_ready=ready) is None
    assert captured[0].result == wx.ID_CANCEL and captured[0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('choice', ['scene', 'marker'])
def test_marker_single_settlement_late_selection_is_inert(language, choice):
    def ready(dialog, fields, buttons, status):
        fields['label'].ChangeValue('Do not replace')
        fields['position'].ChangeValue('3')
        fields[choice].SetSelection(-1)
        dialog.EndModal(wx.ID_CANCEL)
        wx.CallAfter(fields[choice].handlers[wx.EVT_CHOICE, None], object())
        wx.CallAfter(lambda: (
            fields['label'].value == 'Do not replace' and fields['position'].value == '3'
        ) or pytest.fail('A late selection mutated a closed form'))
    assert show_marker_editor(owner(language), marker_plan(),
                              selected_id='marker-a', on_ready=ready) is None


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_marker_single_settlement_invalid_then_valid(language):
    def ready(dialog, fields, buttons, status):
        fields['position'].ChangeValue('bad')
        buttons['edit'].click()
        assert dialog.IsModal() and status.focused
        fields['label'].ChangeValue('Corrected')
        fields['position'].ChangeValue('2')
        buttons['edit'].click()
    assert show_marker_editor(owner(language), marker_plan(), selected_id='marker-a',
                              on_ready=ready) == {
        'action': 'edit', 'marker_id': 'marker-a', 'label': 'Corrected', 'position': 2.0}



@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('book_format', ['epub', 'daisy-2.02'])
@pytest.mark.parametrize('stage', ['SetName', 'CreateStdDialogButtonSizer', 'SetSizer', 'Bind', 'SetFocus'])
def test_publication_setup_failure_destroys_owned_dialog(monkeypatch, language, book_format, stage):
    parent = owner(language)
    failure = RuntimeError('synthetic setup failure')
    original = getattr(Widget, stage)
    destroyed = []
    original_destroy = Widget.Destroy

    def fail(widget, *args, **kwargs):
        raise failure

    def record_destroy(widget):
        destroyed.append(widget)
        return original_destroy(widget)

    monkeypatch.setattr(Widget, stage, fail)
    monkeypatch.setattr(Widget, 'Destroy', record_destroy)
    ready = []
    with pytest.raises(RuntimeError) as caught:
        show_publication_options(parent, book_format, on_ready=lambda *args: ready.append(args))
    assert caught.value is failure
    assert len(parent.children) == 1
    dialog = parent.children[0]
    assert destroyed == [dialog] and dialog.destroyed and not dialog.IsModal()
    assert not ready and not wx.pending
    # The next invocation can construct and close normally after the fault is removed.
    monkeypatch.setattr(Widget, stage, original)
    assert show_publication_options(parent, book_format) is None
    assert destroyed == [dialog, parent.children[1]]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('book_format', ['epub', 'daisy-2.02'])
@pytest.mark.parametrize('invalid', [False, True])
def test_publication_cancel_during_validation_does_not_touch_closed_dialog(monkeypatch, language, book_format, invalid):
    from carr_library.audio import publishing

    dialog_ref = []
    original = publishing._text

    def cancel_during_text(value, *args, **kwargs):
        if dialog_ref[0].IsModal():
            dialog_ref[0].EndModal(wx.ID_CANCEL)
        if invalid:
            raise ValueError('Creator cannot be represented faithfully in XML.')
        return original(value, *args, **kwargs)

    monkeypatch.setattr(publishing, '_text', cancel_during_text)

    def ready(dialog, fields, status):
        dialog_ref.append(dialog)
        fields['language'].ChangeValue('uk')
        fields['creator'].ChangeValue('Author')
        if book_format == 'daisy-2.02':
            fields['publisher'].ChangeValue('Publisher')
        before = status.value
        dialog.click(wx.ID_OK)
        assert dialog.result == wx.ID_CANCEL
        assert status.value == before and not status.focused

    assert show_publication_options(owner(language), book_format, on_ready=ready) is None
    assert dialog_ref[0].destroyed and not dialog_ref[0].IsModal()



@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('book_format', ['epub', 'daisy-2.02'])
@pytest.mark.parametrize('invalid', [False, True])
def test_publication_hidden_msw_dialog_cannot_settle_again(monkeypatch, language, book_format, invalid):
    from carr_library.audio import publishing

    # MSW hides synchronously in EndModal; IsModal stays true until ShowModal returns.
    def end_modal(widget, value):
        assert widget.IsShown(), 'Hidden native dialog received a second EndModal'
        widget.result = value
        widget.hidden = True

    monkeypatch.setattr(Widget, 'EndModal', end_modal)
    monkeypatch.setattr(Widget, 'IsShown', lambda widget: widget.modal and not getattr(widget, 'hidden', False))
    original = publishing._text
    dialogs = []

    def cancel_during_text(value, *args, **kwargs):
        dialog = dialogs[0]
        if dialog.IsShown():
            dialog.EndModal(wx.ID_CANCEL)
        assert dialog.IsModal() and not dialog.IsShown()
        if invalid:
            raise ValueError('Creator cannot be represented faithfully in XML.')
        return original(value, *args, **kwargs)

    monkeypatch.setattr(publishing, '_text', cancel_during_text)

    def ready(dialog, fields, status):
        dialogs.append(dialog)
        fields['language'].ChangeValue('uk')
        fields['creator'].ChangeValue('Author')
        if book_format == 'daisy-2.02':
            fields['publisher'].ChangeValue('Publisher')
        before = status.value
        dialog.click(wx.ID_OK)
        assert dialog.result == wx.ID_CANCEL and not dialog.IsShown()
        assert status.value == before and not status.focused
        # Any already queued OK event must remain inert while the modal loop unwinds.
        dialog.click(wx.ID_OK)
        assert dialog.result == wx.ID_CANCEL and status.value == before

    assert show_publication_options(owner(language), book_format, on_ready=ready) is None
    assert dialogs[0].destroyed and not dialogs[0].IsModal()



@pytest.fixture
def msw_hidden_modal(monkeypatch):
    """Model the observed MSW interval between hiding and modal-loop exit."""
    def end_modal(widget, value):
        assert widget.IsShown(), 'Hidden modal received another EndModal'
        widget.result = value
        widget.hidden = True
    monkeypatch.setattr(Widget, 'EndModal', end_modal)
    monkeypatch.setattr(Widget, 'IsShown', lambda widget:
                        widget.modal and not getattr(widget, 'hidden', False))


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action', ['add', 'edit', 'remove'])
def test_marker_hidden_msw_deferred_action(msw_hidden_modal, language, action):
    dialogs = []
    def ready(dialog, fields, buttons, status):
        dialogs.append(dialog)
        fields['label'].ChangeValue('Unapproved')
        fields['position'].ChangeValue('1')
        dialog.EndModal(wx.ID_CANCEL)
        assert dialog.IsModal() and not dialog.IsShown()
        buttons[action].click()
        assert dialog.result == wx.ID_CANCEL and not status.focused
    assert show_marker_editor(owner(language), marker_plan(), selected_id='marker-a',
                              on_ready=ready) is None
    assert dialogs[0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('invalid', [False, True])
def test_marker_hidden_msw_during_current_check(msw_hidden_modal, language, invalid):
    dialogs = []
    armed = False
    def current():
        if armed and dialogs[0].IsShown():
            dialogs[0].EndModal(wx.ID_CANCEL)
            if invalid:
                raise InterruptedError('Cancelled')
    def ready(dialog, fields, buttons, status):
        nonlocal armed
        dialogs.append(dialog)
        armed = True
        before = status.value
        buttons['edit'].click()
        assert dialog.result == wx.ID_CANCEL and status.value == before
        assert not status.focused
    assert show_marker_editor(owner(language), marker_plan(), selected_id='marker-a',
                              current=current, on_ready=ready) is None


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('kind,choice', [('marker', 'scene'), ('marker', 'marker'),
                                         ('clip', 'scene'), ('clip', 'clip')])
def test_hidden_msw_selection_cannot_mutate_editor(msw_hidden_modal, language, kind, choice):
    key = 'label' if kind == 'marker' else 'title'
    def ready(dialog, fields, buttons, status):
        fields[key].ChangeValue('Unchanged')
        fields[choice].SetSelection(-1)
        dialog.EndModal(wx.ID_CANCEL)
        fields[choice].handlers[wx.EVT_CHOICE, None](object())
        assert fields[key].value == 'Unchanged'
    if kind == 'marker':
        result = show_marker_editor(owner(language), marker_plan(), selected_id='marker-a', on_ready=ready)
    else:
        result = show_clip_editor(owner(language), clip_plan(), selected_id='clip-one', on_ready=ready)
    assert result is None


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('first', ['edit', 'remove'])
def test_clip_hidden_msw_settles_once(msw_hidden_modal, language, first):
    dialogs = []
    def ready(dialog, fields, buttons, status):
        dialogs.append(dialog)
        buttons[first].click()
        assert dialog.result == wx.ID_OK and not dialog.IsShown()
        buttons['remove' if first == 'edit' else 'edit'].click()
        assert not status.focused
    result = show_clip_editor(owner(language), clip_plan(), selected_id='clip-one', on_ready=ready)
    assert result['action'] == first and result['clip_id'] == 'clip-one'
    assert dialogs[0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_clip_hidden_msw_cancel_rejects_late_action(msw_hidden_modal, language):
    def ready(dialog, fields, buttons, status):
        dialog.EndModal(wx.ID_CANCEL)
        buttons['remove'].click()
        assert dialog.result == wx.ID_CANCEL
    assert show_clip_editor(owner(language), clip_plan(), selected_id='clip-one', on_ready=ready) is None


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['SetName', 'SetSizer', 'Bind', 'SetFocus'])
def test_clip_failed_setup_destroys_owned_window(monkeypatch, language, stage):
    parent = owner(language)
    error = RuntimeError('synthetic setup error')
    original = getattr(Widget, stage)
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(Widget, stage, fail)
    with pytest.raises(RuntimeError) as caught:
        show_clip_editor(parent, clip_plan())
    assert caught.value is error
    assert parent.children[0].destroyed
    monkeypatch.setattr(Widget, stage, original)
    assert show_clip_editor(parent, clip_plan()) is None
    assert parent.children[-1].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_clip_delayed_ready_after_destroy(monkeypatch, language):
    seen = []
    monkeypatch.setattr(Widget, 'ShowModal', lambda dialog: wx.ID_CANCEL)
    assert show_clip_editor(owner(language), clip_plan(), on_ready=lambda *args: seen.append(args)) is None
    callback, args = wx.pending.pop()
    callback(*args)
    assert not seen


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_clip_nested_picker_does_not_allow_reentrant_action(monkeypatch, language):
    dialogs, actions, pickers = [], [], []
    class Picker:
        def __init__(self, *args, **kwargs):
            self.destroyed = False
            pickers.append(self)
        def ShowModal(self):
            actions[0]['remove'].click()
            return wx.ID_OK
        def GetPath(self): return 'fixture.wav'
        def Destroy(self): self.destroyed = True
    monkeypatch.setattr(wx, 'FileDialog', Picker, raising=False)
    monkeypatch.setattr(wx, 'FD_OPEN', 1, raising=False)
    monkeypatch.setattr(wx, 'FD_FILE_MUST_EXIST', 2, raising=False)
    def ready(dialog, fields, buttons, status):
        dialogs.append(dialog)
        actions.append(buttons)
        buttons['add'].click()
    result = show_clip_editor(owner(language), clip_plan(), selected_id='clip-one', on_ready=ready)
    assert result['action'] == 'add' and result['source'] == 'fixture.wav'
    assert pickers[0].destroyed and dialogs[0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_clip_nested_picker_after_parent_cancel(monkeypatch, msw_hidden_modal, language):
    dialogs, pickers = [], []
    class Picker:
        def __init__(self, *args, **kwargs):
            self.destroyed = False
            pickers.append(self)
        def ShowModal(self):
            dialogs[0].EndModal(wx.ID_CANCEL)
            return wx.ID_OK
        def GetPath(self): pytest.fail('A cancelled parent cannot read picker selection')
        def Destroy(self): self.destroyed = True
    monkeypatch.setattr(wx, 'FileDialog', Picker, raising=False)
    monkeypatch.setattr(wx, 'FD_OPEN', 1, raising=False)
    monkeypatch.setattr(wx, 'FD_FILE_MUST_EXIST', 2, raising=False)
    def ready(dialog, fields, buttons, status):
        dialogs.append(dialog)
        buttons['add'].click()
    assert show_clip_editor(owner(language), clip_plan(), selected_id='clip-one', on_ready=ready) is None
    assert pickers[0].destroyed and dialogs[0].destroyed
