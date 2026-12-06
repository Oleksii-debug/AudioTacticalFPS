"""Real reader/model/handler contracts through text-only wx control doubles.

These tests do not claim native Windows or NVDA validation. The UTF-16/CRLF
double makes a common Windows caret-offset bug observable without a GUI.
"""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from carr_library.ui.ebook_model import EbookSession, NOTICE, native_position
from carr_library.ui.ebook_dialog import show_ebook
from carr_library.ui.ebook_actions import EbookActions, install_ebook_actions


def book_data():
    texts = ('First chapter.\n😀 Alpha and alpha.\nEnd.', 'Second chapter.\nNotes without printed pages.')
    chapters = [dict(ordinal=i, title=f'Title {i}', member=f'book/{i}.xhtml', linear=i == 1,
                     characters=len(text), warnings=['A table was flattened.'] if i == 2 else [],
                     image_descriptions=['An author-supplied description of a chart.'] if i == 2 else [])
                for i, text in enumerate(texts, 1)]
    return dict(title='Research EPUB', revision='revision-a', chapters=chapters,
                toc=[dict(title='Part one', ordinal=None, offset=None, depth=0, heading_only=True),
                     dict(title='An exact destination', ordinal=1, offset=texts[0].index('Alpha'), depth=1),
                     dict(title='Notes', ordinal=2, offset=0, depth=0)],
                warnings=['Images may contain text that was not extracted.'],
                metadata_hints={'creators': ['Package creator']}), texts


def callbacks(data=None, texts=None):
    if data is None:
        data, texts = book_data()
    loads = []

    def chapter(ordinal):
        loads.append(ordinal)
        return dict(data['chapters'][ordinal - 1], revision=data['revision'], raw_text=texts[ordinal - 1])

    return lambda: deepcopy(data), chapter, loads


class Control:
    def __init__(self, owner, *, value='', label='', choices=(), **kwargs):
        self.owner = owner
        self.value = value
        self.label = label
        self.name = ''
        self.items = list(choices)
        self.selection = -1
        self.enabled = True
        self.handlers = {}
        self.focused = False
        self.destroyed = False
        self.position = 0
        owner.controls.append(self)

    def SetName(self, name): self.name = name
    def GetLabel(self): return self.label
    def SetMinSize(self, size): pass
    def Bind(self, event, callback, *args): self.handlers[event] = callback
    def ChangeValue(self, value): self.value = value
    def GetValue(self): return self.value
    def SetItems(self, items): self.items = list(items)
    def SetSelection(self, value, end=None): self.selection = value if end is None else (value, end)
    def GetSelection(self): return self.selection
    def Clear(self): self.items = []; self.selection = -1
    def Enable(self, value=True): self.enabled = value
    def SetFocus(self):
        for control in self.owner.controls:
            control.focused = False
        self.focused = True
    def SetInsertionPoint(self, value): self.position = value
    def SelectAll(self): self.selection = (0, len(self.value))
    def ShowPosition(self, value): self.position = value
    def SetSizer(self, sizer): pass
    def SetEscapeId(self, value): self.escape = value
    def ShowModal(self): self.owner.interaction(self.owner)
    def Destroy(self): self.destroyed = True

    def XYToPosition(self, column, row):
        # Logical lines; Windows native columns count UTF-16 code units.
        lines = self.value.split('\n')
        if not 0 <= row < len(lines):
            return -1
        count = lambda text: len(text.encode('utf-16-le')) // 2
        if not 0 <= column <= count(lines[row]):
            return -1
        return sum(count(line) + 2 for line in lines[:row]) + column

    def GetRange(self, start, end):
        native = self.value.replace('\n', '\r\n').encode('utf-16-le')
        return native[start * 2:end * 2].decode('utf-16-le').replace('\r\n', '\n')


class WxDouble(SimpleNamespace):
    def __init__(self, interaction):
        super().__init__()
        self.controls = []
        self.interaction = interaction
        for name, value in enumerate(('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
                                     'TE_READONLY', 'TE_MULTILINE', 'TE_DONTWRAP', 'TE_PROCESS_ENTER',
                                     'LEFT', 'RIGHT', 'TOP', 'BOTTOM', 'ALL', 'EXPAND', 'ALIGN_RIGHT')):
            setattr(self, value, 1 << name)
        for name in ('EVT_CHOICE', 'EVT_BUTTON', 'EVT_TEXT_ENTER', 'EVT_CHAR_HOOK', 'EVT_MENU', 'EVT_CLOSE'):
            setattr(self, name, object())
        self.ID_CANCEL = 5101
        self.ID_ANY = -1
        self.NOT_FOUND = -1
        self.WXK_F3 = 342
        self.Dialog = lambda *args, **kwargs: Control(self, **kwargs)
        self.StaticText = lambda *args, **kwargs: Control(self, **kwargs)
        self.TextCtrl = lambda *args, **kwargs: Control(self, **kwargs)
        self.Choice = lambda *args, **kwargs: Control(self, **kwargs)
        self.Button = lambda owner, *args, **kwargs: Control(
            self, label=args[1] if len(args) > 1 else kwargs.pop('label', ''), **kwargs)
        self.BoxSizer = lambda *args, **kwargs: SimpleNamespace(Add=lambda *a, **kw: None)

    def named(self, name):
        return next(control for control in self.controls if control.name == name)

    def button(self, label):
        return next(control for control in self.controls if control.label == label)

    def click(self, label):
        self.button(label).handlers[self.EVT_BUTTON](None)


