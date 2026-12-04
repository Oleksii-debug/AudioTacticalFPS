"""Bounded real-file, native HTTP and owned-lifetime TranslateGemma12 bridge contracts."""
from contextlib import contextmanager, redirect_stdout
import copy
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(os.environ.get('TRANSLATEGEMMA12_PREPARATION_ROOT',
    str(Path(__file__).resolve().parents[2] / 'scripts' / 'qualification' / 'translategemma12'))).resolve(strict=True)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


w = load('_translategemma12_worker_contracts', ROOT / 'worker.py')
core = load('_translategemma12_worker_core_contracts', ROOT / 'translategemma_core.py')


def special_pieces(text):
    rows, index = [], 0
    ordered = sorted(core.CONTROL_IDS, key=len, reverse=True)
    while index < len(text):
        found = next((token for token in ordered if text.startswith(token, index)), None)
        if found is not None:
            rows.append({'id': core.CONTROL_IDS[found], 'piece': found})
            index += len(found)
        else:
            rows.extend({'id': 1024 + byte, 'piece': [byte]}
                        for byte in text[index].encode('utf-8'))
            index += 1
    return {'tokens': rows}


FRAME = core.admitted_frame(special_pieces(core.PREFIX), special_pieces(core.SUFFIX))


@contextmanager
def fixture():
    with tempfile.TemporaryDirectory() as temporary:
        parent = Path(temporary).resolve(strict=True)
        root = parent / 'runtime'; root.mkdir()
        (root / 'native').mkdir()
        (root / 'worker.py').write_bytes((ROOT / 'worker.py').read_bytes())
        (root / 'translategemma_core.py').write_bytes((ROOT / 'translategemma_core.py').read_bytes())
        (root / 'native' / 'llama-server.exe').write_bytes(b'finite native image fixture')
        files = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in root.rglob('*') if path.is_file()}
        manifest = {'schema': 1, 'engine': core.ENGINE, 'revision': core.REVISION,
            'protocol': core.PROTOCOL, 'license_accepted': True, 'trusted_weights': True,
            'model': copy.deepcopy(core.MODEL), 'native': copy.deepcopy(core.NATIVE), 'files': files}
        raw = w.encoded(manifest); (root / 'manifest.json').write_bytes(raw)
        model = parent / core.MODEL['file']; model.write_bytes(b'finite model fixture')
        yield SimpleNamespace(parent=parent, root=root, model=model, manifest=manifest,
                              manifest_sha=hashlib.sha256(raw).hexdigest())


def rewrite_manifest(f, value):
    raw = w.encoded(value)
    (f.root / 'manifest.json').write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


class DummyProcess:
    pid = 1234
    def __init__(self):
        self.returncode = None
        self.stdout = io.BytesIO()
        self.events = []
    def poll(self):
        return self.returncode
    def terminate(self):
        self.events.append('terminate')
        self.returncode = 0
    def kill(self):
        self.events.append('kill')
        self.returncode = 0
    def wait(self, timeout):
        self.events.append(('wait', timeout))
        return self.returncode


def native():
    value = w.Native(core, ['C:/reviewed/llama-server.exe'], {'LLAMA_API_KEY': 'f' * 32})
    value.process = DummyProcess()
    return value


@contextmanager
def finite_http(status=200, raw=b'{"ok":true}', headers=None):
    rows = []
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        def log_message(self, *_): pass
        def do_GET(self): self.do_POST()
        def do_POST(self):
            length = int(self.headers.get('Content-Length', '0'))
            rows.append({'method': self.command, 'path': self.path,
                         'headers': dict(self.headers), 'body': self.rfile.read(length)})
            self.send_response(status)
            for key, value in (headers or {'Content-Type': 'application/json'}).items():
                self.send_header(key, value)
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(raw)
            self.close_connection = True
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .05}, daemon=True)
    thread.start()
    try:
        with patch.object(w, 'NATIVE_PORT', server.server_port):
            yield rows
    finally:
        server.shutdown(); server.server_close()
        thread.join(timeout=5)
        if thread.is_alive():
            raise RuntimeError('The finite contract HTTP server did not settle.')


