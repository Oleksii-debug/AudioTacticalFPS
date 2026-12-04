"""Fixed worker startup diagnostics; stdlib fixtures, no model or network calls."""
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
import builtins
import importlib.util
import io
import json
import os
from pathlib import Path
import queue
import runpy
import subprocess
import sys
import tempfile
import threading
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(os.environ['MARIAN_PREPARATION_ROOT']).resolve(strict=True)
WORKER = ROOT / 'marian_pair_worker.py'


def load_worker():
    spec = importlib.util.spec_from_file_location('_test_marian_startup_worker', WORKER)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


worker = load_worker()


class FlushedText(io.StringIO):
    def __init__(self):
        super().__init__()
        self.flushes = 0

    def flush(self):
        self.flushes += 1
        return super().flush()


class StartupDiagnostics(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)
        self.nonce, self.sha = '1' * 32, 'a' * 64
        self.lease = {'nonce': self.nonce, 'threads': 2}

    def phases(self, stream):
        result = []
        for line in stream.getvalue().splitlines():
            self.assertRegex(line, r'^MARIAN_STARTUP phase=[a-z0-9_]+ elapsed_ms=[0-9]+$')
            phase = line.split('phase=', 1)[1].split(' ', 1)[0]
            self.assertIn(phase, worker._STARTUP_PHASES)
            result.append(phase)
        return result

    @contextmanager
    def main_context(self, raw=None, *, verify_error=None, native_error=None, serve_error=None):
        raw = json.dumps(self.lease).encode() + b'\n' if raw is None else raw
        out, err, events = io.StringIO(), FlushedText(), []
        stdin = SimpleNamespace(buffer=io.BytesIO(raw))
        owner = self

        class Thread:
            def __init__(self, *, target, daemon):
                owner.assertIs(target, worker._parent_lifetime)
                owner.assertIs(daemon, True)

            def start(self):
                events.append('parent_lease_started')

        def verify(root, sha):
            self.assertEqual(root, self.root)
            self.assertEqual(sha, self.sha)
            events.append('verify')
            if verify_error is not None:
                raise verify_error
            return {'settings': {'port': 18091}}

        def native(root):
            self.assertEqual(root, self.root)
            events.append('native')
            if native_error is not None:
                raise native_error
            return SimpleNamespace(close=lambda: events.append('native_close'))

        def serve(root, manifest, startup, port):
            self.assertEqual((root, manifest, startup, port),
                (self.root, {'settings': {'port': 18091}}, self.lease, 18091))
            events.append('serve')
            if serve_error is not None:
                raise serve_error

        with ExitStack() as stack:
            for obj, name, value in (
                    (worker.sys, 'argv', [str(WORKER), str(self.root), self.sha]),
                    (worker.sys, 'stdin', stdin), (worker.sys, 'stdout', out),
                    (worker.sys, 'stderr', err), (worker.threading, 'Thread', Thread),
                    (worker, 'verify', verify), (worker, '_activate_native_runtime', native),
                    (worker, '_network_guard', lambda port: events.append(('network_guard', port))),
                    (worker, 'serve', serve), (worker, '_STARTUP_BEGAN_NS', 0),
                    (worker._startup_time, 'monotonic_ns', lambda: 1000000)):
                stack.enter_context(patch.object(obj, name, value))
            yield SimpleNamespace(out=out, err=err, events=events, stdin=stdin)

    @contextmanager
    def serve_context(self, *, bad_tokenizer=False, model_failure=None):
        site = self.root / 'site'
        site.mkdir()
        (self.root / 'marian_pair_core.py').write_bytes((ROOT / 'marian_pair_core.py').read_bytes())
        for direction in ('en-uk', 'uk-en'):
            model = self.root / 'models' / direction
            (model / 'ct2').mkdir(parents=True)
            (model / 'tokenizer').mkdir()
            (model / 'ct2/config.json').write_text(json.dumps({
                'eos_token': '</s>', 'decoder_start_token': '</s>', 'add_source_eos': False}),
                encoding='utf-8')
        out, err, constructions, tokenizers, server_events = io.StringIO(), FlushedText(), [], [], []
        owner = self

        class MosesPunctNormalizer:
            def normalize(self, value):
                return value

        class MarianTokenizer:
            model_max_length = 511 if bad_tokenizer else 512
            eos_token, eos_token_id, pad_token_id, vocab_size = '</s>', 0, 61586, 61587
            supported_language_codes = []

            def __init__(self):
                self.punc_normalizer = MosesPunctNormalizer().normalize

            @classmethod
            def from_pretrained(cls, path, **kwargs):
                tokenizers.append((Path(path), kwargs))
                return cls()

        def translator(path, **kwargs):
            constructions.append((Path(path), kwargs))
            if model_failure is not None and len(constructions) == 2:
                raise model_failure
            return SimpleNamespace(device='cpu', compute_type='int8')

        class Thread:
            def __init__(self, *, target, daemon):
                owner.assertIs(target, worker._parent_lifetime)
                owner.assertIs(daemon, True)

            def start(self):
                server_events.append('parent_lease_started')

        class Server:
            def __init__(self, address, handler):
                owner.assertEqual(address, ('127.0.0.1', 18091))
                owner.assertIs(handler, worker.BaseHTTPRequestHandler)
                server_events.append('bind')

            def __enter__(self):
                return self

            def __exit__(self, *args):
                server_events.append('close')

            def serve_forever(self, *, poll_interval):
                owner.assertEqual(poll_interval, .2)
                server_events.append('serve')

        modules = {}
        for name in ('ctranslate2', 'sentencepiece', 'transformers', 'sacremoses'):
            module = ModuleType(name)
            path = site / (name + '.py')
            path.write_bytes(b'# model-free import fixture\n')
            module.__file__ = str(path)
            modules[name] = module
        modules['ctranslate2'].Translator = translator
        modules['transformers'].MarianTokenizer = MarianTokenizer
        modules['sacremoses'].MosesPunctNormalizer = MosesPunctNormalizer
        versions = {'ctranslate2': '4.9.1', 'sentencepiece': '0.2.3',
                    'transformers': '4.57.6', 'sacremoses': '0.1.1', 'numpy': '1.26.4'}
        manifest = {'protocol': 'opus-marian-pair-ct2/1', 'revision': worker.PAIR_REVISION}
        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, modules))
            stack.enter_context(patch.dict(os.environ, {}))
            stack.enter_context(patch.object(worker.sys, 'path', list(sys.path)))
            for obj, name, value in (
                    (worker, 'LoopbackServer', Server),
                    (worker.threading, 'Thread', Thread),
                    (worker, '_digest', lambda path: worker.TOKENIZER_SOURCE_SHA256),
                    (worker.importlib.metadata, 'version', versions.__getitem__),
                    (worker.sys, 'argv', [str(WORKER), str(self.root), self.sha]),
                    (worker.sys, 'stdout', out), (worker.sys, 'stderr', err),
                    (worker, '_STARTUP_BEGAN_NS', 0),
                    (worker._startup_time, 'monotonic_ns', lambda: 1000000)):
                stack.enter_context(patch.object(obj, name, value))
            yield SimpleNamespace(out=out, err=err, constructions=constructions,
                tokenizers=tokenizers, events=server_events, manifest=manifest)

    def test_import_is_silent_and_does_not_import_any_model_package(self):
        original = builtins.__import__
        def observed(name, *args, **kwargs):
            if name.split('.', 1)[0] in {'ctranslate2', 'sentencepiece', 'transformers', 'sacremoses', 'torch'}:
                raise AssertionError('A diagnostic module import attempted model code.')
            return original(name, *args, **kwargs)
        out, err = io.StringIO(), io.StringIO()
        with patch.object(builtins, '__import__', observed), redirect_stdout(out), redirect_stderr(err):
            loaded = load_worker()
        self.assertEqual(out.getvalue(), '')
        self.assertEqual(err.getvalue(), '')
        self.assertEqual(loaded.PAIR_REVISION, worker.PAIR_REVISION)

    def test_fixed_phase_has_only_ascii_elapsed_and_is_flushed(self):
        err = FlushedText()
        with patch.object(worker.sys, 'stderr', err), patch.object(worker, '_STARTUP_BEGAN_NS', 1000), \
                patch.object(worker._startup_time, 'monotonic_ns', lambda: 1234567000):
            worker._startup_phase('lease_read')
        self.assertEqual(err.getvalue(), 'MARIAN_STARTUP phase=lease_read elapsed_ms=1234\n')
        self.assertEqual(err.flushes, 1)
        self.assertTrue(err.getvalue().isascii())

    def test_unknown_or_untrusted_phase_is_refused_before_any_output(self):
        err = FlushedText()
        with patch.object(worker.sys, 'stderr', err):
            for value in ('private/path', 'lease_read\n::warning::payload', 'unknown', 1, True, None, []):
                with self.subTest(value=type(value).__name__), self.assertRaises(ValueError):
                    worker._startup_phase(value)
        self.assertEqual(err.getvalue(), '')
        self.assertEqual(err.flushes, 0)

    def test_main_preserves_exact_lease_admission_order_and_native_cleanup(self):
        with self.main_context() as observed:
            worker.main()
        self.assertEqual(observed.events, ['verify',
            ('network_guard', 18091), 'native', 'serve', 'native_close'])
        self.assertEqual(self.phases(observed.err), ['stdlib_ready', 'lease_read',
            'lease_received', 'runtime_verify', 'runtime_verified',
            'network_guarded', 'native_admission', 'native_admitted'])
        self.assertEqual(observed.out.getvalue(), '')
        self.assertEqual(observed.stdin.buffer.read(), b'')

    def test_invalid_lease_is_still_refused_before_any_admission(self):
        invalid = [b'no newline', b'x' * 1025 + b'\n']
        for value in ({'nonce': self.nonce, 'threads': True}, {'nonce': self.nonce, 'threads': 0},
                      {'nonce': self.nonce, 'threads': 5}, {'nonce': 'wrong', 'threads': 2},
                      {**self.lease, 'extra': 'private-source-text'}):
            invalid.append(json.dumps(value).encode() + b'\n')
        for raw in invalid:
            with self.subTest(size=len(raw)), self.main_context(raw) as observed:
                with self.assertRaises((ValueError, TypeError)):
                    worker.main()
                self.assertEqual(observed.events, [])
                self.assertEqual(self.phases(observed.err), ['stdlib_ready', 'lease_read'])
                self.assertNotIn('private-source-text', observed.err.getvalue())

    def test_verification_error_keeps_original_exception_and_does_not_claim_success(self):
        failure = ValueError('private model path must not be printed')
        with self.main_context(verify_error=failure) as observed:
            with self.assertRaises(ValueError) as raised:
                worker.main()
            self.assertIs(raised.exception, failure)
        self.assertEqual(observed.events, ['verify'])
        self.assertEqual(self.phases(observed.err)[-1], 'runtime_verify')
        self.assertNotIn(str(failure), observed.err.getvalue())

    def test_native_admission_error_never_enters_serve(self):
        failure = OSError('private native detail')
        with self.main_context(native_error=failure) as observed:
            with self.assertRaises(OSError) as raised:
                worker.main()
            self.assertIs(raised.exception, failure)
        self.assertEqual(observed.events[-1], 'native')
        self.assertEqual(self.phases(observed.err)[-1], 'native_admission')
        self.assertNotIn(str(failure), observed.err.getvalue())

    def test_serve_error_still_closes_original_native_handle(self):
        failure = RuntimeError('private startup detail')
        with self.main_context(serve_error=failure) as observed:
            with self.assertRaises(RuntimeError) as raised:
                worker.main()
            self.assertIs(raised.exception, failure)
        self.assertEqual(observed.events[-2:], ['serve', 'native_close'])
        self.assertNotIn(str(failure), observed.err.getvalue())

    def test_model_free_serve_preserves_exact_readiness_and_both_model_recipes(self):
        with self.serve_context() as observed:
            worker.serve(self.root, observed.manifest, self.lease, 18091)
        identity = json.loads(observed.out.getvalue())
        self.assertEqual(identity, {'schema': 'resonance-opus-marian-owner/1', 'nonce': self.nonce,
            'manifest_sha256': self.sha, 'revision': worker.PAIR_REVISION,
            'model_pair': worker.MODEL_PAIR, 'protocol': 'opus-marian-pair-ct2/1',
            'port': 18091, 'pid': os.getpid()})
        self.assertEqual(observed.out.getvalue(), json.dumps(identity) + '\n')
        self.assertEqual(observed.events, ['bind', 'parent_lease_started', 'serve', 'close'])
        self.assertEqual([path for path, _ in observed.constructions],
            [self.root / 'models/en-uk/ct2', self.root / 'models/uk-en/ct2'])
        self.assertTrue(all(kwargs == {'device': 'cpu', 'compute_type': 'int8',
            'intra_threads': 2, 'inter_threads': 1} for _, kwargs in observed.constructions))
        self.assertEqual([kwargs for _, kwargs in observed.tokenizers], [
            {'local_files_only': True, 'trust_remote_code': False, 'source_lang': 'en', 'target_lang': 'uk'},
            {'local_files_only': True, 'trust_remote_code': False, 'source_lang': 'uk', 'target_lang': 'en'}])
        self.assertEqual(self.phases(observed.err), ['listener_bound', 'tokenizer_source_verified',
            'core_loaded', 'ctranslate2_import', 'ctranslate2_imported', 'sentencepiece_import',
            'sentencepiece_imported', 'transformers_import', 'transformers_imported',
            'sacremoses_import', 'sacremoses_imported', 'tokenizer_classes_imported',
            'runtime_versions_verified', 'parent_lease_started', 'tokenizer_en_uk_load', 'tokenizer_en_uk_loaded',
            'model_en_uk_load', 'model_en_uk_loaded', 'tokenizer_uk_en_load', 'tokenizer_uk_en_loaded',
            'model_uk_en_load', 'model_uk_en_loaded', 'ready_identity', 'serving'])
        self.assertEqual(observed.err.flushes, len(self.phases(observed.err)))

    def test_original_tokenizer_refusal_does_not_claim_model_loading(self):
        with self.serve_context(bad_tokenizer=True) as observed:
            with self.assertRaisesRegex(ValueError, 'tokenizer identity'):
                worker.serve(self.root, observed.manifest, self.lease, 18091)
        self.assertEqual(observed.constructions, [])
        self.assertEqual(observed.out.getvalue(), '')
        self.assertEqual(self.phases(observed.err)[-1], 'tokenizer_en_uk_load')
        self.assertEqual(observed.events, ['bind', 'parent_lease_started', 'close'])

    def test_second_model_failure_retains_phase_and_original_exception(self):
        failure = RuntimeError('private model failure text')
        with self.serve_context(model_failure=failure) as observed:
            with self.assertRaises(RuntimeError) as raised:
                worker.serve(self.root, observed.manifest, self.lease, 18091)
            self.assertIs(raised.exception, failure)
        self.assertEqual(len(observed.constructions), 2)
        self.assertEqual(observed.out.getvalue(), '')
        self.assertEqual(self.phases(observed.err)[-1], 'model_uk_en_load')
        self.assertNotIn(str(failure), observed.err.getvalue())
        self.assertEqual(observed.events, ['bind', 'parent_lease_started', 'close'])

    def test_actual_script_entry_preserves_fixed_failure_stdout_and_exit(self):
        out, err = io.StringIO(), FlushedText()
        with patch.object(sys, 'argv', [str(WORKER)]), redirect_stdout(out), redirect_stderr(err):
            with self.assertRaises(SystemExit) as raised:
                runpy.run_path(str(WORKER), run_name='__main__')
        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(out.getvalue(), '{"error":"The reviewed local translator could not start."}\n')
        self.assertEqual(self.phases(err), ['script_enter', 'stdlib_ready', 'startup_failed'])
        self.assertNotIn(str(self.root), err.getvalue())


    def test_post_admission_diagnostic_write_or_flush_failure_closes_native_handle(self):
        for operation in ('write', 'flush'):
            failure = OSError('private diagnostic failure')
            class FailingPhaseText(FlushedText):
                armed = False
                def write(self, value):
                    if 'phase=native_admitted ' in value:
                        self.armed = True
                        if operation == 'write':
                            raise failure
                    return super().write(value)
                def flush(self):
                    if self.armed and operation == 'flush':
                        raise failure
                    return super().flush()
            err = FailingPhaseText()
            with self.subTest(operation=operation), self.main_context() as observed:
                with patch.object(worker.sys, 'stderr', err):
                    with self.assertRaises(OSError) as raised:
                        worker.main()
                    self.assertIs(raised.exception, failure)
                self.assertEqual(observed.events, ['verify',
                    ('network_guard', 18091), 'native', 'native_close'])
                self.assertNotIn('serve', observed.events)
                self.assertNotIn(str(failure), err.getvalue())


    def test_runtime_imports_and_identity_checks_finish_before_stdin_reader_starts(self):
        original_import = builtins.__import__
        imports, versions = [], []
        expected = {'ctranslate2': '4.9.1', 'sentencepiece': '0.2.3',
                    'transformers': '4.57.6', 'sacremoses': '0.1.1', 'numpy': '1.26.4'}
        with self.serve_context() as observed:
            def watched_import(name, globals=None, locals=None, fromlist=(), level=0):
                if name in ('ctranslate2', 'sentencepiece', 'transformers', 'sacremoses'):
                    self.assertNotIn('parent_lease_started', observed.events)
                    imports.append((name, tuple(fromlist or ())))
                return original_import(name, globals, locals, fromlist, level)

            def checked_version(name):
                self.assertNotIn('parent_lease_started', observed.events)
                versions.append(name)
                return expected[name]

            with patch.object(builtins, '__import__', watched_import), \
                    patch.object(worker.importlib.metadata, 'version', checked_version):
                worker.serve(self.root, observed.manifest, self.lease, 18091)
        self.assertEqual(imports, [('ctranslate2', ()), ('sentencepiece', ()),
            ('transformers', ()), ('sacremoses', ()),
            ('transformers', ('MarianTokenizer',)), ('sacremoses', ('MosesPunctNormalizer',))])
        self.assertEqual(versions, list(expected))
        self.assertEqual(observed.events, ['bind', 'parent_lease_started', 'serve', 'close'])
        phases = self.phases(observed.err)
        self.assertEqual(phases.index('parent_lease_started'), phases.index('runtime_versions_verified') + 1)
        self.assertEqual(phases.index('tokenizer_en_uk_load'), phases.index('parent_lease_started') + 1)
        self.assertEqual(len(observed.constructions), 2)

    def test_dependency_import_failure_never_starts_stdin_reader_or_loads_models(self):
        original_import = builtins.__import__
        for rejected in ('ctranslate2', 'sentencepiece', 'transformers', 'sacremoses'):
            failure = RuntimeError('private import failure detail')
            with self.subTest(module=rejected), tempfile.TemporaryDirectory() as folder:
                with patch.object(self, 'root', Path(folder).resolve(strict=True)), self.serve_context() as observed:
                    def refused_import(name, globals=None, locals=None, fromlist=(), level=0):
                        if name == rejected:
                            raise failure
                        return original_import(name, globals, locals, fromlist, level)
                    with patch.object(builtins, '__import__', refused_import):
                        with self.assertRaises(RuntimeError) as raised:
                            worker.serve(self.root, observed.manifest, self.lease, 18091)
                        self.assertIs(raised.exception, failure)
                self.assertEqual(observed.events, ['bind', 'close'])
                self.assertEqual(observed.constructions, [])
                self.assertEqual(observed.tokenizers, [])
                self.assertEqual(observed.out.getvalue(), '')
                self.assertNotIn(str(failure), observed.err.getvalue())

    def test_unadmitted_runtime_version_never_starts_stdin_reader_or_loads_models(self):
        expected = {'ctranslate2': '4.9.1', 'sentencepiece': '0.2.3',
                    'transformers': '4.57.6', 'sacremoses': '0.1.1', 'numpy': '1.26.4'}
        for rejected in expected:
            with self.subTest(module=rejected), tempfile.TemporaryDirectory() as folder:
                with patch.object(self, 'root', Path(folder).resolve(strict=True)), self.serve_context() as observed:
                    def wrong_version(name):
                        return '0.0.0' if name == rejected else expected[name]
                    with patch.object(worker.importlib.metadata, 'version', wrong_version):
                        with self.assertRaisesRegex(ValueError, 'runtime version changed'):
                            worker.serve(self.root, observed.manifest, self.lease, 18091)
                self.assertEqual(observed.events, ['bind', 'close'])
                self.assertEqual(observed.constructions, [])
                self.assertEqual(observed.tokenizers, [])
                self.assertEqual(observed.out.getvalue(), '')

    def test_stdin_reader_start_failure_closes_listener_before_models_or_readiness(self):
        failure = OSError('private thread startup detail')

        class RefusedThread:
            def __init__(self, *, target, daemon):
                self.target, self.daemon = target, daemon

            def start(self):
                raise failure

        with self.serve_context() as observed, patch.object(worker.threading, 'Thread', RefusedThread):
            with self.assertRaises(OSError) as raised:
                worker.serve(self.root, observed.manifest, self.lease, 18091)
            self.assertIs(raised.exception, failure)
        self.assertEqual(observed.events, ['bind', 'close'])
        self.assertEqual(observed.constructions, [])
        self.assertEqual(observed.tokenizers, [])
        self.assertEqual(observed.out.getvalue(), '')
        self.assertEqual(self.phases(observed.err)[-1], 'runtime_versions_verified')
        self.assertNotIn(str(failure), observed.err.getvalue())

    def check_actual_lifetime_pipe(self, closing):
        child_source = (
            'import importlib.util, sys, threading, time\n'
            'spec = importlib.util.spec_from_file_location("lease_worker", sys.argv[1])\n'
            'worker = importlib.util.module_from_spec(spec)\n'
            'spec.loader.exec_module(worker)\n'
            'threading.Thread(target=worker._parent_lifetime, daemon=True).start()\n'
            'sys.stdout.buffer.write(b"LEASE_READY\\n")\n'
            'sys.stdout.buffer.flush()\n'
            'while True: time.sleep(.05)\n'
        )
        process = subprocess.Popen(
            [sys.executable, '-I', '-S', '-B', '-X', 'utf8', '-c', child_source, str(WORKER)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        result = queue.Queue(maxsize=1)

        def read_ready():
            try:
                result.put(process.stdout.readline())
            except BaseException as error:
                result.put(error)

        reader = threading.Thread(target=read_ready, daemon=True)
        reader_started = False
        try:
            reader.start()
            reader_started = True
            self.assertEqual(result.get(timeout=5), b'LEASE_READY\n')
            self.assertIsNone(process.poll(), 'The open, empty pipe must keep the lease alive.')
            if closing:
                process.stdin.close()
            else:
                process.stdin.write(b'!')
                process.stdin.flush()
            self.assertEqual(process.wait(timeout=5), 0)
            reader.join(timeout=5)
            self.assertFalse(reader.is_alive())
            self.assertEqual(process.stdout.read(), b'')
            self.assertEqual(process.stderr.read(), b'')
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
            if reader_started:
                reader.join(timeout=5)
                self.assertFalse(reader.is_alive(), 'The real child reader must settle before fixture cleanup.')

    def test_pipe_eof_still_ends_real_child_while_parent_remains_alive(self):
        self.check_actual_lifetime_pipe(closing=True)

    def test_unexpected_pipe_byte_still_ends_real_child_without_waiting_for_eof(self):
        self.check_actual_lifetime_pipe(closing=False)


if __name__ == '__main__':
    unittest.main()
