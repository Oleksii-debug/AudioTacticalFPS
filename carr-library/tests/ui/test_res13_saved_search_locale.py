"""Headless source-contract tests; no native wx, NVDA or database claims."""
import ast
from contextlib import contextmanager
import os
from pathlib import Path
import sys
import threading
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import Mock

import pytest


SOURCE = Path(os.environ.get('RES13_UI_SOURCE',
    Path(__file__).resolve().parents[2] / 'src/carr_library/ui'))


def _module(monkeypatch, name):
    module = ModuleType(name)
    module.__package__ = name.rsplit('.', 1)[0]
    monkeypatch.setitem(sys.modules, name, module)
    return module


def _load(path, module, names=None, frame_methods=()):
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    if names is not None:
        selected = []
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in names:
                selected.append(node)
            elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets):
                selected.append(node)
            elif isinstance(node, ast.ClassDef) and node.name == 'DesktopFrame':
                selected.extend(n for n in node.body if isinstance(n, ast.FunctionDef) and n.name in frame_methods)
        tree = ast.Module(body=selected, type_ignores=[])
    exec(compile(tree, str(path), 'exec'), module.__dict__)


class Control:
    def __init__(self, *, value='', label='', choices=(), identity=None, style=0):
        self.value, self.label, self.choices, self.identity = value, label, list(choices), identity
        self.name, self.selection, self.focused, self.insertion = '', -1, False, None
        self.style = style

    def SetName(self, value): self.name = value
    def SetLabel(self, value): self.label = value
    def SetSelection(self, value): self.selection = value
    def GetSelection(self): return self.selection
    def GetValue(self): return self.value
    def SetFocus(self): self.focused = True
    def SetInsertionPoint(self, value): self.insertion = value
    def SetMinSize(self, _): pass
    def Wrap(self, _): pass


class Dialog:
    def __init__(self, wx, parent, title, *, message='', choices=(), value=''):
        self.wx, self.parent, self.title, self.message = wx, parent, title, message
        self.choices, self.value, self.controls = list(choices), value, []
        self.destroyed, self.escape_id = False, None
        self.buttons = {i: Control(identity=i, label='OS stock') for i in (wx.ID_OK, wx.ID_CANCEL)}

    def CreateStdDialogButtonSizer(self, _): return Mock()
    def SetSizer(self, _): pass
    def SetName(self, value): self.name = value
    def SetEscapeId(self, value): self.escape_id = value
    def FindWindow(self, identity): return self.buttons.get(identity)
    def FindWindowById(self, *_): raise AssertionError('Global stock-ID lookup is unsafe')
    def ShowModal(self):
        if self.wx.on_show:
            self.wx.on_show(self)
        return self.wx.modal_result
    def GetSelection(self): return self.wx.selection
    def GetValue(self): return self.value
    def Destroy(self): self.destroyed = True


class FakeWx:
    Platform = '__WXMSW__'
    ID_OK, ID_CANCEL = 5100, 5101
    OK, CANCEL, TE_MULTILINE, TE_READONLY, VERTICAL = 1, 2, 4, 8, 16
    LEFT, RIGHT, TOP, BOTTOM, ALL, EXPAND, ALIGN_RIGHT = 32, 64, 128, 256, 512, 1024, 2048
    TE_RICH2 = 4096
    ID_ANY, EVT_MENU = -1, object()

    def __init__(self):
        self.dialogs, self.on_show, self.modal_result, self.selection = [], None, self.ID_OK, 0

    def Dialog(self, parent, *, title, size):
        d = Dialog(self, parent, title)
        self.dialogs.append(d)
        return d

    def SingleChoiceDialog(self, parent, label, title, choices):
        d = Dialog(self, parent, title, message=label, choices=choices)
        self.dialogs.append(d)
        return d

    def TextEntryDialog(self, parent, label, title, value, *, style):
        d = Dialog(self, parent, title, message=label, value=value)
        self.dialogs.append(d)
        return d

    def _control(self, dialog, **kwargs):
        c = Control(**kwargs)
        dialog.controls.append(c)
        return c

    def BoxSizer(self, *_): return Mock()
    def StaticText(self, dialog, *, label): return self._control(dialog, label=label)
    def TextCtrl(self, dialog, *, value, style): return self._control(dialog, value=value, style=style)
    def Choice(self, dialog, *, choices): return self._control(dialog, choices=choices)
    def SpinCtrl(self, dialog, *, min, max, initial): return self._control(dialog, value=initial)
    def Button(self, dialog, identity, label): return self._control(dialog, identity=identity, label=label)


