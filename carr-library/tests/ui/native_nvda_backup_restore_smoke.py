"""Owned Windows keyboard/NVDA route through ordinary backup and restore UI.

Only disposable authored fixtures are used. The application is imported from
an exact admitted checkout; the portable NVDA and audio endpoint are those of
the existing signed source-acceptance runtime. Native directory pickers,
checksum entry, completion decisions, opening and restored permissions are
never replaced with test dialogs or handler calls. The initial data fixture
is programmatic. Physical keyboards and human listening remain NOT_RUN.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
import ctypes
import faulthandler
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback


def load_research_support():
    path = Path(__file__).with_name('native_nvda_research_smoke.py')
    spec = importlib.util.spec_from_file_location('backup_native_research_support', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def retire_owned_reader(gui, frame, process, native, support, report, state):
    """Keep the accessibility server dispatching until its reader exits."""
    support.require(gui.IsMainLoopRunning(),
                    'Reader shutdown requires the live native GUI dispatcher.')
    report['nvda_shutdown'] = {}
    future = frame.executor.submit(support.shutdown_owned_nvda,
                                   process, native, report['nvda_shutdown'])
    state['nvda_shutdown_future'] = future
    # The helper retains its 15-second graceful deadline and 10-second failure
    # cleanup. Only its blocking wait moves off the accessibility GUI thread.
    yield (future.done, 'owned NVDA shutdown with native GUI dispatch', 27)
    future.result()
    support.require(gui.IsMainLoopRunning() and report['nvda_shutdown']['status'] == 'PASS'
                    and not report['nvda_shutdown']['forced_termination']
                    and report['nvda_shutdown']['owned_pid'] == process.pid
                    and process.returncode == 0,
                    'Owned NVDA did not exit normally with native GUI dispatch.')
    report['nvda_shutdown_dispatch'] = 'native_main_loop'
    frame.cancel_event.set()
    frame.executor.shutdown(wait=True, cancel_futures=True)
    hwnd = frame.GetHandle()
    support.require(hwnd and native.IsWindow(hwnd), 'The desktop has no live native HWND.')
    gui.SetTopWindow(None)
    support.require(frame.Close(), 'The desktop refused normal close.')
    progress = frame.operation_progress
    progress_closed = bool(progress.closed)
    progress_timer_stopped = not progress.timer.IsRunning()
    support.require(frame._closing and progress_closed and progress_timer_stopped,
                    'The desktop did not stop progress callbacks before destruction.')
    yield (lambda: not native.IsWindow(hwnd), 'desktop completed native retirement', 20)
    lifetime = dict(hwnd=int(hwnd), destroyed=not bool(native.IsWindow(hwnd)),
                    progress_closed=progress_closed, progress_timer_stopped=progress_timer_stopped,
                    main_loop_running=bool(gui.IsMainLoopRunning()),
                    exit_on_frame_delete=bool(gui.GetExitOnFrameDelete()),
                    initiation='production_close_handler')
    support.require(all(lifetime[key] for key in ('destroyed', 'progress_closed',
                    'progress_timer_stopped', 'main_loop_running'))
                    and not lifetime['exit_on_frame_delete'],
                    'The desktop did not finish bounded native retirement.')
    report['desktop_retirement'] = lifetime


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--nvda-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--owned-source-receipt', type=Path, required=True)
    parser.add_argument('--ui-language', choices=('en', 'uk'), required=True)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = dict(status='FAIL', checks=[], failures=[], keyboard_events=[], speech_assertions=[],
                  ui_language=args.ui_language, source_commit=args.source_commit,
                  physical_keyboard='NOT_RUN', manual_listening='NOT_RUN',
                  application_build='NOT_RUN', application_install='NOT_RUN',
                  crash='NOT_RUN: separate D15-C process-death receipt',
                  folder_picker='NOT_RUN', permission_ui='NOT_RUN')
    resources = ExitStack()
    support = native = gui = frame = process = capture = sampler = events_path = None
    capture_started = False
    driver = None
    timers = []
    held_reader = None
    vault = remote = owned_secret = None
    network_events = []
    state = {'failed': False}
    try:
        if sys.platform != 'win32':
            raise RuntimeError('Actual Windows and owned native prerequisites are required.')
        faulthandler.enable()
        faulthandler.dump_traceback_later(60, repeat=True)
        research = load_research_support()
        support = research.owned_source_support()
        receipt, runner_temp, executable = support.admit_owned_runtime(
            args.owned_source_receipt, args.source_commit)
        checkout = support.CHECKOUT.resolve(strict=True)
        support.require(args.source.resolve(strict=True) == checkout,
                        'Backup acceptance must execute the admitted exact checkout.')
        support.require(args.nvda_root.resolve(strict=True) == executable.parent,
                        'Only the admitted official portable NVDA may be started.')
        endpoint = support.selected_render_endpoint(receipt)
        private = Path(resources.enter_context(TemporaryDirectory(
            prefix='res12-native-backup-', dir=runner_temp)))
        resources.enter_context(support.isolated_product_locations(private))
        native = support.native_functions()
        support.require_no_nvda(native)
        report.update(support.application_identity('source', require_uninstalled=True),
                      mode='source', source_override=str(checkout), owned_source_contract=True,
                      owned_source_runtime=receipt, selected_render_endpoint=endpoint,
                      product_pid=os.getpid(), probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                      research_support_sha256=sha256(Path(research.__file__).read_bytes()).hexdigest(),
                      owned_support_sha256=sha256(Path(support.__file__).read_bytes()).hexdigest(),
                      profile_isolation={key: os.environ[key] for key in ('APPDATA', 'LOCALAPPDATA')})
        report['initial_product_module_sha256'] = research.bind_owned_imports(support, 'source')
        import wx
        from carr_library.application import LibraryApp
        from carr_library.assistant import AssistantService, Plan, Scope, Step
        from carr_library.ui.desktop_app import DesktopFrame
        from carr_library.ui.backup_dialog_labels import backup_caption
        from carr_library.ui.keyboard_labels import dialog_text
        from carr_library.ui.studio_dialog_language import accessible_caption
        from carr_library.ui.assistant_dialog import _UK as assistant_uk
        from carr_library.ui.api_connection_labels import UK as provider_uk
        from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore,
            ProviderError, ProviderProfile, ProviderRequest, WindowsCredentialVault)
        from ctypes import wintypes

        support.require(wx.Platform == '__WXMSW__', 'A real Windows wx build is required.')
        native.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        native.GetWindowTextW.restype = ctypes.c_int
        native.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
        native.GetDlgItem.restype = wintypes.HWND
        native.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        native.GetClassNameW.restype = ctypes.c_int
        native.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
        native.IsChild.restype = wintypes.BOOL
        native.GetDlgCtrlID.argtypes = [wintypes.HWND]
        native.GetDlgCtrlID.restype = ctypes.c_int
        class GuiThreadInfo(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.DWORD), ('flags', wintypes.DWORD),
                        ('hwndActive', wintypes.HWND), ('hwndFocus', wintypes.HWND),
                        ('hwndCapture', wintypes.HWND), ('hwndMenuOwner', wintypes.HWND),
                        ('hwndMoveSize', wintypes.HWND), ('hwndCaret', wintypes.HWND),
                        ('rcCaret', wintypes.RECT)]
        native.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GuiThreadInfo)]
        native.GetGUIThreadInfo.restype = wintypes.BOOL

        def title(hwnd):
            text = ctypes.create_unicode_buffer(2048)
            native.GetWindowTextW(hwnd, text, len(text))
            return text.value

        def foreground(title_text=None):
            hwnd = native.GetForegroundWindow()
            if not hwnd or support.window_pid(native, hwnd) != os.getpid():
                return None
            return hwnd if title_text is None or title(hwnd) == title_text else None

        def native_focus():
            hwnd = foreground()
            if hwnd is None:
                return None
            thread = native.GetWindowThreadProcessId(hwnd, None)
            info = GuiThreadInfo(cbSize=ctypes.sizeof(GuiThreadInfo))
            if not native.GetGUIThreadInfo(thread, ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            return info.hwndFocus

        def fail(reason):
            if state['failed']:
                return
            state['failed'] = True
            report['failures'].append(reason)
            report['failed_foreground'] = {'title': title(foreground()) if foreground() else None}
            print('FAIL: ' + reason, flush=True)
            (output / 'failure.json').write_text(json.dumps({
                'status': 'FAIL', 'source_commit': args.source_commit,
                'active_wait': report.get('active_wait'), 'reason': reason,
                'foreground': report['failed_foreground'],
            }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            for timer in timers:
                timer.Stop()
            if held_reader is not None:
                held_reader.close(suppress_errors=True)
            if gui is not None:
                loop = gui.GetMainLoop()
                if loop is not None:
                    loop.ScheduleExit()
            # YES_NO has no Cancel and ignores WM_CLOSE. On failure, accept
            # only the actual focused Open later button, then dismiss only
            # its known read-only receipt. Other owned modals receive Escape.
            # These cleanup keys can never turn the failed route into a pass.
            try:
                hwnd = foreground()
                focused = native_focus()
                if hwnd and frame is not None and hwnd != frame.GetHandle():
                    if (title(hwnd) == tr('Restore complete') and focused
                            and native.IsChild(hwnd, focused)
                            and support.window_pid(native, focused) == os.getpid()
                            and title(focused).replace('&', '') == tr('Open later')):
                        def dismiss_owned_receipt():
                            try:
                                receipt = receipt_dialog(tr('Restore complete'))
                                if receipt is not None and foreground() == receipt.GetHandle():
                                    press(wx.WXK_ESCAPE)
                            except BaseException:
                                report['failures'].append(traceback.format_exc())
                        timers.append(wx.CallLater(250, dismiss_owned_receipt))
                        press(wx.WXK_RETURN)
                        report['failure_cleanup'] = 'Native default Open later, then owned receipt Escape.'
                    elif title(hwnd) == at('Local assistant — review and run a bounded plan'):
                        press(wx.WXK_F4, wx.MOD_ALT)
                        report['failure_cleanup'] = 'Native Alt+F4 in the owned assistant dialog.'
                    else:
                        press(wx.WXK_ESCAPE)
                        report['failure_cleanup'] = 'Native Escape in the owned foreground dialog.'
            except BaseException:
                report['failures'].append(traceback.format_exc())

        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return False

        gui = ProbeApp(False)
        gui.SetExitOnFrameDelete(False)
        simulator = wx.UIActionSimulator()
        tr = lambda value: backup_caption(args.ui_language, value)
        kb = lambda value: dialog_text(args.ui_language, value)
        at = lambda value: assistant_uk.get(value, value) if args.ui_language == 'uk' else value
        pt = lambda value: provider_uk.get(value, value) if args.ui_language == 'uk' else value

        def network_audit(event, arguments):
            # There is no provider request in this recovery route. Observe and
            # fail any attempted Python socket/DNS operation in the product
            # process. Do not retain destinations or credential-bearing data.
            if event in ('socket.connect', 'socket.getaddrinfo'):
                network_events.append(event)
                raise RuntimeError('Unexpected network attempt in the offline recovery route.')
        sys.addaudithook(network_audit)

        def check(name, condition):
            if not condition:
                raise AssertionError(name)
            report['checks'].append(name)
            print('PASS: ' + name, flush=True)

        def wait(predicate, label, timeout=12):
            report['active_wait'] = label
            if label != 'native keyboard event delivery':
                print('WAIT: ' + label, flush=True)
            yield predicate, label, timeout

        def settle(seconds=.20):
            until = monotonic() + seconds
            yield from wait(lambda: monotonic() >= until, 'native keyboard event delivery', seconds + 2)

        def press(code, modifiers=wx.MOD_NONE):
            hwnd = foreground()
            if hwnd is None:
                raise RuntimeError('Refusing keyboard input outside the exact test process.')
            if not simulator.Char(code, modifiers):
                raise RuntimeError('Windows rejected the requested native keyboard event.')
            report['keyboard_events'].append({'key': code, 'modifiers': modifiers,
                                              'foreground': int(hwnd), 'title': title(hwnd)})

        def type_ascii(value):
            if foreground() is None or not value.isascii():
                raise RuntimeError('Typing requires owned foreground and an ASCII fixture.')
            if not simulator.Text(value.encode('ascii')):
                raise RuntimeError('Windows rejected the typed fixture.')
            report['keyboard_events'].append({'typed_ascii': value})

        def descendants(window):
            yield window
            for child in window.GetChildren():
                yield from descendants(child)

        def named(window, name):
            found = [child for child in descendants(window) if child.GetName() == name]
            if len(found) != 1:
                raise AssertionError(f'Expected one native control named {name!r}, found {len(found)}.')
            return found[0]

        def modal(name):
            return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
                         and w.IsShown() and w.GetTitle() == name), None)

        def receipt_dialog(name):
            window = modal(name)
            return window if window is not None and any(
                isinstance(child, wx.TextCtrl) and child.GetName() == name
                for child in descendants(window)) else None

        def tab_to(control):
            check('keyboard target is enabled and visible: ' + control.GetName(),
                  control.IsEnabled() and control.IsShownOnScreen())
            for _ in range(64):
                if wx.Window.FindFocus() == control:
                    return
                press(wx.WXK_TAB)
                yield from settle(.10)
            raise AssertionError('Tab did not reach ' + control.GetName())

        marks = {}
        def mark(name):
            marks[name] = len(support.read_events(events_path))

        def rows_since(name):
            return [row for row in support.read_events(events_path)[marks[name]:]
                    if row['kind'] == 'synth_speech' and row['pid'] == process.pid
                    and row.get('focus', {}).get('process_id') == os.getpid()]

        def heard(name, parts):
            text = ' '.join(row['text'] for row in rows_since(name)).casefold()
            return all(part.casefold() in text for part in parts)

        def speech(name, parts, label):
            yield from wait(lambda: heard(name, parts), 'NVDA speech: ' + label)
            rows = rows_since(name)
            report['speech_assertions'].append({'name': label, 'required_text': parts,
                'sequences': [row['sequence'] for row in rows], 'actual_text': [row['text'] for row in rows]})

        def read_notice(control, phrase, name):
            nonlocal held_reader
            yield from tab_to(control)
            mark(name)
            held_reader = research.NativeReadAll(wx, simulator, native.GetForegroundWindow,
                report['keyboard_events'], control, phrase)
            completed = False
            try:
                yield from wait(lambda: held_reader() and heard(name, [phrase]), 'NVDA read: ' + name)
                yield from speech(name, [phrase], name)
                completed = True
            finally:
                held_reader.close(suppress_errors=not completed)
                held_reader = None

        def command(english):
            press(ord('P'), wx.MOD_CONTROL | wx.MOD_SHIFT)
            yield from wait(lambda: modal(kb('Find a command')), 'ordinary command launcher')
            launcher = modal(kb('Find a command'))
            query = named(launcher, kb('Search commands by name'))
            results = named(launcher, kb('Matching commands and shortcuts'))
            check('command launcher starts in its actual named query', wx.Window.FindFocus() == query)
            type_ascii(english)
            yield from wait(lambda: results.GetCount() == 1, 'unique ordinary command: ' + english)
            run = launcher.FindWindow(wx.ID_OK)
            yield from tab_to(run)
            press(wx.WXK_SPACE)
            yield from settle()

        def directory(name, path):
            # Address-bar entry and tab navigation operate the actual native
            # Windows folder dialog; no folder-return value is injected.
            yield from wait(lambda: foreground(name), 'actual Windows folder chooser: ' + name)
            hwnd = foreground(name)
            class_name = ctypes.create_unicode_buffer(128)
            native.GetClassNameW(hwnd, class_name, len(class_name))
            check('real owned Windows directory dialog', class_name.value == '#32770')
            press(ord('L'), wx.MOD_CONTROL)
            yield from settle()
            type_ascii(str(path))
            press(wx.WXK_RETURN)
            yield from settle(.35)
            okay = native.GetDlgItem(hwnd, 1)  # Windows IDOK, not wx.ID_OK.
            check('native folder picker exposes its real acceptance button', bool(okay))
            for _ in range(32):
                if native_focus() == okay:
                    break
                press(wx.WXK_TAB)
                yield from settle(.10)
            check('Tab reached the native directory acceptance button', native_focus() == okay)
            press(wx.WXK_SPACE)
            yield from wait(lambda: foreground(name) is None, 'native directory choice accepted')
            report.setdefault('directory_choices', []).append({'title': name, 'path': str(path),
                                                              'input': 'native keyboard'})

        root = private / 'fixture'
        root.mkdir()
        backups, destinations, old_output = (root / name for name in ('backups', 'restores', 'old-output'))
        for folder in (backups, destinations, old_output):
            folder.mkdir()
        (old_output / 'retained.txt').write_bytes(b'Existing output remains untouched.\n')
        output_before = {p.name: p.read_bytes() for p in old_output.iterdir()}
        library = LibraryApp(root / 'library')
        workspace = library.create_workspace('Native recovery library')
        topic = library.create_topic(workspace, 'Saved recovery notes')
        original = 'Exact backup source. Український оригінал незмінний.'
        imported = library.add_text(workspace, 'Native backup source', original)
        hit, = library.search(workspace, 'backup source')
        evidence = library.save_hit(workspace, topic, hit.ref, hit.revision, 'Before keyboard editing.')
        original_bytes = library.assets.resolve(imported['asset']).read_bytes()
        assistant = AssistantService(library)
        job_id = assistant.submit(Plan(Scope(workspace, output_root=old_output), (
            Step('library.extract', {'edition': imported['edition'], 'name': 'unapproved.txt'}),)))
        saved_job = assistant.store.path(job_id).read_bytes()
        check('fixture is a real queued job and has never executed',
              assistant.get(job_id).status == 'queued' and not (old_output / 'unapproved.txt').exists())
        vault = WindowsCredentialVault()
        profiles = ProfileStore(library.root / 'api-connections.json', vault)
        owned_secret = 'owned-synthetic-' + secrets.token_urlsafe(32)
        remote = profiles.save(ProviderProfile('native-recovery-remote', 'Synthetic retained account',
            'openai-compatible', 'https://example.invalid/v1', 'synthetic-unapproved-remote', ('llm',)),
            secret=owned_secret)
        request = ProviderRequest('llm', 'Authored public recovery fixture.')
        request_hash = request.fingerprint(remote)
        ledger = BudgetLedger(library.root / 'api-operations.sqlite')
        # These are explicit input fixtures, not claims of actual remote calls
        # or a provider crash. The companion process-death route proves those.
        for state_name in ('complete', 'uncertain', 'reserved'):
            approval = JobApproval('synthetic-' + state_name, remote.fingerprint,
                                   (request_hash,), mode='APPROVED_REMOTE')
            operation = 'seeded-' + state_name
            ledger.reserve(operation, approval, request_hash, 0)
            if state_name == 'complete':
                ledger.finish(operation, output_sha256=sha256(b'Synthetic saved response.').hexdigest())
            elif state_name == 'uncertain':
                ledger.finish(operation)
            check('seeded source provider reservation is present: ' + state_name,
                  ledger.report(approval.job_id)[0]['state'] == state_name)
        source_profile = profiles.path.read_bytes()
        source_ledger = ledger.path.read_bytes()
        check('backup input has a live bound Windows credential and provider authority',
              remote.credential_ref is not None
              and vault.get(remote.credential_ref, remote.credential_binding) == owned_secret)
        report['provider_fixture'] = {'kind': 'SEEDED_STATE',
            'states': ['complete', 'uncertain', 'reserved'],
            'source_profile_present': True, 'bound_windows_credential_present': True,
            'actual_remote_requests': 'NOT_RUN'}
        process, events_path, identity = research.start_nvda(
            executable.parent, output / 'profile', output / 'nvda.log', 'espeak',
            event_reader=support.read_events, output_device=endpoint['endpoint_id'],
            ui_language=args.ui_language)
        report.update(nvda=identity, speech_output='espeak', requested_synth='espeak',
                      observer_sha256=sha256(Path(identity['observer_path']).read_bytes()).hexdigest())
        report['audio_session_diagnostics'] = {'after_ready': support.observe_owned_audio(endpoint['endpoint_id'], process)}
        capture = support.create_render_capture(receipt, output / 'synthetic-backup-restore-output.wav')
        capture.__enter__()
        capture_started = True
        support.record_capture_boundary(report, 'start')
        sampler = support.start_audio_sampler(process, endpoint['endpoint_id'], private, output, report)
        frame = DesktopFrame(library, ui_language=args.ui_language)
        frame.SetSize((1180, 980))
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame.choice.SetFocus()  # One initial focus anchor, before tested keys.

        def topic_editor():
            yield from tab_to(frame.choice)
            press(wx.WXK_HOME)
            press(wx.WXK_DOWN)
            yield from settle()
            check('native library choice selects the exact retained topic',
                  frame.scopes[frame.choice.GetSelection()] == (workspace, topic))
            yield from tab_to(frame._shell_buttons[0][0])
            press(wx.WXK_SPACE)
            yield from wait(lambda: frame.evidence is not None and frame.evidence.displayed is not None
                            and frame.evidence.displayed.evidence_id == evidence, 'ordinary topic opened')
            # The production scope opener focuses its search query. Ctrl+Tab
            # cycles the real notebook; no page/selection setter is substituted.
            for _ in range(4):
                if frame.book.GetCurrentPage() is frame.evidence:
                    break
                press(wx.WXK_TAB, wx.MOD_CONTROL)
                yield from settle()
            check('native notebook navigation reaches evidence', frame.book.GetCurrentPage() is frame.evidence)
            yield from tab_to(frame.evidence.note)

        def sequence():
            nonlocal frame, sampler
            yield from wait(lambda: foreground() == frame.GetHandle(), 'owned main-window foreground')
            yield from topic_editor()
            first_note = 'Native Ctrl S saved note.'
            final_note = 'Native Save All restored note.'
            press(ord('A'), wx.MOD_CONTROL)
            type_ascii(first_note)
            press(ord('S'), wx.MOD_CONTROL)
            yield from wait(lambda: not frame.working and not frame.evidence._dirty()
                            and library.evidence(workspace, topic)[0].note == first_note,
                            'ordinary Ctrl+S durable note', 20)
            press(ord('A'), wx.MOD_CONTROL)
            type_ascii(final_note)
            press(ord('S'), wx.MOD_CONTROL | wx.MOD_SHIFT)
            yield from wait(lambda: not frame.working and not frame._save_coordinator.busy
                            and not frame.evidence._dirty()
                            and library.evidence(workspace, topic)[0].note == final_note,
                            'ordinary Save All durable note', 20)
            saved_evidence = library.evidence(workspace, topic)
            yield from command('AI and API connections')
            yield from wait(lambda: modal(pt('AI and API connections')), 'source connection review')
            connections = modal(pt('AI and API connections'))
            accounts = named(connections, pt('Saved provider accounts'))
            check('ordinary source UI retains the account before backup',
                  accounts.GetCount() == 1 and 'Synthetic retained account' in accounts.GetString(0))
            yield from read_notice(named(connections, pt('Connection status')),
                                   pt('stored in Windows vault'), 'source credential remains connected')
            press(wx.WXK_ESCAPE)
            yield from wait(lambda: modal(pt('AI and API connections')) is None, 'source connection review closed')
            yield from command('Back up all libraries')
            yield from wait(lambda: modal(tr('Complete-backup capacity')), 'capacity decision')
            press(wx.WXK_ESCAPE)
            yield from wait(lambda: not modal(tr('Complete-backup capacity')), 'capacity cancellation')
            check('Escape before backup leaves no archive and no running job',
                  not list(backups.iterdir()) and not frame.working)
            mark('capacity')
            yield from command('Back up all libraries')
            yield from wait(lambda: modal(tr('Complete-backup capacity')), 'actual capacity choice')
            yield from speech('capacity', [tr('Complete-backup capacity')], 'backup capacity decision')
            press(wx.WXK_RETURN)
            yield from directory(tr('Choose a parent folder for a backup of libraries and retained import jobs'), backups)
            yield from wait(lambda: receipt_dialog(tr('Backup complete')), 'ordinary backup completed', 90)
            complete = receipt_dialog(tr('Backup complete'))
            view = named(complete, tr('Backup complete'))
            manifest_hashes = re.findall(r'(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])', view.GetValue())
            check('ordinary backup UI exposes exactly one saved manifest checksum', len(manifest_hashes) == 1)
            checksum = manifest_hashes[0]
            archives = list(backups.iterdir())
            check('ordinary backup wrote exactly one new archive to the keyboard-selected parent', len(archives) == 1)
            archive = archives[0]
            check('checksum shown in the UI is the actual manifest digest',
                  sha256((archive / 'manifest.json').read_bytes()).hexdigest() == checksum)
            archive_before = {str(p.relative_to(archive)): sha256(p.read_bytes()).hexdigest()
                              for p in archive.rglob('*') if p.is_file()}
            check('ordinary archive excludes active provider authority and credential identity',
                  all(owned_secret.encode() not in p.read_bytes()
                      and remote.credential_ref.encode() not in p.read_bytes()
                      for p in archive.rglob('*') if p.is_file())
                  and not any(p.name in ('api-connections.json', 'api-operations.sqlite')
                              for p in archive.rglob('*')))
            press(wx.WXK_ESCAPE)
            yield from wait(lambda: modal(tr('Backup complete')) is None, 'backup receipt dismissed')
            yield from command('Restore backup to a new folder')
            yield from directory(tr('Select the backup folder'), archive)
            yield from wait(lambda: modal(tr('Verify backup')), 'checksum admission')
            press(wx.WXK_ESCAPE)
            yield from wait(lambda: modal(tr('Verify backup')) is None, 'checksum cancellation')
            check('checksum cancellation leaves the old library and destination intact',
                  frame.library is library and not list(destinations.iterdir()) and not frame.working)
            yield from command('Restore backup to a new folder')
            yield from directory(tr('Select the backup folder'), archive)
            mark('checksum')
            yield from wait(lambda: modal(tr('Verify backup')), 'fresh actual checksum dialog')
            dialog = modal(tr('Verify backup'))
            editors = [c for c in descendants(dialog) if isinstance(c, wx.TextCtrl) and c.IsEditable()]
            check('checksum input is the actual focused native edit',
                  len(editors) == 1 and wx.Window.FindFocus() == editors[0])
            type_ascii(checksum)
            yield from wait(lambda: editors[0].GetValue() == checksum, 'exact checksum entered by keyboard')
            mark('default_open')
            press(wx.WXK_RETURN)
            yield from directory(tr('Choose a parent folder for the restored libraries'), destinations)
            yield from wait(lambda: foreground(tr('Restore complete')), 'ordinary restore completed', 90)
            restored_folders = list(destinations.iterdir())
            check('restore created exactly one new library', len(restored_folders) == 1)
            restored_root = restored_folders[0]
            check('completed restore does not switch libraries before a decision', frame.library is library)
            # The production confirmation defaults to Open later. Verify that
            # the real Windows No button owns focus, then accept it with Enter.
            confirmation = foreground(tr('Restore complete'))

            def default_open_later():
                # TaskDialog buttons can be nested below a native container;
                # GetDlgItem(root, IDNO) does not identify such descendants.
                # Observe the actual default focus without moving it, and wait
                # for Windows to finish assigning it after showing the dialog.
                focused = native_focus()
                if (foreground(tr('Restore complete')) != confirmation or not focused
                        or not native.IsChild(confirmation, focused)
                        or support.window_pid(native, focused) != os.getpid()
                        or title(focused).replace('&', '') != tr('Open later')):
                    return False
                class_name = ctypes.create_unicode_buffer(128)
                native.GetClassNameW(focused, class_name, len(class_name))
                if class_name.value != 'Button':
                    return False
                report['restore_open_confirmation'] = {
                    'dialog_hwnd': int(confirmation), 'focused_hwnd': int(focused),
                    'control_id': native.GetDlgCtrlID(focused), 'caption': title(focused),
                    'class': class_name.value, 'focus_moved_by_probe': False,
                }
                return True

            yield from wait(default_open_later, 'actual default Open later button focus')
            yield from speech('default_open', [tr('Restore complete'), tr('Open later')],
                              'default restored-open refusal')
            check('restored library opening is explicitly opt-in', default_open_later())
            press(wx.WXK_RETURN)
            yield from wait(lambda: receipt_dialog(tr('Restore complete')), 'Open later receipt')
            later = receipt_dialog(tr('Restore complete'))
            check('Open later retains current root and exposes the new root',
                  frame.library is library and str(restored_root) in named(later, tr('Restore complete')).GetValue())
            press(wx.WXK_ESCAPE)
            yield from wait(lambda: modal(tr('Restore complete')) is None, 'Open later dismissed')
            yield from command('Open existing library folder')
            directory_title = ('Choose an existing research-library data folder' if args.ui_language == 'en'
                               else frame._library_text('Choose an existing research-library data folder'))
            yield from directory(directory_title, restored_root)
            yield from wait(lambda: not frame.working and frame.library.root == restored_root,
                            'ordinary UI opens the explicit restored library', 30)
            yield from topic_editor()
            mark('restored_note')
            # Move away and back with native Tab so speech is fresh even if the
            # topic navigation finished on the same note control.
            press(wx.WXK_TAB)
            yield from settle()
            press(wx.WXK_TAB, wx.MOD_SHIFT)
            yield from wait(lambda: wx.Window.FindFocus() == frame.evidence.note, 'recovered note focus')
            yield from speech('restored_note', [final_note], 'recovered durable note')
            check('restored note, source and quotation retain exact bytes',
                  frame.evidence.note.GetValue() == final_note and not frame.evidence._dirty()
                  and frame.library.evidence(workspace, topic) == saved_evidence
                  and frame.library.assets.resolve(imported['asset']).read_bytes() == original_bytes)
            mark('permissions')
            press(ord('J'), wx.MOD_CONTROL | wx.MOD_ALT)
            assistant_title = at('Local assistant — review and run a bounded plan')
            yield from wait(lambda: modal(assistant_title), 'ordinary local assistant')
            assistant_dialog = modal(assistant_title)
            press(ord('J'), wx.MOD_ALT)
            yield from wait(lambda: modal(at('Assistant jobs')), 'ordinary saved jobs picker')
            jobs = modal(at('Assistant jobs'))
            choices = [c for c in descendants(jobs) if isinstance(c, wx.ListBox)]
            check('restored saved job is visible with its exact identity',
                  len(choices) == 1 and choices[0].GetCount() == 1 and job_id in choices[0].GetString(0))
            press(wx.WXK_RETURN)
            yield from wait(lambda: modal(at('Assistant jobs')) is None, 'restored job selected for review only')
            review = named(assistant_dialog, accessible_caption(at('Plan pre&view and actual results')))
            message = at('Restored plan requires review and a new approval; its original paths were preserved.')
            yield from wait(lambda: message in review.GetValue(), 'localized restored permission notice')
            yield from read_notice(review, message, 'fresh approval requirement')
            run = named(assistant_dialog, accessible_caption(at('&Run / resume')))
            schedule = named(assistant_dialog, accessible_caption(at('Schedule reviewed plan...')))
            input_field = named(assistant_dialog, accessible_caption(at('Allowed &input folder (optional; no other folders are readable)')))
            output_field = named(assistant_dialog, accessible_caption(at('Chosen &output folder (required for audio, extraction or backup)')))
            check('restored review grants neither execution nor old folder permissions',
                  not run.IsEnabled() and not schedule.IsEnabled()
                  and input_field.GetValue() == output_field.GetValue() == '')
            restored_assistant = AssistantService(frame.library)
            check('restored saved permission and checkpoint bytes remain exact and inactive',
                  restored_assistant.store.path(job_id).read_bytes() == saved_job
                  and assistant.store.path(job_id).read_bytes() == saved_job
                  and restored_assistant.get(job_id).status == 'attention'
                  and {p.name: p.read_bytes() for p in old_output.iterdir()} == output_before)
            check('restoration excludes credential identity and every previous provider approval',
                  not (restored_root / 'api-connections.json').exists()
                  and not (restored_root / 'api-operations.sqlite').exists()
                  and all(owned_secret.encode() not in p.read_bytes()
                          and remote.credential_ref.encode() not in p.read_bytes()
                          for p in restored_root.rglob('*') if p.is_file())
                  and ProfileStore(restored_root / 'api-connections.json', vault).profiles() == ())
            check('ordinary restore and review leave the backup unchanged',
                  {str(p.relative_to(archive)): sha256(p.read_bytes()).hexdigest()
                   for p in archive.rglob('*') if p.is_file()} == archive_before)
            close = named(assistant_dialog, accessible_caption(at('&Close')))
            yield from tab_to(close)
            press(wx.WXK_SPACE)
            yield from wait(lambda: modal(assistant_title) is None, 'assistant review closed without approval')
            yield from command('AI and API connections')
            yield from wait(lambda: modal(pt('AI and API connections')), 'restored connection review')
            connections = modal(pt('AI and API connections'))
            accounts = named(connections, pt('Saved provider accounts'))
            check('restored native connection UI has no inherited account', accounts.GetCount() == 0)
            no_profiles = pt('No profiles. Local voices and local music do not require API keys.')
            yield from read_notice(named(connections, pt('Connection status')), no_profiles,
                                   'restored provider authority is absent')
            press(wx.WXK_ESCAPE)
            yield from wait(lambda: modal(pt('AI and API connections')) is None, 'restored connection review closed')
            check('source provider bytes and bound credential remain unchanged after ordinary restore',
                  profiles.path.read_bytes() == source_profile and ledger.path.read_bytes() == source_ledger
                  and vault.get(remote.credential_ref, remote.credential_binding) == owned_secret)
            check('ordinary restore and both connection reviews attempt no network request', not network_events)
            if sampler is not None:
                # Its owned diagnostic must settle while the admitted reader
                # is still alive; its original absolute deadline is unchanged.
                sampler_future = frame.executor.submit(sampler.collect)
                yield from wait(sampler_future.done, 'owned audio sampler settled before reader shutdown', 18)
                sampler_future.result()
                sampler = None
            report.setdefault('audio_session_diagnostics', {})['before_shutdown'] = support.observe_owned_audio(
                endpoint['endpoint_id'], process)
            yield from retire_owned_reader(gui, frame, process, native, support, report, state)
            frame = None
            report.update(folder_picker='PASS: actual Windows address-bar entry and Tab/Space acceptance',
                          permission_ui='PASS', backup_restore_ui='PASS', ctrl_s='PASS', save_all='PASS',
                          explicit_restored_open='PASS', source_bytes='PASS', original_job_unchanged=True,
                          old_output_unchanged=True, manifest_sha256=checksum, status='PASS',
                          provider_authority_excluded=True, source_credential_unchanged=True,
                          provider_reconnection_required=True, network_events=network_events)
            gui.ExitMainLoop()

        driver = sequence()
        pending = [None]
        def tick():
            if state['failed'] or report['status'] == 'PASS':
                return
            try:
                if process.poll() is not None and 'nvda_shutdown_future' not in state:
                    raise RuntimeError('Owned NVDA exited during native acceptance.')
                if pending[0] is not None:
                    predicate, label, deadline = pending[0]
                    if predicate():
                        report['checks'].append(label)
                        pending[0] = None
                    elif monotonic() >= deadline:
                        raise TimeoutError(label)
                if pending[0] is None:
                    predicate, label, seconds = next(driver)
                    pending[0] = (predicate, label, monotonic() + seconds)
                timers.append(wx.CallLater(120, tick))
            except StopIteration:
                if report['status'] != 'PASS':
                    fail('Native route ended without its acceptance verdict.')
            except BaseException:
                fail(traceback.format_exc())
        timers.append(wx.CallLater(300, tick))
        timers.append(wx.CallLater(300000, fail, 'Ordinary backup/restore route exceeded its 300-second bound.'))
        gui.MainLoop()
        report['product_module_sha256'] = support.module_origins('source', required_modules=(
            'bootstrap', 'carr_library.application', 'carr_library.ui.desktop_app',
            'carr_library.ui.assistant_dialog', 'carr_library.ui.api_connections',
            'carr_library.providers', 'carr_library.library_backup'))
    except BaseException:
        report['failures'].append(traceback.format_exc())
    finally:
        for timer in timers:
            try:
                timer.Stop()
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if driver is not None:
            try:
                driver.close()
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if frame is not None:
            try:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                frame = None
                gui.Yield()
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if capture is not None:
            try:
                if capture_started:
                    support.record_capture_boundary(report, 'end')
                    capture.__exit__(None, None, None)
                report['loopback_render_audio'] = capture.evidence()
                support.require(capture_started and capture.error is None and capture.packet_count >= 10
                                and capture.nonzero_packets >= 10 and capture.path.is_file(),
                                'Ordinary backup/restore did not produce bounded non-silent native audio.')
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if sampler is not None:
            try:
                sampler.collect()
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if process is not None:
            try:
                future = state.get('nvda_shutdown_future')
                if future is None:
                    report.setdefault('audio_session_diagnostics', {})['before_shutdown'] = support.observe_owned_audio(endpoint['endpoint_id'], process)
                    report['nvda_shutdown'] = {}
                    support.shutdown_owned_nvda(process, native, report['nvda_shutdown'])
                else:
                    # Preserve the single owned shutdown result from the live
                    # GUI loop; a second shutdown would target a dead process.
                    future.result()
            except BaseException:
                report['failures'].append(traceback.format_exc())
            finally:
                try:
                    from carr_library.audio.capture_process import stop_owned_process
                    stop_owned_process(process)
                except BaseException:
                    report['failures'].append(traceback.format_exc())
        if support is not None and events_path is not None:
            try:
                rows = support.read_events(events_path, complete=True)
                support.require(rows and rows[-1]['kind'] == 'observer_stopped'
                    and all(row['pid'] == process.pid for row in rows)
                    and rows[-1]['configured_output_device'] == endpoint['endpoint_id'],
                    'The exact owned NVDA transcript did not close on the selected endpoint.')
                support.validate_voice(rows[-1], args.ui_language)
                report['transcript_sha256'] = sha256(events_path.read_bytes()).hexdigest()
                report['transcript_records'] = len(rows)
                support.application_identity('source', require_uninstalled=True)
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if vault is not None and remote is not None:
            try:
                vault.delete(remote.credential_ref, remote.credential_binding)
                try:
                    vault.get(remote.credential_ref, remote.credential_binding)
                except ProviderError:
                    report['owned_credential_cleanup'] = 'PASS'
                else:
                    raise AssertionError('The owned synthetic vault credential remains after cleanup.')
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if owned_secret is not None:
            try:
                support.require(all(owned_secret.encode() not in p.read_bytes()
                                and remote.credential_ref.encode() not in p.read_bytes()
                                for p in output.rglob('*') if p.is_file()),
                                'A synthetic credential identity entered a diagnostic artifact.')
                support.require(owned_secret not in json.dumps(report)
                                and remote.credential_ref not in json.dumps(report),
                                'A synthetic credential identity entered the acceptance report.')
            except BaseException:
                report['failures'].append(traceback.format_exc())
        try:
            resources.close()
        except BaseException:
            report['failures'].append(traceback.format_exc())
        faulthandler.cancel_dump_traceback_later()
        if report['failures']:
            report['status'] = 'FAIL'
        (output / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'status': report['status'], 'checks': len(report['checks']),
                          'failures': report['failures']}, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    raise SystemExit(main())
