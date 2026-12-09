"""Owned Windows/NVDA application-death, ordinary recovery and relocation.

Four fresh DesktopFrame processes use foreground UIActionSimulator keyboard
input. The first deliberately exits without close handlers after real Ctrl+S,
Save All and an uncommitted recovery checkpoint. Subsequent processes recover,
back up, restore and reopen through the existing native dialogs. The parent
owns NVDA and each child family, so application death cannot leak a reader.
Only disposable synthetic material is used. Physical keyboard, human listening,
power loss, private models and the installed/final application are NOT_RUN.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
import ctypes
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback


PHASES = ('save-crash', 'recover-backup', 'restore', 'reopen')
REQUIRED_MODULES = ('bootstrap', 'carr_library.application', 'carr_library.ui.desktop_app',
                    'carr_library.ui.desktop_evidence_panel', 'carr_library.ui.save_all',
                    'carr_library.evidence_drafts')
CRASH_EXIT = 73
CTRL_S_NOTE = 'Native current note saved before application death.'
SAVE_ALL_NOTE = 'Native Save All note survives application death.'
RECOVERY_NOTE = 'Uncommitted native recovery draft survives application death.'
SOURCE_TEXT = 'Exact synthetic original. Український оригінал незмінний.'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def write_json(path, value):
    """Publish diagnostic state durably before the deliberately abrupt exit."""
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    temporary = path.with_suffix(path.suffix + '.pending')
    with temporary.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def research_support():
    path = Path(__file__).with_name('native_nvda_research_smoke.py')
    spec = importlib.util.spec_from_file_location('application_recovery_nvda', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture(root):
    """Only setup uses APIs; every action claimed as UI runs in the children."""
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Plan, Scope, Step
    app = LibraryApp(root / 'library')
    workspace = app.create_workspace('Synthetic recovery library')
    topic = app.create_topic(workspace, 'Synthetic recovery topic')
    imported = app.add_text(workspace, 'Immutable recovery source', SOURCE_TEXT)
    hit, = app.search(workspace, 'Exact')
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Saved fixture baseline.')
    allowed = root / 'old-approved-output'
    allowed.mkdir()
    assistant = AssistantService(app)
    plan = Plan(Scope(workspace, output_root=allowed), (Step('library.search', {'query': 'Exact'}),))
    identity = assistant.submit(plan)
    require(assistant.run(identity).status == 'complete', 'Synthetic scoped job did not finish.')
    return dict(workspace=workspace, topic=topic, evidence=evidence,
                original_root=str(app.root), source_asset=imported['asset'],
                source_sha256=sha256(app.assets.resolve(imported['asset']).read_bytes()).hexdigest(),
                assistant_job=identity,
                assistant_sha256=sha256(assistant.store.path(identity).read_bytes()).hexdigest(),
                approved_scope=assistant.store.load(identity)['plan']['scope'])


def verify_durable(root, fixture_data, *, crashed):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService
    from carr_library.evidence_drafts import EvidenceDrafts
    app = LibraryApp(root)
    row, = app.evidence(fixture_data['workspace'], fixture_data['topic'])
    require(row.evidence_id == fixture_data['evidence'], 'Evidence identity changed.')
    require(row.note == (SAVE_ALL_NOTE if crashed else RECOVERY_NOTE), 'Wrong durable saved note.')
    draft = EvidenceDrafts(root).get(fixture_data['workspace'], fixture_data['topic'], row.evidence_id)
    require((draft is not None and draft.text == RECOVERY_NOTE and draft.matches(row))
            if crashed else draft is None, 'Recovery checkpoint is absent, stale or not cleaned after Save All.')
    require(sha256(app.assets.resolve(fixture_data['source_asset']).read_bytes()).hexdigest()
            == fixture_data['source_sha256'], 'Original source bytes changed.')
    assistant = AssistantService(app)
    require(sha256(assistant.store.path(fixture_data['assistant_job']).read_bytes()).hexdigest()
            == fixture_data['assistant_sha256'], 'Original assistant permission record changed.')
    require(assistant.store.load(fixture_data['assistant_job'])['plan']['scope']
            == fixture_data['approved_scope'], 'Approved scope changed.')
    relocated = str(app.root) != fixture_data['original_root']
    if relocated:
        require(assistant.get(fixture_data['assistant_job']).status == 'attention',
                'Relocated permissions were silently reauthorized.')
        try:
            assistant.resume(fixture_data['assistant_job'])
        except PermissionError as error:
            require('review and submit' in str(error), 'Unexpected restored permission refusal.')
        else:
            raise AssertionError('The restored job executed with old permissions.')
    return dict(note=row.note, checkpoint_present=draft is not None,
                original_sha256=fixture_data['source_sha256'],
                permission_record_sha256=fixture_data['assistant_sha256'],
                relocated=relocated, old_permission_execution='REFUSED' if relocated else 'NOT_REQUESTED')


def validate_phase(row, *, phase, pid, exit_code, source_commit, events, nvda_pid):
    """Never accept a checkpoint, missing phase, wrong PID or stale speech as PASS."""
    require(row.get('phase') == phase and row.get('product_pid') == pid
            and row.get('source_commit') == source_commit, 'Phase identity differs.')
    require(row.get('status') == ('READY_FOR_ABRUPT_EXIT' if phase == 'save-crash' else 'PASS')
            and not row.get('failures'), 'The native phase did not complete.')
    require(exit_code == (CRASH_EXIT if phase == 'save-crash' else 0), 'Unexpected application exit.')
    if phase == 'save-crash':
        require(row.get('abrupt_exit') == dict(code=CRASH_EXIT, frame_shown=True,
                    close_handlers_run=False, pending_draft=True), 'Application-death boundary is incomplete.')
    else:
        require(row.get('ordinary_close') is True, 'Fresh application did not close normally.')
    require(row.get('keyboard_events') and row.get('speech_assertions'), 'Missing native keyboard or speech evidence.')
    indexed = {event['sequence']: event for event in events}
    require(len(indexed) == len(events), 'Transcript contains duplicate sequence numbers.')
    for assertion in row['speech_assertions']:
        actual = [indexed[sequence] for sequence in assertion['sequences']]
        require(actual and all(event['kind'] == 'synth_speech' and event['pid'] == nvda_pid
                and event['synth'] == 'espeak' and event.get('focus', {}).get('process_id') == pid
                for event in actual), 'Speech did not belong to this fresh foreground application.')
        require([event['text'] for event in actual] == assertion['actual_text'], 'Speech receipt differs from transcript.')
        text = ' '.join(event['text'] for event in actual).casefold()
        require(all(part.casefold() in text for part in assertion['required_text']), 'Required NVDA speech is absent.')


def owned_actor_result(process, row):
    """Bind the GUI interpreter, including a Windows venv redirector child.