def run_dialog(monkeypatch, interaction, *, current=lambda: True, initial_ordinal=1,
               custom_contents=None, custom_chapter=None, parent=None, **options):
    contents, chapter, loads = callbacks()
    wx = WxDouble(interaction)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    show_ebook(parent, custom_contents or contents, custom_chapter or chapter,
               still_current=current, initial_ordinal=initial_ordinal, **options)
    assert wx.controls[0].destroyed
    return loads, wx


def test_session_binds_chapter_descriptors_and_reports_unverified_metadata():
    contents, chapter, loads = callbacks()
    session = EbookSession(contents, chapter).open()
    session.visit(2)
    assert session.raw_text.startswith('Second chapter.')
    assert 'Chapter 2 (unpaginated)' in session.chapter_status()
    assert 'supplementary reading' in session.chapter_status()
    assert 'A table was flattened.' in session.chapter_status()
    assert 'author-supplied and unverified' in session.chapter_status()
    assert 'description of a chart' in session.chapter_status()
    assert 'description of a chart' not in session.raw_text
    assert '1 author-supplied image alternative descriptions' in session.report()
    assert NOTICE in session.report()
    assert 'not verified citation metadata' in session.report()
    assert 'Package creator' in session.report()
    assert session.entry(0).heading_only
    assert loads == [2]


def test_canonical_extraction_warnings_are_readable_and_keep_unknown_explanations():
    data, texts = book_data()
    data['warnings'] = ['embedded_contents_ambiguous_spine', 'source_quotations_unverified',
                        'An additional source-specific warning.']
    data['chapters'][0]['warnings'] = ['images_omitted_from_text', 'images_without_text_alternatives']
    contents, chapter, _ = callbacks(data, texts)
    session = EbookSession(contents, chapter).open()
    session.visit(1)
    report = session.report()
    information = session.chapter_status()
    assert 'resource repeated in the reading order' in report
    assert 'Use the chapter selector.' in report
    assert 'Quotations from this extraction have not been independently verified.' in report
    assert 'An additional source-specific warning.' in report
    assert 'Images were omitted from the text.' in information
    assert 'Some images have no text alternative' in information
    assert 'embedded_contents_ambiguous_spine' not in report
    assert 'images_omitted_from_text' not in information


@pytest.mark.parametrize('which,value', [('ordinal', True), ('characters', -1), ('linear', 1)])
def test_invalid_chapter_descriptors_are_rejected(which, value):
    data, texts = book_data()
    data['chapters'][0][which] = value
    contents, chapter, _ = callbacks(data, texts)
    with pytest.raises(ValueError, match='descriptor'):
        EbookSession(contents, chapter).open()


@pytest.mark.parametrize('index', [-1, 2, True])
def test_bad_contents_selection_cannot_wrap_to_last_entry(index):
    data, texts = book_data()
    data['toc'] = data['toc'][:2]
    contents, chapter, _ = callbacks(data, texts)
    session = EbookSession(contents, chapter).open()
    with pytest.raises(ValueError, match='contents list'):
        session.entry(index)


def test_guard_runs_before_and_after_loading_and_revision_mismatch_is_rejected():
    contents, chapter, loads = callbacks()
    state = {'current': True}
    session = EbookSession(contents, chapter, lambda: state['current']).open()
    state['current'] = False
    with pytest.raises(ValueError, match='changed'):
        session.visit(1)
    assert loads == []
    state['current'] = True

    def changed(ordinal):
        result = chapter(ordinal)
        state['current'] = False
        return result

    session.load_chapter = changed
    with pytest.raises(ValueError, match='changed'):
        session.visit(1)
    assert session.raw_text is None
    state['current'] = True
    session.load_chapter = lambda ordinal: dict(chapter(ordinal), revision='another-revision')
    with pytest.raises(ValueError, match='revision changed'):
        session.visit(1)


def test_search_is_literal_case_insensitive_and_uses_original_unicode_positions():
    data, texts = book_data()
    raw = '😀 Straße\nΑλφα Alpha alpha.*'
    data['chapters'][0]['characters'] = len(raw)
    contents, chapter, _ = callbacks(data, (raw, texts[1]))
    session = EbookSession(contents, chapter).open()
    session.visit(1)
    first = session.find('ALPHA')
    second = session.find('ALPHA', next_match=True)
    wrapped = session.find('ALPHA', next_match=True)
    assert raw[first.start:first.end] == 'Alpha'
    assert raw[second.start:second.end] == 'alpha'
    assert first.start == wrapped.start and wrapped.wrapped
    literal = session.find('.*')
    assert raw[literal.start:literal.end] == '.*'
    assert session.find('missing') is None
    with pytest.raises(ValueError, match='Enter text'):
        session.find('')


