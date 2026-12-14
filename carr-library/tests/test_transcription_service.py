"""Real filesystem/process proofs for the neutral supplied-worker supervisor.

The child below is a deliberately synthetic protocol peer, not Whisper, and
does not decode audio or qualify any model/language. Private model-loop tests
and actual ASR inference remain separate acceptance gates.
"""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import time

import pytest

from carr_library.audio.jobs import atomic_json, project_lock, read_json
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.audio.models import canonical
from carr_library import transcription_service as service
from carr_library.transcription_receipt import DEFAULT_SETTINGS, PROTOCOL
from carr_library.transcription_state import read_definition, validate_definition


PROTOCOL_HELPERS = r"""
import hashlib, json, os, stat, sys, time
from pathlib import Path
def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
def digest(value):
    return hashlib.sha256(value).hexdigest()
def binding(path):
    try:
        before = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or getattr(before, 'st_file_attributes', 0) & 0x400
            or before.st_size > 1024 * 1024):
        raise ValueError('Synthetic status is not a bounded independent regular file.')
    # Match the production identity_timestamp_ns contract. CPython 3.12+
    # Windows can expose change time on the handle but creation time on
    # lstat. The standalone synthetic peer still compares exact byte hashes.
    def identity(info):
        stamp = getattr(info, 'st_birthtime_ns', info.st_ctime_ns) if os.name == 'nt' else info.st_ctime_ns
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
                stamp, info.st_mode, info.st_nlink)
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        data = stream.read(1024 * 1024 + 1)
        after = os.fstat(stream.fileno())
    if (identity(before) != identity(opened) or identity(before) != identity(after)
            or identity(before) != identity(path.lstat()) or len(data) != before.st_size):
        raise ValueError('Synthetic status changed while its binding was captured.')
    return identity(before), digest(data)
def replace_status(stage, path):
    if path.name != 'job_status.json' or stage.parent != path.parent:
        raise ValueError('Synthetic status needs its same-directory owned stage.')
    parent = path.parent.lstat()
    if (not stat.S_ISDIR(parent.st_mode)
            or getattr(parent, 'st_file_attributes', 0) & 0x400):
        raise ValueError('Synthetic status needs its original local parent.')
    parent_identity = parent.st_dev, parent.st_ino
    original_stage, original_target = binding(stage), binding(path)
    if original_stage is None:
        raise ValueError('Synthetic status lost its owned stage.')
    deadline, last_error = time.monotonic() + 2, None
    while True:
        if last_error is not None and time.monotonic() >= deadline:
            raise last_error
        current_parent = path.parent.lstat()
        if ((current_parent.st_dev, current_parent.st_ino) != parent_identity
                or not stat.S_ISDIR(current_parent.st_mode)
                or getattr(current_parent, 'st_file_attributes', 0) & 0x400
                or binding(stage) != original_stage or binding(path) != original_target):
            raise ValueError('Synthetic status publication lost its captured file bindings.')
        if last_error is not None and time.monotonic() >= deadline:
            raise last_error
        try:
            os.replace(stage, path)
            return
        except OSError as error:
            if getattr(error, 'winerror', None) not in (5, 32):
                raise
            last_error = error
            if globals().get('mode') == 'held_status':
                (path.parent / 'status-retry.flag').write_bytes(b'')
            time.sleep(.01)
def write(path, value):
    stage = path.with_name(path.name + '.synthetic-part')
    with stage.open('xb') as stream:
        stream.write(canonical(value).encode('utf-8'))
        stream.flush()
        os.fsync(stream.fileno())
    if path.name == 'job_status.json':
        replacing = path.exists()
        if replacing and globals().get('mode') == 'held_status':
            (path.parent / 'status-attempt.flag').write_bytes(b'')
        replace_status(stage, path)
        if replacing and globals().get('mode') == 'held_status':
            (path.parent / 'status-replaced.flag').write_bytes(b'')
    else:
        os.replace(stage, path)
"""


CHILD = PROTOCOL_HELPERS + r"""
job = Path(sys.argv[sys.argv.index('--job-dir') + 1])
config_path = job / 'job_config.json'
config = json.loads(config_path.read_text(encoding='utf-8'))
settings = config['settings']
runtime = Path(config['runtime_manifest'])
manifest = json.loads(runtime.read_text(encoding='utf-8'))
prefix = manifest['settings']['models_dir'] + '/' + settings['model'] + '/'
model = {name[len(prefix):]: checksum for name, checksum in manifest['files'].items() if name.startswith(prefix)}
model_sha = digest(canonical(model).encode('utf-8'))
mode = (Path(__file__).parent / 'behavior.txt').read_text(encoding='ascii')
if mode == 'utf8_streams':
    # This real isolated child has disk-backed pipes, as the Windows worker does.
    # -I ignores PYTHONUTF8; the supervisor must select UTF-8 in its argv.
    assert sys.flags.utf8_mode == 1
    assert sys.stdout.encoding.lower().replace('_', '-') == 'utf-8'
    assert sys.stderr.encoding.lower().replace('_', '-') == 'utf-8'
    print('Синтетична перевірка стандартних потоків — UTF-8.', flush=True)
    print('Синтетичний діагностичний потік — UTF-8.', file=sys.stderr, flush=True)
protocol = 'supplied-whisper-v43-hardened-1'
status = dict(protocol=protocol, run_id=config['run_id'], state='processing', done=0,
              failed=0, total=len(config['inputs']), active_files=[])
write(job / 'job_status.json', status)
if mode == 'signal_kill':
    import signal
    os.kill(os.getpid(), signal.SIGKILL)
if mode == 'windows_terminate':
    import ctypes
    from ctypes import wintypes
    assert os.name == 'nt'
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.TerminateProcess.restype = wintypes.BOOL
    # Deliberately stop only this synthetic child with a private DWORD code.
    # This exercises actual native exit observation, not a guessed crash cause.
    if not kernel.TerminateProcess(kernel.GetCurrentProcess(), 0xE0000042):
        raise ctypes.WinError(ctypes.get_last_error())
    raise AssertionError('The synthetic native termination unexpectedly returned.')
if mode == 'diagnostic_limit':
    sys.stderr.write('SYNTHETIC-CHILD-OUTPUT-NOT-FOR-RETENTION\n' * 8192)
    sys.stderr.flush()
if mode == 'held_status':
    deadline = time.monotonic() + 5
    while not (job / 'status-reader.flag').exists():
        if time.monotonic() >= deadline:
            raise RuntimeError('The synthetic status reader did not reach its barrier.')
        time.sleep(.01)
if mode in ('wait', 'diagnostic_limit'):
    while not (job / 'stop.flag').exists():
        time.sleep(.01)
    status['state'] = 'зупинено'
    write(job / 'job_status.json', status)
    raise SystemExit(130)
if mode == 'status_race':
    time.sleep(.25)
if mode == 'zero_only':
    status.update(state='завершено', done=len(config['inputs']))
    write(job / 'job_status.json', status)
    raise SystemExit(0)
owner = dict(job_dir=str(job), protocol=protocol)
root = Path(config['results_root']) / 'verified-v43' / digest(canonical(owner).encode('utf-8'))[:24]
root.mkdir(parents=True, exist_ok=True)
write(root / 'owner.json', dict(schema='supplied-whisper-v43-integrity/1/owner',
    payload=owner, sha256=digest(canonical(owner).encode('utf-8'))))
outputs = []
for format in ('txt', 'srt', 'vtt', 'json'):
    if not settings['output_' + format]:
        continue
    groups = [[index] for index in range(len(config['inputs']))]
    if format == 'txt' and settings['output_mode'] == 'one_whole_job':
        groups = [list(range(len(config['inputs'])))]
    elif format == 'txt' and settings['output_mode'] == 'one_per_folder':
        grouped = {}
        for index, row in enumerate(config['inputs']):
            grouped.setdefault(row['root'], []).append(index)
        groups = list(grouped.values())
    for number, indices in enumerate(groups):
        relative = 'output-' + str(number) + '.' + format
        data = ('Synthetic protocol text; не реальна транскрипція. ' + str(indices) + '\n').encode('utf-8')
        if mode in ('timed_json', 'timed_json_edges', 'timed_json_empty') and format == 'json':
            transcript = dict(text='Добрий день. Hello world.', duration=4.0,
                segments=[dict(start=0.25, end=1.5, text='Добрий день.'),
                          dict(start=2.0, end=3.75, text='Hello world.')])
            if mode == 'timed_json_edges':
                transcript['segments'][0]['end'] = 0.25
                transcript['segments'][1]['end'] = 4.75
            elif mode == 'timed_json_empty':
                transcript.update(text='', duration=0.0, segments=[])
            data = json.dumps(transcript, ensure_ascii=False).encode('utf-8')
        (root / relative).write_bytes(data)
        outputs.append(dict(path=relative, format=format, source_indexes=indices,
                            bytes=len(data), sha256=digest(data)))
if mode == 'nonzero':
    raise SystemExit(3)
payload = dict(run_id=config['run_id'], job_root=str(job),
    job_config_sha256=digest(config_path.read_bytes()), results_root=str(root),
    output_settings={key: settings[key] for key in
        ('output_mode','include_headers','output_txt','output_srt','output_vtt','output_json')},
    inputs=[dict(row, effective_settings=settings, model_sha256=model_sha,
                 runtime_sha256=config['runtime_manifest_sha256']) for row in config['inputs']],
    outputs=outputs)
receipt = dict(schema=protocol, payload=payload, sha256=digest(canonical(payload).encode('utf-8')))
receipt_path = job / 'logs' / 'completion-v1.json'
write(receipt_path, receipt)
status.update(state='завершено', done=len(config['inputs']),
              completion_sha256=digest(receipt_path.read_bytes()))
write(job / 'job_status.json', status)
if mode == 'tamper':
    (root / outputs[0]['path']).write_bytes(b'changed after receipt')
"""


