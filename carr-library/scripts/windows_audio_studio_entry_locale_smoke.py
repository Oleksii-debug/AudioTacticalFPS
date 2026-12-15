"""Source-only native qualification of the two outer Audio Studio menu routes.

Actual DesktopFrame, catalog, ReadingDesk worker, Studio dialog, managed save,
owned injected keys and independent UIA/MSAA observations. Busy refusals call
the production handlers while a declared real worker is held. A queue barrier
controls cancellation/stale-delivery timing; one retained fixture is temporarily
moved and restored to exercise the real missing-source error. No source reader,
dialog, store or controller is replaced. No synthesis, physical keyboard, human
listening, NVDA, installation or whole-Studio acceptance is claimed.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback


ROOT = Path(__file__).resolve().parents[1]
COMMANDS = {'open': 'menu.4f86f45407fd8b05b8389883',
            'prepare': 'menu.f4e1a3b295a8a0951feec355'}
CASES = ('open_empty', 'prepare_selected', 'prepare_missing', 'open_busy', 'prepare_busy',
         'prepare_cancelled', 'prepare_stale', 'prepare_source_failure')
RAW = 'First literal {source}&.\fДругий незмінний текст Ω.'
TITLE = 'Книжка {1}& Ω'
JOB = 'Preparing a separate narration copy of the selected source'
EXPECTED = {
    'en': {
        'window': 'Audio Studio — Local only',
        'dirty_window': 'Audio Studio — Local only — unsaved changes',
        'title': 'Project title', 'script': 'Editable narration or dialogue script',
        'studio_status': 'Audio Studio status and render progress',
        'voices_loaded': 'Local voices loaded. Choose a voice for this project.',
        'voices_empty': 'No local voice is available. Install/configure a supported local voice and reload.',
        'status': 'Library operation status',
        'open_busy': 'Wait for the library operation or cancel it before opening Audio Studio.',
        'source_busy': 'Narration source was not opened: Wait for the library operation or cancel it first.',
        'missing': 'Narration source was not opened: Select a book in Books and Collections first.',
        'source_error': 'Narration source was not opened: ',
        'read_cancelled': 'Search cancelled or timed out.',
        'retained_missing': 'missing or ambiguous retained asset',
        'stale': 'Narration import discarded because the selected source changed or was cancelled.',
        'job': JOB, 'cancel': 'Cancel current operation',
        'cancelling': 'Cancellation requested. Waiting for the operation to stop or save its result.',
    },
    'uk': {
        'window': 'Аудіостудія — лише локально',
        'dirty_window': 'Аудіостудія — лише локально — незбережені зміни',
        'title': 'Назва проєкту', 'script': 'Редагований текст начитки або діалогів',
        'studio_status': 'Стан аудіостудії та перебіг рендерингу',
        'voices_loaded': 'Локальні голоси завантажено. Виберіть голос для цього проєкту.',
        'voices_empty': 'Немає доступного локального голосу. Установіть або налаштуйте підтримуваний локальний голос і оновіть список.',
        'status': 'Стан операцій бібліотеки',
        'open_busy': 'Дочекайтеся завершення операції бібліотеки або скасуйте її, перш ніж відкривати аудіостудію.',
        'source_busy': 'Джерело для озвучення не відкрито: Спочатку дочекайтеся завершення операції бібліотеки або скасуйте її.',
        'missing': 'Джерело для озвучення не відкрито: Спочатку виберіть книжку в розділі «Книжки й колекції».',
        'source_error': 'Джерело для озвучення не відкрито: ',
        'read_cancelled': 'Пошук скасовано або час очікування вичерпано.',
        'retained_missing': 'збережений ресурс відсутній або його неможливо однозначно визначити',
        'stale': 'Імпорт тексту для озвучення відхилено, оскільки вибране джерело змінилося або операцію скасовано.',
        'job': 'Підготовка окремої копії вибраного джерела для озвучення',
        'cancel': 'Скасувати поточну операцію',
        'cancelling': 'Запит на скасування надіслано. Очікуємо зупинення операції або збереження її результату.',
    },
}
PROVIDER_PHASES = ('open_empty', 'prepare_selected', 'prepare_missing', 'open_busy', 'prepare_busy',
                   'prepare_cancelled:progress', 'prepare_cancelled',
                   'prepare_stale:progress', 'prepare_stale', 'prepare_source_failure')


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def load_helper(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_native(report, timeout, persist_failure):
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library.application import LibraryApp
    from carr_library.audio.managed import ManagedProjects
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.ui.desktop_app import DesktopFrame

    require(wx.Platform == '__WXMSW__', 'Actual Windows native wx controls are required.')
    language, expected = report['language'], EXPECTED[report['language']]
    observer = load_helper(ROOT / 'tests/ui/probe_literature_matrix_providers.py', 'studio_entry_provider_observer')
    report['helper_sha256'] = {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in (
        'tests/ui/probe_literature_matrix_providers.py', 'tests/ui/probe_catalog_quality_providers.py')}
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    errors, timers, releases = [], [], []
    active = dict(done=False, case='initialization')
    deadline = monotonic() + timeout

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            error = traceback.format_exc()
            errors.append(error)
            persist_failure(error)
            for release in releases:
                release.set()
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return False

    app = ProbeApp(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    report.update(wx=wx.version(), native_keyboard='EXECUTED', menu_dispatch='REAL_BOUND_WX_MENU_EVENTS',
        busy_dispatch='DIRECT_PRODUCTION_HANDLERS_DURING_REAL_HELD_WORKER',
        queue_barrier='DECLARED_REAL_EXECUTOR_QUEUE_TIMING_FIXTURE',
        stale_selection='EXPLICIT_NATIVE_CONTROL_SELECTION_WHILE_READ_QUEUED',
        missing_source='RETAINED_FIXTURE_TEMPORARILY_MOVED_AND_RESTORED')

    def check(message, condition):
        require(condition, message)
        report['checks'].append(dict(case=active['case'], check=message))

    def wait(predicate, message, seconds=20):
        until = min(deadline, monotonic() + seconds)
        while monotonic() < until:
            require(not errors, '\n'.join(errors))
            value = predicate()
            if value:
                return value
            yield
        raise TimeoutError(message)

    def owned(window):
        handle, pid = user.GetForegroundWindow(), wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        return bool(handle and pid.value == os.getpid() and handle == int(window.GetHandle()))

    def key(window, code, modifiers=wx.MOD_NONE):
        require(owned(window), 'Native input requires the exact owned foreground window.')
        require(simulator.Char(code, modifiers), 'Windows refused the injected native key.')
        report['keyboard_events'].append(dict(case=active['case'], key=code, modifiers=modifiers,
                                             hwnd=int(window.GetHandle())))

    def focus(window, control):
        window.Raise()
        control.SetFocus()
        yield from wait(lambda: owned(window) and control.HasFocus(), 'Native control focus did not settle.')

    def children(window):
        result = []
        for child in window.GetChildren():
            result.append(child)
            result.extend(children(child))
        return result

    def modal(title):
        return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
                     and not w.IsBeingDeleted() and w.IsShown() and w.IsModal() and w.GetTitle() == title), None)

    def observe(phase, fields, *, rich_script=None):
        require(rich_script is None or bool(rich_script.GetWindowStyleFlag() & wx.TE_RICH2),
                'The declared Studio document must be its actual native rich-edit script.')
        targets = [dict(control=name, hwnd=int(control.GetHandle()), expected_name=name,
            expected_value=value, expected_focus=focused, expected_enabled=True, expected_readonly=readonly,
            expected_uia_role=50030 if control is rich_script else 50004, expected_msaa_role=42,
            value_pattern='text' if control is rich_script else 'multiline')
            for control, name, value, focused, readonly in fields]
        stage = dict(case=active['case'], phase=phase, status='FAIL', targets=targets, rows=[])
        report['provider_stages'].append(stage)
        stage['rows'] = observer.observe(app, targets, min(15, max(1, deadline - monotonic())))
        require(len(stage['rows']) == len(targets), 'Provider rows do not match exact native targets.')
        for target, row in zip(targets, stage['rows'], strict=True):
            check('independent provider keeps exact native field identity',
                  row['control'] == target['control'] and row['hwnd'] == target['hwnd'])
            for layer in ('uia', 'msaa'):
                data = row[layer]
                check(layer + ' exact name and text role', data['result'] == 'OBSERVED'
                      and data['name'] == target['expected_name'] and data['role'] == target['expected_' + layer + '_role'])
                value = data['value_observation']
                if target['value_pattern'] == 'text':
                    # RichEdit exposes a UIA Document and its MSAA story includes
                    # exactly one final CR even when empty (Microsoft ITextRange).
                    # Preserve every source character, including the literal FF.
                    method = ('IUIAutomationTextPattern.DocumentRange.GetText' if layer == 'uia'
                              else 'IAccessible.accValue(CHILDID_SELF)')
                    literal = target['expected_value'] + ('\r' if layer == 'msaa' else '')
                    matches = value.get('method') == method and value.get('value') == literal
                else:
                    matches = value['value'].replace('\r\n', '\n') == target['expected_value']
                check(layer + ' complete literal value', value['result'] == 'OBSERVED'
                      and value['complete'] is True and matches)
            check('native focus enabled and readonly state remain independent',
                  row['uia']['enabled'] is True and row['uia']['has_focus'] is target['expected_focus']
                  and not bool(row['msaa']['state'] & 1)
                  and bool(row['msaa']['state'] & 4) is target['expected_focus']
                  and bool(row['msaa']['state'] & 0x40) is target['expected_readonly'])
        stage['status'] = 'PASS'

    with TemporaryDirectory(prefix='res02-studio-entry-') as temporary:
        private = Path(temporary).resolve(strict=True)
        source = private / 'original-source.txt'
        source.write_bytes(RAW.encode('utf-8'))
        library = LibraryApp(private / 'library')
        workspace = library.create_workspace('Synthetic Studio entry sources')
        empty_workspace = library.create_workspace('Synthetic empty Studio entry')
        book = library.import_file(workspace, source, title=TITLE)
        require(book['state'] == 'complete', repr(book))
        other = library.add_text(workspace, 'Other literal book', 'Different original source.')
        retained = library.assets.resolve(book['asset'])
        other_retained = library.assets.resolve(other['asset'])
        missing = private / 'held-original.txt'
        originals = {path.relative_to(private).as_posix(): sha256(path.read_bytes()).hexdigest()
                     for path in (source, retained, other_retained)}
        report['original_sha256'] = originals
        desk = ReadingDesk(library, workspace, book['edition'])
        pages = [desk.page(index) for index in range(1, len(desk.pages) + 1)]
        require('\f'.join(page.raw_text for page in pages) == RAW, 'The fixture source must have exact real pages.')
        report['source_fixture'] = dict(title=TITLE, source_text=RAW, workspace=workspace,
            edition=book['edition'], revision=desk.revision, page_sha256=[sha256(page.raw_text.encode()).hexdigest() for page in pages])
        frame = DesktopFrame(library, ui_language=language)
        app.SetTopWindow(frame)
        frame.SetSize((1200, 1000))
        frame.Show()
        frame.Raise()
        frame._open_workspace(workspace)
        managed = ManagedProjects(library.root)
        saved_path, saved_sha = None, None

        def settled():
            return frame.IsEnabled() and not frame.working and not frame.busy

        def panel():
            return frame.book.GetPage(1)

        def invoke(route):
            binding = frame.keyboard_commands.bindings[COMMANDS[route]]
            require(binding.item.IsEnabled(), 'The real registered Audio menu command must be available.')
            report['menu_events'].append(dict(case=active['case'], command=COMMANDS[route], native_id=binding.item.GetId()))
            event = wx.CommandEvent(wx.EVT_MENU.typeId, binding.item.GetId())
            event.SetEventObject(frame)
            require(frame.GetEventHandler().ProcessEvent(event), 'The native bound Audio command was not handled.')

        def begin(case, route):
            active['case'] = case
            require(settled(), 'A prior real library operation is still active.')
            frame.choice.SetFocus()
            wx.CallAfter(invoke, route)

        def finish(case, **detail):
            current = {relative: sha256((private / relative).read_bytes()).hexdigest() for relative in originals}
            check('all original fixture files remain byte-identical', current == originals)
            check('no source reading creates quotation authority', library._selections == {})
            if saved_path is not None:
                check('completed derivative remains unchanged after later entry attempts',
                      saved_path.is_file() and sha256(saved_path.read_bytes()).hexdigest() == saved_sha)
            report['cases'].append(dict(id=case, status='PASS', projects=len(managed.projects()),
                original_sha256={relative:dict(before=value, after=current[relative]) for relative, value in originals.items()}, **detail))

        def select(edition):
            yield from wait(lambda: settled() and panel().ready and edition in panel().book_ids,
                            'The actual catalog did not finish loading the required edition.')
            frame.book.SetSelection(1)
            control = panel().books
            yield from focus(frame, control)
            key(frame, wx.WXK_HOME)
            for _ in range(panel().book_ids.index(edition)):
                key(frame, wx.WXK_DOWN)
            yield from wait(lambda: panel()._selection()[2] == edition,
                            'Native catalog arrows did not select the exact source edition.')

        def status(message, phase=None, *, idle=True):
            yield from wait(lambda: (not idle or settled()) and frame.status.HasFocus()
                            and frame.status.GetValue() == message and owned(frame),
                            'The exact localized native status did not settle: ' + message)
            observe(phase or active['case'], [(frame.status, expected['status'], message, True, True)])

        def studio(imported):
            nonlocal saved_path, saved_sha
            title = expected['dirty_window' if imported else 'window']
            dialog = yield from wait(lambda: modal(title), 'The real Audio Studio handoff did not open.', 40)
            fields = {child.GetName(): child for child in children(dialog) if isinstance(child, wx.TextCtrl)}
            require({expected['script'], expected['title'], expected['studio_status']} <= set(fields),
                    'Studio handoff fields are missing.')
            script, project_title = fields[expected['script']], fields[expected['title']]
            studio_status = fields[expected['studio_status']]
            yield from wait(lambda: script.IsEnabled() and owned(dialog), 'Real local voice discovery did not settle.', 40)
            voice_notice = studio_status.GetValue()
            check('initial voice discovery has localized owned caption and literal runtime detail',
                  voice_notice.split('\n', 1)[0] in (expected['voices_loaded'], expected['voices_empty']))
            check('entry transfers exact literal source and title',
                  script.GetValue() == (RAW if imported else '') and project_title.GetValue() == (TITLE if imported else 'Audio project'))
            yield from focus(dialog, script)
            key(dialog, wx.WXK_TAB)
            yield from wait(lambda: not script.HasFocus(), 'Real Tab did not leave the editable source field.')
            key(dialog, wx.WXK_TAB, wx.MOD_SHIFT)
            yield from wait(script.HasFocus, 'Real Shift+Tab did not return to the exact source field.')
            observe(active['case'], [(script, expected['script'], RAW if imported else '', True, False),
                                    (project_title, expected['title'], TITLE if imported else 'Audio project', False, False),
                                    (studio_status, expected['studio_status'], voice_notice, False, True)],
                    rich_script=script)
            if imported:
                key(dialog, ord('S'), wx.MOD_CONTROL)
                yield from wait(lambda: len(managed.projects()) == 1 and dialog.GetTitle() == expected['window'],
                                'Native Ctrl+S did not save the handed-off derivative.')
                actual_title, saved_path = managed.projects()[0]
                value = json.loads(saved_path.read_text(encoding='utf-8'))
                reference = value['source_reference']
                check('managed handoff save preserves original source and revision', actual_title == TITLE
                      and value['draft']['source_text'] == RAW and value['draft']['edits'] == []
                      and value['draft']['source_sha256'] == sha256(RAW.encode()).hexdigest()
                      and reference['kind'] == 'library-source-reading-copy'
                      and reference['workspace'] == workspace and reference['edition'] == book['edition']
                      and reference['revision'] == desk.revision and len(reference['pages']) == len(pages))
                saved_sha = sha256(saved_path.read_bytes()).hexdigest()
                report['saved_derivative'] = dict(sha256=saved_sha, title=actual_title,
                    source_sha256=value['draft']['source_sha256'], source_reference=reference)
            key(dialog, wx.WXK_ESCAPE)
            yield from wait(lambda: modal(title) is None and modal(expected['window']) is None and settled(),
                            'Native Escape did not close the handed-off Studio window.')
            yield from wait(lambda: owned(frame), 'Closing Studio did not return the owned desktop.')

        def barrier():
            entered, release = Event(), Event()
            releases.append(release)
            def hold():
                entered.set()
                require(release.wait(timeout), 'The declared queue barrier exceeded its deadline.')
            future = frame.executor.submit(hold)
            yield from wait(entered.is_set, 'The real executor did not start its declared queue barrier.')
            return release, future

        def scenario():
            yield from wait(lambda: settled() and panel().ready and owned(frame),
                            'The actual initial desktop/catalog load did not settle.')
            begin('open_empty', 'open')
            yield from studio(False)
            finish('open_empty')

            active['case'] = 'prepare_selected'
            yield from select(book['edition'])
            begin('prepare_selected', 'prepare')
            yield from studio(True)
            finish('prepare_selected')

            frame._open_workspace(empty_workspace)
            yield from wait(lambda: settled() and panel().ready and not panel().book_ids and owned(frame),
                            'The actual empty workspace did not settle.')
            begin('prepare_missing', 'prepare')
            yield from status(expected['missing'])
            finish('prepare_missing')
            frame._open_workspace(workspace)
            yield from select(book['edition'])

            release = Event()
            releases.append(release)
            future = frame.run_job(JOB, lambda: release.wait(timeout))
            check('busy fixture is an actual active DesktopFrame worker', future is not None and frame.working and not future.done())
            for case, handler, message in (('open_busy', frame.audio_studio_actions.open, expected['open_busy']),
                                           ('prepare_busy', frame.audio_studio_actions.from_selected_book, expected['source_busy'])):
                active['case'] = case
                report['direct_handlers'].append(dict(case=case, handler='open' if case == 'open_busy' else 'from_selected_book'))
                handler()
                yield from status(message, idle=False)
                check('busy refusal leaves the real active worker and source intact', frame.working and not future.done())
                finish(case)
            release.set()
            yield from wait(settled, 'The real held worker did not settle.')

            active['case'] = 'prepare_cancelled'
            yield from select(book['edition'])
            release, held = yield from barrier()
            begin('prepare_cancelled', 'prepare')
            yield from status(expected['job'] + '…', 'prepare_cancelled:progress', idle=False)
            check('canonical read job is queued behind the declared barrier', frame.working and not held.done())
            check('native Cancel has the exact localized name', frame.cancel_button.GetName() == expected['cancel'])
            yield from focus(frame, frame.cancel_button)
            key(frame, wx.WXK_SPACE)
            yield from wait(lambda: frame.cancel_event.is_set() and frame.status.GetValue() == expected['cancelling'],
                            'Actual native Cancel did not request worker cancellation.')
            release.set()
            yield from status(expected['source_error'] + expected['read_cancelled'])
            check('cancelled source read opens no Studio window', modal(expected['dirty_window']) is None)
            finish('prepare_cancelled', cancellation='NATIVE_CANCEL_BUTTON_BEFORE_REAL_SOURCE_READ')

            active['case'] = 'prepare_stale'
            yield from select(book['edition'])
            release, held = yield from barrier()
            begin('prepare_stale', 'prepare')
            yield from status(expected['job'] + '…', 'prepare_stale:progress', idle=False)
            panel().books.SetSelection(panel().book_ids.index(other['edition']))
            check('controlled native selection changed while the real read is queued',
                  panel()._selection()[2] == other['edition'] and not held.done())
            release.set()
            yield from status(expected['stale'])
            check('stale actual source result opens no Studio window', modal(expected['dirty_window']) is None)
            finish('prepare_stale', selection_fixture=report['stale_selection'])

            active['case'] = 'prepare_source_failure'
            yield from select(book['edition'])
            retained.rename(missing)
            try:
                begin('prepare_source_failure', 'prepare')
                yield from status(expected['source_error'] + expected['retained_missing'])
                check('missing retained source opens no Studio window', modal(expected['dirty_window']) is None)
            finally:
                missing.rename(retained)
            finish('prepare_source_failure', source_fixture=report['missing_source'])
            check('both declared Audio commands ran as real native menu events',
                  Counter(row['command'] for row in report['menu_events']) == Counter({COMMANDS['open']:1, COMMANDS['prepare']:5}))
            check('all eight entry cases and exact provider phases completed',
                  tuple(row['id'] for row in report['cases']) == CASES
                  and tuple(row['phase'] for row in report['provider_stages']) == PROVIDER_PHASES)

        procedure = scenario()

        def drive():
            if active['done']:
                return
            try:
                require(monotonic() < deadline, 'Native Audio Studio entry exceeded its deadline.')
                next(procedure)
            except StopIteration:
                active['done'] = True
                return
            except BaseException:
                error = traceback.format_exc()
                errors.append(error)
                persist_failure(error)
                active['done'] = True
                for release in releases:
                    release.set()
                for window in wx.GetTopLevelWindows():
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                return
            timers.append(wx.CallLater(30, drive))

        try:
            wx.CallAfter(drive)
            while not active['done']:
                app.Yield()
                wx.MilliSleep(15)
            require(not errors, '\n'.join(errors))
            require(tuple(row['id'] for row in report['cases']) == CASES, 'Not every native entry case completed.')
        finally:
            active['done'] = True
            for release in releases:
                release.set()
            procedure.close()
            for timer in timers:
                timer.Stop()
            frame._closing = True
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            if missing.exists() and not retained.exists():
                missing.rename(retained)
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            frame.Destroy()
            app.Yield()
            del activation


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=300)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', language=args.language, source_commit=args.source_commit,
        checks=[], cases=[], keyboard_events=[], menu_events=[], provider_stages=[], direct_handlers=[],
        nvda='NOT_RUN', physical_keyboard='NOT_RUN', human_listening='NOT_RUN',
        language_quality='NOT_RUN', synthesis='NOT_RUN', playback='NOT_RUN', whole_studio='NOT_RUN',
        application_build='NOT_RUN', application_install='NOT_RUN', application_installed=False)
    settled = Event()

    def persist():
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def persist_failure(error):
        report['status'] = 'FAIL'
        report.setdefault('error', error)
        persist()

    def watchdog():
        if not settled.wait(args.timeout + 30):
            report['watchdog_error'] = 'The actual native Studio entry exceeded its watchdog.'
            persist_failure(report['watchdog_error'])
            print(json.dumps(report, ensure_ascii=True), flush=True)
            os._exit(124)

    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode,
                'This required source probe runs on Windows with -I -B.')
        require(not list(importlib.metadata.distributions(name='universal-research-library')),
                'The application must remain uninstalled.')
        require(0 < args.timeout <= 300, 'The native timeout must be between 1 and 300 seconds.')
        Thread(target=watchdog, daemon=True).start()
        sys.path.insert(0, str(ROOT / 'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(ROOT / 'src', args.source_commit)
        script = Path(__file__).resolve(strict=True)
        require(_blob(script.read_bytes()) == context['inventory'].get(script.relative_to(context['repository']).as_posix()),
                'The Studio entry probe differs from its admitted committed bytes.')
        sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
        run_native(report, args.timeout, persist_failure)
        repeated = source_checkout(context['source'], args.source_commit)
        require(repeated['tree'] == context['tree'], 'The admitted source tree changed during native execution.')
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context, [
            name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')])
        report['probe_sha256'] = sha256(script.read_bytes()).hexdigest()
        report['source_admission_sha256'] = sha256((ROOT / 'scripts/windows_incremental_backup_smoke.py').read_bytes()).hexdigest()
        report['status'] = 'PASS'
    except Exception:
        persist_failure(traceback.format_exc())
    finally:
        settled.set()
    persist()
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