@pytest.mark.parametrize('raw', ['abc\ndef', '😀a\n😀target\n', 'a😀target'])
def test_native_positions_prove_exact_prefix_with_crlf_and_non_bmp(raw):
    wx = WxDouble(lambda wx: None)
    control = Control(wx, value=raw)
    for offset in range(len(raw) + 1):
        native = native_position(control, raw, offset)
        assert control.GetRange(0, native) == raw[:offset]


def test_native_positions_do_not_select_from_changed_text():
    wx = WxDouble(lambda wx: None)
    control = Control(wx, value='changed')
    with pytest.raises(ValueError, match='changed the extracted text'):
        native_position(control, 'original', 1)


def test_dialog_real_handlers_navigate_find_wrap_and_preserve_group_headings(monkeypatch):
    _, original = book_data()

    def interaction(wx):
        reader = wx.named(NOTICE)
        status = wx.named('Chapter and navigation status')
        contents = wx.named('Book contents (levels and chapter destinations)')
        assert reader.GetValue() == original[0]
        assert status.focused
        assert not wx.button('&Previous chapter').enabled
        assert wx.button('&Next chapter').enabled
        contents.SetSelection(0)
        contents.handlers[wx.EVT_CHOICE](None)
        assert reader.GetValue() == original[0]
        assert 'no destination' in status.GetValue()
        contents.SetSelection(1)
        contents.handlers[wx.EVT_CHOICE](None)
        expected = original[0].index('Alpha')
        assert reader.GetRange(0, reader.selection[0]) == original[0][:expected]
        query = wx.named('Find in this chapter (literal text, ignores case)')
        query.ChangeValue('alpha')
        wx.click('Find from &start')
        assert reader.focused
        assert reader.GetRange(*reader.selection) == 'Alpha'
        wx.click('Find ne&xt (F3)')
        assert reader.GetRange(*reader.selection) == 'alpha'
        wx.click('Find ne&xt (F3)')
        assert 'wrapped' in status.GetValue()
        wx.click('&Next chapter')
        assert reader.GetValue() == original[1]
        assert 'A table was flattened.' in status.GetValue()
        assert not wx.button('&Next chapter').enabled
        wx.click('&Previous chapter')
        assert reader.GetValue() == original[0]

    loads, _ = run_dialog(monkeypatch, interaction)
    assert loads == [1, 1, 2, 1]


def test_dialog_invalid_choice_clears_old_text_and_focuses_readable_error(monkeypatch):
    def interaction(wx):
        selector = wx.named('Chapter (unpaginated)')
        selector.SetSelection(-1)
        selector.handlers[wx.EVT_CHOICE](None)
        assert wx.named(NOTICE).GetValue() == ''
        assert wx.named('EPUB extraction report').GetValue() == ''
        assert not selector.enabled
        assert not wx.button('&Next chapter').enabled
        assert wx.named('Chapter and navigation status').focused
        assert 'Choose a chapter' in wx.named('Chapter and navigation status').GetValue()

    loads, _ = run_dialog(monkeypatch, interaction)
    assert loads == [1]


def test_unavailable_native_position_keeps_chapter_and_explains_fallback(monkeypatch):
    def interaction(wx):
        reader = wx.named(NOTICE)
        reader.XYToPosition = lambda column, row: -1
        contents = wx.named('Book contents (levels and chapter destinations)')
        contents.SetSelection(1)
        contents.handlers[wx.EVT_CHOICE](None)
        message = wx.named('Chapter and navigation status').GetValue()
        assert 'positioning unavailable' in message
        assert 'complete chapter is available from its beginning' in message
        assert 'Tab to read at this destination' not in message
        assert reader.GetValue().startswith('First chapter.')

    run_dialog(monkeypatch, interaction)


def test_truncated_native_chapter_clears_text_and_cannot_claim_complete_fallback(monkeypatch):
    native_write = Control.ChangeValue

    def truncate_reader(control, value):
        native_write(control, value[:12] if control.name == NOTICE and value else value)

    monkeypatch.setattr(Control, 'ChangeValue', truncate_reader)

    def interaction(wx):
        assert wx.named(NOTICE).GetValue() == ''
        assert wx.named('EPUB extraction report').GetValue() == ''
        status = wx.named('Chapter and navigation status')
        assert status.focused
        assert 'could not display the complete extracted chapter' in status.GetValue()
        assert 'complete chapter is available from its beginning' not in status.GetValue()
        for label in ('Chapter (unpaginated)', 'Book contents (levels and chapter destinations)',
                      'Find in this chapter (literal text, ignores case)'):
            assert not wx.named(label).enabled
        assert not wx.button('&Previous chapter').enabled
        assert not wx.button('&Next chapter').enabled

    loads, _ = run_dialog(monkeypatch, interaction)
    assert loads == [1]


