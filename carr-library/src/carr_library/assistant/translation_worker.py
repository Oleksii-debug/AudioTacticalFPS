"""Owned, offline MADLAD worker; launched with -I -S -B, never imported by UI.

Only the parent-approved complete runtime is added to the import path. The
parent's stdin pipe is a lifetime lease: an exited parent cannot leave a server.
Python socket guards complement pinned native code; they are not an OS sandbox.
"""
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
from select import select
import socket
import stat
import sys
import threading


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
    if (value['engine'] != 'madlad-local' or value['license_accepted'] is not True
            or value['trusted_weights'] is not True):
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
    if len(sys.argv) != 3 or not re.fullmatch('[0-9a-f]{64}', sys.argv[2]):
        raise ValueError('explicit reviewed runtime required')
    raw = sys.stdin.buffer.readline(1025)
    if not raw.endswith(b'\n') or len(raw) > 1024:
        raise ValueError('invalid startup lease')
    startup = json.loads(raw, object_pairs_hook=_unique)
    if (set(startup) != {'nonce', 'threads'} or not re.fullmatch('[0-9a-f]{32}', startup['nonce'])
            or type(startup['threads']) is not int or not 1 <= startup['threads'] <= 4):
        raise ValueError('invalid startup lease')
    threading.Thread(target=_parent_lifetime, daemon=True).start()
    root = Path(sys.argv[1]).absolute()
    manifest = verify(root, sys.argv[2])
    port = manifest['settings']['port']
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('invalid loopback port')
    _network_guard(port)
    # Reserve the real OS port before loading the 3 GB model. Never probe or
    # attach to an unknown process that happens to answer at this address.
    native_handle = _activate_native_runtime(root)
    try:
        serve(root, manifest, startup, port)
    finally:
        if native_handle is not None:
            native_handle.close()


def serve(root, manifest, startup, port):
    with LoopbackServer(('127.0.0.1', port), BaseHTTPRequestHandler) as server:
        sys.path.insert(0, str(root / 'site'))
        spec = importlib.util.spec_from_file_location('madlad_core', root / 'madlad_core.py')
        core = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(core)
        import ctranslate2
        import sentencepiece
        if ctranslate2.__version__ != '4.9.1' or sentencepiece.__version__ != '0.2.3':
            raise ValueError('inference runtime version changed')
        tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(root / 'model/spiece.model'))
        translator = ctranslate2.Translator(str(root / 'model'), device='cpu', compute_type='int8',
            intra_threads=startup['threads'], inter_threads=1)
        identity = {'schema': 'carr-managed-translator/1', 'nonce': startup['nonce'],
                    'manifest_sha256': sys.argv[2], 'revision': manifest['revision'],
                    'port': port, 'pid': os.getpid()}
        server.RequestHandlerClass = handler(core, tokenizer, translator, identity)
        print(json.dumps(identity), flush=True)
        server.serve_forever(poll_interval=.2)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # Do not disclose model paths or untrusted native error strings.
        print('{"error":"The reviewed local translator could not start."}', flush=True)
        sys.exit(1)
