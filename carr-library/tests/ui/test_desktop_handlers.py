"""Headless desktop event protocols; these are not native Windows/NVDA tests."""
import ast
from concurrent.futures import Future
from contextlib import contextmanager
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor, format_citation
from carr_library.application import LibraryApp
from carr_library.catalog.read_views import active_collections
from carr_library.reader.context import open_context
from carr_library.research.topic_tree import TopicTree
from carr_library.research.anchored_export import SavedEvidence
from carr_library.research.topic_search import TopicHit
from carr_library.ui.search_model import Hit, SearchModel
from carr_library.ui.scope_bindings import ScopeServices, scope_labels
from carr_library.extract.document_formats import file_dialog_wildcard, supported_formats_text


class BaseFrame:
    def on_close(self,event):
        event.Skip()

    def refresh_scopes(self,event=None):
        pass


@pytest.fixture
def classes():
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/desktop_app.py'
    parsed = ast.parse(source.read_text(encoding='utf-8'))
    nodes = [node for node in parsed.body if isinstance(node,(ast.ClassDef,ast.FunctionDef)) and
             node.name in {'DesktopFrame','DesktopSearchPanel','format_topic_results'}]
    queued = []
    chooser = Mock()
    chooser.ShowModal.return_value = 1
    chooser.GetSelection.return_value = 0
    wx = SimpleNamespace(CallAfter=queued.append,YES=1,ID_OK=1,YES_NO=2,NO_DEFAULT=4,ICON_QUESTION=8,
                         SingleChoiceDialog=Mock(return_value=chooser),
                         MessageBox=Mock(return_value=0),TheClipboard=Mock(),TextDataObject=lambda value:value)
    env = dict(wx=wx,WorkspaceFrame=BaseFrame,PagedSearchPanel=object,Hit=Hit,
               __name__='carr_library.ui._handler_probe',__package__='carr_library.ui',
               format_citation=format_citation,Path=Path,LibraryApp=Mock(),
               file_dialog_wildcard=file_dialog_wildcard,supported_formats_text=supported_formats_text,
               contextmanager=contextmanager,TopicTree=TopicTree,open_context=open_context,
               ScopeServices=ScopeServices,scope_labels=scope_labels,active_collections=active_collections,
               text_dialog=Mock(return_value='Reviewer'),show_text=Mock(),show_page_context=Mock(),metadata_dialog=Mock(),
               show_acquisition_dialog=Mock())
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec'),env)
    return env,queued


def frame(classes):
    env,queued = classes
    value = object.__new__(env['DesktopFrame'])
    value.working = value.busy = value._closing = False
    value.cancel_event = threading.Event()
    value.cancel_button,value.choice,value.book = Mock(),Mock(),Mock()
    value.menu_bar = Mock()
    value.menu_bar.GetMenuCount.return_value = 3
    value.report = Mock()
    value.executor = Mock()
    return value


def close_event(can_veto):
    event = SimpleNamespace(veto=False,skipped=False)
    event.CanVeto = lambda: can_veto
    event.GetVeto = lambda: event.veto
    event.Veto = lambda: setattr(event,'veto',True)
    event.Skip = lambda: setattr(event,'skipped',True)
    return event


def panel(classes):
    env,_ = classes
    value = object.__new__(env['DesktopSearchPanel'])
    value.frame = SimpleNamespace(working=False,report=Mock(),run_job=Mock(),library=Mock(),cancel_event=threading.Event())
    value.bound_library = value.frame.library
    value.model = SearchModel()
    value.model.set_workspace('a')
    value.bound_workspace,value.bound_topic = 'a',None
    hit = Hit('a','hit','revision','Title','Author','first','Segment 1','Exact','Citation')
    value.model.replace('a',(hit,))
    value.results = {'hit':hit}
    value._context_epoch = 1
    value.query,value.retrieval,value.result_mode,value.collection = Mock(),Mock(),Mock(),Mock()
    value.query.GetValue.return_value = 'Exact'
    value.retrieval.GetSelection.return_value = 0
    value.result_mode.GetSelection.return_value = 0
    value.collection.GetSelection.return_value = 0
    value.collection_ids = [None]
    value.filters = {}
    value.grid,value.details,value.status = Mock(),Mock(),Mock()
    value._load_context,value._refresh_details = Mock(),Mock()
    value.verified_copy_service = Mock(return_value=hit.quote)
    value.selected = lambda: hit
    return value


def test_combined_menus_keep_import_and_academic_actions_without_shortcut_collision(classes, monkeypatch):
    env, _ = classes
    value = frame(classes)
    value.host, value.layout, value.Bind, value.SetMenuBar = Mock(), Mock(), Mock(), Mock()
    value.GetMenuBar = lambda: value.menu_bar
    menus = {}

    class Menu:
        def __init__(self):
            self.items = []

        def Append(self, identity, title):
            item = SimpleNamespace(title=title)
            self.items.append(item)
            return item

    env['wx'].Menu = Menu
    env['wx'].MenuBar = lambda: SimpleNamespace(
        Append=lambda menu, label: menus.update({label: menu}),
        FindMenu=lambda title: next((index for index, label in enumerate(menus)
                                    if label.replace('&', '') == title), -1),
        GetMenu=lambda index: tuple(menus.values())[index])
    env['wx'].Button = Mock(return_value=Mock())
    env['wx'].ID_ANY, env['wx'].ALL = -1, 1
    env['wx'].EVT_MENU, env['wx'].EVT_BUTTON = 'menu', 'button'
    installers = {name: Mock() for name in (
        'install_research_actions', 'install_source_review_actions', 'install_academic_actions',
        'install_reading_desk_actions', 'install_ebook_actions', 'install_catalog_insights_actions',
        'install_federated_search_actions', 'install_query_manager_actions',
        'install_academic_comparison_actions', 'install_assistant_actions',
        'install_portable_sync_actions', 'install_incremental_backup', 'install_language_actions', 'install_translation_actions',
        'install_conversion_actions', 'install_transcription_actions',
        'install_engine_settings_actions', 'install_operations_actions', 'install_reading_import_actions',
        'install_trust_actions', 'install_recording_actions', 'install_book_batch_actions',
        'install_media_overlay_actions', 'install_media_actions')}
    env.update(installers)
    from carr_library.ui.audio_studio import install_audio_studio_actions
    from carr_library.ui.api_connections import install_api_connection_actions
    env.update(install_audio_studio_actions=install_audio_studio_actions,
               install_api_connection_actions=install_api_connection_actions)
    monkeypatch.setitem(sys.modules, 'wx', env['wx'])
    ebook = Mock()
    monkeypatch.setitem(sys.modules, 'carr_library.ui.ebook_reader',
                        SimpleNamespace(install_ebook_reader=ebook))
    from carr_library.ui import word_citations
    review_word = Mock()
    monkeypatch.setattr(word_citations, 'show_word_citations', review_word)
    value._menus()

    labels = [item.title for menu in menus.values() for item in menu.items]
    shortcuts = [label.split('\t', 1)[1].casefold() for label in labels if '\t' in label]
    assert len(shortcuts) == len(set(shortcuts))
    mnemonics = [name[name.index('&')+1].casefold() for name in menus if '&' in name]
    assert len(mnemonics) == len(set(mnemonics))
    assert 'Open Audio Studio...\tCtrl+Alt+A' in labels
    assert 'AI and API &connections...' in labels
    assert 'Academic library...\tCtrl+Shift+B' in labels
    assert [item.title for item in menus['&Academic'].items].count('Review citations in open Word...') == 1
    assert 'DOI lookup and open-access sources...' in labels
    assert 'Document formats' in labels
    assert 'Import Center: files, folders and queues' in labels
    for handler in (value.import_center, value.open_academic_library, value.export_topic):
        assert any(call.args[1] == handler for call in value.Bind.call_args_list)
    for installer in (*installers.values(), ebook):
        installer.assert_called_once_with(value)
    env['show_acquisition_dialog'].assert_not_called()
    handlers = {call.args[2].title: call.args[1] for call in value.Bind.call_args_list
                if call.args[0] == env['wx'].EVT_MENU}
    review_word.assert_not_called()
    handlers['Review citations in open Word...'](None)
    review_word.assert_called_once_with(value)
    handlers['Document formats'](None)
    assert env['show_text'].call_args.args == (value, 'Document formats', supported_formats_text())
    env['show_acquisition_dialog'].assert_not_called()
    handlers['DOI lookup and open-access sources...'](None)
    env['show_acquisition_dialog'].assert_called_once_with(value)
    value.help(None)
    guide = env['show_text'].call_args.args[2]
    assert 'Alt+A for Academic' in guide and 'Alt+B for Bibliography' in guide
    assert 'Library, Import Center' in guide
    assert 'Ctrl+Shift+B opens Import Center' not in guide
    assert 'Ctrl+Alt+F opens Research Search Center' in guide
    assert 'Ctrl+Alt+Q opens the advanced query builder' in guide
    assert 'Ctrl+Shift+F searches saved quotations and notes' in guide


def test_repeated_enter_does_not_clear_an_active_search(classes):
    p = panel(classes)
    p.frame.working = True
    before = p.model.hits
    p.on_search(None)
    assert p.model.hits == before
    assert tuple(p.results) == ('hit',)
    assert p._context_epoch == 1
    p.grid.refresh.assert_not_called()
    p.frame.run_job.assert_not_called()