def test_dialog_changed_scope_on_find_clears_source_without_new_load(monkeypatch):
    state = {'current': True}

    def interaction(wx):
        state['current'] = False
        wx.named('Find in this chapter (literal text, ignores case)').ChangeValue('alpha')
        wx.click('Find ne&xt (F3)')
        assert wx.named(NOTICE).GetValue() == ''
        assert 'changed' in wx.named('Chapter and navigation status').GetValue()
        assert wx.named('Chapter and navigation status').focused

    loads, _ = run_dialog(monkeypatch, interaction, current=lambda: state['current'])
    assert loads == [1]


def test_dialog_keyboard_find_and_empty_query_keep_text_readable(monkeypatch):
    def interaction(wx):
        query = wx.named('Find in this chapter (literal text, ignores case)')
        key = SimpleNamespace(GetKeyCode=lambda: ord('F'), ControlDown=lambda: True,
                              ShiftDown=lambda: False, Skip=Mock())
        wx.controls[0].handlers[wx.EVT_CHAR_HOOK](key)
        assert query.focused
        query.handlers[wx.EVT_TEXT_ENTER](None)
        assert query.focused and 'Enter text' in wx.named('Chapter and navigation status').GetValue()
        query.ChangeValue('alpha')
        key.GetKeyCode = lambda: wx.WXK_F3
        wx.controls[0].handlers[wx.EVT_CHAR_HOOK](key)
        reader = wx.named(NOTICE)
        assert reader.GetRange(*reader.selection) == 'Alpha'
        assert reader.focused

    run_dialog(monkeypatch, interaction)


def test_dialog_initial_chapter_and_callback_failure(monkeypatch):
    def interaction(wx):
        assert wx.named(NOTICE).GetValue().startswith('Second chapter')
        assert wx.named('Chapter (unpaginated)').GetSelection() == 1

    loads, _ = run_dialog(monkeypatch, interaction, initial_ordinal=2)
    assert loads == [2]

    def failed(ordinal):
        raise InterruptedError('Reading was cancelled.')

    def unavailable(wx):
        assert not wx.named(NOTICE).GetValue()
        assert 'cancelled' in wx.named('Chapter and navigation status').GetValue()
        assert wx.named('Chapter and navigation status').focused

    run_dialog(monkeypatch, unavailable, custom_chapter=failed)


def frame_double():
    row = SimpleNamespace(edition_id='edition-a', title='Book')
    panel = SimpleNamespace(workspace='workspace-a', ready=True, rows={'edition-a': row}, books=Mock())
    panel._selection = Mock(return_value=(None, None, 'edition-a'))
    notebook = SimpleNamespace(GetPage=lambda index: panel, GetSelection=lambda: 1)
    frame = SimpleNamespace(library=object(), active=('workspace-a', 'topic-a'), book=notebook,
                            working=False, busy=False, _closing=False, report=Mock(), status=Mock(),
                            cancel_event=SimpleNamespace(is_set=lambda: False), run_job=Mock())
    return frame, panel


@pytest.fixture
def authorized_scope(monkeypatch):
    # Synthetic frame/service tests exercise selection binding. Separate tests
    # below use the real LibraryApp and canonical scope authorization helper.
    monkeypatch.setattr('carr_library.ui.ebook_actions._authorized_scope', lambda *_: True)


def test_action_captures_scope_for_async_service_and_restores_catalog_focus(monkeypatch, authorized_scope):
    frame, panel = frame_double()
    original_library = frame.library
    data, texts = book_data()
    opened, read = Mock(return_value=data), Mock(return_value=dict(data['chapters'][0], raw_text=texts[0]))
    monkeypatch.setattr('carr_library.ui.ebook_actions.open_ebook', opened)
    monkeypatch.setattr('carr_library.ui.ebook_actions.read_chapter', read)

    def reader(parent, load_contents, load_chapter, *, still_current):
        assert still_current()
        assert load_contents() is data
        load_chapter(1)

    actions = EbookActions(frame, reader=reader)
    actions.open()
    _, load, ready = frame.run_job.call_args.args
    ready(load())
    assert opened.call_args.args == (original_library, 'workspace-a', 'edition-a')
    assert opened.call_args.kwargs['authorized_topic'] == 'topic-a'
    assert read.call_args.args == (original_library, 'workspace-a', 'edition-a', 'revision-a', 1)
    assert read.call_args.kwargs['authorized_topic'] == 'topic-a'
    panel.books.SetFocus.assert_called_once()


@pytest.mark.parametrize('changed', ['topic', 'library', 'edition', 'panel'])
def test_action_does_not_open_delayed_result_after_selection_changed(monkeypatch, changed, authorized_scope):
    frame, panel = frame_double()
    data, _ = book_data()
    opened, reader = Mock(return_value=data), Mock()
    monkeypatch.setattr('carr_library.ui.ebook_actions.open_ebook', opened)
    actions = EbookActions(frame, reader=reader)
    original_library = frame.library
    actions.open()
    _, load, ready = frame.run_job.call_args.args
    if changed == 'topic':
        frame.active = ('workspace-a', 'other-topic')
    elif changed == 'library':
        frame.library = object()
    elif changed == 'edition':
        panel._selection.return_value = (None, None, 'other-edition')
    else:
        frame.book = SimpleNamespace(GetPage=lambda index: object())
    contents = load()
    assert opened.call_args.args[0] is original_library
    with pytest.raises(ValueError, match='changed'):
        ready(contents)
    reader.assert_not_called()
    panel.books.SetFocus.assert_not_called()


