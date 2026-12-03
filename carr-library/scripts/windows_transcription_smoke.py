"""Actual Windows transcription controls; no inference qualification.

The native UI is driven with a synthetic in-memory service so this probe never
loads the supplied private worker, private recordings, or model assets. Real
receipt bytes and supervised child processes have separate contract tests.
"""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
import traceback


_NATIVE_NAME_CLIENT = """\
import json
import runpy
import sys
from types import ModuleType
import comtypes
# The wheel may omit comtypes.gen. Create only its child-local generated-code
# namespace, before client import can try creating it in the sealed install.
generated = ModuleType('comtypes.gen')
generated.__path__ = [sys.argv[2]]
sys.modules['comtypes.gen'] = generated
comtypes.gen = generated
import comtypes.client
comtypes.client.gen_dir = None
runpy.run_path(sys.argv[1])['client'](json.loads(sys.argv[3]))
"""


def _read_native_provider_names(app, targets, *, timeout=10):
    """Run the unchanged UIA/MSAA client while its target's wx loop can reply."""
    client = Path(__file__).resolve().parents[1] / 'tests/ui/probe_catalog_quality_providers.py'
    with TemporaryDirectory(prefix='res07-speaker-providers-') as directory:
        output, error = Path(directory) / 'names.json', Path(directory) / 'error.txt'
        with output.open('w', encoding='utf-8') as out, error.open('w', encoding='utf-8') as err:
            # Explicit UTF-8 also works with the embedded Python ._pth isolation,
            # which may ignore PYTHONUTF8 for redirected Ukrainian output.
            process = subprocess.Popen([sys.executable, '-I', '-X', 'utf8', '-B', '-c', _NATIVE_NAME_CLIENT,
                str(client), directory, json.dumps(targets, ensure_ascii=True)], stdout=out, stderr=err)
            try:
                deadline = monotonic() + timeout
                while process.poll() is None and monotonic() < deadline:
                    app.Yield()
                    sleep(.01)
                if process.poll() is None:
                    raise TimeoutError('Speaker native-name observation exceeded its deadline.')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
        if process.returncode:
            raise RuntimeError(f'Native-name client exit {process.returncode}: '
                               + error.read_text(encoding='utf-8'))
        response = json.loads(output.read_text(encoding='utf-8'))
    if type(response.get('client_pid')) is not int or response['client_pid'] == os.getpid():
        raise AssertionError('Native-name observation requires an independent Windows client.')
    return response['rows']


def _observe_speaker_native_names(app, view, language, records):
    """Reuse the owned cross-process UIA/MSAA client; wx names are not evidence."""
    captions = (('Перевірена модель мовців', 'Стан розрізнення мовців')
                if language == 'uk' else ('Reviewed speaker model', 'Speaker detection status'))
    targets = [dict(language=language, control=key, hwnd=int(getattr(view, key).GetHandle()),
                    expected_name=caption)
               for key, caption in zip(('details', 'status'), captions)]
    if not all(target['hwnd'] for target in targets):
        raise AssertionError('Speaker accessibility observation requires actual native HWNDs.')
    rows = _read_native_provider_names(app, targets, timeout=10)
    records.extend(rows)  # Retain actual returned values even if a name is wrong.
    print('OBSERVED: speaker UIA/MSAA names ' + json.dumps(rows, ensure_ascii=True), flush=True)
    if len(rows) != len(targets):
        raise AssertionError('Speaker accessibility observation returned incomplete control rows.')
    for target, row in zip(targets, rows):
        if any(row.get(key) != target[key] for key in ('language', 'control', 'hwnd', 'expected_name')):
            raise AssertionError('Speaker accessibility observation belongs to another control.')
        for provider in ('uia', 'msaa'):
            observed = row.get(provider, {})
            if observed.get('result') != 'OBSERVED' or observed.get('name') != target['expected_name']:
                raise AssertionError(f"{language} {target['control']} {provider} native name: "
                                     + json.dumps(observed, ensure_ascii=False))
    return rows


