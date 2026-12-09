"""Actual keyboard/UIA/MSAA route; model transport is explicitly synthetic.

Run the separately frozen actual-Qwen probe for model answer/abstention quality.
This program makes no physical keyboard, screen-reader or model-inference claim.
"""
from argparse import ArgumentParser
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback

import wx

from carr_library.application import LibraryApp
from carr_library.providers import BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile
from carr_library.research import local_answers
from carr_library.ui import research_answers
from carr_library.ui.desktop_app import DesktopFrame


class GUIThreadInfo(ctypes.Structure):
    _fields_ = [('size', ctypes.c_uint32), ('flags', ctypes.c_uint32),
                *[(name, ctypes.c_void_p) for name in
                  ('active', 'focus', 'capture', 'menu_owner', 'move_size', 'caret')],
                ('caret_rect', ctypes.c_int32 * 4)]


class MenuItemInfo(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in ('size', 'mask', 'kind', 'state', 'identity')] + [
        (name, ctypes.c_void_p) for name in ('submenu', 'checked', 'unchecked', 'data', 'text')] + [
        ('characters', ctypes.c_uint32), ('bitmap', ctypes.c_void_p)]


class MenuBarInfo(ctypes.Structure):
    _fields_ = [('size', ctypes.c_uint32), ('rectangle', ctypes.c_int32 * 4),
                ('menu', ctypes.c_void_p), ('popup', ctypes.c_void_p), ('focused', ctypes.c_uint32)]