def test_action_does_not_read_new_scope_or_focus_old_controls_after_modal_switch(monkeypatch, authorized_scope):
    frame, panel = frame_double()
    data, _ = book_data()
    monkeypatch.setattr('carr_library.ui.ebook_actions.open_ebook', Mock(return_value=data))
    read = Mock()
    monkeypatch.setattr('carr_library.ui.ebook_actions.read_chapter', read)

    def reader(parent, load_contents, load_chapter, *, still_current):
        frame.active = ('workspace-b', None)
        assert not still_current()
        with pytest.raises(ValueError, match='changed'):
            load_chapter(1)

    EbookActions(frame, reader=reader).open()
    _, load, ready = frame.run_job.call_args.args
    ready(load())
    read.assert_not_called()
    panel.books.SetFocus.assert_not_called()


def test_action_no_selection_gives_actionable_error_without_background_job():
    frame, panel = frame_double()
    panel._selection.return_value = (None, None, None)
    EbookActions(frame, reader=Mock()).open()
    frame.run_job.assert_not_called()
    assert 'Select an imported EPUB' in frame.report.call_args.args[0]


@pytest.mark.parametrize('archived', ['workspace', 'topic'])
def test_action_reauthorizes_scope_after_worker_finished(monkeypatch, tmp_path, archived):
    from carr_library.application import LibraryApp

    library = LibraryApp(tmp_path / 'library')
    workspace = library.create_workspace('Scope authorization test')
    topic = library.create_topic(workspace, 'Topic')
    frame, panel = frame_double()
    frame.library = library
    frame.active = workspace, topic
    panel.workspace = workspace
    data, _ = book_data()
    monkeypatch.setattr('carr_library.ui.ebook_actions.open_ebook', Mock(return_value=data))
    reader = Mock()
    actions = EbookActions(frame, reader=reader)
    actions.open()
    _, load, ready = frame.run_job.call_args.args
    contents = load()
    if archived == 'workspace':
        library.archive_workspace(workspace)
    else:
        with library.topic_transaction(workspace) as tree:
            tree.archive(topic)
    # Frame IDs and the selected catalog row still match, but authorization no
    # longer does. A finished worker must not reopen the old scope.
    assert frame.active == (workspace, topic)
    with pytest.raises(ValueError, match='changed'):
        ready(contents)
    reader.assert_not_called()
    panel.books.SetFocus.assert_not_called()


def test_dialog_reauthorizes_scope_after_chapter_callback_before_render(monkeypatch, tmp_path):
    from carr_library.application import LibraryApp

    library = LibraryApp(tmp_path / 'library')
    workspace = library.create_workspace('Render authorization test')
    topic = library.create_topic(workspace, 'Topic')
    frame, panel = frame_double()
    frame.library = library
    frame.active = workspace, topic
    panel.workspace = workspace
    data, texts = book_data()
    monkeypatch.setattr('carr_library.ui.ebook_actions.open_ebook', Mock(return_value=data))

    def chapter(*args, **kwargs):
        result = dict(data['chapters'][0], revision=data['revision'], raw_text=texts[0])
        with library.topic_transaction(workspace) as tree:
            tree.archive(topic)
        return result

    read = Mock(side_effect=chapter)
    monkeypatch.setattr('carr_library.ui.ebook_actions.read_chapter', read)

    def interaction(wx):
        assert wx.named(NOTICE).GetValue() == ''
        assert wx.named('EPUB extraction report').GetValue() == ''
        assert not wx.named('Chapter (unpaginated)').enabled
        status = wx.named('Chapter and navigation status')
        assert 'changed' in status.GetValue()
        assert status.focused

    wx = WxDouble(interaction)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    EbookActions(frame, reader=show_ebook).open()
    _, load, ready = frame.run_job.call_args.args
    ready(load())
    assert wx.controls[0].destroyed
    read.assert_called_once()
    panel.books.SetFocus.assert_not_called()


def test_menu_installation_is_idempotent_and_binds_keyboard_command(monkeypatch):
    wx = WxDouble(lambda wx: None)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    menu = Mock()
    frame = SimpleNamespace(menu_bar=SimpleNamespace(FindMenu=lambda label: 0,
                                                     GetMenu=lambda index: menu), Bind=Mock())
    first = install_ebook_actions(frame)
    assert install_ebook_actions(frame) is first
    menu.Append.assert_called_once_with(wx.ID_ANY, 'Read electronic book contents\tCtrl+Shift+O')
    assert frame.Bind.call_args.args[1] == first.open


