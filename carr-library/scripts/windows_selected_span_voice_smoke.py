"""Actual Windows selection, save/reopen and public Piper span-voice qualification.

Native injected keys activate unmodified product controls. Programmatic focus
and selection prepare authored fixtures. No physical user, human listening,
NVDA speech, clone quality or installed application is claimed.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from threading import Event, Thread
from time import monotonic
import traceback

ROOT = Path(__file__).resolve().parents[1]
TEXT = 'До́брого ра́нку. Це пе́рший рядо́к.\fЦей дру́гий рядо́к зали́шається незмі́нним.'
WORD = 'пе́рший'
CASES = ('baseline', 'cancel_assignment', 'assign_and_save', 'reopen_assignment',
         'render_changed_span', 'repeat_reuses_cache', 'cancel_removal',
         'remove_save_reopen', 'original_cache_reused')
LABELS = {
    'en': {'assign': 'Voice for selected text...', 'choose': 'Voice for selected text',
           'language': 'Language for selected text',
           'manage': 'Manage selected-text voices...', 'remove': 'Manage selected-text voices',
           'saved': 'Saved library projects', 'projects': 'Library audio projects',
           'status': 'Audio Studio status and render progress',
           'assigned': 'Selected-text voice and language assigned. Save the project to retain them.'},
    'uk': {'assign': 'Голос для виділеного тексту...', 'choose': 'Голос для виділеного тексту',
           'language': 'Мова виділеного тексту',
           'manage': 'Керувати голосами виділеного тексту...',
           'remove': 'Керування голосами виділеного тексту',
           'saved': 'Збережені проєкти бібліотеки', 'projects': 'Аудіопроєкти бібліотеки',
           'status': 'Стан аудіостудії та перебіг рендерингу',
           'assigned': 'Голос і мову виділеного тексту призначено. Збережіть проєкт, щоб зберегти призначення.'},
}


def require(value, message):
    if not value:
        raise AssertionError(message)


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def run_native(args, report, persist):
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
    from carr_library.ui.studio_render_summary import render_completion_text
    from qualify_piper_studio import ObservedRegistry
    from windows_audio_studio_entry_locale_smoke import load_helper

    require(wx.Platform == '__WXMSW__', 'Actual Windows native controls are required.')
    expected = LABELS[args.language]
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    library = root / 'library'
    library.mkdir()
    original = root / 'authored-original.txt'
    original.write_text(TEXT, encoding='utf-8', newline='\n')
    original_sha = digest(original)
    manifest = LocalModelManifest.load(args.manifest, engine='piper')
    inventory = manifest.verify(require_complete=True)
    profile = EngineProfileStore(library).register(args.manifest, name='Reviewed public Ukrainian Piper')
    registry = configured_voice_registry(library, ffmpeg=args.ffmpeg)
    voices = sorted((v for v in registry.voices(refresh=True) if v.engine == 'local-' + profile.id), key=lambda v: v.id)
    require(len(voices) == 3 and all(v.languages == ('uk-UA',) for v in voices), 'Three real registered Piper speakers required.')
    controller = StudioController(private_root=library, registry=registry, ffmpeg=args.ffmpeg)
    controller.new(TEXT, title='Незмінне джерело та окремий голос', source_id='authored:span-native:v1')
    controller.configure(voice=voices[0].id, language='uk-UA')
    report.update(runtime_manifest_sha256=digest(args.manifest), runtime_inventory=inventory,
                  ffmpeg_sha256=digest(args.ffmpeg), original_sha256=original_sha,
                  selected_text=WORD, voices=[v.id for v in voices], wx=wx.version(), voice_language='uk-UA',
                  fixture_selection='PROGRAMMATIC_NATIVE_CONTROL_SETUP', activation='OWNED_WIN32_INJECTED_KEYS',
                  call_observer='Existing transparent ObservedRegistry delegates real resource admission and synthesis')
    errors, timers = [], []
    state = {'done': False, 'case': 'initialization'}
    deadline = monotonic() + args.timeout
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            report['error'] = errors[-1]
            persist()
            state['done'] = True
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return False

    app = ProbeApp(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    frame = wx.Frame(None, title='Selected-text voice qualification')
    frame.ui_language = args.language
    frame.Show()
    app.SetTopWindow(frame)
    studio = AudioStudioDialog(frame, controller)
    dialog = studio.dialog
    observer = load_helper(ROOT / 'tests/ui/probe_literature_matrix_providers.py', 'selected_span_observer')
    observed = None

    def check(message, value):
        require(value, message)
        report['checks'].append({'case': state['case'], 'check': message})
        persist()

    def wait(predicate, message, seconds=30):
        until = min(deadline, monotonic() + seconds)
        while monotonic() < until:
            require(not errors, '\n'.join(errors))
            value = predicate()
            if value:
                return value
            yield
        raise TimeoutError(message)

    def owned(window):
        hwnd, pid = user.GetForegroundWindow(), wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return bool(hwnd and pid.value == os.getpid() and hwnd == int(window.GetHandle()))

    def key(window, code, modifiers=wx.MOD_NONE):
        require(owned(window), 'Native key requires the exact owned foreground window.')
        require(simulator.Char(code, modifiers), 'Windows refused the injected key.')
        report['keyboard_events'].append({'case': state['case'], 'hwnd': int(window.GetHandle()), 'key': code, 'modifiers': modifiers})

    def focus(window, control):
        window.Raise()
        control.SetFocus()
        yield from wait(lambda: owned(window) and control.HasFocus(), 'Native focus did not settle.')

    def descendants(window):
        for child in window.GetChildren():
            yield child
            yield from descendants(child)

    def button(name):
        matches = [w for w in descendants(dialog) if isinstance(w, wx.Button) and w.GetName() == name]
        require(len(matches) == 1, 'Expected one native button: ' + name)
        return matches[0]

    def press(control):
        require(control.IsEnabled() and control.IsShownOnScreen(), 'Native action is not available.')
        yield from focus(dialog, control)
        key(dialog, wx.WXK_SPACE)
        yield

    def modal(title):
        return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.SingleChoiceDialog)
                     and not w.IsBeingDeleted() and w.IsShown() and w.IsModal() and w.GetTitle() == title), None)

    def choose(title, index=0, cancel=False, following=None):
        window = yield from wait(lambda: modal(title), 'Expected real native choice: ' + title)
        choices = [c for c in descendants(window) if isinstance(c, wx.ListBox)]
        require(len(choices) == 1, 'Expected the real single-choice list.')
        choice = choices[0]
        yield from focus(window, choice)
        key(window, wx.WXK_HOME)
        for _ in range(index):
            key(window, wx.WXK_DOWN)
            yield
        yield from wait(lambda: choice.GetSelection() == index, 'Native selection mismatch.')
        key(window, wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
        def reached_successor():
            target = modal(following) if following else dialog
            return modal(title) is None and target is not None and owned(target)
        yield from wait(reached_successor, 'Native choice did not reach its expected ordinary successor.')

    def save():
        yield from focus(dialog, studio.script)
        key(dialog, ord('S'), wx.MOD_CONTROL)
        yield from wait(lambda: controller.project_path is not None and not studio.editing_dirty
                        and not controller.dirty, 'Native Ctrl+S did not save the ordinary project.')
        return json.loads(controller.project_path.read_text(encoding='utf-8'))

    def render():
        yield from focus(dialog, studio.script)
        key(dialog, wx.WXK_RETURN, wx.MOD_CONTROL)
        yield from wait(lambda: studio.notebook.GetSelection() == 2, 'Native preview did not open Production.')
        old = getattr(studio, '_job_token', None)
        yield from press(studio.render_button)
        yield from wait(lambda: getattr(studio, '_job_token', None) is not old, 'Native render was not submitted.')
        yield from wait(lambda: not studio.busy, 'Actual Piper rendering did not settle.', 150)
        result = controller.result
        require(isinstance(result, dict) and result.get('status') == 'complete', 'Actual production failed: ' + studio.status.GetValue())
        require(studio.status.GetValue() == render_completion_text(result, language=args.language),
                'The current native render did not report successful completion: ' + studio.status.GetValue())
        info = wav_info(Path(result['output']).parent / 'master.wav')
        check('actual production retains a nonempty PCM master', info.frames > 0)
        report['renders'].append({'case': state['case'], 'run_key': result['run_key'], 'output_sha256': digest(result['output']),
                                  'frames': info.frames, 'sample_rate': info.rate, 'synthesis_calls': len(observed.calls)})
        studio.notebook.SetSelection(0)
        yield
        return result

    def reopen():
        yield from press(button(expected['saved']))
        yield from choose(expected['projects'])
        check('native reopen preserves immutable original and default voice', controller.draft.source_text == TEXT and controller.voice == voices[0].id)

    def finish():
        check('authored source bytes stay unchanged', digest(original) == original_sha)
        report['cases'].append(state['case'])
        persist()

    def scenario():
        nonlocal observed
        wx.CallAfter(studio.show)
        yield from wait(lambda: dialog.IsShown() and not studio.busy and owned(dialog)
                        and any(r['id'] == voices[0].id for r in studio.voice_rows), 'Real local voice discovery did not settle.', 60)
        observed = ObservedRegistry(controller.registry)
        controller.registry = observed
        state['case'] = 'baseline'
        payload = yield from save()
        check('ordinary managed project starts without span metadata', payload['version'] == 2)
        baseline = yield from render()
        base_calls = list(observed.calls)
        check('both original segments use actual default Piper speaker', len(base_calls) == 2 and all(c['voice'] == voices[0].id for c in base_calls))
        finish()
        start, end = TEXT.index(WORD), TEXT.index(WORD) + len(WORD)
        voice_index = next(i for i, row in enumerate(studio.voice_rows) if row['id'] == voices[1].id)
        state['case'] = 'cancel_assignment'
        studio.script.SetSelection(start, end)
        before = controller.to_dict()
        yield from press(button(expected['assign']))
        yield from choose(expected['choose'], voice_index, cancel=True)
        check('native Cancel preserves the full project', controller.to_dict() == before)
        studio.script.SetSelection(start, end)
        yield from press(button(expected['assign']))
        yield from choose(expected['choose'], voice_index, following=expected['language'])
        yield from choose(expected['language'], cancel=True)
        check('cancelling the separate language choice preserves the full project', controller.to_dict() == before)
        finish()
        state['case'] = 'assign_and_save'
        studio.script.SetSelection(start, end)
        yield from press(button(expected['assign']))
        yield from choose(expected['choose'], voice_index, following=expected['language'])
        yield from choose(expected['language'], index=1)
        record = controller.span_voices
        check('native approval assigns exactly the selected source span and local speaker', record is not None
              and len(record.selections) == 1 and (record.selections[0].start, record.selections[0].end, record.selections[0].voice)
              == (start, end, voices[1].id) and controller.draft.source_text == TEXT and controller.script == TEXT)
        check('the selected word retains its explicitly approved voice language', record.selections[0].language == 'uk-UA')
        check('native localized confirmation is complete', studio.status.GetValue() == expected['assigned'])
        targets = [{'control': expected['status'], 'hwnd': int(studio.status.GetHandle()), 'expected_name': expected['status'],
                    'expected_value': expected['assigned'], 'expected_focus': True, 'expected_enabled': True,
                    'expected_readonly': True, 'expected_uia_role': 50004, 'expected_msaa_role': 42, 'value_pattern': 'multiline'}]
        rows = observer.observe(app, targets, 15)
        require(len(rows) == 1, 'Expected independent status observation.')
        report['provider_rows'].extend(rows)
        for layer in ('uia', 'msaa'):
            row, value = rows[0][layer], rows[0][layer]['value_observation']
            check(layer + ' exposes complete localized confirmation', row['result'] == 'OBSERVED' and row['name'] == expected['status']
                  and value['result'] == 'OBSERVED' and value['complete'] is True and value['value'].replace('\r\n', '\n') == expected['assigned'])
            check(layer + ' exposes the actual text-control role', row['role'] == (50004 if layer == 'uia' else 42))
        check('independent providers expose enabled focused readonly confirmation',
              rows[0]['uia']['enabled'] is True and rows[0]['uia']['has_focus'] is True
              and not bool(rows[0]['msaa']['state'] & 1)
              and bool(rows[0]['msaa']['state'] & 4)
              and bool(rows[0]['msaa']['state'] & 0x40))
        payload = yield from save()
        check('native save persists independently bound v5 metadata', payload['version'] == 5 and payload['span_voices'] == record.to_dict())
        finish()
        state['case'] = 'reopen_assignment'
        yield from reopen()
        check('native reopened selected-span record is exact', controller.span_voices == record)
        finish()
        state['case'] = 'render_changed_span'
        changed = yield from render()
        calls = observed.calls[len(base_calls):]
        word_sha = sha256(WORD.encode('utf-8')).hexdigest()
        unchanged_sha = sha256(TEXT.split('\f')[1].encode('utf-8')).hexdigest()
        check('only the affected first segment is resynthesized', len(calls) == 3 and not any(c['text_sha256'] == unchanged_sha for c in calls))
        check('selected word actually uses the alternative Piper speaker', sum(c['voice'] == voices[1].id and c['text_sha256'] == word_sha for c in calls) == 1)
        check('selected performance has a distinct durable render identity', changed['run_key'] != baseline['run_key'])
        finish()
        state['case'] = 'repeat_reuses_cache'
        count = len(observed.calls)
        repeated = yield from render()
        check('native repetition reuses all completed actual speech', len(observed.calls) == count and repeated['run_key'] == changed['run_key'])
        finish()
        state['case'] = 'cancel_removal'
        yield from press(button(expected['manage']))
        yield from choose(expected['remove'], cancel=True)
        check('native Cancel retains the chosen span voice', controller.span_voices == record)
        finish()
        state['case'] = 'remove_save_reopen'
        yield from press(button(expected['manage']))
        yield from choose(expected['remove'])
        payload = yield from save()
        check('native removal saves the original narration schema', controller.span_voices is None and payload['version'] == 2 and 'span_voices' not in payload)
        yield from reopen()
        check('native reopen retains removal and full source', controller.span_voices is None and controller.script == TEXT)
        finish()
        state['case'] = 'original_cache_reused'
        restored = yield from render()
        check('return to original reuses its exact actual speech', restored['run_key'] == baseline['run_key'] and len(observed.calls) == count)
        yield from save()
        finish()
        check('all ordered native cases completed', tuple(report['cases']) == CASES)
        check('admitted model inventory unchanged', manifest.verify(require_complete=True) == inventory)
        yield from focus(dialog, studio.script)
        key(dialog, wx.WXK_ESCAPE)
        yield from wait(lambda: studio.closed, 'Ordinary native close did not complete.')

    procedure = scenario()

    def drive():
        if state['done']:
            return
        try:
            require(monotonic() < deadline, 'Native selected-span qualification exceeded its deadline.')
            next(procedure)
        except StopIteration:
            state['done'] = True
            return
        except BaseException:
            errors.append(traceback.format_exc())
            report['error'] = errors[-1]
            persist()
            state['done'] = True
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return
        timers.append(wx.CallLater(30, drive))

    try:
        wx.CallAfter(drive)
        while not state['done']:
            app.Yield()
            wx.MilliSleep(15)
        require(not errors, '\n'.join(errors))
        require(tuple(report['cases']) == CASES, 'Not every native case completed.')
    finally:
        state['done'] = True
        procedure.close()
        for timer in timers:
            timer.Stop()
        studio.cancelled.set()
        for window in wx.GetTopLevelWindows():
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
        studio.executor.shutdown(wait=True, cancel_futures=True)
        if observed is not None:
            report['actual_synthesis_calls'] = observed.calls
        frame.Destroy()
        app.Yield()
        del activation


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--ffmpeg', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--timeout', type=int, default=360)
    args = parser.parse_args(argv)
    report = {'status': 'FAIL', 'source_commit': args.source_commit, 'language': args.language,
              'cases': [], 'checks': [], 'keyboard_events': [], 'provider_rows': [], 'renders': [],
              'physical_keyboard': 'NOT_RUN', 'human_listening': 'NOT_RUN', 'nvda_speech': 'NOT_RUN',
              'voice_cloning_quality': 'NOT_RUN', 'application_installation': 'NOT_RUN', 'whole_plan_acceptance': 'NOT_CLAIMED'}
    settled = Event()

    def persist():
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def watchdog():
        if not settled.wait(args.timeout + 30):
            report['error'] = 'Owned native qualification exceeded its watchdog.'
            persist()
            os._exit(124)

    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode, 'Run on Windows with -I -B.')
        require(0 < args.timeout <= 600, 'Native timeout is outside its bounded range.')
        require(not list(importlib.metadata.distributions(name='universal-research-library')), 'Source proof requires uninstalled application.')
        Thread(target=watchdog, daemon=True).start()
        sys.path.insert(0, str(ROOT / 'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(ROOT / 'src', args.source_commit)
        script = Path(__file__).resolve(strict=True)
        require(_blob(script.read_bytes()) == context['inventory'].get(script.relative_to(context['repository']).as_posix()), 'Probe differs from committed bytes.')
        sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
        run_native(args, report, persist)
        repeated = source_checkout(context['source'], args.source_commit)
        require(repeated['tree'] == context['tree'], 'Admitted source tree changed.')
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context, [n for n in sys.modules if n == 'carr_library' or n.startswith('carr_library.')])
        report['probe_sha256'] = digest(script)
        report['helper_sha256'] = {name: digest(ROOT / name) for name in (
            'scripts/windows_incremental_backup_smoke.py', 'scripts/qualify_piper_studio.py',
            'scripts/windows_audio_studio_entry_locale_smoke.py',
            'tests/ui/probe_literature_matrix_providers.py', 'tests/ui/probe_catalog_quality_providers.py')}
        report['status'] = 'PASS'
    except Exception:
        report.setdefault('error', traceback.format_exc())
    finally:
        settled.set()
        persist()
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