def test_actual_menu_installers_compose_before_keyboard_inventory(classes, monkeypatch, tmp_path):
    """Execute every installer; this headless protocol is not native wx proof."""
    import importlib
    from itertools import count
    from carr_library.ui.productivity import install_productivity_actions, collect_commands

    identifiers = count(1)

    class Item:
        def __init__(self, label):
            self.label, self.identity = label, next(identifiers)
        def IsSeparator(self):
            return self.label is None
        def GetId(self):
            return self.identity
        def GetItemLabel(self):
            return self.label
        def SetItemLabel(self, label):
            self.label = label
        def GetSubMenu(self):
            return None

    class Menu:
        def __init__(self):
            self.items = []
        def Append(self, identity, label):
            item = Item(label)
            self.items.append(item)
            return item
        def AppendSeparator(self):
            self.items.append(Item(None))
        def GetMenuItems(self):
            return tuple(self.items)
        def Delete(self, identity):
            self.items = [item for item in self.items if item.GetId() != identity]

    class MenuBar:
        def __init__(self):
            self.menus = []
        def Append(self, menu, label):
            self.menus.append((label, menu))
        def Insert(self, index, menu, label):
            self.menus.insert(index, (label, menu))
        def GetMenu(self, index):
            return self.menus[index][1]
        def GetMenuLabel(self, index):
            return self.menus[index][0]
        def GetMenuCount(self):
            return len(self.menus)
        def FindMenu(self, title):
            return next((i for i, (label, _) in enumerate(self.menus)
                         if label.replace('&', '') == title), -1)

    env, _ = classes
    wx = env['wx']
    wx.Menu, wx.MenuBar, wx.Dialog, wx.Button = Menu, MenuBar, object, Mock(return_value=Mock())
    wx.ID_ANY, wx.ALL, wx.EVT_MENU, wx.EVT_BUTTON = -1, 1, 'menu', 'button'
    wx.NOT_FOUND = -1
    monkeypatch.setitem(sys.modules, 'wx', wx)
    existing_modules = set(sys.modules)
    try:
        for name in ('research_actions', 'source_review', 'academic_actions',
                     'reading_desk', 'ebook_actions', 'catalog_insights_actions',
                     'federated_search', 'query_manager', 'academic_tools'):
            module = importlib.import_module('carr_library.ui.' + name)
            if hasattr(module, 'wx'):
                monkeypatch.setattr(module, 'wx', wx)
            original = 'install_academic_actions' if name == 'academic_tools' else 'install_' + name
            alias = 'install_academic_comparison_actions' if name == 'academic_tools' else original
            # Reading uses its full action suffix; other names already include it.
            if name == 'reading_desk':
                original = alias = 'install_reading_desk_actions'
            elif name in ('source_review', 'federated_search', 'query_manager'):
                original = alias = 'install_' + name + '_actions'
            env[alias] = getattr(module, original)
        # Audio/API work is assembled independently. When those hooks are in
        # the real desktop, include their real installers in this same inventory.
        menu_globals = env['DesktopFrame']._menus.__code__.co_names
        for module_name, action_name in (
                ('audio_studio', 'install_audio_studio_actions'),
                ('book_batch_dialog', 'install_book_batch_actions'),
                ('recording_dialog', 'install_recording_actions'),
                ('media_overlay_dialog', 'install_media_overlay_actions'),
                ('media_conversion', 'install_media_actions'),
                ('api_connections', 'install_api_connection_actions'),
                ('assistant_dialog', 'install_assistant_actions'),
                ('portable_sync', 'install_portable_sync_actions'),
                ('incremental_backup_dialog', 'install_incremental_backup'),
                ('language_matrix', 'install_language_actions'),
                ('translation_dialog', 'install_translation_actions'),
                ('document_conversion', 'install_conversion_actions'),
                ('transcription_dialog', 'install_transcription_actions'),
                ('engine_settings', 'install_engine_settings_actions'),
                ('operations_dialog', 'install_operations_actions'),
                ('reading_import', 'install_reading_import_actions'),
                ('trust_status', 'install_trust_actions')):
            if action_name in menu_globals:
                module = importlib.import_module('carr_library.ui.' + module_name)
                if hasattr(module, 'wx'):
                    monkeypatch.setattr(module, 'wx', wx)
                env[action_name] = getattr(module, action_name)
        value = frame(classes)
        value.library = SimpleNamespace(root=tmp_path)
        value.host, value.layout = Mock(), Mock()
        value.Bind, value.Unbind, value.SetMenuBar = Mock(), Mock(), Mock()
        value.GetMenuBar = lambda: value.menu_bar
        value._menus()
        keyboard = install_productivity_actions(value)
        current = collect_commands(value.menu_bar)
        bindings = {item.command.identity: item.command.shortcut for item in current}
        registered_items = {binding.item.GetId() for binding in keyboard.bindings.values()}
        assert all(binding.item.GetId() in registered_items for binding in current
                   if binding.command.configurable)
        required = {
            'File/Save current changes': 'Ctrl+S',
            'File/Save all changes': 'Ctrl+Shift+S',
            'Research/Build advanced query': 'Ctrl+Alt+Q',
            'Research/Research Search Center': 'Ctrl+Alt+F',
            'Academic/Compare sources in active topic': 'Ctrl+Alt+M',
            'Academic/Academic library': 'Ctrl+Shift+B',
            'Academic/Review citations in open Word': '',
            'Reading/Read selected book': 'Ctrl+R',
            'Library/Read EPUB book': 'Ctrl+Shift+R',
        }
        assert all(bindings.get(name) == shortcut for name, shortcut in required.items())
        assert 'File/Open saved reading copy' in bindings
        assert 'library.portable_snapshots' in keyboard.bindings
        assert 'audio.language_evidence' in keyboard.bindings
        assert 'engines.local' in keyboard.bindings
        assert 'operations.tasks' in keyboard.bindings
        assert 'reading.import_legacy_copy' in keyboard.bindings
        assert 'reading.open_legacy_history' in keyboard.bindings
        assert 'transcription.local' in keyboard.bindings
        assert 'delivery.trust_status' in keyboard.bindings
        assert 'audio.book-batch' in keyboard.bindings
        assert 'audio.recording' in keyboard.bindings
        assert 'reading.publication' in keyboard.bindings
        assert 'conversion.audio' in keyboard.bindings
        assert 'library.incremental_backup' in keyboard.bindings
        # Re-installing a module cannot duplicate its native item or semantic ID.
        trust_module = importlib.import_module('carr_library.ui.trust_status')
        before = len(collect_commands(value.menu_bar))
        trust_module.install_trust_actions(value)
        assert len(collect_commands(value.menu_bar)) == before
        assert 'Options/Keyboard shortcuts' in bindings
        assert value.menu_bar.GetMenuLabel(0) == '&File'
        shortcuts = [shortcut.casefold() for shortcut in bindings.values() if shortcut]
        assert len(shortcuts) == len(set(shortcuts))
        assert keyboard.load_notice == ''
        assert sum(value.menu_bar.GetMenuLabel(i) == '&Options'
                   for i in range(value.menu_bar.GetMenuCount())) == 1
        assert not hasattr(value, 'keyboard_actions')
    finally:
        # Native modules imported under this temporary headless wx adapter must
        # not remain cached for later genuine native probes or other tests.
        for name in set(sys.modules) - existing_modules:
            if name.startswith('carr_library.ui.'):
                sys.modules.pop(name, None)


def test_async_result_cannot_repopulate_changed_scope(classes):
    p = panel(classes)
    p.on_search(None)
    done = p.frame.run_job.call_args.args[2]
    p.model.set_workspace('b')
    p._context_epoch += 1
    done([SimpleNamespace(workspace='a',ref='stale')])
    assert p.model.hits == ()
    assert p.results == {}


def test_refresh_collections_clears_revoked_results_and_keeps_explicit_scope(classes):
    p = panel(classes)
    p.collection_ids = [None,'gone']
    p.collection.GetSelection.return_value = 1
    p.frame.library.collections.return_value = [('new','Current collection')]
    p.refresh_collections()
    assert p.collection_ids == [None,'new']
    p.collection.SetSelection.assert_called_once_with(0)
    assert p.model.hits == ()
    assert p.results == {}
    assert 'no longer available' in p.status.ChangeValue.call_args.args[0]


def test_job_disables_mutable_controls_and_restores_them_on_completion(classes):
    f = frame(classes)
    future = Future()
    f.executor.submit.return_value = future
    done = Mock()
    f.run_job('Search',lambda: (),done)
    assert f.working and f.busy
    f.book.Disable.assert_called_once()
    f.choice.Disable.assert_called_once()
    future.set_result(('result',))
    assert len(classes[1]) == 1
    classes[1].pop()()
    assert not f.working and not f.busy
    f.book.Enable.assert_called_once()
    f.choice.Enable.assert_called_once()
    done.assert_called_once_with(('result',))


def test_failed_submit_does_not_leave_application_disabled(classes):
    f = frame(classes)
    f.executor.submit.side_effect = RuntimeError('unavailable')
    f.run_job('Search',lambda: ())
    assert not f.working and not f.busy
    f.choice.Enable.assert_called_once()
    assert 'could not start' in f.report.call_args.args[0]


