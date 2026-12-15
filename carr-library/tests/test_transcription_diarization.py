"""Actual product service/CLI with an owned synthetic native-protocol child.

These fixtures exercise execution, identity and publication contracts, not
neural inference, speaker quality, model licensing or native Windows acceptance.
"""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import threading
import time
import wave

import pytest

from carr_library import transcription_diarization as native
from carr_library import transcription_subtitles as subtitles
from carr_library import transcription_cli as cli
from carr_library.audio.capture_types import AudioError
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.operations import ResourceBroker, ResourceLimits
from tests.test_transcription_subtitles import project


WORKER = r'''
import argparse
import json
from pathlib import Path
import sys
import time

p = argparse.ArgumentParser(allow_abbrev=False)
p.add_argument('command', choices=['diarize'])
p.add_argument('media')
p.add_argument('--model', required=True)
p.add_argument('--backend', choices=['cpu'], required=True)
mode_flags = p.add_mutually_exclusive_group(required=True)
mode_flags.add_argument('--preset', choices=['v3-offline'])
mode_flags.add_argument('--offline', action='store_true')
p.add_argument('--no-batching', action='store_true', required=True)
p.add_argument('--format', choices=['rttm'], required=True)
p.add_argument('--recording-id', required=True)
p.add_argument('--output', required=True)
a = p.parse_args()
assert sys.stdin.read() == ''
mode = json.loads(Path(a.model).read_text())['mode']
out = Path(a.output)
(out.parent / 'started').write_text(str(__import__('os').getpid()))
if mode == 'sleep':
    while True:
        time.sleep(.05)
if mode == 'log_overflow':
    sys.stdout.write('x' * 70000)
    sys.stdout.flush()
if mode == 'output_overflow':
    with out.open('wb') as stream:
        stream.truncate(16 * 1024**2 + 1)
elif mode == 'bad_utf8':
    out.write_bytes(b'\xff')
elif mode == 'missing':
    pass
elif mode == 'silence':
    out.write_bytes(b'')
else:
    rows = [
        ('0.100', '1.400', 'speaker_1'),
        ('1.200', '1.800', 'speaker_2'),
        ('4.000', '1.000', 'speaker_1'),
    ]
    text = ''.join('SPEAKER ' + a.recording_id + ' 1 ' + start + ' ' + duration
        + ' <NA> <NA> ' + label + ' <NA> <NA>\n'
        for start, duration, label in rows)
    out.write_text(text, encoding='utf-8')
if mode == 'failure':
    raise SystemExit(7)
'''


def python_child_options(options):
    # The synthetic peer is this test interpreter, not the admitted native
    # binary. Hosted shared-Python builds may need their own local libpython.
    # Preserve the captured production environment unchanged for assertions.
    result = dict(options)
    if sys.platform.startswith('linux'):
        library = sysconfig.get_config_var('LIBDIR')
        if library:
            environment = options.get('env')
            result['env'] = dict(os.environ if environment is None else environment, LD_LIBRARY_PATH=library)
    return result


def write_wav(path, *, frames=80000, rate=16000, channels=1):
    with wave.open(str(path), 'wb') as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(b'\0\0' * frames * channels)


@pytest.fixture
def environment(tmp_path, monkeypatch, project):
    root = tmp_path / 'library'
    root.mkdir()
    pack = tmp_path / 'reviewed-pack'
    pack.mkdir()
    host = native._host_platform()
    monkeypatch.setattr(native, '_cpu_preflight', lambda selected: None)
    executable = pack / ('nemo-speech.exe' if host == 'windows-x86_64' else 'nemo-speech')
    executable.write_bytes(b'SYNTHETIC PROTOCOL EXECUTABLE IDENTITY; NEVER EXECUTED')
    model = pack / 'model.gguf'
    model.write_text(json.dumps({'mode': 'success'}), encoding='utf-8')
    manifest = pack / 'manifest.json'
    value = dict(schema_version=1, engine=native.ENGINE, model_id=native.MODEL_ID,
        revision='1' * 40, license='synthetic-fixture-only', license_accepted=True,
        trusted_weights=True, files={}, settings=dict(protocol=native.PROTOCOL,
        executable=executable.name, model=model.name, platform=host))
    media = tmp_path / 'original.wav'
    write_wav(media)
    project['source']['input_sha256'] = sha256(media.read_bytes()).hexdigest()
    broker = ResourceBroker.for_app(root, limits=ResourceLimits(cpu_slots=1,
        memory_bytes=256 * 1024**2, disk_bytes=2 * 1024**3, min_free_disk_bytes=0))
    worker = tmp_path / 'native_protocol.py'
    worker.write_text(WORKER, encoding='utf-8')
    actual_run = native.capture_process.run_process
    calls = []
    def protocol(args, **kwargs):
        calls.append((tuple(args), kwargs))
        assert args[0] == str(executable)
        assert kwargs['owned_tree'] is True
        return actual_run([sys.executable, '-B', str(worker), *args[1:]], **python_child_options(kwargs))
    monkeypatch.setattr(native.capture_process, 'run_process', protocol)
    def seal(mode='success'):
        model.write_text(json.dumps({'mode': mode}), encoding='utf-8')
        value['files'] = {path.name: sha256(path.read_bytes()).hexdigest()
                          for path in pack.iterdir() if path != manifest}
        manifest.write_text(json.dumps(value), encoding='utf-8')
        return sha256(manifest.read_bytes()).hexdigest()
    pin = seal()
    def run(**kwargs):
        return native.diarize_project(project, media, manifest,
            expected_manifest_sha256=kwargs.pop('pin', pin), private_root=root,
            broker=broker, **kwargs)
    return dict(root=root, pack=pack, media=media, project=project, broker=broker,
        manifest=manifest, model=model, executable=executable, value=value,
        seal=seal, pin=pin, calls=calls, run=run, process_runner=actual_run)