class NativeMenuObserver:
    """Read the owned Win32 menu independently of wx event-wrapper identity."""
    def __init__(self, user32, current_thread):
        self.api, self.current_thread = user32, current_thread
        signatures = {
            'GetForegroundWindow': (ctypes.c_void_p, []),
            'GetWindowThreadProcessId': (ctypes.c_uint32, [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]),
            'GetGUIThreadInfo': (ctypes.c_int, [ctypes.c_uint32, ctypes.POINTER(GUIThreadInfo)]),
            'GetMenu': (ctypes.c_void_p, [ctypes.c_void_p]),
            'GetMenuItemCount': (ctypes.c_int, [ctypes.c_void_p]),
            'GetMenuItemInfoW': (ctypes.c_int, [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int,
                                             ctypes.POINTER(MenuItemInfo)]),
            'GetMenuBarInfo': (ctypes.c_int, [ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32,
                                            ctypes.POINTER(MenuBarInfo)]),
            'EndMenu': (ctypes.c_int, []),
        }
        for name, (result, arguments) in signatures.items():
            function = getattr(user32, name)
            function.restype, function.argtypes = result, arguments

    def thread_state(self, owner):
        process = ctypes.c_uint32()
        thread = int(self.api.GetWindowThreadProcessId(owner, ctypes.byref(process)))
        if not owner or not thread or process.value != os.getpid():
            raise AssertionError('The native menu owner is not this process.')
        info = GUIThreadInfo(size=ctypes.sizeof(GUIThreadInfo))
        if not self.api.GetGUIThreadInfo(thread, ctypes.byref(info)):
            raise AssertionError('The owned GUI thread could not be observed.')
        return dict(owner_hwnd=owner, thread=thread, process=process.value,
            calling_thread=int(self.current_thread()), foreground_hwnd=int(self.api.GetForegroundWindow() or 0),
            flags=int(info.flags), active_hwnd=int(info.active or 0), focus_hwnd=int(info.focus or 0),
            menu_owner_hwnd=int(info.menu_owner or 0), in_menu=bool(info.flags & 0x4))

    def item(self, menu, position):
        item = MenuItemInfo(size=ctypes.sizeof(MenuItemInfo), mask=0x107)
        if not self.api.GetMenuItemInfoW(menu, position, True, ctypes.byref(item)):
            raise AssertionError('The native menu item could not be observed.')
        return dict(position=position, identity=int(item.identity), state=int(item.state),
                    kind=int(item.kind), submenu=int(item.submenu or 0))

    def snapshot(self, owner, top_index):
        result = self.thread_state(owner)
        bar = int(self.api.GetMenu(owner) or 0)
        count = self.api.GetMenuItemCount(bar) if bar else -1
        if not 0 <= top_index < count <= 64:
            raise AssertionError('The owned native menu bar changed or exceeded its bound.')
        bar_items = [self.item(bar, index) for index in range(count)]
        top = bar_items[top_index]
        info = MenuBarInfo(size=ctypes.sizeof(MenuBarInfo))
        if not self.api.GetMenuBarInfo(owner, -3, top_index + 1, ctypes.byref(info)) or info.menu != bar:
            raise AssertionError('The exact owned native menu bar could not be observed.')
        popup, popup_process = int(info.popup or 0), ctypes.c_uint32()
        popup_thread = int(self.api.GetWindowThreadProcessId(popup, ctypes.byref(popup_process))) if popup else 0
        if popup and (popup_process.value != result['process'] or popup_thread != result['thread']):
            raise AssertionError('The native popup belongs to a foreign process or GUI thread.')
        menu = top['submenu']
        count = self.api.GetMenuItemCount(menu) if menu else -1
        if not 0 < count <= 64:
            raise AssertionError('The owned native submenu changed or exceeded its bound.')
        items = [self.item(menu, index) for index in range(count)]
        result.update(menu_bar=bar, menu=menu, top_index=top_index, top_state=top['state'], items=items,
            bar_items=bar_items, bar_highlighted=[item['position'] for item in bar_items if item['state'] & 0x80],
            bar_focused=bool(info.focused & 1), top_focused=bool(info.focused & 2),
            popup_hwnd=popup, popup_thread=popup_thread, popup_process=popup_process.value,
            highlighted=[item['identity'] for item in items if item['state'] & 0x80],
            traversable=[item['identity'] for item in items
                         if not item['kind'] & 0x800 and not item['state'] & 0x3])
        return result

    def end_owned_menu(self, owner):
        # EndMenu affects the calling thread only. It also works when a native
        # popup was active but no matching wx menu wrapper reached the observer.
        before = self.thread_state(owner)
        result = dict(before=before, requested=False, status='NOT_NEEDED')
        if before['in_menu']:
            if (before['menu_owner_hwnd'] != owner or before['foreground_hwnd'] != owner
                    or before['calling_thread'] != before['thread']):
                raise AssertionError('Refusing to end a foreign native menu or GUI thread.')
            if not self.api.EndMenu():
                raise AssertionError('Windows refused to end the owned native menu.')
            result.update(requested=True, status='END_REQUESTED')
        return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--require-windows', action='store_true')
    parser.add_argument('--language', choices=('uk', 'en'), required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if args.require_windows and sys.platform != 'win32':
        raise RuntimeError('This probe requires actual Windows.')
    if sys.platform != 'win32':
        raise RuntimeError('Actual UIA and MSAA observations require Windows.')
    from native_federated_provider_smoke import validate_rows
    from probe_literature_matrix_providers import ROLES, observe
    uk = args.language == 'uk'
    labels = dict(
        title='Відповідь або підсумок за збереженими доказами' if uk else 'Answer or summarize saved evidence',
        question='Запитання або тема підсумку' if uk else 'Question or summary focus',
        task='Дослідницьке завдання' if uk else 'Research task',
        profile='Локальна модель для дослідження' if uk else 'Local research model',
        consent='Перегляньте точний локальний дослідницький запит' if uk else 'Review the exact local research request',
        request='Точні уривки, дозволені для цього локального запиту' if uk else 'Exact excerpts approved for this local request',
        result='Згенерована дослідницька чернетка та оригінальні докази' if uk else 'Generated research draft and original evidence',
        generated='згенероване судження, не перевірена цитата' if uk else 'generated reasoning, not a verified quotation',
        saving='Збереження згенерованої дослідницької нотатки' if uk else 'Saving generated research note',
        scope='Бібліотека й тема дослідження' if uk else 'Library and research topic',
    )
    checks, failures, timers, calls = [], [], [], []
    keyboard_events, button_events, native_providers, native_menus = [], [], [], []
    wx_menu_events, menu_cleanup = [], []
    state = dict(phase='consent-cancel', escaped=False, stopped=False, complete=False)
    menu_session = {}
    deadline = None
    frame = None

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS: ' + name, flush=True)

    def fail(message):
        failures.append(message)
        if frame:
            try:
                menu_cleanup.append(menu_observer.end_owned_menu(int(frame.GetHandle())))
            except Exception as exc:
                failures.append('Owned native menu cleanup: ' + str(exc))
        for window in wx.GetTopLevelWindows():
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
        gui.ExitMainLoop()

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return False
    gui = ProbeApp(False)
    simulator = wx.UIActionSimulator()
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = ctypes.c_void_p
    window_pid = ctypes.windll.user32.GetWindowThreadProcessId
    window_pid.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    window_pid.restype = ctypes.c_uint32
    current_thread = ctypes.windll.kernel32.GetCurrentThreadId
    current_thread.restype = ctypes.c_uint32
    current_thread.argtypes = []
    menu_observer = NativeMenuObserver(ctypes.windll.user32, current_thread)

    def later(callback, milliseconds=25):
        def guarded():
            if failures:
                return
            try:
                callback()
            except BaseException:
                fail(traceback.format_exc())
        timers.append(wx.CallLater(milliseconds, guarded))

    def wait_for(predicate, action, description, seconds=15):
        stop = min(deadline, monotonic() + seconds)
        def poll():
            value = predicate()
            if value:
                action(value)
            elif monotonic() >= stop:
                raise TimeoutError('Waiting for ' + description)
            else:
                later(poll)
        later(poll)

    def dialog(title, field=None):
        return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
            and w.IsShown() and w.GetTitle() == title and (field is None or hasattr(w, field))
            and owned_foreground(w)), None)

    def owned_foreground(owner):
        handle, process = int(foreground() or 0), ctypes.c_uint32()
        return (bool(owner) and handle == int(owner.GetHandle())
                and window_pid(handle, ctypes.byref(process)) and process.value == os.getpid())

    def press(key, modifiers=wx.MOD_NONE, *, owner):
        if not owned_foreground(owner):
            raise AssertionError('Only the exact owned foreground window may receive a native key.')
        if not simulator.Char(key, modifiers):
            raise AssertionError('Windows refused a native keyboard event.')
        keyboard_events.append(dict(key=key, modifiers=modifiers, owner_hwnd=int(owner.GetHandle())))

    def tab_to(control, action, *, reverse=False, remaining=40):
        if not control or not control.IsEnabled() or not control.IsShownOnScreen():
            raise AssertionError('The native keyboard target is unavailable.')
        owner = wx.GetTopLevelParent(control)
        def move(_):
            if wx.Window.FindFocus() is control:
                action()
                return
            if remaining <= 0:
                raise AssertionError('Bounded native Tab navigation did not reach ' + control.GetName())
            previous = wx.Window.FindFocus()
            press(wx.WXK_TAB, wx.MOD_SHIFT if reverse else wx.MOD_NONE, owner=owner)
            wait_for(lambda: wx.Window.FindFocus() is not previous,
                lambda _: tab_to(control, action, reverse=reverse, remaining=remaining - 1),
                'native Tab focus transition')
        wait_for(lambda: owned_foreground(owner), move, 'owned native keyboard focus')

    def click(control):
        check('native enabled button: ' + control.GetLabel(), control.IsEnabled())
        receipt = dict(hwnd=int(control.GetHandle()), id=control.GetId(), observed=False)
        button_events.append(receipt)
        def observed(event):
            # Observe the real event produced by Space; never construct or
            # dispatch a command event to invoke the product handler.
            if not receipt['observed']:
                source = event.GetEventObject()
                check('native button event handled', event.GetId() == receipt['id']
                    and source is not None and int(source.GetHandle()) == receipt['hwnd'])
                receipt['observed'] = True
            event.Skip()
        control.Bind(wx.EVT_BUTTON, observed)
        tab_to(control, lambda: press(wx.WXK_SPACE, owner=wx.GetTopLevelParent(control)))

    def observe_control(label, control, name, *, role='text', value=None, readonly=False):
        target = dict(control=label, hwnd=int(control.GetHandle()), expected_name=name,
            expected_uia_role=ROLES[role][0], expected_msaa_role=ROLES[role][1], expected_focus=True)
        if value is not None:
            target.update(expected_value=value, expected_readonly=readonly, value_pattern='multiline')
        record = dict(state=label, status='FAIL', targets=[target], rows=[])
        native_providers.append(record)
        remaining = min(15, deadline - monotonic())
        if remaining <= 0:
            raise TimeoutError('No time remains for native provider observation.')
        record['rows'] = observe(gui, [target], remaining)
        if failures:
            raise AssertionError('\n'.join(failures))
        validate_rows([target], record['rows'])
        check(label + ': actual providers preserve native focus', wx.Window.FindFocus() is control)
        record['status'] = 'PASS'

    def absent(window):
        return not window or not window.IsShown()

    with TemporaryDirectory(prefix='carr-native-research-draft-') as tmp:
        app = LibraryApp(Path(tmp) / 'library')
        workspace = app.create_workspace('Synthetic research')
        topic = app.create_topic(workspace, 'Selected evidence')
        raw = 'The synthetic reed observation lasted 37 minutes. No temperature was recorded.'
        app.add_text(workspace, 'Original edition', raw, edition='First')
        hit, = app.search(workspace, raw)
        evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Existing independent note')
        original = app.evidence(workspace, topic)[0]
        assets = {p.name: sha256(p.read_bytes()).hexdigest() for p in app.assets_dir.iterdir()}
        profile = ProviderProfile('native-fixture', 'Synthetic local transport', 'openai-compatible',
            'http://127.0.0.1:18089/v1', 'explicit-native-fixture', ('llm',), local=True)
        ProfileStore(app.root / 'api-connections.json').save(profile)

        class Transport:
            def post(self, selected, route, body, headers, *, cancelled, **options):
                calls.append(json.loads(body))
                if state['phase'] == 'stop':
                    while not cancelled():
                        sleep(.02)
                    state['stopped'] = True
                    raise InterruptedError('Synthetic model transport cooperatively stopped.')
                claim = 'Спостереження тривало 37 хвилин.' if uk else 'The observation lasted 37 minutes.'
                output = dict(schema=local_answers.SCHEMA, status='answer',
                    claims=[dict(text=claim, evidence=['E1'])], reason='')
                return json.dumps(dict(model=selected.model, choices=[dict(index=0, finish_reason='stop',
                    message=dict(role='assistant', content=json.dumps(output, ensure_ascii=False)))]),
                    ensure_ascii=False).encode('utf-8')

        frame = DesktopFrame(app, ui_language=args.language)
        frame.SetSize((1180, 900))
        frame.research_answer_actions.gateway_factory = lambda path: ProviderGateway(BudgetLedger(path), transport=Transport())
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()

        def ready():
            return not frame.working and not frame.busy

        def record_wx_menu(event, kind):
            if len(wx_menu_events) >= 512:
                raise AssertionError('The native wx menu event receipt exceeded its bound.')
            menu = event.GetMenu()
            observed = dict(kind=kind, phase=menu_session.get('phase'), identity=event.GetId(),
                target_wrapper_match=menu is not None and menu == menu_session.get('menu'),
                top_indices=[index for index in range(frame.menu_bar.GetMenuCount())
                             if frame.menu_bar.GetMenu(index) == menu])
            try:
                observed['hmenu'] = int(menu.GetHMenu()) if menu is not None and hasattr(menu, 'GetHMenu') else None
            except Exception as exc:
                observed['handle_error'] = str(exc)
            wx_menu_events.append(observed)

        def menu_opened_event(event):
            record_wx_menu(event, 'open')
            event.Skip()

        def menu_closed_event(event):
            record_wx_menu(event, 'close')
            event.Skip()

        def menu_highlight_event(event):
            record_wx_menu(event, 'highlight')
            event.Skip()

        frame.Bind(wx.EVT_MENU_OPEN, menu_opened_event)
        frame.Bind(wx.EVT_MENU_CLOSE, menu_closed_event)
        frame.Bind(wx.EVT_MENU_HIGHLIGHT_ALL, menu_highlight_event)

        def refresh_native_menu():
            receipt = menu_session['receipt']
            observed = menu_observer.snapshot(int(frame.GetHandle()), receipt['top_index'])
            if (observed['menu_bar'] != receipt['menu_bar'] or observed['menu'] != receipt['hmenu']):
                raise AssertionError('The exact native Academic menu identity changed.')
            history = receipt['native_observations']
            if not history or history[-1] != observed:
                if len(history) >= 256:
                    raise AssertionError('The native menu observation receipt exceeded its bound.')
                history.append(observed)
            active = (observed['in_menu'] and observed['menu_owner_hwnd'] == observed['owner_hwnd']
                and observed['foreground_hwnd'] == observed['owner_hwnd']
                and bool(observed['top_state'] & 0x80) and not observed['top_state'] & 0x3
                and bool(observed['popup_hwnd']))
            highlighted = observed['highlighted']
            if len(highlighted) > 1:
                raise AssertionError('The native submenu reported multiple highlighted items.')
            # Each key continuation needs a fresh highlight from this exact
            # owned popup; an earlier observation must not authorize Return.
            receipt['highlighted'] = None
            if active:
                receipt['opened'] = True
            if active and highlighted:
                identity = highlighted[0]
                if identity not in menu_session['native_ids'] or identity not in observed['traversable']:
                    raise AssertionError('The native highlight belongs to an unknown or disabled command.')
                receipt['highlighted'] = menu_session['native_ids'][identity]
                if not receipt['highlights'] or receipt['highlights'][-1] != receipt['highlighted']:
                    receipt['highlights'].append(receipt['highlighted'])
            elif receipt['opened'] and not observed['in_menu']:
                receipt['closed'] = True
            return observed

        def await_menu(epoch, phase, predicate, action):
            def observed():
                if menu_session.get('epoch') != epoch or menu_session.get('phase') != phase:
                    raise AssertionError('An obsolete native menu continuation was delivered.')
                refresh_native_menu()
                if menu_session['receipt']['closed']:
                    raise AssertionError('The Academic menu closed before its exact command was selected.')
                return predicate()
            wait_for(observed, lambda _: action(), 'native Academic menu ' + phase)

        def await_menu_bar(epoch, phase, position, action):
            def observed():
                if menu_session.get('epoch') != epoch or menu_session.get('phase') != phase:
                    raise AssertionError('An obsolete native menu-bar continuation was delivered.')
                native = refresh_native_menu()
                if menu_session['receipt']['closed']:
                    raise AssertionError('The native menu closed during menu-bar navigation.')
                return (native['in_menu'] and native['menu_owner_hwnd'] == native['owner_hwnd']
                    and native['foreground_hwnd'] == native['owner_hwnd'] and native['bar_focused']
                    and (position is None or native['bar_highlighted'] == [position]))
            wait_for(observed, lambda _: action(), 'native menu bar ' + phase)

        def invoke():
            binding = frame.keyboard_commands.bindings[research_answers.COMMAND_ID]
            check('shared command registry owns localized menu',
                binding.item.GetItemLabelText() == labels['title'] + '...')
            identity, menu = binding.item.GetId(), binding.item.GetMenu()
            check('research keyboard target is a concrete enabled native command',
                isinstance(identity, int) and identity not in (0, wx.ID_ANY, wx.ID_NONE, wx.ID_SEPARATOR)
                and binding.item.IsEnabled())
            positions = [index for index in range(frame.menu_bar.GetMenuCount())
                if frame.menu_bar.GetMenu(index) == menu]
            check('research command belongs to one native Academic menu', len(positions) == 1)
            caption = frame.menu_bar.GetMenuLabel(positions[0])
            check('both locales preserve the native Academic A mnemonic', '&a' in caption.casefold())
            # wxMSW 3.2.8 GetMSWId casts command IDs to unsigned short; menu
            # highlight events sign-extend the same WORD back to wx IDs.
            native_ids = {item.GetId() & 0xffff: item.GetId()
                          for item in menu.GetMenuItems() if not item.IsSeparator()}
            check('native Academic command IDs have no unsigned-short alias',
                len(native_ids) == sum(not item.IsSeparator() for item in menu.GetMenuItems()))
            initial = menu_observer.snapshot(int(frame.GetHandle()), positions[0])
            epoch = len(native_menus) + 1
            receipt = dict(epoch=epoch, caption=caption, target=identity, opened=False,
                closed=False, highlighted=None, selected=None, highlights=[],
                native_target=identity & 0xffff, top_index=positions[0],
                entry_keys='F10/Home/Right by actual top-menu index/Down',
                menu_bar=initial['menu_bar'], hmenu=initial['menu'], native_observations=[initial])
            native_menus.append(receipt)
            menu_session.update(epoch=epoch, phase='opening', menu=menu, receipt=receipt, native_ids=native_ids)

            def opened():
                check('native keyboard opened the actual Academic menu', receipt['opened'])
                entries = [item.GetId() for item in menu.GetMenuItems()
                    if not item.IsSeparator() and item.IsEnabled()]
                check('research command occurs once in a bounded native menu',
                    entries.count(identity) == 1 and len(entries) <= 64)
                check('native menu inventory preserves the complete enabled wx command order',
                    receipt['native_observations'][-1]['traversable'] == [entry & 0xffff for entry in entries])
                path = entries[:entries.index(identity) + 1]
                receipt['path'] = path
                def advance(position):
                    if position == len(path) - 1:
                        check('native menu highlight identifies the exact research command',
                            receipt['highlighted'] == identity)
                        receipt['selected'] = receipt['highlighted']
                        menu_session['phase'] = 'invoking'
                        def entered(value):
                            check('ordinary native research command handled', receipt['closed']
                                and receipt['selected'] == identity)
                            menu_session['phase'] = 'done'
                            question_dialog(value)
                        def closed_and_entered():
                            refresh_native_menu()
                            return dialog(labels['title'], 'question') if receipt['closed'] else None
                        wait_for(closed_and_entered, entered, 'question dialog')
                        press(wx.WXK_RETURN, owner=frame)
                        return
                    phase = 'down-' + str(position + 1)
                    menu_session['phase'] = phase
                    press(wx.WXK_DOWN, owner=frame)
                    await_menu(epoch, phase, lambda: receipt['highlighted'] == path[position + 1],
                        lambda: advance(position + 1))
                menu_session['phase'] = 'home'
                press(wx.WXK_HOME, owner=frame)
                await_menu(epoch, 'home', lambda: receipt['highlighted'] == path[0], lambda: advance(0))

            def open_by_key(_):
                def at_top(position):
                    if position == positions[0]:
                        menu_session['phase'] = 'opening'
                        press(wx.WXK_DOWN, owner=frame)
                        await_menu(epoch, 'opening', lambda: receipt['opened'], opened)
                        return
                    phase = 'bar-right-' + str(position + 1)
                    menu_session['phase'] = phase
                    press(wx.WXK_RIGHT, owner=frame)
                    await_menu_bar(epoch, phase, position + 1, lambda: at_top(position + 1))
                def bar_active():
                    menu_session['phase'] = 'bar-home'
                    press(wx.WXK_HOME, owner=frame)
                    await_menu_bar(epoch, 'bar-home', 0, lambda: at_top(0))
                menu_session['phase'] = 'bar-entry'
                press(wx.WXK_F10, owner=frame)
                await_menu_bar(epoch, 'bar-entry', None, bar_active)
            wait_for(lambda: ready() and owned_foreground(frame), open_by_key, 'owned frame before menu entry')

        def question_dialog(value):
            check('native question and task accessible names', value.question.GetName() == labels['question']
                  and value.mode.GetName() == labels['task'])
            check('native question receives keyboard focus', wx.Window.FindFocus() is value.question)
            if not state['escaped']:
                def escaped(_):
                    check('native Escape closes the question without a model or notebook change',
                        calls == [] and app.evidence(workspace, topic) == (original,))
                    state['escaped'] = True
                    invoke()
                wait_for(lambda: absent(value) and ready(), escaped, 'question closed by native Escape')
                press(wx.WXK_ESCAPE, owner=value)
                return
            question = ('Скільки хвилин тривало спостереження?' if uk else
                        'How many minutes did the observation last?')
            check('native clipboard is available for exact synthetic Unicode input', wx.TheClipboard.Open())
            try:
                check('native clipboard receives the exact synthetic question',
                    wx.TheClipboard.SetData(wx.TextDataObject(question)))
            finally:
                wx.TheClipboard.Close()
            press(ord('A'), wx.MOD_CONTROL, owner=value)
            press(ord('V'), wx.MOD_CONTROL, owner=value)
            def entered(_):
                observe_control('question-' + state['phase'], value.question, labels['question'], value=question)
                def choose():
                    press(wx.WXK_HOME, owner=value)
                    def chosen(_):
                        observe_control('task-' + state['phase'], value.mode, labels['task'], role='choice')
                        wait_for(lambda: dialog(labels['profile']), profile_dialog, 'profile selection')
                        click(value.FindWindow(wx.ID_OK))
                    wait_for(lambda: value.mode.GetSelection() == 0, chosen, 'native answer task choice')
                tab_to(value.mode, choose)
            wait_for(lambda: value.question.GetValue() == question, entered, 'exact keyboard question input')

        def profile_dialog(value):
            check('native local profile accessible name', value.GetName() == labels['profile'])
            choices, pending, visited = [], list(value.GetChildren()), 0
            while pending:
                child = pending.pop()
                visited += 1
                if visited > 64:
                    raise AssertionError('The native local profile picker exceeds its control budget.')
                if isinstance(child, wx.ListBox):
                    choices.append(child)
                pending.extend(child.GetChildren())
            check('native profile picker exposes one concrete model list', len(choices) == 1)
            def choose():
                press(wx.WXK_HOME, owner=value)
                def chosen(_):
                    wait_for(lambda: dialog(labels['consent'], 'text'), consent_dialog, 'exact consent')
                    click(value.FindWindow(wx.ID_OK))
                wait_for(lambda: value.GetSelection() == 0, chosen, 'native local model selection')
            tab_to(choices[0], choose)

        def consent_dialog(value):
            check('exact consent is native readonly text', value.text.GetName() == labels['request']
                  and not value.text.IsEditable() and wx.Window.FindFocus() is value.text)
            check('consent includes exact source but excludes notes', raw in value.text.GetValue()
                  and original.note not in value.text.GetValue())
            observe_control('consent-' + state['phase'], value.text, labels['request'],
                value=value.text.GetValue(), readonly=True)
            if state['phase'] == 'consent-cancel':
                def cancelled(_):
                    check('consent Cancel sent no request', calls == [] and app.evidence(workspace, topic) == (original,))
                    state['phase'] = 'save'
                    invoke()
                wait_for(lambda: absent(value) and ready(), cancelled, 'idle after consent Cancel')
                click(value.FindWindow(wx.ID_CANCEL))
            elif state['phase'] == 'save':
                wait_for(lambda: dialog(labels['title'], 'text'), result_dialog, 'generated draft review')
                click(value.accept)
            else:
                wait_for(lambda: len(calls) == 2 and frame.working, stop_request, 'running model request')
                click(value.accept)

        def result_dialog(value):
            check('generated draft has native accessible name and readonly focus',
                value.text.GetName() == labels['result'] and not value.text.IsEditable()
                and wx.Window.FindFocus() is value.text)
            check('generated judgment and authentic originals remain distinct',
                labels['generated'] in value.text.GetValue()
                and json.dumps(raw, ensure_ascii=False) in value.text.GetValue()
                and original.anchor.identity.revision in value.text.GetValue())
            check('preview has not changed existing notebook', app.evidence(workspace, topic) == (original,))
            observe_control('generated draft', value.text, labels['result'],
                value=value.text.GetValue(), readonly=True)
            click(value.accept)
            wait_for(lambda: ready() and len(app.evidence(workspace, topic)) == 2,
                     saved, 'ordinary notebook save')

        def saved(_):
            rows = app.evidence(workspace, topic)
            check('new saved draft preserves original note and exact source',
                  original in rows and len(calls) == 1 and any(labels['generated'] in r.note for r in rows))
            check('saved note reopens without another model request',
                  LibraryApp(app.root).evidence(workspace, topic) == rows and len(calls) == 1)
            state['phase'] = 'stop'
            invoke()

        def stop_request(_):
            check('existing native Stop control is enabled', frame.cancel_button.IsEnabled())
            click(frame.cancel_button)
            wait_for(lambda: ready() and state['stopped'], stopped, 'cooperative Stop')

        def stopped(_):
            check('Stop publishes no additional draft and performs no retry',
                  len(app.evidence(workspace, topic)) == 2 and len(calls) == 2)
            check('all original bytes remain unchanged', assets ==
                  {p.name: sha256(p.read_bytes()).hexdigest() for p in app.assets_dir.iterdir()})
            check('ordinary frame restores scope and current operation controls',
                  ready() and frame.choice.IsEnabled() and not frame.cancel_button.IsEnabled())
            check('completed Stop restores readable native status focus',
                owned_foreground(frame) and wx.Window.FindFocus() is frame.status)
            def restored_focus():
                observe_control('restored library scope', frame.choice, labels['scope'], role='choice')
                check('every keyboard button activation reached its native handler',
                    all(row['observed'] for row in button_events))
                check('every native menu attempt opened and selected its exact command',
                    all(row['opened'] and row['closed'] and row['selected'] == row['target']
                        for row in native_menus))
                state['complete'] = True
                frame.Close()
            tab_to(frame.choice, restored_focus, reverse=True)

        def open_topic(_):
            frame._open_workspace(workspace, topic)
            wait_for(lambda: ready() and frame.evidence is not None
                and frame.evidence.displayed is not None
                and frame.evidence.displayed.evidence_id == evidence,
                lambda _: invoke(), 'active saved evidence topic')

        started = monotonic()
        deadline = started + 90
        timeout = wx.CallLater(90000, lambda: fail('Native research route exceeded 90 seconds.'))
        wait_for(ready, open_topic, 'initial desktop')
        try:
            gui.MainLoop()
        finally:
            timeout.Stop()
            for timer in timers:
                timer.Stop()
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            if frame:
                if menu_cleanup:
                    try:
                        final_menu = menu_observer.thread_state(int(frame.GetHandle()))
                        menu_cleanup.append(dict(final=final_menu,
                            status='CLOSED' if not final_menu['in_menu'] else 'STILL_ACTIVE'))
                        if final_menu['in_menu']:
                            failures.append('The owned native menu remained active after failure cleanup.')
                    except Exception as exc:
                        failures.append('Final owned native menu observation: ' + str(exc))
                frame.Destroy()
                gui.ProcessPendingEvents()
    if not failures and not state['complete']:
        failures.append('The native route did not finish all phases.')
    report = dict(status='FAIL' if failures else 'PASS', language=args.language,
        platform=platform.system(), wx_version=wx.version(), checks=checks, errors=failures,
        native_keyboard='wx.UIActionSimulator; exact owned foreground only',
        keyboard_events=keyboard_events, button_key_activations=button_events,
        native_menus=native_menus, native_providers=native_providers,
        wx_menu_events=wx_menu_events, native_menu_cleanup=menu_cleanup,
        native_scenario_seconds=monotonic() - started,
        probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        provider_observer_sha256=sha256(Path(sys.modules[observe.__module__].__file__).read_bytes()).hexdigest(),
        provider_validator_sha256=sha256(Path(sys.modules[validate_rows.__module__].__file__).read_bytes()).hexdigest(),
        model_transport='SYNTHETIC_NO_NETWORK', actual_model='NOT_RUN_BY_THIS_PROBE',
        windows_native='PASS' if not failures and sys.platform == 'win32' else 'NOT_RUN',
        physical_keyboard='NOT_RUN', nvda='NOT_RUN', source_sha256={
            m.__name__: sha256(Path(m.__file__).read_bytes()).hexdigest()
            for m in (local_answers, research_answers)})
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