def test_running_job_vetoes_normal_close(classes):
    f = frame(classes)
    f.working = True
    event = close_event(True)
    f.on_close(event)
    assert event.veto and not event.skipped
    assert not f._closing
    f.executor.shutdown.assert_not_called()


@pytest.mark.parametrize('already_queued',[False,True])
def test_forced_close_blocks_late_ui_callbacks(classes,already_queued):
    f = frame(classes)
    future = Future()
    f.executor.submit.return_value = future
    done = Mock()
    f.run_job('Import',lambda: (),done)
    if already_queued:
        future.set_result('finished')
    f.on_close(close_event(False))
    assert f._closing and f.cancel_event.is_set()
    f.report.reset_mock()
    if not already_queued:
        future.set_result('finished')
    for callback in classes[1]:
        callback()
    done.assert_not_called()
    f.report.assert_not_called()


def test_saved_query_results_use_human_readable_source_and_notes(classes):
    anchor = make_anchor(Identity('a','ed','a'*64,'r'),Locator('logical_segment',1),
                         'Exact original text',0,5,Metadata('Author','Title'),text_verified=True)
    row = SavedEvidence('topic','item',anchor,'My distinct commentary')
    output = classes[0]['format_topic_results']((TopicHit(row,'note'),))
    assert 'Match in research note' in output
    assert 'Exact quotation:\n\nExact' in output
    assert 'Research note:\n\nMy distinct commentary' in output
    assert 'Author, Title' in output
    assert 'Identity(' not in output and 'Anchor(' not in output and 'raw_sha256' not in output


def test_pdf_review_delegates_to_the_source_review_controller(classes):
    p = panel(classes)
    p.frame.source_review_actions = SimpleNamespace(review=Mock())
    event = object()
    p.review_selected(event)
    p.frame.source_review_actions.review.assert_called_once_with(event)
    p.frame.library.preview.assert_not_called()
    p.frame.library.review_pdf_page.assert_not_called()
    p.frame.run_job.assert_not_called()


def test_unverified_preview_keeps_the_bound_topic_authorization(classes):
    p = panel(classes)
    p.bound_topic = 'research'
    p.results['hit'] = SimpleNamespace(verified=False)
    p.on_more(None)
    p.frame.library.preview.assert_not_called()
    _,operation,done = p.frame.run_job.call_args.args
    done(operation())
    p.frame.library.preview.assert_called_once_with('a','hit','revision',authorized_topic='research')


def test_save_quotation_keeps_the_bound_topic_authorization(classes):
    p = panel(classes)
    p.bound_topic = 'research'
    p.frame.active = ('a','research')
    p.frame.evidence = None
    p.frame.library.topics.return_value = (SimpleNamespace(id='research',name='Research'),)
    p.save_selected(None)
    p.frame.library.save_hit.assert_not_called()
    p.frame.run_job.call_args.args[1]()
    p.frame.library.save_hit.assert_called_once_with('a','research','hit','revision',
        authorized_topic='research',cancelled=p.frame.cancel_event.is_set)


@pytest.mark.parametrize('generated_name_collision', [False, True])
def test_save_quotation_distinguishes_same_name_topics_without_retargeting(classes, generated_name_collision):
    p = panel(classes)
    p.frame.active = ('a', None)
    p.frame.evidence = None
    topics = [SimpleNamespace(id='first', name='History'), SimpleNamespace(id='second', name='History')]
    if generated_name_collision:
        topics.append(SimpleNamespace(id='third', name='History (library a; topic first)'))
    p.frame.library.topics.return_value = tuple(topics)
    chooser = classes[0]['wx'].SingleChoiceDialog
    chooser.return_value.GetSelection.return_value = 1

    p.save_selected(None)

    labels = chooser.call_args.args[3]
    assert len(labels) == len(set(labels)) == len(topics)
    p.frame.run_job.call_args.args[1]()
    p.frame.library.save_hit.assert_called_once_with('a', 'second', 'hit', 'revision',
        authorized_topic=None, cancelled=p.frame.cancel_event.is_set)
    chooser.return_value.Destroy.assert_called_once()


def test_save_quotation_cancel_does_not_save_or_start_job(classes):
    p = panel(classes)
    p.frame.active = ('a', None)
    p.frame.library.topics.return_value = (SimpleNamespace(id='first', name='History'),)
    chooser = classes[0]['wx'].SingleChoiceDialog
    chooser.return_value.ShowModal.return_value = 0

    p.save_selected(None)

    p.frame.run_job.assert_not_called()
    p.frame.library.save_hit.assert_not_called()
    chooser.return_value.Destroy.assert_called_once()


@pytest.mark.parametrize('selection', [-1, 2])
def test_save_quotation_rejects_missing_or_invalid_topic_choice(classes, selection):
    p = panel(classes)
    p.frame.active = ('a', None)
    p.frame.library.topics.return_value = (SimpleNamespace(id='first', name='History'),)
    chooser = classes[0]['wx'].SingleChoiceDialog
    chooser.return_value.GetSelection.return_value = selection

    p.save_selected(None)

    p.frame.run_job.assert_not_called()
    p.frame.library.save_hit.assert_not_called()
    assert 'Quotation not saved' in p.status.ChangeValue.call_args.args[0]
    p.status.SetFocus.assert_called_once()
    chooser.return_value.Destroy.assert_called_once()


def test_verified_context_loads_in_job_before_opening_page_dialog(classes):
    p = panel(classes)
    p.results['hit'] = SimpleNamespace(verified=True)
    p.on_more(None)
    p._load_context.assert_not_called()
    classes[0]['show_page_context'].assert_not_called()
    _,load,display = p.frame.run_job.call_args.args
    context = load()
    p._load_context.assert_called_once_with('a','hit','revision')
    classes[0]['show_page_context'].assert_not_called()
    display(context)
    call = classes[0]['show_page_context'].call_args
    assert call.args[1] == ('a','hit','revision')
    assert call.kwargs['initial_context'] is context
    assert call.kwargs['run_job'] == p.frame.run_job


@pytest.mark.parametrize('changed',['scope','selection','epoch'])
def test_late_verified_copy_cannot_write_clipboard_after_selection_changes(classes,changed):
    p = panel(classes)
    p.copy('quote')
    p.verified_copy_service.assert_not_called()
    clipboard = classes[0]['wx'].TheClipboard
    clipboard.Open.assert_not_called()
    _,verify,publish = p.frame.run_job.call_args.args
    value = verify()
    if changed == 'scope':
        p.model.set_workspace('b')
    elif changed == 'epoch':
        p._context_epoch += 1
    else:
        p.selected = lambda: None
    publish(value)
    clipboard.Open.assert_not_called()


def test_copy_clipboard_work_happens_only_in_ui_completion(classes):
    p = panel(classes)
    p.copy('quote')
    _,verify,publish = p.frame.run_job.call_args.args
    value = verify()
    clipboard = classes[0]['wx'].TheClipboard
    clipboard.Open.assert_not_called()
    publish(value)
    clipboard.SetData.assert_called_once_with('Exact')
    clipboard.Close.assert_called_once()


def test_cancelled_copy_does_not_publish_verified_text(classes):
    p = panel(classes)
    p.copy('quote')
    _,verify,_ = p.frame.run_job.call_args.args
    def verify_and_cancel(*args):
        p.frame.cancel_event.set()
        return 'Exact'
    p.verified_copy_service.side_effect = verify_and_cancel
    with pytest.raises(TimeoutError,match='Nothing copied'):
        verify()
    classes[0]['wx'].TheClipboard.Open.assert_not_called()


def test_copy_cancelled_after_verification_keeps_clipboard_unchanged(classes):
    p = panel(classes)
    p.copy('quote')
    _,verify,publish = p.frame.run_job.call_args.args
    value = verify()
    p.frame.cancel_event.set()
    publish(value)
    classes[0]['wx'].TheClipboard.Open.assert_not_called()
    assert 'Nothing copied' in p.status.ChangeValue.call_args.args[0]


@pytest.mark.parametrize('profile,languages', [('installed','eng'),('installed','ukr'),
    ('fast','eng+script/Latin'),('best','ukr+slk')])
def test_scanned_pdf_import_reuses_canonical_recognition_config(classes,monkeypatch,profile,languages):
    from carr_library.extract.page_ocr import Config
    from carr_library.ui import ocr_options
    f = frame(classes)
    f.library = Mock()
    f._workspace = lambda:'a'
    f.run_job = Mock()
    wx = classes[0]['wx']
    monkeypatch.setitem(sys.modules,'wx',wx)
    chooser = Mock(wraps=ocr_options.choose_ocr_config)
    monkeypatch.setattr(ocr_options,'choose_ocr_config',chooser)
    selected = Config(languages=languages, model_profile=profile)
    monkeypatch.setattr('carr_library.ui.ocr_selection.choose_model_config', lambda parent, **kwargs: selected)
    wx.FD_OPEN,wx.FD_FILE_MUST_EXIST,wx.FD_MULTIPLE = 1,2,4
    file_dialog = Mock()
    file_dialog.ShowModal.return_value = wx.ID_OK
    file_dialog.GetPaths.return_value = ['/sources/Scanned.PDF','/sources/notes.txt']
    wx.FileDialog = Mock(return_value=file_dialog)

    f.import_books(None)
    chooser.assert_called_once_with(f,['/sources/Scanned.PDF','/sources/notes.txt'])
    f.library.import_files.assert_not_called()
    _,import_files,complete = f.run_job.call_args.args
    import_files()
    call = f.library.import_files.call_args
    assert call.args == ('a',['/sources/Scanned.PDF','/sources/notes.txt'])
    config = call.kwargs['config']
    assert config is selected
    complete(({'file':'Scanned.PDF','state':'quarantined','message':'Page 2 needs independent review'},))
    assert 'Page 2 needs independent review' in f.report.call_args.args[0]
    assert 'Review pending imported page' in f.report.call_args.args[0]


