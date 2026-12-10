"""Uninstalled Windows development-only keyboard probe of per-book effect presets.

Qualification-only counterpart of the pinned installed probe. The entire native
interaction body is preserved verbatim; admission checks exact checkout bytes,
not installed modules. This cannot satisfy installed-package acceptance.
No synthesis, audio, NVDA speech, physical keyboard or listening is claimed.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
import subprocess
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback


CHECKOUT = Path(__file__).resolve().parents[1]


def load_script(name):
    path = CHECKOUT / 'scripts' / name
    spec = importlib.util.spec_from_file_location('_book_preset_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


def write_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def run_native(args, report):
    # This is deliberately separate from, and cannot pass, the installed probe.
    if args.source_commit != '6f29aef5eb1c1ea6e8bcc938ed8dd0d8d4613bf4':
        raise ValueError('Only the exact reviewed receiving source is admitted.')
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=CHECKOUT).decode('ascii').strip()
    if git('rev-parse', 'HEAD:carr-library/src') != git('rev-parse', args.source_commit + ':carr-library/src'):
        raise AssertionError('The development source tree differs from the exact receiving candidate.')
    try:
        importlib.metadata.distribution('universal-research-library')
    except importlib.metadata.PackageNotFoundError:
        pass
    else:
        raise AssertionError('Product must not be installed in this development-only probe.')
    report['qualification_commit'] = git('rev-parse', 'HEAD')
    report['source_tree'] = git('rev-parse', 'HEAD:carr-library/src')
    report['installed_package_acceptance'] = 'NOT_RUN'
    import ctypes
    from ctypes import wintypes
    import wx
    import carr_library
    from carr_library import preferences
    from carr_library.application import LibraryApp
    from carr_library.audio.book_audio import BookAudioService
    from carr_library.audio.book_export import output_parent
    from carr_library.audio.models import Role
    from carr_library.audio import book_plan, book_batch, book_store, builtin_effect_presets
    from carr_library.ui import book_batch_dialog, desktop_app

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        if label not in report['checks']:
            report['checks'].append(label)
            print('PASS:', label, flush=True)

    source_root = (CHECKOUT / 'src/carr_library').resolve(strict=True)
    check('actual carr_library imported only from reviewed checkout',
          Path(carr_library.__file__).resolve(strict=True) == source_root / '__init__.py')
    for module in (book_plan, book_batch, book_store, builtin_effect_presets,
                   book_batch_dialog, desktop_app):
        relative = Path(*module.__name__.split('.')[1:]).with_suffix('.py')
        actual = Path(module.__file__).resolve(strict=True)
        pinned = subprocess.check_output(
            ['git', 'show', args.source_commit + ':carr-library/src/carr_library/' + relative.as_posix()],
            cwd=CHECKOUT)
        digest = sha256(actual.read_bytes()).hexdigest()
        check('exact uninstalled source module ' + module.__name__,
              actual == source_root / relative and digest == sha256(pinned).hexdigest())
        report['source_module_sha256'][module.__name__] = digest

    errors = []

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            self.ExitMainLoop()
            return False

    class UnusedSynthesisProvider:
        calls = 0

        def cache_identity(self, voice):
            return {'fixture': 'native-preset-review-only', 'voice': voice}

        def synthesize(self, *arguments, **options):
            self.calls += 1
            raise AssertionError('Review and preparation must never start synthesis.')

    native = ctypes.WinDLL('user32', use_last_error=True)
    native.GetForegroundWindow.argtypes = ()
    native.GetForegroundWindow.restype = wintypes.HWND
    native.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    native.GetWindowThreadProcessId.restype = wintypes.DWORD
    native.IsWindow.argtypes = (wintypes.HWND,)
    native.IsWindow.restype = wintypes.BOOL
    gui = ProbeApp(False)
    gui.SetAssertMode(wx.APP_ASSERT_EXCEPTION)
    check('actual Windows wx controls', wx.Platform == '__WXMSW__')
    simulator = wx.UIActionSimulator()
    state = {'phase': 'select_book', 'index': 0, 'active': True, 'tabs': 0}
    deadline = monotonic() + 120
    frame = view = timer = None
    old_preference_file = preferences.preference_file
    with TemporaryDirectory(prefix='resonance-book-presets-') as temporary:
        root = Path(temporary).resolve(strict=True)
        preferences.preference_file = lambda: root / 'preferences/settings.json'
        library = LibraryApp(root / 'library')
        workspace = library.create_workspace('Персональні пресети — native fixture')
        editions = [library.add_text(workspace, title, text, authors=('Synthetic author',), language='uk')
                    for title, text in (('Перша книжка ü', 'Перший незмінний текст.'),
                                        ('Друга книжка č', 'Другий незмінний текст.'))]
        initial = [book_plan.capture_plan(library, workspace, edition['edition'],
                    role=Role('Narrator', voice='fixture:uk', language='uk'),
                    options=book_plan.SplitOptions(), sample_rate=8000) for edition in editions]
        original_assets = {path.name: sha256(path.read_bytes()).hexdigest()
                           for path in library.assets_dir.iterdir() if path.is_file()}
        output = root / 'exports'
        output.mkdir()
        output, _ = output_parent(output, library.root)
        provider = UnusedSynthesisProvider()
        books = BookAudioService(library, workspace, engine=provider)
        frame = desktop_app.DesktopFrame(library, ui_language=args.ui_language)
        gui.SetTopWindow(frame)
        frame.Show()
        view = book_batch_dialog.BookBatchDialog(frame, service=books)
        for plan in initial:
            view.state.add(plan)
        view.state.output(output)
        # A named inert voice is a fixture input, not a discovery/inference claim.
        view.voices = ({'id': 'fixture:uk'},)
        view.voice.SetItems(['Synthetic review-only voice'])
        view.voice.SetSelection(0)
        view.rate.SetStringSelection('8000')
        view.render(initial[0].id)
        view.show()
        view.dialog.Raise()
        window_handle = int(view.dialog.GetHandle())
        expected = builtin_effect_presets.builtin_effect_presets()[:2]
        state['current'] = list(initial)
        state['captured'] = []
        labels = {
            'en': ('Effect preset for the next review', 'Selected effect preset preview',
                   'No effect preset', 'Saved ordered book batches'),
            'uk': ('Пресет ефектів для наступного перегляду', 'Перегляд вибраного пресета ефектів',
                   'Без пресета ефектів', 'Збережені впорядковані добірки книг'),
        }[args.ui_language]
        check('localized named native preset chooser',
              isinstance(view.effect_preset, wx.Choice) and view.effect_preset.GetName() == labels[0]
              and view.effect_preset.GetString(0) == labels[2]
              and view.effect_preset.GetSelection() == 0)
        check('localized read-only native preset preview',
              isinstance(view.effect_preset_preview, wx.TextCtrl)
              and view.effect_preset_preview.GetName() == labels[1]
              and not view.effect_preset_preview.IsEditable())

        def press(key, owner=None):
            owner = owner or view.dialog
            foreground = native.GetForegroundWindow()
            pid = wintypes.DWORD()
            thread = native.GetWindowThreadProcessId(foreground, ctypes.byref(pid))
            check('native keyboard is confined to the owned foreground dialog',
                  monotonic() < deadline and foreground == int(owner.GetHandle())
                  and thread != 0 and pid.value == os.getpid())
            check('Windows accepted real key injection', simulator.Char(key))
            report['native_key_events'] += 1

        def tab_press(key):
            button = view.buttons[key]
            check('owned action enabled ' + key, button.IsEnabled() and button.GetParent() is view.body)
            if wx.Window.FindFocus() is button:
                press(wx.WXK_SPACE)
                state['tabs'] = 0
                return True
            if state['tabs'] >= 80:
                raise AssertionError('Native Tab did not reach the book action: ' + key)
            state['tabs'] += 1
            press(wx.WXK_TAB)
            return False

        def ready():
            return not view.busy and not frame.working

        def poll(event=None):
            if not state['active']:
                return
            try:
                if monotonic() >= deadline:
                    raise TimeoutError('The native preset workflow exceeded its 120-second deadline.')
                phase, index = state['phase'], state['index']
                report['phase'] = phase
                if phase == 'select_book':
                    view.selected.SetFocus()
                    state['phase'] = 'book_keys'
                elif phase == 'book_keys':
                    check('native book list has focus', wx.Window.FindFocus() is view.selected)
                    press(wx.WXK_HOME)
                    for _ in range(index):
                        press(wx.WXK_DOWN)
                    state['phase'] = 'book_selected'
                elif phase == 'book_selected':
                    check('exact reviewed book selected ' + str(index),
                          view.selection() == state['current'][index].id)
                    view.pan.SetFocus()
                    state['phase'] = 'reach_preset'
                elif phase == 'reach_preset':
                    check('preceding named field has focus', wx.Window.FindFocus() is view.pan)
                    press(wx.WXK_TAB)
                    state['phase'] = 'preset_keys'
                elif phase == 'preset_keys':
                    check('preset chooser reached through native Tab', wx.Window.FindFocus() is view.effect_preset)
                    press(wx.WXK_HOME)
                    for _ in range(index + 1):
                        press(wx.WXK_DOWN)
                    state['phase'] = 'preset_selected'
                elif phase == 'preset_selected':
                    check('native preset selection and readable preview ' + str(index),
                          view.effect_preset.GetSelection() == index + 1
                          and expected[index].name in view.effect_preset_preview.GetValue())
                    state['phase'] = 'replace'
                elif phase == 'replace':
                    if tab_press('replace'):
                        state['phase'] = 'captured'
                elif phase == 'captured' and ready():
                    plan = view.state.rows[index]['plan']
                    check('selected preset captured on exact book ' + str(index),
                          plan.id != state['current'][index].id
                          and plan.preset_name == expected[index].name
                          and plan.role.effects == expected[index].effects
                          and plan.source == state['current'][index].source
                          and view.state.rows[index]['output'] == output)
                    other = 1 - index
                    check('other book settings unchanged ' + str(index),
                          view.state.rows[other]['plan'] == state['current'][other])
                    state['current'][index] = plan
                    state['captured'].append(plan.to_dict())
                    state['index'] += 1
                    state['phase'] = 'select_book' if state['index'] < 2 else 'preview'
                elif phase == 'preview':
                    if tab_press('preview'):
                        state['phase'] = 'reviewed'
                elif phase == 'reviewed' and ready():
                    check('native exact preview names both independent presets',
                          view.state.reviewed is not None and not view.state.reviewed.prepared
                          and all(preset.name in view.report_box.GetValue() for preset in expected)
                          and '80' in view.report_box.GetValue() and '2600' in view.report_box.GetValue())
                    state['phase'] = 'prepare'
                elif phase == 'prepare':
                    if tab_press('prepare'):
                        state['phase'] = 'prepared'
                elif phase == 'prepared' and ready():
                    check('native preparation persisted both exact immutable plans',
                          view.state.reviewed is not None and view.state.reviewed.prepared
                          and all(book_store.BookStore(library.root).load(plan.id).to_dict() == plan.to_dict()
                                  for plan in state['current']))
                    state['batch_id'] = view.state.batch.id
                    state['phase'] = 'new'
                elif phase == 'new':
                    if tab_press('new'):
                        state['phase'] = 'cleared'
                elif phase == 'cleared':
                    check('new native workspace clears the old selection', not view.state.rows)
                    state['phase'] = 'saved'
                elif phase == 'saved':
                    if tab_press('saved'):
                        state['phase'] = 'saved_choice'
                elif phase == 'saved_choice':
                    prompts = [window for window in wx.GetTopLevelWindows()
                               if isinstance(window, wx.SingleChoiceDialog)
                               and window.IsShown() and window.GetTitle() == labels[3]]
                    if not prompts:
                        return
                    check('exact owned saved-batch chooser', len(prompts) == 1 and prompts[0].GetParent() is view.dialog)
                    state['prompt'] = prompts[0]
                    children = list(prompts[0].GetChildren())
                    lists = [child for child in children if isinstance(child, wx.ListBox)]
                    check('one saved batch available in native chooser', len(lists) == 1 and lists[0].GetCount() == 1)
                    lists[0].SetFocus()
                    state['phase'] = 'saved_keys'
                elif phase == 'saved_keys':
                    press(wx.WXK_HOME, state['prompt'])
                    press(wx.WXK_RETURN, state['prompt'])
                    state['phase'] = 'reopened'
                elif phase == 'reopened' and ready():
                    check('native reopen retains each captured preset and effect chain',
                          view.state.batch is not None and view.state.batch.id == state['batch_id']
                          and [row['plan'].to_dict() for row in view.state.rows] == state['captured'])
                    check('reopened batch requires fresh output approval',
                          view.state.reviewed is None and all(row['output'] is None for row in view.state.rows)
                          and not view.buttons['run'].IsEnabled())
                    state['phase'] = 'close'
                elif phase == 'close':
                    if tab_press('close'):
                        state['phase'] = 'closed'
                elif phase == 'closed' and not view.alive and not frame.working:
                    if native.IsWindow(window_handle):
                        return
                    check('native book dialog completed ordinary close', True)
                    check('original retained source bytes unchanged', original_assets == {
                        path.name: sha256(path.read_bytes()).hexdigest()
                        for path in library.assets_dir.iterdir() if path.is_file()})
                    check('review and preparation performed no synthesis or export',
                          provider.calls == 0 and not list(output.iterdir()))
                    state['active'] = False
                    timer.Stop()
                    gui.ExitMainLoop()
            except BaseException:
                errors.append(traceback.format_exc())
                report.update(status='FAIL', error=errors[-1])
                write_report(args.report, report)
                state['active'] = False
                timer.Stop()
                # Preserve the primary failure even if a nested native chooser
                # has already been destroyed during its accepted callback.
                for prompt in wx.GetTopLevelWindows():
                    try:
                        if (isinstance(prompt, wx.SingleChoiceDialog)
                                and prompt.GetParent() is view.dialog and prompt.IsModal()):
                            prompt.EndModal(wx.ID_CANCEL)
                    except RuntimeError:
                        pass
                gui.ExitMainLoop()

        timer = wx.Timer(frame)
        frame.Bind(wx.EVT_TIMER, poll, timer)
        timer.Start(40)
        try:
            gui.MainLoop()
            if errors:
                raise AssertionError(errors[-1])
            check('complete native per-book preset workflow', state['phase'] == 'closed' and not state['active'])
            report.update(status='PASS', per_book_preset_keyboard='PASS', prepare_and_reopen='PASS',
                          captured_plans=[{'id': plan.id, 'fingerprint': plan.fingerprint,
                                           'preset_name': plan.preset_name} for plan in state['current']])
        finally:
            state['active'] = False
            timer.Stop()
            view.cancel.set()
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            if view.alive:
                view.dispose()
            frame._closing = True
            progress = getattr(frame, 'operation_progress', None)
            if progress is not None:
                progress.close()
            frame.Destroy()
            gui.Yield()
            preferences.preference_file = old_preference_file


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--ui-language', choices=('en', 'uk'), required=True)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args(argv)
    report = dict(schema=1, status='NOT_RUN', source_commit=args.source_commit,
        ui_language=args.ui_language, checks=[], source_module_sha256={}, native_key_events=0,
        installed_package_acceptance='NOT_RUN',
        probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        synthesis='NOT_RUN', nvda='NOT_RUN', physical_keyboard='NOT_RUN', listening='NOT_RUN')
    if not args.native or os.name != 'nt':
        report['reason'] = 'Explicit uninstalled Windows development execution is required.'
        write_report(args.report, report)
        return 77
    finished = Event()

    def watchdog():
        if not finished.wait(180):
            report.update(status='FAIL', reason='Native preset probe exceeded 180 seconds.')
            write_report(args.report, report)
            os._exit(1)

    Thread(target=watchdog, daemon=True, name='book-preset-native-watchdog').start()
    started = monotonic()
    try:
        run_native(args, report)
        return 0
    except BaseException:
        report.update(status='FAIL', error=traceback.format_exc())
        return 1
    finally:
        finished.set()
        report['elapsed_seconds'] = monotonic() - started
        write_report(args.report, report)
        print(json.dumps(report, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    raise SystemExit(main())