@contextmanager
def main_harness(f, fail_phase=None, fail_health=False):
    events, instances = [], []
    stdout, stderr = io.StringIO(), io.StringIO()
    class LeaseThread:
        def __init__(self, target, name, daemon):
            if target is not w.parent_lifetime or daemon is not True:
                raise AssertionError('Only the owner lease is replaced.')
        def start(self): events.append('lease-start')
    class Server:
        def __init__(self, address, handler):
            if address != ('127.0.0.1', 18091): raise AssertionError('bridge address')
        def __enter__(self): return self
        def __exit__(self, *args): events.append('listener-close')
        def serve_forever(self, poll_interval): events.append('serve')
    class Native:
        def __init__(self, actual_core, command, environment):
            self.core, self.command, self.environment = actual_core, command, environment
            self.cleanup_complete = False; self.process = SimpleNamespace(pid=54321)
            instances.append(self)
        def start(self): events.append('native-start')
        def wait_ready(self, deadline):
            events.append('health')
            if fail_health: raise RuntimeError('finite health failure')
        def alive(self): return not self.cleanup_complete
        def sample(self): return {'pid': 54321, 'peak_working_set_bytes': 31}
        def stop(self):
            events.append('native-stop')
            self.cleanup_complete = True
        def report(self):
            return {'native_pid': 54321, 'native_alive': self.alive(),
                'native_cleanup_complete': self.cleanup_complete,
                'native_wire': {'records': [], 'total_records': 0, 'dropped_records': 0}}
        def call(self, method, route, body, deadline):
            if route == '/props':
                return {'build_info': 'b12774-171527522', 'chat_template': core.API_CHAT_TEMPLATE,
                    'bos_token': '<bos>', 'eos_token': '<eos>', 'model_alias': core.REVISION,
                    'total_slots': 1, 'default_generation_settings': {'n_ctx': 4096},
                    'model_path': str(f.model), 'modalities': {'vision': False, 'video': False, 'audio': False},
                    'endpoint_props': False, 'endpoint_slots': False, 'endpoint_metrics': False,
                    'ui': False, 'cors_proxy_enabled': False, 'is_sleeping': False}
            if route == '/v1/models':
                return {'object': 'list', 'data': [{'id': core.REVISION, 'object': 'model',
                    'owned_by': 'llamacpp', 'architecture': {'input_modalities': ['text'], 'output_modalities': ['text']},
                    'meta': {'n_ctx': 4096, 'n_vocab': 262208, 'n_embd': 3840}}]}
            if route == '/tokenize':
                return special_pieces(body['content'])
            if route == '/apply-template':
                codes = body['chat_template_kwargs']
                if (set(codes) != {'source_lang_code', 'target_lang_code'}
                        or (codes['source_lang_code'], codes['target_lang_code'])
                            not in (('en', 'uk'), ('uk', 'en'))):
                    raise AssertionError('The exact dedicated direction template is required.')
                return {'prompt': core.API_RENDERED_PREFIX + core.user_prompt(
                    body['messages'][0]['content'], codes['source_lang_code'],
                    codes['target_lang_code']) + core.SUFFIX}
            raise AssertionError('No inference in a startup contract.')
    def phase(value):
        events.append(value)
        if value == fail_phase:
            raise OSError('finite diagnostic failure')
    synthetic_sys = SimpleNamespace(version_info=(3, 11, 18),
        argv=['worker.py', str(f.root), f.manifest_sha, str(f.model)],
        stdin=SimpleNamespace(buffer=io.BytesIO(b'{"nonce":"' + b'a' * 32 + b'","threads":2}\n')),
        stderr=stderr, exc_info=sys.exc_info)
    synthetic_os = SimpleNamespace(name='nt', getpid=lambda: 12345, environ={},
                                    fsync=lambda _: None)
    with patch.object(w, 'sys', synthetic_sys), patch.object(w, 'os', synthetic_os), \
            patch.object(w, 'phase', phase), patch.object(w, 'verify', return_value=f.manifest), \
            patch.object(w, 'hold_hash', return_value=None), \
            patch.object(w, 'windows_capacity', return_value={'available_memory_bytes': 14000000000}), \
            patch.object(w, 'network_guard', side_effect=lambda *args: events.append('network-guard')), \
            patch.object(w, 'threading', SimpleNamespace(Thread=LeaseThread)), \
            patch.object(w, 'Native', Native), patch.object(w, 'LoopbackServer', Server), \
            patch.object(w, 'process_memory', return_value={'pid': 12345, 'peak_working_set_bytes': 17}), \
            redirect_stdout(stdout):
        yield SimpleNamespace(events=events, natives=instances, stdout=stdout, stderr=stderr)