def test_cancelled_recognition_choice_imports_nothing(classes,monkeypatch):
    from carr_library.ui import ocr_options
    f = frame(classes)
    f.library = Mock()
    f._workspace = lambda:'a'
    f.run_job = Mock()
    wx = classes[0]['wx']
    monkeypatch.setitem(sys.modules,'wx',wx)
    wx.FD_OPEN,wx.FD_FILE_MUST_EXIST,wx.FD_MULTIPLE = 1,2,4
    dialog = Mock()
    dialog.ShowModal.return_value = wx.ID_OK
    dialog.GetPaths.return_value = ['book.pdf']
    wx.FileDialog = Mock(return_value=dialog)
    monkeypatch.setattr(ocr_options, 'choose_model_config', Mock(return_value=None))
    f.import_books(None)
    f.run_job.assert_not_called()
    f.library.import_files.assert_not_called()
    f.report.assert_called_once_with('Import cancelled.')


def test_text_and_docx_import_reuse_helper_config_without_language_dialog(classes,monkeypatch):
    from carr_library.extract.page_ocr import Config
    from carr_library.ui import ocr_options
    f = frame(classes)
    f.library = Mock()
    f._workspace = lambda:'a'
    f.run_job = Mock()
    wx = classes[0]['wx']
    wx.FD_OPEN,wx.FD_FILE_MUST_EXIST,wx.FD_MULTIPLE = 1,2,4
    dialog = Mock()
    dialog.ShowModal.return_value = wx.ID_OK
    dialog.GetPaths.return_value = ['notes.txt','chapter.docx']
    wx.FileDialog = Mock(return_value=dialog)
    chooser = Mock(wraps=ocr_options.choose_ocr_config)
    monkeypatch.setattr(ocr_options,'choose_ocr_config',chooser)
    f.import_books(None)
    chooser.assert_called_once_with(f,['notes.txt','chapter.docx'])
    wx.SingleChoiceDialog.assert_not_called()
    f.run_job.call_args.args[1]()
    assert f.library.import_files.call_args.kwargs['config'] == Config()


def test_recognition_configuration_error_prevents_import_and_is_readable(classes,monkeypatch):
    from carr_library.ui import ocr_options
    f = frame(classes)
    f.library = Mock()
    f._workspace = lambda:'a'
    f.run_job = Mock()
    wx = classes[0]['wx']
    wx.FD_OPEN,wx.FD_FILE_MUST_EXIST,wx.FD_MULTIPLE = 1,2,4
    dialog = Mock()
    dialog.ShowModal.return_value = wx.ID_OK
    dialog.GetPaths.return_value = ['scan.pdf']
    wx.FileDialog = Mock(return_value=dialog)
    monkeypatch.setattr(ocr_options,'choose_ocr_config',Mock(side_effect=ValueError('Choose a recognition language.')))
    f.import_books(None)
    f.run_job.assert_not_called()
    f.library.import_files.assert_not_called()
    f.report.assert_called_once_with('Import not started: Choose a recognition language.')


def pending_import_frame(classes):
    f = frame(classes)
    f._workspace = Mock(return_value='a')
    f.library = Mock()
    f.library.import_requests.return_value = (
        {'request_id':'finished','file':'Already imported.pdf','state':'complete'},
        {'request_id':'request','file':'Original.pdf','state':'quarantined'},
    )
    page = {'physical':2,'raw_text':'Full original page\nincluding its last line.',
            'checksum':'a'*64}
    f.library.pending_review.return_value = page
    f.run_job = Mock()
    return f,page


@pytest.mark.parametrize('confirmed,reviewer',[(False,'Person'),(True,None),(True,'Person')])
def test_pending_import_review_requires_explicit_approval_of_displayed_page(classes,confirmed,reviewer):
    f,page = pending_import_frame(classes)
    env,_ = classes
    env['wx'].MessageBox.return_value = int(confirmed)
    env['text_dialog'].return_value = reviewer
    f.review_pending_import(None)
    _,prepare,display = f.run_job.call_args.args
    f.library.pending_review.assert_not_called()
    display(prepare())
    f.library.pending_review.assert_called_once_with('a','request', cancelled=f.cancel_event.is_set)
    shown = env['show_text'].call_args.args[2]
    assert 'Original.pdf' in shown and 'Physical PDF page 2' in shown
    assert page['raw_text'] in shown
    f.library.confirm_import_review.assert_not_called()
    if confirmed and reviewer is not None:
        assert f.run_job.call_count == 2
        _,approve,complete = f.run_job.call_args.args
        f.library.resume_import.return_value = {'state':'quarantined'}
        complete(approve())
        f.library.confirm_import_review.assert_called_once_with('a','request','Person',
            confirmed=True,expected_checksum=page['checksum'], cancelled=f.cancel_event.is_set)
        assert f.library.resume_import.call_args.args == ('a','request')
        assert 'Another page needs independent review' in f.report.call_args.args[0]
    else:
        assert f.run_job.call_count == 1
        f.library.resume_import.assert_not_called()


def test_changed_pending_page_cannot_resume_after_failed_review(classes):
    f,page = pending_import_frame(classes)
    classes[0]['wx'].MessageBox.return_value = 1
    f.review_pending_import(None)
    _,prepare,display = f.run_job.call_args.args
    display(prepare())
    _,approve,_ = f.run_job.call_args.args
    f.library.confirm_import_review.side_effect = ValueError('Displayed page changed')
    with pytest.raises(ValueError,match='Displayed page changed'):
        approve()
    assert f.library.confirm_import_review.call_args.kwargs['expected_checksum'] == page['checksum']
    f.library.resume_import.assert_not_called()


def test_no_pending_review_starts_no_approval(classes):
    f,_ = pending_import_frame(classes)
    f.library.pending_review.return_value = None
    f.review_pending_import(None)
    _,prepare,display = f.run_job.call_args.args
    display(prepare())
    assert f.run_job.call_count == 1
    classes[0]['show_text'].assert_not_called()
    f.library.confirm_import_review.assert_not_called()
    assert 'no page awaiting review' in f.report.call_args.args[0]


def test_failed_open_retains_current_library_and_draft(classes,tmp_path):
    f = frame(classes)
    old = SimpleNamespace(root=tmp_path / 'old', semantic_ranker=None)
    f.library = old
    f._confirm = Mock(return_value=True)
    f._drop = Mock()
    f.remember_data_dir = Mock()
    (tmp_path / 'library.sqlite').write_bytes(b'fixture')
    error = ValueError('corrupt library')
    classes[0]['LibraryApp'].side_effect = error
    future = Future()
    f.executor.submit.return_value = future
    f._open_data_root(tmp_path)
    with pytest.raises(ValueError,match='corrupt'):
        f.executor.submit.call_args.args[0]()
    future.set_exception(error)
    classes[1].pop(0)()
    assert f.library is old
    f._drop.assert_not_called()
    f.remember_data_dir.assert_not_called()


def test_folder_switch_remembers_only_valid_opened_library(classes,tmp_path):
    f = frame(classes)
    f.library = SimpleNamespace(root=tmp_path / 'old', semantic_ranker=None)
    f._confirm = Mock(return_value=True)
    f._drop,f.refresh_scopes = Mock(),Mock()
    f.scopes = []
    f.remember_data_dir = Mock()
    (tmp_path / 'library.sqlite').write_bytes(b'fixture')
    candidate = SimpleNamespace(root=tmp_path,list_scopes=Mock(return_value=()))
    classes[0]['LibraryApp'].return_value = candidate
    future = Future()
    f.executor.submit.return_value = future
    assert f._open_data_root(tmp_path)
    future.set_result(f.executor.submit.call_args.args[0]())
    classes[1].pop(0)()
    assert f.library is candidate
    f.remember_data_dir.assert_called_once_with(tmp_path)
    f._drop.assert_called_once()


