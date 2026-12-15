"""Actual native UI continuation of #3717, on the very same recording.
Fixture/preset selection and service export are explicit harness boundaries.
No physical hearing, manual NVDA, system file picker or final installation claim.
"""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
from time import monotonic

spec = importlib.util.spec_from_file_location('res08_combined', Path(__file__).with_name('windows_res08_combined_route.py'))
combined = importlib.util.module_from_spec(spec)
spec.loader.exec_module(combined)
helper, require, digest, pcm = combined.helper, combined.require, combined.digest, combined.pcm

MEDIA = {
    'en': dict(inspect='Inspect streams', apply='Apply to selected input',
        prepare='Prepare retained originals', start='Start or resume', verify='Verify outputs',
        new='New job', refresh='Refresh saved jobs', load='Review saved job', close='Close'),
    'uk': dict(inspect='Перевірити потоки', apply='Застосувати до вибраного файла',
        prepare='Підготувати збережені оригінали', start='Запустити або продовжити',
        verify='Перевірити вихідні файли', new='Нове завдання', refresh='Оновити збережені завдання',
        load='Переглянути збережене завдання', close='Закрити')}
KEYS = dict(inspect='I', apply='A', prepare='P', start='S', verify='V', new='N', refresh='J', close='C')
ORDER = ('inspect', 'apply', 'prepare', 'start', 'verify', 'new', 'refresh', 'load', 'verify', 'close')


