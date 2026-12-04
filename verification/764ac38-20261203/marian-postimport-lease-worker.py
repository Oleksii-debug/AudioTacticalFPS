"""Owned, offline Marian pair candidate; launched with -I -S -B, never imported by UI.

Only the parent-approved complete runtime is added to the import path. The
parent's stdin pipe is a lifetime lease: an exited parent cannot leave a server.
Python socket guards complement pinned native code; they are not an OS sandbox.
"""
# Fixed startup diagnostics contain no paths, source text or exception details.
# Emit before the remaining stdlib imports so a stalled startup has a phase.
import sys as _startup_sys
import time as _startup_time
_STARTUP_BEGAN_NS = _startup_time.monotonic_ns()
_STARTUP_PHASES = frozenset(["script_enter","stdlib_ready","lease_read","lease_received","parent_lease_started","runtime_verify","runtime_verified","network_guarded","native_admission","native_admitted","listener_bound","tokenizer_source_verified","core_loaded","ctranslate2_import","ctranslate2_imported","sentencepiece_import","sentencepiece_imported","transformers_import","transformers_imported","sacremoses_import","sacremoses_imported","tokenizer_classes_imported","runtime_versions_verified","tokenizer_en_uk_load","tokenizer_en_uk_loaded","model_en_uk_load","model_en_uk_loaded","tokenizer_uk_en_load","tokenizer_uk_en_loaded","model_uk_en_load","model_uk_en_loaded","ready_identity","serving","startup_failed"])


def _startup_phase(phase):
    if type(phase) is not str or phase not in _STARTUP_PHASES:
        raise ValueError('Unknown fixed Marian startup phase.')
    elapsed_ms = max(0, (_startup_time.monotonic_ns() - _STARTUP_BEGAN_NS) // 1000000)
    _startup_sys.stderr.write('MARIAN_STARTUP phase=' + phase
                              + ' elapsed_ms=' + str(elapsed_ms) + '\n')
    _startup_sys.stderr.flush()


if __name__ == '__main__':
    _startup_phase('script_enter')

import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import importlib.metadata
import json
import os
from pathlib import Path
import re
from select import select
import socket
import stat
import sys
import threading

MODEL_PAIR = {
    'en-uk': {'repository': 'Helsinki-NLP/opus-mt-en-uk',
              'revision': '634fdc4b28bf0c8a1d4359cbbcfb29190a09dc0e',
              'source_weight_sha256': '1fc8dc07ff5880253c0a51946f28ee4977efb84fa4e4586258994845b7384780',
              'license': 'Apache-2.0', 'beam_size': 4},
    'uk-en': {'repository': 'Helsinki-NLP/opus-mt-uk-en',
              'revision': '1b9a2a0d1aa2a329d8476d2be5c7b0b27d5397b0',
              'source_weight_sha256': 'db67251736c28c6c703ce2ad11fbf2134f0d95b7ef053352d9e9df0f1b7ec633',
              'license': 'Apache-2.0', 'beam_size': 6},
}
PAIR_REVISION = 'opus-marian-pair-en-uk-634fdc4-uk-en-1b9a2a0-v1'
TOKENIZER_SOURCE_SHA256 = 'e0ec7547cd7c839738c7fa51e3526025f3a101939a2d74d10e03903d0ace9115'


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate manifest field')
        result[key] = value
    return result


def _regular(path, *, directory=False):
    for parent in (path, *path.parents):
        info = parent.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('linked runtime')
    info = path.stat()
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ValueError('invalid runtime entry')
    if not directory and info.st_nlink != 1:
        raise ValueError('linked runtime file')
    return info


def _digest(path):
    before = _regular(path)
    checksum = hashlib.sha256()
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size) != (before.st_dev, before.st_ino, before.st_size):
            raise ValueError('runtime changed before reading')
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(block)
    after = _regular(path)
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
        raise ValueError('runtime changed while reading')
    return checksum.hexdigest()