def assert_clean(env):
    assert not list((env['root'] / 'runtime').glob('diarization-*'))
    assert env['broker'].snapshot()['leases'] == []


def test_complete_inspection_does_not_start_a_process(environment):
    env = environment
    reviewed = native.inspect_runtime(env['manifest'], expected_sha256=env['pin'])
    assert reviewed.manifest.manifest_sha256 == env['pin']
    assert reviewed.model == env['model']
    assert reviewed.max_duration_ms == subtitles.MAX_DURATION_MS
    assert env['calls'] == []


@pytest.mark.parametrize('flag', ['license_accepted', 'trusted_weights'])
def test_runtime_requires_explicit_license_and_trust(environment, flag):
    env = environment
    env['value'][flag] = False
    pin = env['seal']()
    with pytest.raises(ValueError):
        env['run'](pin=pin)
    assert env['calls'] == []


@pytest.mark.parametrize('change', ['pin', 'model', 'extra', 'setting', 'platform'])
def test_changed_or_incomplete_runtime_never_launches(environment, change):
    env = environment
    pin = env['pin']
    if change == 'pin':
        pin = '9' * 64
    elif change == 'model':
        env['model'].write_text('modified')
    elif change == 'extra':
        (env['pack'] / 'unlisted.txt').write_text('extra')
    elif change == 'setting':
        env['value']['settings']['extra_argument'] = '--unsafe'
        pin = env['seal']()
    else:
        env['value']['settings']['platform'] = (
            'linux-x86_64' if native._host_platform() == 'windows-x86_64' else 'windows-x86_64')
        pin = env['seal']()
    with pytest.raises((ValueError, OSError, RuntimeError)):
        env['run'](pin=pin)
    assert env['calls'] == []


def test_actual_owned_child_applies_overlaps_and_retains_portable_native_observation(environment, tmp_path):
    env = environment
    before = deepcopy(env['project'])
    revised = env['run']()
    assert env['project'] == before
    assert [cue['speakers'] for cue in revised['cues']] == [
        ['speaker_1', 'speaker_2'], ['speaker_2'], ['speaker_1']]
    annotation = revised['speaker_annotation']
    assert annotation['mode'] == 'native_intervals'
    assert annotation['scope'] == 'observed_intervals'
    assert annotation['sha256'] == subtitles._observation_digest(annotation['observation'])
    assert annotation['runtime']['manifest_sha256'] == env['pin']
    assert annotation['runtime']['model_sha256'] == sha256(env['model'].read_bytes()).hexdigest()
    assert len(env['calls']) == 1
    args, options = env['calls'][0]
    assert args[1] == 'diarize' and '--offline' not in args
    assert options['env']['PATH'] == str(env['executable'].parent)
    assert options['budget'].max_log_bytes == 65536
    assert options['budget'].max_output_bytes == native.MAX_RTTM_BYTES
    assert options['watch'] == (options['cwd'],)
    assert options['env']['NEMO_SPEECH_MODEL_DIR'] == str(options['cwd'] / 'cache')
    saved = tmp_path / 'speakers.json'
    subtitles.save_project(revised, saved, private_root=env['root'])
    reopened, _ = subtitles.load_project(saved)
    assert reopened == revised
    # Later edits preserve the observed snapshot, not a claim about current labels.
    edited = subtitles.revise_cue(reopened, 0, text='Виправлено', start_ms=100,
        end_ms=1500, speakers=['Олена'])
    assert edited['speaker_annotation'] == annotation
    subtitles.export_project(edited, tmp_path / 'export', private_root=env['root'])
    receipt = json.loads((tmp_path / 'export/edited-export.json').read_text(encoding='utf-8'))
    assert receipt['inference_performed'] is False
    assert receipt['speaker_labels'] == 'project_edits_with_native_observation'
    assert json.loads((tmp_path / 'export/subtitle-project.json').read_text(encoding='utf-8')) == edited
    assert_clean(env)


def test_successful_empty_native_output_is_valid_silence(environment):
    env = environment
    pin = env['seal']('silence')
    revised = env['run'](pin=pin)
    assert all(cue['speakers'] == [] for cue in revised['cues'])
    assert revised['speaker_annotation']['observation']['speakers'] == []
    assert_clean(env)


@pytest.mark.parametrize('mode', ['failure', 'bad_utf8', 'missing', 'log_overflow', 'output_overflow'])
def test_native_failure_or_invalid_output_never_applies_partial_labels(environment, mode):
    env = environment
    before = deepcopy(env['project'])
    pin = env['seal'](mode)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        env['run'](pin=pin)
    assert env['project'] == before
    assert len(env['calls']) == 1
    assert_clean(env)


@pytest.mark.parametrize('change', ['bytes', 'duration'])
def test_original_media_hash_and_decoded_duration_must_both_match(environment, change):
    env = environment
    if change == 'bytes':
        raw = env['media'].read_bytes()
        env['media'].write_bytes(raw[:-1] + b'\1')
    else:
        env['project']['duration_ms'] = 4999
    with pytest.raises(ValueError, match='recording|duration'):
        env['run']()
    assert env['calls'] == []
    assert_clean(env)


