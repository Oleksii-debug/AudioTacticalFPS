"""Installed Windows local-audio selection and real pinned FFmpeg processing.

Native wx controls and workers run in this process. Confirmation events are
automated. Physical keyboard, NVDA speech and an output audio device are not
claimed by this focused probe.
"""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import sysconfig
import tempfile
import threading
from time import monotonic
from types import SimpleNamespace
import traceback
import wave


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    checks, failures = [], []
    result = {'status': 'FAIL', 'source_commit': os.environ.get('GITHUB_SHA'),
              'physical_keyboard': 'NOT_RUN', 'physical_playback': 'NOT_RUN',
              'nvda': 'NOT_RUN', 'actual_wx_controls': 'NOT_RUN',
              'actual_ffmpeg_pcm': 'NOT_RUN', 'checks': checks, 'failures': failures}

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def write_result():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes((json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
        print(json.dumps(result, ensure_ascii=False), flush=True)

    if os.name != 'nt':
        result.update(status='NOT_RUN', reason='Native Windows required.')
        write_result()
        return 77
    frame = None
    prepared = None
    try:
        import wx
        from carr_library.audio import engines, local_runtime, playback_processing, runtime
        from carr_library.audio.ffmpeg import wav_info
        from carr_library.operations import ResourceBroker
        from carr_library.ui import local_audio_settings

        root = runtime.trusted_directory(args.runtime)
        check('the exact pinned runtime directory was provided', root.name == 'audio-runtime')
        check('no FFmpeg environment override is used', 'CARR_FFMPEG' not in os.environ)
        check('the prepared runtime was not added to PATH',
              all(Path(value).resolve() != root for value in os.get_exec_path() if value))
        purelib = Path(sysconfig.get_paths()['purelib']).resolve()
        modules = (local_runtime, runtime, engines, local_audio_settings, playback_processing)
        check('the component and playback modules are installed outside the checkout',
              all(Path(module.__file__).resolve().is_relative_to(purelib) for module in modules))
        result['installed_modules'] = {
            module.__name__: sha256(Path(module.__file__).read_bytes()).hexdigest() for module in modules}
        store = local_runtime.LocalRuntimeStore()
        initial = store.snapshot()
        check('the actual YES setup saved the reviewed component',
              initial.error is None and initial.selection is not None
              and initial.selection.directory == str(root))
        check('setup admitted exact compiled archive and upstream identities',
              initial.selection.archive_sha256 == runtime.FFMPEG_ARCHIVE_SHA256
              and initial.selection.source_commit == runtime.FFMPEG_SOURCE_COMMIT)
        result['runtime'] = {'archive_sha256': initial.selection.archive_sha256,
                             'source_commit': initial.selection.source_commit,
                             'manifest_sha256': initial.selection.manifest_sha256}
        manifest_path = root / 'ffmpeg-runtime.json'
        original_manifest = manifest_path.read_bytes()
        manifest = json.loads(original_manifest)
        check('setup did not execute a native audio program',
              manifest.get('native_validation', {}).get('status') == 'NOT_RUN')
        result['settings_location'] = str(store.path)
        app = wx.App(False)
        frame = wx.Frame(None, title='Synthetic local audio selection acceptance')
        frame.ui_language = 'uk'
        frame.cancel_event = threading.Event()
        frame.working = frame._closing = False
        frame.operation_progress = None
        frame.Show()
        app.SetTopWindow(frame)

        def press(button):
            check('native action has an enabled named button',
                  isinstance(button, wx.Button) and button.IsEnabled() and bool(button.GetName()))
            event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
            event.SetEventObject(button)
            if not button.GetEventHandler().ProcessEvent(event):
                raise AssertionError('The native local-audio action was not handled.')

        with tempfile.TemporaryDirectory(prefix='carr-local-audio-selection-') as temporary:
            scratch = Path(temporary).resolve()
            library = scratch / 'library'
            library.mkdir()
            frame.library = SimpleNamespace(root=library)
            original = scratch / 'Український оригінал.wav'
            with wave.open(str(original), 'wb') as stream:
                stream.setparams((1, 2, 8000, 8000, 'NONE', 'PCM'))
                stream.writeframes(b'\x20\x00' * 8000)
            original_sha = sha256(original.read_bytes()).hexdigest()

            with ThreadPoolExecutor(max_workers=1, thread_name_prefix='local-audio-native') as executor:
                def run_job(title, operation, *, done, failed, progress_total=None, progress_unit=None):
                    if frame.working:
                        return False
                    frame.working = True
                    frame.cancel_event.clear()
                    future = executor.submit(operation)
                    def completed(future):
                        try:
                            value, error = future.result(), None
                        except BaseException as exc:
                            value, error = None, exc
                        def deliver():
                            frame.working = False
                            if error is not None:
                                failed(error)
                            else:
                                done(value)
                        wx.CallAfter(deliver)
                    future.add_done_callback(completed)
                    return True
                frame.run_job = run_job

                def exercise(*, save_again):
                    timers, errors = [], []
                    state = {'phase': 'ready', 'active': True, 'done': False}
                    deadline = monotonic() + 180
                    view = local_audio_settings.LocalAudioSettingsDialog(frame)

                    def schedule():
                        timers.append(wx.CallLater(35, drive))

                    def accept_owned_confirmation():
                        for candidate in wx.GetTopLevelWindows():
                            if (isinstance(candidate, wx.MessageDialog) and candidate.IsModal()
                                    and candidate.GetParent() is view.dialog):
                                candidate.EndModal(wx.ID_YES)
                                return
                        raise AssertionError('The explicit native confirmation did not open.')

                    def forget():
                        timers.append(wx.CallLater(75, accept_owned_confirmation))
                        press(view.buttons['forget'])

                    def drive():
                        if not state['active']:
                            return
                        try:
                            if monotonic() >= deadline:
                                raise TimeoutError('Native local-audio selection exceeded its deadline.')
                            phase = state['phase']
                            if phase == 'ready':
                                check('the native modal owns its original frame',
                                      view.dialog.IsModal() and view.dialog.GetParent() is frame)
                                check('all six component actions are named native buttons',
                                      set(view.buttons) == {'choose', 'save', 'review', 'forget', 'stop', 'close'}
                                      and all(isinstance(button, wx.Button) and button.GetName()
                                              for button in view.buttons.values()))
                                check('saved canonical path is visible without a background mutation',
                                      str(root / 'ffmpeg.exe') in view.details.GetValue()
                                      and not view.session.busy and view.reviewed is None)
                                result['accessible_names'] = {
                                    key: button.GetName() for key, button in view.buttons.items()}
                                result['status_name'] = view.status.GetName()
                                state['phase'] = 'forgotten'
                                forget()
                            elif phase == 'forgotten':
                                if view.session.busy:
                                    schedule()
                                    return
                                check('explicit Forget clears only the saved choice',
                                      local_runtime.LocalRuntimeStore().snapshot().selection is None
                                      and (root / 'ffmpeg.exe').is_file()
                                      and 'Збережений вибір видалено' in view.status.GetValue())
                                if not save_again:
                                    state['done'] = True
                                    press(view.buttons['close'])
                                    return
                                state['phase'] = 'reviewed'
                                # Same worker action as the file chooser after an exact native selection.
                                # The separate keyboard/NVDA harness owns physical file-picker acceptance.
                                view._inspect(root)
                            elif phase == 'reviewed':
                                if view.session.busy:
                                    schedule()
                                    return
                                check('complete pinned inventory review returns through the real worker',
                                      view.reviewed is not None and view.reviewed.directory == str(root)
                                      and view.buttons['save'].IsEnabled())
                                check('review alone has not selected an executable',
                                      local_runtime.LocalRuntimeStore().snapshot().selection is None)
                                state['phase'] = 'saved'
                                press(view.buttons['save'])
                            elif phase == 'saved':
                                if view.session.busy:
                                    schedule()
                                    return
                                current = local_runtime.LocalRuntimeStore().snapshot()
                                check('explicit native Save persists the exact reviewed manifest',
                                      current.selection == initial.selection and not current.error
                                      and 'Збережено.' in view.status.GetValue())
                                state['done'] = True
                                press(view.buttons['close'])
                                return
                            schedule()
                        except BaseException:
                            errors.append({'phase': state['phase'], 'traceback': traceback.format_exc(),
                                           'status': view.status.GetValue()[:2000],
                                           'busy': view.session.busy})
                            state['active'] = False
                            view.close()
                    timers.append(wx.CallLater(35, drive))
                    try:
                        view.show()
                    finally:
                        state['active'] = False
                        for timer in timers:
                            timer.Stop()
                    if errors:
                        raise AssertionError(json.dumps(errors, ensure_ascii=False))
                    check('native Close waited for the exact component worker',
                          state['done'] and view.session.closed and not view.session.busy and not frame.working)

                exercise(save_again=True)
                check('a fresh resolver uses the persisted choice with no explicit path',
                      runtime.resolve_ffmpeg() == root / 'ffmpeg.exe')
                from carr_library.runtime_settings import configured_voice_registry
                registry = configured_voice_registry(library)
                check('the reader registry discovers the saved Flite engine',
                      'flite' in registry.engines and registry.engines['flite'].binary == root / 'ffmpeg.exe')
                voices = registry.engines['flite'].voices()
                check('the saved real FFmpeg enumerates actual English Flite voices',
                      bool(voices) and all(voice.engine == 'flite' and voice.languages == ('en',) for voice in voices))
                result['flite_voice_ids'] = [voice.id for voice in voices]
                check('independent Windows SAPI remains registered', 'sapi5' in registry.engines)
                prepared = playback_processing.prepare_playback(
                    original, playback_processing.PlaybackControls(volume=.5),
                    library_root=library)
                check('ordinary playback processing executed the saved real FFmpeg',
                      prepared.processor.get('binary_sha256') == runtime.FFMPEG_WINDOWS_SHA256)
                check('the prepared derivative has its exact source frame mapping',
                      (wav_info(prepared.audio).frames, wav_info(prepared.audio).channels) == (8000, 2)
                      and prepared.ready() == prepared.audio)
                prepared.release()
                prepared.close()
                prepared = None
                check('real preparation released its shared resource reservation',
                      ResourceBroker.for_app(library).snapshot()['leases'] == [])
                check('real processing preserved the original recording',
                      sha256(original.read_bytes()).hexdigest() == original_sha)
                result['actual_ffmpeg_pcm'] = 'EXECUTED'

                try:
                    manifest_path.write_bytes(original_manifest + b'\n')
                    try:
                        runtime.resolve_ffmpeg()
                    except ValueError as error:
                        check('changed saved manifest refuses execution without a fallback',
                              'unavailable or changed' in str(error))
                    else:
                        raise AssertionError('A changed saved manifest was accepted.')
                    unavailable = configured_voice_registry(library)
                    check('a changed optional component leaves SAPI available and reports Flite unavailable',
                          'sapi5' in unavailable.engines and 'flite' not in unavailable.engines
                          and any(row.get('engine') == 'flite' and row.get('available') is False
                                  and 'review' in row.get('reason', '') for row in unavailable.notices))
                finally:
                    manifest_path.write_bytes(original_manifest)
                check('restoring the exact reviewed bytes restores normal resolution',
                      runtime.resolve_ffmpeg() == root / 'ffmpeg.exe')
                exercise(save_again=False)
                result['actual_wx_controls'] = 'EXECUTED'
                check('final Forget retains all exact pinned runtime assets',
                      runtime.verify_runtime(root)['archive_sha256'] == runtime.FFMPEG_ARCHIVE_SHA256)
        result['status'] = 'PASS'
    except BaseException:
        failures.append(traceback.format_exc())
        print(failures[-1], flush=True)
    finally:
        if prepared is not None:
            try:
                prepared.release()
            finally:
                prepared.close()
        if frame is not None:
            frame._closing = True
            frame.Destroy()
        write_result()
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