def verify(root, expected):
    root = Path(root).absolute()
    _regular(root, directory=True)
    path = root / 'manifest.json'
    if _regular(path).st_size > 16 * 1024 * 1024:
        raise ValueError('manifest budget')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('manifest changed')
    value = json.loads(raw, object_pairs_hook=_unique)
    files = value['files']
    if not isinstance(files, dict) or not 1 <= len(files) <= 40960:
        raise ValueError('manifest inventory budget')
    found, pending = set(), [root]
    count = 0
    while pending:
        parent = pending.pop()
        _regular(parent, directory=True)
        for entry in parent.iterdir():
            count += 1
            if count > 65536:
                raise ValueError('runtime inventory budget')
            info = entry.lstat()
            if stat.S_ISDIR(info.st_mode):
                _regular(entry, directory=True)
                pending.append(entry)
            elif entry != path:
                _regular(entry)
                name = entry.relative_to(root).as_posix()
                found.add(name)
                if files.get(name) != _digest(entry):
                    raise ValueError('runtime bytes changed')
    if found != set(files):
        raise ValueError('incomplete runtime inventory')
    if (value['engine'] != 'opus-marian-pair-local'
            or value['revision'] != PAIR_REVISION or value['model_pair'] != MODEL_PAIR
            or value['protocol'] != 'opus-marian-pair-ct2/1'
            or value['license_accepted'] is not True or value['trusted_weights'] is not True):
        raise ValueError('runtime not admitted')
    return value


def _network_guard(port):
    def audit(event, args):
        if event in ('socket.connect', 'socket.connect_ex', 'socket.getaddrinfo',
                     'subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.posix_spawnp'):
            raise PermissionError('offline translation worker')
        if event == 'socket.bind' and args[1] != ('127.0.0.1', port):
            raise PermissionError('only the selected loopback port is permitted')
    sys.addaudithook(audit)


def _parent_lifetime():
    # There is no command protocol and no inherited credential or source text.
    # Closing the owned pipe, including parent death, ends native inference too.
    sys.stdin.buffer.read(1)
    os._exit(0)


def _activate_native_runtime(root):
    # Reuse the product's verified bundle admission. The parent's Windows DLL
    # directory handles are not inherited by this isolated child. Both source
    # files are covered by the reviewed complete runtime inventory and checked
    # against current product bytes before spawning. No arbitrary package root
    # or environment-supplied DLL path is added.
    spec = importlib.util.spec_from_file_location('_resonance_translation_native',
        root / 'native_runtime.py', submodule_search_locations=[str(root)])
    native = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = native
    spec.loader.exec_module(native)
    return native.activate_bundled_runtime()


class LoopbackServer(HTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if os.name == 'nt':
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Rebind our stopped listener despite completed HTTP TIME_WAIT.
            # SO_REUSEPORT is never enabled: another live listener still fails.
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        # HTTPServer's default obtains an FQDN. This server needs no DNS or
        # reverse lookup: its authority is the explicit numeric loopback lease.
        self.server_name, self.server_port = '127.0.0.1', self.server_address[1]

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(15)
        return connection, address


def handler(core, tokenizer, translator, identity):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *_):
            pass

        def reply(self, status, value):
            raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(raw)

        def disconnected(self):
            try:
                ready, _, _ = select([self.connection], [], [], 0)
                return bool(ready) and self.connection.recv(1, socket.MSG_PEEK) == b''
            except OSError:
                return True

        def do_GET(self):
            if self.headers.get('Origin') is not None:
                self.reply(403, {'error': 'browser requests are not accepted'})
            elif self.path == '/health/' + identity['nonce']:
                self.reply(200, identity)
            elif self.path == '/languages':
                self.reply(200, core.CATALOG)
            else:
                self.reply(404, {'error': 'unknown route'})

        def do_POST(self):
            if self.path != '/translate' or self.headers.get('Origin') is not None:
                self.reply(403, {'error': 'request not permitted'})
                return
            try:
                lengths = self.headers.get_all('Content-Length') or []
                if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                        or self.headers.get('Transfer-Encoding') is not None
                        or self.headers.get_content_type() != 'application/json'):
                    raise ValueError('invalid request framing')
                size = int(lengths[0])
                if not 0 < size <= core.MAX_BODY:
                    raise ValueError('invalid request size')
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise ValueError('incomplete request')
                q, source, target = core.request(raw)
            except (ValueError, UnicodeError, OSError, RecursionError):
                self.reply(400, {'error': 'invalid request'})
                return
            try:
                translated, _, _ = core.infer(tokenizer, translator, q, source, target,
                                               cancelled=self.disconnected)
                self.reply(200, {'translatedText': translated})
            except (InterruptedError, BrokenPipeError, ConnectionResetError):
                return
            except (ValueError, RuntimeError, UnicodeError):
                self.reply(422, {'error': 'inference rejected'})
    return Handler