def extra_route(private, events, nvda, native, report, *, support):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.player import WavePlayer
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui import media_conversion as ui
    from carr_library.ui.playback_controls import PlaybackControlsDialog, PlaybackWorkspace

    result = report['same_recording_ui'] = dict(status='IN_PROGRESS', actions=[],
        fixture_and_preset_selection='HARNESS', export_destination='SERVICE',
        system_file_pickers='NOT_RUN', manual_nvda='NOT_RUN',
        physical_keyboard='NOT_RUN', physical_hearing='NOT_RUN')
    original = private / 'Україна — player tone reference.wav'
    directory = Path(report['output_directory'])
    source_pcm = pcm(original)
    require(source_pcm == tuple(report['combined_route']['source_pcm'])
            and digest(original) == report['player_source']['sha256'], 'Wrong source recording.')
    language, pid = report['ui_language'], os.getpid()
    gui = wx.GetApp() or wx.App(False)
    gui.SetExitOnFrameDelete(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    deadline = monotonic() + 180
    failures = []
    frame = player = window = None
    prepared_paths = []
    library = LibraryApp(private / 'same-recording-ui-library')
    workspace_id = library.create_workspace('Synthetic native same-recording UI')
    ffmpeg = resolve_ffmpeg()
    require(ffmpeg is not None, 'Pinned local FFmpeg required.')
    broker = ResourceBroker.for_app(library.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=32*1024**2))
    service = MediaConversionService(library.root, ffmpeg=ffmpeg, broker=broker)

    def pump(predicate, seconds=10):
        end = min(deadline, monotonic() + seconds)
        while monotonic() < end:
            gui.Yield()
            require(nvda.poll() is None, 'Owned NVDA stopped.')
            if predicate():
                return True
            wx.MilliSleep(20)
        return False

    def focused(control):
        current = wx.Window.FindFocus()
        while current is not None:
            if current == control:
                return True
            current = current.GetParent()
        return False

    def owned(dialog):
        hwnd = int(native.GetForegroundWindow() or 0)
        return hwnd == dialog.GetHandle() and support.window_pid(native, hwnd) == pid

    def button(dialog, control, name, stage, key, *, provider=None, activate=True):
        caption = control.GetLabel().replace('&', '')
        if provider is None:
            expected = (name, name + ' (' + KEYS[key] + ')') if language == 'uk' and key in KEYS else (name,)
            require(caption in expected, 'Unexpected localized native caption: ' + key)
        else:
            require(caption == provider, 'Unexpected player caption: ' + key)
        require(control.GetName() == name and control.IsEnabled(), 'Wrong/disabled action: ' + key)
        rows = support.read_events(events)
        after = rows[-1]['sequence'] if rows else 0
        control.SetFocus()
        require(pump(lambda: owned(dialog) and focused(control)), 'Owned native focus absent: ' + key)
        speech = None
        def announced():
            nonlocal speech
            for expected_name in dict.fromkeys((caption, name)):
                speech = support.spoken(support.read_events(events), after, pid, text=name, name=expected_name)
                if speech is not None:
                    return True
            return False
        require(pump(announced), 'Fresh actual NVDA speech absent: ' + key)
        require(owned(dialog) and focused(control), 'Focus changed before input.')
        result['actions'].append(dict(stage=stage, action=key, caption=name, native_caption=caption,
            after=after, speech_sequence=speech['sequence'], focus=speech['focus'], text=speech['text'],
            owned_window=int(dialog.GetHandle()), keyboard='PENDING'))
        if activate:
            dispatch = []
            def observed(event):
                dispatch.append(event.GetId())
                event.Skip()
            control.Bind(wx.EVT_BUTTON, observed)
            try:
                require(simulator.Char(wx.WXK_SPACE), 'Actual Space key refused: ' + key)
                require(pump(lambda: bool(dispatch)), 'Actual button event did not arrive: ' + key)
                require(dispatch == [control.GetId()], 'Wrong or repeated native button dispatch: ' + key)
                result['actions'][-1]['keyboard'] = 'SPACE'
                result['actions'][-1]['dispatch'] = 'EVT_BUTTON'
            finally:
                control.Unbind(wx.EVT_BUTTON, handler=observed)

    def idle(view, predicate):
        require(pump(lambda: not view.session.busy and not frame.working and predicate(), 35),
                'Native conversion did not settle: ' + view.status.GetValue())

    try:
        frame = DesktopFrame(library, ui_language=language)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame.choice.SetFocus()
        require(pump(lambda: frame.active is not None and frame.active[0] == workspace_id
                     and not frame.working), 'Native desktop did not open its isolated library.')

        def media(view):
            try:
                require(view.dialog.IsModal() and not frame.IsEnabled(), 'Media modal not owned.')
                idle(view, lambda: True)
                view.add_paths((original,))
                view.title.ChangeValue('RES-08 same recording')
                view.disk.SetValue(64)
                view.timeout.SetValue(90)
                view.threads.SetValue(2)
                def act(key):
                    button(view.dialog, view.buttons[key], MEDIA[language][key], 'converter', key)
                act('inspect')
                idle(view, lambda: len(view.setup.inspections) == 1)
                require(len(view.setup.inspections[0].streams) == 1 and not service.jobs(), 'Wrong inspection.')
                for key, value in (('format', 'wav'), ('pcm_bits', 16), ('sample_rate', 24000), ('channels', 1)):
                    view.fields[key].SetSelection(ui._CHOICES[key].index(value))
                act('apply')
                idle(view, lambda: bool(view.setup.choices))
                preset = view.setup.frozen_choices()[0].preset
                require((preset.format, preset.pcm_bits, preset.sample_rate, preset.channels)
                        == ('wav', 16, 24000, 1), 'Wrong frozen native preset.')
                act('prepare')
                idle(view, lambda: view.current_job is not None)
                job = view.current_job
                require(service.jobs()[0]['status'] == 'prepared' and not view.buttons['prepare'].IsEnabled(),
                        'Prepare was not separate from Start.')
                act('start')
                idle(view, lambda: view.summary is not None and view.summary['status'] == 'complete')
                first = view.summary
                require(first['completed'] == first['total'] == 1, 'Native Start did not publish one output.')
                act('verify')
                idle(view, lambda: view.summary == first and view.outputs.GetCount() == 1)
                act('new')
                idle(view, lambda: view.current_job is None)
                act('refresh')
                idle(view, lambda: any(row['id'] == job for row in view.rows))
                view.jobs_list.SetSelection(next(i for i, row in enumerate(view.rows) if row['id'] == job))
                view.controls()
                act('load')
                idle(view, lambda: view.current_job == job)
                act('verify')
                idle(view, lambda: view.summary == first and view.outputs.GetCount() == 1)
                require(view.buttons['export'].IsEnabled() and not broker.snapshot()['leases'],
                        'Reopened native job is not verified/exportable.')
                result.update(job=job, job_receipt=first, native_review='PASS')
                act('close')
            except BaseException:
                import traceback
                failures.append(traceback.format_exc())
                view.close()
        ui.show_media_conversion(frame, service=service, on_ready=media)
        require(not failures, '\n'.join(failures))
        require(frame.IsEnabled() and result.get('native_review') == 'PASS', 'Native media Close failed.')
        row = result['job_receipt']['outputs'][0]
        exported_dir = service.export(result['job'], private / 'Експорт UI Ω')
        exported = exported_dir / Path(row['path']).name
        require(digest(exported) == row['sha256'] and pcm(exported) == source_pcm,
                'Actual UI conversion changed original PCM.')
        reopened = MediaConversionService(library.root, ffmpeg=ffmpeg, broker=broker)
        require(reopened.verify(result['job']) == result['job_receipt'], 'New service could not reopen UI job.')
        shutil.copyfile(exported, directory / 'ui-converted-reopened.wav')
        shutil.copyfile(exported_dir / 'media-export.json', directory / 'ui-converted-export.json')
        result.update(export_sha256=digest(exported), pcm=list(pcm(exported)),
            export_manifest_sha256=digest(directory / 'ui-converted-export.json'))
        endpoint = report['selected_render_endpoint']['endpoint_id']
        binding = helper.observe_player_device(endpoint)
        require(binding == report['player_device_binding']['after'], 'Owned endpoint changed before reopen.')
        player = WavePlayer()
        require(player.native is not None, 'Actual reopened WinMM required.')
        player.set_playlist([exported])
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix='res08-ui-reopen') as executor:
            workspace = PlaybackWorkspace(player, exported, library_root=library.root, ffmpeg=ffmpeg,
                                          device_id=binding['selected']['index'])
            window = PlaybackControlsDialog(frame, workspace, executor=executor, language=language)
            def play_reopened():
                try:
                    require(window.dialog.IsModal() and not frame.IsEnabled(), 'Reopened modal not owned.')
                    def act(key, activate=True):
                        name, caption = helper.LABELS[language][key]
                        button(window.dialog, window.buttons[key], name, 'reopened_player', key,
                               provider=caption, activate=activate)
                    act('prepare')
                    require(pump(lambda: not window.busy and workspace.selection is not None, 35),
                            'Reopened native Prepare failed: ' + window.status.GetValue())
                    prepared = workspace.selection.prepared
                    prepared_paths.append(prepared.audio)
                    info = wav_info(prepared.audio)
                    require((info.frames, info.rate, info.channels) == (1440000, 24000, 2)
                            and prepared.source_sha256 == row['sha256'] and prepared.controls.speed == 1.0,
                            'Reopened prepared PCM is not exact.')
                    shutil.copyfile(prepared.audio, directory / 'ui-reopened-prepared.wav')
                    result['prepared_sha256'] = digest(prepared.audio)
                    act('play', activate=False)
                    capture = support.create_render_capture(report['nvda_runtime'], directory / 'ui-reopened-output.wav')
                    try:
                        with capture:
                            require(owned(window.dialog) and focused(window.buttons['play'])
                                    and simulator.Char(wx.WXK_SPACE), 'Reopened Play input refused.')
                            result['actions'][-1]['keyboard'] = 'SPACE'
                            require(pump(lambda: player.status().state == 'playing'), 'Reopened UI Play failed.')
                            started = player.status()
                            require(started.device_id == binding['selected']['index']
                                    and started.device_name == binding['selected']['name'], 'Wrong endpoint.')
                            result['started'] = started.to_dict()
                            end = monotonic() + 9
                            def playing():
                                require(player.status().state == 'playing', 'Reopened playback stopped early.')
                                return monotonic() >= end
                            require(pump(playing, 10), 'Reopened audio observation expired.')
                    finally:
                        result['capture'] = capture.evidence()
                    samples, rate, descriptor = helper.captured_mono(capture.path, support)
                    proof = helper.match_tone_sequence(samples, rate, speed=1.0)
                    proof.update(captured_format=descriptor, wav_sha256=digest(capture.path), endpoint_id=endpoint)
                    result['signal_match'] = proof
                    act('stop')
                    require(pump(lambda: player.status().state == 'stopped'), 'Reopened UI Stop failed.')
                    require(owned(window.dialog) and simulator.Char(wx.WXK_ESCAPE), 'Actual Escape refused.')
                    result['escape_accepted'] = True
                except BaseException:
                    import traceback
                    failures.append(traceback.format_exc())
                    window.close()
            wx.CallLater(250, play_reopened)
            window.show()
            require(not failures, '\n'.join(failures))
            require(window.closed and workspace.closed and frame.IsEnabled()
                    and player.playlist == (exported.resolve(),) and player.status().state == 'stopped'
                    and len(prepared_paths) == 1 and not prepared_paths[0].exists(),
                    'Reopened UI did not restore parent/queue and remove private PCM.')
        require(helper.observe_player_device(endpoint) == binding
                and digest(original) == report['player_source']['sha256']
                and digest(exported) == row['sha256'] and not broker.snapshot()['leases'],
                'Endpoint, original, exported file or leases changed.')
        result.update(status='PASS', queue_restored=True, binding=binding,
            module_sha256=support.module_origins(report['mode'], required_modules=(
                'carr_library.ui.media_conversion', 'carr_library.ui.transcription_dialog',
                'carr_library.ui.desktop_app', 'carr_library.audio.media_conversion',
                'carr_library.ui.playback_controls', 'carr_library.audio.player')))
    finally:
        if window is not None and not window.closed:
            window.close()
            pump(lambda: window.closed, 10)
        if player is not None:
            player.close()
        if frame is not None:
            hwnd = frame.GetHandle()
            frame.Close()
            require(pump(lambda: not native.IsWindow(hwnd)), 'Native desktop Close did not settle.')
        del activation