# RES-13: contents-reader locale and background lifecycle. Native Windows
# keyboard/UIA/MSAA/NVDA remain separate acceptance dimensions.
def test_res13_ukrainian_report_preserves_source_and_unknown_warning():
    from carr_library.ui.ebook_locale import ebook_translator
    from carr_library.ui.ebook_model import _WARNING_TEXT, _warning_text
    data, texts = book_data()
    data['warnings'] = list(_WARNING_TEXT) + ['Unknown {source} warning.']
    data['chapters'][1]['title'] = 'Author {literal} title'
    data['chapters'][1]['warnings'] = ['images_omitted_from_text']
    contents, chapter, _ = callbacks(data, texts)
    session = EbookSession(contents, chapter).open()
    session.visit(2)
    t = ebook_translator(SimpleNamespace(ui_language='uk'))
    assert 'Розділів у порядку читання EPUB: 2' in session.report(t)
    assert 'Автори: Package creator' in session.report(t)
    assert 'Unknown {source} warning.' in session.report(t)
    assert 'Author {literal} title' in session.chapter_status(t)
    assert 'Зображення 1: An author-supplied description of a chart.' in session.chapter_status(t)
    assert 'без пагінації' in session.chapter_status(t)
    assert session.raw_text == texts[1]
    assert session.entry(0).label_for(t) == 'Рівень 1. Part one; заголовок розділу; без переходу'
    for code, original in _WARNING_TEXT.items():
        assert _warning_text([code], t) != original, code
        assert _warning_text([code]) == original, code


def test_res13_ukrainian_dialog_names_search_and_literal_title(monkeypatch):
    _, original = book_data()
    def interaction(wx):
        reader = wx.named('Витягнутий текст EPUB — не перевірений для цитування')
        status = wx.named('Стан розділу й навігації')
        assert reader.GetValue() == original[0]
        assert status.focused and 'Розділ 1 з 2' in status.GetValue()
        assert wx.named('Розділ (без пагінації)').items[0] == 'Розділ 1 (без пагінації): Title 1'
        for label, name in (
            ('Попередній розділ (&P)', 'Попередній розділ'),
            ('Наступний розділ (&N)', 'Наступний розділ'),
            ('Шукати від початку (&S)', 'Шукати від початку'),
            ('Шукати далі (F3) (&X)', 'Шукати далі (F3)'),
            ('Скасувати завантаження (&A)', 'Скасувати завантаження'),
            ('Закрити (&L)', 'Закрити'),
        ):
            assert wx.button(label).name == name
        contents = wx.named('Зміст книги (рівні та переходи до розділів)')
        contents.SetSelection(0)
        contents.handlers[wx.EVT_CHOICE](None)
        assert 'Цей заголовок не має місця переходу' in status.GetValue()
        query = wx.named('Пошук у цьому розділі (буквальний, без урахування регістру)')
        query.ChangeValue('alpha')
        wx.click('Шукати від початку (&S)')
        assert reader.GetRange(*reader.selection) == 'Alpha' and reader.focused
        wx.click('Шукати далі (F3) (&X)')
        assert reader.GetRange(*reader.selection) == 'alpha'
        wx.click('Шукати далі (F3) (&X)')
        assert 'Пошук продовжено від початку' in status.GetValue()
        query.ChangeValue('not present')
        wx.click('Шукати від початку (&S)')
        assert 'не знайдено' in status.GetValue()
        wx.click('Наступний розділ (&N)')
        assert reader.GetValue() == original[1]
        assert 'An author-supplied description of a chart.' in status.GetValue()
    run_dialog(monkeypatch, interaction, parent=SimpleNamespace(ui_language='uk'))


class Res13Dispatcher:
    def __init__(self):
        from threading import Event
        self.cancel = Event()
        self.jobs = []

    def dispatch(self, title, work, done, failed):
        self.cancel.clear()
        self.jobs.append((work, done, failed))
        return object()

    def finish(self, index=-1):
        work, done, failed = self.jobs[index]
        try:
            result = work()
        except Exception as exc:
            failed(exc)
        else:
            done(result)


def test_res13_background_navigation_is_single_settlement(monkeypatch):
    queue = Res13Dispatcher()
    _, original = book_data()
    def interaction(wx):
        reader = wx.named(NOTICE)
        assert not reader.GetValue() and len(queue.jobs) == 1
        assert wx.button('C&ancel loading').enabled
        assert not wx.button('&Next chapter').enabled
        wx.click('&Next chapter')  # simulated stale event even while disabled
        assert len(queue.jobs) == 1
        old_work, old_done, old_failed = queue.jobs[0]
        old_result = old_work()
        old_done(old_result)
        assert reader.GetValue() == original[0]
        wx.click('&Next chapter')
        assert not reader.GetValue() and len(queue.jobs) == 2
        with pytest.raises(InterruptedError, match='cancelled'):
            old_work()
        old_done(old_result)
        old_failed(RuntimeError('stale failure'))
        assert not reader.GetValue() and wx.button('C&ancel loading').enabled
        queue.finish()
        assert reader.GetValue() == original[1]
        queue.jobs[1][2](RuntimeError('duplicate failure'))
        assert reader.GetValue() == original[1]
    run_dialog(monkeypatch, interaction, run_job=queue.dispatch, cancel_event=queue.cancel)


