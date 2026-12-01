"""Component tests: live menu changes while a desktop job owns control state."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_res13_job_control_state import Bar, frame, setup
from test_res13_job_settlement import settle


class Item:
    def __init__(self, identifier, *, enabled=True, submenu=None):
        self.identifier = identifier
        self.enabled = enabled
        self.submenu = submenu

    def GetId(self):
        return self.identifier

    def IsEnabled(self):
        return self.enabled

    def IsSeparator(self):
        return False

    def GetSubMenu(self):
        return self.submenu


class Menu:
    def __init__(self, *items):
        self.items = items

    def GetMenuItems(self):
        return self.items


def manager_for(owner, item=None):
    from carr_library.ui.keyboard_settings import KeyboardManager
    manager = object.__new__(KeyboardManager)
    manager.frame = owner
    manager.bindings = {} if item is None else {'command': SimpleNamespace(item=item)}
    owner.GetMenuBar = lambda: owner.menu_bar
    owner.IsEnabled = lambda: True
    return manager


def add_menu(owner, menu, enabled, position):
    bar = owner.menu_bar
    bar.enabled[menu] = enabled
    if position == 'replace':
        bar.menus[0] = menu
    else:
        bar.menus.insert(0 if position == 'first' else len(bar.menus), menu)


@pytest.mark.parametrize('mask', range(16))
@pytest.mark.parametrize('order', [(1, 0, 2, 3), (3, 2, 0, 1), (2, 3, 1, 0)])
@pytest.mark.parametrize('progress', [False, True])
def test_control_callback_reorders_menus_before_lock(frame, mask, order, progress):
    owner, queued, future, _, done, failed = frame
    menus, enabled = setup(owner, mask, progress)
    disable = owner.choice.Disable

    def reorder():
        disable()
        owner.menu_bar.menus = [menus[i] for i in order]

    owner.choice.Disable = reorder
    owner.run_job('Job', lambda: 'result', done.append, failed.append)
    assert owner.working
    assert owner.menu_bar.enabled == {m: progress and i == 1 and enabled[i]
                                     for i, m in enumerate(menus)}
    future.set_result('result')
    queued.pop()()
    assert not owner.working and done == ['result'] and not failed
    assert owner.menu_bar.enabled == dict(zip(menus, enabled))


def run_locale_refresh(owner, monkeypatch, language):
    import carr_library.ui
    from carr_library.ui import menu_localization as locale
    source = Path(next(iter(carr_library.ui.__path__))) / 'desktop_app.py'
    desktop = next(n for n in ast.parse(source.read_text(encoding='utf-8')).body
                   if isinstance(n, ast.ClassDef) and n.name == 'DesktopFrame')
    method = next(n for n in desktop.body if isinstance(n, ast.FunctionDef)
                  and n.name == 'set_interface_language')
    env = dict(__package__='carr_library.ui')
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), 'exec'), env)
    monkeypatch.setattr(locale, 'UI_LANGUAGES', ('en', 'uk'), raising=False)
    monkeypatch.setattr(locale, 'refresh_menu_labels', lambda bar, old: old, raising=False)
    monkeypatch.setattr(locale, 'apply_menu_language', lambda *args: None, raising=False)
    owner.keyboard_commands = None
    owner.apply_workspace_language = lambda: None
    owner.SetTitle = lambda text: None
    owner.cancel_button.SetLabel = lambda text: None
    owner.cancel_button.SetName = lambda text: None
    env['set_interface_language'](owner, language)
    assert owner.ui_language == language


@pytest.mark.parametrize('new_enabled', [False, True])
@pytest.mark.parametrize('progress', [False, True])
@pytest.mark.parametrize('position', ['first', 'last', 'replace'])
@pytest.mark.parametrize('outcome', ['success', 'failure', 'cancelled'])
@pytest.mark.parametrize('trigger', ['discovery', 'locale'])
def test_live_refresh_locks_new_menu_and_restores_its_original_state(
        frame, monkeypatch, new_enabled, progress, position, outcome, trigger):
    owner, queued, future, _, done, failed = frame
    menus, enabled = setup(owner, 15, progress)
    owner.run_job('Job', lambda: 'result', done.append, failed.append)
    added = object()
    add_menu(owner, added, new_enabled, position)
    if trigger == 'discovery':
        from carr_library.ui import keyboard_settings as keyboard
        manager = manager_for(owner)
        monkeypatch.setattr(keyboard, 'MAIN_COMMANDS', ())
        monkeypatch.setattr(keyboard, '_menu_items', lambda menu: ())
        owner.menu_bar.GetMenuLabel = lambda i: 'Synthetic'
        manager._discover()
        manager._discover()  # A second refresh must not overwrite the original state.
    else:
        run_locale_refresh(owner, monkeypatch, 'uk')
        run_locale_refresh(owner, monkeypatch, 'en')
    assert owner.working and not owner.menu_bar.enabled[added]
    assert owner.menu_bar.enabled[menus[1]] == progress
    owner.menu_bar.menus.reverse()
    settle(future, outcome)
    queued.pop()()
    assert not owner.working
    assert owner.menu_bar.enabled[added] == new_enabled
    for menu, state in zip(menus, enabled):
        if menu in owner.menu_bar.menus:
            assert owner.menu_bar.enabled[menu] == state
    assert done == (['result'] if outcome == 'success' else [])
    assert failed == ([] if outcome == 'success' else [future.exception()])


@pytest.mark.parametrize('progress', [False, True])
@pytest.mark.parametrize('help_enabled', [False, True])
@pytest.mark.parametrize('kind', ['original_help', 'original_library', 'new_menu', 'replacement_bar'])
@pytest.mark.parametrize('item_enabled', [False, True])
def test_managed_dispatch_cannot_bypass_active_job_menu_policy(
        progress, help_enabled, kind, item_enabled):
    from carr_library.ui.job_control_state import JobControlState
    item = Item(17, enabled=item_enabled)
    library, help_menu, other = (Menu(item) if kind == 'original_library' else Menu(),
                                 Menu(item) if kind in ('original_help', 'replacement_bar') else Menu(),
                                 Menu(item) if kind == 'new_menu' else Menu())
    owner = SimpleNamespace(menu_bar=Bar([library, help_menu], [True, help_enabled]),
                            _canonical_menu_labels=[(help_menu, '&Help', ())])
    manager = manager_for(owner, item)
    snapshot = owner._job_control_state = JobControlState(owner)
    snapshot.lock(owner, keep_help=progress)
    if kind == 'new_menu':
        add_menu(owner, other, True, 'first')
    elif kind == 'replacement_bar':
        owner.menu_bar = Bar([help_menu], [True])
    elif kind == 'original_library':
        owner.menu_bar.enabled[library] = True  # Simulate another module re-enabling it.
    expected = kind == 'original_help' and progress and help_enabled and item_enabled
    assert manager.available('command') == expected
    if not expected:
        assert manager.invoke('command') is False  # No native event can be constructed.
    owner._job_control_state = None
    snapshot.restore(owner)
    if kind == 'original_help':
        assert manager.available('command') == (help_enabled and item_enabled)
    else:
        assert manager.available('command') == item_enabled


def test_refresh_does_not_enable_help_disabled_after_job_started():
    from carr_library.ui.job_control_state import JobControlState
    menu = Menu()
    owner = SimpleNamespace(menu_bar=Bar([menu], [True]), _canonical_menu_labels=[(menu, '&Help', ())])
    snapshot = JobControlState(owner)
    snapshot.lock(owner, keep_help=True)
    owner.menu_bar.enabled[menu] = False
    snapshot.reconcile_menus(owner)
    assert not owner.menu_bar.enabled[menu]
    snapshot.restore(owner)
    assert owner.menu_bar.enabled[menu]


def test_unobserved_new_menu_is_not_mutated_by_old_job_restore():
    from carr_library.ui.job_control_state import JobControlState
    original, added = Menu(), Menu()
    owner = SimpleNamespace(menu_bar=Bar([original], [True]))
    snapshot = JobControlState(owner)
    snapshot.lock(owner, keep_help=False)
    add_menu(owner, added, True, 'first')
    snapshot.restore(owner)
    assert owner.menu_bar.enabled == {original: True, added: True}


def test_replacement_bar_stays_unowned_by_old_job():
    from carr_library.ui.job_control_state import JobControlState
    original, added = Menu(), Menu()
    owner = SimpleNamespace(menu_bar=Bar([original], [True]))
    snapshot = JobControlState(owner)
    snapshot.lock(owner, keep_help=False)
    owner.menu_bar = Bar([added], [True])
    snapshot.reconcile_menus(owner)
    snapshot.restore(owner)
    assert owner.menu_bar.enabled == {added: True}


@pytest.mark.parametrize('ancestor_enabled', [False, True])
@pytest.mark.parametrize('duplicate', [False, True])
def test_active_help_keeps_nested_identity_and_ambiguity_checks(ancestor_enabled, duplicate):
    from carr_library.ui.job_control_state import JobControlState
    action = Item(17)
    submenu = Menu(action)
    help_menu = Menu(Item(18, enabled=ancestor_enabled, submenu=submenu))
    other = Menu(Item(17)) if duplicate else Menu(Item(19))
    owner = SimpleNamespace(menu_bar=Bar([help_menu, other], [True, True]),
                            _canonical_menu_labels=[(help_menu, '&Help', ())])
    manager = manager_for(owner, action)
    owner._job_control_state = snapshot = JobControlState(owner)
    snapshot.lock(owner, keep_help=True)
    assert manager.available('command') == (ancestor_enabled and not duplicate)


def test_original_help_managed_dispatch_uses_existing_event_handler(monkeypatch):
    import sys
    from carr_library.ui.job_control_state import JobControlState
    action = Item(17)
    help_menu = Menu(action)
    owner = SimpleNamespace(menu_bar=Bar([help_menu], [True]),
                            _canonical_menu_labels=[(help_menu, '&Help', ())])
    manager = manager_for(owner, action)
    owner._job_control_state = snapshot = JobControlState(owner)
    snapshot.lock(owner, keep_help=True)
    dispatched = []

    class Event:
        def __init__(self, event_type, identifier):
            self.event_type = event_type
            self.identifier = identifier

        def SetEventObject(self, value):
            self.owner = value

    def process(event):
        dispatched.append((event.event_type, event.identifier, event.owner))
        return True

    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        CommandEvent=Event, EVT_MENU=SimpleNamespace(typeId=83)))
    owner.GetEventHandler = lambda: SimpleNamespace(ProcessEvent=process)
    assert manager.invoke('command') is True
    assert dispatched == [(83, 17, owner)]