def test_runtime_changed_after_inspection_is_rechecked_before_launch(environment):
    env = environment
    def progress(phase):
        if phase == 'detecting_speakers':
            env['model'].write_text('changed after initial inspection')
    # A Windows FILE_SHARE_READ lease can refuse the attempted mutation before
    # checksum validation. That also satisfies the no-unreviewed-launch contract.
    with pytest.raises((ValueError, RuntimeError, OSError)):
        env['run'](progress=progress)
    assert env['calls'] == []
    assert_clean(env)


@pytest.mark.parametrize('change', ['project', 'original', 'model', 'cancel'])
def test_postprocess_stale_or_cancelled_result_is_not_accepted(environment, change):
    env = environment
    stop = threading.Event()
    def progress(phase):
        if phase != 'validating_speakers':
            return
        if change == 'project':
            env['project']['cues'][0]['text'] = 'A newer user edit'
        elif change == 'original':
            env['media'].write_bytes(b'changed')
        elif change == 'model':
            env['model'].write_bytes(b'changed')
        else:
            stop.set()
    with pytest.raises((ValueError, RuntimeError, OSError)):
        env['run'](progress=progress, cancelled=stop.is_set)
    assert all(not cue['speakers'] for cue in env['project']['cues'])
    assert_clean(env)



@pytest.mark.parametrize('restore', [False, True])
def test_native_rttm_observer_cannot_replace_child_output(environment, restore):
    env = environment
    original_project = deepcopy(env['project'])
    attempted = []

    def progress(phase):
        if phase != 'validating_speakers':
            return
        assert len(env['calls']) == 1
        args, _ = env['calls'][0]
        output = Path(args[args.index('--output') + 1])
        original = output.read_bytes()
        observed = output.stat()
        changed = original.replace(b'speaker_1', b'speaker_8')
        assert changed != original and len(changed) == len(original)
        attempted.append(True)
        # Windows can refuse the write at the retained read lease. On POSIX,
        # valid same-size RTTM replacement (even restored bytes/mtime) must fail.
        output.write_bytes(changed)
        if restore:
            output.write_bytes(original)
            os.utime(output, ns=(observed.st_atime_ns, observed.st_mtime_ns))

    with pytest.raises((ValueError, RuntimeError, OSError)):
        env['run'](progress=progress)
    assert attempted == [True] and len(env['calls']) == 1
    assert env['project'] == original_project
    assert_clean(env)


def test_actual_native_child_cancellation_settles_before_temp_and_resource_release(environment, monkeypatch):
    env = environment
    pin = env['seal']('sleep')
    stop = threading.Event()
    actual = native.capture_process.run_process
    observed = []
    monitors = []
    def run(args, **kwargs):
        marker = kwargs['cwd'] / 'started'
        def cancel_started():
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not marker.exists():
                time.sleep(.01)
            if marker.exists():
                observed.append(marker.read_text())
            stop.set()
        monitor = threading.Thread(target=cancel_started)
        monitor.start()
        monitors.append(monitor)
        return actual(args, **kwargs)
    monkeypatch.setattr(native.capture_process, 'run_process', run)
    with pytest.raises(InterruptedError):
        env['run'](pin=pin, cancelled=stop.is_set, timeout=15)
    for monitor in monitors:
        monitor.join(timeout=2)
        assert not monitor.is_alive()
    assert observed
    assert_clean(env)


def test_actual_native_child_deadline_keeps_project_unchanged(environment):
    env = environment
    pin = env['seal']('sleep')
    with pytest.raises((TimeoutError, AudioError)):
        env['run'](pin=pin, timeout=1)
    assert all(not row['speakers'] for row in env['project']['cues'])
    assert_clean(env)


@pytest.mark.parametrize('raw', [
    b'\xff', b'SPEAKER wrong 1 0.100 1.000 <NA> <NA> speaker_1 <NA> <NA>\n',
    b'SPEAKER recording 2 0.100 1.000 <NA> <NA> speaker_1 <NA> <NA>\n',
    b'SPEAKER recording 1 -0.100 1.000 <NA> <NA> speaker_1 <NA> <NA>\n',
    b'SPEAKER recording 1 0.0001 1.000 <NA> <NA> speaker_1 <NA> <NA>\n',
    b'SPEAKER recording 1 0.100 0.000 <NA> <NA> speaker_1 <NA> <NA>\n',
    b'SPEAKER recording 1 4.100 1.000 <NA> <NA> speaker_1 <NA> <NA>\n',
    b'SPEAKER recording 1 0.100 1.000 <NA> <NA> A;B <NA> <NA>\n',
    b'SPEAKER recording 1 NaN 1.000 <NA> <NA> speaker_1 <NA> <NA>\n',
])
def test_native_rttm_rejects_wrong_recording_invalid_times_and_labels(project, raw):
    with pytest.raises(ValueError):
        native._observation(raw, project, 'recording', cancelled=lambda: False)


def test_native_rttm_enforces_model_speaker_count_and_byte_budget(project, monkeypatch):
    raw = ''.join('SPEAKER recording 1 0.100 1.000 <NA> <NA> s' + str(i) + ' <NA> <NA>\n'
                  for i in range(9)).encode()
    with pytest.raises(ValueError, match='eight-speaker'):
        native._observation(raw, project, 'recording', cancelled=lambda: False)
    monkeypatch.setattr(native, 'MAX_RTTM_BYTES', 3)
    with pytest.raises(ValueError, match='16 MiB'):
        native._observation(b'four', project, 'recording', cancelled=lambda: False)