@pytest.mark.parametrize('late_result', [False, True])
def test_res13_background_cancellation_never_publishes_text(monkeypatch, late_result):
    queue = Res13Dispatcher()
    def interaction(wx):
        reader = wx.named(NOTICE)
        status = wx.named('Chapter and navigation status')
        work, done, failed = queue.jobs[0]
        result = work() if late_result else None
        wx.click('C&ancel loading')
        assert queue.cancel.is_set() and status.focused
        assert 'Cancellation requested' in status.GetValue()
        assert not wx.button('C&ancel loading').enabled
        if late_result:
            done(result)
        else:
            queue.finish()
        assert reader.GetValue() == ''
        assert 'Chapter loading was cancelled.' in status.GetValue()
        assert status.focused
        assert not wx.button('&Next chapter').enabled
    loads, _ = run_dialog(monkeypatch, interaction, run_job=queue.dispatch, cancel_event=queue.cancel)
    assert loads == ([1] if late_result else [])


@pytest.mark.parametrize('refusal', ['none', 'raises', 'callback'])
def test_res13_dispatch_refusal_settles_without_source_read(monkeypatch, refusal):
    queue = Res13Dispatcher()
    def dispatch(title, work, done, failed):
        if refusal == 'raises':
            raise RuntimeError('executor rejected')
        if refusal == 'callback':
            failed(RuntimeError('executor rejected'))
        return None
    def interaction(wx):
        status = wx.named('Chapter and navigation status')
        assert status.focused and 'unavailable' in status.GetValue()
        assert not wx.named(NOTICE).GetValue()
        assert not wx.button('C&ancel loading').enabled
        assert not wx.button('&Next chapter').enabled
    loads, _ = run_dialog(monkeypatch, interaction, run_job=dispatch, cancel_event=queue.cancel)
    assert loads == []


def test_res13_close_during_load_requests_cancel_and_waits_for_settlement(monkeypatch):
    queue = Res13Dispatcher()
    def interaction(wx):
        event = SimpleNamespace(Skip=Mock(), CanVeto=lambda: True, Veto=Mock())
        wx.controls[0].handlers[wx.EVT_CLOSE](event)
        event.Veto.assert_called_once()
        assert queue.cancel.is_set()
        queue.finish()
        wx.controls[0].handlers[wx.EVT_CLOSE](event)
        event.Skip.assert_called_once()
    run_dialog(monkeypatch, interaction, run_job=queue.dispatch, cancel_event=queue.cancel)


def test_res13_late_callback_after_destroy_does_not_read_or_update(monkeypatch):
    queue = Res13Dispatcher()
    loads, wx = run_dialog(monkeypatch, lambda _: None, run_job=queue.dispatch, cancel_event=queue.cancel)
    assert queue.cancel.is_set()
    queue.finish()
    assert loads == []
    assert wx.controls[0].destroyed
    assert not wx.named(NOTICE).GetValue()


def test_res13_background_reauthorizes_before_publication(monkeypatch):
    queue = Res13Dispatcher()
    state = {'current': True}
    def interaction(wx):
        work, done, _ = queue.jobs[0]
        result = work()
        state['current'] = False
        done(result)
        assert not wx.named(NOTICE).GetValue()
        assert 'changed' in wx.named('Chapter and navigation status').GetValue()
    run_dialog(monkeypatch, interaction, current=lambda: state['current'],
               run_job=queue.dispatch, cancel_event=queue.cancel)


def test_res13_parent_ukrainian_error_and_native_dispatch_contract(monkeypatch, authorized_scope):
    frame, panel = frame_double()
    frame.ui_language = 'uk'
    panel._selection.return_value = (None, None, None)
    EbookActions(frame).open()
    assert 'Спочатку виберіть імпортований EPUB' in frame.report.call_args.args[0]
    panel._selection.return_value = (None, None, 'edition-a')
    data, texts = book_data()
    monkeypatch.setattr('carr_library.ui.ebook_actions.open_ebook', Mock(return_value=data))
    read = Mock(return_value=dict(data['chapters'][0], revision=data['revision'], raw_text=texts[0]))
    monkeypatch.setattr('carr_library.ui.ebook_actions.read_chapter', read)
    def native_reader(parent, load_contents, load_chapter, *, still_current, run_job, cancel_event):
        assert run_job is frame.run_job and cancel_event is frame.cancel_event
        assert still_current() and load_contents() is data
        # The background service must not access the panel's wx selection.
        panel._selection.side_effect = AssertionError('worker accessed wx selection')
        try:
            assert load_chapter(1)['raw_text'] == texts[0]
        finally:
            panel._selection.side_effect = None
    monkeypatch.setattr('carr_library.ui.ebook_actions.show_ebook', native_reader)
    EbookActions(frame).open()
    title, load, ready = frame.run_job.call_args.args
    assert title == 'Завантаження змісту електронної книги'
    ready(load())
    read.assert_called_once()
    panel.books.SetFocus.assert_called_once()


