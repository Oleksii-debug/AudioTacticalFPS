"""Source-distinct spoken choices using the actual controller and local library.

Native widget construction uses controlled wx objects; this is not NVDA or
physical-keyboard acceptance. Source search, citation copying and saved evidence
run against the real SQLite-backed application.
"""
from threading import Event
from types import SimpleNamespace as N
from unittest.mock import Mock
import sys
import unicodedata

import pytest

from carr_library.application import LibraryApp
from carr_library.ui import federated_search as module
from carr_library.ui.federated_search import NativeSearchCenter, SearchCenter, SearchOptions


NAMES = (
    ('Café', 'Cafe\u0301'),
    ('Історія', 'Історія '),
    ('Research  methods', 'Research methods'),
    ('Same', 'Same', 'Same [0]'),
    ('Same', 'Same', 'Same (library w; topic 0)'),
    ('Same', 'Same'),
    ('Unique', 'Distinct'),
)


def spoken_key(label):
    return ' '.join(unicodedata.normalize('NFC', label).split())


def assert_distinct(rows, labels):
    assert len(rows) == len(labels) == len(set(map(spoken_key, labels)))
    assert all(label.startswith(row.name) for row, label in zip(rows, labels))


@pytest.mark.parametrize('names', NAMES)
@pytest.mark.parametrize('reverse', [False, True])
def test_topic_choices_keep_identity_order_and_distinct_spoken_names(names, reverse):
    rows = [N(id=str(i), name=name, parent=None) for i, name in enumerate(names)]
    if reverse:
        rows.reverse()
    labels = module._topic_labels(rows, 'w')
    assert_distinct(rows, labels)


def test_topic_paths_preserved_and_cycle_rejected():
    rows = [N(id='root', name='Parent', parent=None),
            N(id='child', name='Child', parent='root')]
    assert module._topic_labels(rows, 'w') == ('Parent', 'Parent / Child')
    rows[0].parent = 'child'
    with pytest.raises(ValueError, match='hierarchy'):
        module._topic_labels(rows, 'w')


class Control(Mock):
    def __init__(self, *args, **kwargs):
        choices = kwargs.pop('choices', ())
        super().__init__()
        self.choices = tuple(choices)
        self.checked = set()
        self.GetSelection.return_value = -1
        self.GetValue.return_value = ''
        self.caret_index = 0
        self.SetSelection.side_effect = self.select
        self.Check.side_effect = self.check
        self.IsChecked.side_effect = lambda index: index in self.checked
        self.GetCount.return_value = len(self.choices)
        self.IsSelected.side_effect = lambda index: self.GetSelection() == index
        self.IsEnabled.return_value = True
        self.IsShownOnScreen.return_value = True
        self.IsFocusable.return_value = True
        self.HasFocus.return_value = False

    def _get_child_mock(self, **kwargs):
        return Mock(**kwargs)

    def select(self, index):
        self.GetSelection.return_value = index
        self.caret_index = index

    def check(self, index, value=True):
        if value:
            self.checked.add(index)
        else:
            self.checked.discard(index)