@pytest.fixture
def probe(monkeypatch):
    # Isolated package name: do not replace the real application's import graph.
    for name in ('_res13_probe', '_res13_probe.ui', '_res13_probe.research'):
        _module(monkeypatch, name).__path__ = []
    wx = FakeWx()
    monkeypatch.setitem(sys.modules, 'wx', wx)
    progress = _module(monkeypatch, '_res13_probe.ui.progress_labels')
    _load(SOURCE / 'progress_labels.py', progress)
    helper = _module(monkeypatch, '_res13_probe.ui.studio_dialog_language')
    helper_path = SOURCE / 'studio_dialog_language.py'
    if helper_path.exists():
        _load(helper_path, helper)
    labels = _module(monkeypatch, '_res13_probe.ui.saved_search_labels')
    if (SOURCE / 'saved_search_labels.py').exists():
        _load(SOURCE / 'saved_search_labels.py', labels)
    service = _module(monkeypatch, '_res13_probe.research.query_manager')
    manager = Mock()
    service.QueryManager = Mock(return_value=manager)
    research = _module(monkeypatch, '_res13_probe.ui.research_actions')
    _load(SOURCE / 'research_actions.py', research,
          {'NativeDialogs', '_DIALOG_UK', 'localize_dialog_buttons', 'close_dialog_button'})
    queries = _module(monkeypatch, '_res13_probe.ui.query_manager')
    _load(SOURCE / 'query_manager.py', queries)
    desktop = _module(monkeypatch, '_res13_probe.ui.desktop_app')
    desktop.wx, desktop.format_citation = wx, lambda anchor: anchor.citation
    desktop.SavedTopicQueries = Mock()
    _load(SOURCE / 'desktop_app.py', desktop, {'text_dialog', 'show_text', 'format_topic_results'},
          {'save_query', 'run_saved_query'})
    return NS(wx=wx, labels=labels, service=service, manager=manager, research=research,
              queries=queries, desktop=desktop)


def row(archived=False, field='note', identity='q1'):
    return NS(id=identity, name='Saved quotations {name} & Ж', query='AND {query}\nслово',
              field=field, limit=17, archived=archived)


def frame(language='uk'):
    library = Mock()

    @contextmanager
    def transaction(workspace):
        assert workspace == 'library'
        yield object()

    library.evidence_transaction = transaction
    value = NS(ui_language=language, library=library, active=('library', 'topic'),
               working=False, busy=False, _closing=False, cancel_event=threading.Event(),
               status=Mock(), report=Mock(), run_job=Mock())
    value._topic = lambda: value.active
    return value


def hit(note='Research note: {raw}\nдослівно', field='note'):
    anchor = NS(citation='Author {x}, Title & Ж', quote='Exact quotation: {number}\nСправжня цитата')
    return NS(matched_field=field, evidence=NS(anchors=(anchor,), note=note))


def action(probe, f, dialogs=None):
    dialogs = dialogs or Mock()
    return probe.queries.QueryActions(f, dialogs), dialogs, (f.library, f.active)


@pytest.mark.parametrize('language,caption,field_label', [
    ('en', 'Saved search name', 'Search within saved quotations or research notes'),
    ('uk', 'Назва збереженого пошуку', 'Пошук у збережених цитатах або дослідницьких нотатках'),
])
def test_definition_keeps_field_identity_and_values(probe, language, caption, field_label):
    f, expected = frame(language), row()
    values = probe.queries.QueryDialogs().definition(f, 'title', expected)
    dialog = probe.wx.dialogs[-1]
    assert values == dict(name=expected.name, query=expected.query, field='note', limit=17)
    assert dialog.controls[1].name == caption and dialog.controls[1].focused
    field = next(c for c in dialog.controls if c.choices)
    assert field.name == field_label and field.selection == 1
    assert dialog.escape_id == probe.wx.ID_CANCEL and dialog.destroyed


@pytest.mark.parametrize('selection', [-1, 2, True])
def test_definition_rejects_bad_field_and_destroys(probe, selection):
    f = frame()
    def choose(dialog):
        next(c for c in dialog.controls if c.choices).SetSelection(selection)
    probe.wx.on_show = choose
    with pytest.raises(ValueError):
        probe.queries.QueryDialogs().definition(f, 'title')
    assert probe.wx.dialogs[-1].destroyed