The launcher PID is not necessarily os.getpid() in a Windows virtualenv.
Only a previously retained handle from this private Job can establish the
application actor. Check membership and termination before owner cleanup can
terminate anything or release its handles; a receipt alone grants no identity.
    """
    pid = row.get('product_pid')
    require(type(pid) is int and pid in process._members, 'Application actor was not observed in the owned process family.')
    handle = process._members[pid]
    belongs = ctypes.c_int32()
    require(process._api.IsProcessInJob(handle, process._job, ctypes.byref(belongs)) and belongs.value,
            'Retained application actor does not belong to this owned Job.')
    require(process._api.WaitForSingleObject(handle, 0) == 0, 'Application actor is still running after launcher exit.')
    code = ctypes.c_uint32()
    require(process._api.GetExitCodeProcess(handle, ctypes.byref(code)), 'Application actor exit code is unavailable.')
    expected = CRASH_EXIT if row.get('phase') == 'save-crash' else 0
    require(code.value == expected and process.returncode == expected,
            f'Actor/launcher exit {code.value}/{process.returncode}; required {expected}. '
            + '; '.join(row.get('failures', ())))
    return dict(product_pid=pid, launcher_pid=process.pid, exit_code=code.value,
                launcher_exit_code=process.returncode, owned_family_pids=sorted(process._members),
                actor_identity='retained native handle; IsProcessInJob; signaled; actual GetExitCodeProcess before cleanup')


def native_chord(simulator, keys, guard, actions, wait):
    """One key edge per event-loop turn, including NVDA gesture reinjection.

