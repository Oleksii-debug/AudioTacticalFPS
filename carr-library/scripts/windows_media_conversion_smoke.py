"""Actual installed or explicitly selected source wx + local FFmpeg media workflow.

No microphone, private recording, network, physical playback or NVDA is used.
The final close test blocks only a public presentation callback before work;
actual process ownership and complete audio bytes have separate strict suites.
"""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback
import wave


NATIVE_FORMATS = ('flac', 'wav', 'mp3', 'opus', 'm4a')


def make_video_fixture(ffmpeg, root):
    first, second = root / 'first.wav', root / 'second.wav'
    expected = struct.pack('<h', -2000) * 6000
    for path, pcm in ((first, struct.pack('<h', 1000) * 3000), (second, expected)):
        with wave.open(str(path), 'wb') as output:
            output.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            output.writeframes(pcm)
    original = root / 'Відео дві доріжки Ω.mkv'
    subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-xerror', '-n',
                    '-f', 'lavfi', '-i', 'color=c=black:s=32x32:r=20:d=0.25',
                    '-i', str(first), '-i', str(second), '-map', '0:v:0',
                    '-map', '1:a:0', '-map', '2:a:0', '-c:v', 'ffv1', '-c:a', 'pcm_s16le',
                    '-metadata:s:a:0', 'title=Перша Ω', '-metadata:s:a:1', 'title=Друга Ω',
                    '-metadata:s:a:0', 'language=eng', '-metadata:s:a:1', 'language=ukr',
                    str(original)], check=True, capture_output=True, timeout=20)
    return original, expected


def decode_pcm(ffmpeg, path, stream='0:a:0'):
    return subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-xerror', '-i', str(path),
                           '-map', stream, '-f', 's16le', '-c:a', 'pcm_s16le', 'pipe:1'],
                          check=True, capture_output=True, timeout=20).stdout


def make_stereo_fixture(root):
    """Distinct, nonconstant signed channel samples detect swaps and downmixing."""
    original = root / 'Стерео Ω.wav'
    expected = b''.join(struct.pack('<hh', (i % 257) * 31 - 4000,
                                   7000 - (i % 113) * 79) for i in range(6000))
    with wave.open(str(original), 'wb') as output:
        output.setparams((2, 2, 24000, 0, 'NONE', 'not compressed'))
        output.writeframes(expected)
    return original, expected


