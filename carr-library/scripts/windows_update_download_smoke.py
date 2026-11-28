"""Actual installed Windows signed-download UI, pause/resume and owner lifetime.

The current Desktop, native keyboard, executor, TUF verifier and cache bytes are
real. Only the authored local configuration picker and a hold after actual byte
progress are controlled. No external endpoint, physical keyboard or NVDA claim.
"""
import argparse
import faulthandler
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import threading
from tempfile import mkdtemp
from time import monotonic, sleep
from types import SimpleNamespace
import traceback

def _acceptance_bindings():
    # Execute only the current committed CI helper, outside product sys.path.
    import importlib.util
    path = Path(__file__).with_name('ci_check.py')
    spec = importlib.util.spec_from_file_location('_diagnostic_acceptance_bindings', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    namespace = {}
    exec(compile(module.INSTALLED_IDENTITY, str(path), 'exec'), namespace)
    verify_packaged_python = namespace['verify_packaged_python']

    def verify_installed_sources(*modules):
        import carr_library
        import bootstrap
        checkout = Path(__file__).resolve().parents[1]
        roots = {package.__name__: Path(package.__file__).resolve().parent
                 for package in (carr_library, bootstrap)}
        count = verify_packaged_python(checkout, roots)
        identities = {}
        for selected in modules:
            origin = Path(selected.__file__).resolve(strict=True)
            name = selected.__name__
            if not name.startswith('carr_library.') or not origin.is_relative_to(roots['carr_library']):
                raise AssertionError('A selected diagnostic module is outside the installed package.')
            relative = origin.relative_to(roots['carr_library'])
            source = checkout / 'src' / 'carr_library' / relative
            digest = sha256(origin.read_bytes()).hexdigest()
            if digest != sha256(source.read_bytes()).hexdigest():
                raise AssertionError('A selected diagnostic module differs from its committed source.')
            identities[name] = {'path': str(origin), 'sha256': digest}
        return {'packaged_python_count': count, 'selected_modules': identities}

    return SimpleNamespace(verify_installed_sources=verify_installed_sources)


class _OwnedModalAbort:
    """Unwind one owned modal loop per GUI turn, never its suspended parent."""

    def __init__(self, wx, app, owners, report):
        self.wx, self.app, self.owners, self.report = wx, app, owners, report
        self.active = False
        self.timer = None
        self.reported = set()

    def request(self):
        if not self.active:
            self.active = True
            self.wx.CallAfter(self._advance)

    def stop(self):
        self.active = False
        if self.timer is not None:
            self.timer.Stop()
            self.timer = None

    def _advance(self):
        self.timer = None
        if not self.active:
            return
        try:
            # Owners are innermost first. EndModal() requests a return; its
            # IsModal() remains true until that ShowModal() actually unwinds.
            for owner in self.owners():
                if owner is None:
                    continue
                dialog = owner.dialog
                if dialog and dialog.IsModal():
                    if dialog.IsShown():
                        owner.close()
                    self.timer = self.wx.CallLater(10, self._advance)
                    return
            self.active = False
            self.app.ExitMainLoop()
        except (Exception, KeyboardInterrupt):
            detail = traceback.format_exc()
            if detail not in self.reported:
                self.reported.add(detail)
                self.report(detail)
            # Cleanup refusal remains a failure. Do not force-delete a native
            # owner or report silence; the outer owned process bound applies.
            self.timer = self.wx.CallLater(25, self._advance)


def _nested_modal_failure_acceptance(wx, app, check, select_failure_handler):
    """Real Windows negative control for the probe's former nested-loop hang."""
    events, returned, failures = [], [], []
    owners = []
    abort = _OwnedModalAbort(wx, app, lambda: tuple(reversed(owners)), failures.append)

    def fail(detail):
        failures.append(detail)
        abort.request()

    def owner(label, parent):
        dialog = wx.Dialog(parent, title='Owned diagnostic failure control — ' + label)
        native_id = dialog.GetId()
        record = SimpleNamespace(dialog=dialog, loop=None, native_id=native_id)

        def destroyed(event):
            if event.GetId() == native_id:
                events.append(label)
            event.Skip()

        def close():
            if wx.EventLoopBase.GetActive() != record.loop:
                raise AssertionError('Attempted to close a suspended ' + label + ' loop.')
            dialog.EndModal(wx.ID_CANCEL)

        record.close = close
        dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        owners.append(record)
        return record

    def provoke(inner):
        inner.loop = wx.EventLoopBase.GetActive()
        try:
            raise AssertionError('deliberate owned nested-modal failure')
        except AssertionError:
            fail(traceback.format_exc())

    def open_inner(outer):
        outer.loop = wx.EventLoopBase.GetActive()
        inner = owner('inner', outer.dialog)
        wx.CallAfter(provoke, inner)
        try:
            inner.dialog.ShowModal()
            returned.append('inner')
        finally:
            if inner.dialog:
                inner.dialog.Destroy()

    # wxPython MainLoop returns immediately with no top-level windows. Own the
    # actual outer dialog before starting the loop, then show it on that loop.
    outer = owner('outer', None)

    def open_outer():
        wx.CallAfter(open_inner, outer)
        try:
            outer.dialog.ShowModal()
            returned.append('outer')
        finally:
            if outer.dialog:
                outer.dialog.Destroy()
        app.ExitMainLoop()

    select_failure_handler(fail)
    try:
        wx.CallAfter(open_outer)
        app.MainLoop()
    finally:
        abort.stop()
        select_failure_handler(None)
    check('actual nested-modal failure returns child before parent',
          returned == ['inner', 'outer']
          and len(failures) == 1
          and 'deliberate owned nested-modal failure' in failures[0])
    check('actual failed modal owners receive one native destruction each',
          events.count('inner') == 1 and events.count('outer') == 1
          and all(not item.dialog for item in owners))


def _run_owned_native():
    from carr_library.audio.capture_types import AudioBudget
    from carr_library.audio.capture_process import run_process
    result = run_process(
        [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()), '--native-child'],
        budget=AudioBudget(timeout=330, max_log_bytes=2 * 1024 * 1024),
        owned_tree=True, allow_failure=True)
    sys.stdout.write(result.stdout.decode('utf-8', errors='replace')); sys.stdout.flush()
    sys.stderr.write(result.stderr.decode('utf-8', errors='replace')); sys.stderr.flush()
    return result.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native-child', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows is required.',
                          'native_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN',
                          'manual_keyboard': 'NOT_RUN'}), flush=True)
        return 77
    if not args.native_child:
        return _run_owned_native()
    faulthandler.dump_traceback_later(300, exit=True)
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    try:
        return _run_native()
    finally:
        try:
            if native_handle is not None:
                native_handle.close()
        finally:
            faulthandler.cancel_dump_traceback_later()