UIActionSimulator.Char emits the whole chord without yielding. NVDA's native
hook can asynchronously reinject it after an early modifier release. Keep all
attempted modifiers held until their own observed turn; on failure release only
keys this helper attempted, using the existing reader probe's same discipline.
    """
    held = []
    try:
        for key in keys:
            guard()
            held.append(key)
            accepted = bool(simulator.KeyDown(key))
            actions.append(dict(event='key_down', key=key, wx_accepted=accepted))
            require(accepted, 'Native chord key-down was rejected.')
            yield from wait(lambda: True, 'native chord key-down delivery')
        for key in reversed(keys):
            guard()
            accepted = bool(simulator.KeyUp(key))
            actions.append(dict(event='key_up', key=key, wx_accepted=accepted))
            require(accepted, 'Native chord key-up was rejected.')
            held.remove(key)
            yield from wait(lambda: True, 'native chord key-up delivery')
    finally:
        for key in reversed(held):
            accepted = bool(simulator.KeyUp(key))
            actions.append(dict(event='key_up', key=key, wx_accepted=accepted, cleanup=True))


def native_folder_address(simulator, native, *, hwnd, title, destination,
                          alt_key, control_key, enter_key, type_text, actions, wait):
    """Observe delivered address text before accepting native folder navigation.

    A newly opened picker may already focus a different Edit control. An
    asynchronous Alt+D followed by an immediate class-name check can therefore
    admit the old folder. Deliver modifier edges separately, require the exact
    typed value on the retained edit, and wait for address mode to close before
    the caller may Tab to the real confirmation button.
    """
    def owned():
        require(native.title(title) == hwnd, 'The native folder address lost its owned dialog.')

    yield from native_chord(simulator, (alt_key, ord('D')), owned, actions, wait)
    yield from wait(lambda: native.title(title) == hwnd
                    and native.text(native.focus(), class_name=True).casefold() == 'edit'
                    and native.user.IsWindowVisible(native.focus())
                    and native.user.IsWindowEnabled(native.focus()), 'native folder address field')
    address = native.focus()

    def editing():
        owned()
        require(native.focus() == address, 'The native folder address focus changed before input.')

    yield from native_chord(simulator, (control_key, ord('A')), editing, actions, wait)
    editing()
    value = str(destination)
    type_text(value)
    yield from wait(lambda: native.title(title) == hwnd and native.focus() == address
                    and native.text(address) == value, 'exact native folder address text delivered')
    yield from native_chord(simulator, (enter_key,), owned, actions, wait)
    yield from wait(lambda: native.title(title) == hwnd
                    and not native.user.IsWindowVisible(address), 'native folder address navigation completed')
    return dict(address_hwnd=address, requested_path=value, exact_address_observed=True,
                address_edit_closed=True, input='native emulated foreground keyboard')


def selected_folder_address(rows, destination):
    """Require the real collapsed shell address, not just submitted edit text."""
    expected = PureWindowsPath(destination)
    observed = []
    for row in rows:
        for layer in ('uia', 'msaa'):
            value = row.get(layer, {})
            name = value.get('name')
            if value.get('result') != 'OBSERVED' or not isinstance(name, str) or not name.startswith('Address: '):
                continue
            path = name[len('Address: '):]
            require(PureWindowsPath(path) == expected, 'Native shell still shows a different folder: ' + path)
            observed.append(dict(hwnd=row['hwnd'], layer=layer, native_name=name, current_path=path))
    require(observed and len({row['hwnd'] for row in observed}) == 1,
            'One exact current shell folder was not independently observed.')
    return observed


class Foreground:
    """Read native ownership/focus; all UI changes use real keyboard input."""
    def __init__(self):
        from ctypes import wintypes
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user.IsWindowEnabled.argtypes = [wintypes.HWND]
        self.user.GetDlgCtrlID.argtypes = [wintypes.HWND]
        class GUIThreadInfo(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.DWORD), ('flags', wintypes.DWORD),
                        ('hwndActive', wintypes.HWND), ('hwndFocus', wintypes.HWND),
                        ('hwndCapture', wintypes.HWND), ('hwndMenuOwner', wintypes.HWND),
                        ('hwndMoveSize', wintypes.HWND), ('hwndCaret', wintypes.HWND),
                        ('rcCaret', wintypes.RECT)]
        self.info_type = GUIThreadInfo
        self.user.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUIThreadInfo)]
        self.callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        self.user.EnumChildWindows.argtypes = [wintypes.HWND, self.callback_type, wintypes.LPARAM]

    def owner(self):
        from ctypes import wintypes
        hwnd, pid = self.user.GetForegroundWindow(), wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(hwnd or 0), pid.value

    def text(self, hwnd, *, class_name=False):
        value = ctypes.create_unicode_buffer(2048)
        (self.user.GetClassNameW if class_name else self.user.GetWindowTextW)(hwnd, value, len(value))
        return value.value

    def title(self, expected):
        hwnd, pid = self.owner()
        return hwnd if pid == os.getpid() and self.text(hwnd) == expected else None

    def focus(self):
        value = self.info_type()
        value.cbSize = ctypes.sizeof(value)
        require(self.user.GetGUIThreadInfo(0, ctypes.byref(value)), 'Native foreground focus is unavailable.')
        return int(value.hwndFocus or 0)

    def children(self, hwnd):
        rows = []
        def append(child, _):
            rows.append(dict(hwnd=int(child), text=self.text(child),
                             class_name=self.text(child, class_name=True),
                             control_id=self.user.GetDlgCtrlID(child),
                             visible=bool(self.user.IsWindowVisible(child)),
                             enabled=bool(self.user.IsWindowEnabled(child))))
            return True
        require(self.user.EnumChildWindows(hwnd, self.callback_type(append), 0),
                'Could not inspect the owned native dialog.')
        return rows


def child(args):
    probe = research_support()
    support = probe.owned_source_support()
    require(args.source.resolve(strict=True) == support.CHECKOUT.resolve(strict=True), 'Wrong child source checkout.')
    probe.bind_owned_imports(support, 'source')
    import wx
    from carr_library.application import LibraryApp
    from carr_library.evidence_drafts import EvidenceDrafts
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.backup_dialog_labels import backup_caption
    from carr_library.ui.assistant_dialog import _UK as ASSISTANT_UK
    data = json.loads(args.fixture.read_text(encoding='utf-8'))
    output = args.output
    report = dict(status='FAIL', phase=args.phase, product_pid=os.getpid(),
                  source_commit=args.source_commit, checks=[], failures=[], keyboard_events=[], speech_assertions=[],
                  initial_anchor='Synthetic fixture and initial scope-selector focus; subsequent acceptance actions use native keyboard',
                  physical_keyboard='NOT_RUN', manual_listening='NOT_RUN')
    path = output / (args.phase + '.json')
    native = Foreground()
    timers, state = [], {}

    def phase_log(message):
        report['last_boundary'] = message
        print('PHASE', args.phase, message, flush=True)
        write_json(output / (args.phase + '-progress.json'), report)

    def fail(reason):
        if state.get('failed'):
            return
        state['failed'] = True
        report['failures'].append(reason)
        try:
            hwnd, pid = native.owner()
            report['failure_foreground'] = dict(hwnd=hwnd, pid=pid, title=native.text(hwnd),
                                                children=native.children(hwnd) if pid == os.getpid() else [])
        except BaseException:
            report['failures'].append(traceback.format_exc())
        phase_log('FAIL')
        outer = gui.GetMainLoop()
        if outer is not None:
            outer.ScheduleExit()
        for window in list(wx.GetTopLevelWindows()):
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
        # Native OS picker modal loops can outlive wx's outer loop. Escape is
        # sent only to this owned application's current native foreground.
        if native.owner()[1] == os.getpid():
            simulator.Char(wx.WXK_ESCAPE)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return False

    gui = ProbeApp(False)
    gui.SetExitOnFrameDelete(False)
    simulator = wx.UIActionSimulator()
    starting = data['original_root'] if args.phase in PHASES[:2] else str(args.sandbox / ('empty-' + args.phase))
    frame = DesktopFrame(LibraryApp(Path(starting)), ui_language=args.ui_language)
    gui.SetTopWindow(frame)
    frame.Show()
    frame.Raise()
    frame.choice.SetFocus()

    def wait(predicate, label, timeout=15):
        phase_log(label)
        yield predicate, label, timeout

    def press(key, modifiers=wx.MOD_NONE):
        hwnd, pid = native.owner()
        require(pid == os.getpid(), 'Another application owns keyboard foreground input.')
        require(simulator.Char(key, modifiers), 'Native keyboard event was rejected.')
        report['keyboard_events'].append(dict(key=key, modifiers=modifiers, foreground_hwnd=hwnd, pid=pid))

    def type_text(text):
        require(native.owner()[1] == os.getpid(), 'Typed input lost application foreground.')
        require(simulator.Text(text.encode('ascii')), 'Native ASCII input was rejected.')
        report['keyboard_events'].append(dict(typed_ascii=text, pid=os.getpid()))

    def modal(title):
        return next((w for w in wx.GetTopLevelWindows()
                     if isinstance(w, wx.Dialog) and w.IsShown() and w.GetTitle() == title), None)

    def descendants(window):
        for control in window.GetChildren():
            yield control
            yield from descendants(control)

    def named(window, name):
        rows = [control for control in descendants(window) if control.GetName() == name]
        require(len(rows) == 1, 'Expected one native control named ' + name)
        return rows[0]

    def tab_to(control, *, limit=70):
        for _ in range(limit):
            if wx.Window.FindFocus() == control:
                return
            press(wx.WXK_TAB)
            yield from wait(lambda: True, 'native Tab delivery')
        raise AssertionError('Ordinary Tab navigation did not reach ' + control.GetName())

    def speech(mark, parts, label):
        def actual():
            return [row for row in support.read_events(args.events)[mark:]
                    if row['kind'] == 'synth_speech' and row.get('focus', {}).get('process_id') == os.getpid()]
        yield from wait(lambda: all(part.casefold() in ' '.join(row['text'] for row in actual()).casefold()
                                   for part in parts), 'NVDA: ' + label, 25)
        rows = actual()
        report['speech_assertions'].append(dict(name=label, required_text=parts,
                    sequences=[row['sequence'] for row in rows], actual_text=[row['text'] for row in rows]))

    def read_note(label):
        yield from tab_to(frame.evidence.note)
        expected = frame.evidence.note.GetValue()
        mark = len(support.read_events(args.events))
        press(ord('A'), wx.MOD_CONTROL)
        yield from speech(mark, [expected], label)
        press(wx.WXK_RIGHT)
        yield from wait(lambda: frame.evidence.note.GetSelection()[0] == frame.evidence.note.GetSelection()[1]
                        and not any(wx.GetKeyState(key) for key in (wx.WXK_CONTROL, wx.WXK_ALT, wx.WXK_SHIFT)),
                        'native note selection and modifiers settled')
        require(frame.evidence.note.GetValue() == expected, 'Native note reading changed the text.')

    def choose_scope(*, recovery=False):
        yield from wait(lambda: not frame.working, 'desktop idle before scope selection')
        yield from tab_to(frame.choice)
        index = frame.scopes.index((data['workspace'], data['topic']))
        press(wx.WXK_HOME)
        for _ in range(index):
            press(wx.WXK_DOWN)
            yield from wait(lambda: True, 'scope choice keyboard delivery')
        yield from wait(lambda: frame.choice.GetSelection() == index, 'exact topic selected by keyboard')
        press(wx.WXK_TAB)
        yield from wait(lambda: isinstance(wx.Window.FindFocus(), wx.Button), 'Open selected scope keyboard focus')
        press(wx.WXK_RETURN)
        if recovery:
            yield from wait(lambda: modal('Recover research note') is not None, 'ordinary automatic recovery chooser')
            dialog = modal('Recover research note')
            choices = next(control for control in descendants(dialog) if isinstance(control, wx.ListBox))
            yield from tab_to(choices)
            mark = len(support.read_events(args.events))
            press(wx.WXK_HOME)
            yield from speech(mark, ['Recover unsaved draft'], 'ordinary recovery choice')
            press(wx.WXK_RETURN)
            yield from wait(lambda: modal('Recover research note') is None, 'keyboard recovery confirmed')
        yield from wait(lambda: frame.active == (data['workspace'], data['topic'])
                        and frame.evidence is not None and frame.evidence.displayed is not None
                        and not frame.working, 'ordinary topic opened')
        # MSW notebooks support native Ctrl+Tab from a child control.
        for _ in range(frame.book.GetPageCount()):
            if frame.book.GetCurrentPage() == frame.evidence:
                break
            press(wx.WXK_TAB, wx.MOD_CONTROL)
            yield from wait(lambda: True, 'native notebook page delivery')
        require(frame.book.GetCurrentPage() == frame.evidence, 'Native notebook navigation missed Evidence and Notes.')
        yield from tab_to(frame.evidence.note)

    def replace_note(text):
        yield from tab_to(frame.evidence.note)
        press(ord('A'), wx.MOD_CONTROL)
        type_text(text)
        yield from wait(lambda: frame.evidence.note.GetValue() == text and frame.evidence._dirty(), 'native note edit')

    def saved(text):
        return (not frame.working and not frame._save_coordinator.busy and not frame.evidence._dirty()
                and frame.library.evidence(data['workspace'], data['topic'])[0].note == text)

    def menu_action(canonical):
        matches = [(menu, item) for menu, _, rows in frame._canonical_menu_labels
                   for item, _, label in rows if label == canonical]
        require(len(matches) == 1, 'Cannot identify one ordinary menu action: ' + canonical)
        menu, selected = matches[0]
        bar = frame.GetMenuBar()
        menu_index = next(i for i in range(bar.GetMenuCount()) if bar.GetMenu(i) == menu)
        selectable = [item for item in menu.GetMenuItems() if not item.IsSeparator()]
        item_index = selectable.index(selected)
        press(wx.WXK_F10)
        yield from wait(lambda: True, 'native menu bar activation')
        press(wx.WXK_HOME)
        for _ in range(menu_index):
            press(wx.WXK_RIGHT)
            yield from wait(lambda: True, 'native menu selection')
        press(wx.WXK_DOWN)
        press(wx.WXK_HOME)
        for _ in range(item_index):
            press(wx.WXK_DOWN)
            yield from wait(lambda: True, 'native command selection')
        press(wx.WXK_RETURN)

    def directory(title, destination):
        yield from wait(lambda: native.title(title), 'ordinary folder picker: ' + title)
        hwnd = native.title(title)
        navigation_deadline = monotonic() + 15
        observation = yield from native_folder_address(simulator, native, hwnd=hwnd, title=title,
            destination=destination, alt_key=wx.WXK_ALT, control_key=wx.WXK_CONTROL,
            enter_key=wx.WXK_RETURN, type_text=type_text,
            actions=report['keyboard_events'], wait=wait)
        # Reuse the existing independent UIA/MSAA client. The old Edit may
        # disappear before the shell finishes navigation, so require its real
        # current Address toolbar before any native confirmation is pressed.
        targets = [dict(hwnd=row['hwnd']) for row in native.children(hwnd)
                   if row['class_name'] == 'ToolbarWindow32' and row['visible']]
        require(targets and len(targets) <= 16, 'Native shell address controls are unavailable or unbounded.')
        helper = Path(__file__).with_name('probe_literature_matrix_providers.py')
        spec = importlib.util.spec_from_file_location('recovery_folder_observer', helper)
        observer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(observer)
        remaining = navigation_deadline - monotonic()
        require(remaining > 0, 'Native folder navigation exceeded its unchanged fifteen-second bound.')
        observed = observer.observe(gui, targets, min(15, remaining))
        require(native.title(title) == hwnd, 'The independently observed folder dialog changed.')
        observation['shell_address'] = selected_folder_address(observed, str(destination))
        observation['provider_observations'] = observed
        report['folder_observer_sha256'] = {
            name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ('probe_literature_matrix_providers.py', 'probe_catalog_quality_providers.py')}
        report.setdefault('directory_addresses', []).append(dict(title=title, **observation))
        for _ in range(60):
            buttons = [row for row in native.children(hwnd) if row['class_name'] == 'Button'
                       and row['visible'] and row['enabled']
                       and row['text'].replace('&', '') in ('Select Folder', 'OK', 'Open')]
            require(len(buttons) == 1, 'Cannot identify the owned native folder confirmation button: ' + repr(buttons))
            if native.focus() == buttons[0]['hwnd']:
                break
            press(wx.WXK_TAB)
            yield from wait(lambda: True, 'native folder confirmation Tab')
        else:
            raise AssertionError('Native folder confirmation could not be reached by Tab.')
        press(wx.WXK_RETURN)
        yield from wait(lambda: not native.title(title), 'native folder selection accepted')

    def backup():
        tr = lambda value: backup_caption(args.ui_language, value)
        yield from menu_action('Back up all libraries')
        yield from wait(lambda: modal(tr('Complete-backup capacity')), 'ordinary backup capacity chooser')
        press(wx.WXK_RETURN)
        yield from directory(tr('Choose a parent folder for a backup of libraries and retained import jobs'),
                             args.sandbox / 'backups')
        yield from wait(lambda: modal(tr('Backup complete')), 'ordinary backup completed', 60)
        dialog = modal(tr('Backup complete'))
        reader = next(control for control in descendants(dialog) if isinstance(control, wx.TextCtrl))
        checksums = re.findall(r'(?m)^([a-f0-9]{64})\s*$', reader.GetValue())
        require(len(checksums) == 1, 'Ordinary backup result did not expose one exact checksum.')
        folders = list((args.sandbox / 'backups').glob('ResearchLibrary-backup-*'))
        require(len(folders) == 1 and str(folders[0]) in reader.GetValue(), 'Backup UI path differs from publication.')
        mark = len(support.read_events(args.events))
        press(wx.WXK_HOME, wx.MOD_CONTROL)
        press(wx.WXK_END, wx.MOD_SHIFT)
        yield from speech(mark, [tr('Backup folder: {path}').format(path=folders[0]).split(':')[0]],
                          'ordinary backup result')
        report['backup'] = dict(path=str(folders[0]), manifest_sha256=checksums[0], route='native menu and dialogs')
        press(wx.WXK_ESCAPE)
        yield from wait(lambda: modal(tr('Backup complete')) is None, 'backup result dismissed')

    def permissions():
        tr = lambda value: ASSISTANT_UK.get(value, value) if args.ui_language == 'uk' else value
        title = tr('Local assistant — review and run a bounded plan')
        original_heading = tr('Original approved scope and steps:')
        unapproved_notice = tr('The goal field contains an unapproved copy of the original steps. '
            'Choose the current library and input/output folders, edit path arguments if necessary, '
            'then choose Preview and Run to approve a new job. '
            'The saved job and its original permissions remain unchanged.')
        yield from native_chord(simulator, (wx.WXK_CONTROL, wx.WXK_ALT, ord('J')),
            lambda: require(native.owner()[1] == os.getpid(), 'Assistant chord lost native foreground ownership.'),
            report['keyboard_events'], wait)
        yield from wait(lambda: modal(title), 'ordinary local assistant accelerator')
        dialog = modal(title)
        accessible = lambda value: re.sub(r'\s*\(&.\)', '', tr(value)).replace('&', '')
        jobs = named(dialog, accessible('Saved &jobs'))
        yield from tab_to(jobs)
        press(wx.WXK_RETURN)
        yield from wait(lambda: modal(tr('Assistant jobs')), 'ordinary saved jobs picker')
        chooser = modal(tr('Assistant jobs'))
        choices = next(control for control in descendants(chooser) if isinstance(control, wx.ListBox))
        yield from tab_to(choices)
        require(choices.GetCount() == 1 and data['assistant_job'] in choices.GetString(0), 'Wrong restored scoped job.')
        press(wx.WXK_HOME)
        press(wx.WXK_RETURN)
        review = named(dialog, accessible('Plan pre&view and actual results'))
        yield from wait(lambda: wx.Window.FindFocus() == review and original_heading in review.GetValue()
                        and unapproved_notice in review.GetValue(),
                        'ordinary restored permission review')
        require(not named(dialog, accessible('&Run / resume')).IsEnabled(), 'Restored permissions enabled Run.')
        for name in ('Allowed &input folder (optional; no other folders are readable)',
                     'Chosen &output folder (required for audio, extraction or backup)'):
            require(named(dialog, accessible(name)).GetValue() == '', 'Restored path silently granted new permission.')
        require(json.dumps(data['approved_scope']['output_root'], ensure_ascii=False) in review.GetValue(),
                'Original scope not shown for review.')
        mark = len(support.read_events(args.events))
        reader = probe.NativeReadAll(wx, simulator, native.user.GetForegroundWindow,
                    report['keyboard_events'], review, original_heading, True)
        try:
            yield from wait(lambda: reader(), 'native NVDA permission reading gesture')
            yield from speech(mark, [original_heading.rstrip(':')], 'restored original permission review')
        finally:
            reader.close()
        report['permission_ui'] = dict(original_scope_visible=True, original_record_unchanged=True,
                                      unapproved_copy=True, run_disabled=True, current_folders_empty=True)
        press(wx.WXK_F4, wx.MOD_ALT)
        yield from wait(lambda: modal(title) is None, 'ordinary assistant closed')

    def scenario():
        yield from wait(lambda: native.owner()[1] == os.getpid(), 'application foreground established')
        if args.phase == 'save-crash':
            yield from choose_scope()
            yield from replace_note(CTRL_S_NOTE)
            press(ord('S'), wx.MOD_CONTROL)
            yield from wait(lambda: saved(CTRL_S_NOTE), 'Ctrl+S committed durable note')
            yield from replace_note(SAVE_ALL_NOTE)
            press(ord('S'), wx.MOD_CONTROL | wx.MOD_SHIFT)
            yield from wait(lambda: saved(SAVE_ALL_NOTE), 'Save All committed durable note')
            yield from replace_note(RECOVERY_NOTE)
            store = EvidenceDrafts(frame.library.root)
            yield from wait(lambda: (draft := store.get(data['workspace'], data['topic'], data['evidence']))
                            is not None and draft.text == RECOVERY_NOTE, 'uncommitted draft checkpoint durable')
            yield from read_note('uncommitted draft before application death')
            require(frame.IsShown() and frame.evidence._dirty() and not frame._closing,
                    'Deliberate crash did not occur in an open dirty application.')
            report['durable'] = verify_durable(frame.library.root, data, crashed=True)
            report['abrupt_exit'] = dict(code=CRASH_EXIT, frame_shown=True, close_handlers_run=False, pending_draft=True)
            report['status'] = 'READY_FOR_ABRUPT_EXIT'
            report['product_module_sha256'] = support.module_origins('source', required_modules=REQUIRED_MODULES)
            phase_log('deliberate application process death without close handlers')
            write_json(path, report)
            os._exit(CRASH_EXIT)
        elif args.phase == 'recover-backup':
            yield from choose_scope(recovery=True)
            require(frame.evidence.note.GetValue() == RECOVERY_NOTE and frame.evidence._dirty(),
                    'Recovery did not leave the exact draft unsaved for review.')
            yield from read_note('recovered uncommitted draft')
            press(ord('S'), wx.MOD_CONTROL | wx.MOD_SHIFT)
            yield from wait(lambda: saved(RECOVERY_NOTE), 'recovered draft explicitly saved with Save All')
            yield from backup()
        else:
            require(not Path(data['original_root']).exists(), 'Original root is still available during restore/reopen.')
            if args.phase == 'restore':
                backup_info = json.loads((output / 'recover-backup.json').read_text(encoding='utf-8'))['backup']
                tr = lambda value: backup_caption(args.ui_language, value)
                yield from menu_action('Restore backup to a new folder')
                yield from directory(tr('Select the backup folder'), Path(backup_info['path']))
                yield from wait(lambda: modal(tr('Verify backup')), 'ordinary manifest verification dialog')
                type_text(backup_info['manifest_sha256'])
                press(wx.WXK_RETURN)
                yield from directory(tr('Choose a parent folder for the restored libraries'), args.sandbox / 'restored')
                yield from wait(lambda: native.title(tr('Restore complete')), 'ordinary restore completion choice', 60)
                press(wx.WXK_LEFT)
                press(wx.WXK_RETURN)
                yield from wait(lambda: frame.library.root.parent == args.sandbox / 'restored'
                                and not frame.working, 'ordinary Open restored libraries completed', 30)
            else:
                target = Path(json.loads((output / 'restore.json').read_text(encoding='utf-8'))['data_root'])
                yield from menu_action('Open existing library folder')
                yield from directory(frame._library_text('Choose an existing research-library data folder'), target)
                yield from wait(lambda: frame.library.root == target and not frame.working,
                                'ordinary existing-library reopen completed', 30)
            yield from choose_scope()
            require(frame.evidence.note.GetValue() == RECOVERY_NOTE and not frame.evidence._dirty(),
                    'Relocated/reopened native note differs from committed recovery.')
            yield from read_note('restored saved note' if args.phase == 'restore' else 'fresh process reopened note')
            yield from permissions()
        report['data_root'] = str(frame.library.root)
        report['durable'] = verify_durable(frame.library.root, data, crashed=False)
        report['product_module_sha256'] = support.module_origins('source', required_modules=REQUIRED_MODULES)
        cancel_event, progress = frame.cancel_event, frame.operation_progress
        press(wx.WXK_F4, wx.MOD_ALT)
        yield from wait(lambda: not frame, 'ordinary native application close')
        require(cancel_event.is_set() and progress.closed, 'Ordinary close did not finish application cleanup.')
        report.update(status='PASS', ordinary_close=True)
        gui.ExitMainLoop()

    driver, pending = scenario(), [None]
    def step():
        if state.get('failed'):
            return
        try:
            if pending[0] is not None:
                predicate, label, deadline = pending[0]
                if predicate():
                    report['checks'].append(label)
                    pending[0] = None
                elif monotonic() >= deadline:
                    raise TimeoutError(label)
            if pending[0] is None:
                predicate, label, seconds = next(driver)
                pending[0] = predicate, label, monotonic() + seconds
            timers.append(wx.CallLater(100, step))
        except StopIteration:
            if report['status'] != 'PASS':
                fail('Native scenario ended without a complete verdict.')
        except BaseException:
            fail(traceback.format_exc())
    try:
        timers.extend((wx.CallLater(350, step), wx.CallLater(150000, fail, 'Native phase exceeded 150 seconds.')))
        gui.MainLoop()
    except BaseException:
        report['failures'].append(traceback.format_exc())
    finally:
        driver.close()
        for timer in timers:
            timer.Stop()
        if frame:
            frame.cancel_event.set()
            frame.operation_progress.close()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
            gui.Yield()
        if report['failures']:
            report['status'] = 'FAIL'
        write_json(path, report)
    return 0 if report['status'] == 'PASS' else 1


def run(args):
    require(sys.platform == 'win32', 'Native application recovery requires actual Windows.')
    probe = research_support()
    support = probe.owned_source_support()
    receipt, runner_temp, executable = support.admit_owned_runtime(args.owned_source_receipt, args.source_commit)
    require(args.source.resolve(strict=True) == support.CHECKOUT.resolve(strict=True), 'Wrong exact source checkout.')
    require(args.nvda_root.resolve(strict=True) == executable.parent, 'Wrong owned NVDA executable.')
    endpoint = support.selected_render_endpoint(receipt)
    require(endpoint is not None, 'The bound WASAPI capture endpoint is required.')
    probe.bind_owned_imports(support, 'source')
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    from carr_library.library_backup import verify_backup
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    report = dict(status='FAIL', source_commit=args.source_commit, phases=[], failures=[],
                  mode='source', ui_language=args.ui_language, owned_source_runtime=receipt,
                  physical_keyboard='NOT_RUN', manual_listening='NOT_RUN', physical_power_loss='NOT_RUN',
                  application_build='NOT_RUN', application_install='NOT_RUN',
                  fixture='synthetic single source, one note and one scoped local assistant job',
                  selected_render_endpoint=endpoint, input='native emulated foreground keyboard',
                  probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  observer_sha256=sha256(Path(__file__).with_name('nvda_capture_plugin.py').read_bytes()).hexdigest())
    nvda = events_path = None
    native = support.native_functions()
    with ExitStack() as resources:
        private = Path(resources.enter_context(TemporaryDirectory(prefix='res12-app-recovery-', dir=runner_temp)))
        resources.enter_context(support.isolated_product_locations(private))
        report['profile_isolation'] = {key: os.environ[key] for key in ('APPDATA', 'LOCALAPPDATA')}
        args.sandbox = private / 'fixture'
        args.sandbox.mkdir()
        (args.sandbox / 'backups').mkdir()
        (args.sandbox / 'restored').mkdir()
        data = fixture(args.sandbox)
        args.fixture = args.sandbox / 'fixture.json'
        write_json(args.fixture, data)
        try:
            support.require_no_nvda(native)
            nvda, events_path, identity = probe.start_nvda(args.nvda_root, args.output / 'profile',
                args.output / 'nvda.log', 'espeak', event_reader=support.read_events,
                output_device=endpoint['endpoint_id'], ui_language=args.ui_language)
            report['nvda'] = identity
            for phase in PHASES:
                phase_result = dict(phase=phase)
                report['phases'].append(phase_result)
                capture = support.create_render_capture(receipt, args.output / (phase + '.wav'))
                process = None
                try:
                    with capture, (args.output / (phase + '-console.txt')).open('wb') as log:
                        support.record_capture_boundary(phase_result, 'start')
                        command = [sys.executable, '-I', '-B', '-X', 'utf8', '-X', 'faulthandler', str(Path(__file__).resolve()),
                                   '--phase', phase, '--source-commit', args.source_commit, '--source', str(args.source),
                                   '--ui-language', args.ui_language, '--output', str(args.output),
                                   '--sandbox', str(args.sandbox), '--fixture', str(args.fixture), '--events', str(events_path)]
                        process = start_owned_process(command, stdout=log, stderr=log)
                        phase_result['launcher_pid'] = process.pid
                        deadline = monotonic() + 165
                        while process.poll() is None and monotonic() < deadline:
                            # Retain exact Job-member handles while the live app
                            # performs its native journey. Do not equate the
                            # virtualenv redirector with the GUI interpreter.
                            process._capture_members(deadline)
                            sleep(.1)
                        observed_exit = process.poll()
                        phase_result['observed_launcher_exit_code'] = observed_exit
                        require(observed_exit is not None, 'Owned application phase exceeded its 165-second process bound.')
                        phase_path = args.output / (phase + '.json')
                        require(phase_path.is_file(),
                                f'Native application exited with {observed_exit} without its complete phase receipt.')
                        row = json.loads(phase_path.read_text(encoding='utf-8'))
                        phase_result['child_status'] = row.get('status')
                        phase_result['child_failures'] = row.get('failures')
                        phase_result.update(owned_actor_result(process, row))
                        support.record_capture_boundary(phase_result, 'end')
                finally:
                    if process is not None:
                        stop_owned_process(process)
                    phase_result['render_audio'] = capture.evidence()
                audio = phase_result['render_audio']
                require(audio['status'] == 'PASS' and audio['binding_status'] == 'PASS'
                        and audio['capture_error'] is None and not audio['capture_errors']
                        and audio['signal_packets'] >= 10 and audio['nonzero_samples'] > 0
                        and audio['selected_endpoint'] == audio['binding_before'] == audio['binding_after'] == endpoint
                        and audio['cleanup'] == 'OWNED_RESOURCES_CLOSED' and audio['ended_by'] == 'owner_stop',
                        'A native phase did not produce bounded endpoint-bound WASAPI speech output.')
                require(sha256((args.output / (phase + '.wav')).read_bytes()).hexdigest() == audio['wav_sha256'],
                        'Captured waveform does not match its evidence receipt.')
                validate_phase(row, phase=phase, pid=phase_result['product_pid'], exit_code=phase_result['exit_code'],
                               source_commit=args.source_commit, events=support.read_events(events_path), nvda_pid=nvda.pid)
                phase_result['receipt_sha256'] = sha256(phase_path.read_bytes()).hexdigest()
                phase_result['status'] = 'PASS'
                phase_result['parent_durable_recheck'] = verify_durable(
                    Path(data['original_root']) if phase == 'save-crash' else Path(row['data_root']), data,
                    crashed=phase == 'save-crash')
                if phase == 'recover-backup':
                    backup = row['backup']
                    verify_backup(Path(backup['path']), backup['manifest_sha256'])
                    Path(data['original_root']).rename(args.sandbox / 'detached-original-library')
                    shutil.rmtree(args.sandbox / 'old-approved-output')
                    report['original_root_detached_before_restore'] = not Path(data['original_root']).exists()
                if phase in ('restore', 'reopen'):
                    require(row.get('permission_ui') == dict(original_scope_visible=True, original_record_unchanged=True,
                            unapproved_copy=True, run_disabled=True, current_folders_empty=True),
                            'Ordinary restored permission UI was not qualified.')
                write_json(args.output / 'progress.json', report)
            report['status'] = 'PASS'
        except BaseException:
            report['failures'].append(traceback.format_exc())
        finally:
            if nvda is not None:
                report['nvda_shutdown'] = {}
                try:
                    support.shutdown_owned_nvda(nvda, native, report['nvda_shutdown'])
                except BaseException:
                    report['failures'].append(traceback.format_exc())
                finally:
                    stop_owned_process(nvda)
            if events_path is not None:
                try:
                    events = support.read_events(events_path, complete=True)
                    require(events and events[-1]['kind'] == 'observer_stopped'
                            and all(row['pid'] == nvda.pid for row in events), 'Owned NVDA transcript did not finish.')
                    require(events[-1]['configured_output_device'] == endpoint['endpoint_id'], 'NVDA endpoint changed.')
                    support.validate_voice(events[-1], args.ui_language)
                    report['transcript_sha256'] = sha256(events_path.read_bytes()).hexdigest()
                except BaseException:
                    report['failures'].append(traceback.format_exc())
            support.application_identity('source', require_uninstalled=True)
            if report['failures']:
                report['status'] = 'FAIL'
            write_json(args.output / 'result.json', report)
    print(json.dumps(dict(status=report['status'],
                         phases=[{key: row.get(key) for key in ('phase', 'status', 'product_pid', 'exit_code')}
                                 for row in report['phases']], failures=report['failures']),
                     ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=PHASES)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ui-language', choices=('en', 'uk'), default='en')
    parser.add_argument('--owned-source-receipt', type=Path)
    parser.add_argument('--nvda-root', type=Path)
    parser.add_argument('--sandbox', type=Path)
    parser.add_argument('--fixture', type=Path)
    parser.add_argument('--events', type=Path)
    args = parser.parse_args()
    require(re.fullmatch(r'[0-9a-f]{40}', args.source_commit), 'An exact source SHA is required.')
    if args.phase:
        require(all((args.sandbox, args.fixture, args.events)), 'Child phase requires its owned paths.')
        return child(args)
    require(args.owned_source_receipt is not None and args.nvda_root is not None,
            'The full probe requires the signed owned runtime receipt and official NVDA.')
    return run(args)


if __name__ == '__main__':
    import faulthandler
    # COM can raise a handled native exception while another Python worker is
    # changing frames. Asynchronous all-thread traceback traversal can itself
    # crash CPython (https://github.com/python/cpython/issues/116008). Retain
    # fatal diagnostics for the faulting thread without reading other live
    # stacks. Actual native process exits remain independently required above.
    faulthandler.enable(all_threads=False)
    raise SystemExit(main())