def test_bound_services_recheck_topic_in_the_source_transaction(classes,tmp_path):
    app = LibraryApp(tmp_path / 'library')
    a = app.create_workspace('A')
    b = app.create_workspace('B')
    topic = app.create_topic(a,'Research')
    app.add_text(a,'Exact source','Exact source text',authors=('Author',))
    hit, = app.search(a,'Exact')
    f = frame(classes)
    f.library = app
    services = f._bind(a,topic)
    assert services.verified_copy(a,hit.ref,hit.revision,'quote') == 'Exact'
    assert services.load_context(a,hit.ref,hit.revision).pages[0].quote == 'Exact'
    with pytest.raises(ValueError,match='Library changed'):
        services.verified_copy(b,hit.ref,hit.revision,'quote')
    with app.topic_transaction(a) as tree:
        tree.archive(topic)
    with pytest.raises(ValueError,match='archived'):
        services.load_context(a,hit.ref,hit.revision)
    with pytest.raises(ValueError,match='archived'):
        services.verified_copy(a,hit.ref,hit.revision,'quote')
    for transaction in (services.catalog_tx,services.topic_tx,services.evidence_tx):
        with pytest.raises(ValueError,match='archived'):
            with transaction():
                pass


def test_import_uses_the_chosen_recognition_configuration(classes,monkeypatch):
    config = object()
    choose = Mock(return_value=config)
    monkeypatch.setitem(sys.modules,'carr_library.ui.ocr_options',SimpleNamespace(choose_ocr_config=choose))
    f = frame(classes)
    f.library = Mock()
    f._workspace = lambda:'a'
    f.run_job = Mock()
    wx = classes[0]['wx']
    wx.FD_OPEN,wx.FD_FILE_MUST_EXIST,wx.FD_MULTIPLE = 1,2,4
    file_dialog = Mock()
    file_dialog.ShowModal.return_value = wx.ID_OK
    file_dialog.GetPaths.return_value = ['/sources/Scanned.PDF','/sources/notes.txt']
    wx.FileDialog = Mock(return_value=file_dialog)
    f.import_books(None)
    choose.assert_called_once_with(f,['/sources/Scanned.PDF','/sources/notes.txt'])
    file_dialog.Destroy.assert_called_once()
    f.library.import_files.assert_not_called()
    _,import_files,complete = f.run_job.call_args.args
    import_files()
    call = f.library.import_files.call_args
    assert call.args == ('a',['/sources/Scanned.PDF','/sources/notes.txt'])
    assert call.kwargs['config'] is config
    assert call.kwargs['cancelled'] == f.cancel_event.is_set
    complete(({'file':'Scanned.PDF','state':'quarantined','message':'Page 2 needs independent review'},))
    assert 'Page 2 needs independent review' in f.report.call_args.args[0]
    assert 'Review pending imported page' in f.report.call_args.args[0]


def test_cancelled_canonical_config_starts_no_import(classes,monkeypatch):
    choose = Mock(return_value=None)
    monkeypatch.setitem(sys.modules,'carr_library.ui.ocr_options',SimpleNamespace(choose_ocr_config=choose))
    f = frame(classes)
    f.library = Mock()
    f._workspace = lambda:'a'
    f.run_job = Mock()
    wx = classes[0]['wx']
    wx.FD_OPEN,wx.FD_FILE_MUST_EXIST,wx.FD_MULTIPLE = 1,2,4
    dialog = Mock()
    dialog.ShowModal.return_value = wx.ID_OK
    dialog.GetPaths.return_value = ['book.pdf']
    wx.FileDialog = Mock(return_value=dialog)
    f.import_books(None)
    choose.assert_called_once_with(f,['book.pdf'])
    f.run_job.assert_not_called()
    f.library.import_files.assert_not_called()
    f.report.assert_called_once_with('Import cancelled.')


def test_save_duplicate_topic_labels_route_by_original_id(classes):
    p = panel(classes)
    p.frame.active = ('a', None)
    p.frame.library.topics.return_value = (
        SimpleNamespace(id='one', name='Історія'),
        SimpleNamespace(id='two', name='Історія'),
        SimpleNamespace(id='three', name='Історія (library a; topic one)'),
    )
    chooser = classes[0]['wx'].SingleChoiceDialog
    chooser.return_value.GetSelection.return_value = 1
    p.save_selected(None)
    labels = chooser.call_args.args[3]
    assert len(labels) == len(set(labels)) == 3
    assert 'topic two' in labels[1]
    chooser.return_value.Destroy.assert_called_once()
    p.frame.run_job.call_args.args[1]()
    p.frame.library.save_hit.assert_called_once_with('a','two','hit','revision',
        authorized_topic=None,cancelled=p.frame.cancel_event.is_set)


@pytest.mark.parametrize('modal,index', [(0, 0), (1, -1), (1, 2)])
def test_save_topic_dialog_cancel_or_invalid_selection_never_saves(classes, modal, index):
    p = panel(classes)
    p.frame.active = ('a', None)
    p.frame.library.topics.return_value = (SimpleNamespace(id='one', name='Výskum'),)
    chooser = classes[0]['wx'].SingleChoiceDialog.return_value
    chooser.ShowModal.return_value = modal
    chooser.GetSelection.return_value = index
    p.save_selected(None)
    chooser.Destroy.assert_called_once()
    p.frame.run_job.assert_not_called()
    p.frame.library.save_hit.assert_not_called()

@pytest.mark.parametrize('names', [
    ('Café', 'Cafe\u0301'),
    ('Історія', 'Історія '),
    ('Research  methods', 'Research methods'),
])
@pytest.mark.parametrize('index', [0, 1])
def test_save_presentation_equivalent_topic_labels(classes, names, index):
    import unicodedata
    p = panel(classes)
    p.frame.active = ('a', None)
    p.frame.library.topics.return_value = tuple(
        SimpleNamespace(id=f'topic-{i}', name=name)
        for i, name in enumerate(names))
    chooser = classes[0]['wx'].SingleChoiceDialog
    chooser.return_value.GetSelection.return_value = index
    p.save_selected(None)
    labels = chooser.call_args.args[3]
    assert len({' '.join(unicodedata.normalize('NFC', x).split())
                for x in labels}) == 2
    p.frame.run_job.call_args.args[1]()
    p.frame.library.save_hit.assert_called_once_with(
        'a', f'topic-{index}', 'hit', 'revision',
        authorized_topic=None, cancelled=p.frame.cancel_event.is_set)
    chooser.return_value.Destroy.assert_called_once()

@pytest.mark.parametrize('names', [
    ('Café', 'Cafe\u0301'), ('Історія', 'Історія '),
    ('Research  methods', 'Research methods'), ('Clinical\u00a0study', 'Clinical study'),
    ('Research', 'research'), ('Fußnote', 'FUSSNOTE'),
])
def test_real_topic_save_labels_are_distinct_without_changing_names_or_routing(classes, tmp_path, names):
    import unicodedata

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Topic choices')
    with app.topic_transaction(workspace) as service:
        for number, name in enumerate(names, 1):
            service.create(f'topic-{number}', name)
    topics = tuple(app.topics(workspace))
    assert tuple(topic.name for topic in topics) == names
    app.add_text(workspace, 'Original source', 'Exact historical railway passage.')
    source, = app.search(workspace, 'railway passage')
    hit = Hit(source.workspace, source.ref, source.revision, source.title, source.author,
              source.edition, source.page, source.quote, source.citation)
    p = panel(classes)
    p.frame.library = p.bound_library = app
    p.frame.active = workspace, None
    p.bound_workspace = workspace
    p.model.set_workspace(workspace)
    p.selected = lambda: hit
    chooser = classes[0]['wx'].SingleChoiceDialog
    chooser.return_value.GetSelection.return_value = 1

    p.save_selected(None)
    labels = chooser.call_args.args[3]
    assert len({' '.join(unicodedata.normalize('NFC', label).split()).casefold()
                for label in labels}) == 2
    assert all(label.startswith(topic.name) and f'topic {topic.id}' in label
               for label, topic in zip(labels, topics))
    saved = p.frame.run_job.call_args.args[1]()
    assert [row.evidence_id for row in app.evidence(workspace, topics[1].id)] == [saved]
    assert app.evidence(workspace, topics[0].id) == ()
    assert tuple(app.topics(workspace)) == topics
    chooser.return_value.Destroy.assert_called_once()



def test_main_close_waits_for_save_all_and_only_retries_after_durable_success(classes):
    from carr_library.ui.save_all import SaveCoordinator, SaveResult
    value = frame(classes)
    coordinator = value._save_coordinator = SaveCoordinator()
    callbacks, dirty = [], {'value': True}
    coordinator.register('note', 'Note', dirty=lambda: dirty['value'], save=callbacks.append)
    coordinator.save_all(lambda summary: None)
    value.working = True
    value.Close = Mock()
    event = close_event(True)
    value.on_close(event)
    assert event.veto and not value._closing
    value.executor.shutdown.assert_not_called()
    value.Close.assert_not_called()
    value.working, dirty['value'] = False, False
    callbacks[0](SaveResult(True))
    assert not value._closing
    _, queue = classes
    assert len(queue) == 1
    queue.pop()()
    value.Close.assert_called_once_with()


def test_failed_save_all_cancels_main_close_without_shutting_down_workers(classes):
    from carr_library.ui.save_all import SaveCoordinator, SaveResult
    value = frame(classes)
    coordinator = value._save_coordinator = SaveCoordinator()
    callbacks = []
    coordinator.register('note', 'Note', dirty=lambda: True, save=callbacks.append)
    coordinator.save_all(lambda summary: None)
    value.Close = Mock()
    event = close_event(True)
    value.on_close(event)
    callbacks[0](SaveResult(False, 'A newer writer changed the project'))
    assert event.veto and not value._closing and not value._save_close_pending
    value.Close.assert_not_called()
    value.executor.shutdown.assert_not_called()
    assert 'remains open' in value.report.call_args.args[0]