def _run_native():
    import ctypes
    from ctypes import wintypes
    import importlib.util
    import wx
    from carr_library import application
    from carr_library.application import LibraryApp
    from carr_library.security import controller, updates, download_state, update_configuration
    from carr_library.ui import desktop_app, update_download, trust_status, command_registry, keyboard_settings
    from carr_library.audio import cleanup, capture_process

    modules = (application, controller, updates, download_state, update_configuration,
               desktop_app, update_download, trust_status, command_registry, keyboard_settings,
               cleanup, capture_process)
    binding = _acceptance_bindings()
    identities = binding.verify_installed_sources(*modules)
    checkout = Path(__file__).resolve().parents[1]
    fixture = checkout / 'tests/security/conftest.py'
    proof_paths = (Path(__file__), Path(__file__).with_name('ci_check.py'), fixture)
    scripts = {str(p.resolve()): sha256(p.read_bytes()).hexdigest() for p in proof_paths}
    spec = importlib.util.spec_from_file_location('_actual_signed_update_fixture', fixture)
    fixtures = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixtures)
    checks, errors, jobs, peers, callbacks = [], [], [], [], []
    frame, timer, failure_handler = None, None, None
    hold = SimpleNamespace(armed=False, ready=threading.Event(), release=threading.Event())
    hold.release.set()

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def failed(detail):
        errors.append(detail)
        print('FAIL: update download\n' + detail, file=sys.stderr, flush=True)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            detail = traceback.format_exc()
            if failure_handler is not None:
                failure_handler(detail)
            else:
                failed(detail)
                hold.release.set()
                if frame:
                    frame.cancel_event.set()
                abort.request()
            return True

    gui = ProbeApp(False)
    gui.SetExitOnFrameDelete(False)
    simulator = wx.UIActionSimulator()
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.GetForegroundWindow.argtypes = ()
    user32.GetForegroundWindow.restype = wintypes.HWND

    def inside(peer, ancestor):
        for _ in range(64):
            if peer is None or not peer:
                return False
            if peer is ancestor:
                return True
            peer = peer.GetParent()
        raise ValueError('Native parent chain exceeds its bound.')

    def owners():
        windows = tuple(wx.GetTopLevelWindows())
        if len(windows) > 256:
            raise ValueError('Native owner inventory exceeds its bound.')
        modals = [p for p in windows if p and isinstance(p, wx.Dialog) and p.IsModal()
                  and (frame and inside(p, frame) or any(p is row.dialog for row in peers))]
        hidden = [p for p in modals if not p.IsShown()]
        if hidden:
            selected = hidden[0]
        elif modals:
            focused = wx.Window.FindFocus()
            top = wx.GetTopLevelParent(focused) if focused else None
            active = [p for p in modals if p.IsEnabled()]
            selected = next((p for p in active if p is top), None)
            if selected is None:
                if len(active) != 1:
                    raise RuntimeError('The owned modal is still returning.')
                selected = active[0]
        else:
            return ()
        return (SimpleNamespace(dialog=selected,
            close=lambda value=selected: value.EndModal(wx.ID_CANCEL)),)

    abort = _OwnedModalAbort(wx, gui, owners, failed)
    def select_failure_handler(value):
        nonlocal failure_handler
        failure_handler = value
    _nested_modal_failure_acceptance(wx, gui, check, select_failure_handler)

    def pump(predicate, description, seconds=8):
        deadline = monotonic() + seconds
        while not predicate():
            if errors:
                raise RuntimeError('A native update callback failed.')
            if monotonic() >= deadline:
                raise TimeoutError(description)
            gui.Yield()
            sleep(.01)

    def focus(control):
        check('native control remains shown and enabled', bool(control) and control.IsShownOnScreen() and control.IsEnabled())
        top = wx.GetTopLevelParent(control)
        top.Raise()
        user32.SetForegroundWindow(top.GetHandle())
        control.SetFocus()
        pump(lambda: wx.Window.FindFocus() is control and user32.GetForegroundWindow() == top.GetHandle(),
             'The actual update control did not receive foreground focus.')
        check('the complete focused control is inside its parent viewport',
              control.GetParent().GetClientRect().Contains(control.GetRect()))

    def raw_key(code, modifiers=()):
        pressed = []
        try:
            for modifier in modifiers:
                check('native modifier down', simulator.KeyDown(modifier))
                pressed.append(modifier)
            check('native key down', simulator.KeyDown(code))
            pressed.append(code)
            sleep(.015)
        finally:
            for selected in reversed(pressed):
                check('native key released', simulator.KeyUp(selected))

    def press(control):
        focus(control)
        raw_key(wx.WXK_SPACE)


    root = Path(mkdtemp(prefix='resonance-native-update-'))
    library = LibraryApp(root / 'library')
    library.create_workspace('Synthetic retained update library')
    private = library.root / 'unchanged-source.txt'
    private_bytes = b'Synthetic user-owned text retained during signed update download.'
    private.write_bytes(private_bytes)
    repository = fixtures.Repository(root / 'signed-repository')
    payload = fixtures.bundle() + os.urandom(384 * 1024)
    repository.publish(payload)
    bootstrap = root / 'publisher-root.json'
    bootstrap.write_bytes(repository.bootstrap)
    config_path = root / 'owner-update-source.json'
    config_value = dict(schema='carr-update-source/1', product='carr-test', channel='stable',
        current_build=1, target=repository.target_path,
        bootstrap=dict(path=bootstrap.name, sha256=sha256(repository.bootstrap).hexdigest()),
        cache='update-cache', source=dict(kind='local', path=str(repository.root)))
    config_path.write_text(json.dumps(config_value), encoding='utf-8')
    input_bytes = {path: path.read_bytes() for path in (private, bootstrap, config_path)}

    frame = desktop_app.DesktopFrame(library)
    frame.SetSize((1100, 850))
    frame.Show()
    gui.SetTopWindow(frame)
    executor = frame.executor
    actual_submit, actual_run_job = executor.submit, frame.run_job
    actual_report, actual_picker = download_state.TargetDownload.report, wx.FileDialog

    def submit(operation, *args, **kwargs):
        record = SimpleNamespace(thread=None, future=None)
        def observed():
            record.thread = threading.get_ident()
            return operation(*args, **kwargs)
        record.future = actual_submit(observed)
        jobs.append(record)
        return record.future
    executor.submit = submit

    def run_job(title, operation, done=None, failed=None, **kwargs):
        callbacks.append(SimpleNamespace(done=done, failed=failed))
        return actual_run_job(title, operation, done=done, failed=failed, **kwargs)
    frame.run_job = run_job

    def report(transfer, value=None):
        actual_report(transfer, value)
        observed = transfer.received if value is None else value
        if hold.armed and type(observed) is int and observed >= 65536:
            hold.armed = False
            hold.ready.set()
            if not hold.release.wait(25):
                raise TimeoutError('The actual byte-progress observation was not released.')
    download_state.TargetDownload.report = report

    class SelectedConfiguration:
        def __init__(self, parent, title, **kwargs):
            check('configuration choice comes from the same native desktop', parent is frame)
            check('configuration picker requires an existing file',
                  kwargs['style'] == wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            self.alive = True
        def ShowModal(self):
            return wx.ID_OK
        def GetPath(self):
            if not self.alive:
                raise RuntimeError('Configuration chooser was destroyed.')
            return str(config_path)
        def IsBeingDeleted(self):
            return not self.alive
        def Destroy(self):
            self.alive = False
        def __bool__(self):
            return self.alive
    wx.FileDialog = SelectedConfiguration

    menu_state = SimpleNamespace(opened=0, highlighted=None)
    def menu_opened(event):
        menu_state.opened += 1
        event.Skip()
    def highlighted(event):
        menu_state.highlighted = event.GetId()
        event.Skip()
    frame.Bind(wx.EVT_MENU_OPEN, menu_opened)
    frame.Bind(wx.EVT_MENU_HIGHLIGHT_ALL, highlighted)

    def waiting(predicate, description, seconds=15):
        return predicate, description, monotonic() + seconds

    def quiet():
        return (not frame or not frame.working) and all(row.future.done() for row in jobs)

    def modal(title):
        found = [p for p in wx.GetTopLevelWindows() if p and isinstance(p, wx.Dialog)
                 and p.IsShown() and p.IsModal() and p.GetTitle() == title]
        if len(found) > 1:
            raise AssertionError('More than one owned update modal is active.')
        return found[0] if found else None

    def opened():
        return modal('Review signed update download')

    def observe(dialog):
        native_id, events = dialog.GetId(), []
        def destroyed(event):
            if event.GetId() == native_id:
                events.append(event.GetId())
            event.Skip()
        dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        peers.append(SimpleNamespace(dialog=dialog, events=events))
        return dialog

    def open_dialog():
        check('Help update starts from the same idle desktop', quiet() and not owners())
        bar = frame.GetMenuBar()
        menus = [bar.GetMenu(i) for i in range(bar.GetMenuCount())
                 if bar.GetMenuLabel(i).replace('&', '') == 'Help']
        check('one actual Help menu', len(menus) == 1)
        items = [item for item in menus[0].GetMenuItems() if not item.IsSeparator() and item.IsEnabled()]
        wanted = [i for i, item in enumerate(items)
                  if item.GetItemLabelText() == 'Check for updates / Update']
        check('one separate native update command', len(wanted) == 1)
        check('update is registered in the current keymap and palette',
              frame.keyboard_commands.registry.get('delivery.check_updates').command_id
              == 'delivery.check_updates')
        before = menu_state.opened
        menu_state.highlighted = None
        focus(frame.status)
        raw_key(ord('H'), (wx.WXK_ALT,))
        yield waiting(lambda: menu_state.opened > before, 'Help did not open', 8)
        raw_key(wx.WXK_HOME)
        yield waiting(lambda: menu_state.highlighted == items[0].GetId(), 'Help did not select first item', 8)
        for item in items[1:wanted[0] + 1]:
            raw_key(wx.WXK_DOWN)
            yield waiting(lambda selected=item.GetId(): menu_state.highlighted == selected,
                          'Native menu did not select the update command', 8)
        raw_key(wx.WXK_RETURN)
        yield waiting(lambda: modal('Review owner update source') is not None,
                      'Actual owner configuration review did not open')
        config = modal('Review owner update source')
        texts = [p for p in config.GetChildren() if isinstance(p, wx.TextCtrl)]
        check('independent publisher root is displayed before client creation',
              len(texts) == 1 and sha256(repository.bootstrap).hexdigest() in texts[0].GetValue()
              and texts[0].GetWindowStyleFlag() & wx.TE_READONLY)
        press(config.FindWindow(wx.ID_OK))
        yield waiting(lambda: opened() is not None and quiet() and not opened().session.busy,
                      'Signed metadata and retained state did not reach the actual download view')

    def arm():
        hold.ready.clear()
        hold.release.clear()
        hold.armed = True

    state = SimpleNamespace(waiting=None, description='', entered=False, finished=False, started=monotonic())
    def scenario():
        check('actual installed Windows controls and source identities', wx.Platform == '__WXMSW__' and bool(identities))
        check('no transfer cache exists before explicit owner-source review', not (root / 'update-cache').exists())
        yield from open_dialog()
        dialog = observe(opened())
        check('reviewed release details are read-only and exactly identify the signed bytes',
              bool(dialog.status.GetWindowStyleFlag() & wx.TE_READONLY)
              and sha256(payload).hexdigest() in dialog.status.GetValue()
              and str(len(payload)) in dialog.status.GetValue())
        check('controls have accessible names and correct initial state',
              all(control.GetName() for control in dialog.controls.values())
              and dialog.controls['download'].IsEnabled()
              and not dialog.controls['pause'].IsEnabled()
              and not dialog.controls['resume'].IsEnabled())
        arm()
        press(dialog.controls['download'])
        yield waiting(hold.ready.is_set, 'Actual signed payload did not reach byte hold')
        press(dialog.controls['pause'])
        yield waiting(dialog.session.paused.is_set, 'Native Pause did not reach the real transfer')
        check('Pause waits for the owned byte writer', dialog.session.busy and not jobs[-1].future.done())
        hold.release.set()
        yield waiting(lambda: quiet() and not dialog.session.busy, 'Actual pause did not settle')
        retained = dialog.session.retained
        check('only inert retained bytes are exposed on pause',
              type(retained) is download_state.PausedDownload
              and 0 < retained.received < len(payload) and dialog.session.package is None
              and dialog.controls['resume'].IsEnabled()
              and 'cannot be installed' in dialog.status.GetValue())
        press(dialog.close_button)
        yield waiting(lambda: not dialog, 'Paused view did not close')
        yield from open_dialog()
        dialog = observe(opened())
        check('reopened view uses the same exact retained fragment', dialog.session.retained == retained)
        press(dialog.controls['resume'])
        yield waiting(lambda: quiet() and dialog.session.package is not None, 'Actual signed resume did not finish')
        package = dialog.session.package
        check('real signed final bytes match the original complete target',
              type(package) is updates.VerifiedPackage and package.path.read_bytes() == payload
              and dialog.session.retained is None)
        press(dialog.close_button)
        yield waiting(lambda: not dialog, 'Completed view did not close')

        repository.advance()
        next_payload = fixtures.bundle('C') + os.urandom(384 * 1024)
        repository.publish(next_payload, build=3)
        yield from open_dialog()
        dialog = observe(opened())
        arm()
        press(dialog.controls['download'])
        yield waiting(hold.ready.is_set, 'Next real signed payload did not reach cancellation hold')
        press(dialog.controls['cancel'])
        yield waiting(dialog.session.cancelled.is_set, 'Native Cancel did not reach the real transfer')
        hold.release.set()
        yield waiting(lambda: quiet() and not dialog.session.busy, 'Actual Cancel did not settle')
        check('native Cancel removes only the unfinished target',
              dialog.session.package is None and dialog.session.retained is None
              and 'cancelled' in dialog.status.GetValue().lower()
              and package.path.read_bytes() == payload)
        for action in ('close', 'direct_destroy', 'parent_close'):
            if action != 'close':
                yield from open_dialog()
                dialog = observe(opened())
            arm()
            press(dialog.controls['download'])
            yield waiting(hold.ready.is_set, 'Actual transfer did not reach owner-withdrawal hold')
            owner = dialog.session
            callback = callbacks[-1].done
            held_future = jobs[-1].future
            if action == 'close':
                press(dialog.close_button)
            elif action == 'direct_destroy':
                dialog.Destroy()
            else:
                frame.Close(force=True)
            yield waiting(lambda: not dialog, 'The native update owner was not destroyed')
            check('owner withdrawal requests transfer cancellation: ' + action,
                  owner.closed and owner.cancelled.is_set())
            hold.release.set()
            yield waiting(lambda: all(row.future.done() for row in jobs), 'Owned transfer did not settle')
            if frame:
                yield waiting(quiet, 'Existing desktop completion did not settle')
            callback(held_future.result())
            check('a genuine late completion cannot revive the update view: ' + action,
                  not dialog and owner.package is None)
        check('native download peers each receive exactly one destruction',
              len(peers) == 5 and all(not row.dialog and len(row.events) == 1 for row in peers))
        check('all real update work used the same background desktop executor',
              jobs and all(row.thread != threading.get_ident() and row.future.done() for row in jobs))
        check('all original owner inputs and user data remain byte exact',
              all(path.read_bytes() == raw for path, raw in input_bytes.items()))
        check('the previous complete package survives every cancellation', package.path.read_bytes() == payload)
        state.finished = True

    sequence = scenario()
    timer = wx.Timer(gui)
    def drive(event=None):
        if state.entered or state.finished:
            return
        state.entered = True
        try:
            if monotonic() - state.started > 270:
                raise TimeoutError('The native signed-update workflow exceeded its finite bound.')
            if state.waiting is not None:
                predicate, state.description, deadline = state.waiting
                if not predicate():
                    if monotonic() > deadline:
                        raise TimeoutError(state.description)
                    return
                state.waiting = None
            try:
                state.waiting = next(sequence)
            except StopIteration:
                if not state.finished:
                    raise AssertionError('Native update scenario ended without all final checks.')
                timer.Stop()
                gui.ExitMainLoop()
        except (Exception, KeyboardInterrupt):
            failed(traceback.format_exc() + '\nWaiting: ' + state.description)
            timer.Stop()
            hold.release.set()
            if frame:
                frame.cancel_event.set()
            abort.request()
        finally:
            state.entered = False

    gui.Bind(wx.EVT_TIMER, drive, timer)
    successful = False
    try:
        timer.Start(30)
        gui.MainLoop()
        if errors or not state.finished:
            raise RuntimeError('Native signed-update checks failed; see bounded records.')
        check('selected installed bytes remain exact after native update teardown',
              binding.verify_installed_sources(*modules) == identities)
        check('probe and committed identity/fixture helpers remain byte exact',
              {str(p.resolve()): sha256(p.read_bytes()).hexdigest() for p in proof_paths} == scripts)
        successful = True
    finally:
        timer.Stop()
        timer.SetOwner(None)
        abort.stop()
        hold.release.set()
        download_state.TargetDownload.report = actual_report
        wx.FileDialog = actual_picker
        executor.submit = actual_submit
        if frame:
            frame.run_job = actual_run_job
            frame._closing = True
            frame.cancel_event.set()
        executor.shutdown(wait=True, cancel_futures=False)
        close_search = getattr(library, 'close_search', None)
        if close_search is not None:
            if not callable(close_search) or close_search() is not True:
                raise RuntimeError('The owned search cursor did not confirm cleanup.')
        if frame:
            if getattr(frame, 'progress_panel', None) is not None:
                frame.progress_panel.close()
            frame.Destroy()
        gui.Yield()
        if successful:
            import shutil
            shutil.rmtree(root)
        else:
            print('RETAINED_FAILED_NATIVE_FIXTURE ' + str(root), file=sys.stderr, flush=True)

    print(json.dumps(dict(result='PASS', checks=len(checks),
        native_keyboard='PASS', actual_owner_config_review='PASS',
        actual_signed_pause_reopen_resume='PASS', actual_cancel_preserves_complete_package='PASS',
        same_desktop_executor='PASS', actual_three_owner_withdrawals='PASS',
        source_identity=identities, probe_and_binding=scripts,
        native_file_picker='NOT_RUN', NVDA='NOT_RUN', physical_keyboard='NOT_RUN',
        external_endpoint='NOT_RUN', activation='NOT_TESTED_BY_DOWNLOAD_PROBE',
        controlled_seams=['authored local configuration picker',
                          'hold after actual signed-target byte progress'])), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