@pytest.mark.parametrize('field', ['sha256', 'scope', 'runtime', 'observation'])
def test_native_provenance_corruption_is_refused(environment, field):
    revised = environment['run']()
    annotation = revised['speaker_annotation']
    if field == 'sha256':
        annotation['sha256'] = '0' * 64
    elif field == 'scope':
        annotation['scope'] = 'current_user_labels'
    elif field == 'runtime':
        annotation['runtime']['executable_sha256'] = 'invalid'
    else:
        annotation['observation']['speakers'][0]['end_ms'] = 5001
    with pytest.raises(ValueError):
        subtitles.validate_project(revised)


@pytest.mark.parametrize('selected', [False, True])
def test_cli_review_diarize_save_and_export_uses_current_service(environment, tmp_path, capsys, monkeypatch, selected):
    env = environment
    source = tmp_path / 'source-project.json'
    output = tmp_path / 'detected-project.json'
    subtitles.save_project(env['project'], source, private_root=env['root'])
    prefix = ['--data-dir', str(env['root'])]
    ffmpeg = tmp_path / 'selected ffmpeg' / 'ffmpeg.exe' if selected else None
    actual, dispatched = native.diarize_project, []
    def record(*args, **kwargs):
        dispatched.append(kwargs.get('ffmpeg'))
        return actual(*args, **kwargs)
    monkeypatch.setattr(native, 'diarize_project', record)
    assert cli.main([*prefix, 'inspect-diarization-runtime', '--manifest', str(env['manifest'])]) == 0
    inspected = json.loads(capsys.readouterr().out)
    assert inspected['executed'] is False and inspected['manifest_sha256'] == env['pin']
    assert cli.main([*prefix, 'subtitle-diarize', '--project', str(source),
        '--media', str(env['media']), '--manifest', str(env['manifest']),
        '--reviewed-sha256', env['pin'], '--output', str(output),
        *(['--ffmpeg', str(ffmpeg)] if selected else [])]) == 0
    assert dispatched == [ffmpeg]
    result = json.loads(capsys.readouterr().out)
    assert result['inference_performed'] is True
    revised, _ = subtitles.load_project(output)
    assert revised['speaker_annotation']['runtime']['manifest_sha256'] == env['pin']
    assert subtitles.load_project(source)[0] == env['project']
    assert cli.main([*prefix, 'subtitle-export', '--project', str(output),
                     '--output', str(tmp_path / 'cli-export')]) == 0
    assert '[speaker_1 + speaker_2]' in (tmp_path / 'cli-export/transcript.srt').read_text(encoding='utf-8')
    capsys.readouterr()
    assert_clean(env)


def test_cli_refuses_new_output_when_opened_project_changed_during_run(environment, tmp_path, monkeypatch, capsys):
    env = environment
    source, output = tmp_path / 'source.json', tmp_path / 'output.json'
    subtitles.save_project(env['project'], source, private_root=env['root'])
    actual = native.diarize_project
    def changed(*args, **kwargs):
        revised = actual(*args, **kwargs)
        value, pin = subtitles.load_project(source)
        value['cues'][0]['text'] = 'A newer saved edit'
        subtitles.save_project(value, source, private_root=env['root'], expected_sha256=pin)
        return revised
    monkeypatch.setattr(native, 'diarize_project', changed)
    assert cli.main(['--data-dir', str(env['root']), 'subtitle-diarize',
        '--project', str(source), '--media', str(env['media']),
        '--manifest', str(env['manifest']), '--reviewed-sha256', env['pin'],
        '--output', str(output)]) == 1
    assert not output.exists()
    assert 'changed during speaker detection' in capsys.readouterr().err
    assert_clean(env)


@pytest.mark.parametrize('module', ['carr_library', 'carr_library.transcription_cli'])
def test_actual_cli_registry_help_exposes_native_routes(environment, tmp_path, module):
    import carr_library
    import bootstrap
    env = dict(os.environ)
    env['PYTHONPATH'] = os.pathsep.join((
        str(Path(carr_library.__file__).resolve().parent.parent),
        str(Path(bootstrap.__file__).resolve().parent.parent),
    ))
    args = [sys.executable, '-B', '-m', module]
    if module == 'carr_library':
        args.append('transcription')
    args.extend(['--help'])
    observed = subprocess.run(args, cwd=tmp_path, env=env, capture_output=True, timeout=20)
    assert observed.returncode == 0, observed.stderr
    assert b'inspect-diarization-runtime' in observed.stdout
    assert b'subtitle-diarize' in observed.stdout


@pytest.mark.parametrize('missing', [17, 39, 40])
def test_windows_native_preflight_refuses_unavailable_os_processor_feature(missing):
    called = []
    def feature(number):
        called.append(number)
        return 0 if number == missing else 1
    with pytest.raises(ValueError, match='XSAVE, AVX and AVX2'):
        native._require_avx_features(feature)
    assert missing in called


def test_windows_native_preflight_checks_all_three_documented_features():
    called = []
    native._require_avx_features(lambda number: called.append(number) or 1)
    assert called == [17, 39, 40]


def test_no_native_launch_when_cpu_capability_is_unavailable(environment, monkeypatch):
    env = environment
    def unavailable(host):
        raise ValueError('Missing native CPU capability')
    monkeypatch.setattr(native, '_cpu_preflight', unavailable)
    with pytest.raises(ValueError, match='CPU capability'):
        env['run']()
    assert env['calls'] == []