def observed_frame(classes, tmp_path):
    from carr_library.ui.operation_progress import OperationProgress
    value = frame(classes)
    value.library = SimpleNamespace(root=tmp_path)
    value.menu_bar.FindMenu.return_value = 1
    boundary = SimpleNamespace(GetActiveWindow=lambda: value)
    notifications = SimpleNamespace(configure=Mock(), clear=Mock(), set_registry=Mock(),
        environment=Mock(), offer=Mock(), error='', close=Mock(), quiescent=True)
    value.operation_progress = OperationProgress(value, Mock(), Mock(),
        wx_module=boundary, notifications=notifications, start_timer=False)
    return value


def test_frame_progress_retains_durable_success_after_late_cancel(classes, tmp_path):
    from carr_library.progress import report_progress
    value = observed_frame(classes, tmp_path)
    future = Future()
    value.executor.submit.return_value = future
    output = tmp_path / 'committed.txt'
    def write():
        output.write_text('Actual synthetic committed bytes', encoding='utf-8')
        report_progress(completed=1, total=1)
        return {'state': 'complete'}
    received = []
    value.run_job('Write', write, received.append, progress_total=1)
    actual = value.executor.submit.call_args.args[0]()
    assert value.operation_progress.event.percent == 99 and output.is_file()
    value.cancel_event.set()
    future.set_result(actual)
    classes[1].pop()()
    assert received == [actual]
    assert value.operation_progress.event.percent == 100
    assert output.read_text(encoding='utf-8') == 'Actual synthetic committed bytes'


def test_frame_progress_keeps_real_failure_after_cancel_request(classes, tmp_path):
    value = observed_frame(classes, tmp_path)
    future = Future()
    value.executor.submit.return_value = future
    value.run_job('Write', lambda: None)
    value.cancel_event.set()
    future.set_exception(OSError('Synthetic writable destination failed'))
    classes[1].pop()()
    assert value.operation_progress.event.state == 'failed'
    assert value.operation_progress.event.percent is None
    assert not value.working


def test_old_library_job_callback_cannot_touch_new_window_state(classes, tmp_path):
    value = observed_frame(classes, tmp_path)
    future, received = Future(), []
    value.executor.submit.return_value = future
    value.run_job('Old scope', lambda: None, received.append)
    future.set_result({'state': 'complete'})
    value.library = SimpleNamespace(root=tmp_path / 'new')
    # A newer live operation now owns this same host's controls and progress.
    # Same-old-job cleanup on a root change is tested separately below.
    value._host_job_owner = object()
    value.report.reset_mock()
    value.cancel_button.reset_mock()
    classes[1].pop()()
    assert received == []
    value.report.assert_not_called()
    value.cancel_button.Disable.assert_not_called()


def test_progress_start_failure_does_not_cancel_actual_publication(classes, tmp_path):
    value = observed_frame(classes, tmp_path)
    value.operation_progress.start = Mock(side_effect=RuntimeError('Synthetic observer unavailable'))
    future, done, failed = Future(), Mock(), Mock()
    value.executor.submit.return_value = future
    output = tmp_path / 'committed.txt'
    def publish():
        output.write_text('Committed despite unavailable progress', encoding='utf-8')
        return {'state': 'complete'}
    value.run_job('Publish', publish, done, failed)
    actual = value.executor.submit.call_args.args[0]()
    future.set_result(actual)
    classes[1].pop()()
    done.assert_called_once_with(actual)
    failed.assert_not_called()
    assert output.read_text(encoding='utf-8') == 'Committed despite unavailable progress'
    assert not value.working and not value.busy
    assert 'Progress reporting is unavailable' in value.report.call_args.args[0]


@pytest.mark.parametrize('observer', ['finish_result', 'tick'])
def test_progress_completion_observer_failure_preserves_actual_publication(classes, tmp_path, observer):
    value = observed_frame(classes, tmp_path)
    setattr(value.operation_progress, observer, Mock(side_effect=RuntimeError('Synthetic observer unavailable')))
    future, done, failed = Future(), Mock(), Mock()
    value.executor.submit.return_value = future
    output = tmp_path / 'committed.txt'
    def publish():
        output.write_bytes(b'Committed result must reach its callback')
        return {'state': 'complete'}
    value.run_job('Publish', publish, done, failed)
    actual = value.executor.submit.call_args.args[0]()
    future.set_result(actual)
    classes[1].pop()()
    done.assert_called_once_with(actual)
    failed.assert_not_called()
    assert output.read_bytes() == b'Committed result must reach its callback'
    assert not value.working and not value.busy
    assert 'Progress reporting is unavailable' in value.report.call_args.args[0]


@pytest.mark.parametrize('error,observer', [
    (OSError('Actual publication failed'), 'fail'),
    (InterruptedError('Actual operation stopped'), 'cancel'),
], ids=['service-error', 'acknowledged-cancellation'])
def test_progress_failure_observer_cannot_hide_actual_service_error(classes, tmp_path, error, observer):
    value = observed_frame(classes, tmp_path)
    setattr(value.operation_progress, observer, Mock(side_effect=RuntimeError('Synthetic observer unavailable')))
    future, done, failed = Future(), Mock(), Mock()
    value.executor.submit.return_value = future
    def operation():
        raise error
    value.run_job('Publish', operation, done, failed)
    with pytest.raises(type(error)) as raised:
        value.executor.submit.call_args.args[0]()
    assert raised.value is error
    value.cancel_event.set()
    future.set_exception(error)
    classes[1].pop()()
    failed.assert_called_once_with(error)
    done.assert_not_called()
    assert str(error) in value.report.call_args.args[0]
    assert 'Synthetic observer' not in value.report.call_args.args[0]
    assert not value.working and not value.busy


@pytest.mark.parametrize('stage', ['enter', 'exit'])
@pytest.mark.parametrize('service_error', [False, True], ids=['success', 'failure'])
def test_progress_binding_failure_runs_operation_once_without_masking_result(
        classes, tmp_path, stage, service_error):
    value = observed_frame(classes, tmp_path)
    class Binding:
        def __enter__(self):
            if stage == 'enter':
                raise RuntimeError('Synthetic context entry failed')
        def __exit__(self, *error):
            if stage == 'exit':
                raise RuntimeError('Synthetic context release failed')
    value.operation_progress.bind = Mock(return_value=Binding())
    future, done, failed = Future(), Mock(), Mock()
    value.executor.submit.return_value = future
    output, calls = tmp_path / 'committed.txt', []
    error = OSError('Actual service failure stays authoritative')
    def operation():
        calls.append('started')
        if service_error:
            raise error
        output.write_bytes(b'One actual publication')
        return {'state': 'complete'}
    value.run_job('Publish', operation, done, failed)
    if service_error:
        with pytest.raises(OSError) as raised:
            value.executor.submit.call_args.args[0]()
        assert raised.value is error
        future.set_exception(error)
    else:
        future.set_result(value.executor.submit.call_args.args[0]())
    classes[1].pop()()
    assert calls == ['started']
    assert not value.working and not value.busy
    if service_error:
        failed.assert_called_once_with(error)
        done.assert_not_called()
        assert not output.exists()
    else:
        done.assert_called_once_with({'state': 'complete'})
        failed.assert_not_called()
        assert output.read_bytes() == b'One actual publication'



@pytest.mark.parametrize('result_kind', ['success', 'error'])
@pytest.mark.parametrize('change', ['app', 'root'])
def test_same_live_host_settles_controls_after_library_change_without_delivering_old_outcome(classes, result_kind, change):
    value = frame(classes)
    value.library = SimpleNamespace(root=Path('/first-library'))
    future = Future()
    value.executor.submit.return_value = future
    done, failed, settled = Mock(), Mock(), Mock()
    value.run_job('Owned task', lambda: None, done, failed, settled=settled)
    if change == 'app':
        value.library = SimpleNamespace(root=Path('/second-library'))
    else:
        value.library.root = Path('/second-library')
    value.report.reset_mock()
    if result_kind == 'success':
        future.set_result('private old result')
    else:
        future.set_exception(ValueError('private old failure'))
    classes[1].pop()()
    assert not value.working and not value.busy and value._host_job_owner is None
    value.choice.Enable.assert_called_once()
    value.book.Enable.assert_called_once()
    value.cancel_button.Disable.assert_called_once()
    done.assert_not_called()
    failed.assert_not_called()
    value.report.assert_not_called()
    settled.assert_called_once_with(False)


def test_old_host_delivery_never_cleans_controls_or_progress_of_a_newer_job(classes):
    value = frame(classes)
    first, second = Future(), Future()
    value.executor.submit.side_effect = [first, second]
    old_done, new_done, old_settled = Mock(), Mock(), Mock()
    value.run_job('First', lambda: None, old_done, settled=old_settled)
    first.set_result('old')
    # Model an already acknowledged old job whose delayed native callback has
    # not yet been drained; the second task owns the same live frame now.
    value._finish_job_controls()
    value.run_job('Second', lambda: None, new_done)
    marker = value._host_job_owner
    value.choice.Enable.reset_mock()
    value.cancel_button.Disable.reset_mock()
    value.report.reset_mock()
    classes[1].pop(0)()
    assert value.working and value.busy and value._host_job_owner is marker
    value.choice.Enable.assert_not_called()
    value.cancel_button.Disable.assert_not_called()
    old_done.assert_not_called()
    old_settled.assert_called_once_with(False)
    value.report.assert_not_called()
    second.set_result('current')
    classes[1].pop(0)()
    new_done.assert_called_once_with('current')
    assert not value.working and not value.busy


