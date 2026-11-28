"""Native preparation on the current Desktop and narration owners.

Uses real named controls, native key events, the actual Desktop executor,
canonical narration saves and source maps. Only an authored source and a hold
after genuine preparation are controlled. No voice, recording, file picker or
NVDA quality is qualified.
"""
import argparse
import faulthandler
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import sysconfig
import threading
from tempfile import mkdtemp
from time import monotonic, sleep
from types import SimpleNamespace
import traceback


def _installed_sources(*modules):
    package = (Path(sysconfig.get_path('purelib')) / 'carr_library').resolve(strict=True)
    rows = {}
    for module in modules:
        name = module.__name__
        if not name.startswith('carr_library.'):
            raise AssertionError('The selected origin is not a product module.')
        suffix = Path(*name.split('.')[1:])
        target = package / suffix.with_suffix('.py')
        if not target.is_file():
            target = package / suffix / '__init__.py'
        actual = Path(module.__file__).resolve(strict=True)
        if actual != target.resolve(strict=True) or not actual.is_relative_to(package):
            raise AssertionError('The selected module is not the exact installed package path: ' + name)
        rows[name] = {'path': str(actual), 'sha256': sha256(actual.read_bytes()).hexdigest()}
    return rows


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
        dialog = wx.Dialog(parent, title='Owned EPUB failure control — ' + label)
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
        budget=AudioBudget(timeout=360, max_log_bytes=2 * 1024 * 1024),
        owned_tree=True, allow_failure=True)
    sys.stdout.write(result.stdout.decode('utf-8', errors='replace')); sys.stdout.flush()
    sys.stderr.write(result.stderr.decode('utf-8', errors='replace')); sys.stderr.flush()
    return result.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native-child', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if os.name != 'nt':
        print(json.dumps({'result': 'NOT_RUN', 'reason': 'Native Windows is required.'}), flush=True)
        return 77
    if not args.native_child:
        return _run_owned_native()
    faulthandler.dump_traceback_later(330, exit=True)
    from carr_library.native_runtime import activate_bundled_runtime
    runtime = activate_bundled_runtime()
    try:
        return _run_native()
    finally:
        try:
            if runtime is not None:
                runtime.close()
        finally:
            faulthandler.cancel_dump_traceback_later()