def test_definition_cancel_returns_no_write_values(probe):
    probe.wx.modal_result = probe.wx.ID_CANCEL
    assert probe.queries.QueryDialogs().definition(frame(), 'title') is None
    assert probe.wx.dialogs[-1].destroyed


@pytest.mark.parametrize('language,expected_ok,expected_cancel', [
    ('en', '&OK', '&Cancel'), ('uk', 'Гаразд (&O)', 'Скасувати (&C)'),
])
def test_stock_buttons_use_local_window_and_keep_ids(probe, language, expected_ok, expected_cancel):
    f = frame(language)
    probe.queries.QueryDialogs().definition(f, 'title')
    d = probe.wx.dialogs[-1]
    assert d.buttons[probe.wx.ID_OK].label == expected_ok
    assert d.buttons[probe.wx.ID_CANCEL].label == expected_cancel
    assert d.buttons[probe.wx.ID_OK].identity == probe.wx.ID_OK
    assert d.buttons[probe.wx.ID_CANCEL].name == ('Cancel' if language == 'en' else 'Скасувати')


def test_missing_native_button_does_not_lookup_globally(probe):
    f = frame()
    d = Dialog(probe.wx, f, 'title')
    del d.buttons[probe.wx.ID_CANCEL]
    probe.research.localize_dialog_buttons(d, f, probe.wx)
    assert d.buttons[probe.wx.ID_OK].name == 'Гаразд'


@pytest.mark.parametrize('language,expected', [('en', '&Close'), ('uk', 'Закрити (&C)')])
def test_read_only_results_dialog_closes_and_preserves_text(probe, language, expected):
    f = frame(language)
    probe.research.NativeDialogs().show(f, 'title {raw}', 'exact\n{note}')
    d = probe.wx.dialogs[-1]
    label, reader, close = d.controls
    assert label.label == 'title {raw}'
    assert d.title == 'title {raw}' and reader.value == 'exact\n{note}'
    assert reader.focused and reader.insertion == 0
    assert close.identity == probe.wx.ID_CANCEL and close.label == expected
    assert d.escape_id == probe.wx.ID_CANCEL and d.destroyed


@pytest.mark.parametrize('selection', [-1, True, 2])
def test_native_choice_rejects_invalid_selection(probe, selection):
    probe.wx.selection = selection
    with pytest.raises(ValueError):
        probe.research.NativeDialogs().choose(frame(), 't', 'choose', ['a', 'b'])
    assert probe.wx.dialogs[-1].destroyed


@pytest.mark.parametrize('language,create,next_page,previous_page,closed', [
    ('en', 'Create a new saved search', 'Next page of saved searches', 'Previous page of saved searches', 'Saved search manager closed.'),
    ('uk', 'Створити новий збережений пошук', 'Наступна сторінка збережених пошуків', 'Попередня сторінка збережених пошуків', 'Керування збереженими пошуками закрито.'),
])
def test_manager_paging_localizes_only_chrome(probe, language, create, next_page, previous_page, closed):
    f = frame(language)
    actions, dialogs, _ = action(probe, f)
    first, second = row(), row(True, identity='q2')
    probe.manager.list.side_effect = [NS(rows=(first,), total=2, next_cursor='token'),
        NS(rows=(second,), total=2, next_cursor=None), NS(rows=(first,), total=2, next_cursor='token')]
    dialogs.choose.side_effect = [2, 2, None]
    actions.manage()
    calls = dialogs.choose.call_args_list
    assert calls[0].args[3][0] == create and calls[0].args[3][-1] == next_page
    assert calls[1].args[3][-1] == previous_page
    assert first.name in calls[0].args[3][1] and second.name in calls[1].args[3][1]
    assert [c.kwargs['after'] for c in probe.manager.list.call_args_list] == [None, 'token', None]
    f.report.assert_called_once_with(closed)