def main():
    _startup_phase('stdlib_ready')
    if len(sys.argv) != 3 or not re.fullmatch('[0-9a-f]{64}', sys.argv[2]):
        raise ValueError('explicit reviewed runtime required')
    _startup_phase('lease_read')
    raw = sys.stdin.buffer.readline(1025)
    if not raw.endswith(b'\n') or len(raw) > 1024:
        raise ValueError('invalid startup lease')
    startup = json.loads(raw, object_pairs_hook=_unique)
    if (set(startup) != {'nonce', 'threads'} or not re.fullmatch('[0-9a-f]{32}', startup['nonce'])
            or type(startup['threads']) is not int or not 1 <= startup['threads'] <= 4):
        raise ValueError('invalid startup lease')
    _startup_phase('lease_received')
    root = Path(sys.argv[1]).absolute()
    _startup_phase('runtime_verify')
    manifest = verify(root, sys.argv[2])
    _startup_phase('runtime_verified')
    port = manifest['settings']['port']
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('invalid loopback port')
    _network_guard(port)
    _startup_phase('network_guarded')
    # Reserve the real OS port before loading the selected pair. Never probe or
    # attach to an unknown process that happens to answer at this address.
    _startup_phase('native_admission')
    native_handle = _activate_native_runtime(root)
    try:
        _startup_phase('native_admitted')
        serve(root, manifest, startup, port)
    finally:
        if native_handle is not None:
            native_handle.close()


