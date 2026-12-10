"""Explicit setup and owned start of the pinned local Qwen3 research server.

The plan is inert. Setup requires consent, creates a new external directory and
never registers a provider. Start verifies the same assets again, owns one fixed
loopback server, and keeps its files and application lease until native cleanup.
"""
from __future__ import annotations

import argparse
from collections import deque
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import stat
import struct
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from carr_library.research import local_model_profile
from carr_library.audio.capture_process import start_owned_process, stop_owned_process
from carr_library.audio.jobs import checked_directory, verified_reader
from carr_library.audio.model_manifest import local_path
from carr_library.file_publication import publish_directory_no_replace
from carr_library.installation_lease import installed_entrypoint, plain

HERE = Path(__file__).absolute().parent
SUPPORT = HERE if HERE.name == 'research-model-setup' else HERE / 'research-model-setup'
LOCK_SHA256 = '1211721f33f9621485fb8c2de164ff0d96484889e926138c42b90354abac9c10'
ENDPOINT = 'http://127.0.0.1:18089'
HOST, PORT = '127.0.0.1', 18089
MANIFEST = 'research-model-runtime.json'
MODEL = 'qwen3-4b-instruct-2507-q8_0'
MODEL_FILE = 'Qwen_Qwen3-4B-Instruct-2507-Q8_0.gguf'
CONTEXT_TOKENS = 4096
MAX_SMALL = 128 * 1024
RESERVE = 256 * 1024**2
START_SECONDS = 300
DOWNLOAD_HOSTS = frozenset(('github.com', 'release-assets.githubusercontent.com',
    'objects.githubusercontent.com', 'huggingface.co', 'us.aws.cdn.hf.co',
    'cas-bridge.xethub.hf.co'))


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError('Local model operation cancelled.')


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate local model manifest field.')
        result[key] = value
    return result