def run_native(source=None, output_format='flac', video=False, stereo=False, ui_language='en'):
    if ui_language not in ('en', 'uk'):
        raise ValueError('Unsupported native smoke interface language.')
    # Independent expected captions: do not derive expected UK values from
    # the production translation dictionary under test.
    if ui_language == 'uk':
        dialog_title = 'Перетворення аудіо й відео'
        dialog_name = 'Робоче середовище підготовленого перетворення медіа'
        field_names = ('Вихідний аудіоформат', 'Частота дискретизації виходу, Гц',
                       'Вихідні канали', 'Розрядність PCM без втрат',
                       'Бітрейт стиснення, кбіт/с', 'Мітка назви вихідного файла',
                       'Мітка виконавця вихідного файла', 'Мітка альбому вихідного файла')
        status_name = 'Стан перетворення медіа й перебіг обробки файлів'
        prepared_status = 'Підготовлені оригінали й параметри зафіксовано.'
        verified_status = 'Перевірено 1/1 результатів'
        close_name = 'Закрити'
    else:
        dialog_title = 'Audio and video conversion'
        dialog_name = 'Prepared media conversion workspace'
        field_names = ('Output audio format', 'Output sample rate, Hz',
                       'Output channels', 'Lossless PCM bit depth',
                       'Compressed bitrate, kbit/s', 'Output title tag',
                       'Output artist tag', 'Output album tag')
        status_name = 'Media conversion status and file progress'
        prepared_status = 'Prepared originals and settings are frozen.'
        verified_status = 'Verified 1/1 outputs'
        close_name = 'Close'
    # Each expectation is keyed by the semantic control, not an unordered
    # set. A swapped caption or mnemonic must fail even if all names survive.
    field_keys = ('format', 'sample_rate', 'channels', 'pcm_bits',
                  'bitrate_kbps', 'title', 'artist', 'album')
    expected_fields = dict(zip(field_keys, field_names))
    button_contract = (
        ("files", "Add files", "Додати файли", "f"),
        ("folder", "Add folder", "Додати папку", ""),
        ("remove", "Remove input", "Видалити вхідний файл", ""),
        ("runtime", "Choose installed FFmpeg", "Вибрати встановлений FFmpeg", ""),
        ("inspect", "Inspect streams", "Перевірити потоки", "i"),
        ("apply", "Apply to selected input", "Застосувати до вибраного файла", "a"),
        ("all_single", "Apply to all single-track inputs", "Застосувати до всіх файлів з одним аудіопотоком", ""),
        ("preset_load", "Use saved preset", "Використати збережений профіль", ""),
        ("preset_save", "Save named preset", "Зберегти іменований профіль", ""),
        ("new", "New job", "Нове завдання", "n"),
        ("refresh", "Refresh saved jobs", "Оновити збережені завдання", "j"),
        ("load", "Review saved job", "Переглянути збережене завдання", ""),
        ("prepare", "Prepare retained originals", "Підготувати збережені оригінали", "p"),
        ("start", "Start or resume", "Запустити або продовжити", "s"),
        ("pause", "Pause", "Призупинити", "u"),
        ("stop", "Stop", "Зупинити", "t"),
        ("verify", "Verify outputs", "Перевірити вихідні файли", "v"),
        ("export", "Export new folder", "Експортувати в нову папку", "e"),
        ("close", "Close", "Закрити", "c"),
    )
    other_contract = (
        ("title", "Job title", "Назва завдання"),
        ("runtime", "Selected installed FFmpeg; empty uses the current local runtime", "Вибраний установлений FFmpeg; порожнє поле означає поточний локальний рушій"),
        ("identity", "Prepared processor identity; Resume requires the same bytes", "Ідентичність підготовленого рушія; продовження потребує тих самих байтів"),
        ("frozen_allowance", "Exact prepared resource allowance", "Точні підготовлені ліміти ресурсів"),
        ("source_list", "Selected media inputs and explicit stream choices", "Вибрані медіафайли й явно визначені потоки"),
        ("stream", "Explicit audio stream; video streams cannot be selected", "Явно вибраний аудіопотік; відеопотоки вибирати не можна"),
        ("preset_list", "Saved named media conversion presets", "Збережені іменовані профілі перетворення медіа"),
        ("disk", "Job disk allowance, MiB", "Ліміт диска для завдання, МіБ"),
        ("timeout", "Per-item encode and verification time, seconds", "Час кодування й перевірки одного файла, секунди"),
        ("threads", "FFmpeg worker threads", "Робочі потоки FFmpeg"),
        ("jobs_list", "Saved prepared media conversion jobs", "Збережені підготовлені завдання перетворення медіа"),
        ("outputs", "Verified converted audio output files", "Перевірені вихідні аудіофайли"),
        ("status", "Media conversion status and file progress", "Стан перетворення медіа й перебіг обробки файлів"),
    )
    language_index = 2 if ui_language == 'uk' else 1
    if output_format not in NATIVE_FORMATS:
        raise ValueError('Unsupported native smoke format.')
    if video and output_format != 'flac':
        raise ValueError('The video signal-identity probe requires the FLAC profile.')
    if stereo and (video or output_format not in ('flac', 'wav')):
        raise ValueError('The stereo signal-identity probe requires WAV or FLAC, without video.')
    channels = 2 if stereo else 1
    rate = 48000 if output_format == 'opus' else 24000
    lossless = output_format in ('flac', 'wav')
    bits = 24 if lossless else 16
    codec = {'flac': 'flac', 'wav': 'pcm_s24le', 'mp3': 'mp3',
             'opus': 'opus', 'm4a': 'aac'}[output_format]
    expected_frames = 6000 * rate // 24000
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    import wx
    from carr_library.application import LibraryApp
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits
    from carr_library.ui import media_conversion as ui

    checks, errors, timers = [], [], []
    settled = Event()
    def watchdog():
        if not settled.wait(120):
            print('FAIL: native media conversion exceeded the watchdog', flush=True)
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
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    check('actual Windows wx controls', wx.Platform == '__WXMSW__')
    if source is None:
        check('media UI comes from the installed package',
              'site-packages' in [part.casefold() for part in Path(ui.__file__).parts])
    else:
        import carr_library
        from carr_library.audio import media_conversion as core
        check('media UI and conversion core come from the explicit source checkout',
              all(Path(module.__file__).resolve().is_relative_to(source)
                  for module in (carr_library, ui, core)))
        check('application and service are the selected source implementations',
              LibraryApp.__module__ == 'carr_library.application'
              and MediaConversionService is core.MediaConversionService
              and Path(sys.modules[LibraryApp.__module__].__file__).resolve().is_relative_to(source))

    with TemporaryDirectory(prefix='carr-native-media-') as temporary:
        root = Path(temporary).resolve()
        ffmpeg = resolve_ffmpeg()
        if video:
            original, expected_pcm = make_video_fixture(ffmpeg, root)
            check('fixture has two independently distinguishable audio signals',
                  decode_pcm(ffmpeg, original, '0:1') == struct.pack('<h', 1000) * 3000
                  and decode_pcm(ffmpeg, original, '0:2') == expected_pcm)
        elif stereo:
            original, expected_pcm = make_stereo_fixture(root)
            check('stereo fixture contains distinct nonconstant interleaved channel samples',
                  decode_pcm(ffmpeg, original) == expected_pcm
                  and len(expected_pcm) == 6000 * 4
                  and len(set(struct.iter_unpack('<hh', expected_pcm))) > 1
                  and all(left != right for left, right in list(struct.iter_unpack('<hh', expected_pcm))[:8]))
        else:
            original = root / 'Незмінний оригінал Ω.wav'
            with wave.open(str(original), 'wb') as output:
                output.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
                output.writeframes(struct.pack('<h', 1000) * 6000)
        original_bytes = original.read_bytes()
        library = LibraryApp(root / 'library')
        library.create_workspace('Synthetic native media')
        broker = ResourceBroker.for_app(library.root, limits=ResourceLimits(cpu_slots=2,
            memory_bytes=1024**3, disk_bytes=128 * 1024**2, min_free_disk_bytes=0))
        service = MediaConversionService(library.root, ffmpeg=ffmpeg, broker=broker)
        frame = wx.Frame(None, title='Synthetic native media workflow')
        frame.library, frame.cancel_event = library, Event()
        frame.ui_language = ui_language
        frame.working = frame._closing = False
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='native-media')
        release, waiting, acknowledged = Event(), Event(), Event()
        native_inspect = service.inspect
        calls = [0]
        def inspected(paths, **options):
            calls[0] += 1
            if calls[0] == 2:
                waiting.set()
                while not release.wait(.01):
                    if options['cancelled']():
                        acknowledged.set()
                        raise InterruptedError('Synthetic presentation stop acknowledged.')
                if options['cancelled']():
                    acknowledged.set()
                    raise InterruptedError('Synthetic presentation stop acknowledged.')
            return native_inspect(paths, **options)
        service.inspect = inspected
        def run_job(title, operation, *, done, failed, **options):
            if frame.working:
                return False
            frame.working = True
            frame.cancel_event.clear()
            future = executor.submit(operation)
            def finished(completed):
                def apply():
                    frame.working = False
                    try:
                        result = completed.result()
                    except Exception as error:
                        failed(error)
                    else:
                        done(result)
                wx.CallAfter(apply)
            future.add_done_callback(finished)
        frame.run_job = run_job
        app.SetTopWindow(frame)
        frame.Show()
        state = {'phase': 0, 'active': True, 'view': None, 'complete': False, 'output': None}
        deadline = monotonic() + 105
        def press(view, name):
            button = view.buttons[name]
            check('enabled named media button: ' + name,
                  isinstance(button, wx.Button) and button.IsEnabled() and bool(button.GetName()))
            event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
            event.SetEventObject(button)
            check('native media command dispatch: ' + name, button.GetEventHandler().ProcessEvent(event))
        def schedule():
            timers.append(wx.CallLater(25, poll))
        def poll():
            if not state['active']:
                return
            view = state['view']
            try:
                if monotonic() >= deadline:
                    raise TimeoutError('Native media flow did not finish within its bound.')
                if state['phase'] == 5:
                    if not waiting.is_set():
                        schedule()
                        return
                    press(view, 'close')
                    check('closing retains native controls until the active operation settles',
                          view.session.close_requested and view.session.busy
                          and not view.session.closed and view.dialog.IsModal())
                    release.set()
                    state['complete'] = True
                    return
                if view.session.busy:
                    schedule()
                    return
                if state['phase'] == 0:
                    check('owned real media modal',
                          view.dialog.GetParent() is frame and view.dialog.IsModal()
                          and view.dialog.GetName() == dialog_name
                          and view.dialog.GetTitle() == dialog_title)
                    # Preserve the existing CI receipt contract as a real check;
                    # exact identity is additionally required below.
                    check('all eight output settings have distinct localized accessible names',
                          len(view.fields) == 8 and
                          {control.GetName() for control in view.fields.values()} == set(field_names))
                    check('all eight output settings have exact localized names by field identity',
                          {name: control.GetName() for name, control in view.fields.items()}
                          == expected_fields)
                    check('all nineteen native media buttons have exact localized names by action',
                          {name: control.GetName() for name, control in view.buttons.items()}
                          == {row[0]: row[language_index] for row in button_contract})
                    check('all thirteen other controls have exact localized names by identity',
                          all(getattr(view, row[0]).GetName() == row[language_index]
                              for row in other_contract))
                    check('localized status and close controls retain accessible names',
                          view.status.GetName() == status_name
                          and view.buttons['close'].GetName() == close_name)
                    check('actual typed audio choices and bitrate spin',
                          all(isinstance(view.fields[name], wx.Choice) for name in ui._CHOICES)
                          and isinstance(view.fields['bitrate_kbps'], wx.SpinCtrl)
                          and isinstance(view.timeout, wx.SpinCtrlDouble))
                    keys = {name: button.GetLabel().split('&', 1)[1][0].casefold()
                            if '&' in button.GetLabel() else ''
                            for name, button in view.buttons.items()}
                    check('distinct native media action mnemonics',
                          keys == {row[0]: row[3] for row in button_contract}
                          and len(set(key for key in keys.values() if key)) == 12)
                    view.add_paths((original,))
                    view.title.ChangeValue('Конвертація Україна Ω')
                    view.disk.SetValue(32)
                    state['phase'] = 1
                    press(view, 'inspect')
                elif state['phase'] == 1:
                    check('actual FFprobe inspection retains Unicode original',
                          len(view.setup.inspections) == 1 and
                          Path(view.setup.inspections[0].path).name == original.name and
                          view.setup.inspections[0].streams[0].sample_rate == 24000)
                    check('inspection does not silently prepare or start', not service.jobs())
                    if video:
                        streams = view.setup.inspections[0].streams
                        check('only the two audio tracks are selectable; video index zero is excluded',
                              [stream.index for stream in streams] == [1, 2]
                              and view.stream.GetCount() == 2)
                        check('audio track titles and languages are retained in native choices',
                              'Перша Ω' in view.stream.GetString(0) and 'eng' in view.stream.GetString(0)
                              and 'Друга Ω' in view.stream.GetString(1) and 'ukr' in view.stream.GetString(1))
                        check('multi-track input has no implicit choice or prepare admission',
                              view.stream.GetSelection() == -1 and not view.setup.choices
                              and not view.buttons['prepare'].IsEnabled()
                              and not view.buttons['all_single'].IsEnabled())
                        press(view, 'apply')
                        check('applying without a selected audio track cannot prepare a job',
                              not view.setup.choices and not view.buttons['prepare'].IsEnabled()
                              and not service.jobs())
                        view.stream.SetSelection(1)
                    view.fields['format'].SetSelection(ui._CHOICES['format'].index(output_format))
                    view.fields['pcm_bits'].SetSelection(ui._CHOICES['pcm_bits'].index(bits))
                    view.fields['sample_rate'].SetSelection(ui._CHOICES['sample_rate'].index(rate))
                    view.fields['channels'].SetSelection(ui._CHOICES['channels'].index(channels))
                    if not lossless:
                        view.fields['bitrate_kbps'].SetValue(128)
                    view.fields['title'].ChangeValue('Результат Україна Ω')
                    press(view, 'apply')
                    preset = view.setup.frozen_choices()[0].preset
                    check('native choices become the exact typed ' + output_format + ' request',
                          (preset.format, preset.pcm_bits, preset.sample_rate, preset.channels)
                          == (output_format, bits, rate, channels)
                          and (lossless or preset.bitrate_kbps == 128)
                          and preset.title == 'Результат Україна Ω')
                    if video:
                        check('explicit second audio track is frozen by absolute stream index',
                              view.setup.frozen_choices()[0].stream_index == 2)
                    state['phase'] = 2
                    press(view, 'prepare')
                elif state['phase'] == 2:
                    check('Prepare retains sources and freezes all output controls without conversion',
                          view.current_job is not None and service.jobs()[0]['status'] == 'prepared'
                          and all(not control.IsEnabled() for control in view.fields.values())
                          and not view.buttons['prepare'].IsEnabled() and view.buttons['start'].IsEnabled())
                    check('prepared status is in the selected interface language',
                          view.status.GetValue().startswith(prepared_status))
                    check('prepared title and source preserve exact Unicode',
                          view.title.GetValue() == 'Конвертація Україна Ω'
                          and original.name in view.source_list.GetString(0))
                    if video:
                        check('prepared definition and locked native choice retain second soundtrack',
                              view.definition['inputs'][0]['stream_index'] == 2
                              and view.stream.GetSelection() == 1 and not view.stream.IsEnabled())
                    state['phase'] = 3
                    press(view, 'start')
                elif state['phase'] == 3:
                    check('actual FFmpeg conversion and complete decode accepted one output',
                          view.summary is not None and view.summary['status'] == 'complete'
                          and view.summary['completed'] == 1
                          and len(view.summary['outputs']) == 1
                          and view.buttons['export'].IsEnabled())
                    row = view.summary['outputs'][0]
                    check('verified output codec, sample rate, channels and depth match native selection',
                          (row['codec'], row['sample_rate'], row['channels'], row['pcm_bits'])
                          == (codec, rate, channels, bits if lossless else 0))
                    # Lossy codecs can have encoder/decoder padding; dedicated
                    # codec suites qualify presentation duration separately.
                    check('verified output contains decoded frames; lossless extent is exact',
                          row['decoded_frames'] > 0
                          and (not lossless or row['decoded_frames'] == expected_frames))
                    check('original bytes stay unchanged and native resources are quiescent',
                          original.read_bytes() == original_bytes and not broker.snapshot()['leases'])
                    state['output'] = dict(row)
                    state['phase'] = 4
                    press(view, 'verify')
                elif state['phase'] == 4:
                    check('native Verify reopens the exact saved output without changing its receipt',
                          view.summary is not None and view.summary['status'] == 'complete'
                          and view.summary['outputs'] == [state['output']]
                          and view.outputs.GetCount() == 1
                          and original.read_bytes() == original_bytes
                          and not broker.snapshot()['leases'])
                    check('verified status is in the selected interface language',
                          view.status.GetValue().startswith(verified_status))
                    # Inject a refusal at the existing native dispatch boundary,
                    # not a failure of FFmpeg or a second media implementation.
                    previous = view.summary
                    previous_label = view.outputs.GetString(0)
                    native_dispatch = frame.run_job
                    refused = []
                    def refuse(title, operation, **options):
                        refused.append(title)
                        return False
                    frame.run_job = refuse
                    try:
                        for action in ('start', 'verify'):
                            press(view, action)
                            check('refused native ' + action + ' retains last verified output',
                                  view.summary is previous
                                  and view.outputs.GetCount() == 1
                                  and view.outputs.GetString(0) == previous_label
                                  and view.buttons['export'].IsEnabled()
                                  and not view.session.busy and not frame.working)
                        check('both native dispatch refusals leave receipt and source unchanged',
                              len(refused) == 2 and service.verify(view.current_job)['outputs']
                              == [state['output']] and original.read_bytes() == original_bytes)
                    finally:
                        frame.run_job = native_dispatch
                    identity = view.current_job
                    if video:
                        exported = service.export(identity, root / 'Витяг Ω')
                        check('exported FLAC contains exactly the selected second soundtrack samples',
                              decode_pcm(ffmpeg, exported / state['output']['path']) == expected_pcm
                              and state['output']['decoded_frames'] == 6000
                              and original.read_bytes() == original_bytes)
                    if stereo:
                        exported = service.export(identity, root / 'Стерео експорт Ω')
                        check('exported lossless stereo preserves every interleaved signed sample',
                              decode_pcm(ffmpeg, exported / state['output']['path']) == expected_pcm
                              and state['output']['decoded_frames'] == 6000
                              and state['output']['channels'] == 2
                              and original.read_bytes() == original_bytes)
                    press(view, 'new')
                    check('New unlocks controls without changing the saved complete job',
                          view.current_job is None and all(control.IsEnabled() for control in view.fields.values())
                          and service.verify(identity)['completed'] == 1)
                    view.add_paths((original,))
                    state['phase'] = 5
                    press(view, 'inspect')
                schedule()
            except Exception:
                errors.append(traceback.format_exc())
                state['active'] = False
                release.set()
                view.session.cancel.set()
                if view.dialog.IsModal():
                    view.dialog.EndModal(wx.ID_CANCEL)
        def ready(view):
            state['view'] = view
            schedule()
        try:
            ui.show_media_conversion(frame, service=service, on_ready=ready)
            check('close completed only after operation cancellation was acknowledged',
                  state['complete'] and acknowledged.is_set())
            if errors:
                raise AssertionError('\n'.join(errors))
        finally:
            state['active'] = False
            release.set()
            frame.cancel_event.set()
            if state['view'] is not None:
                state['view'].session.closed = True
                state['view'].session.cancel.set()
            for timer in timers:
                timer.Stop()
            executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
            app.ProcessPendingEvents()
            loop.ProcessIdle()
            settled.set()
    return dict(status='PASS', checks=checks, actual_ffmpeg='PASS', physical_audio='NOT_RUN',
                nvda='NOT_RUN', physical_keyboard='NOT_RUN', uia_msaa='NOT_RUN',
                ui_language=ui_language,
                execution_mode='installed' if source is None else 'source',
                output_format=output_format, output=state['output'],
                input_kind=('two-audio-track-video' if video else
                            'stereo-wav' if stereo else 'single-track-wav'),
                selected_stream_index=2 if video else 0,
                exact_selected_signal='PASS' if video or stereo else 'NOT_APPLICABLE',
                expected_source_frames_at_output_rate=expected_frames,
                exact_lossless_frames='PASS' if lossless else 'NOT_APPLICABLE',
                scope='Actual Windows media controls, synthetic PCM conversion and lifecycle.')