def test_normal_settlement_observer_follows_result_and_cannot_replace_a_committed_outcome(classes):
    value = frame(classes)
    future = Future()
    value.executor.submit.return_value = future
    seen = []
    def settled(delivered):
        seen.append(('settled', delivered))
        raise RuntimeError('observer only')
    value.run_job('Commit', lambda: None, lambda result: seen.append(('result', result)), settled=settled)
    future.set_result('durable')
    classes[1].pop()()
    assert seen == [('result', 'durable'), ('settled', True)]
    assert not value.working and value._host_job_owner is None
    assert 'observer only' not in repr(value.report.call_args_list)


def test_actual_host_worker_changes_library_without_blocking_foreground_or_leaving_it_disabled(classes):
    from concurrent.futures import ThreadPoolExecutor
    value = frame(classes)
    value.library = SimpleNamespace(root=Path('/first-library'))
    entered, release = threading.Event(), threading.Event()
    foreground, workers = threading.get_ident(), []
    value.executor = ThreadPoolExecutor(max_workers=1)
    delivered, settled = Mock(), Mock()
    def work():
        workers.append(threading.get_ident())
        entered.set()
        assert release.wait(3)
        return 'old result'
    try:
        value.run_job('Threaded owner', work, delivered, settled=settled)
        assert entered.wait(3) and value.working
        value.library = SimpleNamespace(root=Path('/second-library'))
        release.set()
        value.executor.shutdown(wait=True)
        while classes[1]:
            classes[1].pop(0)()
        assert workers and all(worker != foreground for worker in workers)
        assert not value.working and not value.busy
        delivered.assert_not_called()
        settled.assert_called_once_with(False)
    finally:
        release.set()
        value.executor.shutdown(wait=True)


def test_closed_or_deleted_host_never_receives_settlement_observer(classes):
    for deleted in (False, True):
        value = frame(classes)
        future = Future()
        value.executor.submit.return_value = future
        settled = Mock()
        value.run_job('Closed owner', lambda: None, settled=settled)
        if deleted:
            value.IsBeingDeleted = lambda: True
        else:
            value._closing = True
        future.set_result('old')
        while classes[1]:
            classes[1].pop(0)()
        settled.assert_not_called()
        value.choice.Enable.assert_not_called()



@pytest.mark.parametrize('change', ['app', 'root'])
def test_submission_error_after_scope_change_settles_without_old_error_or_progress(classes, change):
    value = frame(classes)
    value.library = SimpleNamespace(root=Path('/first-library'))
    done, failed, settled = Mock(), Mock(), Mock()
    def refuse(*args, **kwargs):
        if change == 'app':
            value.library = SimpleNamespace(root=Path('/second-library'))
        else:
            value.library.root = Path('/second-library')
        value.report.reset_mock()
        raise RuntimeError('private old submission failure')
    value.executor.submit.side_effect = refuse
    value.run_job('Old submission', lambda: None, done, failed, settled=settled)
    assert not value.working and not value.busy and value._host_job_owner is None
    value.choice.Enable.assert_called_once()
    value.report.assert_not_called()
    done.assert_not_called()
    failed.assert_not_called()
    settled.assert_called_once_with(False)


def test_result_callback_can_start_next_phase_before_previous_settlement_observer(classes):
    value = frame(classes)
    first, second = Future(), Future()
    value.executor.submit.side_effect = [first, second]
    events = []
    def next_phase(result):
        events.append(('preview', result))
        value.run_job('Approved phase', lambda: None,
            lambda result: events.append(('complete', result)),
            settled=lambda delivered: events.append(('second-settled', delivered)))
    value.run_job('Review phase', lambda: None, next_phase,
        settled=lambda delivered: events.append(('first-settled', delivered)))
    first.set_result('reviewed')
    classes[1].pop(0)()
    assert value.working and events == [('preview', 'reviewed'), ('first-settled', True)]
    second.set_result('saved')
    classes[1].pop(0)()
    assert not value.working
    assert events == [('preview', 'reviewed'), ('first-settled', True),
                      ('complete', 'saved'), ('second-settled', True)]



@contextmanager
def _library_open_worker(classes, tmp_path):
    """Actual one-worker host with finite releases; only native widgets are modeled."""
    from contextlib import closing
    from carr_library.storage.revisions import Storage
    from carr_library.ui.worker_lifetime import DesktopExecutor

    env, queued = classes
    value = frame(classes)
    value.library = original = LibraryApp(tmp_path / 'original')
    target = tmp_path / 'selected'
    target.mkdir()
    with closing(Storage(target / 'library.sqlite', schema_version=5)):
        pass
    foreground = threading.get_ident()
    ui_threads, actions, releases = [], [], []

    def ui(*args, **kwargs):
        ui_threads.append(threading.get_ident())
        assert ui_threads[-1] == foreground

    def remember(path):
        ui()
        actions.append(('remember', path))

    def drop():
        ui()
        actions.append(('drop', None))

    value._confirm = Mock(return_value=True)
    value._drop = Mock(side_effect=drop)
    value.remember_data_dir = Mock(side_effect=remember)
    value.refresh_scopes = Mock(side_effect=ui)
    value.open_selected = Mock(side_effect=ui)
    value.scopes = []
    value.report = Mock(side_effect=ui)
    value.status = SimpleNamespace(SetValue=Mock(side_effect=ui))
    for control in (value.choice, value.book, value.cancel_button):
        control.Enable.side_effect = ui
        control.Disable.side_effect = ui
    value.choice.SetSelection.side_effect = ui
    value.menu_bar.EnableTop.side_effect = ui
    value.IsBeingDeleted = lambda: False
    executor = value.executor = DesktopExecutor()
    submit = executor.submit
    futures = []

    def observed_submit(operation, *args, **kwargs):
        future = submit(operation, *args, **kwargs)
        futures.append(future)
        return future

    executor.submit = observed_submit
    env['LibraryApp'] = LibraryApp
    state = SimpleNamespace(value=value, original=original, target=target,
        foreground=foreground, ui_threads=ui_threads, actions=actions,
        releases=releases, executor=executor, submit=submit, futures=futures,
        queued=queued)
    try:
        yield state
    finally:
        for release in releases:
            release.set()
        executor.shutdown(wait=True, cancel_futures=True)


def _library_open_worker_finished(state):
    # The same single worker runs this marker after the operation AND its done
    # callbacks, so queued UI delivery is acknowledged without a timing sleep.
    state.submit(lambda: None).result(timeout=10)


def _deliver_library_open(state):
    _library_open_worker_finished(state)
    assert len(state.queued) == 1
    state.queued.pop(0)()


def test_existing_library_validation_and_migration_run_off_ui_before_adoption(classes, tmp_path):
    import sqlite3
    from contextlib import closing
    from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION

    with _library_open_worker(classes, tmp_path) as state:
        value = state.value
        entered, release = threading.Event(), threading.Event()
        state.releases.append(release)
        workers = []

        def construct(path, *, semantic_ranker):
            workers.append(threading.get_ident())
            entered.set()
            assert release.wait(5)
            return LibraryApp(path, semantic_ranker=semantic_ranker)

        classes[0]['LibraryApp'] = construct
        before = (state.target / 'library.sqlite').read_bytes()
        value.scopes = [('selected-scope', None)]
        # An explicit new job resets a previous operation's cancellation as it
        # always has; subsequent cancellation belongs to this captured Event.
        value.cancel_event.set()
        assert value._open_data_root(state.target)
        assert entered.wait(5) and value.working and value.busy
        assert value.library is state.original
        assert (state.target / 'library.sqlite').read_bytes() == before
        value.remember_data_dir.assert_not_called()
        value._drop.assert_not_called()
        assert workers == [workers[0]] and workers[0] != state.foreground
        release.set()
        _deliver_library_open(state)
        assert value.library.root == state.target.resolve()
        with closing(sqlite3.connect(value.library.database)) as db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == CURRENT_SCHEMA_VERSION
        assert state.actions == [('remember', value.library.root), ('drop', None)]
        assert value.list_scopes == value.library.list_scopes
        value.choice.SetSelection.assert_called_once_with(0)
        value.open_selected.assert_called_once()
        assert not value.working and not value.busy and value._host_job_owner is None
        value.choice.Enable.assert_called_once()
        value.book.Enable.assert_called_once()
        value.cancel_button.Disable.assert_called_once()
        assert state.ui_threads and set(state.ui_threads) == {state.foreground}