@pytest.mark.parametrize('selected', [False, True])
def test_common_media_conversion_keeps_original_identity_and_fixed_local_decoder_options(
        environment, tmp_path, monkeypatch, selected):
    """Synthetic decoder exercises the actual two-process product control flow."""
    from types import SimpleNamespace
    env = environment
    env['media'].write_bytes(b'encoded synthetic M4A fixture')
    original_sha = sha256(env['media'].read_bytes()).hexdigest()
    env['project']['source']['input_sha256'] = original_sha
    decoder, probe = tmp_path / 'ffmpeg', tmp_path / 'ffprobe'
    decoder.write_bytes(b'fixture decoder identity')
    probe.write_bytes(b'fixture probe identity')
    decoder_script = tmp_path / 'decode.py'
    decoder_script.write_text(
        "import sys,wave\n"
        "with wave.open(sys.argv[-1], 'wb') as out:\n"
        "    out.setnchannels(1)\n"
        "    out.setsampwidth(2)\n"
        "    out.setframerate(16000)\n"
        "    out.writeframes(b'\\0\\0' * 80000)\n", encoding='utf-8')
    selected_path = decoder if selected else None
    @contextmanager
    def processors(**kwargs):
        assert kwargs['selected'] == selected_path
        yield decoder, probe, ('1' * 64, '2' * 64)
    monkeypatch.setattr(native.media_worker, 'processors', processors)
    monkeypatch.setattr(native.media_worker, 'probe_media',
        lambda *args, **kwargs: ('mov', True, (SimpleNamespace(index=4),)))
    native_runner = native.capture_process.run_process
    decoded_calls = []
    def routed(args, **kwargs):
        if args[0] == str(decoder):
            decoded_calls.append(tuple(args))
            return env['process_runner']([sys.executable, '-B', str(decoder_script), *args[1:]], **python_child_options(kwargs))
        return native_runner(args, **kwargs)
    monkeypatch.setattr(native.capture_process, 'run_process', routed)
    revised = env['run'](ffmpeg=selected_path)
    args = decoded_calls[0]
    assert args[args.index('-protocol_whitelist') + 1] == 'file'
    assert args[args.index('-enable_drefs') + 1] == '0'
    assert args[args.index('-use_absolute_path') + 1] == '0'
    assert args[args.index('-map') + 1] == '0:4'
    assert '-xerror' in args and '-n' in args
    assert revised['source']['input_sha256'] == original_sha
    assert revised['speaker_annotation']['media_sha256'] == original_sha
    assert revised['speaker_annotation']['runtime']['decoded_sha256'] != original_sha
    assert len(decoded_calls) == len(env['calls']) == 1
    assert_clean(env)




@pytest.mark.parametrize('restore_mtime', [False, True])
def test_encoded_capture_observer_cannot_substitute_decoder_input(
        environment, tmp_path, monkeypatch, restore_mtime):
    """Actual product decoder dispatch and owned synthetic child, not neural inference."""
    from types import SimpleNamespace
    env = environment
    original = b'encoded synthetic M4A fixture'
    changed = original.replace(b'M4A', b'BAD')
    assert changed != original and len(changed) == len(original)
    env['media'].write_bytes(original)
    env['project']['source']['input_sha256'] = sha256(original).hexdigest()
    before = deepcopy(env['project'])
    decoder, probe = tmp_path / 'ffmpeg', tmp_path / 'ffprobe'
    script = tmp_path / 'decode.py'
    script.write_text(
        "import sys,wave\n"
        "from pathlib import Path\n"
        "source = Path(sys.argv[sys.argv.index('-i') + 1]).read_bytes()\n"
        "assert source == b'encoded synthetic BAD fixture'\n"
        "with wave.open(sys.argv[-1], 'wb') as out:\n"
        "    out.setnchannels(1)\n"
        "    out.setsampwidth(2)\n"
        "    out.setframerate(16000)\n"
        "    out.writeframes(b'\\x01\\0' * 80000)\n", encoding='utf-8')
    @contextmanager
    def processors(**kwargs):
        yield decoder, probe, ('1' * 64, '2' * 64)
    monkeypatch.setattr(native.media_worker, 'processors', processors)
    monkeypatch.setattr(native.media_worker, 'probe_media',
        lambda *args, **kwargs: ('mov', True, (SimpleNamespace(index=4),)))
    native_runner = native.capture_process.run_process
    decoded = []
    def routed(args, **kwargs):
        if args[0] == str(decoder):
            result = env['process_runner'](
                [sys.executable, '-B', str(script), *args[1:]], **python_child_options(kwargs))
            decoded.append(True)
            return result
        return native_runner(args, **kwargs)
    monkeypatch.setattr(native.capture_process, 'run_process', routed)
    attempted = []
    capture = []
    def progress(phase):
        if phase == 'decoding':
            path, = (env['root'] / 'runtime').glob('diarization-*/recording.wav')
            observed = path.stat()
            assert path.read_bytes() == original
            capture.append((path, observed))
            attempted.append(True)
            # A Windows read lease may refuse this write immediately.
            path.write_bytes(changed)
        elif phase == 'detecting_speakers':
            assert decoded == [True]
            path, observed = capture[0]
            assert path.read_bytes() == changed
            path.write_bytes(original)
            if restore_mtime:
                os.utime(path, ns=(observed.st_atime_ns, observed.st_mtime_ns))

    with pytest.raises((OSError, RuntimeError, ValueError)):
        env['run'](progress=progress)
    assert attempted == [True]
    assert env['project'] == before
    assert env['media'].read_bytes() == original
    assert_clean(env)