def native_dialog(monkeypatch, rows, active, *, language='en', platform='__WXGTK__'):
    flags = ('VERTICAL HORIZONTAL EXPAND ALL ALIGN_CENTER_VERTICAL LEFT RIGHT '
             'ALIGN_RIGHT TE_PROCESS_ENTER TE_READONLY TE_MULTILINE LB_SINGLE').split()
    events = ('EVT_BUTTON EVT_TEXT_ENTER EVT_LISTBOX EVT_LISTBOX_DCLICK EVT_CHECKLISTBOX '
              'EVT_TEXT EVT_CHOICE EVT_CLOSE EVT_CHAR_HOOK EVT_WINDOW_DESTROY').split()
    wx = N(**{name: 0 for name in flags + events},
           **{name: Control for name in ('Dialog', 'BoxSizer', 'StaticText', 'FlexGridSizer',
                                        'CheckListBox', 'TextCtrl', 'Choice', 'Button', 'ListBox')})
    wx.Platform = platform
    if platform == '__WXMSW__':
        class Accessible:
            NotifyEvent = Mock()

            def __init__(self, window):
                self.window = window

        wx.Accessible = Accessible
        monkeypatch.setattr(module, '_listbox_caret_reader',
                            lambda control: lambda: control.caret_index)
        for name, value in {
            'ACC_OK': 0, 'ACC_INVALID_ARG': 1, 'ACC_NOT_IMPLEMENTED': 2,
            'ROLE_NONE': 0, 'ROLE_SYSTEM_LIST': 1, 'ROLE_SYSTEM_CHECKBUTTON': 2,
            'ACC_EVENT_OBJECT_STATECHANGE': 0x800A, 'OBJID_CLIENT': -4,
        }.items():
            setattr(wx, name, value)
        for index, name in enumerate(('SELECTABLE', 'UNAVAILABLE', 'INVISIBLE',
                                     'FOCUSABLE', 'SELECTED', 'FOCUSED', 'CHECKED')):
            setattr(wx, 'ACC_STATE_SYSTEM_' + name, 1 << index)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    # The current controller exposes a page cursor even before its first search.
    controller = N(selection_changed=Mock(), options_changed=Mock(), search_page=Mock(), next_cursor=None)
    monkeypatch.setattr(module, 'SearchCenter', lambda frame, view: controller)
    view = NativeSearchCenter(N(active=(active, None), ui_language=language), rows)
    return view, controller


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('active', ['current', 'missing'])
def test_native_form_labels_precede_each_control_without_changing_focus(monkeypatch, language, active):
    """Exercise the real constructor's sibling order, not sizer placement.

    MSAA labels these controls from the preceding native StaticText. This
    controlled construction regression is separate from actual NVDA evidence.
    """
    created = []

    class RecordedControl(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append((args[0] if args else None, self, kwargs.get('label')))

    monkeypatch.setattr(sys.modules[__name__], 'Control', RecordedControl)
    view, _ = native_dialog(monkeypatch, [N(id='current', name='Library')], active,
                            language=language)
    children = [(control, label) for parent, control, label in created if parent is view.window]
    fields = (
        (view.libraries_control, 'Libraries to search (Space selects)'),
        (view.query, 'Search query (Enter starts search)'),
        (view.retrieval, 'Retrieval method'),
        (view.ranking, 'Ranking for thematic and semantic search'),
        (view.presentation, 'Result presentation'),
        (view.limit, 'Maximum results per library'),
        (view.filters['author'], 'Author contains'),
        (view.filters['title'], 'Title contains'),
        (view.filters['language'], 'Language code (exact)'),
        (view.filters['edition'], 'Edition (exact)'),
        (view.results, 'Search results with library and verification status'),
        (view.details, 'Selected source details, excerpt and verification status'),
        (view.status, 'Search Center status'),
    )
    for control, label in fields:
        expected = module.search_caption(label, language)
        index = next(i for i, (child, _) in enumerate(children) if child is control)
        assert index > 0
        assert children[index - 1][1] == expected, label
        control.SetName.assert_called_once_with(expected)
    field_ids = {id(control) for control, _ in fields}
    assert [id(control) for control, _ in children if id(control) in field_ids] == [
        id(control) for control, _ in fields]
    if active == 'current':
        view.query.SetFocus.assert_called_once_with()
        view.libraries_control.SetFocus.assert_not_called()
    else:
        view.libraries_control.SetFocus.assert_called_once_with()
        view.query.SetFocus.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_ranking_choice_routes_only_ranked_modes_and_invalidates_old_results(monkeypatch, language):
    view, controller = native_dialog(monkeypatch, [N(id='current', name='Library')],
                                     'current', language=language)
    assert view.ranking.choices == tuple(module.search_caption(text, language) for text in
                                         ('Work diversity first', 'Relevance first'))
    assert view.ranking.GetSelection() == 0
    view.ranking.Enable.assert_called_with(False)
    view.retrieval.SetSelection(module.MODES.index('semantic'))
    view._retrieval_changed(None)
    view.ranking.Enable.assert_called_with(True)
    controller.options_changed.assert_called_once_with()
    view.ranking.SetSelection(1)
    view.ranking.Bind.call_args.args[1](None)
    assert controller.options_changed.call_count == 2
    view.query.GetValue.return_value = 'railway'
    view._search()
    options = controller.search_page.call_args.args[0]
    assert options.mode == 'semantic' and options.ranking == 'relevance'
    assert options.validate(paged=True) is options
    view.set_busy(True)
    view.ranking.Enable.assert_called_with(False)
    view.set_busy(False)
    view.ranking.Enable.assert_called_with(True)
    view.set_advanced_query('railway AND history')
    view.ranking.Enable.assert_called_with(False)
    view._search()
    assert controller.search_page.call_args.args[0].ranking == 'diverse'


@pytest.mark.parametrize('names', NAMES)
@pytest.mark.parametrize('reverse', [False, True])
def test_native_checklist_distinct_labels_preserve_checked_library_ids(monkeypatch, names, reverse):
    rows = [N(id=str(i), name=name) for i, name in enumerate(names)]
    if reverse:
        rows.reverse()
    view, controller = native_dialog(monkeypatch, rows, rows[-1].id)
    assert_distinct(rows, view.libraries_control.choices)
    assert view.libraries_control.checked == {len(rows) - 1}
    view.libraries_control.Check(0)
    view.query.GetValue.return_value = 'railway'
    view._search()
    options, = controller.search_page.call_args.args
    assert options.workspaces == tuple(row.id for i, row in enumerate(rows)
                                       if i in {0, len(rows) - 1})
    assert options.query == 'railway'


def controller_for(app, workspace, *, topic=None):
    frame = N(library=app, active=(workspace, topic), working=False, busy=False,
              _closing=False, cancel_event=Event(), draft='Retain this unsaved note.')

    def run_job(title, operation, done, failed):
        frame.working = True
        try:
            value = operation()
        except Exception as exc:
            frame.working = False
            failed(exc)
        else:
            frame.working = False
            done(value)

    frame.run_job = run_job
    view = Mock()
    view.selection.return_value = 0
    view.select.side_effect = lambda index: setattr(view.selection, 'return_value', index)
    dialogs = N(choose=Mock(return_value=1), text=Mock(return_value='A source note'), show=Mock())
    return SearchCenter(frame, view, dialogs=dialogs), view, frame, dialogs


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_controller_carries_ranking_through_continuation_and_announces_local_order(tmp_path, language):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source library')
    for key, raw in zip('abc', ('railway railway railway', 'railway railway', 'railway catalog')):
        app.add_text(workspace, 'Shared' if key != 'c' else 'Other', raw,
                     work_id='shared' if key != 'c' else 'other', edition_id=key, edition=key)
    controller, view, frame, _ = controller_for(app, workspace)
    frame.ui_language = language
    options = SearchOptions((workspace,), 'railway', mode='semantic', ranking='relevance',
                            limit_per_library=2)
    controller.search_page(options)
    assert [hit.result.edition_id for hit in controller.rows] == ['a', 'b']
    assert controller.search_options is options and controller.next_cursor
    assert controller.service.current.ranking == 'relevance'
    message = view.report.call_args.args[0]
    assert module.search_caption(
        ' Ranking: relevance first; editions of the same work may appear together.', language) in message
    assert ('local to each bounded source window' if language == 'en' else 'вікна') in message
    controller.next_page()
    assert [hit.result.edition_id for hit in controller.rows] == ['c']
    assert controller.service.current.ranking == 'relevance'
    assert controller.search_options is options and controller.next_cursor is None
    controller.options_changed()
    assert controller.rows == () and controller.search_options is None
    assert controller.service.current is None


@pytest.mark.parametrize('names', NAMES[:3] + (('Same', 'Same'),))
@pytest.mark.parametrize('reverse', [False, True])
def test_real_search_labels_counts_and_citations_identify_source_with_empty_group(tmp_path, names, reverse):
    app = LibraryApp(tmp_path / 'library')
    first = app.create_workspace(names[0])
    empty = app.create_workspace(names[0])
    second = app.create_workspace(names[1])
    for workspace, edition in ((first, 'First edition'), (second, 'Second edition')):
        app.add_text(workspace, 'Same title', 'Railway history.',
                     authors=('Same author',), edition=edition)
    ordered = (first, empty, second)
    if reverse:
        ordered = tuple(reversed(ordered))
    controller, view, frame, _ = controller_for(app, first)
    controller.search(SearchOptions(ordered, 'Railway'))
    assert len(controller.rows) == 2, view.report.call_args
    labels, = view.show_results.call_args.args
    assert len(set(map(spoken_key, labels))) == 2
    report = view.report.call_args.args[0]
    assert f'library {empty}; library only): 0' in report
    for index, (hit, label) in enumerate(zip(controller.rows, labels)):
        assert f'library {hit.workspace};' in label
        assert hit.result.edition in label
        assert label.startswith(f'{index + 1}. ')
        view.selection.return_value = index
        controller.copy('citation')
        view.copy_text.assert_called_with(hit.result.citation)
    assert frame.active == (first, None) and frame.draft == 'Retain this unsaved note.'
    assert tuple(hit.workspace for hit in controller.rows) == tuple(w for w in ordered if w != empty)


def test_repeated_page_results_and_missing_edition_have_distinct_rows(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Research')
    app.add_text(workspace, 'Title', 'Railway archives. Railway museums.', authors=('Author',))
    controller, view, _, _ = controller_for(app, workspace)
    controller.search(SearchOptions((workspace,), 'Railway'))
    assert len(controller.rows) == 2, view.report.call_args
    labels, = view.show_results.call_args.args
    assert len(set(labels)) == 2
    assert all('Unknown edition' in label for label in labels)
    assert labels[0].startswith('1. ') and labels[1].startswith('2. ')
    assert controller.rows[0].result.page == controller.rows[1].result.page


def test_real_save_uses_original_topic_id_after_label_disambiguation(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    current = app.create_workspace('Research')
    source = app.create_workspace('Research')
    app.create_topic(source, 'Café')
    app.create_topic(source, 'Cafe\u0301')
    app.add_text(source, 'Title', 'Railway history.', edition='First')
    controller, view, frame, dialogs = controller_for(app, current)
    controller.search(SearchOptions((current, source), 'Railway'))
    hit, = controller.rows
    original = app.topics(source)
    controller.save()
    labels = dialogs.choose.call_args.args[-1]
    assert len(set(map(spoken_key, labels))) == 2
    assert all(f'topic {topic.id}' in label for topic, label in zip(original, labels))
    assert app.evidence(source, original[0].id) == ()
    saved, = app.evidence(source, original[1].id)
    assert saved.anchor.identity.workspace == source
    assert saved.anchor.quote == hit.result.quote
    assert saved.note == 'A source note'
    assert frame.active == (current, None) and frame.draft == 'Retain this unsaved note.'


def test_unverified_result_never_gets_verified_label():
    hit = N(library_name='Research', result=N(title='Title', author='Author',
                page='p. 5', edition=None, verified=False))
    label = module.result_label(hit)
    assert 'Unknown edition' in label and 'Unverified extraction' in label



def _provider_modal_callback_boundary(*, accept_close):
    """Run the shipped callback against the documented MSW modal lifetime.

    Only keyboard/provider and event-loop boundaries are controlled. The actual
    NativeSearchCenter Escape and close handlers run; no native PASS is claimed.
    """
    import ast
    from pathlib import Path
    import traceback

    path = Path(__file__).with_name('native_federated_provider_smoke.py')
    source = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    run = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == 'run')
    callbacks = {node.name: node for node in ast.walk(run)
                 if isinstance(node, ast.FunctionDef) and node.name in ('scenario', 'watchdog')}
    assert set(callbacks) == {'scenario', 'watchdog'}

    state = N(modal=True, exit_requested=False, callback_active=False, owner_enabled=False)
    codes = []
    report = {'checks': [], 'keyboard_events': []}
    failures = []
    wx = N(WXK_RETURN=13, WXK_TAB=9, WXK_ESCAPE=27, MOD_NONE=0, MOD_SHIFT=4, ID_CANCEL=5101)
    view = NativeSearchCenter.__new__(NativeSearchCenter)
    view.wx = wx
    view._window_alive = True
    view.controller = N(running=False, request_close=Mock(return_value=accept_close))
    for name in ('query', 'results', 'details', 'status', 'close_button'):
        setattr(view, name, N())
    view.status.GetValue = lambda: 'Enter a search query.'
    focus = [view.query]
    wx.Window = N(FindFocus=lambda: focus[0])

    def end_modal(code):
        assert state.modal
        assert code == wx.ID_CANCEL
        state.exit_requested = True
        codes.append(code)
        # wx/msw/dialog.h IsModal tests m_modalData, whose tied lifetime ends
        # only when ShowModal returns, not when EndModal requests ExitLoop.

    view.window = N(GetHandle=lambda: 77, IsModal=lambda: state.modal, EndModal=end_modal)
    tab_targets = iter(((wx.MOD_SHIFT, view.details), (wx.MOD_SHIFT, view.results),
                        (wx.MOD_NONE, view.details), (wx.MOD_NONE, view.status),
                        (wx.MOD_NONE, view.close_button)))

    def press(key, modifiers=0):
        report['keyboard_events'].append({'key': key, 'modifiers': modifiers})
        if key == wx.WXK_RETURN:
            focus[0] = view.status
        elif key == wx.WXK_TAB:
            expected_modifiers, destination = next(tab_targets)
            assert modifiers == expected_modifiers
            focus[0] = destination
        elif key == wx.WXK_ESCAPE:
            view._key(N(GetKeyCode=lambda: key))
        else:
            raise AssertionError('Unexpected native-key boundary.')

    def pump(predicate):
        if report['keyboard_events'] and report['keyboard_events'][-1]['key'] == wx.WXK_ESCAPE:
            raise TimeoutError('A callback cannot wait for its own outer ShowModal to return.')
        assert predicate()

    def checked(message, condition):
        assert condition, message
        report['checks'].append(message)

    namespace = dict(view=view, wx=wx, report=report, failures=failures,
                     names={'initial': 'Initial status', 'error': 'Enter a search query.'},
                     foreground=lambda: 77, pump=pump, press=press, checked=checked,
                     observe_state=Mock(), traceback=traceback)
    code = ast.Module(body=[callbacks['scenario'], callbacks['watchdog']], type_ignores=[])
    exec(compile(code, str(path), 'exec'), namespace)

    def run_callback():
        state.callback_active = True
        try:
            namespace['scenario']()
        finally:
            state.callback_active = False

    def unwind_modal():
        assert not state.callback_active
        assert state.exit_requested
        state.modal = False
        state.owner_enabled = True

    return N(state=state, view=view, codes=codes, report=report, failures=failures,
             run_callback=run_callback, watchdog=namespace['watchdog'], unwind_modal=unwind_modal)


def test_native_provider_escape_callback_returns_before_msw_modal_unwind():
    boundary = _provider_modal_callback_boundary(accept_close=True)
    boundary.run_callback()
    assert boundary.failures == []
    boundary.view.controller.request_close.assert_called_once_with()
    assert boundary.codes == [boundary.view.wx.ID_CANCEL]
    assert boundary.report['keyboard_events'][-1] == {'key': 27, 'modifiers': 0}
    assert boundary.state.modal and boundary.state.exit_requested
    assert not boundary.state.owner_enabled
    boundary.unwind_modal()
    assert not boundary.state.modal and boundary.state.owner_enabled


def test_native_provider_refused_escape_remains_failed_when_watchdog_cleans_up():
    boundary = _provider_modal_callback_boundary(accept_close=False)
    boundary.run_callback()
    assert boundary.failures == []
    boundary.view.controller.request_close.assert_called_once_with()
    assert boundary.codes == [] and not boundary.state.exit_requested
    assert boundary.state.modal and not boundary.state.owner_enabled
    boundary.watchdog()
    assert boundary.failures == ['The real Search Center modal exceeded its deadline.']
    assert boundary.codes == [boundary.view.wx.ID_CANCEL]
    boundary.unwind_modal()
    assert boundary.failures  # Cleanup cannot turn refusal into acceptance.

@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_checklist_accessible_roles_and_root_fallback(monkeypatch, language):
    view, _ = native_dialog(monkeypatch, [N(id='first', name='One'), N(id='second', name='Two')],
                            'first', language=language, platform='__WXMSW__')
    wx, control = view.wx, view.libraries_control
    provider = view._libraries_accessible
    assert isinstance(provider, wx.Accessible) and provider.window is control
    control.SetAccessible.assert_called_once_with(provider)
    assert provider.GetRole(0) == (wx.ACC_OK, wx.ROLE_SYSTEM_LIST)
    assert provider.GetState(0) == (wx.ACC_NOT_IMPLEMENTED, 0)
    for child_id in (1, 2):
        assert provider.GetRole(child_id) == (wx.ACC_OK, wx.ROLE_SYSTEM_CHECKBUTTON)
    control.SetName.assert_called_once_with(
        module.search_caption('Libraries to search (Space selects)', language))
    assert control.checked == {0}
    wx.Accessible.NotifyEvent.assert_not_called()


def test_native_checklist_accessible_checked_state_is_not_row_selection(monkeypatch):
    view, _ = native_dialog(monkeypatch, [N(id='first', name='One'), N(id='second', name='Two')],
                            'first', platform='__WXMSW__')
    wx, control, provider = view.wx, view.libraries_control, view._libraries_accessible
    control.SetSelection(1)
    control.HasFocus.return_value = True
    common = wx.ACC_STATE_SYSTEM_SELECTABLE | wx.ACC_STATE_SYSTEM_FOCUSABLE
    assert provider.GetState(1) == (wx.ACC_OK, common | wx.ACC_STATE_SYSTEM_CHECKED)
    assert provider.GetState(2) == (
        wx.ACC_OK, common | wx.ACC_STATE_SYSTEM_SELECTED | wx.ACC_STATE_SYSTEM_FOCUSED)
    # Re-read real control state on every query; neither checked state nor the
    # focused row is inferred from the previous accessibility observation.
    control.Check(0, False)
    control.Check(1, True)
    control.SetSelection(0)
    assert provider.GetState(1) == (
        wx.ACC_OK, common | wx.ACC_STATE_SYSTEM_SELECTED | wx.ACC_STATE_SYSTEM_FOCUSED)
    assert provider.GetState(2) == (wx.ACC_OK, common | wx.ACC_STATE_SYSTEM_CHECKED)
    # The actual Windows initial focus event can identify an unselected item.
    control.GetSelection.return_value = -1
    control.caret_index = 1
    assert provider.GetState(1) == (wx.ACC_OK, common)
    assert provider.GetState(2) == (
        wx.ACC_OK, common | wx.ACC_STATE_SYSTEM_CHECKED | wx.ACC_STATE_SYSTEM_FOCUSED)
    control.caret_index = -1
    assert all(not provider.GetState(child_id)[1] & wx.ACC_STATE_SYSTEM_FOCUSED
               for child_id in (1, 2))


@pytest.mark.parametrize('enabled,shown,focusable,focused', [
    (True, True, True, True), (False, True, False, False),
    (True, False, False, False), (True, True, True, False),
])
def test_native_checklist_accessible_availability_and_focus(
        monkeypatch, enabled, shown, focusable, focused):
    view, _ = native_dialog(monkeypatch, [N(id='only', name='Library')], 'only',
                            platform='__WXMSW__')
    wx, control = view.wx, view.libraries_control
    control.SetSelection(0)
    control.IsEnabled.return_value = enabled
    control.IsShownOnScreen.return_value = shown
    control.IsFocusable.return_value = focusable
    control.HasFocus.return_value = focused
    expected = wx.ACC_STATE_SYSTEM_SELECTABLE | wx.ACC_STATE_SYSTEM_SELECTED | wx.ACC_STATE_SYSTEM_CHECKED
    for include, bit in (
        (not enabled, wx.ACC_STATE_SYSTEM_UNAVAILABLE),
        (not shown, wx.ACC_STATE_SYSTEM_INVISIBLE),
        (focusable, wx.ACC_STATE_SYSTEM_FOCUSABLE),
        (focused, wx.ACC_STATE_SYSTEM_FOCUSED),
    ):
        if include:
            expected |= bit
    assert view._libraries_accessible.GetState(1) == (wx.ACC_OK, expected)


@pytest.mark.parametrize('child_id', [-1, 3, True])
def test_native_checklist_accessible_rejects_invalid_child_ids(monkeypatch, child_id):
    view, _ = native_dialog(monkeypatch, [N(id='first', name='One'), N(id='second', name='Two')],
                            'first', platform='__WXMSW__')
    wx, control, provider = view.wx, view.libraries_control, view._libraries_accessible
    assert provider.GetRole(child_id) == (wx.ACC_INVALID_ARG, wx.ROLE_NONE)
    assert provider.GetState(child_id) == (wx.ACC_INVALID_ARG, 0)
    control.IsChecked.assert_not_called()
    control.IsSelected.assert_not_called()


@pytest.mark.parametrize('checked', [False, True])
def test_native_checklist_notifies_actual_state_after_withdrawing_results(monkeypatch, checked):
    view, controller = native_dialog(
        monkeypatch, [N(id='first', name='One'), N(id='second', name='Two')],
        'first', platform='__WXMSW__')
    wx, control, provider = view.wx, view.libraries_control, view._libraries_accessible
    control.SetSelection(1)
    control.HasFocus.return_value = True
    # The native control has already performed its keyboard/mouse transition
    # before emitting EVT_CHECKLISTBOX. The handler must not toggle it again.
    control.Check(1, checked)
    before_checks = control.Check.call_count
    events = []
    controller.options_changed.side_effect = lambda: events.append(('withdraw', control.IsChecked(1)))
    wx.Accessible.NotifyEvent.side_effect = lambda *args: events.append(
        ('notify', args, provider.GetState(2)))
    event_type, handler = control.Bind.call_args.args
    assert event_type == wx.EVT_CHECKLISTBOX
    handler(N(GetInt=lambda: 1))
    controller.options_changed.assert_called_once_with()
    wx.Accessible.NotifyEvent.assert_called_once_with(
        wx.ACC_EVENT_OBJECT_STATECHANGE, control, wx.OBJID_CLIENT, 2)
    assert events[0] == ('withdraw', checked) and events[1][0] == 'notify'
    assert bool(events[1][2][1] & wx.ACC_STATE_SYSTEM_CHECKED) is checked
    assert control.Check.call_count == before_checks
    assert control.GetSelection() == 1 and control.HasFocus()
    control.SetFocus.assert_not_called()
    view.query.GetValue.return_value = 'railway'
    view._search()
    options, = controller.search_page.call_args.args
    assert options.workspaces == (('first', 'second') if checked else ('first',))


@pytest.mark.parametrize('index', [-1, 2])
def test_native_checklist_does_not_notify_an_invalid_event_item(monkeypatch, index):
    view, controller = native_dialog(
        monkeypatch, [N(id='first', name='One'), N(id='second', name='Two')],
        'first', platform='__WXMSW__')
    view._libraries_changed(N(GetInt=lambda: index))
    controller.options_changed.assert_called_once_with()
    view.wx.Accessible.NotifyEvent.assert_not_called()


@pytest.mark.parametrize('platform', ['__WXGTK__', '__WXMAC__'])
def test_native_checklist_other_platforms_keep_their_existing_native_provider(monkeypatch, platform):
    view, controller = native_dialog(monkeypatch, [N(id='only', name='Library')], 'only',
                                     platform=platform)
    assert view._libraries_accessible is None and not hasattr(view.wx, 'Accessible')
    view.libraries_control.SetAccessible.assert_not_called()
    view._libraries_changed(N())
    controller.options_changed.assert_called_once_with()
    assert view.libraries_control.checked == {0}


def test_native_listbox_caret_reader_binds_pointer_sized_owned_window_query(monkeypatch):
    import ctypes
    send = Mock(side_effect=[1, 0, -1, 2])
    library = N(SendMessageW=send)
    loader = Mock(return_value=library)
    monkeypatch.setattr(ctypes, 'WinDLL', loader, raising=False)
    handle = (1 << 40) + 0x1234
    control = N(GetHandle=lambda: handle, GetCount=lambda: 2)
    read = module._listbox_caret_reader(control)
    assert [read() for _ in range(4)] == [1, 0, None, None]
    loader.assert_called_once_with('user32', use_last_error=True)
    assert send.argtypes == (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
    assert send.restype is ctypes.c_ssize_t
    assert [entry.args for entry in send.call_args_list] == [(handle, 0x019F, 0, 0)] * 4


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('prefix', ['', 'Semantic model unavailable; using lexical thematic search. '])
def test_partial_question_match_is_visible_in_federated_details(language, prefix):
    from carr_library.search.question_terms import QUESTION_FALLBACK_REASON
    row = N(workspace='w', verified=True, title='Source', author='Author',
            edition='1', page='1', quote='railway bridge', citation='Exact citation',
            reason=prefix + QUESTION_FALLBACK_REASON)
    details = module.result_details(N(result=row, library_name='Library'), language)
    assert row.quote in details and row.citation in details
    assert ('частковий збіг' if language == 'uk' else 'partial terms') in details
    if prefix:
        assert ('модель недоступна' if language == 'uk' else prefix) in details