@pytest.mark.parametrize('boundary', ['cancel', 'catalog-removed'])
def test_queued_library_open_rechecks_cancellation_and_existing_catalog(classes, tmp_path, boundary):
    with _library_open_worker(classes, tmp_path) as state:
        entered, release = threading.Event(), threading.Event()
        state.releases.append(release)

        def occupied_worker():
            entered.set()
            assert release.wait(5)

        state.submit(occupied_worker)
        assert entered.wait(5)
        factory = classes[0]['LibraryApp'] = Mock(wraps=LibraryApp)
        before = (state.target / 'library.sqlite').read_bytes()
        assert state.value._open_data_root(state.target)
        if boundary == 'cancel':
            state.value.cancel_event.set()
        else:
            (state.target / 'library.sqlite').unlink()
        release.set()
        _deliver_library_open(state)
        factory.assert_not_called()
        assert state.value.library is state.original
        state.value._drop.assert_not_called()
        state.value.remember_data_dir.assert_not_called()
        assert not state.value.working and not state.value.busy
        if boundary == 'cancel':
            assert (state.target / 'library.sqlite').read_bytes() == before
            assert 'cancelled before validation' in state.value.report.call_args.args[0]
        else:
            assert not (state.target / 'library.sqlite').exists()
            assert 'no longer present' in state.value.report.call_args.args[0]


@pytest.mark.parametrize('boundary', ['after-migration', 'queued-completion'])
def test_cancel_after_library_validation_retains_completed_upgrade_without_opening(classes, tmp_path, boundary):
    import sqlite3
    from contextlib import closing
    from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION

    with _library_open_worker(classes, tmp_path) as state:
        entered, release = threading.Event(), threading.Event()
        state.releases.append(release)

        def construct(path, *, semantic_ranker):
            candidate = LibraryApp(path, semantic_ranker=semantic_ranker)
            entered.set()
            assert release.wait(5)
            return candidate

        classes[0]['LibraryApp'] = construct
        assert state.value._open_data_root(state.target)
        assert entered.wait(5)
        if boundary == 'after-migration':
            state.value.cancel_event.set()
        release.set()
        _library_open_worker_finished(state)
        if boundary == 'queued-completion':
            state.value.cancel_event.set()
        assert len(state.queued) == 1
        state.queued.pop(0)()
        assert state.value.library is state.original
        state.value._drop.assert_not_called()
        state.value.remember_data_dir.assert_not_called()
        assert not state.value.working and not state.value.busy
        state.value.choice.Enable.assert_called_once()
        state.value.cancel_button.Disable.assert_called_once()
        assert 'opening was cancelled' in state.value.report.call_args.args[0]
        assert 'upgrade was retained' in state.value.report.call_args.args[0]
        with closing(sqlite3.connect(state.target / 'library.sqlite')) as db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == CURRENT_SCHEMA_VERSION


@pytest.mark.parametrize('change', ['library', 'root', 'closed', 'deleted', 'newer-job'])
def test_actual_library_open_does_not_adopt_into_stale_or_dead_host(classes, tmp_path, change):
    with _library_open_worker(classes, tmp_path) as state:
        value = state.value
        entered, release = threading.Event(), threading.Event()
        state.releases.append(release)
        candidates = []

        def construct(path, *, semantic_ranker):
            candidate = LibraryApp(path, semantic_ranker=semantic_ranker)
            candidates.append(candidate)
            entered.set()
            assert release.wait(5)
            return candidate

        classes[0]['LibraryApp'] = construct
        assert value._open_data_root(state.target)
        assert entered.wait(5)
        if change == 'library':
            value.library = SimpleNamespace(root=tmp_path / 'different', semantic_ranker=None)
        elif change == 'root':
            value.library.root = tmp_path / 'different'
        elif change == 'closed':
            value._closing = True
        elif change == 'deleted':
            value.IsBeingDeleted = lambda: True
        else:
            value._host_job_owner = marker = object()
        value.report.reset_mock()
        release.set()
        _library_open_worker_finished(state)
        while state.queued:
            state.queued.pop(0)()
        assert value.library is not candidates[0]
        value._drop.assert_not_called()
        value.remember_data_dir.assert_not_called()
        value.report.assert_not_called()
        if change in ('library', 'root'):
            assert not value.working and not value.busy and value._host_job_owner is None
            value.choice.Enable.assert_called_once()
            value.book.Enable.assert_called_once()
            value.cancel_button.Disable.assert_called_once()
        else:
            value.choice.Enable.assert_not_called()
            value.book.Enable.assert_not_called()
            value.cancel_button.Disable.assert_not_called()
            if change == 'newer-job':
                assert value.working and value.busy and value._host_job_owner is marker


def test_real_invalid_library_open_preserves_current_library_and_draft(classes, tmp_path):
    with _library_open_worker(classes, tmp_path) as state:
        damaged = b'This is not a SQLite library.'
        (state.target / 'library.sqlite').write_bytes(damaged)
        assert state.value._open_data_root(state.target)
        _deliver_library_open(state)
        assert state.value.library is state.original
        state.value._drop.assert_not_called()
        state.value.remember_data_dir.assert_not_called()
        assert (state.target / 'library.sqlite').read_bytes() == damaged
        assert 'database' in state.value.report.call_args.args[0].casefold()
        assert not state.value.working and not state.value.busy
        state.value.choice.Enable.assert_called_once()
        state.value.cancel_button.Disable.assert_called_once()


@pytest.mark.parametrize('refusal', ['confirmation', 'busy', 'closed', 'changed-during-confirmation'])
def test_library_open_refusal_submits_no_validation_or_migration(classes, tmp_path, refusal):
    with _library_open_worker(classes, tmp_path) as state:
        value = state.value
        factory = classes[0]['LibraryApp'] = Mock(wraps=LibraryApp)
        before = (state.target / 'library.sqlite').read_bytes()
        if refusal == 'confirmation':
            value._confirm.return_value = False
        elif refusal == 'busy':
            value.working = value.busy = True
        elif refusal == 'closed':
            value._closing = True
        else:
            def changed():
                value.library = SimpleNamespace(root=tmp_path / 'different', semantic_ranker=None)
                return True
            value._confirm.side_effect = changed
        if refusal == 'changed-during-confirmation':
            with pytest.raises(ValueError, match='current library folder changed'):
                value._open_data_root(state.target)
        else:
            assert value._open_data_root(state.target) is False
        assert state.futures == [] and state.queued == []
        assert (state.target / 'library.sqlite').read_bytes() == before
        factory.assert_not_called()
        value._drop.assert_not_called()
        value.remember_data_dir.assert_not_called()
        if refusal in ('busy', 'closed'):
            value._confirm.assert_not_called()


def test_library_open_keeps_remember_before_drop_failure_boundary(classes, tmp_path):
    with _library_open_worker(classes, tmp_path) as state:
        state.value.remember_data_dir.side_effect = OSError('location could not be saved')
        assert state.value._open_data_root(state.target)
        _deliver_library_open(state)
        state.value.remember_data_dir.assert_called_once_with(state.target.resolve())
        state.value._drop.assert_not_called()
        assert state.value.library is state.original
        assert not state.value.working and not state.value.busy
        assert 'location could not be saved' in state.value.report.call_args.args[0]


def test_restore_open_confirmation_uses_same_worker_for_library_validation(classes, tmp_path, monkeypatch):
    from carr_library import library_backup

    with _library_open_worker(classes, tmp_path) as state:
        value = state.value
        workspace = state.original.create_workspace('Stored library')
        state.original.add_text(workspace, 'Actual source', 'Exact restored text.')
        backup = tmp_path / 'backup'
        checksum = state.original.backup(backup)
        original_bytes = (backup / 'library.sqlite').read_bytes()
        parent = tmp_path / 'restored'
        parent.mkdir()
        dialogs = []
        for path in (backup, parent):
            dialog = Mock()
            dialog.ShowModal.return_value = classes[0]['wx'].ID_OK
            dialog.GetPath.return_value = str(path)
            dialogs.append(dialog)
        classes[0]['wx'].DirDialog = Mock(side_effect=dialogs)
        classes[0]['wx'].MessageBox.return_value = classes[0]['wx'].YES
        classes[0]['text_dialog'].return_value = checksum
        restore = library_backup.restore_backup
        restored, threads = [], []

        def restore_on_worker(*args, **kwargs):
            threads.append(threading.get_ident())
            result = restore(*args, **kwargs)
            restored.append(result)
            return result

        def construct(path, *, semantic_ranker):
            threads.append(threading.get_ident())
            return LibraryApp(path, semantic_ranker=semantic_ranker)

        monkeypatch.setattr(library_backup, 'restore_backup', restore_on_worker)
        classes[0]['LibraryApp'] = construct
        value.restore_backup(None)
        _deliver_library_open(state)
        assert value.working and value.busy and value.library is state.original
        value._drop.assert_not_called()
        value.remember_data_dir.assert_not_called()
        _deliver_library_open(state)
        assert len(restored) == 1 and value.library.root == restored[0].resolve()
        assert threads and len(threads) == 2 and len(set(threads)) == 1
        assert threads[0] != state.foreground
        assert value.library.workspaces()[0].id == workspace
        assert (backup / 'library.sqlite').read_bytes() == original_bytes
        value.remember_data_dir.assert_called_once_with(value.library.root)
        value._drop.assert_called_once()
        assert not value.working and not value.busy and value._host_job_owner is None
        assert value.choice.Enable.call_count == value.cancel_button.Disable.call_count == 2
        for dialog in dialogs:
            dialog.Destroy.assert_called_once()