def test_shared_or_linked_runtime_files_are_refused_before_execution(environment):
    env = environment
    model = env['model']
    alias = model.parent.parent / 'linked-model.gguf'
    try:
        os.link(model, alias)
    except OSError as error:
        pytest.skip('This test filesystem does not permit hard links: ' + str(error))
    with pytest.raises(ValueError, match='hard links'):
        env['run']()
    assert env['calls'] == []


def test_portable_observation_digest_survives_json_field_reordering(environment):
    revised = environment['run']()
    annotation = revised['speaker_annotation']
    annotation['observation'] = dict(reversed(tuple(annotation['observation'].items())))
    assert subtitles.validate_project(revised) is revised


def test_empty_time_cue_does_not_acquire_a_detected_speaker(environment):
    env = environment
    env['project']['cues'][0]['end_ms'] = env['project']['cues'][0]['start_ms']
    revised = env['run']()
    assert revised['cues'][0]['speakers'] == []
    assert revised['cues'][1]['speakers'] == ['speaker_2']


def test_stop_during_actual_immutable_copy_uses_public_cancellation_contract(environment, monkeypatch):
    env = environment
    actual = native.publish_new
    checks = []
    stop = threading.Event()
    def copying(source, destination, *, cancelled, expected_identity):
        def stop_during_copy():
            checks.append(True)
            if len(checks) >= 5:
                stop.set()
            return stop.is_set() or cancelled()
        return actual(source, destination, cancelled=stop_during_copy, expected_identity=expected_identity)
    monkeypatch.setattr(native, 'publish_new', copying)
    with pytest.raises(InterruptedError, match='project was not changed') as captured:
        env['run'](cancelled=stop.is_set)
    assert isinstance(captured.value.__cause__, native.RenderCancelled)
    assert len(checks) >= 5 and env['calls'] == []
    assert_clean(env)


def test_stop_inside_existing_media_probe_uses_public_cancellation_contract(environment, monkeypatch):
    env = environment
    env['media'].write_bytes(b'encoded fixture requiring FFprobe')
    env['project']['source']['input_sha256'] = sha256(env['media'].read_bytes()).hexdigest()
    @contextmanager
    def processors(**kwargs):
        yield env['media'].parent / 'ffmpeg', env['media'].parent / 'ffprobe', ('1' * 64, '2' * 64)
    def stopped_probe(*args, **kwargs):
        assert len(env['broker'].snapshot()['leases']) == 1
        raise native.AudioCancelled('Stopped during the existing FFprobe boundary')
    monkeypatch.setattr(native.media_worker, 'processors', processors)
    monkeypatch.setattr(native.media_worker, 'probe_media', stopped_probe)
    with pytest.raises(InterruptedError, match='project was not changed') as captured:
        env['run']()
    assert isinstance(captured.value.__cause__, native.AudioCancelled)
    assert env['calls'] == []
    assert_clean(env)


@pytest.mark.parametrize('frames,duration_ms,accepted', [
    (80007, 5000, True), (80008, 5001, True),
    (80007, 5001, False), (80008, 5000, False),
])
def test_decoded_duration_uses_source_contract_half_up_millisecond_rounding(
        environment, frames, duration_ms, accepted):
    env = environment
    write_wav(env['media'], frames=frames)
    env['project']['source']['input_sha256'] = sha256(env['media'].read_bytes()).hexdigest()
    env['project']['duration_ms'] = duration_ms
    if accepted:
        assert env['run']()['duration_ms'] == duration_ms
        assert len(env['calls']) == 1
    else:
        with pytest.raises(ValueError, match='duration'):
            env['run']()
        assert env['calls'] == []
    assert_clean(env)


def test_auxiliary_runtime_replacement_and_byte_restore_cannot_pass_finalization(environment):
    env = environment
    auxiliary = env['pack'] / 'auxiliary-runtime.cfg'
    original = b'original reviewed runtime configuration'
    auxiliary.write_bytes(original)
    pin = env['seal']()
    observed = auxiliary.stat()
    attempted = []
    def progress(phase):
        if phase != 'validating_speakers':
            return
        attempted.append(True)
        # Windows refuses the write through the retained read lease; on POSIX
        # restore bytes and mtime so only the lifetime change-time guard can see it.
        auxiliary.write_bytes(b'changed configuration used during native execution')
        auxiliary.write_bytes(original)
        os.utime(auxiliary, ns=(observed.st_atime_ns, observed.st_mtime_ns))
    with pytest.raises((OSError, RuntimeError, ValueError)):
        env['run'](pin=pin, progress=progress)
    assert attempted and len(env['calls']) == 1
    assert auxiliary.read_bytes() == original
    assert all(not cue['speakers'] for cue in env['project']['cues'])
    assert_clean(env)


def test_pcm_direct_route_does_not_resolve_optional_ffmpeg(environment, monkeypatch):
    env = environment
    def forbidden(*args, **kwargs):
        raise AssertionError('PCM16 input must not need a media decoder.')
    monkeypatch.setattr(native.media_worker, 'processors', forbidden)
    revised = env['run'](ffmpeg=env['root'] / 'not-installed-ffmpeg.exe')
    assert revised['speaker_annotation']['mode'] == 'native_intervals'
    assert len(env['calls']) == 1
    assert_clean(env)