def main():
    parser = ArgumentParser()
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--ui-language', choices=('en', 'uk'), default='en',
                        help='Isolated frame interface language; no saved preference is changed.')
    parser.add_argument('--format', choices=NATIVE_FORMATS, default='flac',
                        help='Existing output profile for this isolated native round trip.')
    parser.add_argument('--video', action='store_true',
                        help='Use a synthetic video with two distinguishable audio tracks (FLAC only).')
    parser.add_argument('--stereo', action='store_true',
                        help='Use distinguishable left/right samples (WAV or FLAC only).')
    parser.add_argument('--source', type=Path,
                        help='Explicit carr-library checkout; the default tests the installed package.')
    options = parser.parse_args()
    if not options.native or os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Actual Windows native mode is required.'}))
        return 77
    source = None
    if options.source is not None:
        source = (options.source.resolve() / 'src').resolve()
        if not (source / 'carr_library' / 'audio' / 'media_conversion.py').is_file():
            parser.error('--source must name the carr-library checkout.')
        sys.path.insert(0, str(source))
    try:
        result = run_native(source, options.format, options.video, options.stereo,
                            options.ui_language)
    except Exception:
        result = {'status': 'FAIL', 'error': traceback.format_exc(),
                  'physical_audio': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN',
                  'uia_msaa': 'NOT_RUN', 'ui_language': options.ui_language}
    if options.output is not None:
        options.output.parent.mkdir(parents=True, exist_ok=True)
        options.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    # Keep JSON lossless on legacy Windows pipes even under Python -I.
    print(json.dumps(result, ensure_ascii=True), flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