def verify(directory, expected):
    combined.verify(directory, expected)
    report = json.loads((directory / 'result.json').read_text(encoding='utf-8'))
    route = report['same_recording_ui']
    require(route['status'] == route['native_review'] == 'PASS'
            and route['queue_restored'] and route['escape_accepted'], 'Incomplete native UI continuation.')
    for key in ('physical_hearing', 'physical_keyboard', 'manual_nvda', 'system_file_pickers'):
        require(route[key] == 'NOT_RUN', 'Scope falsely promoted: ' + key)
    require((route['fixture_and_preset_selection'], route['export_destination']) == ('HARNESS', 'SERVICE'),
            'Wrong fixture scope.')
    actions = route['actions']
    require([(r['stage'], r['action']) for r in actions] == [('converter', key) for key in ORDER]
            + [('reopened_player', key) for key in ('prepare', 'play', 'stop')], 'Wrong exact action order.')
    rows = {r['sequence']: r for r in map(json.loads,
            (directory / 'nvda-events.ndjson').read_text(encoding='utf-8').splitlines())}
    support = helper.load_reader_support()
    previous = 0
    for action in actions:
        row = rows[action['speech_sequence']]
        name = (MEDIA[report['ui_language']][action['action']] if action['stage'] == 'converter'
                else helper.LABELS[report['ui_language']][action['action']][0])
        require(action['caption'] == name and previous <= action['after'] < row['sequence']
                and action['keyboard'] == 'SPACE' and action['owned_window'] > 0
                and (action.get('dispatch') == 'EVT_BUTTON' or
                     (action['stage'], action['action']) == ('reopened_player', 'play'))
                and row['focus'] == action['focus'] and row['text'] == action['text']
                and row['focus']['name'] in (name, action['native_caption'])
                and support.spoken([row], action['after'], report['product_pid'], text=name,
                                   name=row['focus']['name']) == row, 'Unbound keyboard/NVDA observation.')
        previous = row['sequence']
    original, exported = directory / 'player-synthetic-source.wav', directory / 'ui-converted-reopened.wav'
    require(pcm(original) == pcm(exported) == tuple(route['pcm'])
            and digest(exported) == route['export_sha256'] == route['job_receipt']['outputs'][0]['sha256'],
            'UI export differs from source PCM or receipt.')
    manifest_path = directory / 'ui-converted-export.json'
    require(digest(manifest_path) == route['export_manifest_sha256'], 'UI export manifest changed.')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    require(manifest['job'] == route['job'] and len(manifest['outputs']) == 1
            and manifest['outputs'][0]['output']['sha256'] == digest(exported), 'UI manifest differs.')
    prepared = directory / 'ui-reopened-prepared.wav'
    require(digest(prepared) == route['prepared_sha256'] and pcm(prepared)[:4] == (1440000, 24000, 2, 2),
            'UI prepared copy differs.')
    endpoint, binding = report['selected_render_endpoint'], route['binding']
    require(binding == report['player_device_binding']['after'] and binding['endpoint_id'] == endpoint['endpoint_id']
            and binding['selected']['index'] == route['started']['device_id']
            and binding['selected']['name'] == route['started']['device_name'], 'Reopened endpoint differs.')
    capture, wav = route['capture'], directory / 'ui-reopened-output.wav'
    require(capture['status'] == 'PASS' and capture['backend'] == 'wasapi-loopback'
            and capture['actual_native'] == 'WASAPI_CAPTURED' and capture['binding_status'] == 'PASS'
            and capture['selected_endpoint'] == capture['binding_before'] == capture['binding_after'] == endpoint
            and capture['cleanup'] == 'OWNED_RESOURCES_CLOSED' and capture['ended_by'] == 'owner_stop'
            and capture['capture_error'] is None and not capture['capture_errors']
            and capture['signal_packets'] >= 10 and capture['nonzero_samples'] > 0
            and digest(wav) == capture['wav_sha256'] and wav.stat().st_size == capture['wav_bytes'],
            'Reopened UI capture not bound.')
    samples, rate, descriptor = helper.captured_mono(wav, support)
    proof = helper.match_tone_sequence(samples, rate, speed=1.0)
    recorded = route['signal_match']
    require(all(recorded[key] == value for key, value in proof.items())
            and recorded['captured_format'] == descriptor and recorded['wav_sha256'] == digest(wav)
            and recorded['endpoint_id'] == endpoint['endpoint_id'], 'Reopened UI signal differs.')
    root = Path(__file__).resolve().parent.parent
    for module, expected_hash in route['module_sha256'].items():
        parts = module.split('.')
        path = (root / 'src' if parts[0] == 'carr_library' else root).joinpath(*parts)
        path = path / '__init__.py' if path.is_dir() else path.with_suffix('.py')
        require(digest(path) == expected_hash, 'UI runtime module changed: ' + module)
    print(json.dumps(dict(status='PASS', source_commit=expected, ui_language=report['ui_language'],
                          keyboard_actions=len(actions), native_reopened_capture='PASS',
                          manual_nvda='NOT_RUN', physical_hearing='NOT_RUN')))


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--verify':
        verify(Path(sys.argv[2]), sys.argv[3])
    else:
        original_exercise = helper.exercise_player
        def journey(*args, **kwargs):
            original_exercise(*args, **kwargs)
            combined.continue_route(*args, **kwargs)
            extra_route(*args, **kwargs)
        helper.exercise_player = journey
        raise SystemExit(helper.main())