def serve(root, manifest, startup, port):
    with LoopbackServer(('127.0.0.1', port), BaseHTTPRequestHandler) as server:
        _startup_phase('listener_bound')
        site = root / 'site'
        sys.path.insert(0, str(site))
        for name, value in {
                'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
                'HF_HUB_DISABLE_TELEMETRY': '1', 'DO_NOT_TRACK': '1',
                'USE_TORCH': '0', 'USE_TF': '0', 'USE_FLAX': '0',
                'TOKENIZERS_PARALLELISM': 'false'}.items():
            os.environ[name] = value
        tokenizer_source = site / 'transformers/models/marian/tokenization_marian.py'
        if _digest(tokenizer_source) != TOKENIZER_SOURCE_SHA256:
            raise ValueError('reviewed Marian tokenizer source changed')
        _startup_phase('tokenizer_source_verified')
        spec = importlib.util.spec_from_file_location('marian_pair_core', root / 'marian_pair_core.py')
        core = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(core)
        _startup_phase('core_loaded')
        _startup_phase('ctranslate2_import')
        import ctranslate2
        _startup_phase('ctranslate2_imported')
        _startup_phase('sentencepiece_import')
        import sentencepiece
        _startup_phase('sentencepiece_imported')
        _startup_phase('transformers_import')
        import transformers
        _startup_phase('transformers_imported')
        _startup_phase('sacremoses_import')
        import sacremoses
        _startup_phase('sacremoses_imported')
        from transformers import MarianTokenizer
        from sacremoses import MosesPunctNormalizer
        _startup_phase('tokenizer_classes_imported')
        for name, expected in {
                'ctranslate2': '4.9.1', 'sentencepiece': '0.2.3',
                'transformers': '4.57.6', 'sacremoses': '0.1.1',
                'numpy': '1.26.4'}.items():
            if importlib.metadata.version(name) != expected:
                raise ValueError('inference runtime version changed')
        for module in (ctranslate2, sentencepiece, transformers, sacremoses):
            if not Path(module.__file__).resolve(strict=True).is_relative_to(site.resolve(strict=True)):
                raise ValueError('runtime package escaped its reviewed inventory')
        if core.PROTOCOL != manifest['protocol'] or core.BEAMS != {('en', 'uk'): 4, ('uk', 'en'): 6}:
            raise ValueError('Marian inference recipe changed')
        _startup_phase('runtime_versions_verified')
        # A pending synchronous stdin read can block NumPy's Windows DLL import.
        # The parent's creation-time kill-on-close Job already owns this startup;
        # start the unchanged pipe lease after verified imports, before models.
        threading.Thread(target=_parent_lifetime, daemon=True).start()
        _startup_phase('parent_lease_started')
        tokenizers, translators = {}, {}
        for direction in ('en-uk', 'uk-en'):
            pair = tuple(direction.split('-'))
            model_root = root / 'models' / direction
            _startup_phase('tokenizer_en_uk_load' if direction == 'en-uk' else 'tokenizer_uk_en_load')
            tokenizer = MarianTokenizer.from_pretrained(
                str(model_root / 'tokenizer'), local_files_only=True,
                trust_remote_code=False, source_lang=pair[0], target_lang=pair[1])
            if (type(tokenizer) is not MarianTokenizer or tokenizer.model_max_length != 512
                    or tokenizer.eos_token != '</s>' or tokenizer.eos_token_id != 0
                    or tokenizer.pad_token_id != 61586 or tokenizer.vocab_size != 61587
                    or tokenizer.supported_language_codes != []
                    or type(getattr(tokenizer.punc_normalizer, '__self__', None))
                        is not MosesPunctNormalizer):
                raise ValueError('bilingual Marian tokenizer identity changed')
            _startup_phase('tokenizer_en_uk_loaded' if direction == 'en-uk' else 'tokenizer_uk_en_loaded')
            ct2_config = json.loads((model_root / 'ct2/config.json').read_text(encoding='utf-8'),
                                    object_pairs_hook=_unique)
            if (ct2_config.get('eos_token') != '</s>'
                    or ct2_config.get('decoder_start_token') != '</s>'
                    or ct2_config.get('add_source_eos', False) is not False):
                raise ValueError('Marian source EOS convention changed')
            _startup_phase('model_en_uk_load' if direction == 'en-uk' else 'model_uk_en_load')
            translator = ctranslate2.Translator(
                str(model_root / 'ct2'), device='cpu', compute_type='int8',
                intra_threads=startup['threads'], inter_threads=1)
            if translator.device != 'cpu' or translator.compute_type not in ('int8', 'int8_float32'):
                raise ValueError('Marian CPU compute recipe changed')
            tokenizers[pair], translators[pair] = tokenizer, translator
            _startup_phase('model_en_uk_loaded' if direction == 'en-uk' else 'model_uk_en_loaded')
        identity = {'schema': 'resonance-opus-marian-owner/1', 'nonce': startup['nonce'],
                    'manifest_sha256': sys.argv[2], 'revision': manifest['revision'],
                    'model_pair': MODEL_PAIR, 'protocol': core.PROTOCOL,
                    'port': port, 'pid': os.getpid()}
        server.RequestHandlerClass = handler(core, tokenizers, translators, identity)
        _startup_phase('ready_identity')
        print(json.dumps(identity), flush=True)
        _startup_phase('serving')
        server.serve_forever(poll_interval=.2)

if __name__ == '__main__':
    try:
        main()
    except Exception:
        _startup_phase('startup_failed')
        # Do not disclose model paths or untrusted native error strings.
        print('{"error":"The reviewed local translator could not start."}', flush=True)
        sys.exit(1)
