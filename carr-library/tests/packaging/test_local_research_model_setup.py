"""Research setup boundaries with tiny assets and owned processes; no inference."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
from threading import Event, Thread
import time
from unittest.mock import patch
import urllib.error
from zipfile import ZipFile, ZipInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('res11_local_research_model_setup', ROOT / 'packaging/setup_local_research_model.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def invoke(arguments):
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        return setup.main(arguments)


def record(raw, **extra):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest(), **extra)


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    helpers = tmp_path / 'installed/tools/research-model-setup'
    helpers.mkdir(parents=True)
    monkeypatch.setattr(setup, 'HERE', helpers)
    monkeypatch.setattr(setup, 'SUPPORT', helpers)
    monkeypatch.setattr(setup, '_windows', lambda: None)
    archive = io.BytesIO()
    native = {'llama-server.exe': b'Native identity fixture, never executed.',
              'llama.dll': b'Library identity fixture.', 'LICENSE': b'Original fixture notice.'}
    with ZipFile(archive, 'w') as zipped:
        for name, raw in native.items():
            member = ZipInfo(name)
            member.external_attr = (stat.S_IFREG | 0o600) << 16
            zipped.writestr(member, raw)
    archive_raw = archive.getvalue()
    payloads = {'fixture:archive': archive_raw, 'fixture:model': b'one public research model fixture'}
    notice = b'Original public fixture notice.'
    (helpers / 'QWEN3_LICENSE.txt').write_bytes(notice)
    lock = dict(model=dict(alias=setup.MODEL, repository='synthetic/public-fixture', revision='1' * 40,
        files={setup.MODEL_FILE: record(payloads['fixture:model'], url='fixture:model')}),
        runtime=dict(archive=record(archive_raw, name='runtime.zip', url='fixture:archive'),
                     files={name: record(raw) for name, raw in native.items()}),
        notices={'QWEN3_LICENSE.txt': record(notice)})
    raw = (json.dumps(lock, sort_keys=True) + '\n').encode()
    (helpers / 'source-lock.json').write_bytes(raw)
    monkeypatch.setattr(setup, 'LOCK_SHA256', sha256(raw).hexdigest())
    monkeypatch.setattr(setup.local_model_profile, 'SOURCE_LOCK_SHA256', sha256(raw).hexdigest())
    calls = []
    def download(row, destination, cancelled):
        setup._cancel(cancelled)
        calls.append(row['url'])
        destination.write_bytes(payloads[row['url']])
    monkeypatch.setattr(setup, '_download', download)
    root = tmp_path / 'external/runtime'
    return root, lock, calls


def test_real_reviewed_plan_is_inert(tmp_path):
    with patch.object(setup, 'prepare', side_effect=AssertionError('Plan prepared a model')):
        assert invoke(['--output', str(tmp_path / 'absent/model')]) == 0
    assert not (tmp_path / 'absent').exists()
    info = setup.plan()
    assert info['download_bytes'] == 4294779241
    assert info['revision'] == 'ae44f08e1392f39c0e474af10c3ff8355c8b6688'
    assert info['endpoint'] == 'http://127.0.0.1:18089'
    lock, _ = setup.inputs()
    assert list(lock['model']['files']) == [setup.MODEL_FILE]
    assert lock['model']['files'][setup.MODEL_FILE]['sha256'] == (
        '260b5b5b6ad73e44df81a43ea1f5c11c37007b6bac18eb3cd2016e8667c19662')
    historical = json.loads((ROOT / 'packaging/qwen-setup/source-lock.json').read_bytes())
    assert lock['runtime'] == historical['runtime']
    assert setup.local_model_profile.matches_profile(setup.local_model_profile.build_profile())


def test_old_windows_controller_is_refused_before_touching_assets(tmp_path):
    with patch.object(setup.sys, 'platform', 'win32'), patch.object(
            setup.sys, 'version_info', (3, 11, 9)), patch.object(setup, 'inputs',
            side_effect=AssertionError('Old controller touched model metadata')):
        with pytest.raises(ValueError, match='CPython 3.11.18'):
            setup.prepare(tmp_path / 'not-created')
    assert not (tmp_path / 'not-created').exists()


@pytest.mark.parametrize('reply', ['', 'NO', 'yes', EOFError()])
def test_declining_never_downloads_or_creates_output(prepared, reply):
    root, _, calls = prepared
    options = {'side_effect': reply} if isinstance(reply, Exception) else {'return_value': reply}
    with patch('builtins.input', **options):
        assert invoke(['--interactive', '--output', str(root)]) == 0
    assert not root.parent.exists() and not calls


def test_unattended_download_requires_license_consent(prepared):
    root, _, calls = prepared
    with pytest.raises(SystemExit) as error:
        invoke(['--download', '--output', str(root)])
    assert error.value.code == 2 and not calls and not root.parent.exists()


def test_actual_interactive_preparation_publishes_exact_verified_inventory(prepared):
    root, lock, calls = prepared
    with patch('builtins.input', return_value='YES'):
        assert invoke(['--interactive', '--output', str(root)]) == 0
    assert calls == ['fixture:archive', 'fixture:model']
    with setup.verified_runtime(root / setup.MANIFEST) as (actual, streams):
        assert actual == lock
        assert set(streams) == set(json.loads((root / setup.MANIFEST).read_bytes())['files'])
        assert streams['models/' + setup.MODEL_FILE].read() == b'one public research model fixture'
    assert not list(root.parent.glob('.research-qwen-prepare-*'))
    assert not (root / 'api-connections.json').exists()
    assert not (root / 'runtime/llama-server.exe').exists()


def test_existing_or_installation_target_is_preserved_before_consent(prepared):
    root, _, calls = prepared
    root.mkdir(parents=True)
    sentinel = root / 'existing.txt'
    sentinel.write_bytes(b'Keep this original.')
    for output in (root, setup.HERE, setup.HERE.parent.parent / 'model'):
        with patch('builtins.input', side_effect=AssertionError('Unsafe target prompted')):
            assert invoke(['--interactive', '--output', str(output)]) == 1
    assert sentinel.read_bytes() == b'Keep this original.' and not calls


def test_bad_download_never_publishes_or_replaces_destination(prepared):
    root, _, _ = prepared
    original = setup._download
    def corrupt(row, path, cancelled):
        original(row, path, cancelled)
        if path.name.endswith('.gguf'):
            path.write_bytes(b'x' * row['bytes'])
    with patch.object(setup, '_download', corrupt), pytest.raises(ValueError, match='pinned upstream'):
        setup.prepare(root)
    assert not root.exists() and not list(root.parent.glob('.research-qwen-prepare-*'))


def test_cancel_after_download_cleans_only_owned_stage(prepared):
    root, _, _ = prepared
    root.parent.mkdir()
    sentinel = root.parent / 'other.txt'
    sentinel.write_bytes(b'Unrelated existing file.')
    stopped = Event()
    original = setup._download
    def download(row, path, cancelled):
        original(row, path, cancelled)
        stopped.set()
    with patch.object(setup, '_download', download), pytest.raises(InterruptedError):
        setup.prepare(root, cancelled=stopped.is_set)
    assert not root.exists() and sentinel.read_bytes() == b'Unrelated existing file.'
    assert not list(root.parent.glob('.research-qwen-prepare-*'))


@pytest.mark.parametrize('which', ['model', 'archive', 'lock', 'notice', 'extra', 'manifest'])
def test_changed_or_unlisted_asset_is_refused_before_process_creation(prepared, which):
    root, _, _ = prepared
    setup.prepare(root)
    path = {'model': ('models/' + setup.MODEL_FILE), 'archive': 'runtime/runtime.zip',
            'lock': 'source-lock.json', 'notice': 'notices/QWEN3_LICENSE.txt',
            'extra': 'models/unlisted.dll', 'manifest': setup.MANIFEST}[which]
    selected = root / path
    if which == 'manifest':
        value = json.loads(selected.read_bytes())
        value['files']['../../arbitrary.exe'] = record(b'changed')
        selected.write_text(json.dumps(value))
    else:
        selected.write_bytes(b'x' * selected.stat().st_size if selected.exists() else b'new')
    with patch.object(setup, 'start_owned_process', side_effect=AssertionError('Changed input executed')):
        with pytest.raises(ValueError):
            setup.run(root / setup.MANIFEST, cancelled=lambda: False)


def test_manifest_duplicate_fields_are_refused(prepared):
    root, _, _ = prepared
    setup.prepare(root)
    selected = root / setup.MANIFEST
    value = selected.read_bytes()
    selected.write_bytes(value[:-2] + b', "license_accepted": true}\n')
    with pytest.raises(ValueError, match='Duplicate'):
        with setup.verified_runtime(selected):
            pytest.fail('Duplicate manifest was accepted')


def test_links_are_not_accepted_as_model_identity(prepared):
    root, _, _ = prepared
    setup.prepare(root)
    model = root / ('models/' + setup.MODEL_FILE)
    held = root.parent / 'other-model'
    model.rename(held)
    os.link(held, model)
    with pytest.raises(ValueError, match='unlinked'):
        with setup.verified_runtime(root / setup.MANIFEST):
            pytest.fail('Hard-linked model was accepted')


def test_changed_license_blocks_plan_before_any_download(prepared):
    root, _, calls = prepared
    (setup.SUPPORT / 'QWEN3_LICENSE.txt').write_bytes(b'changed')
    assert invoke(['--output', str(root)]) == 1
    assert not calls and not root.parent.exists()


def test_start_decline_is_inert_and_does_not_hash_or_launch(prepared):
    root, _, _ = prepared
    setup.prepare(root)
    with patch('builtins.input', return_value='NO'), patch.object(
            setup, 'run', side_effect=AssertionError('Decline launched server')):
        assert invoke(['--start-interactive', '--manifest', str(root / setup.MANIFEST)]) == 0


def test_occupied_endpoint_refuses_without_verifying_or_adopting(prepared):
    root, _, _ = prepared
    setup.prepare(root)
    with socket.socket() as foreign:
        foreign.bind(('127.0.0.1', 0))
        foreign.listen()
        with patch.object(setup, 'PORT', foreign.getsockname()[1]), patch.object(
                setup, 'verified_runtime', side_effect=AssertionError('Busy endpoint hashed assets')):
            with pytest.raises(RuntimeError, match='already in use'):
                setup.run(root / setup.MANIFEST)
        # Its actual listener still exists; the helper never closes it.
        with socket.create_connection(foreign.getsockname(), timeout=1):
            accepted, _ = foreign.accept()
            accepted.close()


def test_cancelled_start_never_creates_process(prepared):
    root, _, _ = prepared
    setup.prepare(root)
    with patch.object(setup, 'start_owned_process', side_effect=AssertionError('Cancelled start executed')):
        with pytest.raises(InterruptedError):
            setup.run(root / setup.MANIFEST, cancelled=lambda: True)


def test_fixed_argv_and_environment_never_inherit_model_or_credentials(tmp_path):
    command = setup._command(tmp_path / 'native/llama-server.exe', tmp_path / 'model folder')
    assert command == [str(tmp_path / 'native/llama-server.exe'), '--model',
        str(tmp_path / 'model folder' / 'models' / setup.MODEL_FILE), '--alias',
        'qwen3-4b-instruct-2507-q8_0', '--host', '127.0.0.1', '--port', '18089',
        '--ctx-size', '4096', '--threads', '2', '--n-gpu-layers', '0',
        '--temp', '0', '--seed', '42', '--n-predict', '1536']
    with patch.dict(os.environ, {'LLAMA_ARG_MODEL': 'other', 'HF_TOKEN': 'private',
                                'SSLKEYLOGFILE': str(tmp_path / 'secret.log')}):
        environment = setup._environment(tmp_path / 'native', tmp_path)
    assert not {'LLAMA_ARG_MODEL', 'HF_TOKEN', 'SSLKEYLOGFILE'} & environment.keys()
    assert environment['TEMP'] == str(tmp_path) and environment['HF_HUB_OFFLINE'] == '1'


@pytest.mark.parametrize('interrupt', [False, True])
def test_real_owned_process_and_descendant_settle_after_cancel_or_interrupt(tmp_path, interrupt):
    heartbeat = tmp_path / 'heartbeat'
    child_code = ('import pathlib,time; p=pathlib.Path(' + repr(str(heartbeat)) + '); '
                  'p.write_text("started");\nwhile True:\n p.write_text(str(time.time_ns())); time.sleep(.02)')
    parent_code = ('import subprocess,sys,time; subprocess.Popen([sys.executable,"-B","-c",' + repr(child_code) + ']); '
        'print("HTTP server is listening, hostname: 127.0.0.1, port: 18089, http threads: 1",flush=True); '
        'time.sleep(60)')
    stopped, observed = Event(), []
    start = setup.start_owned_process
    def capture(*args, **kwargs):
        process = start(*args, **kwargs)
        observed.append(process)
        return process
    def ready(info):
        deadline = time.monotonic() + 5
        while not heartbeat.exists() and time.monotonic() < deadline:
            time.sleep(.02)
        assert heartbeat.exists()
        if interrupt:
            raise KeyboardInterrupt()
        stopped.set()
    with patch.object(setup, 'start_owned_process', capture), patch.object(setup, '_ready', return_value=True):
        if interrupt:
            with pytest.raises(KeyboardInterrupt):
                setup._own_session([sys.executable, '-I', '-B', '-c', parent_code], tmp_path,
                                   tmp_path, stopped.is_set, ready, None)
        else:
            setup._own_session([sys.executable, '-I', '-B', '-c', parent_code], tmp_path,
                               tmp_path, stopped.is_set, ready, None)
    assert len(observed) == 1 and observed[0].poll() is not None
    assert observed[0]._carr_family_quiescent is True
    last = heartbeat.read_bytes()
    time.sleep(.15)
    assert heartbeat.read_bytes() == last


def test_immediate_owned_process_exit_never_announces_ready(tmp_path):
    logs = []
    with pytest.raises(RuntimeError, match='exited'):
        setup._own_session([sys.executable, '-I', '-B', '-c', 'print("ordinary failure")'],
            tmp_path, tmp_path, lambda: False,
            lambda value: pytest.fail('Unready process announced ready'), logs.append)
    assert logs and b'ordinary failure' in logs[0]


def test_exit_during_http_readiness_is_not_announced(tmp_path):
    class Process:
        pid = 12345
        exited = False
        stdout = io.BytesIO(b'HTTP server is listening, hostname: 127.0.0.1, port: 18089, http threads: 1')
        stderr = io.BytesIO()

        def poll(self):
            return 0 if self.exited else None
    process = Process()
    def ready():
        process.exited = True
        return True
    with patch.object(setup, 'start_owned_process', return_value=process), patch.object(
            setup, 'stop_owned_process') as stop, patch.object(setup, '_ready', ready):
        with pytest.raises(RuntimeError, match='during its readiness check'):
            setup._own_session([str(tmp_path / 'unused.exe')], tmp_path, tmp_path,
                lambda: False, lambda value: pytest.fail('Dead owner announced readiness'), None)
    stop.assert_called_once_with(process)


@contextmanager
def readiness_server(health, *, model_meta=None):
    """Actual bounded loopback HTTP; synthetic b6000 declarations, no model."""
    requests = []
    model = {'models': [{'name': setup.MODEL, 'model': setup.MODEL,
        'type': 'model', 'capabilities': ['completion'], 'details': {'format': 'gguf'}}],
        'object': 'list', 'data': [{'id': setup.MODEL, 'object': 'model',
        'owned_by': 'llamacpp', 'meta': model_meta}]}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            if self.path == '/health':
                status, raw = health.pop(0)
            elif self.path == '/v1/models':
                status, raw = 200, json.dumps(model).encode('utf-8')
            else:
                status, raw = 404, b'{}'
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    worker = Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
    worker.start()
    try:
        with patch.object(setup, 'ENDPOINT', 'http://127.0.0.1:' + str(server.server_port)):
            yield requests
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)
        assert not worker.is_alive()


def test_loading_http_server_is_not_a_ready_model():
    # Actual b6000 serves /v1/models with meta:null during model loading.
    # Its health middleware is the readiness boundary, even after HTTP binds.
    health = [(503, b'{"error":{"message":"Loading model","code":503}}'),
              (200, b'{"status":"ok"}')]
    with readiness_server(health, model_meta={'vocab_type': 2, 'n_ctx_train': 131072}) as requests:
        with pytest.raises(urllib.error.HTTPError) as loading:
            setup._ready()
        assert loading.value.code == 503
        assert requests == ['/health']
        assert setup._ready() is True
        assert requests == ['/health', '/health', '/v1/models']


@pytest.mark.parametrize('raw', [b'{"status":"loading"}',
    b'{"status":"loading","status":"ok"}', b' ' * (setup.MAX_SMALL + 1)],
    ids=['loading-status', 'duplicate-status', 'oversize-health'])
def test_invalid_health_never_reads_or_admits_model(raw):
    with readiness_server([(200, raw)]) as requests:
        with pytest.raises(ValueError):
            setup._ready()
        assert requests == ['/health']


def test_healthy_http_does_not_weaken_exact_model_admission():
    with readiness_server([(200, b'{"status":"ok"}')], model_meta=None) as requests:
        with pytest.raises(ValueError, match='incompatible tokenizer'):
            setup._ready()
        assert requests == ['/health', '/v1/models']


def test_output_capture_is_bounded_and_has_no_persistent_prompt_log():
    captured = setup._Output()
    stream = io.BytesIO(b'x' * 1024**2)
    captured.start(stream)
    captured.threads[0].join(timeout=3)
    assert not captured.threads[0].is_alive()
    assert len(captured.snapshot()) <= 256 * 1024


def test_pinned_archive_metadata_path_escape_is_refused(tmp_path):
    archive = io.BytesIO()
    with ZipFile(archive, 'w') as zipped:
        zipped.writestr('../outside.exe', b'outside')
    archive.seek(0)
    lock = {'runtime': {'files': {'../outside.exe': record(b'outside')}}}
    with pytest.raises(ValueError, match='unsafe member'):
        setup._unpack(archive, tmp_path, lock, lambda: False)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('field,value', [
    ('MODEL', 'qwen2.5-7b-instruct-q4_k_m'),
    ('ENDPOINT', 'http://127.0.0.1:8080/v1'),
    ('SOURCE_LOCK_SHA256', '0' * 64),
])
def test_changed_compiled_research_profile_blocks_setup_before_download(prepared, monkeypatch, field, value):
    root, _, calls = prepared
    monkeypatch.setattr(setup.local_model_profile, field, value)
    with pytest.raises(ValueError, match='research profile'):
        setup.prepare(root)
    assert not root.exists() and not calls


def test_legacy_translation_manifest_cannot_start_research_runtime(prepared):
    root, _, _ = prepared
    setup.prepare(root)
    selected = root / setup.MANIFEST
    legacy = json.loads(selected.read_bytes())
    legacy['schema'] = 'resonance-local-qwen/1'
    selected.write_text(json.dumps(legacy), encoding='utf-8')
    with patch.object(setup, 'start_owned_process', side_effect=AssertionError('Legacy manifest executed')):
        with pytest.raises(ValueError, match='exact local model profile'):
            setup.run(selected)


@pytest.mark.parametrize('change', [
    'legacy-alias', 'summary-alias', 'extra-model', 'foreign-owner',
    'boolean-vocabulary', 'short-context', 'loading-metadata',
])
def test_research_readiness_requires_matching_loaded_model_declarations(change):
    value = {
        'models': [{'name': setup.MODEL, 'model': setup.MODEL, 'type': 'model',
                    'capabilities': ['completion'], 'details': {'format': 'gguf'}}],
        'object': 'list',
        'data': [{'id': setup.MODEL, 'object': 'model', 'owned_by': 'llamacpp',
                  'meta': {'vocab_type': 2, 'n_ctx_train': 262144}}],
    }
    assert setup._model_declaration(json.dumps(value).encode()) is None
    if change == 'legacy-alias':
        value['data'][0]['id'] = 'qwen2.5-7b-instruct-q4_k_m'
    elif change == 'summary-alias':
        value['models'][0]['name'] = 'other-model'
    elif change == 'extra-model':
        value['data'].append(value['data'][0])
    elif change == 'foreign-owner':
        value['data'][0]['owned_by'] = 'other-server'
    elif change == 'boolean-vocabulary':
        value['data'][0]['meta']['vocab_type'] = True
    elif change == 'short-context':
        value['data'][0]['meta']['n_ctx_train'] = 4095
    else:
        value['data'][0]['meta'] = None
    with pytest.raises(ValueError):
        setup._model_declaration(json.dumps(value).encode())


def test_research_wrappers_keep_explicit_isolated_installed_actions():
    for name, action in (('SetupLocalResearchModel.cmd', '--interactive'),
                         ('StartLocalResearchModel.cmd', '--start-interactive')):
        raw = (ROOT / 'packaging' / name).read_bytes()
        assert b' -I -B -X utf8 ' in raw
        assert b'.installation-complete' in raw
        assert b'tools\\research-model-setup\\setup_local_research_model.py' in raw
        assert action.encode() + b'\r\n' in raw
        assert b'--download' not in raw
