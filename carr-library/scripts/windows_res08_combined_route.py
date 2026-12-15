"""D08-C software continuation: same imported recording -> native player -> conversion -> reopen.
The existing player probe and its independent verifier remain unchanged.
Physical output, manual keyboard and manual NVDA are not inferred.
"""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil
import sys
from time import monotonic, sleep
import wave

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('res08_accepted_player', HERE / 'windows_nvda_player_smoke.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
require = helper.require


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def pcm(path):
    with wave.open(str(path), 'rb') as stream:
        return (stream.getnframes(), stream.getframerate(), stream.getnchannels(),
                stream.getsampwidth(), sha256(stream.readframes(stream.getnframes())).hexdigest())


def continue_route(private, events, nvda, native, report, *, support):
    from carr_library.application import LibraryApp
    from carr_library.audio.capture_types import AudioBudget
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
    from carr_library.audio.playback_processing import PlaybackControls
    from carr_library.audio.player import WavePlayer
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits
    from carr_library.ui.playback_controls import PlaybackWorkspace

    result = report['combined_route'] = dict(status='IN_PROGRESS', physical_hearing='NOT_RUN',
        manual_nvda='NOT_RUN', physical_keyboard='NOT_RUN', reopen_native_ui='NOT_RUN',
        converter_native_ui='NOT_RUN', actual_reopened_playback='NOT_RUN')
    original = private / 'Україна — player tone reference.wav'
    directory = Path(report['output_directory'])
    require(report['player_original_unchanged'] and digest(original) == report['player_source']['sha256'],
            'Conversion must follow the actual player journey on the identical recording.')
    require(report['player_stopped']['state'] == 'stopped' and report['player_device_binding']['status'] == 'PASS',
            'First native player route must have stopped and verified its endpoint.')
    require(digest(directory / 'player-synthetic-source.wav') == digest(original), 'Retained original differs.')
    source_pcm = pcm(original)
    require(source_pcm[:4] == (1440000, 24000, 1, 2), 'Unexpected source geometry.')
    app = LibraryApp(private / 'conversion-library')
    app.create_workspace('Synthetic same-recording conversion and reopen')
    binary = resolve_ffmpeg()
    require(binary is not None, 'Reviewed local FFmpeg required.')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=32*1024**2))
    service = MediaConversionService(app.root, ffmpeg=binary, broker=broker)
    inspected = service.inspect([original])[0]
    require(len(inspected.streams) == 1 and not inspected.has_video, 'Input inspection differs.')
    preset = ConversionPreset(format='wav', sample_rate=24000, channels=1, pcm_bits=16,
        title='Україна — same recording', artist='Synthetic RES-08', album='Local route')
    job = service.prepare([MediaChoice(inspected, inspected.streams[0].index, preset)],
        allowance=ConversionAllowance(disk_bytes=64*1024**2, timeout_seconds=90, threads=2))
    require(service.run(job)['status'] == 'complete', 'Actual conversion did not complete.')
    first = service.verify(job)
    require(first['status'] == 'complete' and first['completed'] == first['total'] == 1,
            'No single verified durable conversion.')
    row = first['outputs'][0]
    require(row['sample_rate'] == 24000 and row['channels'] == 1
            and row['decoded_frames'] == 1440000, 'Converter changed output geometry.')
    export_root = service.export(job, private / 'Експорт Ω')
    exported = (export_root / Path(row['path']).name).resolve(strict=True)
    require(digest(exported) == row['sha256'] and pcm(exported) == source_pcm,
            'Lossless exported PCM differs from the original recording.')
    # New service object must reopen the persisted job, without retaining in-memory state.
    reopened_service = MediaConversionService(app.root, ffmpeg=binary, broker=broker)
    require(reopened_service.verify(job) == first, 'Reopened durable job differs.')
    reopened = reopened_service.inspect([exported])[0]
    require(len(reopened.streams) == 1 and not reopened.has_video
            and reopened.streams[0].sample_rate == 24000 and reopened.streams[0].channels == 1,
            'Exported recording cannot be reopened by the converter.')
    require(not broker.snapshot()['leases'], 'Conversion retained a resource lease.')
    shutil.copyfile(exported, directory / 'converted-reopened.wav')
    shutil.copyfile(export_root / 'media-export.json', directory / 'converted-export.json')
    result.update(source_pcm=list(source_pcm), job_id=job, job_receipt=first,
        export_sha256=digest(exported), export_manifest_sha256=digest(directory / 'converted-export.json'),
        persisted_reopen='PASS', exported_pcm=list(pcm(exported)))
    endpoint = report['selected_render_endpoint']['endpoint_id']
    before = helper.observe_player_device(endpoint)
    require(before == report['player_device_binding']['after'], 'Endpoint changed across conversion.')
    selected = before['selected']
    player = WavePlayer()
    workspace = None
    prepared_path = None
    try:
        require(player.native is not None, 'Actual reopened output requires Windows WinMM.')
        player.set_playlist([exported])
        workspace = PlaybackWorkspace(player, exported, library_root=app.root, ffmpeg=binary,
                                      device_id=selected['index'])
        workspace.begin(AudioBudget(timeout=90, max_output_bytes=32*1024**2))
        prepared = workspace.prepare(PlaybackControls())
        prepared_path = prepared.audio
        info = wav_info(prepared_path)
        require((info.frames, info.rate, info.channels) == (1440000, 24000, 2)
                and prepared.source_sha256 == row['sha256']
                and prepared.source_time_accuracy == 'sample_frames',
                'Reopened source identity or prepared geometry differs.')
        shutil.copyfile(prepared_path, directory / 'converted-playback-prepared.wav')
        result['prepared_sha256'] = digest(prepared_path)
        capture = support.create_render_capture(report['nvda_runtime'], directory / 'converted-playback-output.wav')
        try:
            with capture:
                workspace.play()
                end = monotonic() + 10
                while player.status().state != 'playing' and monotonic() < end:
                    require(nvda.poll() is None, 'Owned NVDA stopped during reopen.')
                    sleep(.02)
                started = player.status()
                require(started.state == 'playing' and started.device_id == selected['index']
                        and started.device_name == selected['name'], 'Reopened output used wrong endpoint.')
                result['started'] = started.to_dict()
                end = monotonic() + 9
                while monotonic() < end:
                    require(nvda.poll() is None, 'Owned NVDA stopped during reopen.')
                    require(player.status().state == 'playing', 'Reopened playback stopped prematurely.')
                    sleep(.05)
        finally:
            result['capture'] = capture.evidence()
        samples, rate, descriptor = helper.captured_mono(capture.path, support)
        proof = helper.match_tone_sequence(samples, rate, speed=1.0)
        proof.update(captured_format=descriptor, wav_sha256=digest(capture.path), endpoint_id=endpoint)
        result['signal_match'] = proof
        workspace.stop()
        require(player.status().state == 'stopped', 'Reopened player did not stop.')
        require(not workspace.close() and workspace.closed and player.playlist == (exported,)
                and player.status().state == 'stopped', 'Reopened queue did not restore.')
        require(not prepared_path.exists(), 'Private playback derivative was retained.')
        result['queue_restored'] = True
    finally:
        try:
            if workspace is not None and not workspace.closed:
                workspace.close()
        finally:
            player.close()
    require(helper.observe_player_device(endpoint) == before, 'Endpoint changed after reopened playback.')
    require(digest(original) == report['player_source']['sha256'] and digest(exported) == row['sha256']
            and reopened_service.verify(job) == first and not broker.snapshot()['leases'],
            'Original, durable conversion or resource release changed after playback.')
    result.update(status='PASS', actual_reopened_playback='WINMM_WASAPI_CAPTURED',
        original_unchanged=True, export_unchanged=True, resource_leases_released=True,
        binding_before=before, binding_after=helper.observe_player_device(endpoint),
        module_sha256=support.module_origins(report['mode'], required_modules=(
            'carr_library.audio.media_conversion', 'carr_library.audio.media_worker',
            'carr_library.audio.media_types', 'carr_library.audio.player',
            'carr_library.audio.playback', 'carr_library.audio.playback_processing',
            'carr_library.ui.playback_controls')))


