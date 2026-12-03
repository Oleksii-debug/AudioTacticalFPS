"""Installed native book batch order, prepare, receipt reuse and close settlement.

All text and PCM are synthetic public fixtures. No voice quality, model
qualification or NVDA acceptance is claimed.
"""
from argparse import ArgumentParser
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback
import wave


class BookLanguageObservation:
    """Use ordinary modeless book windows and the existing native provider client."""
    def __init__(self, wx, frame, library, workspace, plans, engine, check, records, provider):
        self.wx, self.frame, self.library, self.workspace = wx, frame, library, workspace
        self.plans, self.engine, self.check, self.records = plans, engine, check, records
        self.provider = provider
        self.view = self.books = self.observer = None
        self.index, self.phase, self.closed = 0, 'open', False
        self.deadline = monotonic() + 25
        self.original_language, self.original_job = frame.ui_language, frame.run_job
        self.jobs, self.engine_calls = [], tuple(engine.calls)
        self.api = ctypes.WinDLL('user32', use_last_error=True)
        self.api.IsWindow.argtypes = [ctypes.c_void_p]
        self.api.IsWindow.restype = ctypes.c_int

    def _reject_job(self, *args, **kwargs):
        self.jobs.append(str(args[0]) if args else 'unnamed')
        raise AssertionError('Book language observation must not start a domain operation.')

    def _values(self):
        view = self.view
        return dict(title=view.title.GetValue(), language=view.language.GetValue(),
            displayed=list(view.displayed), rows=[view.selected.GetString(index)
                for index in range(view.selected.GetCount())],
            voice_selection=view.voice.GetSelection(), report=view.report_box.GetValue())

    def _key(self, key):
        observer, view, wx = self.observer, self.view, self.wx
        self.check('native book key remains in the owned foreground modeless window',
            not view.dialog.IsModal()
            and observer.api.GetForegroundWindow() == observer.dialog_hwnd
            and observer._pid(observer.dialog_hwnd) == os.getpid()
            and wx.Window.FindFocus() is view.buttons['help'])
        simulator = wx.UIActionSimulator()
        try:
            if not simulator.KeyDown(key):
                raise RuntimeError('Windows refused the native book observation key.')
        finally:
            if not simulator.KeyUp(key):
                raise RuntimeError('Windows refused to release the native book observation key.')

    def advance(self):
        wx, frame, check = self.wx, self.frame, self.check
        if monotonic() >= self.deadline:
            raise TimeoutError('Native EN/UK book observations did not settle within 25 seconds.')
        if self.index == 2:
            check('both book languages completed real modeless Tab/provider/help/cancel observations',
                [row.get('ui_language') for row in self.records] == ['en', 'uk']
                and all(row.get('status') == 'PASS' and row.get('window_mode') == 'modeless'
                    and row.get('native_help') == 'PASS' and row.get('native_escape') == 'PASS'
                    for row in self.records))
            return True
        language = ('en', 'uk')[self.index]
        prefix = 'book.' + language + '.'
        if self.phase == 'open':
            if frame.working or getattr(frame, 'busy', False):
                return False
            from carr_library.audio.book_audio import BookAudioService
            from carr_library.ui import book_batch_dialog
            frame.run_job = self._reject_job
            frame.set_interface_language(language)
            self.books = BookAudioService(self.library, self.workspace, engine=self.engine)
            self.view = book_batch_dialog.BookBatchDialog(frame, service=self.books)
            view = self.view
            for plan in self.plans:
                view.state.add(plan)
            view.render(self.plans[0].id)
            view.show()
            view.dialog.Raise()
            self.handle = int(view.dialog.GetHandle())
            uk = language == 'uk'
            expected = {
                'title': 'Назва пакета' if uk else 'Batch title',
                'selected': 'Перевірені книжки в порядку виконання' if uk
                    else 'Reviewed books in execution order',
                'voice': 'Явно вибраний локальний голос для наступного перегляду' if uk
                    else 'Explicit local voice for the next review',
                'report': 'Точний перегляд, перебіг і збережений результат' if uk
                    else 'Exact review, progress and retained result',
                'help': 'Довідка' if uk else 'Help',
            }
            check(prefix + 'localized_title_and_actual_modeless_window',
                view.dialog.GetTitle() == ('Перевірені книжки — впорядкований пакет озвучення'
                    if uk else 'Reviewed books — ordered audio batch')
                and not view.dialog.IsModal())
            self.help_text = book_batch_dialog._UK[book_batch_dialog.HELP] if uk else book_batch_dialog.HELP
            check(prefix + 'readonly_localized_help_and_literal_title',
                view.report_box.GetValue() == self.help_text and not view.report_box.IsEditable()
                and view.report_box.GetWindowStyleFlag() & wx.TE_MULTILINE
                and view.title.GetValue() == 'Book audio batch'
                and self.help_text.startswith('Виберіть збережене джерело' if uk
                    else 'Select a retained source'))
            self.targets = (
                ('title', view.title, expected['title']),
                ('selected', view.selected, expected['selected']),
                ('voice', view.voice, expected['voice']),
                ('report', view.report_box, expected['report']),
                ('help', view.buttons['help'], expected['help']),
            )
            for key, control, caption in self.targets:
                check(prefix + key + '.localized_control_name', control.GetName() == caption)
                if key != 'help':
                    previous = control.GetPrevSibling()
                    check(prefix + key + '.preceding_native_caption',
                        isinstance(previous, wx.StaticText) and previous.GetParent() is control.GetParent()
                        and previous.GetLabel() == caption)
            self.values = self._values()
            self.phase = 'observe'
            return False
        if self.phase == 'observe':
            if self.observer is None:
                self.observer = self.provider['NativeControlObservation'](
                    wx, self.view.dialog, self.targets, self.records, modal=False)
                self.observer.record.update(ui_language=language, scenario='book-batch-modeless',
                    values_before=self.values)
            if not self.observer.advance():
                return False
            after = self._values()
            self.observer.record['values_after'] = after
            check(prefix + 'native_tab_preserves_literal_rows_and_readonly_review',
                after == self.values and not self.view.report_box.IsEditable())
            # Only the displayed test message changes; native Space on Help
            # must restore the production translated help text.
            self.view.report_box.ChangeValue('Synthetic book help request {literal}')
            self._key(wx.WXK_SPACE)
            self.phase = 'help'
            return False
        if self.phase == 'help':
            if self.view.report_box.GetValue() != self.help_text:
                return False
            check(prefix + 'native_help_restores_exact_localized_text',
                self._values() == self.values and not self.view.report_box.IsEditable()
                and not self.jobs and tuple(self.engine.calls) == self.engine_calls)
            self.observer.record['native_help'] = 'PASS'
            self._key(wx.WXK_ESCAPE)
            self.phase = 'closing'
            return False
        if self.phase == 'closing':
            if self.api.IsWindow(self.handle):
                return False
            check(prefix + 'native_escape_disposes_only_the_owned_review',
                not self.view.alive and not self.view.busy and self.view.cancel.is_set()
                and self.books._closed.is_set()
                and not frame.working and not self.jobs and tuple(self.engine.calls) == self.engine_calls
                and [row['plan'].id for row in self.view.state.rows] == [plan.id for plan in self.plans]
                and all(row['output'] is None for row in self.view.state.rows)
                and self.view.state.reviewed is None)
            self.observer.record['native_escape'] = 'PASS'
            self.observer.record['native_window_destroyed'] = True
            self.observer.close()
            self.view = self.books = self.observer = None
            self.index += 1
            self.phase = 'open'
            return False
        raise AssertionError('Unknown book language observation phase.')

    def close(self):
        if self.closed:
            return
        try:
            # The provider process settles before its target window is destroyed.
            if self.observer is not None:
                self.observer.close()
            if self.view is not None and self.view.alive:
                self.view.dispose()
            elif self.books is not None and self.view is None:
                self.books.close()
        finally:
            self.frame.run_job = self.original_job
            self.frame.set_interface_language(self.original_language)
        self.closed = True