@pytest.mark.parametrize('archived,pick,operation,expected_message', [
    (False, 1, 'update', 'Збережений пошук оновлено.'),
    (False, 2, 'duplicate', 'Збережений пошук продубльовано'),
    (False, 3, 'archive', 'Збережений пошук архівовано.'),
    (True, 0, 'restore', 'Збережений пошук відновлено.'),
    (True, 1, 'duplicate', 'Збережений пошук продубльовано'),
])
def test_manager_actions_preserve_service_identity(probe, archived, pick, operation, expected_message):
    f = frame()
    actions, dialogs, scope = action(probe, f)
    expected = row(archived)
    dialogs.choose.return_value = pick
    dialogs.definition.return_value = dict(name='New {name}', query='Q {raw}', field='quote', limit=20)
    dialogs.text.return_value = '  Duplicate {raw}  '
    actions._act(scope, probe.manager, expected)
    args = getattr(probe.manager, operation).call_args
    assert args.args[0] is expected
    assert expected.name == dialogs.choose.call_args.args[1] and expected.query in dialogs.choose.call_args.args[2]
    if operation == 'update': assert args.kwargs == dialogs.definition.return_value
    if operation == 'duplicate':
        assert args.args[1] == 'Duplicate {raw}'
        assert dialogs.text.call_args.args[-1] == expected.name + ' (копія)'
    assert expected_message in f.report.call_args.args[0]


def test_manager_creation_cancel_does_not_mutate(probe):
    f = frame()
    actions, dialogs, _ = action(probe, f)
    probe.manager.list.return_value = NS(rows=(), total=0, next_cursor=None)
    dialogs.choose.return_value = 0
    dialogs.definition.return_value = None
    actions.manage()
    probe.manager.create.assert_not_called()
    assert f.report.call_args.args[0] == 'Створення збереженого пошуку скасовано.'


def test_manager_rejects_library_swap_during_modal(probe):
    f = frame()
    actions, dialogs, _ = action(probe, f)
    probe.manager.list.return_value = NS(rows=(), total=0, next_cursor=None)
    def swap(*_):
        f.library = Mock()
        return 0
    dialogs.choose.side_effect = swap
    actions.manage()
    dialogs.definition.assert_not_called()
    probe.manager.create.assert_not_called()
    assert 'Бібліотека або тема змінилася' in f.report.call_args.args[0]


def test_result_formatter_english_default_is_backward_compatible(probe):
    h = hit()
    value = probe.desktop.format_topic_results([h])
    assert value == ('Result 1. Match in research note.\n\nSource: ' + h.evidence.anchors[0].citation +
                     '\n\nExact quotation:\n\n' + h.evidence.anchors[0].quote +
                     '\n\nResearch note:\n\n' + h.evidence.note)


def test_result_formatter_ukrainian_preserves_source_braces_and_unicode(probe):
    tr = probe.labels.saved_search_translator(frame())
    h = hit()
    value = probe.desktop.format_topic_results([h], tr=tr)
    assert 'Результат 1. Збіг у дослідницькій нотатці.' in value
    assert '\n\nДжерело: ' + h.evidence.anchors[0].citation in value
    assert '\n\nТочна цитата:\n\n' + h.evidence.anchors[0].quote in value
    assert '\n\nДослідницька нотатка:\n\n' + h.evidence.note in value
    assert probe.desktop.format_topic_results([], tr=tr) == 'Збережених свідчень за запитом не знайдено.'
    assert '(Немає нотатки)' in probe.desktop.format_topic_results([hit('', 'quote')], tr=tr)


@pytest.mark.parametrize('problem', ['cancel', 'scope', 'definition', 'closing', 'working'])
def test_manager_completion_does_not_display_stale_results(probe, problem):
    f = frame('en')
    actions, dialogs, scope = action(probe, f)
    expected = row()
    probe.manager.get.return_value = expected
    actions._run(scope, probe.manager, expected)
    callback = f.run_job.call_args.args[2]
    if problem == 'cancel': f.cancel_event.set()
    elif problem == 'scope': f.library = Mock()
    elif problem == 'definition': probe.manager.get.return_value = row(identity='changed')
    elif problem == 'closing': f._closing = True
    else: f.working = True
    callback([hit()])
    dialogs.show.assert_not_called()
    f.status.SetFocus.assert_not_called()


