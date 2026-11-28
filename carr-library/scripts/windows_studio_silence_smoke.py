"""Actual Windows Studio silence controls over a current completed PCM render.

The synthetic local input is rendered by the current production owner. No
speech quality, physical playback, NVDA or native file-picker qualification.
"""
from argparse import ArgumentParser
import faulthandler
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import socket
import struct
import sys
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from time import monotonic, sleep
import traceback
import wave


MODULES = (
    'carr_library.audio.ffmpeg', 'carr_library.audio.publishing',
    'carr_library.audio.jobs', 'carr_library.audio.models',
    'carr_library.ui.audio_studio', 'carr_library.ui.audio_silence',
    'carr_library.operations.broker', 'carr_library.research.export_file',
)


def main():
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--source', type=Path)
    mode.add_argument('--expect-installed', action='store_true')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows required.'}))
        return 77
    if args.source is not None:
        source = args.source.resolve(strict=True)
        sys.path.insert(0, str(source / 'src'))
    else:
        source = None
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    import wx
    from carr_library.application import LibraryApp
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.jobs import sha256_file
    from carr_library.audio.production import render_project
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations import ResourceBroker, ResourceRequest
    from carr_library.ui.audio_studio import StudioController, AudioStudioDialog
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui import audio_silence

    origins = {}
    for name in MODULES:
        module = importlib.import_module(name)
        path = Path(module.__file__).resolve(strict=True)
        if source is not None:
            assert path == source / 'src' / (name.replace('.', '/') + '.py'), name
        else:
            assert 'site-packages' in [part.casefold() for part in path.parts], name
        origins[name] = {'path': str(path), 'sha256': sha256(path.read_bytes()).hexdigest(),
                         'size': path.stat().st_size}

    def offline(*args, **kwargs):
        raise OSError('Network disabled during actual local silence review.')
    socket.create_connection = socket.socket.connect = socket.socket.connect_ex = offline

    checks, metrics, errors = [], {}, []
    deadline = monotonic() + 180
    faulthandler.dump_traceback_later(180, exit=True)
    gui = wx.App(False)
    frame = studio = None
    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS:', name, flush=True)
    def pump(predicate, label, seconds=20):
        end = min(deadline, monotonic() + seconds)
        while True:
            gui.Yield()
            if predicate():
                return
            if monotonic() >= end:
                raise TimeoutError(label)
            sleep(.01)
    def descendants(window):
        for child in window.GetChildren():
            yield child
            yield from descendants(child)
    def named(name):
        return next(control for control in descendants(studio.dialog) if control.GetName() == name)
    def press(button):
        assert isinstance(button, wx.Button) and button.IsEnabled()
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event)
    def criteria(visit, *, cancel=False):
        def fill():
            try:
                dialog = next(window for window in wx.GetTopLevelWindows()
                              if window.GetTitle() == 'Long-silence review criteria'
                              and window.GetParent() is studio.dialog and window.IsModal())
                fields = [control for control in descendants(dialog) if isinstance(control, wx.TextCtrl)]
                check(visit + ': native criteria expose two named bounded text fields', len(fields) == 2
                      and fields[0].GetName() == 'Sample threshold (dBFS, -192 to 0)'
                      and fields[1].GetName() == 'Minimum interval duration (seconds; greater than 0, up to one year)')
                fields[0].SetValue('-192')
                fields[1].SetValue('0.1')
                check(visit + ': actual native criteria retain selected sample values',
                      fields[0].GetValue() == '-192' and fields[1].GetValue() == '0.1')
                button_id = wx.ID_CANCEL if cancel else wx.ID_OK
                buttons = [control for control in descendants(dialog)
                           if isinstance(control, wx.Button) and control.GetId() == button_id
                           and wx.GetTopLevelParent(control) is dialog]
                assert len(buttons) == 1, 'The current criteria modal must own one exact action button.'
                press(buttons[0])
            except BaseException:
                errors.append(traceback.format_exc())
                for window in wx.GetTopLevelWindows():
                    if window.GetTitle() == 'Long-silence review criteria' and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
        wx.CallAfter(fill)
        press(named('Inspect long silence'))
        if errors:
            raise AssertionError(errors[-1])

    class Tone:
        def __init__(self):
            self.calls = 0
        def cache_identity(self, voice, **kwargs):
            return {'fixture': 'native-silence-constant-pcm-v1', 'voice': voice}
        def synthesize(self, text, output, **kwargs):
            self.calls += 1
            with wave.open(str(output), 'wb') as stream:
                stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                stream.writeframes(struct.pack('<h', 2000) * 400)
            return output

    result, temporary = None, None
    try:
        temporary = TemporaryDirectory(prefix='carr-native-silence-review-')
        root = Path(temporary.name)
        library = LibraryApp(root / 'library')
        library.create_workspace('Synthetic native silence review')
        executable = resolve_ffmpeg()
        assert executable is not None and executable.is_file()
        controller = StudioController(private_root=library.root, ffmpeg=executable)
        script = ('[output sample_rate=8000 stems=false]\n# Current source\n'
                  'Voice: Before.\n[pause 0.125]\nVoice: After.')
        controller.new(script, title='Native silence review', input_kind='script')
        controller.configure(voice='fixture:constant')
        controller.save_in_library()
        engine = Tone()
        rendered = render_project(controller.plan(), controller.output_dir,
                                  engine=engine, ffmpeg=executable)
        controller.result = rendered
        original = {path: sha256_file(path) for path in controller.output_dir.rglob('*') if path.is_file()}
        master = Path(rendered['output'])
        info = wav_info(master)
        check('current renderer produced actual bounded PCM', info.frames == 1800
              and info.rate == 8000 and info.channels == 2 and engine.calls == 2)
        broker = ResourceBroker.for_app(library.root)
        frame = DesktopFrame(library)
        frame.Show()
        gui.SetTopWindow(frame)
        studio = AudioStudioDialog(frame, controller)
        studio.dialog.Show()
        studio.notebook.SetSelection(2)
        pump(lambda: not studio.busy, 'Initial native Studio worker did not settle.')
        check('actual Studio exposes both named review actions', all(isinstance(named(name), wx.Button)
              for name in ('Inspect long silence', 'Save silence review report')))
        actual, threads, active, waiting = controller.inspect_silence, [], [], Event()
        def observed(*args, **kwargs):
            threads.append(get_ident())
            callback = kwargs.get('on_status', lambda message: None)
            def progress(message):
                callback(message)
                if message.startswith('Waiting for'):
                    waiting.set()
                if message == 'Reviewing exact PCM frames for long silence.':
                    active.append(broker.snapshot())
            kwargs['on_status'] = progress
            return actual(*args, **kwargs)
        controller.inspect_silence = observed
        criteria('criteria-cancel', cancel=True)
        check('native criteria Cancel starts no inspection', not studio.busy
              and studio._silence_review is None and threads == [])
        criteria('completed-review')
        pump(lambda: not studio.busy, 'Actual native silence review did not finish.')
        check('the existing Studio executor performed the actual review', threads
              and all(identity != get_ident() for identity in threads) and studio._silence_review is not None)
        report = studio._silence_review[-1]
        check('exact native finding uses half-open measured PCM frames',
              [(row['start_frame'], row['end_frame']) for row in report['intervals']] == [(400, 1400)])
        check('scripted pause is timing context rather than a defect verdict',
              report['assessment'] == 'review-findings-only'
              and report['intervals'][0]['context'] == 'within-scripted-pause'
              and report['intervals'][0]['scripted_pause_overlap_frames'] == 1000)
        check('native result exposes readable seconds, frames and exact source digest',
              isinstance(studio.plan_text, wx.TextCtrl) and not studio.plan_text.IsEditable()
              and '0.050000–0.175000 s' in studio.plan_text.GetValue()
              and 'frames [400, 1400)' in studio.plan_text.GetValue()
              and report['master']['sha256'] in studio.plan_text.GetValue())
        check('actual same-library reservation covers the scan', len(active) == 1
              and len(active[0]['leases']) == 1
              and active[0]['leases'][0]['request']['memory_bytes'] == 256 * 1024**2)
        check('completed review releases its existing reservation', broker.snapshot()['leases'] == [])
        destination = root / 'review.json'
        original_picker = wx.FileDialog
        class ChosenDestination(wx.FileDialog):
            def ShowModal(self):
                return wx.ID_OK
            def GetPath(self):
                return str(destination)
        wx.FileDialog = ChosenDestination
        try:
            press(named('Save silence review report'))
            pump(lambda: not studio.busy, 'Actual reviewed JSON export did not finish.')
        finally:
            wx.FileDialog = original_picker
        exported = destination.read_bytes()
        check('current approved writer saved the exact displayed review',
              sha256(exported).hexdigest() == report['review_sha256']
              and json.loads(exported.decode('utf-8'))['master']['sha256'] == sha256_file(master))
        check('native saved-report status distinguishes committed output',
              'Silence review report saved:' in studio.status.GetValue())
        check('inspection and export did not re-synthesize', engine.calls == 2)
        waiting.clear()
        with broker.reserve(ResourceRequest(cpu_slots=broker.limits.cpu_slots),
                            operation_id='native-other-operation'):
            criteria('resource-cancel')
            pump(waiting.is_set, 'The actual review did not reach shared admission.')
            press(studio.cancel_button)
            pump(lambda: not studio.busy, 'Native Cancel did not settle the admitted worker.')
            check('native Cancel keeps no partial review and preserves the other reservation',
                  studio._silence_review is None and len(broker.snapshot()['leases']) == 1
                  and 'cancel' in studio.status.GetValue().lower())
        check('native cancellation leaves all review leases released', broker.snapshot()['leases'] == [])
        check('source, completed receipts and PCM remain byte-identical',
              all(sha256_file(path) == digest for path, digest in original.items())
              and controller.script == script)
        check('review never starts playback', studio.playback.state == 'stopped')
        metrics = {'frames': info.frames, 'sample_rate': info.rate, 'channels': info.channels,
                   'master_sha256': sha256_file(master), 'review_sha256': report['review_sha256'],
                   'intervals': report['intervals'], 'report_sha256': sha256(exported).hexdigest()}
        # Direct native destruction revokes the same real waiting worker.
        waiting.clear()
        with broker.reserve(ResourceRequest(cpu_slots=broker.limits.cpu_slots),
                            operation_id='native-destroy-barrier'):
            criteria('native-destroy')
            pump(waiting.is_set, 'The destroyed-window review did not reach actual admission.')
            studio.timer.Stop()
            studio.playback_timer.Stop()
            studio.dialog.Destroy()
            pump(lambda: studio.closed and not studio.busy,
                 'The destroyed native owner did not revoke and settle its worker.')
            check('direct native Destroy revokes the request without stale widget delivery',
                  studio.cancelled.is_set() and studio._silence_request is None
                  and studio._silence_review is None and len(broker.snapshot()['leases']) == 1)
        check('native Destroy leaves no review reservation', broker.snapshot()['leases'] == [])
        result = {'schema': 'carr-native-silence-review/1', 'status': 'PASS',
            'mode': 'source' if source is not None else 'installed',
            'checks': checks, 'metrics': metrics, 'origins': origins,
            'native_controls': 'EXECUTED', 'actual_current_pcm': 'EXECUTED',
            'physical_playback': 'NOT_RUN', 'manual_nvda': 'NOT_RUN',
            'native_destination_picker': 'CONTROLLED_RESPONSE_NOT_QUALIFIED',
            'speech_quality': 'NOT_CLAIMED', 'audio_quality': 'NOT_CLAIMED'}
    except BaseException:
        errors.append(traceback.format_exc())
        result = {'schema': 'carr-native-silence-review/1', 'status': 'FAIL',
                  'checks': checks, 'metrics': metrics, 'origins': origins, 'errors': errors}
    finally:
        if studio is not None:
            studio.closed = True
            studio.cancelled.set()
            studio.executor.shutdown(wait=True, cancel_futures=True)
            for timer in (studio.timer, studio.playback_timer):
                try:
                    timer.Stop()
                except (RuntimeError, ReferenceError):
                    pass
            studio._cancel_content_request()
            getattr(studio, '_progress_unregister_player', lambda: None)()
            getattr(studio, '_save_unregister', lambda: None)()
            studio.queue_state.unregister()
            studio.playback.close()
            if studio.dialog:
                studio.dialog.Destroy()
        if frame is not None:
            frame._closing = True
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
            gui.Yield()
        if temporary is not None:
            temporary.cleanup()
        faulthandler.cancel_dump_traceback_later()
    final = {}
    for name in MODULES:
        path = Path(importlib.import_module(name).__file__).resolve(strict=True)
        final[name] = {'path': str(path), 'sha256': sha256(path.read_bytes()).hexdigest(),
                       'size': path.stat().st_size}
    if final != origins:
        result['status'] = 'FAIL'
        result.setdefault('errors', []).append('Loaded source bytes changed during the native sequence.')
    result['origins_after'] = final
    text = json.dumps(result, ensure_ascii=False, sort_keys=True) + '\n'
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open('x', encoding='utf-8', newline='\n') as stream:
            stream.write(text)
    print(text, flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