def checksum(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def prepared_environment(tmp_path):
    def make(mode='success', *, settings=None):
        root = tmp_path / ('runtime-' + mode)
        root.mkdir()
        assets = {
            'python-fixture': b'Nonexecutable inventory fixture; process tests explicitly bind the test interpreter.',
            'worker.py': CHILD.encode('utf-8'),
            'behavior.txt': mode.encode('ascii'),
            'models/small/model.bin': b'SYNTHETIC MODEL BYTES, NOT WEIGHTS',
            'models/small/config.json': b'{}',
            'models/small/tokenizer.json': b'{}',
        }
        for name, raw in assets.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        manifest = dict(schema_version=1, engine='supplied-whisper', model_id='synthetic-protocol-peer',
            revision='a' * 40, license='TEST FIXTURE', license_accepted=True, trusted_weights=True,
            files={name: checksum(raw) for name, raw in assets.items()},
            settings=dict(protocol=PROTOCOL, interpreter='python-fixture', worker='worker.py',
                          models_dir='models', model='small', languages=['uk', 'en'],
                          devices=['cpu'], compute_types=['int8'], tasks=['transcribe', 'translate']))
        manifest_path = root / 'manifest.json'
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        library = tmp_path / ('library-' + mode)
        library.mkdir()
        source = tmp_path / ('Джерело ü ' + mode + '.mp3')
        source.write_bytes(b'Synthetic retained input; no audio decoding is performed.')
        settings = {**DEFAULT_SETTINGS, **(settings or {})}
        return service.TranscriptionService(library), manifest_path, source, settings
    return make


@pytest.fixture
def real_protocol_child(monkeypatch):
    reviewed = service.review_runtime
    calls = []

    def selected(*args, **kwargs):
        value = reviewed(*args, **kwargs)
        calls.append(value.manifest.manifest_sha256)
        # Only this test substitution enables our harmless synthetic protocol
        # script. Production always executes its manifest-listed interpreter.
        return replace(value, interpreter=Path(sys.executable))

    monkeypatch.setattr(service, 'review_runtime', selected)
    return calls


def test_owned_worker_completes_and_reopens_a_deep_unicode_job(prepared_environment, real_protocol_child, tmp_path):
    _, manifest, source, settings = prepared_environment()
    library = tmp_path / ('Бібліотека ' + 'я' * 64) / ('Аудіопроєкти ' + 'и' * 64) / ('Матеріали ' + 'і' * 64)
    library.mkdir(parents=True)
    app = service.TranscriptionService(library)
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    assert len(str(job).encode('utf-16-le')) // 2 >= 260
    result = app.run(identity, manifest, timeout=15)
    assert result['outputs'] == app.completed(identity)['outputs']
    assert any(row['format'] == 'txt' for row in result['outputs'])


def test_standalone_status_peer_matches_native_path_and_handle_binding(tmp_path):
    from carr_library.native_file_metadata import identity_timestamp_ns
    namespace = {}
    exec(PROTOCOL_HELPERS, namespace)
    status = tmp_path / 'job_status.json'
    status.write_bytes(b'{"state":"processing"}')
    before = status.lstat()
    with status.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        assert identity_timestamp_ns(before) == identity_timestamp_ns(opened)
    original = namespace['binding'](status)
    assert original[1] == checksum(status.read_bytes())
    status.write_bytes(b'{"state":"processing"}'.replace(b'processing', b'finished!!'))
    assert namespace['binding'](status)[1] != original[1]


def test_actual_status_writer_waits_for_an_open_snapshot_without_mutating_it(
        prepared_environment, real_protocol_child, monkeypatch):
    from carr_library.audio.jobs import _open_json_file

    app, manifest, source, settings = prepared_environment('held_status')
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    actual_read = service._read_json_snapshot
    snapshots = []

    def held_snapshot(path, **options):
        if Path(path) == job / 'job_status.json' and not snapshots:
            with _open_json_file(Path(path)) as stream:
                first = stream.read()
                assert json.loads(first)['state'] == 'processing'
                snapshots.append(first)
                (job / 'status-reader.flag').write_bytes(b'')
                deadline = time.monotonic() + 5
                while not ((job / 'status-retry.flag').exists()
                           or (job / 'status-replaced.flag').exists()):
                    assert time.monotonic() < deadline, 'The actual status writer did not reach publication.'
                    time.sleep(.01)
                assert (job / 'status-attempt.flag').exists()
                if os.name == 'nt':
                    # MoveFileEx cannot replace this open snapshot even though
                    # it shares deletion. This is real native contention.
                    assert (job / 'status-retry.flag').exists()
                    assert not (job / 'status-replaced.flag').exists()
                stream.seek(0)
                assert stream.read() == first
        return actual_read(path, **options)

    monkeypatch.setattr(service, '_read_json_snapshot', held_snapshot)
    result = app.run(identity, manifest, timeout=10)
    assert len(snapshots) == 1
    assert (job / 'status-replaced.flag').exists()
    assert read_json(job / 'job_status.json')['state'] == 'завершено'
    assert result['output_count'] == 1
    assert read_json(job / 'execution.json')['exit_code'] == 0


@pytest.mark.parametrize('winerror', [5, 32])
def test_status_peer_retries_only_the_same_owned_stage(tmp_path, monkeypatch, winerror):
    namespace = {}
    exec(PROTOCOL_HELPERS, namespace)
    status = tmp_path / 'job_status.json'
    namespace['write'](status, {'state': 'processing'})
    old = status.read_bytes()
    actual_replace, attempts = os.replace, []

    def briefly_shared(stage, destination):
        attempts.append((Path(stage).stat().st_ino, Path(stage).read_bytes()))
        if len(attempts) == 1:
            assert status.read_bytes() == old
            error = PermissionError('Synthetic Windows status contention.')
            error.winerror = winerror
            raise error
        return actual_replace(stage, destination)

    monkeypatch.setattr(os, 'replace', briefly_shared)
    namespace['write'](status, {'state': 'complete'})
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    assert json.loads(status.read_bytes()) == {'state': 'complete'}


@pytest.mark.parametrize('case', ['unrelated-error', 'changed-stage', 'changed-target', 'deadline'])
def test_status_peer_never_retries_unbound_publication(tmp_path, monkeypatch, case):
    namespace = {}
    exec(PROTOCOL_HELPERS, namespace)
    status = tmp_path / 'job_status.json'
    namespace['write'](status, {'state': 'processing'})
    old, attempts = status.read_bytes(), []
    ticks = iter((0, 3)) if case == 'deadline' else None
    if ticks is not None:
        monkeypatch.setattr(namespace['time'], 'monotonic', lambda: next(ticks))

    def denied(stage, destination):
        attempts.append(Path(stage))
        if case == 'changed-stage':
            Path(stage).write_bytes(b'changed retained stage')
        elif case == 'changed-target':
            status.write_bytes(b'changed concurrent target')
        error = PermissionError('Synthetic status publication refusal.')
        error.winerror = 123 if case == 'unrelated-error' else 5
        raise error

    monkeypatch.setattr(os, 'replace', denied)
    with pytest.raises((PermissionError, ValueError)):
        namespace['write'](status, {'state': 'complete'})
    assert len(attempts) == 1 and attempts[0].is_file()
    assert status.read_bytes() == (b'changed concurrent target' if case == 'changed-target' else old)


def test_complete_manifest_accepts_only_explicit_reviewed_local_assets(prepared_environment):
    _, manifest, _, settings = prepared_environment()
    runtime = service.review_runtime(manifest, settings)
    assert runtime.manifest.engine == 'supplied-whisper'
    inventory = {name[len('models/small/'):]: digest for name, digest in runtime.manifest.files
                 if name.startswith('models/small/')}
    assert runtime.model_sha256 == checksum(canonical(inventory).encode())
    assert runtime.interpreter.name == 'python-fixture'
    assert runtime.worker.name == 'worker.py'


@pytest.mark.parametrize('change', ['license', 'trust', 'model_bytes', 'extra_file', 'language', 'device', 'protocol'])
def test_runtime_admission_fails_before_any_engine_launch(prepared_environment, change, monkeypatch):
    _, path, _, settings = prepared_environment()
    raw = json.loads(path.read_text())
    if change == 'license':
        raw['license_accepted'] = False
    elif change == 'trust':
        raw['trusted_weights'] = False
    elif change == 'model_bytes':
        (path.parent / 'models/small/model.bin').write_bytes(b'OTHER CHECKPOINT')
    elif change == 'extra_file':
        (path.parent / 'undeclared.py').write_text('raise RuntimeError')
    elif change == 'language':
        settings['language'] = 'pl'
    elif change == 'device':
        settings['device'] = 'cuda'
    elif change == 'protocol':
        raw['settings']['protocol'] = 'legacy-worker'
    path.write_text(json.dumps(raw), encoding='utf-8')
    monkeypatch.setattr(service.subprocess, 'Popen', lambda *a, **k: pytest.fail('Runtime admission must precede execution.'))
    with pytest.raises(ValueError):
        service.review_runtime(path, settings)


def test_pending_job_owns_inputs_and_preserves_originals(prepared_environment):
    app, manifest, source, settings = prepared_environment()
    original = source.read_bytes()
    identity = app.prepare([source], manifest, settings, title='Архів ü')
    job = app._job(identity)
    value = read_definition(job)
    retained = job / value['inputs'][0]['path']
    assert retained.read_bytes() == original
    assert retained.stat().st_ino != source.stat().st_ino
    assert value['source_provenance'][0]['path'] == str(source)
    assert value['source_provenance'][0]['sha256'] == checksum(original)
    source.unlink()
    assert read_definition(job) == value
    assert app.jobs() == ({'id': identity, 'title': 'Архів ü', 'inputs': 1},)


def test_explicit_folder_selection_does_not_adopt_later_files(prepared_environment):
    app, manifest, source, settings = prepared_environment()
    folder = source.parent / 'folder'
    folder.mkdir()
    selected = folder / 'chosen.MP3'
    source.rename(selected)
    (folder / 'ignored.txt').write_text('Not an audio input.')
    identity = app.prepare([folder], manifest, settings)
    (folder / 'later.wav').write_bytes(b'not selected')
    value = read_definition(app._job(identity))
    assert len(value['inputs']) == 1
    assert value['inputs'][0]['relative'] == 'chosen.MP3'


@pytest.mark.parametrize('case', ['overlap', 'empty', 'unsupported', 'cancel'])
def test_invalid_selection_does_not_publish_a_job(prepared_environment, case):
    app, manifest, source, settings = prepared_environment()
    sources = [source, source] if case == 'overlap' else [source]
    if case == 'empty':
        source.write_bytes(b'')
    if case == 'unsupported':
        changed = source.with_suffix('.txt')
        source.rename(changed)
        sources = [changed]
    with pytest.raises((ValueError, InterruptedError)):
        app.prepare(sources, manifest, settings, cancelled=lambda: case == 'cancel')
    assert app.jobs() == ()


def test_copy_failure_removes_only_owned_preparation(prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    original, copy = source.read_bytes(), service.publish_new

    def fail_after_copy(*args, **kwargs):
        copy(*args, **kwargs)
        raise OSError('Synthetic stage failure')

    monkeypatch.setattr(service, 'publish_new', fail_after_copy)
    with pytest.raises(OSError):
        app.prepare([source], manifest, settings)
    assert source.read_bytes() == original
    assert app.jobs() == ()
    assert not list(app.root.glob('.prepare-*'))


def test_post_move_sync_failure_retains_recoverable_published_job(prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    publish = service.publish_noreplace

    def moved_then_failed(stage, target, **kwargs):
        publish(stage, target, **kwargs)
        if target.parent == app.root and target.is_dir():
            raise OSError('Synthetic directory sync failure')

    monkeypatch.setattr(service, 'publish_noreplace', moved_then_failed)
    with pytest.raises(OSError):
        app.prepare([source], manifest, settings)
    rows = app.jobs()
    assert len(rows) == 1
    value = read_definition(app._job(rows[0]['id']))
    assert (app._job(rows[0]['id']) / value['inputs'][0]['path']).read_bytes() == source.read_bytes()


@pytest.mark.parametrize('output_mode,expected', [('separate', 8), ('one_per_folder', 7), ('one_whole_job', 7)])
def test_actual_child_exit_and_complete_receipt_accept_all_selected_formats(
        prepared_environment, real_protocol_child, output_mode, expected):
    settings = dict(output_mode=output_mode, output_srt=True, output_vtt=True, output_json=True)
    app, manifest, source, settings = prepared_environment(settings=settings)
    second = source.with_name('Другий ü.mp3')
    second.write_bytes(b'Second synthetic selected input.')
    identity = app.prepare([source, second], manifest, settings)
    original = source.read_bytes()
    result = app.run(identity, manifest, timeout=10)
    assert result['input_count'] == 2 and result['output_count'] == expected
    assert read_json(app._job(identity) / 'execution.json')['exit_code'] == 0
    assert source.read_bytes() == original
    assert real_protocol_child  # Both preparation and execution reviewed inventories.
    copied = app.reading_copy(identity, result['outputs'][0]['path'])
    assert copied.original_path and copied.current_text.startswith('Synthetic protocol text;')
    assert copied.source_location is None


def test_supplied_python_uses_utf8_for_actual_redirected_streams(
        prepared_environment, real_protocol_child, monkeypatch):
    # An environment toggle cannot establish the protocol under isolated Python.
    monkeypatch.setenv('PYTHONUTF8', '0')
    app, manifest, source, settings = prepared_environment('utf8_streams')
    identity = app.prepare([source], manifest, settings)
    result = app.run(identity, manifest, timeout=10)
    assert result['input_count'] == 1 and result['output_count'] == 1
    assert read_json(app._job(identity) / 'execution.json')['exit_code'] == 0
    assert app.completed(identity)['outputs'] == result['outputs']
    assert source.read_bytes() == b'Synthetic retained input; no audio decoding is performed.'


@pytest.mark.parametrize('mode', ['zero_only', 'nonzero', 'tamper'])
def test_exit_zero_alone_or_partial_outputs_never_complete(prepared_environment, real_protocol_child, mode):
    app, manifest, source, settings = prepared_environment(mode)
    identity = app.prepare([source], manifest, settings)
    with pytest.raises((ValueError, RuntimeError, FileNotFoundError)):
        app.run(identity, manifest, timeout=10)
    state = read_json(app._job(identity) / 'execution.json')
    assert state['state'] == 'failed' and state['exit_code'] == (3 if mode == 'nonzero' else 0)
    assert state['termination'] == dict(
        phase='running' if mode == 'nonzero' else 'finalizing',
        reason='worker_exit' if mode == 'nonzero' else 'finalization_error',
        exit_observation='before_cleanup')
    assert read_definition(app._job(identity))['inputs'][0]['sha256'] == checksum(source.read_bytes())
    with pytest.raises((ValueError, FileNotFoundError)):
        app.completed(identity)


@pytest.mark.parametrize('use_event', [False, True])
def test_real_child_stop_is_acknowledged_and_retains_restart_inputs(
        prepared_environment, real_protocol_child, use_event):
    app, manifest, source, settings = prepared_environment('wait')
    identity = app.prepare([source], manifest, settings)
    cancelled = threading.Event()
    requested = []

    def advanced(done, total, phase):
        if requested:
            return
        requested.append(True)
        if use_event:
            cancelled.set()
        else:
            app.control(identity, 'stop')

    started = time.monotonic()
    with pytest.raises(InterruptedError):
        app.run(identity, manifest, cancelled=cancelled.is_set, progress=advanced, timeout=10)
    assert time.monotonic() - started < 8
    assert requested
    assert read_json(app._job(identity) / 'execution.json')['state'] == 'cancelled'
    assert read_definition(app._job(identity))['inputs'][0]['sha256'] == checksum(source.read_bytes())


def test_observational_status_replacement_does_not_kill_healthy_worker(
        prepared_environment, real_protocol_child, monkeypatch):
    app, manifest, source, settings = prepared_environment('status_race')
    identity = app.prepare([source], manifest, settings)
    snapshot, races = service._read_json_snapshot, []

    def replaced(path, **kwargs):
        value, checksum = snapshot(path, **kwargs)
        if Path(path).name == 'job_status.json' and value.get('state') == 'processing':
            races.append(True)
            raise ValueError('Synthetic atomic status replacement during observation.')
        return value, checksum

    monkeypatch.setattr(service, '_read_json_snapshot', replaced)
    assert app.run(identity, manifest, timeout=10)['output_count'] == 1
    assert races


def test_restart_archives_prior_bindings_and_live_settings(prepared_environment, real_protocol_child):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    first = app.run(identity, manifest, timeout=10)
    job = app._job(identity)
    old_definition = (job / 'job.json').read_bytes()
    old_receipt = (job / 'logs/completion-v1.json').read_bytes()
    atomic_json(job / 'settings_live.json', {'language': 'ru'})
    second = app.run(identity, manifest, timeout=10)
    assert first['run_id'] != second['run_id']
    history = list((job / 'history').iterdir())
    assert len(history) == 1
    assert (history[0] / 'completion-v1.json').read_bytes() == old_receipt
    assert read_json(history[0] / 'settings_live.json') == {'language': 'ru'}
    assert not (job / 'settings_live.json').exists()
    assert (job / 'job.json').read_bytes() == old_definition


def test_changed_input_fails_before_restart(prepared_environment, real_protocol_child, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    definition = read_definition(job)
    (job / definition['inputs'][0]['path']).write_bytes(b'changed retained input')
    monkeypatch.setattr(service.subprocess, 'Popen', lambda *a, **k: pytest.fail('Changed inputs must not launch.'))
    with pytest.raises(ValueError):
        app.run(identity, manifest, timeout=10)


def test_existing_project_admission_prevents_second_supervisor(prepared_environment, real_protocol_child):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    with project_lock(app.root):
        with pytest.raises(RuntimeError):
            app.run(identity, manifest, timeout=10)
    assert not (app._job(identity) / 'job_config.json').exists()


def test_saved_config_must_remain_bound_to_immutable_settings(prepared_environment, real_protocol_child):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    app.run(identity, manifest, timeout=10)
    path = app._job(identity) / 'job_config.json'
    config = read_json(path)
    config['settings']['language'] = 'ru'
    atomic_json(path, config)
    with pytest.raises(ValueError):
        app.completed(identity)


@pytest.mark.parametrize('field,value', [
    ('path', '../outside.mp3'), ('root', 'inputs/../outside'), ('bytes', True), ('sha256', 'a' * 63),
])
def test_portable_definition_rejects_invalid_owned_bindings(prepared_environment, field, value):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    definition = read_definition(app._job(identity))
    definition['inputs'][0][field] = value
    with pytest.raises(ValueError):
        validate_definition(definition)


def test_runtime_removed_after_accepted_execution_does_not_destroy_saved_transcript(
        prepared_environment, real_protocol_child):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    result = app.run(identity, manifest, timeout=10)
    manifest.unlink()
    copied = app.reading_copy(identity, result['outputs'][0]['path'])
    assert copied.current_text.startswith('Synthetic protocol text;')
    with pytest.raises((ValueError, FileNotFoundError)):
        app.run(identity, manifest, timeout=10)


def test_restored_owned_inputs_support_fresh_execution_with_historical_bindings(
        prepared_environment, real_protocol_child, tmp_path):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    first = app.run(identity, manifest, timeout=10)
    source.unlink()
    restored_root = tmp_path / 'restored library ü'
    shutil.copytree(app.library_root, restored_root)
    restored = service.TranscriptionService(restored_root)
    second = restored.run(identity, manifest, timeout=10)
    assert first['run_id'] != second['run_id']
    assert second['job_root'] == str(restored._job(identity))
    assert read_definition(restored._job(identity))['source_provenance'][0]['path'] == str(source)
    assert list((restored._job(identity) / 'history').iterdir())


def test_preparation_reserves_worker_capture_space_before_copy(prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    size = source.stat().st_size
    real = service.shutil.disk_usage(app.library_root)
    # Enough for the retained original, but not for the worker's independent
    # immutable inference copy and the same metadata/output reserve.
    monkeypatch.setattr(service.shutil, 'disk_usage',
                        lambda path: real._replace(free=size + 32 * 1024**2))
    with pytest.raises(OSError):
        app.prepare([source], manifest, settings)
    assert app.jobs() == ()
    assert source.exists()


def test_restored_completed_transcript_is_readable_without_old_runtime(
        prepared_environment, real_protocol_child, tmp_path):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    result = app.run(identity, manifest, timeout=10)
    destination = tmp_path / 'restored readable ü'
    shutil.copytree(app.library_root, destination)
    shutil.rmtree(app.library_root)
    shutil.rmtree(manifest.parent)
    source.unlink()
    restored = service.TranscriptionService(destination)
    accepted = restored.completed(identity)
    assert accepted['historical'] and not accepted['runtime_current_verified']
    copied = restored.reading_copy(identity, result['outputs'][0]['path'])
    assert copied.original_path.startswith(str(destination))
    assert copied.current_text.startswith('Synthetic protocol text;')


def test_progress_observer_failure_does_not_revoke_a_verified_execution(prepared_environment, real_protocol_child):
    app, manifest, source, settings = prepared_environment('status_race')
    identity = app.prepare([source], manifest, settings)
    observed = []
    def broken_observer(*values):
        observed.append(values)
        raise RuntimeError('Synthetic display callback failed.')
    result = app.run(identity, manifest, progress=broken_observer, timeout=10)
    assert observed and result['output_count'] == 1
    assert app.completed(identity)['completion_sha256'] == result['completion_sha256']


def test_parallel_preparation_reserves_each_simultaneous_worker_capture(prepared_environment, monkeypatch):
    from types import SimpleNamespace
    app, manifest, source, settings = prepared_environment(settings={'parallel_files': 2})
    other = source.with_name('Second retained source.mp3')
    other.write_bytes(b'Second synthetic retained input with a different byte size.')
    sizes = [source.stat().st_size, other.stat().st_size]
    # The earlier single-largest-input reserve is insufficient for two workers.
    monkeypatch.setattr(service.shutil, 'disk_usage',
        lambda path: SimpleNamespace(free=sum(sizes) + max(sizes) + 32 * 1024**2))
    with pytest.raises(OSError, match='space'):
        app.prepare([source, other], manifest, settings)
    assert not tuple(app.root.glob('*/job.json'))


def test_stop_during_resource_wait_starts_no_child_and_keeps_owned_inputs(
        prepared_environment, real_protocol_child, monkeypatch):
    from contextlib import contextmanager
    from carr_library.operations import ResourceBroker, ResourceRequest
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    original = (app._job(identity) / 'job.json').read_bytes()
    broker = ResourceBroker.for_app(app.library_root)
    app._broker = broker
    entered = threading.Event()
    errors = []
    reserve = broker.reserve
    @contextmanager
    def observed(request, **options):
        if options['operation_id'] == 'asr:' + identity:
            entered.set()
        with reserve(request, **options) as lease:
            yield lease
    monkeypatch.setattr(broker, 'reserve', observed)
    monkeypatch.setattr(service.subprocess, 'Popen',
        lambda *args, **kwargs: pytest.fail('A stopped waiting job launched a child.'))
    def run():
        try:
            app.run(identity, manifest, timeout=10)
        except BaseException as exc:
            errors.append(exc)
    with reserve(ResourceRequest(cpu_slots=broker.limits.cpu_slots), operation_id='other', timeout=0):
        worker = threading.Thread(target=run)
        worker.start()
        assert entered.wait(3)
        app.control(identity, 'stop')
        worker.join(3)
        assert not worker.is_alive()
        assert len(errors) == 1 and isinstance(errors[0], InterruptedError)
    assert broker.snapshot()['leases'] == []
    assert (app._job(identity) / 'job.json').read_bytes() == original
    assert read_definition(app._job(identity))['inputs'][0]['sha256'] == checksum(source.read_bytes())


def test_resources_are_released_after_success_or_worker_failure(prepared_environment, real_protocol_child):
    from carr_library.operations import ResourceBroker
    for mode in ('success', 'nonzero'):
        app, manifest, source, settings = prepared_environment(mode)
        identity = app.prepare([source], manifest, settings)
        try:
            app.run(identity, manifest, timeout=10)
        except RuntimeError:
            assert mode == 'nonzero'
        assert ResourceBroker.for_app(app.library_root).snapshot()['leases'] == []


@pytest.mark.parametrize('phase', ['prelaunch', 'running', 'finalizing'])
def test_resource_safety_stop_prevents_launch_or_acceptance(
        prepared_environment, real_protocol_child, monkeypatch, phase):
    """Inject a latched telemetry fault into the real lease, not actual GPU telemetry."""
    from contextlib import contextmanager
    from carr_library.operations import ResourceBroker

    app, manifest, source, settings = prepared_environment(
        'wait' if phase == 'running' else 'success')
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    definition = (job / 'job.json').read_bytes()
    broker = ResourceBroker.for_app(app.library_root)
    app._broker = broker
    reached = threading.Event()
    closed = []

    class InjectedMonitor:
        def fault(self):
            return 'Synthetic latched thermal fault' if reached.is_set() else None

        def close(self):
            closed.append(True)

    reserve = broker.reserve

    @contextmanager
    def with_fault(request, **options):
        with reserve(request, **options) as lease:
            assert options['operation_id'] == 'asr:' + identity
            assert lease._thermal_monitor is None
            lease._thermal_monitor = InjectedMonitor()
            yield lease

    monkeypatch.setattr(broker, 'reserve', with_fault)
    if phase == 'prelaunch':
        review = service.review_runtime

        def after_review(*args, **kwargs):
            result = review(*args, **kwargs)
            reached.set()
            return result

        monkeypatch.setattr(service, 'review_runtime', after_review)
    elif phase == 'finalizing':
        verify = service.verify_completion

        def after_verify(*args, **kwargs):
            result = verify(*args, **kwargs)
            reached.set()
            return result

        monkeypatch.setattr(service, 'verify_completion', after_verify)

    def advanced(done, total, state):
        if phase == 'running' and state == 'processing':
            reached.set()

    with pytest.raises(InterruptedError, match='resource safety stop'):
        app.run(identity, manifest, progress=advanced, timeout=5)

    assert reached.is_set() and closed == [True]
    assert broker.snapshot()['leases'] == []
    assert (job / 'job.json').read_bytes() == definition
    assert read_definition(job)['inputs'][0]['sha256'] == checksum(source.read_bytes())
    if phase == 'prelaunch':
        assert not (job / 'job_config.json').exists()
        assert not (job / 'job_status.json').exists()
    else:
        state = read_json(job / 'execution.json')
        assert state['state'] == 'cancelled'
        assert state['termination']['phase'] == phase
        assert state['termination']['reason'] == 'cancel_requested'
    with pytest.raises((ValueError, FileNotFoundError)):
        app.completed(identity)


def test_standalone_worker_lock_preserves_live_controls_and_execution_before_admission(
        prepared_environment, tmp_path, monkeypatch):
    import subprocess
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    logs = job / 'logs'
    logs.mkdir(exist_ok=True)
    (job / 'pause.flag').write_bytes(b'')
    (job / 'stop.flag').write_bytes(b'')
    (job / 'job_config.json').write_bytes(b'{"existing":"live worker"}')
    (job / 'job_status.json').write_bytes(b'{"existing":"running"}')
    protected = ('job.json', 'job_config.json', 'job_status.json', 'execution.json', 'pause.flag', 'stop.flag')
    before = {name: (job / name).read_bytes() for name in protected if (job / name).exists()}
    child = (
        "import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);"
        "from carr_library.audio.jobs import project_lock;"
        "guard=project_lock(Path(sys.argv[2]),lock_name='.worker-v5.lock');"
        "guard.__enter__();print('READY',flush=True);sys.stdin.buffer.read(1);guard.__exit__(None,None,None)"
    )
    holder = subprocess.Popen([sys.executable, '-I', '-B', '-c', child,
        str(Path(service.__file__).resolve().parents[1]), str(logs)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        ready, observed = threading.Event(), []
        def announce():
            observed.append(holder.stdout.readline())
            ready.set()
        threading.Thread(target=announce, daemon=True).start()
        assert ready.wait(5) and len(observed) == 1 and observed[0] in (b'READY\n', b'READY\r\n')
        monkeypatch.setattr(service.subprocess, 'Popen',
                            lambda *a, **k: pytest.fail('The live worker lock allowed a second launch.'))
        with pytest.raises(RuntimeError, match='already using'):
            app.run(identity, manifest, timeout=10)
        assert before == {name: (job / name).read_bytes() for name in before}
        assert not (job / 'history').exists()
        assert not (app.library_root / 'state' / 'operations').exists()
    finally:
        try:
            holder.communicate(input=b'x', timeout=5)
        except subprocess.TimeoutExpired:
            holder.kill()
            holder.communicate(timeout=5)


def test_metadata_read_honors_stop_before_definition_validation(prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    stopped = threading.Event()
    snapshot = service._read_json_snapshot

    def read_then_stop(*args, **kwargs):
        result = snapshot(*args, **kwargs)
        stopped.set()
        return result

    def must_not_validate(*args, **kwargs):
        pytest.fail('A stopped metadata read entered definition validation.')

    monkeypatch.setattr(service, '_read_json_snapshot', read_then_stop)
    monkeypatch.setattr(service, 'validate_definition', must_not_validate)
    with pytest.raises(InterruptedError):
        app.definition(identity, verify_inputs=False, cancelled=stopped.is_set)


def test_metadata_read_propagates_stop_to_validation(prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    stopped = threading.Event()
    validate = service.validate_definition
    observed = []

    def validate_after_stop(value, **kwargs):
        stopped.set()
        observed.append(kwargs.get('cancelled', lambda: False)())
        return validate(value, **kwargs)

    monkeypatch.setattr(service, 'validate_definition', validate_after_stop)
    with pytest.raises(InterruptedError):
        app.definition(identity, verify_inputs=False, cancelled=stopped.is_set)
    assert observed == [True]


def test_metadata_read_rejects_replaced_definition(prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    path = app._job(identity) / 'job.json'
    validate = service.validate_definition
    original = path.read_bytes()

    def replace_after_validation(value, **kwargs):
        result = validate(value, **kwargs)
        atomic_json(path, dict(value, title='X' * len(value['title'])))
        assert path.stat().st_size == len(original)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(service, 'validate_definition', replace_after_validation)
        with pytest.raises(ValueError, match='definition changed'):
            app.definition(identity, verify_inputs=False)
    assert app.definition(identity, verify_inputs=False)['title'] == 'X' * len('Local transcription')


def test_metadata_read_does_not_require_retained_audio(prepared_environment):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    definition = app.definition(identity, verify_inputs=False)
    (app._job(identity) / definition['inputs'][0]['path']).unlink()
    assert app.definition(identity, verify_inputs=False) == definition
    assert app.jobs() == (dict(id=identity, title=definition['title'], inputs=1),)


def test_prepare_stop_during_inventory_never_allocates_stage(prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    retained = app.prepare([source], manifest, settings)
    stopped = threading.Event()
    iterdir = Path.iterdir

    def stop_during_inventory(path):
        for entry in iterdir(path):
            if path == app.root:
                stopped.set()
            yield entry

    def must_not_stage(*args, **kwargs):
        pytest.fail('A cancelled inventory allocated a preparation stage.')

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'iterdir', stop_during_inventory)
        patch.setattr(service.tempfile, 'mkdtemp', must_not_stage)
        with pytest.raises(InterruptedError):
            app.prepare([source], manifest, settings, cancelled=stopped.is_set)
    assert [row['id'] for row in app.jobs()] == [retained]
    assert not list(app.root.glob('.prepare-*'))


def test_prepare_stop_in_validation_never_writes_definition(prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    original = source.read_bytes()
    stopped = threading.Event()
    validate = service.validate_definition
    identity = 'd' * 32

    def stop_during_validation(value, **kwargs):
        stopped.set()
        return validate(value, **kwargs)

    def must_not_write(*args, **kwargs):
        pytest.fail('A stopped preparation wrote its job definition.')

    with monkeypatch.context() as patch:
        patch.setattr(service, 'validate_definition', stop_during_validation)
        patch.setattr(service, 'atomic_json', must_not_write)
        with pytest.raises(InterruptedError):
            app.prepare([source], manifest, settings, cancelled=stopped.is_set, job_id=identity)
    assert app.jobs() == ()
    assert not list(app.root.glob('.prepare-*'))
    assert source.read_bytes() == original
    assert app.prepare([source], manifest, settings, job_id=identity) == identity


def test_prepare_stop_at_publisher_keeps_original_and_allows_retry(prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    original = source.read_bytes()
    stopped = threading.Event()
    publish = service.publish_noreplace
    identity = 'e' * 32

    def stop_at_publication(stage, target, **kwargs):
        stopped.set()
        return publish(stage, target, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(service, 'publish_noreplace', stop_at_publication)
        with pytest.raises(InterruptedError):
            app.prepare([source], manifest, settings, cancelled=stopped.is_set, job_id=identity)
    assert not (app.root / identity).exists()
    assert not list(app.root.glob('.prepare-*'))
    assert source.read_bytes() == original
    assert app.prepare([source], manifest, settings, job_id=identity) == identity


def test_stop_marker_during_admission_validation_never_reserves(prepared_environment, monkeypatch):
    from types import SimpleNamespace
    from carr_library.operations import admission

    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    validate = service.validate_definition
    job = app._job(identity)

    def stop_during_validation(value, **kwargs):
        (job / 'stop.flag').write_bytes(b'')
        return validate(value, **kwargs)

    def must_not_reserve(*args, **kwargs):
        pytest.fail('A stop during metadata validation reached resource admission.')

    app._broker = SimpleNamespace(root=app.library_root / 'runtime' / 'resources',
        policy_path=app.library_root / 'state' / 'operations' / 'resources.json',
        limits=None, reserve=must_not_reserve)
    monkeypatch.setattr(service, 'validate_definition', stop_during_validation)
    monkeypatch.setattr(admission, 'transcription_request', must_not_reserve)
    with pytest.raises(InterruptedError):
        with app._admission(identity, cancelled=lambda: False):
            pytest.fail('A stopped job acquired a resource lease.')
    assert (job / 'stop.flag').is_file()


@pytest.mark.parametrize('changes', [
    {'state': None}, {'state': False}, {'state': 42}, {'state': {'private': 'text'}},
    {'state': ['private text']}, {'state': 'unreviewed free text'}, {'state': 'running\nsecret'},
    {'state': 'completed'}, {'state': 'завершено'}, {'state': 'verifying'},
    {'done': True}, {'total': 3.0}, {'done': -1}, {'done': 4}, {'total': 4},
    {'protocol': 'wrong'}, {'run_id': 'stale'},
])
def test_progress_projection_rejects_invalid_worker_status(changes):
    status = dict(dict(protocol=PROTOCOL, run_id='current', done=1, total=3, state='running'), **changes)
    assert service._observed_progress(status, 'current', 3, None) is None


@pytest.mark.parametrize('phase', ['completed', 'завершено'])
def test_progress_projection_defers_worker_completion(phase):
    status = dict(protocol=PROTOCOL, run_id='current', done=3, total=3, state=phase)
    assert service._observed_progress(status, 'current', 3, None) == (3, 3, 'verifying')
    assert service._observed_progress(status, 'current', 3, (3, 3, 'verifying')) is None


def test_progress_projection_preserves_pause_resume_without_rewinding():
    status = dict(protocol=PROTOCOL, run_id='current', done=2, total=3, state='running')
    running = service._observed_progress(status, 'current', 3, None)
    assert running == (2, 3, 'running')
    assert service._observed_progress(status, 'current', 3, running) is None
    assert service._observed_progress(dict(status, done=1), 'current', 3, running) is None
    paused = service._observed_progress(dict(status, state='paused'), 'current', 3, running)
    assert paused == (2, 3, 'paused')
    assert service._observed_progress(status, 'current', 3, paused) == running
    assert service._observed_progress(dict(status, done=3), 'current', 3, running) == (3, 3, 'running')


def test_supervisor_does_not_forward_untyped_worker_phase(prepared_environment, real_protocol_child, monkeypatch):
    app, manifest, source, settings = prepared_environment('status_race')
    identity = app.prepare([source], manifest, settings)
    snapshot, injected, seen = service._read_json_snapshot, [], []

    def malformed_observation(path, **kwargs):
        value, checksum = snapshot(path, **kwargs)
        if Path(path).name == 'job_status.json' and value.get('state') == 'processing':
            injected.append(True)
            return dict(value, state={'private': 'synthetic diagnostic'}), checksum
        return value, checksum

    monkeypatch.setattr(service, '_read_json_snapshot', malformed_observation)
    result = app.run(identity, manifest, timeout=10, progress=lambda *pair: seen.append(pair))
    assert injected
    assert all(phase == 'verifying' for _, _, phase in seen)
    assert app.completed(identity)['completion_sha256'] == result['completion_sha256']


def test_reprepare_rejects_same_size_retained_mutation_after_definition_check(
        prepared_environment, monkeypatch):
    service, manifest, source, settings = prepared_environment()
    old = service.prepare([source], manifest, settings)
    original_definition = service.definition
    before = original_definition(old)
    retained = service._job(old) / before['inputs'][0]['path']
    original = retained.read_bytes()

    def changed_after_verification(identity, **kwargs):
        result = original_definition(identity, **kwargs)
        retained.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        return result

    monkeypatch.setattr(service, 'definition', changed_after_verification)
    with pytest.raises(ValueError, match='changed during copying'):
        service.prepare(None, manifest, settings, retained_job_id=old)
    assert {path.name for path in service.root.iterdir() if path.is_dir()} == {old}
    retained.write_bytes(original)
    assert original_definition(old) == before

def _converted_batch_fixture(app, tmp_path, *, count=2):
    """Synthetic converter receipts over real PCM WAV files, no fake inference."""
    import wave
    from carr_library.audio import media_types as mt
    from carr_library.audio.media_conversion import MediaConversionService
    job_id = 'e' * 32
    job = app.library_root / mt.DIRECTORY / job_id
    (job / 'inputs').mkdir(parents=True)
    (job / 'results').mkdir()
    preset = mt.ConversionPreset(sample_rate=16000, channels=1).to_dict()
    processor = dict(ffmpeg_sha256='1' * 64, ffprobe_sha256='2' * 64)
    rows = []
    for index in range(1, count + 1):
        name = f'Доріжка-{index}.mov'
        original = b'Synthetic container identity ' + bytes([index])
        retained = f'inputs/{index:06d}.media'
        (job / retained).write_bytes(original)
        rows.append(dict(index=index, name=name, origin=str(tmp_path / name), retained=retained,
            bytes=len(original), sha256=checksum(original), container='mov', has_video=True,
            streams=[mt.AudioStream(i, 'aac', 16000, 1).to_dict() for i in (1, 2)],
            stream_index=index, preset=preset))
    definition = dict(schema='carr-media-conversion/1', id=job_id, title='Selected streams',
        created='2026-12-07T00:00:00+00:00', processor=processor,
        allowance=mt.ConversionAllowance().to_dict(), inputs=rows)
    atomic_json(job / 'definition.json', mt.validate_definition(definition))
    conversion = MediaConversionService(app.library_root)
    conversion._save(job, definition, 'complete', count, 'f' * 32, 'Verified synthetic fixtures')
    for row in rows:
        directory = job / 'results' / f"{row['index']:06d}"
        directory.mkdir()
        target = directory / mt.output_name(row)
        with wave.open(str(target), 'wb') as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(16000)
            stream.writeframes(bytes([row['index'], 0]) * 160)
        raw = target.read_bytes()
        receipt = dict(schema='carr-media-output/1', job=job_id,
            definition_sha256=mt.digest(definition), index=row['index'],
            source={name: row[name] for name in ('name', 'bytes', 'sha256')},
            stream_index=row['stream_index'], preset=preset, processor=processor,
            output=dict(path=target.name, bytes=len(raw), sha256=checksum(raw), codec='pcm_s16le',
                        sample_rate=16000, channels=1, pcm_bits=16, decoded_frames=160))
        atomic_json(directory / 'receipt.json', mt.validate_receipt(receipt, definition, row))
    return job_id, job


def test_converted_batch_retains_selected_streams_and_runs_existing_protocol(
        prepared_environment, real_protocol_child, tmp_path):
    app, manifest, _, settings = prepared_environment()
    job_id, media_job = _converted_batch_fixture(app, tmp_path)
    assert [row['id'] for row in app.media_batches()] == [job_id]
    batch = app.review_media_batch(job_id)
    assert [track.receipt()['stream_index'] for track in batch.tracks] == [1, 2]
    identity = app.prepare_media_batch(batch, manifest, settings)
    job = app._job(identity)
    definition = read_definition(job)
    assert [row['media_conversion']['stream_index'] for row in definition['source_provenance']] == [1, 2]
    for track, row in zip(batch.tracks, definition['inputs']):
        assert (job / row['path']).read_bytes() == track.path.read_bytes()
        assert row['sha256'] == track.receipt()['output']['sha256']
    # The converter and its original files are not needed to run or reopen ASR.
    shutil.rmtree(media_job)
    assert read_definition(job) == definition
    result = app.run(identity, manifest)
    assert result['input_count'] == 2 and result['output_count'] == 2
    assert app.completed(identity)['output_count'] == 2


@pytest.mark.parametrize('change', ['output', 'receipt', 'frames', 'state'])
def test_converted_batch_refuses_changed_or_unverified_material(
        prepared_environment, tmp_path, change):
    app, manifest, _, settings = prepared_environment()
    job_id, media_job = _converted_batch_fixture(app, tmp_path, count=1)
    batch = app.review_media_batch(job_id)
    track = batch.tracks[0]
    receipt_path = track.path.parent / 'receipt.json'
    if change == 'output':
        track.path.write_bytes(track.path.read_bytes() + b'changed')
    elif change in ('receipt', 'frames'):
        receipt = read_json(receipt_path)
        if change == 'receipt':
            receipt['stream_index'] = 2
        else:
            receipt['output']['decoded_frames'] += 1
        atomic_json(receipt_path, receipt)
    else:
        state = read_json(media_job / 'job.json')
        state['status'] = 'paused'
        atomic_json(media_job / 'job.json', state)
    with pytest.raises(ValueError):
        app.prepare_media_batch(batch, manifest, settings)
    assert not app.root.exists() or not app.jobs()


def test_converted_provenance_is_bound_to_retained_pcm(prepared_environment, tmp_path):
    app, manifest, _, settings = prepared_environment()
    job_id, _ = _converted_batch_fixture(app, tmp_path, count=1)
    identity = app.prepare_media_batch(app.review_media_batch(job_id), manifest, settings)
    value = app.definition(identity)
    value['source_provenance'][0]['media_conversion']['output']['sha256'] = '0' * 64
    with pytest.raises(ValueError, match='retained input'):
        validate_definition(value)


def test_reprepare_converted_batch_preserves_receipts_after_converter_removal(
        prepared_environment, tmp_path):
    app, manifest, _, settings = prepared_environment()
    job_id, media_job = _converted_batch_fixture(app, tmp_path)
    original = app.prepare_media_batch(app.review_media_batch(job_id), manifest, settings)
    previous = app.definition(original)
    shutil.rmtree(media_job)
    repeated = app.prepare(None, manifest, settings, retained_job_id=original)
    current = app.definition(repeated)
    assert current['inputs'] == previous['inputs']
    assert current['source_provenance'] == previous['source_provenance']
    assert app.definition(original) == previous


@pytest.mark.parametrize('frames', [161, 182, 2**63 - 1])
def test_converted_provenance_rejects_impossible_pcm_frame_extent_without_io(
        prepared_environment, tmp_path, frames):
    app, manifest, _, settings = prepared_environment()
    job_id, _ = _converted_batch_fixture(app, tmp_path, count=1)
    identity = app.prepare_media_batch(app.review_media_batch(job_id), manifest, settings)
    value = app.definition(identity)
    receipt = value['source_provenance'][0]['media_conversion']
    assert receipt['output']['decoded_frames'] == 160
    assert receipt['output']['bytes'] == 364
    validate_definition(value)
    receipt['output']['decoded_frames'] = frames
    # Metadata-only admission must reject an impossible claim even before PCM read.
    with pytest.raises(ValueError, match='cannot fit in the retained WAV byte count'):
        validate_definition(value)


def test_new_pause_is_published_after_stale_controls_under_worker_lock(prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    (job / 'pause.flag').write_bytes(b'')
    (job / 'stop.flag').write_bytes(b'')
    events = []

    def publish_new_pause():
        assert not (job / 'pause.flag').exists()
        assert not (job / 'stop.flag').exists()
        app.control(identity, 'pause')
        events.append('new pause')

    def inspect_runtime(*args, **kwargs):
        assert (job / 'pause.flag').read_bytes() == b''
        assert not (job / 'stop.flag').exists()
        events.append('runtime verification')
        raise ValueError('controlled boundary before model launch')

    monkeypatch.setattr(service, 'review_runtime', inspect_runtime)
    with pytest.raises(ValueError, match='controlled boundary before model launch'):
        app.run(identity, manifest, controls_ready=publish_new_pause)
    assert events == ['new pause', 'runtime verification']