def test_manager_completion_displays_once_and_does_not_steal_new_scope_focus(probe):
    f = frame()
    actions, dialogs, scope = action(probe, f)
    expected = row()
    probe.manager.get.return_value = expected
    actions._run(scope, probe.manager, expected)
    callback = f.run_job.call_args.args[2]
    def change(*_): f.active = ('library', 'other')
    dialogs.show.side_effect = change
    callback([hit()])
    f.active = scope[1]
    callback([hit()])
    dialogs.show.assert_called_once()
    assert 'Точна цитата:' in dialogs.show.call_args.args[2]
    f.status.SetFocus.assert_not_called()


def prepare_legacy(probe, f):
    expected = row()
    probe.desktop.SavedTopicQueries.return_value.list_queries.return_value = [expected, row(identity='q2')]
    probe.desktop.show_text = Mock()
    return expected


@pytest.mark.parametrize('selection', [-1, True, 2])
def test_legacy_rejects_invalid_selection_before_scheduling(probe, selection):
    f = frame('en')
    prepare_legacy(probe, f)
    probe.wx.selection = selection
    probe.desktop.run_saved_query(f, None)
    assert probe.wx.dialogs[-1].destroyed
    f.run_job.assert_not_called()


def test_legacy_scope_swap_while_choosing_rejects_job(probe):
    f = frame('en')
    prepare_legacy(probe, f)
    old = f.library
    probe.wx.on_show = lambda _: setattr(f, 'library', Mock())
    probe.desktop.run_saved_query(f, None)
    f.run_job.assert_not_called()
    old.run_query.assert_not_called()
    f.library.run_query.assert_not_called()


def test_legacy_worker_keeps_original_library_and_callback_rejects_swap(probe):
    f = frame('en')
    expected = prepare_legacy(probe, f)
    old = f.library
    probe.desktop.run_saved_query(f, None)
    _, worker, callback = f.run_job.call_args.args
    f.library = Mock()
    worker()
    old.run_query.assert_called_once()
    assert old.run_query.call_args.args == ('library', 'topic', expected.id)
    f.library.run_query.assert_not_called()
    callback([hit()])
    probe.desktop.show_text.assert_not_called()


def test_legacy_cancelled_completion_does_not_open_reader(probe):
    f = frame('en')
    prepare_legacy(probe, f)
    probe.desktop.run_saved_query(f, None)
    callback = f.run_job.call_args.args[2]
    f.cancel_event.set()
    callback([hit()])
    probe.desktop.show_text.assert_not_called()
    f.status.SetFocus.assert_not_called()


def test_legacy_valid_ukrainian_run_preserves_data_and_focus_once(probe):
    f = frame()
    expected = prepare_legacy(probe, f)
    probe.desktop.run_saved_query(f, None)
    title, worker, callback = f.run_job.call_args.args
    assert title == 'Пошук у збережених цитатах'
    d = probe.wx.dialogs[-1]
    assert d.title == 'Пошуки теми' and expected.name == d.choices[0]
    worker()
    assert f.library.run_query.call_args.args == ('library', 'topic', expected.id)
    callback([hit()])
    callback([hit()])
    probe.desktop.show_text.assert_called_once()
    assert probe.desktop.show_text.call_args.args[1] == expected.name
    assert 'Точна цитата:' in probe.desktop.show_text.call_args.args[2]
    f.status.SetFocus.assert_called_once()


def test_legacy_save_rejects_library_replacement_between_dialogs(probe):
    f = frame('en')
    old = f.library
    def replace(*_):
        f.library = Mock()
        return 'original {name}'
    probe.desktop.text_dialog = Mock(side_effect=replace)
    probe.desktop.save_query(f, None)
    probe.desktop.text_dialog.assert_called_once()
    old.save_query.assert_not_called()
    f.library.save_query.assert_not_called()


def test_legacy_save_localizes_prompts_and_preserves_literal_values(probe):
    f = frame()
    probe.desktop.text_dialog = Mock(side_effect=['Saved quotations {name}', 'AND {query}'])
    probe.desktop.save_query(f, None)
    assert probe.desktop.text_dialog.call_args_list[0].args[1:] == ('Зберегти пошук теми', 'Назва цього збереженого пошуку')
    assert probe.desktop.text_dialog.call_args_list[1].args[2] == 'Слова для пошуку в збережених цитатах'
    f.library.save_query.assert_called_once_with('library', 'topic', 'Saved quotations {name}', 'AND {query}')
    f.report.assert_called_once_with('Пошук теми збережено.')