@pytest.mark.parametrize('raw', [
    b'\r', b'\r\r\n', b' \t\r\r\n',
    b'SPEAKER recording 1 0.100 1.000 <NA> <NA> speaker_1 <NA> <NA>\r',
    b'SPEAKER recording 1 0.100 1.000 <NA> <NA> speaker_1 <NA> <NA>\r\r\n',
    b' ' * 1025 + b'\n', b'\t' * 4098, b'\x00\n', b'\xc2\x85\n',
])
def test_native_rttm_rejects_malformed_line_endings_and_overlong_blank_rows(project, raw):
    with pytest.raises(ValueError):
        native._observation(raw, project, 'recording', cancelled=lambda: False)


@pytest.mark.parametrize('ending', [b'', b'\n', b'\r\n'])
def test_native_rttm_preserves_valid_multilingual_rows(project, ending):
    row = 'SPEAKER recording 1 0.100 1.000 <NA> <NA> Олена <NA> <NA>'.encode()
    observed = native._observation(row + ending, project, 'recording', cancelled=lambda: False)
    assert observed['speakers'] == [dict(speaker='Олена', start_ms=100, end_ms=1100)]


@pytest.mark.parametrize('raw', [b'', b'\n', b'\r\n', b' \t\r\n\n', b' ' * 1024 + b'\n'])
def test_native_rttm_preserves_valid_empty_observations(project, raw):
    observed = native._observation(raw, project, 'recording', cancelled=lambda: False)
    assert observed['speakers'] == []


def test_native_rttm_honors_cancel_before_decoding(project):
    with pytest.raises(InterruptedError):
        native._observation(b'\xff', project, 'recording', cancelled=lambda: True)


@pytest.mark.parametrize('mode,duration,expected', [
    ('streaming', 30001, ['--preset', 'v3-offline']),
    ('full-attention', 1, ['--offline']),
    ('full-attention', 30000, ['--offline']),
])
def test_explicit_native_mode_options(mode, duration, expected):
    assert native._inference_options(mode, duration) == expected


@pytest.mark.parametrize('mode,duration', [
    ('full-attention', 0), ('full-attention', 30001), ('full-attention', True),
    ('full-attention', 30000.0), ('auto', 5000), (None, 5000), ([], 5000),
])
def test_unknown_or_unmeasured_native_mode_refused(mode, duration):
    with pytest.raises(ValueError):
        native._inference_options(mode, duration)


def test_full_attention_native_child_retains_mode_through_save_reopen_export(environment, tmp_path):
    env = environment
    before = deepcopy(env['project'])
    result = env['run'](inference_mode='full-attention')
    assert env['project'] == before
    args, _ = env['calls'][0]
    assert '--offline' in args and '--preset' not in args
    assert result['speaker_annotation']['runtime']['inference_mode'] == 'full-attention'
    saved = tmp_path / 'full-attention.json'
    subtitles.save_project(result, saved, private_root=env['root'])
    reopened, _ = subtitles.load_project(saved)
    assert reopened == result
    subtitles.export_project(reopened, tmp_path / 'full-attention-export', private_root=env['root'])
    assert json.loads((tmp_path / 'full-attention-export/subtitle-project.json').read_text(encoding='utf-8')) == result
    for invalid in ('streaming', 'unknown', None, [], True):
        damaged = deepcopy(result)
        damaged['speaker_annotation']['runtime']['inference_mode'] = invalid
        with pytest.raises(ValueError):
            subtitles.validate_project(damaged)
    assert_clean(env)


def test_invalid_mode_never_launches_owned_child(environment):
    env = environment
    with pytest.raises(ValueError, match='supported local speaker detection mode'):
        env['run'](inference_mode='unknown')
    assert env['calls'] == []
    assert_clean(env)


@pytest.mark.parametrize('duration_ms', [30001, 60000])
def test_long_streaming_recording_is_one_owned_call_with_global_timestamps(
        environment, tmp_path, monkeypatch, duration_ms):
    """Source/owned synthetic child contract; not a neural identity-quality claim."""
    env = environment
    frames = duration_ms * 16
    write_wav(env['media'], frames=frames)
    env['project']['duration_ms'] = duration_ms
    env['project']['source']['input_sha256'] = sha256(env['media'].read_bytes()).hexdigest()
    start_ms = duration_ms - 1000
    env['project']['cues'][-1].update(start_ms=start_ms, end_ms=duration_ms)
    start = f'{start_ms // 1000}.{start_ms % 1000:03d}'
    anchor = "        ('4.000', '1.000', 'speaker_1'),"
    assert WORKER.count(anchor) == 1
    worker = WORKER.replace(anchor, anchor + "\n        (" + repr(start) + ", '1.000', 'speaker_1'),")
    (tmp_path / 'native_protocol.py').write_text(worker, encoding='utf-8')
    original_run = native.capture_process.run_process
    observed_frames = []
    def inspect(args, **kwargs):
        with wave.open(args[2], 'rb') as audio:
            observed_frames.append(audio.getnframes())
        return original_run(args, **kwargs)
    monkeypatch.setattr(native.capture_process, 'run_process', inspect)
    before = deepcopy(env['project'])
    result = env['run']()
    assert env['project'] == before
    assert observed_frames == [frames]
    assert len(env['calls']) == 1
    args, _ = env['calls'][0]
    assert '--preset' in args and '--offline' not in args
    annotation = result['speaker_annotation']['observation']
    assert annotation['duration_ms'] == duration_ms
    assert annotation['speakers'][-1] == dict(
        speaker='speaker_1', start_ms=start_ms, end_ms=duration_ms)
    assert 'speaker_1' in result['cues'][0]['speakers']
    assert result['cues'][-1]['speakers'] == ['speaker_1']
    assert_clean(env)