class TranslateGemma12WorkerContracts(unittest.TestCase):
    def test_real_complete_runtime_inventory_and_core_identity_are_admitted(self):
        with fixture() as f, w.ExitStack() as held:
            admitted = w.verify(held, f.root, f.manifest_sha)
            actual = w.load_core(f.root, admitted)
            self.assertEqual(actual.PROTOCOL, core.PROTOCOL)
            self.assertEqual(admitted, f.manifest)

    def test_extra_missing_and_equal_length_changed_runtime_files_refuse(self):
        for kind in ('extra', 'missing', 'changed'):
            with self.subTest(kind=kind), fixture() as f, w.ExitStack() as held:
                path = f.root / 'native' / 'llama-server.exe'
                if kind == 'extra': (f.root / 'extra.bin').write_bytes(b'x')
                elif kind == 'missing': path.unlink()
                else:
                    raw = path.read_bytes(); path.write_bytes(b'X' + raw[1:])
                with self.assertRaises(ValueError):
                    w.verify(held, f.root, f.manifest_sha)

    def test_manifest_authority_flags_schema_and_duplicate_json_refuse(self):
        for key, value in (('schema', True), ('license_accepted', False), ('trusted_weights', False)):
            with self.subTest(key=key), fixture() as f, w.ExitStack() as held:
                manifest = copy.deepcopy(f.manifest); manifest[key] = value
                sha = rewrite_manifest(f, manifest)
                with self.assertRaises(ValueError):
                    w.verify(held, f.root, sha)
        with fixture() as f, w.ExitStack() as held:
            raw = b'{"schema":1,"schema":1}'
            (f.root / 'manifest.json').write_bytes(raw)
            with self.assertRaises(ValueError):
                w.verify(held, f.root, hashlib.sha256(raw).hexdigest())

    def test_inventory_escape_case_alias_and_bad_digest_refuse(self):
        for name, digest in (('../outside', '0' * 64), ('native\\other', '0' * 64),
                             ('WORKER.PY', '0' * 64), ('x:stream', '0' * 64), ('extra', 'bad')):
            with self.subTest(name=name), fixture() as f, w.ExitStack() as held:
                manifest = copy.deepcopy(f.manifest); manifest['files'][name] = digest
                sha = rewrite_manifest(f, manifest)
                with self.assertRaises(ValueError):
                    w.verify(held, f.root, sha)

    def test_real_hardlink_and_reparse_metadata_are_refused(self):
        with fixture() as f:
            path = f.root / 'native' / 'llama-server.exe'
            alias = f.parent / 'hardlink.exe'; os.link(path, alias)
            with self.assertRaises(ValueError): w.regular(path)
        with fixture() as f:
            path = f.root / 'worker.py'
            actual = Path.lstat
            def lstat(item):
                value = actual(item)
                if item == path:
                    return SimpleNamespace(st_mode=value.st_mode, st_file_attributes=0x400)
                return value
            with patch.object(Path, 'lstat', lstat), self.assertRaises(ValueError):
                w.regular(path)

    def test_real_held_file_hash_size_and_post_admission_bytes(self):
        with fixture() as f, w.ExitStack() as held:
            raw = f.model.read_bytes()
            stream = w.hold_hash(held, f.model, hashlib.sha256(raw).hexdigest(),
                                 maximum=len(raw), exact_size=len(raw))
            self.assertEqual(stream.read(), raw)
        for which in ('hash', 'size', 'maximum'):
            with self.subTest(which=which), fixture() as f, w.ExitStack() as held:
                raw = f.model.read_bytes()
                with self.assertRaises(ValueError):
                    w.hold_hash(held, f.model, '0' * 64 if which == 'hash' else hashlib.sha256(raw).hexdigest(),
                        maximum=len(raw) - (which == 'maximum'),
                        exact_size=len(raw) + (which == 'size'))

    def test_windows_reader_denies_model_replacement_while_held(self):
        with fixture() as f:
            replacement = f.parent / 'replacement'; replacement.write_bytes(b'replacement')
            if os.name == 'nt':
                with w.held_reader(f.model) as stream:
                    with self.assertRaises(OSError): os.replace(replacement, f.model)
                    self.assertEqual(stream.read(), b'finite model fixture')
                os.replace(replacement, f.model)
                self.assertEqual(f.model.read_bytes(), b'replacement')
            else:
                # POSIX source coverage checks the same byte identity boundary;
                # Windows deny-write/delete semantics are exercised on Windows.
                with w.ExitStack() as held:
                    with self.assertRaises(ValueError):
                        w.hold_hash(held, f.model, '0' * 64, maximum=100)

    def test_changed_runtime_model_protocol_and_template_authority_refuse(self):
        for key in ('engine', 'protocol', 'revision', 'model', 'native'):
            with self.subTest(key=key), fixture() as f:
                value = copy.deepcopy(f.manifest); value[key] = 'other'
                with self.assertRaises(ValueError):
                    w.load_core(f.root, value)

    def test_startup_pipe_has_one_exact_noncredential_lease(self):
        raw = b'{"nonce":"' + b'b' * 32 + b'","threads":2}\n'
        self.assertEqual(w.startup_line(io.BytesIO(raw)), {'nonce': 'b' * 32, 'threads': 2})
        bad = [raw[:-1], b'{}\n', raw.replace(b'"threads":2', b'"threads":true'),
               raw.replace(b'"threads":2', b'"threads":4'),
               raw.replace(b'"threads":2', b'"threads":2,"extra":1'),
               raw.replace(b'b' * 32, b'x' * 32), b'x' * 1025 + b'\n']
        for value in bad:
            with self.subTest(value=value[:50]), self.assertRaises(ValueError):
                w.startup_line(io.BytesIO(value))

    def test_native_command_is_fixed_cpu_context_and_contains_no_key_or_model_acquisition(self):
        with fixture() as f:
            args = w.native_command(core, f.root, f.model, 2)
            self.assertEqual(args[0], str(f.root / 'native' / 'llama-server.exe'))
            self.assertEqual(args[args.index('--model') + 1], str(f.model))
            for flag, value in (('--ctx-size', '4096'), ('--parallel', '1'), ('--threads', '2'),
                    ('--threads-batch', '2'), ('--n-gpu-layers', '0'),
                    ('--cache-type-k', 'f16'), ('--cache-type-v', 'f16'),
                    ('--batch-size', '512'), ('--ubatch-size', '128'), ('--load-mode', 'mmap')):
                self.assertEqual(args[args.index(flag) + 1], value)
            for flag in ('--no-context-shift', '--no-repack', '--no-warmup', '--no-webui',
                         '--no-slots', '--no-ui-mcp-proxy', '--offline', '--jinja'):
                self.assertIn(flag, args)
            self.assertNotIn('--api-key', args); self.assertNotIn('--hf-repo', args)
            self.assertNotIn('--chat-template', args)
            with self.assertRaises(ValueError): w.native_command(core, f.root, f.model, True)

    def test_native_environment_cannot_inherit_proxy_alternate_models_or_runtime_overrides(self):
        with fixture() as f, patch.dict(os.environ, {'SYSTEMROOT': 'C:\\Windows',
                'LLAMA_ARG_MODEL': 'foreign', 'HTTP_PROXY': 'private-proxy',
                'HF_TOKEN': 'SECRET_MUST_NOT_REACH_NATIVE', 'PYTHONPATH': 'foreign'}, clear=True):
            env = w.native_environment(f.root, 'c' * 32)
            self.assertEqual(env['LLAMA_API_KEY'], 'c' * 32)
            self.assertEqual(env['PATH'], str(f.root / 'native'))
            self.assertEqual(env['SYSTEMROOT'], 'C:\\Windows')
            self.assertEqual(set(env), {'SYSTEMROOT', 'PATH', 'LLAMA_API_KEY', 'HF_HUB_OFFLINE', 'DO_NOT_TRACK'})

    def test_audit_allows_only_exact_windows_command_and_numeric_owned_socket(self):
        command = ['C:\\owned folder\\llama-server.exe', '--model', 'C:\\model folder\\official.gguf']
        env = {'LLAMA_API_KEY': 'd' * 32}
        hooks = []
        with patch.object(w.sys, 'addaudithook', side_effect=hooks.append):
            w.network_guard(command, env)
        audit = hooks[0]
        cwd = str(Path(command[0]).parent)
        audit('subprocess.Popen', (command[0], subprocess.list2cmdline(command), cwd, dict(env)))
        audit('socket.connect', (None, ('127.0.0.1', w.NATIVE_PORT)))
        audit('socket.getaddrinfo', ('127.0.0.1', w.NATIVE_PORT, 0, 1, 0))
        audit('socket.bind', (None, ('127.0.0.1', w.PORT)))
        for event, args in (
                ('subprocess.Popen', (command[0], command, cwd, env)),
                ('subprocess.Popen', (None, subprocess.list2cmdline(command), cwd, env)),
                ('subprocess.Popen', (command[0], subprocess.list2cmdline(command), cwd, {'OTHER': 'x'})),
                ('socket.connect', (None, ('8.8.8.8', 80))),
                ('socket.getaddrinfo', ('localhost', w.NATIVE_PORT, 0, 1, 0)),
                ('socket.bind', (None, ('0.0.0.0', w.PORT))),
                ('os.system', ('echo foreign',))):
            with self.subTest(event=event, args=repr(args)[:60]), self.assertRaises(PermissionError):
                audit(event, args)

    def test_trace_retains_exact_bodies_hashes_and_closed_attempts_without_headers(self):
        tape = w.Tape()
        request, response = b'{"source":"literal"}', '{"content":"Україна"}'.encode()
        tape.add('POST', '/completion', request, 200, response)
        row = tape.snapshot()['records'][0]
        self.assertEqual(row['request_sha256'], hashlib.sha256(request).hexdigest())
        self.assertEqual(row['response_sha256'], hashlib.sha256(response).hexdigest())
        self.assertEqual(row['response_utf8'].encode(), response)
        self.assertTrue(row['response_complete']); self.assertTrue(row['connection_closed'])
        self.assertNotIn('headers', row); self.assertNotIn('Authorization', w.encoded(row).decode())
        tape.add('POST', '/completion', request, 200, b'\xff', error_type='ProtocolError')
        invalid = tape.snapshot()['records'][-1]
        self.assertIsNone(invalid['response_utf8'])
        self.assertFalse(invalid['response_utf8_complete'])
        self.assertEqual(invalid['response_bytes'], 1)

    def test_trace_overflow_is_bounded_and_explicit_without_resetting_sequence(self):
        tape = w.Tape()
        with patch.object(w, 'TRACE_RECORDS', 2), patch.object(w, 'TRACE_BYTES', 4096):
            for index in range(5):
                tape.add('POST', '/tokenize', str(index).encode(), 200, b'{}')
        result = tape.snapshot()
        self.assertEqual(result['total_records'], 5)
        self.assertEqual(result['dropped_records'], 3)
        self.assertEqual([row['sequence'] for row in result['records']], [4, 5])
        self.assertEqual(result['retained_records'], 2)
        self.assertLessEqual(result['retained_bytes'], 4096)

    def test_actual_loopback_http_sends_one_authenticated_request_and_records_only_bodies(self):
        n = native()
        with finite_http() as rows:
            self.assertEqual(n._exchange('POST', '/tokenize', {'content': 'literal'}, 2), {'ok': True})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['headers']['Authorization'], 'Bearer ' + 'f' * 32)
        record = n.tape.snapshot()['records'][0]
        self.assertEqual(record['request_utf8'], '{"content":"literal"}')
        self.assertTrue(record['connection_closed'])
        self.assertNotIn('f' * 32, json.dumps(record))

    def test_actual_non200_redirect_and_invalid_json_are_recorded_without_retry(self):
        for status, raw, headers in ((401, b'{"error":"denied"}', None),
                (302, b'{}', {'Content-Type': 'application/json', 'Location': 'https://example.invalid/'}),
                (200, b'\xff', None)):
            n = native()
            with self.subTest(status=status, raw=raw), finite_http(status, raw, headers) as rows:
                with self.assertRaises((w.NativeHTTPError, core.ProtocolError)):
                    n._exchange('GET', '/props', None, 2)
                self.assertEqual(len(rows), 1)
                snapshot = n.tape.snapshot()
                self.assertEqual(snapshot['total_records'], 1)
                self.assertEqual(snapshot['records'][0]['status'], status)
                self.assertTrue(snapshot['records'][0]['connection_closed'])
                self.assertTrue(snapshot['records'][0]['response_complete'])
                self.assertIsNotNone(snapshot['records'][0]['error_type'])

    def test_only_native503_is_a_loading_poll_and_wrong200_is_immediate_refusal(self):
        for sequence, success, expected_calls in (
                ([w.NativeHTTPError(503), {'status': 'ok'}], True, 2),
                ([w.NativeHTTPError(401)], False, 1),
                ([{'status': 'other'}], False, 1)):
            n = native()
            with self.subTest(sequence=repr(sequence)), patch.object(n, '_exchange', side_effect=sequence) as exchange, \
                    patch.object(n, 'sample', return_value={}), patch.object(w.time, 'sleep', return_value=None):
                if success: n.wait_ready(time.monotonic() + 5)
                else:
                    with self.assertRaises((ValueError, w.NativeHTTPError)):
                        n.wait_ready(time.monotonic() + 5)
                self.assertEqual(exchange.call_count, expected_calls)

    def test_native_call_has_one_exchange_and_no_retry_on_protocol_failure(self):
        n = native()
        with patch.object(n, '_exchange', return_value={'ok': True}) as exchange, \
                patch.object(n, 'sample', return_value={}):
            self.assertEqual(n.call('GET', '/props', None, deadline=time.monotonic() + 5), {'ok': True})
            self.assertEqual(exchange.call_count, 1)
        with patch.object(n, '_exchange', side_effect=ValueError('finite refusal')) as exchange, \
                patch.object(n, 'sample', return_value={}):
            with self.assertRaises(ValueError):
                n.call('POST', '/completion', {}, deadline=time.monotonic() + 5)
            self.assertEqual(exchange.call_count, 1)

    def test_cancelled_inflight_request_stops_native_and_settles_the_reader(self):
        n = native()
        stopped, started, finished = threading.Event(), threading.Event(), threading.Event()
        def exchange(*args, **kwargs):
            started.set()
            if not stopped.wait(3): raise RuntimeError('finite fixture did not stop')
            finished.set()
            return {'never_published': True}
        def stop():
            n.process.returncode = 0
            stopped.set()
        with patch.object(n, '_exchange', side_effect=exchange), patch.object(n, 'stop', side_effect=stop) as stopping:
            with self.assertRaises(InterruptedError):
                n.call('POST', '/completion', {}, deadline=time.monotonic() + 5,
                       cancelled=started.is_set)
            self.assertTrue(stopped.is_set()); self.assertTrue(finished.is_set())
            self.assertTrue(n.failed); self.assertEqual(stopping.call_count, 1)


    def test_completed_exchange_rechecks_deadline_cancellation_and_native_lifetime(self):
        for transition in ('at_deadline', 'after_deadline', 'cancelled', 'native_exited'):
            n = native()
            clock, cancelled, events = [10.0], [False], []
            class ImmediateThread:
                def __init__(self, target, name, daemon):
                    self.target = target
                    if name != 'translategemma12-native-request' or daemon is not True:
                        raise AssertionError('The single original request reader is required.')
                def start(self):
                    events.append('start')
                    self.target()
                def join(self, timeout):
                    events.append(('join', timeout))
                def is_alive(self):
                    return False
            def exchange(method, route, value, timeout):
                events.append('exchange')
                self.assertEqual((method, route, value, timeout),
                                 ('POST', '/detokenize', {'tokens': [17]}, 10.0))
                if transition == 'at_deadline': clock[0] = 20.0
                elif transition == 'after_deadline': clock[0] = 21.0
                elif transition == 'cancelled': cancelled[0] = True
                else: n.process.returncode = 0
                return {'content': 'must never be published'}
            def stop():
                events.append('stop')
                n.process.returncode = 0
            with self.subTest(transition=transition), \
                    patch.object(w, 'threading', SimpleNamespace(Event=threading.Event, Thread=ImmediateThread)), \
                    patch.object(w.time, 'monotonic', side_effect=lambda: clock[0]), \
                    patch.object(n, '_exchange', side_effect=exchange) as exchanged, \
                    patch.object(n, 'stop', side_effect=stop) as stopping, \
                    patch.object(n, 'sample') as sample:
                with self.assertRaises(InterruptedError):
                    n.call('POST', '/detokenize', {'tokens': [17]}, deadline=20.0,
                           cancelled=lambda: cancelled[0])
                self.assertEqual(exchanged.call_count, 1)
                self.assertEqual(stopping.call_count, 1)
                self.assertEqual(events, ['start', 'exchange', ('join', 5), 'stop'])
                self.assertTrue(n.failed)
                self.assertFalse(sample.called)

    def test_expired_or_unknown_route_performs_no_native_exchange(self):
        n = native()
        with patch.object(n, '_exchange') as exchange:
            with self.assertRaises(InterruptedError):
                n.call('GET', '/props', None, deadline=time.monotonic() - 1)
            with self.assertRaises(ValueError):
                n.call('POST', '/models', {}, deadline=time.monotonic() + 5)
            self.assertFalse(exchange.called)

    def test_native_stop_escalates_only_owned_child_and_marks_settlement(self):
        n = native()
        process = n.process
        process.terminate = lambda: process.events.append('terminate')
        attempts = []
        def wait(timeout):
            attempts.append(timeout)
            if len(attempts) == 1: raise subprocess.TimeoutExpired('finite owned child', timeout)
            return 0
        process.wait = wait
        n.stop()
        self.assertEqual(process.events, ['terminate', 'kill'])
        self.assertEqual(attempts, [5, 5])
        self.assertTrue(process.stdout.closed); self.assertTrue(n.cleanup_complete)

    def test_real_main_static_readiness_and_final_diagnostics_stay_separate(self):
        with fixture() as f, main_harness(f) as state:
            w.main()
            ready = json.loads(state.stdout.getvalue())
            self.assertEqual(ready, {'schema': 'resonance-translategemma12-owner/1', 'nonce': 'a' * 32,
                'manifest_sha256': f.manifest_sha, 'revision': core.REVISION,
                'protocol': core.PROTOCOL, 'port': 18091, 'pid': 12345})
            report = json.loads((f.parent / 'translategemma12-native-diagnostics.json').read_bytes())
            self.assertEqual(report['native_pid'], 54321)
            self.assertTrue(report['native_cleanup_complete'])
            self.assertFalse(report['native_alive'])
            self.assertEqual(report['startup_admission'], 'PASS')
            self.assertNotIn('translategemma12-native-diagnostics.json', f.manifest['files'])
            self.assertLess(state.events.index('native-stop'), state.events.index('listener-close'))
            self.assertEqual(state.natives[0].command[2], str(f.model))

    def test_ready_or_stopping_diagnostic_error_still_stops_native_and_propagates(self):
        for failed in ('ready', 'stopping'):
            with self.subTest(phase=failed), fixture() as f, main_harness(f, fail_phase=failed) as state:
                with self.assertRaises(OSError): w.main()
                self.assertTrue(state.natives[0].cleanup_complete)
                self.assertEqual(state.events.count('native-stop'), 1)
                self.assertTrue((f.parent / 'translategemma12-native-diagnostics.json').is_file())

    def test_startup_native_failure_retains_private_diagnostics_after_stop_without_ready(self):
        with fixture() as f, main_harness(f, fail_health=True) as state:
            with self.assertRaises(RuntimeError): w.main()
            self.assertEqual(state.stdout.getvalue(), '')
            report = json.loads((f.parent / 'translategemma12-native-diagnostics.json').read_bytes())
            self.assertEqual(report['startup_admission'], 'NOT_COMPLETED')
            self.assertEqual(report['terminal_error_type'], 'RuntimeError')
            self.assertTrue(report['native_cleanup_complete'])
            self.assertEqual(state.events.count('native-stop'), 1)

    def test_real_pipe_lease_stays_alive_while_open_and_exits_on_eof(self):
        code = (
            'import importlib.util,sys;'
            's=importlib.util.spec_from_file_location("owned_worker",sys.argv[1]);'
            'w=importlib.util.module_from_spec(s);s.loader.exec_module(w);'
            'sys.stdout.buffer.write(b"LEASE_READY\\n");sys.stdout.buffer.flush();w.parent_lifetime()')
        process = subprocess.Popen([sys.executable, '-I', '-S', '-B', '-c', code, str(ROOT / 'worker.py')],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        reader_result, reader_error = [], []
        def read():
            try: reader_result.append(process.stdout.readline(64))
            except BaseException as error: reader_error.append(type(error).__name__)
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            reader.join(timeout=5)
            self.assertFalse(reader.is_alive())
            self.assertEqual(reader_error, [])
            self.assertEqual(reader_result, [b'LEASE_READY\n'])
            self.assertIsNone(process.poll())
            process.stdin.close()
            self.assertEqual(process.wait(timeout=5), 0)
        finally:
            if process.poll() is None:
                process.kill(); process.wait(timeout=5)
            reader.join(timeout=5)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None: stream.close()
            self.assertFalse(reader.is_alive())


    def test_fatal_entry_flushes_error_after_cleanup_with_real_parent_pipe_open(self):
        code = r'''
import importlib.util
import os
from pathlib import Path
import sys
import threading
from contextlib import ExitStack
spec = importlib.util.spec_from_file_location("owned_worker_exit", sys.argv[1])
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)
marker = Path(sys.argv[2])
def finite_main():
    startup = w.startup_line(sys.stdin.buffer)
    if startup != {"nonce": "a" * 32, "threads": 2}:
        raise AssertionError("exact startup lease")
    lease = threading.Thread(target=w.parent_lifetime, daemon=True)
    lease.start()
    lease.join(timeout=.2)
    if not lease.is_alive():
        raise AssertionError("parent pipe must remain open")
    def completed_cleanup():
        with marker.open("xb") as stream:
            stream.write(b"OWNED_CLEANUP_COMPLETED\n")
            stream.flush()
            os.fsync(stream.fileno())
    with ExitStack() as held:
        held.callback(completed_cleanup)
        raise RuntimeError("finite terminal native failure")
w.main = finite_main
w.entry_point()
raise AssertionError("fatal entry must not return")
'''
        with tempfile.TemporaryDirectory() as temporary:
            marker = Path(temporary) / 'cleanup.txt'
            process = subprocess.Popen(
                [sys.executable, '-I', '-S', '-B', '-c', code,
                 str(ROOT / 'worker.py'), str(marker)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                process.stdin.write(b'{"nonce":"' + b'a' * 32 + b'","threads":2}\n')
                process.stdin.flush()
                # Keep the real parent lease open until the child has exited.
                returncode = process.wait(timeout=10)
                self.assertFalse(process.stdin.closed)
                stdout = process.stdout.read(16384)
                stderr = process.stderr.read(16384)
                self.assertEqual(marker.read_bytes(), b'OWNED_CLEANUP_COMPLETED\n')
                self.assertEqual(returncode, 1, stderr.decode('utf-8', errors='replace'))
                self.assertEqual(json.loads(stdout),
                    {'error': 'The reviewed local translator could not start.'})
                self.assertIn(b'TRANSLATEGEMMA12_STARTUP phase=failed ', stderr)
                self.assertNotIn(b'Fatal Python error', stderr)
                self.assertNotIn(b'_enter_buffered_busy', stderr)
                self.assertNotIn(b'Traceback', stderr)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
                for stream in (process.stdin, process.stdout, process.stderr):
                    if stream is not None:
                        stream.close()

    def test_owned_job_refusal_occurs_before_any_native_process_creation(self):
        n = native()
        n.process = None
        with patch.object(w, 'require_owned_job', side_effect=RuntimeError('no owned Job')), \
                patch.object(w.subprocess, 'Popen') as popen:
            with self.assertRaises(RuntimeError): n.start()
            self.assertFalse(popen.called)
            self.assertIsNone(n.process)

    def test_native_process_uses_only_nonbreakaway_flag_exact_image_and_closed_handle_inheritance(self):
        n = native()
        process = DummyProcess()
        observed = []
        def create(*args, **kwargs):
            observed.append((args, kwargs))
            return process
        with patch.object(w, 'require_owned_job', return_value=None) as admitted, \
                patch.object(w.subprocess, 'CREATE_NO_WINDOW', 0x08000000, create=True), \
                patch.object(w.subprocess, 'Popen', side_effect=create):
            try:
                n.start()
                self.assertEqual(admitted.call_count, 1)
                self.assertEqual(len(observed), 1)
                args, kw = observed[0]
                self.assertEqual(args, (n.command,))
                self.assertEqual(kw['executable'], n.command[0])
                self.assertEqual(kw['creationflags'], 0x08000000)
                self.assertEqual(kw['creationflags'] & 0x01000000, 0)
                self.assertIs(kw['close_fds'], True)
                self.assertEqual(kw['stdin'], subprocess.DEVNULL)
                self.assertEqual(kw['stdout'], subprocess.PIPE)
                self.assertEqual(kw['stderr'], subprocess.STDOUT)
                self.assertEqual(kw['env'], n.environment)
            finally:
                n.stop()
            self.assertTrue(n.cleanup_complete)
            self.assertFalse(n.reader.is_alive())

    def test_real_bridge_catalogue_health_and_private_diagnostic_routes_are_separate(self):
        fake = SimpleNamespace(alive=lambda: True)
        identity = {'nonce': 'a' * 32, 'pid': 123, 'schema': 'finite-health'}
        server = w.LoopbackServer(('127.0.0.1', 0),
            w.handler(core, fake, identity, FRAME, lambda: {'private': 'finite'}))
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .05}, daemon=True)
        thread.start()
        try:
            for route, origin, status, expected in (
                    ('/languages', None, 200, core.CATALOG),
                    ('/health/' + 'a' * 32, None, 200, identity),
                    ('/diagnostics/' + 'a' * 32, None, 200, {'private': 'finite'}),
                    ('/diagnostics/' + 'b' * 32, None, 404, None),
                    ('/diagnostics/' + 'a' * 32, 'https://example.invalid', 403, None)):
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                try:
                    headers = {} if origin is None else {'Origin': origin}
                    connection.request('GET', route, headers=headers)
                    response = connection.getresponse()
                    raw = response.read(100000)
                    self.assertEqual(response.status, status)
                    if expected is not None: self.assertEqual(json.loads(raw), expected)
                finally:
                    connection.close()
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=5)
            self.assertFalse(thread.is_alive())

    def test_real_bridge_invalid_request_never_reaches_native_inference(self):
        calls = []
        fake = SimpleNamespace(alive=lambda: True, call=lambda *args, **kwargs: calls.append(args))
        identity = {'nonce': 'a' * 32, 'pid': 123, 'schema': 'finite-health'}
        server = w.LoopbackServer(('127.0.0.1', 0),
            w.handler(core, fake, identity, FRAME, lambda: {}))
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .05}, daemon=True)
        thread.start()
        try:
            for body, headers, expected in (
                    (b'{"q":"x","source":"auto","target":"uk","format":"text"}', {'Content-Type': 'application/json'}, 400),
                    (b'{"q":"x","source":"en","target":"uk"}', {'Content-Type': 'text/plain'}, 400),
                    (b'{"q":"x","source":"en","target":"uk"}',
                     {'Content-Type': 'application/json', 'Origin': 'https://example.invalid'}, 403)):
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                try:
                    connection.request('POST', '/translate', body=body, headers=headers)
                    response = connection.getresponse(); response.read(100000)
                    self.assertEqual(response.status, expected)
                finally:
                    connection.close()
            self.assertEqual(calls, [])
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=5)
            self.assertFalse(thread.is_alive())


    def test_real_application_four_key_wire_delegates_exact_raw_source_once(self):
        native_calls, requests = [], []
        fake = SimpleNamespace(alive=lambda: True,
                               call=lambda *args, **kwargs: native_calls.append(args))
        identity = {'nonce': 'a' * 32, 'pid': 123, 'schema': 'finite-health'}
        server = w.LoopbackServer(('127.0.0.1', 0),
            w.handler(core, fake, identity, FRAME, lambda: {}))
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={'poll_interval': .05}, daemon=True)
        raw_source = 'Source\r\n  paragraph.'
        def translate(call, value, *, frame, cancelled):
            core.source_request(value)
            self.assertEqual(value, {'q': raw_source, 'source': 'en', 'target': 'uk'})
            self.assertIs(frame, FRAME)
            self.assertFalse(cancelled())
            requests.append(value)
            return 'Переклад\n'
        with patch.object(core, 'translate', side_effect=translate) as translated:
            thread.start()
            try:
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                try:
                    connection.request('POST', '/translate',
                        body=b'{"q":"Source\\r\\n  paragraph.","source":"en","target":"uk","format":"text"}',
                        headers={'Content-Type': 'application/json'})
                    response = connection.getresponse()
                    value = json.loads(response.read(100000))
                    self.assertEqual(response.status, 200)
                    self.assertEqual(value, {'translatedText': 'Переклад\n'})
                    self.assertEqual(translated.call_count, 1)
                    self.assertEqual(requests, [{'q': raw_source, 'source': 'en', 'target': 'uk'}])
                    self.assertEqual(native_calls, [])
                finally:
                    connection.close()
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=5)
                self.assertFalse(thread.is_alive())

    def test_real_bridge_missing_wrong_duplicate_or_extra_format_never_translates(self):
        calls = []
        fake = SimpleNamespace(alive=lambda: True,
                               call=lambda *args, **kwargs: calls.append(args))
        identity = {'nonce': 'a' * 32, 'pid': 123, 'schema': 'finite-health'}
        server = w.LoopbackServer(('127.0.0.1', 0),
            w.handler(core, fake, identity, FRAME, lambda: {}))
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={'poll_interval': .05}, daemon=True)
        valid = {'q': 'exact source', 'source': 'en', 'target': 'uk', 'format': 'text'}
        payloads = [w.encoded({key: value for key, value in valid.items() if key != 'format'})]
        payloads += [w.encoded(dict(valid, format=value)) for value in ('html', 'TEXT', '', None, False, 0, [])]
        payloads.append(w.encoded(dict(valid, extra='unreviewed')))
        payloads.append(b'{"q":"exact source","source":"en","target":"uk","format":"text","format":"text"}')
        with patch.object(core, 'translate') as translate:
            thread.start()
            try:
                for payload in payloads:
                    connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                    try:
                        connection.request('POST', '/translate', body=payload,
                                           headers={'Content-Type': 'application/json'})
                        response = connection.getresponse()
                        response.read(100000)
                        self.assertEqual(response.status, 400)
                    finally:
                        connection.close()
                self.assertFalse(translate.called)
                self.assertEqual(calls, [])
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=5)
                self.assertFalse(thread.is_alive())



    def test_real_generic_wire_accepts1000_characters_and_refuses1001_before_native_work(self):
        calls = []
        fake = SimpleNamespace(alive=lambda: True,
            call=lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError('No native call')))
        identity = {'nonce': 'a' * 32, 'pid': 123, 'schema': 'finite-health'}
        server = w.LoopbackServer(('127.0.0.1', 0),
            w.handler(core, fake, identity, FRAME, lambda: {}))
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={'poll_interval': .05}, daemon=True)
        def translated(call, value, *, frame, cancelled):
            calls.append(value['q'])
            self.assertIs(frame, FRAME)
            self.assertFalse(cancelled())
            return 'Точний результат.'
        with patch.object(core, 'translate', side_effect=translated):
            thread.start()
            try:
                for text, expected in (('ї' * 1000, 200), ('ї' * 1001, 400),
                                       ('👋' * 1000, 200), ('👋' * 1001, 400)):
                    with self.subTest(characters=len(text), bytes=len(text.encode('utf-8'))):
                        connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                        try:
                            connection.request('POST', '/translate', body=core.encoded({
                                'q': text, 'source': 'en', 'target': 'uk', 'format': 'text'}),
                                headers={'Content-Type': 'application/json'})
                            response = connection.getresponse(); raw = response.read(100000)
                            self.assertEqual(response.status, expected)
                            if expected == 200:
                                self.assertEqual(json.loads(raw), {'translatedText': 'Точний результат.'})
                        finally:
                            connection.close()
                self.assertEqual(calls, ['ї' * 1000, '👋' * 1000])
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=5)
                self.assertFalse(thread.is_alive())


    def test_translate_context_memory_reserve_uses_measured_native_capacity(self):
        minimum = 13418923776  # Exact 9,660,827,392-byte Q6 plus 1.5 GiB KV and 2 GiB scratch.
        observed = []
        class Query:
            def __init__(self, available, commit, success=True):
                self.available, self.commit, self.success = available, commit, success
            def __call__(self, pointer):
                state = pointer._obj
                observed.append(state.length)
                state.total = 17 * 1024**3
                state.available = self.available
                state.page_available = self.commit
                return self.success
        for available, commit, success, accepted in (
                (minimum, minimum, True, True),
                (minimum - 1, minimum, True, False),
                (minimum, minimum - 1, True, False),
                (minimum, minimum, False, False)):
            query = Query(available, commit, success)
            with self.subTest(available=available, commit=commit, success=success), \
                    patch.object(w.os, 'name', 'nt'), patch.object(w.os, 'cpu_count', return_value=4), \
                    patch.object(w.ctypes, 'WinDLL',
                                 return_value=SimpleNamespace(GlobalMemoryStatusEx=query), create=True):
                if accepted:
                    value = w.windows_capacity()
                    self.assertEqual(value['minimum_available_bytes'], minimum)
                    self.assertEqual(value['available_memory_bytes'], available)
                    self.assertEqual(value['available_commit_bytes'], commit)
                    self.assertEqual(value['kv_cache_estimate_bytes'], 1610612736)
                    self.assertEqual(value['additional_workspace_reserve_bytes'], 2147483648)
                    self.assertEqual(value['configured_native_threads'], 2)
                    self.assertEqual(value['logical_cpu_count'], 4)
                else:
                    with self.assertRaises((RuntimeError, OSError)):
                        w.windows_capacity()
        self.assertEqual(len(observed), 4)
        self.assertTrue(all(value > 0 for value in observed))
        with patch.object(w.os, 'name', 'posix'), \
                patch.object(w.ctypes, 'WinDLL', create=True) as api, \
                self.assertRaises(RuntimeError):
            w.windows_capacity()
        self.assertFalse(api.called)

    def test_real_generic_bridge_uses_dedicated_core_both_directions_and_one_deadline(self):
        fixture_path = Path(__file__).resolve().with_name('test_translategemma_protocol.py')
        raw = fixture_path.read_bytes()
        self.assertEqual(hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest(),
                         '9f1560ea99643d6dc54e632d6098ff5a18e672cd')
        protocol_fixture = load('_translate_owner_finite_protocol', fixture_path)
        bodies = [
            {'q': 'Exact source\r\n  preserves spacing.', 'source': 'en', 'target': 'uk'},
            {'q': 'Точне джерело\r\n  зберігає пробіли.', 'source': 'uk', 'target': 'en'},
        ]
        with fixture() as f:
            double = protocol_fixture.FiniteNative(f.model, bodies)
            class Native:
                def alive(self): return True
                def call(self, method, route, body, *, deadline, cancelled):
                    self_test.assertFalse(cancelled())
                    return double.call(method, route, body, deadline=deadline, cancelled=cancelled)
            self_test = self
            identity = {'nonce': 'a' * 32, 'pid': 123, 'schema': 'finite-health'}
            server = w.LoopbackServer(('127.0.0.1', 0),
                w.handler(core, Native(), identity, FRAME, lambda: {}))
            thread = threading.Thread(target=server.serve_forever,
                                      kwargs={'poll_interval': .05}, daemon=True)
            thread.start()
            try:
                for index, body in enumerate(bodies):
                    began = time.monotonic()
                    connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                    try:
                        connection.request('POST', '/translate',
                            body=core.encoded(dict(body, format='text')),
                            headers={'Content-Type': 'application/json'})
                        response = connection.getresponse()
                        result = json.loads(response.read(100000))
                        self.assertEqual(response.status, 200)
                        self.assertEqual(result, {'translatedText': double.output})
                    finally:
                        connection.close()
                    calls = double.calls[index * 3:(index + 1) * 3]
                    self.assertEqual([row[1] for row in calls],
                                     ['/tokenize', '/completion', '/detokenize'])
                    self.assertEqual(calls[0][2]['content'],
                        protocol_fixture.INSTRUCTIONS[(body['source'], body['target'])] + body['q'])
                    self.assertFalse(calls[0][2]['parse_special'])
                    self.assertEqual(calls[1][2]['prompt'][0], 2)
                    self.assertEqual(calls[1][2]['n_predict'], 2048)
                    self.assertEqual(calls[1][2]['temperature'], 0.0)
                    self.assertEqual(calls[1][2]['repeat_last_n'], 4096)
                    self.assertTrue(all(row[3] == calls[0][3] for row in calls))
                    self.assertGreaterEqual(calls[0][3], began + 569)
                    self.assertLessEqual(calls[0][3], time.monotonic() + 570)
                self.assertEqual(double.finished, 2)
                self.assertEqual(len(double.calls), 6)
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=5)
                self.assertFalse(thread.is_alive())



if __name__ == '__main__':
    unittest.main()