def run_native(*, source=False, native_names=None):
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    import wx
    from carr_library.ui import transcription_dialog as ui
    from carr_library.ui import transcription_subtitle_editor as editor
    from carr_library.ui import transcription_diarization as speaker_ui
    from carr_library import transcription_diarization as speaker_service
    from carr_library import transcription_subtitles as subtitles
    from carr_library.transcription_receipt import validate_settings

    checks, errors, timers = [], [], []
    if native_names is None:
        native_names = []
    settled = Event()
    def watchdog():
        if not settled.wait(75):
            print('FAIL: native transcription controls exceeded the watchdog', flush=True)
            os._exit(124)
    Thread(target=watchdog, daemon=True).start()

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    class App(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return False

    app = App(False)
    event_loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(event_loop)
    check('actual Windows wx controls', wx.Platform == '__WXMSW__')
    if source:
        expected = Path(__file__).resolve().parents[1] / 'src/carr_library/ui/transcription_dialog.py'
        check('transcription UI loaded from exact source checkout',
              Path(ui.__file__).resolve() == expected.resolve())
    else:
        check('transcription UI loaded from installed package',
              'site-packages' in [part.casefold() for part in Path(ui.__file__).parts])

    for label, module, relative in (
            ('timed subtitle editor', editor, 'ui/transcription_subtitle_editor.py'),
            ('timed subtitle data and publication', subtitles, 'transcription_subtitles.py'),
            ('speaker detection UI', speaker_ui, 'ui/transcription_diarization.py'),
            ('speaker detection service', speaker_service, 'transcription_diarization.py')):
        if source:
            expected = Path(__file__).resolve().parents[1] / 'src/carr_library' / relative
            check(label + ' loaded from exact source checkout',
                  Path(module.__file__).resolve() == expected.resolve())
        else:
            check(label + ' loaded from installed package',
                  'site-packages' in [part.casefold() for part in Path(module.__file__).parts])

    class FixtureService:
        """Only the presentation of already captured public fixture values."""
        def __init__(self, root):
            self.library_root = root
            self.calls = 0
            self.listing_started = Event()
            self.stopped = Event()
            self.release = Event()
            self.advance_run = Event()
            self.fail_run = Event()
            self.commands = []
            self.value = dict(id='a' * 32, title='Транскрипція — Україна',
                settings=validate_settings({'language': 'uk', 'beam_size': 3}),
                runtime_manifest_sha256='b' * 64,
                inputs=[dict(relative='Україна.wav', bytes=32)])
        def jobs(self, *, cancelled):
            self.calls += 1
            if self.calls > 1:
                self.listing_started.set()
                while not self.release.wait(.01):
                    if cancelled():
                        self.stopped.set()
                        raise InterruptedError('Synthetic UI operation acknowledged stop.')
                if cancelled():
                    self.stopped.set()
                    raise InterruptedError('Synthetic UI operation acknowledged stop.')
            return ({'id': self.value['id'], 'title': self.value['title'], 'inputs': 1},)
        def definition(self, identity, *, verify_inputs, cancelled):
            check('fixture review uses immutable definition without running an engine',
                  identity == self.value['id'] and verify_inputs is False and not cancelled())
            return self.value

        def run(self, identity, manifest, *, cancelled, progress):
            if identity != self.value['id'] or Path(manifest).name != 'synthetic-runtime.json':
                raise AssertionError('The fixture run received a different request.')

            def wait_for(event):
                while not event.wait(.01):
                    if cancelled():
                        raise InterruptedError('Synthetic run acknowledged stop.')
                if cancelled():
                    raise InterruptedError('Synthetic run acknowledged stop.')

            progress(0, 1, 'synthetic running')
            wait_for(self.advance_run)
            progress(1, 1, 'synthetic final verification')
            wait_for(self.fail_run)
            raise ValueError('Synthetic worker failure: verified outputs unavailable.')

        def control(self, identity, command):
            if identity != self.value['id'] or command not in ('pause', 'resume', 'stop'):
                raise AssertionError('Unexpected fixture control.')
            self.commands.append(command)

    with (TemporaryDirectory(prefix='carr-native-transcription-') as directory,
          TemporaryDirectory(prefix='carr-native-subtitles-') as public_directory):
        root = Path(directory)
        frame = wx.Frame(None, title='Synthetic native transcription controls')
        frame.library = type('Library', (), {'root': root})()
        frame.cancel_event = Event()
        frame.working = frame._closing = False
        service = FixtureService(root)
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='transcription-ui-fixture')
        futures = []

        def run_job(title, operation, done=None, failed=None, **options):
            if frame.working:
                return False
            frame.working = True
            frame.cancel_event.clear()
            future = executor.submit(operation)
            futures.append(future)
            def finished(future):
                def apply():
                    frame.working = False
                    try:
                        result = future.result()
                    except Exception as exc:
                        if failed is not None:
                            failed(exc)
                    else:
                        if done is not None:
                            done(result)
                wx.CallAfter(apply)
            future.add_done_callback(finished)
        frame.run_job = run_job
        app.SetTopWindow(frame)
        frame.Show()
        state = {'phase': 0, 'active': True, 'view': None, 'complete': False}
        subtitle_state = {'view': None, 'active': False, 'complete': False}
        deadline = monotonic() + 20

        def press(view, name):
            button = view.buttons[name]
            check('enabled named native transcription button: ' + name,
                  isinstance(button, wx.Button) and button.IsEnabled() and bool(button.GetName()))
            event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
            event.SetEventObject(button)
            check('native transcription button dispatch: ' + name,
                  button.GetEventHandler().ProcessEvent(event))

        def schedule():
            timers.append(wx.CallLater(25, poll))

        def poll():
            if not state['active']:
                return
            view = state['view']
            try:
                if monotonic() >= deadline:
                    raise TimeoutError('Native transcription flow did not finish within its bound.')
                if state['phase'] == 2:
                    if not view.session.busy:
                        raise AssertionError('The fixture run settled before the progress check.')
                    if view.status.GetValue() != '0/1 files: synthetic running':
                        schedule()
                        return
                    check('native progress status is a named read-only text control',
                          isinstance(view.status, wx.TextCtrl) and not view.status.IsEditable()
                          and view.status.GetName() == 'Transcription operation status and measured progress')
                    check('native progress presents exact measured file counts and phase',
                          view.status.GetValue() == '0/1 files: synthetic running')
                    view._progress(view.session.generation - 1, 99, 100, 'stale event')
                    check('stale progress cannot replace the active native status',
                          view.status.GetValue() == '0/1 files: synthetic running')
                    press(view, 'pause')
                    check('native pause sends one request and enables Resume',
                          service.commands == ['pause'] and not view.buttons['pause'].IsEnabled()
                          and view.buttons['resume'].IsEnabled()
                          and 'Pause requested' in view.status.GetValue())
                    press(view, 'resume')
                    check('native resume sends one request and re-enables Pause',
                          service.commands == ['pause', 'resume'] and view.buttons['pause'].IsEnabled()
                          and not view.buttons['resume'].IsEnabled()
                          and 'Resume requested' in view.status.GetValue())
                    state['phase'] = 3
                    service.advance_run.set()
                    schedule()
                    return
                if state['phase'] == 3:
                    if not view.session.busy:
                        raise AssertionError('The fixture run settled before final verification.')
                    if view.status.GetValue() != '1/1 files: synthetic final verification':
                        schedule()
                        return
                    check('native file count at total does not publish an unverified success',
                          view.session.busy and view.summary is None
                          and view.outputs.GetCount() == 0 and not view.buttons['export'].IsEnabled())
                    state['phase'] = 4
                    service.fail_run.set()
                    schedule()
                    return
                if state['phase'] == 5:
                    if not view.session.busy:
                        raise AssertionError('The fixture listing settled before the close check.')
                    if not service.listing_started.is_set():
                        schedule()
                        return
                    check('the public UI fixture operation entered before closing',
                          service.listing_started.is_set() and view.session.busy)
                    press(view, 'close')
                    check('close requests stop and keeps native controls alive until settlement',
                          view.session.close_requested and not view.session.closed and view.dialog.IsModal())
                    service.release.set()
                    state['complete'] = True
                    return
                if view.session.busy:
                    schedule()
                    return
                if state['phase'] == 0:
                    check('owned native transcription modal',
                          view.dialog.GetParent() is frame and view.dialog.IsModal()
                          and view.dialog.GetName() == 'Local speech transcription workspace')
                    accelerators = [button.GetLabel().split('&', 1)[1][0].casefold()
                                    for button in view.buttons.values() if '&' in button.GetLabel()]
                    check('native transcription action mnemonics are distinct',
                          len(accelerators) == len(set(accelerators)))
                    check('all seventeen native settings have unique accessible names',
                          len(view.fields) == 17 and
                          {field.GetName() for field in view.fields.values()} == set(ui._LABELS.values()))
                    check('native choices, numeric spins and booleans remain typed',
                          all(isinstance(view.fields[name], wx.Choice) for name in ui._CHOICES)
                          and all(isinstance(view.fields[name], wx.SpinCtrl)
                                  for name in ('beam_size', 'parallel_files'))
                          and all(isinstance(view.fields[name], wx.CheckBox)
                                  for name, value in ui.DEFAULT_SETTINGS.items() if type(value) is bool))
                    check('saved synthetic job retains its exact Unicode title',
                          len(view.rows) == 1 and service.value['title'] in view.jobs_list.GetString(0))
                    check('native timed editing requires verified JSON while saved projects can open independently',
                          not view.buttons['subtitles'].IsEnabled()
                          and view.buttons['subtitle_open'].IsEnabled()
                          and view.buttons['subtitles'].GetName() == 'Edit timed subtitles...'
                          and view.buttons['subtitle_open'].GetName() == 'Open saved subtitle project...')
                    view.jobs_list.SetSelection(0)
                    view.controls()
                    state['phase'] = 1
                    press(view, 'load')
                    schedule()
                    return
                if state['phase'] == 1:
                    check('reviewed synthetic job settings are frozen',
                          view.current_job == service.value['id']
                          and all(not field.IsEnabled() for field in view.fields.values())
                          and ui.settings_from_controls(view.fields) == service.value['settings'])
                    check('review preserves Ukrainian title and retained source name',
                          view.title.GetValue() == service.value['title']
                          and 'Україна.wav' in view.source_list.GetString(0))
                    # Inject only the reviewed fixture path; the fake service never opens it.
                    view.manifest_path = str(root / 'synthetic-runtime.json')
                    view.manifest.ChangeValue(view.manifest_path)
                    view.controls()
                    state['phase'] = 2
                    press(view, 'start')
                    schedule()
                    return
                if state['phase'] == 4:
                    check('worker error is exposed in the named native status control',
                          view.status.GetValue() == 'Synthetic worker failure: verified outputs unavailable.'
                          and view.status.GetName() == 'Transcription operation status and measured progress')
                    check('failed worker leaves native outputs empty and permits explicit retry',
                          view.summary is None and view.outputs.GetCount() == 0
                          and not view.buttons['export'].IsEnabled() and view.buttons['start'].IsEnabled())
                    view._progress(view.session.generation, 1, 1, 'late completion')
                    check('late progress cannot erase the settled error',
                          view.status.GetValue() == 'Synthetic worker failure: verified outputs unavailable.')
                    press(view, 'new')
                    check('New job re-enables typed settings without starting a worker',
                          view.current_job is None and all(field.IsEnabled() for field in view.fields.values())
                          and not view.manifest_path)
                    view.fields['task'].SetSelection(1)
                    view.fields['language'].SetSelection(
                        tuple(code for code, _ in ui._CHOICES['language']).index('uk'))
                    view.fields['parallel_files'].SetValue(2)
                    chosen = ui.settings_from_controls(view.fields)
                    check('native request values preserve explicit English translation and Ukrainian source',
                          chosen['task'] == 'translate' and chosen['language'] == 'uk'
                          and chosen['translation_target'] == 'en' and chosen['parallel_files'] == 2)
                    service.listing_started.clear()
                    press(view, 'refresh')
                    check('the public UI fixture operation is active before closing', view.session.busy)
                    # Busy includes queued work. The production session correctly
                    # refuses entry after cancellation, so first observe entry
                    # when testing a running service's acknowledgement of Stop.
                    state['phase'] = 5
                    schedule()
                    return
            except Exception:
                errors.append(traceback.format_exc())
                service.release.set()
                service.advance_run.set()
                service.fail_run.set()
                state['active'] = False
                view.session.cancel.set()
                if view.dialog.IsModal():
                    view.dialog.EndModal(wx.ID_CANCEL)

        def ready(view):
            state['view'] = view
            schedule()

        def subtitle_probe():
            # Public synthetic cues and inert source identities. The saved
            # baseline allows actual Save dispatch without an OS file picker.
            project = dict(schema=subtitles.SCHEMA, id='d' * 32,
                title='Українські субтитри', duration_ms=5000,
                source=dict(job_id='a' * 32, run_id='c' * 32,
                    completion_sha256='1' * 64, output_path='speech.json',
                    output_sha256='2' * 64, input_path='inputs/root-1/recording.wav',
                    input_sha256='3' * 64, original_cues_sha256='4' * 64),
                speaker_annotation=None,
                cues=[dict(id='cue-000001', start_ms=100, end_ms=1500,
                           text='Добрий день.', speakers=[]),
                      dict(id='cue-000002', start_ms=2000, end_ms=3000,
                           text='Hello world.', speakers=[])])
            path = Path(public_directory) / 'Український-проєкт.json'
            saved = subtitles.save_project(project, path, private_root=root)
            loaded = subtitles.load_project(path)
            subtitle_state.update(active=True, phase=0)
            subtitle_deadline = monotonic() + 15

            def again():
                timers.append(wx.CallLater(25, poll_editor))

            def poll_editor():
                if not subtitle_state['active']:
                    return
                view = subtitle_state['view']
                try:
                    if monotonic() >= subtitle_deadline:
                        raise TimeoutError('Native subtitle editing did not settle within its bound.')
                    if view.session.busy:
                        again()
                        return
                    if subtitle_state['phase'] == 0:
                        check('owned native timed subtitle editor modal',
                              view.dialog.GetParent() is frame and view.dialog.IsModal()
                              and view.dialog.GetName() == 'Timed subtitle editor')
                        check('native subtitle fields have distinct descriptive accessible names',
                              {key: field.GetName() for key, field in view.fields.items()} == {
                                  'start': 'Start time, hours:minutes:seconds.milliseconds',
                                  'end': 'End time, hours:minutes:seconds.milliseconds',
                                  'speakers': 'Speaker labels, separated by semicolons; optional',
                                  'text': 'Subtitle text', 'find': 'Find text or speaker'}
                              and all(isinstance(field, wx.TextCtrl) for field in view.fields.values())
                              and view.cues.GetName() == 'Timed subtitle cues')
                        check('native subtitle status is named and read-only',
                              isinstance(view.status, wx.TextCtrl) and not view.status.IsEditable()
                              and view.status.GetName() == 'Subtitle editor status')
                        accelerators = [button.GetLabel().split('&', 1)[1][0].casefold()
                                        for button in view.buttons.values() if '&' in button.GetLabel()]
                        check('native subtitle action mnemonics are distinct',
                              len(accelerators) == len(view.buttons) == len(set(accelerators)))
                        check('native subtitle baseline preserves Unicode text and source identities',
                              view.fields['text'].GetValue() == 'Добрий день.'
                              and view.controller.project == project and not view.controller.dirty)
                        # Use actual wx positions, which can count UTF-16 units
                        # and native newlines differently from Python strings.
                        field = view.fields['text']
                        field.SetValue('А😀 Б')
                        prefix = 'А😀'
                        position = next((point for point in range(field.GetLastPosition(), -1, -1)
                                         if field.GetRange(0, point) == prefix), None)
                        check('native Unicode caret prefix has an exact wx position', position is not None)
                        field.SetInsertionPoint(position)
                        check('native non-BMP caret prefix converts to Python characters through GetRange',
                              field.GetRange(0, field.GetInsertionPoint()) == prefix and len(prefix) == 2)
                        from carr_library.ui.research_actions import NativeDialogs
                        original_text = NativeDialogs.text

                        def split_time(dialogs, parent, title, message, *, value):
                            check('native Split requests an explicit interior timestamp',
                                  parent is view.dialog and title == 'Split subtitle cue'
                                  and value == '00:00:00.800')
                            return '00:00:00.800'

                        try:
                            # Only the owned time-prompt boundary is supplied;
                            # real native button, caret, handler and controller run.
                            NativeDialogs.text = split_time
                            press(view, 'split')
                        finally:
                            NativeDialogs.text = original_text
                        split_project = deepcopy(view.controller.project)
                        first, second = split_project['cues'][:2]
                        check('native Split preserves exact non-BMP halves, timing and source identities',
                              view.index == 1 and len(split_project['cues']) == 3
                              and first['text'] == 'А😀' and second['text'] == ' Б'
                              and (first['start_ms'], first['end_ms'],
                                   second['start_ms'], second['end_ms']) == (100, 800, 800, 1500)
                              and split_project['source'] == project['source']
                              and len(view.controller.undo_stack) == 1)
                        press(view, 'undo')
                        check('one native Undo restores the source project before the pending split draft',
                              view.controller.project == project and not view.controller.dirty
                              and not view.controller.undo_stack)
                        press(view, 'redo')
                        view.cues.SetSelection(0)
                        selection = wx.CommandEvent(wx.EVT_LISTBOX.typeId, view.cues.GetId())
                        selection.SetEventObject(view.cues)
                        check('native split result selection dispatch selects the first half',
                              view.cues.GetEventHandler().ProcessEvent(selection) and view.index == 0)
                        press(view, 'merge')
                        merged = view.controller.project['cues'][0]
                        check('native Merge joins the split halves without losing time or Unicode',
                              len(view.controller.project['cues']) == 2
                              and merged['id'] == project['cues'][0]['id']
                              and merged['text'] == 'А😀\n Б'
                              and (merged['start_ms'], merged['end_ms']) == (100, 1500))
                        press(view, 'undo')
                        check('one native Undo restores both split cues', view.controller.project == split_project)
                        press(view, 'undo')
                        check('native split and merge probe restores the clean original baseline',
                              view.controller.project == project and view.index == 0
                              and not view.controller.dirty and not view.controller.undo_stack)
                        for key, value in dict(start='00:00:00.250', end='00:00:01.600',
                                speakers='Олена; Speaker 2', text='Виправлений текст.').items():
                            view.fields[key].SetValue(value)
                        press(view, 'apply')
                        revised = view.controller.project['cues'][0]
                        check('native Apply retains explicit timing, Unicode text and manual speaker labels',
                              revised['start_ms'] == 250 and revised['end_ms'] == 1600
                              and revised['text'] == 'Виправлений текст.'
                              and revised['speakers'] == ['Олена', 'Speaker 2']
                              and view.controller.project['source'] == project['source'])
                        press(view, 'undo')
                        check('native Undo restores the saved cue values',
                              view.controller.project == project and not view.controller.dirty)
                        press(view, 'redo')
                        check('native Redo restores the applied edit',
                              view.controller.project['cues'][0] == revised and view.controller.dirty)
                        view.fields['end'].SetValue('00:00:00.100')
                        press(view, 'apply')
                        check('native invalid timing leaves the accepted cue unchanged',
                              view.controller.project['cues'][0] == revised
                              and view.status.GetValue() != 'Cue updated.')
                        press(view, 'undo')
                        check('native Undo discards an invalid draft without losing the last valid edit',
                              view.fields['end'].GetValue() == '00:00:01.600'
                              and view.controller.project['cues'][0] == revised)
                        view.fields['find'].SetValue('Hello')
                        press(view, 'find')
                        check('native Find selects the matching cue',
                              view.index == 1 and view.cues.GetSelection() == 1
                              and view.fields['text'].GetValue() == 'Hello world.')
                        view.cues.SetSelection(0)
                        event = wx.CommandEvent(wx.EVT_LISTBOX.typeId, view.cues.GetId())
                        event.SetEventObject(view.cues)
                        check('native cue selection dispatch restores the selected edit',
                              view.cues.GetEventHandler().ProcessEvent(event)
                              and view.index == 0 and view.fields['text'].GetValue() == revised['text'])
                        subtitle_state['phase'] = 1
                        press(view, 'save')
                        again()
                        return
                    published, digest = subtitles.load_project(path)
                    check('native Save publishes edited project bytes through the real storage boundary',
                          published == view.controller.project
                          and digest == view.controller.saved_sha256 != saved['sha256']
                          and not view.controller.dirty and view.status.GetValue().startswith('Saved: '))
                    check('native subtitle editing keeps the original fixture independent',
                          project['cues'][0]['text'] == 'Добрий день.'
                          and project['cues'][0]['speakers'] == [])
                    press(view, 'close')
                    check('native subtitle close settles without an unsaved-edit prompt', view.session.closed)
                    subtitle_state.update(active=False, complete=True)
                except Exception:
                    errors.append(traceback.format_exc())
                    subtitle_state['active'] = False
                    view.session.cancel.set()
                    if view.dialog.IsModal():
                        view.dialog.EndModal(wx.ID_CANCEL)

            def editor_ready(view):
                subtitle_state['view'] = view
                view.controller.accept_open(path, loaded)
                view.refresh()
                again()

            editor.open_subtitle_editor(frame, project, frame=frame,
                private_root=root, on_ready=editor_ready)
            if errors:
                raise AssertionError('\n'.join(errors))
            check('native timed subtitle workflow completed', subtitle_state['complete'])

        def ukrainian_probe():
            frame.ui_language = 'uk'
            localized = {'view': None, 'complete': False, 'editor_complete': False}
            localized_deadline = monotonic() + 6

            def poll_localized():
                view = localized['view']
                try:
                    if monotonic() >= localized_deadline:
                        raise TimeoutError('Ukrainian native presentation did not settle within its bound.')
                    if view.session.busy:
                        timers.append(wx.CallLater(25, poll_localized))
                        return
                    check('Ukrainian native transcription title and accessible window name',
                          view.dialog.GetTitle() == 'Локальне розпізнавання мовлення'
                          and view.dialog.GetName() == 'Робоче вікно локального розпізнавання мовлення')
                    check('Ukrainian native task and recording-language controls are named',
                          view.fields['task'].GetName() == 'Завдання обробки мовлення'
                          and view.fields['language'].GetName() == 'Мова запису'
                          and len({field.GetName() for field in view.fields.values()}) == 17)
                    check('Ukrainian native subtitle actions retain distinct accessible captions',
                          view.buttons['subtitles'].GetName() == 'Редагувати субтитри з часовими мітками...'
                          and view.buttons['subtitle_open'].GetName() == 'Відкрити збережений проєкт субтитрів...'
                          and view.buttons['subtitles'].GetLabel().endswith('(&B)')
                          and view.buttons['subtitle_open'].GetLabel().endswith('(&A)'))
                    view.fields['task'].SetSelection(1)
                    view.fields['language'].SetSelection(
                        tuple(code for code, _ in ui._CHOICES['language']).index('uk'))
                    chosen = ui.settings_from_controls(view.fields)
                    check('Ukrainian native labels preserve exact language and translation request values',
                          chosen['task'] == 'translate' and chosen['language'] == 'uk'
                          and chosen['translation_target'] == 'en')
                    press(view, 'new')
                    check('Ukrainian native New resets settings through the bound handler',
                          view.current_job is None
                          and ui.settings_from_controls(view.fields) == ui.DEFAULT_SETTINGS)
                    press(view, 'close')
                    localized['complete'] = view.session.closed
                except Exception:
                    errors.append(traceback.format_exc())
                    view.session.cancel.set()
                    if view.dialog.IsModal():
                        view.dialog.EndModal(wx.ID_CANCEL)

            def localized_ready(view):
                localized['view'] = view
                timers.append(wx.CallLater(25, poll_localized))

            try:
                ui.show_transcription(frame, service=FixtureService(root), on_ready=localized_ready)
                if errors:
                    raise AssertionError('\n'.join(errors))
                check('Ukrainian native transcription modal closes cleanly', localized['complete'])
                path = Path(public_directory) / 'Український-проєкт.json'
                loaded = subtitles.load_project(path)

                def localized_editor_ready(view):
                    subtitle_state['view'] = view
                    try:
                        view.controller.accept_open(path, loaded)
                        view.refresh()
                        check('Ukrainian native timed subtitle editor is owned and named',
                              view.dialog.GetParent() is frame and view.dialog.IsModal()
                              and view.dialog.GetTitle() == 'Редактор субтитрів із часовими мітками'
                              and view.dialog.GetName() == 'Редактор субтитрів із часовими мітками')
                        check('Ukrainian native subtitle controls expose translated accessible names',
                              {key: field.GetName() for key, field in view.fields.items()} == {
                                  'start': 'Початок, години:хвилини:секунди.мілісекунди',
                                  'end': 'Кінець, години:хвилини:секунди.мілісекунди',
                                  'speakers': 'Позначення мовців через крапку з комою; необов’язково',
                                  'text': 'Текст сегмента субтитрів',
                                  'find': 'Пошук тексту або мовця'}
                              and view.cues.GetName() == 'Сегменти субтитрів із часовими мітками'
                              and view.status.GetName() == 'Стан редактора субтитрів')
                        check('Ukrainian native editor reopens exact edited values without an engine',
                              view.fields['text'].GetValue() == 'Виправлений текст.'
                              and view.fields['start'].GetValue() == '00:00:00.250'
                              and view.fields['end'].GetValue() == '00:00:01.600'
                              and view.fields['speakers'].GetValue() == 'Олена; Speaker 2'
                              and not view.controller.dirty)
                        press(view, 'close')
                        localized['editor_complete'] = view.session.closed
                    except Exception:
                        errors.append(traceback.format_exc())
                        view.session.cancel.set()
                        if view.dialog.IsModal():
                            view.dialog.EndModal(wx.ID_CANCEL)

                editor.open_subtitle_editor(frame, loaded[0], frame=frame,
                    private_root=root, on_ready=localized_editor_ready)
                if errors:
                    raise AssertionError('\n'.join(errors))
                check('Ukrainian native saved subtitle editor closes cleanly', localized['editor_complete'])
            finally:
                frame.ui_language = 'en'

        def speaker_probe(language, *, cancel=False):
            frame.ui_language = language
            project, _ = subtitles.load_project(Path(public_directory) / 'Український-проєкт.json')
            expected = deepcopy(project)
            expected['cues'][0]['speakers'] = ['speaker_0', 'speaker_1']
            entered, release, finished = Event(), Event(), Event()
            speaker_state = dict(view=None, phase=0, active=True)
            speaker_deadline = monotonic() + 8
            manifest_path, media_path = root / 'speaker-model.json', root / 'recording.wav'
            ffmpeg_path = None if cancel else root / 'локальний-FFmpeg' / 'ffmpeg.exe'
            reviewed = SimpleNamespace(manifest=SimpleNamespace(path=manifest_path,
                manifest_sha256='a' * 64, model_id='Synthetic speaker model',
                revision='synthetic-ui-only', license='No model is loaded'))
            original_inspect, original_diarize = speaker_service.inspect_runtime, speaker_service.diarize_project

            def inspect_model(manifest, *, cancelled):
                if manifest != manifest_path or cancelled():
                    raise AssertionError('Unexpected synthetic speaker model review.')
                return reviewed

            def detect(project_arg, media, manifest, *, expected_manifest_sha256, private_root, cancelled, ffmpeg=None):
                if (project_arg != project or media != media_path or manifest != manifest_path
                        or expected_manifest_sha256 != 'a' * 64 or private_root != root
                        or ffmpeg != ffmpeg_path):
                    raise AssertionError('Native speaker action did not retain its reviewed inputs.')
                entered.set()
                try:
                    while not release.wait(.01):
                        if cancelled():
                            raise InterruptedError('Synthetic speaker child acknowledged cancellation.')
                        if monotonic() > speaker_deadline:
                            raise TimeoutError('Synthetic speaker operation exceeded its bound.')
                    if cancelled():
                        raise InterruptedError('Synthetic speaker child acknowledged cancellation.')
                    return deepcopy(expected)
                finally:
                    finished.set()

            def schedule_speaker():
                timers.append(wx.CallLater(20, poll_speaker))

            def poll_speaker():
                if not speaker_state['active']:
                    return
                view = speaker_state['view']
                try:
                    if monotonic() > speaker_deadline:
                        raise TimeoutError('Native speaker controls did not settle within their bound.')
                    if speaker_state['phase'] == 0:
                        check(language + ' native speaker dialog is modal, owned and named',
                              view.dialog.IsModal() and view.dialog.GetParent() is frame
                              and view.dialog.GetName() == ('Розрізнення мовців' if language == 'uk' else 'Detect speakers'))
                        check(language + ' native speaker input fields expose exact accessible names',
                              {key: field.GetName() for key, field in view.fields.items()} == (
                                  {'media': 'Початковий запис', 'manifest': 'Маніфест локального рушія мовців',
                                   'ffmpeg': 'Виконуваний файл FFmpeg (необов’язково)'}
                                  if language == 'uk' else {'media': 'Original recording', 'manifest': 'Speaker runtime manifest',
                                                           'ffmpeg': 'FFmpeg executable (optional)'}))
                        check(language + ' native speaker model and status are named read-only fields',
                              not view.details.IsEditable() and not view.status.IsEditable()
                              and bool(view.details.GetName()) and bool(view.status.GetName()))
                        accelerators = [button.GetLabel().split('&', 1)[1][0].casefold()
                                        for button in view.buttons.values() if '&' in button.GetLabel()]
                        check(language + ' native speaker mnemonics are distinct',
                              len(accelerators) == len(view.buttons) == len(set(accelerators)))
                        check(language + ' native speaker start requires a reviewed model',
                              not view.buttons['start'].IsEnabled())
                        view.fields['media'].SetValue(str(media_path))
                        view.fields['manifest'].SetValue(str(manifest_path))
                        view.fields['ffmpeg'].SetValue(str(ffmpeg_path) if ffmpeg_path else '')
                        speaker_state['phase'] = 1
                        press(view, 'review')
                        schedule_speaker()
                    elif speaker_state['phase'] == 1:
                        if view.session.busy:
                            schedule_speaker()
                            return
                        check(language + ' native model review enables Start and preserves model name as data',
                              view.buttons['start'].IsEnabled() and view.reviewed is reviewed
                              and 'Synthetic speaker model' in view.details.GetValue())
                        speaker_state['phase'] = 2
                        press(view, 'start')
                        schedule_speaker()
                    elif speaker_state['phase'] == 2:
                        if not entered.is_set():
                            schedule_speaker()
                            return
                        check(language + ' native running speaker operation freezes selections and permits Stop',
                              view.session.busy and view.buttons['stop'].IsEnabled()
                              and not view.buttons['start'].IsEnabled()
                              and all(not field.IsEnabled() for field in view.fields.values())
                              and not view.buttons['ffmpeg'].IsEnabled())
                        if cancel:
                            press(view, 'close')
                            check('native speaker Close waits for owned cancellation to settle',
                                  view.dialog.IsModal() and not view.session.closed and view.session.cancel.is_set())
                        else:
                            release.set()
                        speaker_state['phase'] = 3
                except Exception:
                    errors.append(traceback.format_exc())
                    release.set()
                    view.session.cancel.set()
                    view.close()

            def speaker_ready(view):
                nonlocal speaker_deadline
                speaker_state['view'] = view
                try:
                    # The two successful language flows also read the native
                    # provider names. The cancellation flow stays unchanged.
                    if not cancel:
                        rows = _observe_speaker_native_names(app, view, language, native_names)
                        for row in rows:
                            for provider in ('uia', 'msaa'):
                                check(language + ' speaker ' + row['control'] + ' exact ' + provider + ' name',
                                      row[provider]['name'] == row['expected_name'])
                    # Provider observation has its own ten-second bound. Keep
                    # the original eight-second service/lifecycle deadline.
                    speaker_deadline = monotonic() + 8
                    schedule_speaker()
                except Exception:
                    errors.append(traceback.format_exc())
                    release.set()
                    view.session.cancel.set()
                    view.close()

            speaker_service.inspect_runtime, speaker_service.diarize_project = inspect_model, detect
            try:
                result = speaker_ui.detect_speakers(frame, project, frame=frame,
                    private_root=root, on_ready=speaker_ready)
                if errors:
                    raise AssertionError('\n'.join(errors))
                check(language + ' native speaker action preserves explicit FFmpeg or the empty default', entered.is_set())
                check(language + ' native speaker operation settles before the modal returns',
                      finished.is_set() and not frame.working and speaker_state['view'].session.closed)
                if cancel:
                    check('native speaker cancellation preserves the previous project without late labels',
                          result is None and speaker_state['view'].project == project)
                else:
                    check(language + ' native speaker completion returns an independent bound project',
                          result == expected and result is not project
                          and speaker_state['view'].project == project)
            finally:
                speaker_state['active'] = False
                release.set()
                if speaker_state['view'] is not None:
                    speaker_state['view'].session.cancel.set()
                speaker_service.inspect_runtime, speaker_service.diarize_project = original_inspect, original_diarize
                frame.ui_language = 'en'

        try:
            ui.show_transcription(frame, service=service, on_ready=ready)
            state['active'] = False
            if errors:
                raise AssertionError('\n'.join(errors))
            check('native close completed after the synthetic operation acknowledged cancellation',
                  state['complete'] and service.stopped.is_set())
            subtitle_probe()
            ukrainian_probe()
            speaker_probe('en', cancel=True)
            speaker_probe('en')
            speaker_probe('uk')
            if errors:
                raise AssertionError('\n'.join(errors))
        finally:
            state['active'] = False
            subtitle_state['active'] = False
            service.release.set()
            service.advance_run.set()
            service.fail_run.set()
            frame.cancel_event.set()
            if state['view'] is not None:
                state['view'].session.cancel.set()
            if subtitle_state['view'] is not None:
                subtitle_state['view'].session.cancel.set()
            for timer in timers:
                timer.Stop()
            executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
            app.ProcessPendingEvents()
            settled.set()
    return dict(status='PASS', checks=checks, inference='NOT_RUN', nvda='NOT_RUN',
                native_accessibility=dict(method='cross-process UIA and MSAA', rows=native_names),
                mode='source' if source else 'installed',
                scope='Actual English and Ukrainian Windows transcription, timed-subtitle and local-speaker controls and lifecycle with public synthetic fixtures.')


def main():
    parser = ArgumentParser()
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--source', action='store_true', help='Require exact checkout instead of installed package.')
    parser.add_argument('--output', type=Path)
    options = parser.parse_args()
    if not options.native or os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Actual Windows native mode is required.'}))
        return 77
    native_names = []
    try:
        result = run_native(source=options.source, native_names=native_names)
    except Exception:
        result = {'status': 'FAIL', 'error': traceback.format_exc(), 'inference': 'NOT_RUN', 'nvda': 'NOT_RUN',
                  'native_accessibility': {'method': 'cross-process UIA and MSAA', 'rows': native_names}}
    if options.output is not None:
        options.output.parent.mkdir(parents=True, exist_ok=True)
        options.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=True), flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