def test_long_full_attention_refusal_cannot_fallback_or_launch(environment):
    env = environment
    env['project']['duration_ms'] = 30001
    before = deepcopy(env['project'])
    with pytest.raises(ValueError, match='30-second'):
        env['run'](inference_mode='full-attention')
    assert env['project'] == before
    assert env['calls'] == []
    assert_clean(env)


@pytest.mark.parametrize('indexes', [(1, 2), (1, 2, 3)])
def test_ambiguous_audio_tracks_never_decode_or_apply_labels(environment, tmp_path, monkeypatch, indexes):
    from types import SimpleNamespace
    env = environment
    env['media'].write_bytes(b'encoded synthetic multitrack MOV fixture')
    env['project']['source']['input_sha256'] = sha256(env['media'].read_bytes()).hexdigest()
    original = deepcopy(env['project'])
    @contextmanager
    def processors(**kwargs):
        yield tmp_path / 'ffmpeg', tmp_path / 'ffprobe', ('1' * 64, '2' * 64)
    monkeypatch.setattr(native.media_worker, 'processors', processors)
    monkeypatch.setattr(native.media_worker, 'probe_media', lambda *args, **kwargs:
        ('mov', True, tuple(SimpleNamespace(index=i) for i in indexes)))
    def forbidden(*args, **kwargs):
        pytest.fail('ambiguous track reached decoder or native engine')
    monkeypatch.setattr(native, '_run', forbidden)
    with pytest.raises(native.AmbiguousDiarizationAudio, match='multiple audio tracks'):
        env['run']()
    assert env['project'] == original and env['calls'] == []
    assert_clean(env)


@pytest.mark.parametrize('container,stop_at', [('asf', 1), ('asf', 2), ('asf', 5), ('ogg', 2), ('mp3', 2)])
def test_stop_inside_media_extent_uses_public_cancellation_contract(
        environment, monkeypatch, container, stop_at):
    from types import SimpleNamespace
    env = environment
    env['media'].write_bytes(b'encoded fixture requiring media validation')
    env['project']['source']['input_sha256'] = sha256(env['media'].read_bytes()).hexdigest()
    original = deepcopy(env['project'])
    stop = threading.Event()
    checks = []

    @contextmanager
    def processors(**kwargs):
        yield env['media'].parent / 'ffmpeg', env['media'].parent / 'ffprobe', ('1' * 64, '2' * 64)

    def extent(stream, *, cancelled):
        for i in range(1, 6):
            checks.append(i)
            if i == stop_at:
                stop.set()
            native.media_worker.check(cancelled)

    monkeypatch.setattr(native.media_worker, 'processors', processors)
    monkeypatch.setattr(native.media_worker, 'probe_media', lambda *args, **kwargs:
        (container, False, (SimpleNamespace(index=0),)))
    monkeypatch.setattr(native.media_worker, 'check_' + container + '_extent', extent)

    def forbidden(*args, **kwargs):
        pytest.fail('Cancelled media validation reached decoder or native engine')

    monkeypatch.setattr(native, '_run', forbidden)
    with pytest.raises(InterruptedError, match='project was not changed') as captured:
        env['run'](cancelled=stop.is_set)
    assert isinstance(captured.value.__cause__, InterruptedError)
    assert str(captured.value.__cause__) == 'Media conversion stopped; completed results are retained.'
    assert checks == list(range(1, stop_at + 1))
    assert env['project'] == original and env['calls'] == []
    assert_clean(env)

@pytest.mark.parametrize('phase', ['processors', 'probe', 'unrelated'])
def test_media_preparation_interruption_preserves_cancel_or_original_error(
        environment, monkeypatch, phase):
    env = environment
    env['media'].write_bytes(b'encoded fixture requiring media preparation')
    env['project']['source']['input_sha256'] = sha256(env['media'].read_bytes()).hexdigest()
    original = deepcopy(env['project'])
    stop = threading.Event()
    unrelated = InterruptedError('unrelated I/O interruption')

    @contextmanager
    def processors(**kwargs):
        if phase == 'processors':
            stop.set()
            native.media_worker.check(kwargs['cancelled'])
        yield env['media'].parent / 'ffmpeg', env['media'].parent / 'ffprobe', ('1' * 64, '2' * 64)

    def probe(*args, **kwargs):
        if phase == 'unrelated':
            raise unrelated
        stop.set()
        native.media_worker.check(kwargs['cancelled'])

    def forbidden(*args, **kwargs):
        pytest.fail('Interrupted media preparation reached decoder or native engine')

    monkeypatch.setattr(native.media_worker, 'processors', processors)
    monkeypatch.setattr(native.media_worker, 'probe_media', probe)
    monkeypatch.setattr(native, '_run', forbidden)
    with pytest.raises(InterruptedError) as captured:
        env['run'](cancelled=stop.is_set)
    if phase == 'unrelated':
        assert captured.value is unrelated
    else:
        assert 'project was not changed' in str(captured.value)
        assert str(captured.value.__cause__) == 'Media conversion stopped; completed results are retained.'
    assert env['project'] == original and env['calls'] == []
    assert_clean(env)