def _run_native():
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library import application, backup_files
    from carr_library.ingest import retained_assets
    from carr_library.application import LibraryApp
    from carr_library.reader import narration, narration_changes, speech_normalization, reading_desk
    from carr_library.reader._vendor_num2words import lang_SK, base, utils, compat, currency
    from carr_library.ui import desktop_app, narration_editor, speech_preparation, transcription_dialog
    from carr_library.audio import capture_process, capture_types

    selected = (application, backup_files, retained_assets, narration, narration_changes,
                speech_normalization, reading_desk, lang_SK, base, utils, compat, currency,
                desktop_app, narration_editor, speech_preparation, transcription_dialog,
                capture_process, capture_types)
    identities = _installed_sources(*selected)
    script = Path(__file__).resolve(strict=True)
    script_hash = sha256(script.read_bytes()).hexdigest()
    vendor = Path(lang_SK.__file__).parent
    licenses = {name: sha256((vendor / name).read_bytes()).hexdigest()
                for name in ('COPYING', 'UPSTREAM.json')}
    checks, criteria, errors, jobs, peers = [], [], [], [], []
    frame, timer, failure_handler = None, None, None
    hold = SimpleNamespace(armed=False, ready=threading.Event(), release=threading.Event(), result=None)
    hold.release.set()
    state = SimpleNamespace(reader=None, controller=None, controls=None, reader_returned=True,
                            waiting=None, description='', entered=False, finished=False,
                            started=monotonic(), reader_deaths=[], closing=False)
    original_factory = speech_preparation.create_speech_preparation
    original_prepare = speech_preparation.prepare_selection

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def criterion(label, condition):
        check(label, condition)
        criteria.append(label)

    def failed(detail):
        errors.append(detail)
        print('FAIL: canonical speech preparation\n' + detail, file=sys.stderr, flush=True)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            detail = traceback.format_exc()
            if failure_handler is not None:
                failure_handler(detail)
            else:
                failed(detail)
                hold.release.set()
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
        raise ValueError('Native owner chain exceeds its bound.')

    def owners():
        windows = tuple(wx.GetTopLevelWindows())
        if len(windows) > 256:
            raise ValueError('Native owner inventory exceeds its bound.')
        modals = [peer for peer in windows if peer and isinstance(peer, wx.Dialog) and peer.IsModal()
                  and frame and inside(peer, frame)]
        hidden = [peer for peer in modals if not peer.IsShown()]
        if hidden:
            selected_modal = hidden[0]
        elif modals:
            focused = wx.Window.FindFocus()
            top = wx.GetTopLevelParent(focused) if focused else None
            active = [peer for peer in modals if peer.IsEnabled()]
            selected_modal = next((peer for peer in active if peer is top), None)
            if selected_modal is None:
                if len(active) != 1:
                    raise RuntimeError('The current owned modal is still returning.')
                selected_modal = active[0]
        else:
            return ()
        return (SimpleNamespace(dialog=selected_modal,
            close=lambda value=selected_modal: value.EndModal(wx.ID_CANCEL)),)

    abort = _OwnedModalAbort(wx, gui, owners, failed)

    def select_failure_handler(value):
        nonlocal failure_handler
        failure_handler = value
    _nested_modal_failure_acceptance(wx, gui, check, select_failure_handler)

    def pump(predicate, message, seconds=8):
        deadline = monotonic() + seconds
        while not predicate():
            if errors:
                raise RuntimeError('A native callback failed.')
            if monotonic() >= deadline:
                raise TimeoutError(message)
            gui.Yield()
            sleep(.01)

    def focus(control):
        check('named control is alive, visible and enabled',
              bool(control) and control.IsShownOnScreen() and control.IsEnabled() and bool(control.GetName()))
        top = wx.GetTopLevelParent(control)
        top.Raise()
        user32.SetForegroundWindow(top.GetHandle())
        control.SetFocus()
        pump(lambda: wx.Window.FindFocus() is control and user32.GetForegroundWindow() == top.GetHandle()
             and control.GetParent().GetClientRect().Contains(control.GetRect()),
             'The complete named control did not receive visible foreground focus.')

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
            for code in reversed(pressed):
                check('native key released', simulator.KeyUp(code))

    def press(control):
        focus(control)
        raw_key(wx.WXK_SPACE)

    def choose(control, index):
        focus(control)
        top = wx.GetTopLevelParent(control)
        raw_key(wx.WXK_HOME)
        for _ in range(index):
            raw_key(wx.WXK_DOWN)
        raw_key(wx.WXK_TAB)
        pump(lambda: control.GetSelection() == index and wx.Window.FindFocus() is not control
             and wx.Window.FindFocus() and wx.GetTopLevelParent(wx.Window.FindFocus()) is top,
             'Native choice or its queued Tab event did not settle.')

    def waiting(predicate, message, seconds=20):
        return predicate, message, monotonic() + seconds

    def current_child():
        rows = [peer for peer in wx.GetTopLevelWindows() if peer and isinstance(peer, wx.Dialog)
                and peer.GetTitle() == 'Prepare reading copy for speech' and peer.IsShown() and peer.IsModal()]
        if len(rows) > 1:
            raise ValueError('Native preparation dialog title is ambiguous.')
        return rows[0] if rows else None

    def observe_factory(parent, **kwargs):
        actual_run = kwargs['run']
        record_cancel = kwargs['cancel']
        def run(operation, done, *, on_failed, **options):
            record = SimpleNamespace(thread=None, returned=False, delivered=False,
                                     result=None, done=done, failed=on_failed)
            jobs.append(record)
            def work():
                record.thread = threading.get_ident()
                try:
                    record.result = operation()
                    return record.result
                finally:
                    record.returned = True
            def completed(value):
                try:
                    done(value)
                finally:
                    record.delivered = True
            def rejected(error):
                try:
                    on_failed(error)
                finally:
                    record.delivered = True
            return actual_run(work, completed, on_failed=rejected, **options)
        kwargs['run'] = run
        dialog = original_factory(parent, **kwargs)
        identity, deaths = dialog.GetId(), []
        def destroyed(event):
            if event.GetId() == identity:
                deaths.append(event.GetId())
            event.Skip()
        dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        peers.append(SimpleNamespace(dialog=dialog, deaths=deaths, cancel=record_cancel))
        return dialog

    def held_prepare(*args, **kwargs):
        result = original_prepare(*args, **kwargs)
        if hold.armed:
            hold.armed = False
            hold.result = result
            hold.ready.set()
            if not hold.release.wait(25):
                raise TimeoutError('The genuine preparation hold was not released.')
        return result

    raw_root = Path(mkdtemp(prefix='resonance-canonical-preparation-'))
    raw_identity = raw_root.lstat()
    root = backup_files.local_path(raw_root, exists=True)
    current_identity = root.lstat()
    check('the canonical authored root is the same ordinary directory',
          (raw_identity.st_dev, raw_identity.st_ino) == (current_identity.st_dev, current_identity.st_ino))
    library = LibraryApp(root / 'private-library')
    workspace = library.create_workspace('Synthetic canonical preparation')
    original = '😀 retained\r\n12 middle 5 kg.\r\nUnchanged end.'
    imported = library.add_text(workspace, 'Synthetic source text', original)
    desk = reading_desk.ReadingDesk(library, workspace, imported['edition'])
    page = desk.page(1)
    asset = library.assets.resolve(imported['asset'])
    asset_bytes = asset.read_bytes()
    check('the actual imported source retains every Unicode and CRLF byte', page.raw_text == original)
    store = narration.NarrationStore(library.root)
    initial = narration.new_project(original, title='Native canonical preparation', source_location=page.location)
    store.save(initial)
    frame = desktop_app.DesktopFrame(library)
    frame.SetSize((1180, 980))
    frame.Show()
    gui.SetTopWindow(frame)
    desktop_executor = frame.executor
    speech_preparation.create_speech_preparation = observe_factory
    speech_preparation.prepare_selection = held_prepare

    def source_guard():
        if frame.library is not library or frame._closing:
            raise InterruptedError('The authored Desktop source owner changed.')
        current = desk.page(1)
        if current.location != page.location or current.raw_text != original:
            raise ValueError('The current source identity or text changed.')

    def open_reader():
        check('the previous actual reading editor has returned', state.reader_returned)
        state.reader, state.controller, state.controls, state.reader_returned = None, None, None, False
        project, digest = store.load(initial.id)
        def ready(dialog, controller, controls):
            state.reader, state.controller, state.controls = dialog, controller, controls
            identity = dialog.GetId()
            def destroyed(event):
                if event.GetId() == identity:
                    state.reader_deaths.append(identity)
                event.Skip()
            dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        def launch():
            try:
                narration_editor.open_narration_editor(frame, store, project,
                    expected_digest=digest, guard=source_guard, on_ready=ready)
            finally:
                state.reader_returned = True
        wx.CallAfter(launch)

    def loaded():
        return (state.reader and state.reader.IsModal() and state.controller is not None
                and state.controls is not None)

    def prepare_reader():
        press(state.controls['speech_preparation'])
        yield waiting(lambda: current_child() is not None,
                      'The actual reading editor button did not open speech preparation.')

    def configure(dialog, locale):
        choose(dialog.mode, 1)
        choose(dialog.locale, locale)
        for name in ('numbers', 'units'):
            check('speech rule is initially unchecked', dialog.expansions[name].GetValue() is False)
            press(dialog.expansions[name])
            pump(lambda selected=name: dialog.expansions[selected].GetValue() is True,
                 'The native speech rule checkbox did not become checked.')

    def preview(dialog):
        press(dialog.buttons['preview'])
        yield waiting(lambda: not dialog.busy and dialog.proposal is not None,
                      'The genuine Desktop preparation worker did not publish its proposal.')

    def close_child(dialog):
        press(dialog.buttons['close'])
        yield waiting(lambda: not dialog and current_child() is None,
                      'The active preparation modal did not return before its parent.')

    def save_reader():
        press(state.controls['save'])
        yield waiting(lambda: not state.controller.dirty and state.controller.draft_digest is None,
                      'The actual Save action did not commit and retire its exact draft.')

    def close_reader():
        press(state.controls['close'])
        yield waiting(lambda: state.reader_returned and not state.reader,
                      'The actual saved reading editor did not return.')

    def unchanged_source():
        current = desk.page(1)
        return (asset.read_bytes() == asset_bytes and current.raw_text == original
                and current.location == page.location)

    def scenario():
        criterion('current_desktop_owner', wx.Platform == '__WXMSW__' and bool(identities))
        open_reader()
        yield waiting(loaded, 'The actual canonical reading editor did not open.')
        check('every existing reading action remains reachable', all(name in state.controls for name in
              ('normalize', 'pronunciation', 'spelling', 'appearance', 'paced_reading',
               'live_reading', 'speech_preparation', 'audio_studio', 'save')))
        cases = ((2, 'twelve middle five kilograms.'),
                 (1, "дванадцять middle п'ять кілограмів."),
                 (3, 'dvanásť middle päť kilogramov.'))
        for number, (locale, passage) in enumerate(cases):
            yield from prepare_reader()
            dialog = current_child()
            check('the actual preparation modal is owned by this reading editor',
                  dialog.GetParent() is state.reader and dialog.scope.GetSelection() == 0)
            check('preparation defaults to verbatim without a selected locale',
                  dialog.mode.GetSelection() == 0 and dialog.locale.GetSelection() == 0)
            if number == 0:
                before = narration.encode_project(state.controller.project)
                yield from preview(dialog)
                criterion('verbatim_is_exact', dialog.proposal.result.text == original
                    and not dialog.buttons['apply'].IsEnabled()
                    and narration.encode_project(state.controller.project) == before)
            configure(dialog, locale)
            yield from preview(dialog)
            expected = original.replace('12 middle 5 kg.', passage)
            check('the explicit locale produces the exact reviewed proposal',
                  dialog.proposal.result.text == expected and state.controller.pending_text == original)
            before_count = len(state.controller.project.revisions[:state.controller.project.cursor + 1])
            press(dialog.buttons['apply'])
            yield waiting(lambda: state.controller.pending_text == expected and dialog.applied is not None,
                          'Apply did not change the actual current reading project.')
            project = state.controller.project
            middle = expected.index(' middle ')
            source_middle = original.index(' middle ')
            spans = narration.source_spans(project)
            check('one compound revision preserves exact untouched interior coordinates',
                  project.cursor + 1 == before_count + 1
                  and project.revisions[project.cursor].changes is not None
                  and ('unchanged', source_middle, source_middle + 8, middle, middle + 8) in spans
                  and any(kind == 'derived' for kind, *_ in spans))
            check('the actual derivative is strict v5 with unchanged source provenance',
                  json.loads(narration.encode_project(project))['version'] == 5
                  and project.original_text == original and project.source_location == page.location
                  and unchanged_source())
            draft, _ = store.load(initial.id, draft=True)
            check('the genuine canonical recovery draft contains exact text, history and source maps',
                  narration.encode_project(draft) == narration.encode_project(project)
                  and narration.source_spans(draft) == spans)
            if number < 2:
                press(dialog.buttons['undo'])
                yield waiting(lambda: state.controller.pending_text == original,
                              'The same preparation Undo did not restore the exact source.')
                check('Undo restores exact original source mapping',
                      narration.source_spans(state.controller.project)
                      == (('unchanged', 0, len(original), 0, len(original)),))
            yield from close_child(dialog)
        criterion('three_explicit_locales', state.controller.pending_text == expected)
        accepted = narration.encode_project(state.controller.project)
        accepted_spans = narration.source_spans(state.controller.project)
        yield from save_reader()
        saved, _ = store.load(initial.id)
        criterion('compound_save_and_draft', narration.encode_project(saved) == accepted
                  and narration.source_spans(saved) == accepted_spans)
        yield from close_reader()
        open_reader()
        yield waiting(loaded, 'The actual reading editor did not reopen its saved project.')
        criterion('save_reopen_exact', narration.encode_project(state.controller.project) == accepted
                  and narration.source_spans(state.controller.project) == accepted_spans)
        focus(state.controls['editor'])
        raw_key(ord('Z'), (wx.WXK_CONTROL,))
        yield waiting(lambda: state.controller.pending_text == original,
                      'The native editor Undo shortcut did not restore the earlier revision.')
        focus(state.controls['editor'])
        raw_key(ord('Y'), (wx.WXK_CONTROL,))
        yield waiting(lambda: narration.encode_project(state.controller.project) == accepted,
                      'The native editor Redo shortcut did not restore exact compound history.')
        criterion('one_revision_undo_redo', narration.source_spans(state.controller.project) == accepted_spans)
        focus(state.controls['editor'])
        raw_key(ord('Z'), (wx.WXK_CONTROL,))
        yield waiting(lambda: state.controller.pending_text == original,
                      'The source revision was not restored before held-result controls.')
        yield from save_reader()
        unchanged = narration.encode_project(state.controller.project)

        for action in ('cancel', 'direct_destroy'):
            yield from prepare_reader()
            dialog = current_child()
            configure(dialog, 2)
            hold.ready.clear()
            hold.release.clear()
            hold.result = None
            hold.armed = True
            press(dialog.buttons['preview'])
            yield waiting(hold.ready.is_set, 'The genuine preparation did not reach its completion hold.')
            record, peer = jobs[-1], peers[-1]
            check('the held genuine result contains actual changes on the same owner',
                  peer.dialog is dialog and hold.result.result.changed and dialog.busy
                  and record.thread != threading.get_ident() and frame.executor is desktop_executor)
            if action == 'cancel':
                press(dialog.buttons['cancel'])
                yield waiting(peer.cancel.is_set, 'The native Cancel event did not reach its private owner.')
                check('Cancel is acknowledged before the completed proposal is released',
                      dialog.busy and dialog.proposal is None and not record.returned)
            else:
                dialog.Destroy()
                check('direct destruction immediately withdraws its private logical owner',
                      peer.cancel.is_set() and not dialog.alive
                      and narration.encode_project(state.controller.project) == unchanged)
            hold.release.set()
            # Native deletion is deferred to idle; it must really happen before
            # the unchanged-source and genuine late-completion assertions.
            yield waiting(lambda: record.returned and (record.delivered or action == 'direct_destroy')
                          and not frame.working
                          and (action == 'cancel' or (not dialog and len(peer.deaths) == 1)),
                          'The actual Desktop worker and requested native destruction did not settle.')
            if action == 'cancel':
                criterion('native_cancel_completed_proposal', dialog.proposal is None and not dialog.busy
                          and narration.encode_project(state.controller.project) == unchanged)
                yield from close_child(dialog)
            else:
                check('the current session may withdraw delivery only after genuine work returns',
                      not dialog and record.returned
                      and narration.encode_project(state.controller.project) == unchanged)
                record.done(hold.result)
                criterion('direct_destroy_and_late_callback', not dialog
                          and narration.encode_project(state.controller.project) == unchanged)
        yield from close_reader()
        criterion('one_existing_executor', jobs and all(job.thread != threading.get_ident()
                  and job.returned for job in jobs) and frame.executor is desktop_executor)
        criterion('native_owner_cleanup', len(state.reader_deaths) == 2
                  and peers and all(not peer.dialog and len(peer.deaths) == 1 for peer in peers))
        criterion('original_source_unchanged', unchanged_source()
                  and narration.encode_project(store.load(initial.id)[0]) == unchanged)
        state.finished = True

    sequence = scenario()
    timer = wx.Timer(gui)
    def drive(event=None):
        if state.entered or state.finished:
            return
        state.entered = True
        try:
            if monotonic() - state.started > 270:
                raise TimeoutError('The native preparation scenario exceeded its finite bound.')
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
                    raise AssertionError('Native preparation ended before its final oracles.')
                timer.Stop()
                gui.ExitMainLoop()
        except (Exception, KeyboardInterrupt):
            failed(traceback.format_exc() + '\nWaiting: ' + state.description)
            timer.Stop()
            hold.release.set()
            abort.request()
        finally:
            state.entered = False

    gui.Bind(wx.EVT_TIMER, drive, timer)
    successful = False
    try:
        timer.Start(30)
        gui.MainLoop()
        if errors or not state.finished:
            raise RuntimeError('Native preparation failed; see retained diagnostic records.')
        check('all selected installed module bytes remain exact', _installed_sources(*selected) == identities)
        check('the selected native probe remains exact', sha256(script.read_bytes()).hexdigest() == script_hash)
        check('the shipped complete license and upstream record remain exact',
              {name: sha256((vendor / name).read_bytes()).hexdigest() for name in licenses} == licenses)
        successful = True
    finally:
        timer.Stop()
        timer.SetOwner(None)
        abort.stop()
        hold.release.set()
        speech_preparation.create_speech_preparation = original_factory
        speech_preparation.prepare_selection = original_prepare
        if frame:
            frame._closing = True
            frame.cancel_event.set()
        desktop_executor.shutdown(wait=True, cancel_futures=False)
        close_search = getattr(library, 'close_search', None)
        if close_search is not None and not close_search():
            raise RuntimeError('The actual search owner has not confirmed cleanup.')
        if frame:
            progress = getattr(frame, 'operation_progress', None)
            if progress is not None:
                progress.close()
            frame.Destroy()
        gui.Yield()
        if successful:
            import shutil
            shutil.rmtree(root)
        else:
            print('RETAINED_FAILED_NATIVE_FIXTURE ' + str(root), file=sys.stderr, flush=True)
    print(json.dumps({'result': 'PASS', 'checks': criteria, 'native_key_checks': len(checks),
        'native_keyboard_automation': 'PASS', 'three_explicit_text_locales': ['en-US', 'uk-UA', 'sk-SK'],
        'compound_source_maps': 'PASS', 'canonical_saved_and_recovery_projects': 'PASS',
        'existing_desktop_worker': 'PASS', 'held_cancel_direct_deletion_late_callback': 'PASS',
        'source_identity': identities, 'probe_sha256': script_hash, 'license_identity': licenses,
        'speech_quality': 'NOT_RUN', 'physical_audio': 'NOT_RUN', 'native_file_picker': 'NOT_RUN',
        'NVDA': 'NOT_RUN', 'controlled_seams': ['authored imported text', 'hold after genuine preparation']},
        ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