def test_manager_creation_preserves_definition_values(probe):
    f = frame()
    actions, dialogs, _ = action(probe, f)
    probe.manager.list.return_value = NS(rows=(), total=0, next_cursor=None)
    dialogs.choose.return_value = 0
    values = dict(name='Research notes {name}', query='AND {query}', field='quote', limit=19)
    dialogs.definition.return_value = values
    actions.manage()
    probe.manager.create.assert_called_once_with(**values)
    assert dialogs.definition.call_args.args[1] == 'Створити збережений пошук теми'
    assert 'Збережений пошук створено.' in f.report.call_args.args[0]


def test_legacy_busy_does_not_open_dialog_or_submit_job(probe):
    f = frame('en')
    prepare_legacy(probe, f)
    f.working = True
    probe.desktop.run_saved_query(f, None)
    assert not probe.wx.dialogs
    f.run_job.assert_not_called()


def test_common_desktop_dialogs_localize_without_touching_data(probe):
    f = frame()
    value = 'Title {raw} & Ж'
    assert probe.desktop.text_dialog(f, 'title', 'label', value) == value
    entry = probe.wx.dialogs[-1]
    assert entry.buttons[probe.wx.ID_OK].name == 'Гаразд' and entry.destroyed
    probe.desktop.show_text(f, 'Title {raw}', value)
    result = probe.wx.dialogs[-1]
    label, reader, close = result.controls
    assert label.label == 'Title {raw}'
    assert reader.value == value and reader.focused and reader.insertion == 0
    assert reader.style == probe.wx.TE_READONLY | probe.wx.TE_MULTILINE
    assert close.name == 'Закрити' and close.identity == probe.wx.ID_CANCEL
    assert result.escape_id == probe.wx.ID_CANCEL and result.destroyed


@pytest.mark.parametrize('padding,tail,rich', [
    (4096, '', False), (4097, '', True),
    (4094, '\n', False), (4095, '\n', True),
    (4094, '\r\n', False), (4095, '\r\n', True),
    (4094, '\U0001f600', False), (4095, '\U0001f600', True),
], ids=['plain-limit', 'plain-over', 'lf-limit', 'lf-over',
        'crlf-limit', 'crlf-over', 'utf16-limit', 'utf16-over'])
def test_full_report_provider_cutoff_preserves_literal_content_and_modal_behavior(probe, padding, tail, rich):
    value = 'x' * padding + tail
    probe.desktop.show_text(frame(), 'Literal {title} & Ж', value)
    result = probe.wx.dialogs[-1]
    label, reader, close = result.controls
    assert label.label == reader.name == 'Literal {title} & Ж'
    assert reader.value == value and reader.focused and reader.insertion == 0
    assert reader.style == (probe.wx.TE_READONLY | probe.wx.TE_MULTILINE |
                            (probe.wx.TE_RICH2 if rich else 0))
    assert close.name == 'Закрити' and close.identity == probe.wx.ID_CANCEL
    assert result.escape_id == probe.wx.ID_CANCEL and result.destroyed


def test_saved_search_label_templates_keep_exact_format_fields(probe):
    from string import Formatter
    fields = lambda value: {field for _, field, _, _ in Formatter().parse(value) if field is not None}
    for key, translation in probe.labels._UK.items():
        assert fields(key) == fields(translation), key


def test_menu_installation_keeps_native_command_binding_and_is_idempotent(probe):
    f = frame('en')
    menu = Mock()
    item = object()
    menu.Append.return_value = item
    f.menu_bar = NS(GetMenuCount=lambda: 1, GetMenuLabel=lambda _: '&Research', GetMenu=lambda _: menu)
    f.Bind = Mock()
    first = probe.queries.install_query_manager_actions(f)
    second = probe.queries.install_query_manager_actions(f)
    assert first is second
    menu.Append.assert_called_once_with(probe.wx.ID_ANY, 'Manage saved topic searches…')
    f.Bind.assert_called_once_with(probe.wx.EVT_MENU, first.manage, item)


def test_legacy_completion_after_nested_scope_change_does_not_focus_old_status(probe):
    f = frame('en')
    prepare_legacy(probe, f)
    probe.desktop.run_saved_query(f, None)
    callback = f.run_job.call_args.args[2]
    probe.desktop.show_text.side_effect = lambda *_: setattr(f, 'active', ('library', 'another'))
    callback([hit()])
    probe.desktop.show_text.assert_called_once()
    f.status.SetFocus.assert_not_called()