def run_native():
    from carr_library.native_runtime import activate_bundled_runtime
    runtime_handle = activate_bundled_runtime()
    import wx
    from carr_library.application import LibraryApp
    from carr_library.audio.book_audio import BookAudioService
    from carr_library.audio.book_export import output_parent
    from carr_library.audio.book_plan import SplitOptions, capture_plan
    from carr_library.audio.models import Role
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui import book_batch_dialog
    errors, checks = [], []
    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc()[-2000:])
            self.ExitMainLoop()
            return False

    class SyntheticEngine:
        def __init__(self):
            self.calls = []
        def cache_identity(self, voice):
            return {'fixture': 'native-book-batch-tone-1', 'voice': voice}
        def synthesize(self, text, output, **options):
            self.calls.append(text)
            with wave.open(str(output), 'wb') as stream:
                stream.setparams((1, 2, 8000, 800, 'NONE', 'not compressed'))
                stream.writeframes(b'\x00\x00' * 800)
            return output

    gui = ProbeApp(False)
    check('actual Windows wx', wx.Platform == '__WXMSW__')
    check('installed product module', 'site-packages' in
          [part.casefold() for part in Path(book_batch_dialog.__file__).parts])
    timer, frame, view = None, None, None
    language_observer, provider_observations = None, []
    with TemporaryDirectory(prefix='resonance-book-batch-') as folder:
        root = Path(folder)
        library = LibraryApp(root / 'library')
        workspace = library.create_workspace('Книги ü')
        editions = [library.add_text(workspace, title, text, authors=('Автор',), language='uk')
                    for title, text in [('Перша — čítanie', '[sound not-a-command.wav] Перша.'),
                                        ('Друга — ü', 'Друга книжка.')]]
        plans = [capture_plan(library, workspace, item['edition'], options=SplitOptions(),
                    role=Role('Narrator', voice='fixture:uk', language='uk'), sample_rate=8000)
                 for item in editions]
        originals = {path.name: sha256(path.read_bytes()).hexdigest() for path in library.assets_dir.iterdir()}
        output = root / 'export'
        output.mkdir()
        # Retain the same admitted canonical parent as the native output action.
        output, _ = output_parent(output, library.root)
        engine = SyntheticEngine()
        books = BookAudioService(library, workspace, engine=engine)
        frame = DesktopFrame(library)
        gui.SetTopWindow(frame)
        frame.Show()
        actions = book_batch_dialog.install_book_batch_actions(frame)
        check('shared Audio command registration is idempotent',
              book_batch_dialog.install_book_batch_actions(frame) is actions)
        view = book_batch_dialog.BookBatchDialog(frame, service=books)
        for plan in plans:
            view.state.add(plan)
        view.state.output(output)
        view.render(plans[0].id)
        view.show()
        check('explicit voice starts unselected', view.voice.GetSelection() == wx.NOT_FOUND)
        check('review field is real named readonly text', isinstance(view.report_box, wx.TextCtrl)
              and not view.report_box.IsEditable() and bool(view.report_box.GetName()))
        check('Unicode retained titles in native list', 'Перша — čítanie' in view.selected.GetString(0))
        deadline = monotonic() + 90
        state = {'phase': 'languages', 'pressed': False, 'active': True}
        hold_started, hold_release = Event(), Event()
        original_status = ['']
        native_handle = view.dialog.GetHandle()
        provider = runpy.run_path(str(Path(__file__).resolve().parents[1]
                                     / 'tests/ui/probe_catalog_quality_providers.py'))
        language_observer = BookLanguageObservation(
            wx, frame, library, workspace, plans, engine, check, provider_observations, provider)

        def press(key):
            button = view.buttons[key]
            check('enabled owned button ' + key, button.IsEnabled() and button.GetParent() is view.body)
            check('focused native button ' + key, wx.Window.FindFocus() is button)
            event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
            event.SetEventObject(button)
            check('native event dispatched ' + key, button.GetEventHandler().ProcessEvent(event))

        def press_next(key):
            if not state['pressed']:
                view.buttons[key].SetFocus()
                state['pressed'] = True
                return False
            press(key)
            state['pressed'] = False
            return True

        def ready():
            return not view.busy and not frame.working

        def report_failure():
            details = {'status': 'FAIL', 'phase': state['phase'],
                'busy': view.busy, 'frame_working': frame.working,
                'closing': view.closing, 'measured': view.measured is not None,
                'engine_calls': len(engine.calls),
                'book_language_phase': language_observer.phase,
                'provider_observations': provider_observations}
            try:
                details['report'] = view.report_box.GetValue()[-4000:]
            except BaseException as error:
                details['report_error'] = type(error).__name__ + ': ' + str(error)[:300]
            try:
                details['exports'] = len(list(output.glob('*/complete.json')))
            except BaseException as error:
                details['exports_error'] = type(error).__name__ + ': ' + str(error)[:300]
            try:
                print(json.dumps(details), flush=True)
            except BaseException:
                # Diagnostics cannot replace the original native failure,
                # including when a window or the output stream has closed.
                pass

        def poll(event=None):
            nonlocal deadline
            if not state['active']:
                return
            try:
                if monotonic() >= deadline:
                    raise TimeoutError('Native multi-book acceptance did not settle within its finite deadline.')
                phase = state['phase']
                if phase == 'languages':
                    if not language_observer.advance():
                        return
                    language_observer.close()
                    view.dialog.Raise()
                    deadline = monotonic() + 90
                    state['phase'] = 0
                    return
                if phase == 0:
                    if not press_next('down'):
                        return
                    check('order is exact and selected identity retained',
                          [row['plan'].id for row in view.state.rows] == [plans[1].id, plans[0].id]
                          and view.selection() == plans[0].id)
                    state['phase'] = 1
                elif phase == 1:
                    if press_next('preview'):
                        state['phase'] = 2
                elif phase == 2 and ready():
                    check('native preview complete without synthesis', view.state.reviewed is not None
                          and not view.state.reviewed.prepared and not engine.calls)
                    if press_next('prepare'):
                        state['phase'] = 3
                elif phase == 3 and ready():
                    check('native prepare creates current managed projects only', view.state.reviewed.prepared
                          and len(list((library.root / 'audio-projects').glob('*/studio/project.json'))) == 2
                          and not engine.calls and not list(output.iterdir()))
                    if press_next('run'):
                        state['phase'] = 4
                elif phase == 4 and ready():
                    check('actual native Run returned accepted independent exports',
                          len(engine.calls) == 2 and len(list(output.glob('*/complete.json'))) == 2)
                    if press_next('run'):
                        state['phase'] = 5
                elif phase == 5 and ready():
                    check('native resume verifies existing production without new synthesis', len(engine.calls) == 2)
                    view.duration_index.SetValue('1')
                    view.duration_ms.SetValue('30')
                    view.duration_output.SetValue(str(root / 'Виміряна книжка ü.zip'))
                    state['phase'] = 50
                elif phase == 50 and ready():
                    if press_next('duration_review'):
                        state['phase'] = 51
                elif phase == 51 and ready():
                    check('actual measured preview retained without synthesis or publication',
                          view.measured is not None and len(view.measured[2]['content']['parts']) >= 3
                          and len(engine.calls) == 2 and not (root / 'Виміряна книжка ü.zip').exists())
                    state['first_duration_hash'] = view.measured[2]['approval_sha256']
                    view.duration_ms.SetValue('40')
                    check('native measured setting change revokes old approval',
                          view.measured is None and not view.buttons['duration_publish'].IsEnabled())
                    state['phase'] = 52
                elif phase == 52 and ready():
                    if press_next('duration_review'):
                        state['phase'] = 53
                elif phase == 53 and ready():
                    check('actual re-review pins changed measured duration',
                          view.measured is not None
                          and view.measured[2]['approval_sha256'] != state['first_duration_hash'])
                    if press_next('duration_publish'):
                        state['phase'] = 54
                elif phase == 54 and ready():
                    from carr_library.audio.measured_audio import inspect as inspect_measured
                    publication = root / 'Виміряна книжка ü.zip'
                    check('native measured Publish has a verified exact PCM archive',
                          publication.is_file() and inspect_measured(publication)['content']['pcm']['frames'] > 0
                          and len(engine.calls) == 2 and view.measured is None)
                    check('native completed publication exposes retained receipt',
                          'publication complete' in view.report_box.GetValue()
                          and 'not new synthesis' in view.report_box.GetValue())
                    def held():
                        hold_started.set()
                        if not hold_release.wait(8):
                            raise TimeoutError('Probe cleanup hold expired.')
                        return 'held worker settled'
                    view.begin('Native close-settlement fixture', held, lambda value: None)
                    state['phase'] = 6
                elif phase == 6 and hold_started.is_set():
                    if not press_next('close'):
                        return
                    check('close waits for actual worker acknowledgement', view.alive and view.closing and view.busy)
                    hold_release.set()
                    state['phase'] = 7
                elif phase == 7 and not view.alive and not frame.working:
                    import ctypes
                    api = ctypes.WinDLL('user32', use_last_error=True)
                    api.IsWindow.argtypes = [ctypes.c_void_p]
                    api.IsWindow.restype = ctypes.c_int
                    if api.IsWindow(native_handle):
                        return
                    check('actual native book window destroyed', True)
                    check('immutable retained original bytes unchanged',
                          originals == {path.name: sha256(path.read_bytes()).hexdigest()
                                        for path in library.assets_dir.iterdir()})
                    state['active'] = False
                    timer.Stop()
                    gui.ExitMainLoop()
            except BaseException:
                errors.append(traceback.format_exc()[-2000:])
                report_failure()
                hold_release.set()
                state['active'] = False
                timer.Stop()
                gui.ExitMainLoop()
        timer = wx.Timer(frame)
        frame.Bind(wx.EVT_TIMER, poll, timer)
        timer.Start(40)
        try:
            gui.MainLoop()
            if errors:
                raise AssertionError(errors[-1])
            check('complete native state sequence', state['phase'] == 7 and not state['active'])
            print(json.dumps({'status': 'PASS', 'checks': len(checks), 'native_order': 'PASS',
                'book_languages': ['en', 'uk'], 'provider_observations': provider_observations,
                'native_prepare': 'PASS', 'actual_ffmpeg_receipt_reuse': 'PASS',
                'native_close_settlement': 'PASS', 'native_measured_pcm': 'PASS', 'voice_quality': 'NOT_QUALIFIED', 'nvda': 'NOT_RUN'}), flush=True)
            return 0
        finally:
            language_cleanup_error = None
            state['active'] = False
            hold_release.set()
            if timer is not None:
                timer.Stop()
            if view is not None:
                view.cancel.set()
            if language_observer is not None:
                try:
                    language_observer.close()
                except BaseException as error:
                    language_cleanup_error = error
                    errors.append(traceback.format_exc()[-2000:])
                    print(json.dumps({'status': 'FAIL', 'book_language_cleanup': errors[-1],
                        'provider_observations': provider_observations}), flush=True)
            if frame is not None:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                if view is not None and view.alive:
                    view.dispose()
                frame._closing = True
                progress = getattr(frame, 'operation_progress', None)
                if progress is not None:
                    progress.close()
                frame.Destroy()
            gui.Yield()
            if errors:
                print(json.dumps({'status': 'FAIL', 'provider_observations': provider_observations}), flush=True)
            if language_cleanup_error is not None:
                raise language_cleanup_error


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    args = parser.parse_args()
    if not args.native or os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Explicit installed Windows execution required.'}), flush=True)
        return 77
    finished = Event()
    def watchdog():
        if not finished.wait(120):
            print(json.dumps({'status': 'FAIL', 'reason': 'Native book probe exceeded 120 seconds.'}), flush=True)
            os._exit(1)
    Thread(target=watchdog, daemon=True, name='book-native-watchdog').start()
    try:
        return run_native()
    except BaseException as error:
        print(json.dumps({'status': 'FAIL', 'error': type(error).__name__ + ': ' + str(error)[:800]}), flush=True)
        return 1
    finally:
        finished.set()


if __name__ == '__main__':
    raise SystemExit(main())