def _decode(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Non-finite manifest value.')))


def _read(path, maximum=MAX_SMALL):
    info = plain(path)
    if not 0 < info.st_size <= maximum:
        raise ValueError('The local model metadata exceeds its byte limit.')
    with verified_reader(path) as stream:
        raw = stream.read(maximum + 1)
    if len(raw) != info.st_size:
        raise ValueError('The local model metadata changed while reading.')
    return raw


def inputs():
    """Compiled identity binds the finite support graph before any side effect."""
    raw = _read(SUPPORT / 'source-lock.json')
    if hashlib.sha256(raw).hexdigest() != LOCK_SHA256:
        raise ValueError('The reviewed local model source lock changed.')
    lock = _decode(raw)
    if (local_model_profile.MODEL != MODEL
            or local_model_profile.ENDPOINT != ENDPOINT + '/v1'
            or local_model_profile.SOURCE_LOCK_SHA256 != LOCK_SHA256
            or lock['model']['alias'] != MODEL):
        raise ValueError('The installed research profile differs from this runtime.')
    for name, row in lock['notices'].items():
        notice = _read(SUPPORT / name)
        if len(notice) != row['bytes'] or hashlib.sha256(notice).hexdigest() != row['sha256']:
            raise ValueError('An original local model license or model card changed.')
    return lock, raw


def plan():
    lock, _ = inputs()
    return dict(schema=1, action='PLAN_ONLY', runtime='llama.cpp b6000 / Windows x64 CPU',
        model=lock['model']['repository'], revision=lock['model']['revision'],
        model_alias=MODEL, endpoint=ENDPOINT, model_license='Apache-2.0',
        runtime_license='MIT; original dependency notices retained',
        download_bytes=lock['runtime']['archive']['bytes'] + sum(
            row['bytes'] for row in lock['model']['files'].values()),
        scope='Private optional setup; no provider registration or inference.',
        quality='Research answers require source review; setup does not certify answer quality.')


def _windows():
    if (sys.platform != 'win32' or struct.calcsize('P') != 8
            or sys.version_info[:3] != (3, 11, 18)):
        raise ValueError('Use the installed Windows x64 CPython 3.11.18 controller for this pinned runtime.')


def _external(value, *, new=False):
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Choose an absolute local path without parent traversal.')
    path = local_path(path, must_exist=not new)
    installed = local_path(HERE.parent.parent if HERE.parent.name == 'tools' else HERE.parent)
    if path.is_relative_to(installed) or installed.is_relative_to(path):
        raise ValueError('Keep the optional model outside the application installation.')
    if new and os.path.lexists(path):
        raise FileExistsError('The selected model folder already exists; choose a new folder.')
    return path


def _url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError('The fixed model download left its reviewed HTTPS hosts.')
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections, max_repeats = 4, 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _download(row, path, cancelled):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
        urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(_url(row['url']), headers={
        'Accept-Encoding': 'identity', 'User-Agent': 'Resonance-explicit-local-model-setup/1'})
    deadline, count, digest = time.monotonic() + 3600, 0, hashlib.sha256()
    _cancel(cancelled)
    with opener.open(request, timeout=30) as response, path.open('xb') as output:
        _url(response.geturl())
        if response.status != 200:
            raise ValueError('The model download is not a complete response.')
        while True:
            _cancel(cancelled)
            if time.monotonic() >= deadline:
                raise TimeoutError('The model download exceeded its time allowance.')
            block = response.read1(min(1024**2, row['bytes'] - count + 1))
            if not block:
                break
            count += len(block)
            if count > row['bytes'] or shutil.disk_usage(path.parent).free < RESERVE:
                raise OSError('The model download exceeded its size or free-space allowance.')
            output.write(block)
            digest.update(block)
        output.flush()
        os.fsync(output.fileno())
    _cancel(cancelled)
    if count != row['bytes'] or digest.hexdigest() != row['sha256']:
        raise ValueError('The model download failed its exact byte identity check.')


def _files(lock, raw):
    result = {'source-lock.json': dict(bytes=len(raw), sha256=LOCK_SHA256)}
    result.update({'models/' + name: {key: row[key] for key in ('bytes', 'sha256')}
                   for name, row in lock['model']['files'].items()})
    archive = lock['runtime']['archive']
    result['runtime/' + archive['name']] = {key: archive[key] for key in ('bytes', 'sha256')}
    result.update({'notices/' + name: {key: row[key] for key in ('bytes', 'sha256')}
                   for name, row in lock['notices'].items()})
    return result


def _manifest(lock, raw):
    return dict(schema='resonance-local-research-qwen/1', source_lock_sha256=LOCK_SHA256,
        endpoint=ENDPOINT, model_alias=MODEL, model_revision=lock['model']['revision'],
        license_accepted=True, files=_files(lock, raw))


def _inventory(root, expected):
    actual, count = set(), 0
    for parent, folders, names in os.walk(checked_directory(root), followlinks=False):
        count += len(folders) + len(names)
        if count > 128:
            raise ValueError('The local model directory exceeds its path limit.')
        for name in folders:
            checked_directory(Path(parent) / name)
        for name in names:
            path = Path(parent) / name
            plain(path)
            actual.add(path.relative_to(root).as_posix())
    if actual != expected:
        raise ValueError('The local model directory has missing or unlisted files.')


def _hold(held, path, row, cancelled):
    _cancel(cancelled)
    if plain(path).st_size != row['bytes']:
        raise ValueError('A local model asset changed size.')
    stream = held.enter_context(verified_reader(path))
    digest, count = hashlib.sha256(), 0
    while True:
        _cancel(cancelled)
        block = stream.read(min(1024**2, row['bytes'] - count + 1))
        if not block:
            break
        count += len(block)
        if count > row['bytes']:
            raise ValueError('A local model asset exceeded its size limit.')
        digest.update(block)
    if count != row['bytes'] or digest.hexdigest() != row['sha256']:
        raise ValueError('A local model asset differs from the pinned upstream bytes.')
    stream.seek(0)
    return stream


@contextmanager
def verified_runtime(manifest, *, cancelled=lambda: False):
    lock, raw = inputs()
    manifest = _external(manifest)
    if manifest.name != MANIFEST:
        raise ValueError('Choose the prepared research-model-runtime.json file.')
    expected = _manifest(lock, raw)
    with ExitStack() as held:
        plain(manifest)
        stream = held.enter_context(verified_reader(manifest))
        if not 0 < os.fstat(stream.fileno()).st_size <= MAX_SMALL:
            raise ValueError('The local model manifest exceeds its byte limit.')
        data = stream.read(MAX_SMALL + 1)
        value = _decode(data)
        if value != expected or value.get('license_accepted') is not True:
            raise ValueError('The selected manifest differs from this exact local model profile.')
        _inventory(manifest.parent, set(expected['files']) | {MANIFEST})
        streams = {name: _hold(held, manifest.parent / name, row, cancelled)
                   for name, row in expected['files'].items()}
        yield lock, streams
        _inventory(manifest.parent, set(expected['files']) | {MANIFEST})


def _unpack(archive, destination, lock, cancelled):
    """Extract only exact flat upstream members into the owned private stage."""
    archive.seek(0)
    expected = lock['runtime']['files']
    with zipfile.ZipFile(archive) as zipped:
        entries = zipped.infolist()
        if (len(entries) != len(expected) or {row.filename for row in entries} != set(expected)
                or len(entries) > 64 or sum(row.file_size for row in entries) > 64 * 1024**2):
            raise ValueError('The pinned native archive has an unexpected inventory.')
        for item in entries:
            _cancel(cancelled)
            row = expected[item.filename]
            mode = item.external_attr >> 16
            if (Path(item.filename).name != item.filename or '/' in item.filename
                    or '\\' in item.filename or ':' in item.filename or item.is_dir()
                    or mode and not stat.S_ISREG(mode) or item.file_size != row['bytes']):
                raise ValueError('The pinned native archive has an unsafe member.')
            data = zipped.read(item)
            if len(data) != row['bytes'] or hashlib.sha256(data).hexdigest() != row['sha256']:
                raise ValueError('The pinned native archive member changed.')
            with (destination / item.filename).open('xb') as output:
                output.write(data)


def prepare(output, *, cancelled=lambda: False):
    _windows()
    lock, raw = inputs()
    output = _external(output, new=True)
    checked_directory(output.parent, create=True)
    needed = sum(row['bytes'] for row in _files(lock, raw).values()) + 512 * 1024**2
    if shutil.disk_usage(output.parent).free < needed:
        raise OSError('The model preparation needs 5 GiB of free working space.')
    with tempfile.TemporaryDirectory(prefix='.research-qwen-prepare-', dir=output.parent) as temporary:
        stage = Path(temporary) / 'prepared'
        stage.mkdir(mode=0o700)
        for folder in ('runtime', 'models', 'notices'):
            (stage / folder).mkdir()
        archive = lock['runtime']['archive']
        _download(archive, stage / 'runtime' / archive['name'], cancelled)
        for name, row in lock['model']['files'].items():
            _download(row, stage / 'models' / name, cancelled)
        (stage / 'source-lock.json').write_bytes(raw)
        for name in lock['notices']:
            (stage / 'notices' / name).write_bytes(_read(SUPPORT / name))
        (stage / MANIFEST).write_text(json.dumps(_manifest(lock, raw), ensure_ascii=False,
            sort_keys=True, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
        with verified_runtime(stage / MANIFEST, cancelled=cancelled) as (checked, streams):
            # Test the complete native inventory before publishing. These small
            # extracted bytes are discarded; each launch creates its own copy.
            native = Path(temporary) / 'native'
            native.mkdir(mode=0o700)
            _unpack(streams['runtime/' + archive['name']], native, checked, cancelled)
        _cancel(cancelled)
        publish_directory_no_replace(stage, output)
    return dict(status='PREPARED', manifest=str(output / MANIFEST), endpoint=ENDPOINT,
                model_alias=MODEL, registered=False)


def _command(executable, root):
    # Preserve the GGUF's upstream Qwen3 template; no ChatML override.
    return [str(executable), '--model', str(root / 'models' / MODEL_FILE),
        '--alias', MODEL, '--host', HOST, '--port', str(PORT), '--ctx-size', '4096',
        '--threads', '2', '--n-gpu-layers', '0', '--temp', '0', '--seed', '42',
        '--n-predict', '1536']


def _environment(native, temporary):
    allowed = {'systemroot', 'windir', 'systemdrive', 'comspec', 'number_of_processors',
               'processor_architecture', 'processor_identifier'}
    result = {key: value for key, value in os.environ.items() if key.casefold() in allowed}
    system = os.environ.get('SystemRoot', r'C:\Windows')
    result.update(PATH=str(native) + os.pathsep + str(Path(system) / 'System32'),
        TEMP=str(temporary), TMP=str(temporary), OMP_NUM_THREADS='2', OPENBLAS_NUM_THREADS='1',
        HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
    return result


@contextmanager
def _reserve_endpoint():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            reservation.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            reservation.bind((HOST, PORT))
        except OSError as error:
            raise RuntimeError('The local model port is already in use; no existing server was adopted or stopped.') from error
        yield reservation


class _Output:
    """Drain owned pipes continuously; bounded private memory, no prompt log file."""
    def __init__(self):
        self.lock = threading.Lock()
        self.blocks, self.size, self.bound = deque(), 0, False
        self.error = None
        self.threads = []

    def start(self, stream):
        def read():
            tail = b''
            try:
                while True:
                    block = stream.read1(4096) if hasattr(stream, 'read1') else stream.read(4096)
                    if not block:
                        return
                    with self.lock:
                        combined = tail + block
                        if b'HTTP server is listening, hostname: 127.0.0.1, port: 18089,' in combined:
                            self.bound = True
                        tail = combined[-128:]
                        self.blocks.append(block)
                        self.size += len(block)
                        while self.size > 256 * 1024:
                            self.size -= len(self.blocks.popleft())
            except Exception as error:
                self.error = error
        thread = threading.Thread(target=read, name='local-model-output', daemon=True)
        self.threads.append(thread)
        thread.start()

    def finish(self, process):
        for thread in self.threads:
            thread.join(timeout=5)
        if any(thread.is_alive() for thread in self.threads):
            raise RuntimeError('The stopped model still has an unsettled output reader.')
        for stream in (process.stdout, process.stderr):
            stream.close()

    def snapshot(self):
        with self.lock:
            return b''.join(self.blocks)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('The selected local model redirected its readiness response.')


def _model_declaration(raw):
    """Check both fixed b6000 declarations after health confirms readiness."""
    value = _decode(raw)
    if (type(value) is not dict or set(value) != {'models', 'object', 'data'}
            or value['object'] != 'list' or type(value['data']) is not list
            or len(value['data']) != 1 or type(value['models']) is not list
            or len(value['models']) != 1):
        raise ValueError('The local server did not declare the selected research model.')
    summary = value['models'][0]
    if (type(summary) is not dict or summary.get('name') != MODEL
            or summary.get('model') != MODEL or summary.get('type') != 'model'
            or summary.get('capabilities') != ['completion']
            or type(summary.get('details')) is not dict
            or summary['details'].get('format') != 'gguf'):
        raise ValueError('The local model declarations disagree with the selected research runtime.')
    model = value['data'][0]
    if (type(model) is not dict or model.get('id') != MODEL or model.get('object') != 'model'
            or model.get('owned_by') != 'llamacpp' or type(model.get('meta')) is not dict
            or type(model['meta'].get('vocab_type')) is not int
            or model['meta'].get('vocab_type') != 2
            or type(model['meta'].get('n_ctx_train')) is not int
            or model['meta']['n_ctx_train'] < CONTEXT_TOKENS):
        raise ValueError('The selected research runtime is not ready or declares an incompatible tokenizer.')


def _ready():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    # b6000 binds HTTP before loading its model. /v1/models is deliberately
    # available then, with meta:null; /health remains 503 until the model is
    # ready. Wait for that state before enforcing the unchanged model contract.
    with opener.open(ENDPOINT + '/health', timeout=1) as response:
        if response.status != 200:
            return False
        health = response.read(MAX_SMALL + 1)
    if len(health) > MAX_SMALL or _decode(health) != {'status': 'ok'}:
        raise ValueError('The local model returned an incompatible readiness response.')
    with opener.open(ENDPOINT + '/v1/models', timeout=1) as response:
        if response.status != 200:
            return False
        raw = response.read(MAX_SMALL + 1)
    if len(raw) > MAX_SMALL:
        raise ValueError('The local model declaration exceeds its byte limit.')
    _model_declaration(raw)
    return True


def _own_session(command, native, temporary, cancelled, on_ready, diagnostics):
    output, process = _Output(), None
    try:
        process = start_owned_process(command, cwd=native,
            env=_environment(native, temporary))
        output.start(process.stdout)
        output.start(process.stderr)
        deadline, ready = time.monotonic() + START_SECONDS, False
        while not cancelled():
            if process.poll() is not None:
                raise RuntimeError('The owned local model server exited before it was stopped.')
            if output.error is not None:
                raise RuntimeError('Cannot read the owned model output.') from output.error
            if not ready:
                if time.monotonic() >= deadline:
                    raise TimeoutError('The local model did not become ready within five minutes.')
                # The exact pinned child confirms successful bind before any
                # HTTP request. An unrelated service winning the release/bind
                # race is never treated as this owned server.
                if output.bound:
                    try:
                        ready = _ready()
                    except (urllib.error.URLError, TimeoutError):
                        pass
                if ready:
                    if process.poll() is not None:
                        raise RuntimeError('The owned local model exited during its readiness check.')
                    on_ready(dict(endpoint=ENDPOINT, model_alias=MODEL, pid=process.pid,
                        source_lock_sha256=LOCK_SHA256, api_weight_attestation=False))
            time.sleep(.1)
    finally:
        if process is not None:
            try:
                stop_owned_process(process)
            finally:
                output.finish(process)
        if diagnostics is not None:
            diagnostics(output.snapshot())


def run(manifest, *, cancelled=lambda: False, on_ready=lambda info: None, diagnostics=None):
    _windows()
    manifest = _external(manifest)
    # Reserve first: a second launch refuses before hashing 4.3 GB and never
    # adopts, signals or relabels another user's process.
    with _reserve_endpoint() as reservation, verified_runtime(manifest, cancelled=cancelled) as (lock, streams):
        with tempfile.TemporaryDirectory(prefix='resonance-research-qwen-owned-') as temporary:
            temporary = checked_directory(temporary)
            native = temporary / 'native'
            native.mkdir(mode=0o700)
            archive = lock['runtime']['archive']
            _unpack(streams['runtime/' + archive['name']], native, lock, cancelled)
            with ExitStack() as held:
                for name, row in lock['runtime']['files'].items():
                    _hold(held, native / name, row, cancelled)
                _cancel(cancelled)
                command = _command(native / 'llama-server.exe', manifest.parent)
                reservation.close()
                _own_session(command, native, temporary, cancelled, on_ready, diagnostics)
    return dict(status='STOPPED', endpoint=ENDPOINT, owned_family_stopped=True)


def _default_root():
    base = os.environ.get('LOCALAPPDATA')
    if not base:
        raise ValueError('LOCALAPPDATA is unavailable; choose an explicit absolute folder.')
    return Path(base) / 'Resonance/runtimes/research-qwen3-4b-q8_0-b6000'


def _choose(prompt, default):
    value = input(prompt + '\n[' + str(default) + ']\n> ').strip()
    return Path(value) if value else default


def _announce(info):
    print('\nГотово / Ready: ' + info['endpoint'], flush=True)
    print('Модель / Model: ' + info['model_alias'], flush=True)
    print('Залиште це вікно відкритим. Ctrl+C або закриття вікна зупиняє сервер.\n'
          'Keep this window open. Ctrl+C or closing the window stops this server.', flush=True)


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--interactive', action='store_true')
    action.add_argument('--download', action='store_true')
    action.add_argument('--start-interactive', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--accept-licenses', action='store_true')
    args = parser.parse_args(argv)
    if args.download and not args.accept_licenses:
        parser.error('Review the included licenses and provide --accept-licenses for explicit setup.')
    if args.manifest is not None and not args.start_interactive:
        parser.error('--manifest belongs to --start-interactive.')
    if args.output is not None and args.start_interactive:
        parser.error('--output belongs to setup, not start.')
    try:
        if not (args.interactive or args.download or args.start_interactive):
            print(json.dumps(plan(), ensure_ascii=False, indent=2))
            return 0
        if args.start_interactive:
            manifest = args.manifest or _choose('Виберіть research-model-runtime.json / Choose research-model-runtime.json',
                                                _default_root() / MANIFEST)
            manifest = _external(manifest)
            print('Локальний сервер / Local server: ' + ENDPOINT)
            print('Файли буде перевірено перед запуском. Завантаження не виконується.\n'
                  'Files are checked before start. No download is performed.')
            if input('Запустити? / Start? Enter YES: ').strip() != 'YES':
                return 0
            print('Перевірка файлів і запуск / Verifying files and starting…', flush=True)
            run(manifest, on_ready=_announce)
            return 0
        output = args.output
        if output is None:
            output = (_choose('Нова папка моделі / New model folder', _default_root())
                      if args.interactive else _default_root())
        output = _external(output, new=True)
        if args.interactive:
            info = plan()
            print('Qwen3-4B-Instruct-2507 Q8_0 / llama.cpp b6000 / Windows x64 CPU')
            print('Завантаження / Download: ' + str(info['download_bytes']) + ' bytes. Free disk: 5 GiB.')
            print('Модель / Model: Apache-2.0. Runtime: MIT and included dependency notices.')
            print('Ліцензії / Licenses: ' + str(SUPPORT))
            print('Папка / Folder: ' + str(output))
            print('Перевіряйте відповіді за джерелами. Профіль автоматично не реєструється.\n'
                  'Review answers against their sources. Provider registration remains a separate choice.')
            if input('Прийняти ліцензії та завантажити? / Accept licenses and download? Enter YES: ').strip() != 'YES':
                return 0
        result = prepare(output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        print('Далі запустіть StartLocalResearchModel.cmd / Next run StartLocalResearchModel.cmd')
        return 0
    except EOFError:
        print('Скасовано / Cancelled.')
        return 0
    except (KeyboardInterrupt, InterruptedError):
        print('\nЗупинено / Stopped. Provider registration was not changed.', file=sys.stderr)
        return 130
    except Exception as error:
        print('Не виконано / Not completed: ' + type(error).__name__ + ': ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