def verify(directory, expected):
    root = HERE.parent
    report = json.loads((directory / 'result.json').read_text(encoding='utf-8'))
    route = report['combined_route']
    require(report['status'] == 'PASS' and report['source_commit'] == expected
            and report['automated_nvda'] == 'EXECUTED' and report['application_installed'] is False,
            'Exact source player acceptance must pass first.')
    require(route['status'] == 'PASS' and route['persisted_reopen'] == 'PASS'
            and route['actual_reopened_playback'] == 'WINMM_WASAPI_CAPTURED'
            and route['queue_restored'] and route['original_unchanged'] and route['export_unchanged']
            and route['resource_leases_released'], 'Incomplete combined route.')
    for key in ('physical_hearing', 'manual_nvda', 'physical_keyboard', 'reopen_native_ui', 'converter_native_ui'):
        require(route[key] == 'NOT_RUN', 'Scope falsely promoted: ' + key)
    source = directory / 'player-synthetic-source.wav'
    exported = directory / 'converted-reopened.wav'
    require(digest(source) == report['player_source']['sha256']
            and digest(exported) == route['export_sha256']
            and pcm(source) == pcm(exported) == tuple(route['source_pcm']) == tuple(route['exported_pcm']),
            'Retained original and exported PCM differ.')
    manifest_path = directory / 'converted-export.json'
    require(digest(manifest_path) == route['export_manifest_sha256'], 'Manifest changed.')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    row = route['job_receipt']['outputs'][0]
    require(manifest['job'] == route['job_id'] and len(manifest['outputs']) == 1
            and manifest['outputs'][0]['output']['sha256'] == row['sha256'] == digest(exported),
            'Manifest and reopened file are not bound.')
    prepared = directory / 'converted-playback-prepared.wav'
    require(digest(prepared) == route['prepared_sha256'] and pcm(prepared)[:4] == (1440000, 24000, 2, 2),
            'Retained prepared copy differs.')
    endpoint = report['selected_render_endpoint']
    binding = route['binding_before']
    require(binding == route['binding_after'] == report['player_device_binding']['after']
            and binding['endpoint_id'] == endpoint['endpoint_id']
            and binding['selected']['index'] == route['started']['device_id']
            and binding['selected']['name'] == route['started']['device_name'], 'Reopen endpoint differs.')
    audio = route['capture']
    wav = directory / 'converted-playback-output.wav'
    require(audio['status'] == 'PASS' and audio['backend'] == 'wasapi-loopback'
            and audio['actual_native'] == 'WASAPI_CAPTURED' and audio['binding_status'] == 'PASS'
            and audio['selected_endpoint'] == audio['binding_before'] == audio['binding_after'] == endpoint
            and audio['cleanup'] == 'OWNED_RESOURCES_CLOSED' and audio['ended_by'] == 'owner_stop'
            and audio['capture_error'] is None and not audio['capture_errors']
            and audio['signal_packets'] >= 10 and audio['nonzero_samples'] > 0
            and digest(wav) == audio['wav_sha256'] and wav.stat().st_size == audio['wav_bytes'],
            'Reopened actual capture is not bound to retained bytes.')
    samples, rate, descriptor = helper.captured_mono(wav, helper.load_reader_support())
    repeated = helper.match_tone_sequence(samples, rate, speed=1.0)
    recorded = route['signal_match']
    require(all(recorded[key] == val for key, val in repeated.items())
            and recorded['captured_format'] == descriptor and recorded['wav_sha256'] == digest(wav)
            and recorded['endpoint_id'] == endpoint['endpoint_id'], 'Reopened captured tone code differs.')
    for module, digest_value in route['module_sha256'].items():
        parts = module.split('.')
        path = (root / 'src' if parts[0] == 'carr_library' else root).joinpath(*parts)
        path = path / '__init__.py' if path.is_dir() else path.with_suffix('.py')
        require(digest(path) == digest_value, 'Runtime module changed: ' + module)
    print(json.dumps(dict(status='PASS', source_commit=expected, ui_language=report['ui_language'],
        original_pcm=route['source_pcm'], reopened_capture='PASS', physical_hearing='NOT_RUN')))


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--verify':
        verify(Path(sys.argv[2]), sys.argv[3])
    else:
        original_exercise = helper.exercise_player

        def combined(*args, **kwargs):
            original_exercise(*args, **kwargs)
            continue_route(*args, **kwargs)

        helper.exercise_player = combined
        raise SystemExit(helper.main())