@pytest.mark.parametrize('command', ['cancel', 'close-button', 'window-close', 'keyboard'])
def test_res13_closed_epub_cannot_cancel_next_job_or_handle_late_events(monkeypatch, command):
    queue = Res13Dispatcher()
    loads, wx = run_dialog(monkeypatch, lambda _: None, run_job=queue.dispatch, cancel_event=queue.cancel)
    assert queue.cancel.is_set()  # the old job was cancelled on dismissal
    queue.cancel.clear()  # the host now owns a fresh job using the shared Event
    cancel = wx.button('C&ancel loading')
    cancel.Enable = Mock(side_effect=AssertionError('closed native control touched'))
    event = SimpleNamespace(Skip=Mock(), CanVeto=lambda: True, Veto=Mock(),
                            GetKeyCode=Mock(return_value=wx.WXK_F3), ControlDown=lambda: False)
    if command == 'cancel':
        cancel.handlers[wx.EVT_BUTTON](event)
    elif command == 'close-button':
        wx.button('C&lose').handlers[wx.EVT_BUTTON](event)
    elif command == 'window-close':
        wx.controls[0].handlers[wx.EVT_CLOSE](event)
    else:
        wx.controls[0].handlers[wx.EVT_CHAR_HOOK](event)
    assert not queue.cancel.is_set()
    cancel.Enable.assert_not_called()
    event.Skip.assert_not_called()
    event.Veto.assert_not_called()
    event.GetKeyCode.assert_not_called()
    assert loads == []


# The published EPUB_READING.md promises Shift+F3. It must move backwards,
# preserve literal original offsets and report wrap direction truthfully.
def test_res13_previous_find_exact_unicode_and_direction():
    data, texts = book_data()
    raw = '😀 Alpha\nALPHA .* alpha\n.*'
    data['chapters'][0]['characters'] = len(raw)
    contents, chapter, _ = callbacks(data, (raw, texts[1]))
    session = EbookSession(contents, chapter).open()
    session.visit(1)
    last = session.find('alpha', previous_match=True)
    assert raw[last.start:last.end] == 'alpha' and not last.wrapped
    middle = session.find('alpha', previous_match=True)
    assert raw[middle.start:middle.end] == 'ALPHA' and not middle.wrapped
    first = session.find('alpha', previous_match=True)
    assert raw[first.start:first.end] == 'Alpha' and not first.wrapped
    wrapped = session.find('alpha', previous_match=True)
    assert wrapped.start == last.start and wrapped.wrapped
    forward = session.find('alpha', next_match=True)
    assert forward.start == first.start and forward.wrapped
    literal = session.find('.*', previous_match=True)
    assert raw[literal.start:literal.end] == '.*' and literal.start == raw.rindex('.*')
    assert not literal.wrapped
    assert session.find('absent', previous_match=True) is None
    with pytest.raises(ValueError, match='one search direction'):
        session.find('alpha', next_match=True, previous_match=True)
    session.visit(2)
    assert session.find('notes', previous_match=True).start == texts[1].index('Notes')


def test_res13_previous_find_single_match_wrap_and_no_offset_shift():
    contents, chapter, _ = callbacks()
    session = EbookSession(contents, chapter).open()
    session.visit(1)
    first = session.find('😀', previous_match=True)
    assert session.raw_text[first.start:first.end] == '😀' and not first.wrapped
    again = session.find('😀', previous_match=True)
    assert (again.start, again.end) == (first.start, first.end) and again.wrapped
    assert session.find('😀', next_match=True).wrapped


@pytest.mark.parametrize('lang,query_name,reader_name,status_name,button,wrapped', [
    ('en', 'Find in this chapter (literal text, ignores case)', NOTICE,
     'Chapter and navigation status', 'Find pre&vious (Shift+F3)', 'wrapped to the end'),
    ('uk', 'Пошук у цьому розділі (буквальний, без урахування регістру)',
     'Витягнутий текст EPUB — не перевірений для цитування', 'Стан розділу й навігації',
     'Шукати назад (Shift+F3) (&V)', 'від кінця цього розділу'),
])
def test_res13_previous_find_button_and_shift_f3_use_same_source(lang, query_name, reader_name,
                                                               status_name, button, wrapped, monkeypatch):
    def interaction(wx):
        reader, status = wx.named(reader_name), wx.named(status_name)
        wx.named(query_name).ChangeValue('alpha')
        wx.click(button)
        assert reader.GetRange(*reader.selection) == 'alpha' and reader.focused
        key = SimpleNamespace(GetKeyCode=lambda: wx.WXK_F3, ShiftDown=lambda: True,
                              ControlDown=lambda: False, Skip=Mock())
        wx.controls[0].handlers[wx.EVT_CHAR_HOOK](key)
        assert reader.GetRange(*reader.selection) == 'Alpha' and reader.focused
        wx.controls[0].handlers[wx.EVT_CHAR_HOOK](key)
        assert reader.GetRange(*reader.selection) == 'alpha'
        assert wrapped in status.GetValue()
        key.ShiftDown = lambda: False
        wx.controls[0].handlers[wx.EVT_CHAR_HOOK](key)
        assert reader.GetRange(*reader.selection) == 'Alpha'
        key.Skip.assert_not_called()
    run_dialog(monkeypatch, interaction, parent=SimpleNamespace(ui_language=lang))
