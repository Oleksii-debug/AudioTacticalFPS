"""Actual Windows component setup and existing offline reading adapters.

The only input text is the authored public fixture below. This does not claim
full-language linguistic accuracy, physical speech, NVDA or standard-EXE setup.
"""
import argparse
from dataclasses import asdict
import hashlib
import importlib.util
import inspect
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import threading
import time

SCHEMA = 'res02-windows-language-components/1'
KINDS = ('uk-stress', 'uk-dictionary', 'en-dictionary')
BASELINE_WORKER_BLOB = 'c41154915ad3a0871eaa66ecb514ccaa86fe4dae'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n',
                    encoding='utf-8')


def origins(source):
    import carr_library
    import bootstrap
    source = source.resolve(strict=True)
    path = source / 'scripts/ci_check.py'
    spec = importlib.util.spec_from_file_location('_language_identity_policy', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    namespace = {}
    exec(module.INSTALLED_IDENTITY, namespace)
    roots = {name: Path(package.__file__).resolve().parent
             for name, package in (('carr_library', carr_library), ('bootstrap', bootstrap))}
    count = namespace['verify_packaged_python'](source, roots)
    require(all(root.is_relative_to(Path(sys.prefix).resolve()) for root in roots.values()),
            'The language qualification must use the separately installed application wheel.')
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Run the installed interpreter with -I -B -X utf8.')
    from carr_library.reader import language_setup, ukrainian_stress, spellcheck, spell_worker, speech_normalization
    from carr_library import preferences
    from carr_library.ui import speech_preparation, spellcheck_dialog
    consumers = (language_setup, ukrainian_stress, spellcheck, spell_worker,
                 speech_normalization, preferences, speech_preparation, spellcheck_dialog)
    return {'installed_python_files': count, 'python': sys.executable,
            'source_commit': subprocess.check_output(
                ['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True, timeout=5,
                env=dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='')).strip(),
            'modules': {module.__name__: {'path': inspect.getfile(module),
                                         'sha256': sha(inspect.getfile(module))} for module in consumers}}


def measured(operation):
    import psutil
    settled = threading.Event()
    peak = [0]
    owner = psutil.Process()
    def sample():
        while not settled.is_set():
            try:
                try:
                    processes = [owner] + owner.children(recursive=True)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    processes = [owner]
                total = 0
                for process in processes:
                    try:
                        total += process.memory_info().rss
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                peak[0] = max(peak[0], total)
            finally:
                settled.wait(.02)
    thread = threading.Thread(target=sample, daemon=True)
    started = time.monotonic()
    thread.start()
    try:
        result = operation()
        return result, {'seconds': time.monotonic() - started,
                        'observed_process_tree_peak_rss_bytes': peak[0],
                        'rss_sample_interval_seconds': .02}
    finally:
        settled.set()
        thread.join(timeout=2)
        require(not thread.is_alive(), 'The resource observer must settle.')


def native_controls(library, components, observation):
    import wx
    from carr_library.reader.narration import NarrationStore, new_project
    from carr_library.ui.narration_editor import NarrationController
    from carr_library.ui import speech_preparation as speech, spellcheck_dialog as spelling
    app = wx.App(False)
    require(wx.Platform == '__WXMSW__', 'Require actual native Windows wx controls.')
    observation.update(status='RUNNING', locales={}, checks=0,
                       engine_execution_in_geometry_probe='NOT_RUN', nvda='NOT_RUN')
    for language in ('en', 'uk'):
        frame = wx.Frame(None, title='Language setup native controls')
        frame.ui_language = language
        frame.Show()
        controller = NarrationController(NarrationStore(library),
            new_project('Україна книга. hello world.', title='Authored native component fixture'))
        views, dispatches = [], []
        current = {'status': 'RUNNING', 'checks': [], 'geometry': {}}
        observation['locales'][language] = current
        def no_dispatch(*args, **kwargs):
            dispatches.append('unexpected automatic submission')
            return False
        def make(kind):
            cancelled = threading.Event()
            if kind == 'speech':
                return speech.create_speech_preparation(frame,
                    capture=lambda: speech.capture_speech(controller, (0, 0)),
                    apply=lambda _: (_ for _ in ()).throw(AssertionError('No reading edit in geometry probe')),
                    undo=lambda _: (_ for _ in ()).throw(AssertionError('No undo in geometry probe')),
                    guard=controller.guard, run=no_dispatch, cancel=cancelled,
                    library_root=library, wx_module=wx)
            return spelling.create_spellcheck_dialog(frame, library_root=library,
                capture=lambda: spelling.capture_spelling(controller, (0, 0)),
                apply=lambda _: (_ for _ in ()).throw(AssertionError('No reading edit in geometry probe')),
                undo=lambda _: (_ for _ in ()).throw(AssertionError('No undo in geometry probe')),
                guard=controller.guard, run=no_dispatch, cancel=cancelled, wx_module=wx)
        def selection_matches(view, kind):
            if kind == 'speech':
                return view.stress_root == components / 'uk-stress' and view.stress_managed is True
            return Path(view.dictionary.GetValue()) == components / 'en-dictionary/en_US.aff'
        try:
            for kind, targets in (
                    ('speech', (('stress_setup', 'Install Ukrainian stress...', 'Встановити українські наголоси…'),
                                ('stress_choose', 'Choose another local KX-47 folder...', 'Вибрати іншу локальну теку KX-47…'))),
                    ('spelling', (('dictionary_setup', 'Install dictionary...', 'Встановити словник…'),))):
                view = make(kind)
                views.append(view)
                require(selection_matches(view, kind), 'A completed component choice must load passively.')
                view.on_close()
                view.Destroy()
                wx.YieldIfNeeded()
                view = make(kind)
                views.append(view)
                require(selection_matches(view, kind) and not dispatches,
                        'Actual dialog close/reopen must retain the completed choice without a worker submission.')
                current['checks'].append(kind + ': passive close/reopen persistence')
                view.Show()
                view.Raise()
                view.Layout()
                wx.YieldIfNeeded()
                top = view.ClientToScreen((0, 0))
                size = view.GetClientSize()
                client = wx.Rect(top.x, top.y, size.width, size.height)
                rows = {}
                for name, control in view.buttons.items():
                    rect = control.GetScreenRect()
                    rows[name] = {'x': rect.x - top.x, 'y': rect.y - top.y,
                                  'width': rect.width, 'height': rect.height,
                                  'inside_client': client.Contains(rect)}
                current['geometry'][kind] = {'client_width': size.width, 'client_height': size.height,
                                              'buttons': rows}
                # Keep real measurements in the partial report even on failure.
                require(all(row['inside_client'] for row in rows.values()),
                        'Every existing footer and new setup button must fit the actual ' + language + ' client area.')
                current['checks'].append(kind + ': all footer controls fit')
                for key, english, ukrainian in targets:
                    button = view.buttons[key]
                    expected = english if language == 'en' else ukrainian
                    require(button.GetName() == button.GetLabelText() == expected,
                            'The native setup/selection button must expose its exact localized label.')
                    current['checks'].append(key + ': localized name')
                    initial = view.mode if kind == 'speech' else view.dictionary
                    initial.SetFocus()
                    wx.YieldIfNeeded()
                    reached = False
                    for _ in range(64):
                        focus = wx.Window.FindFocus()
                        if focus is button:
                            reached = True
                            break
                        require(focus is not None, 'The native reading dialog lost keyboard focus.')
                        focus.Navigate(wx.NavigationKeyEvent.IsForward)
                        wx.YieldIfNeeded()
                    require(reached, 'The button must be reachable by native forward keyboard navigation.')
                    current['checks'].append(key + ': native keyboard focus')
                view.Hide()
            require(len(current['checks']) == 10 and not dispatches,
                    'Require complete native controls and inert close/reopen for both dialogs.')
            current['status'] = 'PASS'
            observation['checks'] += len(current['checks'])
        except BaseException:
            current['status'] = observation['status'] = 'FAIL'
            raise
        finally:
            for view in views:
                if view:
                    view.Destroy()
            frame.Destroy()
            wx.YieldIfNeeded()
    require(observation['checks'] == 20, 'Require both English and Ukrainian native checks.')
    observation['status'] = 'PASS'

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=('acquire', 'offline'), required=True)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--baseline-worker', type=Path)
    parser.add_argument('--egress-proof', type=Path)
    args = parser.parse_args()
    require(sys.platform == 'win32' and sys.version_info[:2] == (3, 11), 'Use Windows x64 CPython 3.11.')
    report = {'schema': SCHEMA, 'phase': args.phase, 'status': 'RUNNING', 'checks': [],
              'standard_installed_product': 'NOT_RUN', 'nvda': 'NOT_RUN',
              'physical_audio': 'NOT_RUN', 'linguistic_quality': 'BOUNDED_AUTHORED_FIXTURE_ONLY'}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    settled = threading.Event()
    def watchdog():
        if not settled.wait(360):
            print('FAIL: the bounded language qualification did not settle', flush=True)
            os._exit(124)
    threading.Thread(target=watchdog, daemon=True).start()
    def phase(name, **details):
        report['checks'].append({'name': name, 'status': 'PASS', **details})
        write(args.report, report)
        print(json.dumps(report['checks'][-1], ensure_ascii=False, sort_keys=True), flush=True)
    try:
        report.update(origins(args.source_root))
        require(report['source_commit'] == os.environ.get('GITHUB_SHA'),
                'Bind the installed consumers to the actual workflow commit.')
        from carr_library.native_runtime import activate_bundled_runtime
        native_handle = activate_bundled_runtime()
        from carr_library.application import LibraryApp
        from carr_library.reader import language_setup as setup, spell_worker, spellcheck, ukrainian_stress
        root = args.work.absolute()
        from carr_library import preferences
        preference_path = root / 'machine-preferences' / 'settings.json'
        # Only the storage location is scoped to this owned qualification.
        # The actual writer, reader, settings schema and UI remain unchanged.
        preferences.preference_file = lambda: preference_path
        report['preferences_scope'] = 'owned machine-local file; production writer/readers unchanged'
        report['preferences_path'] = str(preference_path)
        if args.phase == 'acquire':
            require(not root.exists(), 'Acquire into one fresh qualification directory.')
            root.mkdir(parents=True)
            library = LibraryApp(root / 'library')
            for kind in KINDS:
                selected = setup.plan(kind)
                destination = setup.install(library.root, root / kind, selected, approved=True,
                    progress=lambda name, count, total: print(name, count, '/', total, flush=True))
                proof = setup.verify_component(destination, kind)
                phase(kind, inventory=proof, approved_plan=selected)
            require(preferences.selected_ukrainian_stress_root() == root / 'uk-stress'
                    and preferences.selected_spelling_dictionary() == root / 'en-dictionary/en_US.aff',
                    'Completed setup must persist both choices outside the library.')
            report['saved_preferences_sha256'] = sha(preference_path)
            report['status'] = 'PREPARED_NOT_QUALIFIED'
        else:
            require(root.is_dir() and args.egress_proof is not None and args.baseline_worker is not None,
                    'Require existing acquired components, original worker and actual egress proof.')
            library = LibraryApp(root / 'library')
            egress = json.loads(args.egress_proof.read_text(encoding='utf-8'))
            programs = {str(Path(sys.executable).resolve()).casefold(),
                        str(Path(sys._base_executable).resolve()).casefold(),
                        str((root / 'uk-stress/.venv-host/Scripts/python.exe').resolve()).casefold()}
            require(egress['status'] == 'ENFORCED' and len(egress['rules']) == len(programs)
                    and {row['program'].casefold() for row in egress['rules']} == programs
                    and len(egress['negative_probes']) == len(programs)
                    and {row['program'].casefold() for row in egress['negative_probes']} == programs
                    and all(row['exit_code'] == 0 and row['status'] == 'DENIED'
                            for row in egress['negative_probes']),
                    'Require actual outbound rules and failed-connect probes for every executed interpreter.')
            report['egress'] = egress
            preference_hash = sha(preference_path)
            require(preferences.selected_ukrainian_stress_root() == root / 'uk-stress'
                    and preferences.selected_spelling_dictionary() == root / 'en-dictionary/en_US.aff',
                    'A separate installed process must recover the completed choices without reinstallation.')
            for kind in KINDS:
                phase('complete inventory before ' + kind, inventory=setup.verify_component(root / kind, kind))
            original = args.baseline_worker.read_bytes()
            require(hashlib.sha1(b'blob ' + str(len(original)).encode() + b'\0' + original).hexdigest()
                    == BASELINE_WORKER_BLOB, 'The historical entry-limit fixture must remain exact.')
            baseline = runpy.run_path(str(args.baseline_worker))
            pair = root / 'entry-limit-pair'
            pair.mkdir()
            for suffix in ('aff', 'dic'):
                shutil.copyfile(root / 'uk-dictionary' / ('uk_UA.' + suffix), pair / ('dictionary.' + suffix))
            request = {suffix + '_sha256': sha(pair / ('dictionary.' + suffix)) for suffix in ('aff', 'dic')}
            try:
                baseline['_pair'](pair, request)
            except ValueError as error:
                require('entry or line budget' in str(error), 'Require the actual historical full-dictionary failure.')
                baseline_error = str(error)
            else:
                raise AssertionError('The historical worker unexpectedly admitted this full dictionary.')
            spell_worker._pair(pair, request)
            phase('same complete Ukrainian dictionary admission', baseline='FAIL',
                  baseline_error=baseline_error, candidate='PASS', declared_entries=350658,
                  actual_lines=len((pair / 'dictionary.dic').read_bytes().splitlines()), **request)
            from carr_library.reader.narration import NarrationStore, new_project
            from carr_library.reader.speech_normalization import prepare_ukrainian_stress
            from carr_library.ui import speech_preparation as speech, spellcheck_dialog as spelling
            from carr_library.ui.narration_editor import NarrationController
            text = 'Україна книга; замок; кни́га.'
            expected = 'Украї́на кни́га; замок; кни́га.'
            source_file = root / 'Authored original Україна.txt'
            source_file.write_text(text, encoding='utf-8')
            original_hash = sha(source_file)
            controller = NarrationController(NarrationStore(library.root),
                new_project(text, title='Actual lexical stress', original_path=str(source_file)))
            captured = speech.capture_speech(controller, (0, 0))
            preview, metrics = measured(lambda: prepare_ukrainian_stress(
                text, root / 'uk-stress', require_managed=True))
            require(preview.text == expected and controller.pending_text == text,
                    'The actual existing dictionary must stress known words and preserve ambiguous/explicit stress.')
            proposal = speech.SpeechProposal(captured, (0, len(text)), preview)
            speech.apply_speech(controller, proposal, captured)
            require(controller.pending_text == expected and sha(source_file) == original_hash,
                    'Apply must change only the reading copy.')
            speech.undo_speech(controller, speech.capture_speech(controller, (0, 0)),
                               speech.capture_speech(controller, (0, 0)))
            require(controller.pending_text == text and sha(source_file) == original_hash,
                    'Undo must restore the exact reading copy and preserve the original.')
            phase('actual CPython314 marisa lexical stress and reversible reading edit',
                  source_text=text, result_text=expected, original_sha256=original_hash, **metrics)
            for kind, text, typo, correction in (
                    ('uk-dictionary', 'Україна книга книгга', 'книгга', 'книга'),
                    ('en-dictionary', 'hello world wurld', 'wurld', 'world')):
                aff = root / kind / ('uk_UA.aff' if kind == 'uk-dictionary' else 'en_US.aff')
                review, metrics = measured(lambda: spellcheck.review_spelling(text, aff, library_root=library.root))
                require(review.complete and review.checked_tokens == review.total_tokens == 3,
                        'Require the entire authored passage within the unchanged default spelling budget.')
                index = next((index for index, issue in enumerate(review.issues) if issue.word == typo), None)
                require(index is not None and correction in review.issues[index].suggestions,
                        'Require the actual fixed dictionary to propose the authored single-word correction.')
                controller = NarrationController(NarrationStore(library.root), new_project(text, title=kind))
                captured = spelling.capture_spelling(controller, (0, 0))
                proposal = spelling.preview_spelling(captured, review, (0, len(text)), index, correction)
                spelling.apply_spelling_preview(controller, proposal, captured)
                require(controller.pending_text == text[:-len(typo)] + correction,
                        'Apply must use the exact reviewed spelling suggestion.')
                applied = spelling.capture_spelling(controller, (0, 0))
                spelling.undo_spelling_preview(controller, applied, applied)
                require(controller.pending_text == text and controller.project.original_text == text,
                        'Undo must preserve the original reading text.')
                phase('actual complete ' + kind + ' review and reversible correction',
                      checked_tokens=review.checked_tokens, issues=[asdict(row) for row in review.issues],
                      default_budget=asdict(spellcheck.SpellBudget()), **metrics)
            cancelled = threading.Event()
            cancelled.set()
            absent = root / 'cancelled-component'
            try:
                setup.install(library.root, absent, setup.plan('en-dictionary'),
                              approved=True, cancelled=cancelled.is_set)
            except InterruptedError:
                require(not absent.exists(), 'Cancelled setup must not publish a component.')
            else:
                raise AssertionError('A pre-cancelled setup unexpectedly proceeded.')
            require(sha(preference_path) == preference_hash,
                    'Cancellation must preserve both previously saved choices.')
            phase('cancelled setup creates no component or changed preference')
            report['native_controls'] = {}
            native_controls(library.root, root, report['native_controls'])
            phase('native English and Ukrainian buttons, keyboard access and complete footer fit',
                  native_checks=report['native_controls']['checks'])
            for kind in KINDS:
                phase('complete inventory after ' + kind, inventory=setup.verify_component(root / kind, kind))
            require(sha(preference_path) == preference_hash,
                    'Review and native close/reopen must leave passive preferences unchanged.')
            report['saved_preferences_sha256'] = preference_hash
            require(len(report['checks']) == 12, 'Every actual language qualification phase is required.')
            report['status'] = 'PASS'
    except BaseException as error:
        report['status'] = 'FAIL'
        report['error'] = {'type': type(error).__name__, 'message': str(error)[:2000]}
        raise
    finally:
        report['seconds'] = time.monotonic() - started
        write(args.report, report)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)
        settled.set()


if __name__ == '__main__':
    main()
