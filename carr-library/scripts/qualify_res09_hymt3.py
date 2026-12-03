"""One fixed public96 Hy-MT3 Windows diagnostic; never promote application or quality."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import ctypes
from hashlib import sha1, sha256
import http.client
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
SOURCE_TREE = '0b27803b2fce1f5b19f05d207a040ceb7c72d724'
BOOTSTRAP_TREE = 'f0122ae5349f55ccf39137ca85961e230bfc2212'
RELATIVE_CORPUS = 'carr-library/packaging/hymt3-diagnostic/public96.json'
EXECUTABLE_SCOPES = (
    'carr-library/src', 'carr-library/bootstrap',
    'carr-library/scripts/res09_hymt3_contract.py',
    'carr-library/scripts/qualify_res09_hymt3.py',
    'carr-library/scripts/check_res09_hymt3.py',
    'carr-library/packaging/hymt3-diagnostic',
)
GIB = 1024**3
MAX_LOG = 2 * 1024**2
TOTAL_SECONDS = 3600
PORT = 18091
C = None
START = STOP = READER = JOB = None


def require(value, message):
    if not value:
        raise ValueError(message)


def plain(path, directory=False):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400
            and (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            and (directory or info.st_nlink == 1), 'A selected path is not ordinary and unlinked.')
    return info


def new_directory(path, forbidden=()):
    path = path.absolute()
    require(not os.path.lexists(path) and '..' not in path.parts, 'Use a fresh absolute directory.')
    parent = path.parent.resolve(strict=True)
    require(parent == path.parent, 'A new directory parent must be canonical.')
    for ancestor in (parent, *parent.parents):
        plain(ancestor, directory=True)
    require(not any(path.is_relative_to(root) or root.is_relative_to(path) for root in forbidden),
            'Work, evidence and source must be disjoint.')
    path.mkdir(mode=0o700)
    return path


def write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False) + '\n').encode('utf-8')
    with path.open('xb') as stream:
        stream.write(raw)
    return {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}


def git(*args):
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    result = subprocess.run(['git', '--no-replace-objects', '-c', 'core.fsmonitor=false',
                             '-C', str(ROOT), *args], env=env, capture_output=True,
                            timeout=30, check=True)
    require(len(result.stdout) <= 8 * 1024**2 and len(result.stderr) <= 1024**2,
            'Git identity output exceeds its bound.')
    return result.stdout


def source_identity(commit):
    require(re.fullmatch('[0-9a-f]{40}', commit) and
            git('rev-parse', 'HEAD').decode().strip() == commit, 'Exact controller checkout required.')
    require(git('rev-parse', 'HEAD:carr-library/src').decode().strip() == SOURCE_TREE
            and git('rev-parse', 'HEAD:carr-library/bootstrap').decode().strip() == BOOTSTRAP_TREE,
            'The reused ownership source differs from the reviewed exact candidate.')
    require(not git('status', '--porcelain=v1', '--untracked-files=all', '--ignored=matching',
                    '--', *EXECUTABLE_SCOPES).strip(), 'Executable source is changed or has extra files.')
    listing = git('ls-tree', '-rz', 'HEAD', '--', *EXECUTABLE_SCOPES)
    files = {}
    for row in listing.split(b'\0'):
        if not row:
            continue
        header, name = row.split(b'\t', 1)
        mode, kind, oid = header.decode('ascii').split()
        relative = name.decode('utf-8')
        require(mode == '100644' and kind == 'blob' and len(files) < 2048,
                'Executable source mode/count changed.')
        path = ROOT / relative
        plain(path)
        raw = path.read_bytes()
        require(len(raw) <= 2 * 1024**2 and
                sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest() == oid,
                'Actual source bytes differ from Git: ' + relative)
        files[relative] = {'git_blob': oid, 'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
    require(RELATIVE_CORPUS in files and len(files) > 500, 'The complete source inventory is missing.')
    return {'commit': commit, 'tree': git('rev-parse', 'HEAD^{tree}').decode().strip(),
            'source_tree': SOURCE_TREE, 'bootstrap_tree': BOOTSTRAP_TREE, 'files': files}


def host():
    require(os.name == 'nt' and sys.implementation.name == 'cpython'
            and sys.version_info[:3] == (3, 11, 18) and struct.calcsize('P') == 8
            and sys.flags.isolated and sys.flags.utf8_mode and sys.dont_write_bytecode,
            'Use physical Windows x64 CPython3.11.18 with -I -B -X utf8.')
    executable = Path(sys.executable).resolve(strict=True)
    require(sys.prefix == sys.base_prefix and Path(sys.prefix).resolve() == executable.parent,
            'Do not use a Windows venv redirector for native ownership.')
    plain(executable)
    return {'python': sys.version, 'executable': str(executable),
            'prefix': sys.prefix, 'physical_prefix': True, 'pid': os.getpid()}


def load_source():
    global C, START, STOP, READER, JOB
    require(importlib.util.find_spec('carr_library') is None
            and not any(name == 'carr_library' or name.startswith('carr_library.') for name in sys.modules),
            'The standalone diagnostic must not inherit an installed application.')
    sys.path.insert(0, str(SCRIPT_DIR))
    C = importlib.import_module('res09_hymt3_contract')
    require(Path(C.__file__).resolve() == SCRIPT_DIR / 'res09_hymt3_contract.py',
            'Diagnostic protocol source origin changed.')
    sys.path[:0] = [str(ROOT / 'carr-library/src'), str(ROOT / 'carr-library/bootstrap/src')]
    capture = importlib.import_module('carr_library.audio.capture_process')
    jobs = importlib.import_module('carr_library.audio.jobs')
    JOB = importlib.import_module('carr_library.audio.windows_job')
    START, STOP, READER = capture.start_owned_process, capture.stop_owned_process, jobs.verified_reader
    return loaded_origins()


def loaded_origins():
    result = {}
    for name, module in tuple(sys.modules.items()):
        if name == 'carr_library' or name.startswith('carr_library.'):
            location = getattr(module, '__file__', None)
            if location is None:
                require(name == 'carr_library', 'Unexpected namespace in source ownership package.')
                continue
            path = Path(location).resolve(strict=True)
            require(path.is_relative_to(ROOT / 'carr-library/src'), 'An application import escaped exact source.')
            result[name] = path.relative_to(ROOT).as_posix()
    return result


def affinity():
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.GetCurrentProcess.restype = ctypes.c_void_p
    api.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
                                          ctypes.POINTER(ctypes.c_size_t)]
    api.GetProcessAffinityMask.restype = ctypes.c_int
    api.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    api.SetProcessAffinityMask.restype = ctypes.c_int
    process, system = ctypes.c_size_t(), ctypes.c_size_t()
    handle = api.GetCurrentProcess()
    require(api.GetProcessAffinityMask(handle, ctypes.byref(process), ctypes.byref(system)),
            'Cannot read actual CPU affinity.')
    bits = [1 << index for index in range(64) if process.value & (1 << index)]
    require(len(bits) >= 2, 'Two admitted CPUs are required.')
    selected = bits[0] | bits[1]
    require(api.SetProcessAffinityMask(handle, selected), 'Cannot bound controller affinity.')
    require(api.GetProcessAffinityMask(handle, ctypes.byref(process), ctypes.byref(system))
            and process.value == selected, 'CPU affinity readback failed.')
    return selected


def capacity(path, *, before_assets):
    class Memory(ctypes.Structure):
        _fields_ = [('length', ctypes.c_uint32), ('load', ctypes.c_uint32),
                    ('total_physical', ctypes.c_uint64), ('available_physical', ctypes.c_uint64),
                    ('total_pagefile', ctypes.c_uint64), ('available_pagefile', ctypes.c_uint64),
                    ('total_virtual', ctypes.c_uint64), ('available_virtual', ctypes.c_uint64),
                    ('available_extended', ctypes.c_uint64)]
    memory = Memory()
    memory.length = ctypes.sizeof(memory)
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(Memory)]
    api.GlobalMemoryStatusEx.restype = ctypes.c_int
    require(api.GlobalMemoryStatusEx(ctypes.byref(memory)), 'Cannot observe actual free memory.')
    disk = shutil.disk_usage(path).free
    require(memory.available_physical >= 4 * GIB
            and disk >= (4 if before_assets else 1) * GIB,
            'Actual capacity is below 4 GiB available RAM / admitted disk.')
    return {'available_memory_bytes': memory.available_physical, 'free_disk_bytes': disk,
            'phase': 'before_assets' if before_assets else 'before_native',
            'minimum_ram_bytes': 4 * GIB, 'minimum_disk_bytes': (4 if before_assets else 1) * GIB}


def bounded_native_job(process, mask):
    limits = JOB._ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = 0x2000 | 0x0200 | 0x0010 | 0x0008
    limits.BasicLimitInformation.Affinity = mask
    limits.BasicLimitInformation.ActiveProcessLimit = 1
    limits.JobMemoryLimit = 6 * GIB
    require(process._api.SetInformationJobObject(process._job, 9, ctypes.byref(limits),
                                                 ctypes.sizeof(limits)), 'Native resource cap failed.')
    observed = JOB._ExtendedLimits()
    require(process._api.QueryInformationJobObject(process._job, 9, ctypes.byref(observed),
            ctypes.sizeof(observed), None), 'Native cap readback failed.')
    require(observed.BasicLimitInformation.LimitFlags == limits.BasicLimitInformation.LimitFlags
            and observed.BasicLimitInformation.Affinity == mask
            and observed.BasicLimitInformation.ActiveProcessLimit == 1
            and observed.JobMemoryLimit == 6 * GIB, 'Native cap identity changed.')
    return {'job_memory_bytes': 6 * GIB, 'active_process_limit': 1, 'cpu_affinity': mask,
            'timing': 'immediately_after_existing_owned_spawn_before_any_request'}


def child_environment(work):
    env = {key: value for key, value in os.environ.items()
           if key.casefold() in {'systemroot', 'windir', 'systemdrive', 'comspec'}}
    env.update(TEMP=str(work), TMP=str(work), HOME=str(work), USERPROFILE=str(work),
               HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
               DO_NOT_TRACK='1', OMP_NUM_THREADS='2', OPENBLAS_NUM_THREADS='1',
               MKL_NUM_THREADS='1', PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1')
    env['PATH'] = str(Path(os.environ['SystemRoot']) / 'System32')
    return env


class Owned:
    """Reuse the real Job owner; bound retained pipes and whole native lifetime."""
    def __init__(self, argv, work, evidence, label, mask, deadline):
        self.process = None
        self.threads = []
        self.done = threading.Event()
        self.failures = []
        self.guard = threading.Lock()
        self.cleanup_lock = threading.Lock()
        self.operation_deadline = float('inf')
        self.rows = {}
        self.deadline = deadline
        self.stopped = False
        try:
            self.process = START(argv, cwd=work, env=child_environment(work))
            self.limits = bounded_native_job(self.process, mask)
            for name in ('stdout', 'stderr'):
                stream = getattr(self.process, name)
                output = evidence / (label + '.' + name + '.log')
                thread = threading.Thread(target=self._pump, args=(name, stream, output), daemon=True)
                thread.start()
                self.threads.append(thread)
            self.watch = threading.Thread(target=self._watch, daemon=True)
            self.watch.start()
        except BaseException as error:
            self.done.set()
            if self.process is not None:
                try:
                    self._settle()
                except BaseException as cleanup:
                    error.add_note('Native launch cleanup also failed: ' + repr(cleanup))
            for thread in self.threads:
                thread.join(timeout=5)
            raise

    def _settle(self):
        with self.cleanup_lock:
            STOP(self.process)

    def _pump(self, name, source, output):
        total, hashed = 0, sha256()
        try:
            with output.open('xb') as target:
                while True:
                    chunk = source.read(8192)
                    if not chunk:
                        break
                    allowed = max(0, MAX_LOG - total)
                    kept = chunk[:allowed]
                    target.write(kept)
                    hashed.update(kept)
                    total += len(chunk)
                    if total > MAX_LOG:
                        with self.guard:
                            if not self.failures:
                                self.failures.append('Native ' + name + ' exceeded its original-output bound.')
            self.rows[name] = {'observed_bytes': total, 'retained_bytes': min(total, MAX_LOG),
                               'retained_sha256': hashed.hexdigest()}
        except BaseException as error:
            with self.guard:
                self.failures.append('Native output retention: ' + repr(error))

    def _watch(self):
        while not self.done.wait(.1):
            if time.monotonic() >= min(self.deadline, self.operation_deadline) or self.failures:
                with self.guard:
                    if time.monotonic() >= min(self.deadline, self.operation_deadline):
                        self.failures.append('Owned native deadline exceeded.')
                try:
                    self._settle()
                except BaseException as error:
                    with self.guard:
                        self.failures.append('Owned watchdog cleanup: ' + repr(error))
                return

    def live(self):
        require(not self.failures and time.monotonic() < self.deadline
                and self.process.poll() is None, 'The exact owned native process is not live.')

    def close(self):
        first = None
        self.done.set()
        try:
            self._settle()
            require(getattr(self.process, '_carr_family_quiescent', False),
                    'The owned native family did not settle.')
            self.stopped = True
        except BaseException as error:
            first = error
        finally:
            self.done.set()
            for thread in [*self.threads, getattr(self, 'watch', None)]:
                if thread is not None:
                    thread.join(timeout=5)
                    if thread.is_alive() and first is None:
                        first = RuntimeError('An owned native observer did not settle.')
        if first is not None:
            raise first
        return {'pid': self.process.pid, 'family_quiescent': self.stopped,
                'returncode_after_cleanup': self.process.returncode, 'limits': self.limits,
                'streams': self.rows, 'observer_errors': list(self.failures)}


def listener_pids(port):
    """Read actual IPv4 LISTEN owners; do not accept another localhost service."""
    api = ctypes.WinDLL('iphlpapi', use_last_error=True)
    function = api.GetExtendedTcpTable
    function.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32),
                         ctypes.c_int, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    function.restype = ctypes.c_uint32
    size = ctypes.c_uint32()
    code = function(None, ctypes.byref(size), False, 2, 3, 0)
    require(code in (0, 122) and 4 <= size.value <= 4 * 1024**2, 'TCP ownership table bound.')
    for attempt in range(3):
        raw = ctypes.create_string_buffer(size.value)
        code = function(raw, ctypes.byref(size), False, 2, 3, 0)
        if code != 122:
            break
        require(size.value <= 4 * 1024**2, 'TCP ownership table grew beyond its bound.')
    require(code == 0, 'Cannot read actual listener ownership.')
    data = raw.raw[:size.value]
    count = struct.unpack_from('<I', data)[0]
    require(count <= 100000 and 4 + count * 24 <= len(data), 'Invalid TCP ownership table.')
    pids = set()
    for index in range(count):
        state, local, local_port, remote, remote_port, pid = struct.unpack_from('<6I', data, 4 + index * 24)
        if state == 2 and socket.ntohs(local_port & 0xffff) == port:
            address = socket.inet_ntoa(struct.pack('<I', local))
            require(address == '127.0.0.1', 'A non-loopback listener occupies the diagnostic port.')
            pids.add(pid)
    return pids


def own_listener(owner):
    owner.live()
    require(listener_pids(PORT) == {owner.process.pid}, 'The HTTP listener is not the exact owned server.')


def endpoint(owner, evidence, name, route, body=None, *, timeout=120):
    own_listener(owner)
    require(route in ('/health', '/props', '/v1/models', '/apply-template', '/tokenize', '/completion'),
            'An undeclared native endpoint was selected.')
    request = None if body is None else C.json_bytes(body)
    if request is not None:
        require(len(request) <= C.MAX_JSON, 'Native request byte bound.')
        (evidence / (name + '.request.json')).write_bytes(request)
    deadline = min(owner.deadline, time.monotonic() + timeout)
    owner.operation_deadline = deadline
    connection = http.client.HTTPConnection('127.0.0.1', PORT, timeout=max(.1, deadline - time.monotonic()))
    try:
        connection.request('GET' if body is None else 'POST', route, body=request,
                           headers={'Content-Type': 'application/json', 'Accept': 'application/json',
                                    'Connection': 'close'})
        response = connection.getresponse()
        require(response.status == 200 and response.getheader('Content-Encoding') in (None, 'identity'),
                'Native endpoint did not return one uncompressed complete success.')
        require(response.getheader('Content-Type', '').split(';', 1)[0].strip() == 'application/json',
                'Native endpoint changed JSON media type.')
        if response.getheader('Content-Length') is not None:
            require(0 < int(response.getheader('Content-Length')) <= C.MAX_JSON, 'Native JSON length bound.')
        chunks, total = [], 0
        while True:
            remaining = deadline - time.monotonic()
            require(remaining > 0, 'Native HTTP deadline exceeded.')
            if connection.sock is not None:
                connection.sock.settimeout(remaining)
            chunk = response.read1(min(65536, C.MAX_JSON + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            require(total <= C.MAX_JSON, 'Native JSON body exceeded its bound.')
            chunks.append(chunk)
        raw = b''.join(chunks)
    finally:
        connection.close()
        owner.operation_deadline = float('inf')
    (evidence / (name + '.response.json')).write_bytes(raw)
    own_listener(owner)
    return C.strict_json(raw)


def wait_ready(owner, evidence):
    until = min(owner.deadline, time.monotonic() + 240)
    while time.monotonic() < until:
        owner.live()
        pids = listener_pids(PORT)
        require(not pids or pids == {owner.process.pid}, 'Another process captured the selected port.')
        if pids:
            connection = http.client.HTTPConnection('127.0.0.1', PORT, timeout=2)
            try:
                connection.request('GET', '/health', headers={'Connection': 'close'})
                response = connection.getresponse()
                raw = response.read(16385)
                require(len(raw) <= 16384, 'Native health body exceeded its bound.')
                if response.status == 200:
                    require(C.strict_json(raw, 16384) == {'status': 'ok'}, 'Unexpected native health schema.')
                    own_listener(owner)
                    (evidence / 'ready.response.json').write_bytes(raw)
                    return
                require(response.status == 503, 'Unexpected native loading status.')
            except (ConnectionRefusedError, ConnectionResetError, socket.timeout):
                pass
            finally:
                connection.close()
        time.sleep(.2)
    raise TimeoutError('The owned native model never became ready.')


def public_url(url):
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ''
    permitted = (host in {'huggingface.co', 'github.com', 'api.github.com',
                          'raw.githubusercontent.com', 'release-assets.githubusercontent.com',
                          'cdn-lfs.huggingface.co', 'cdn-lfs.hf.co',
                          'us.aws.cdn.hf.co', 'us.gcp.cdn.hf.co',
                          'cdn-lfs-us-1.hf.co', 'cdn-lfs-eu-1.hf.co'}
                 or host.endswith('.xethub.hf.co'))
    require(parsed.scheme == 'https' and permitted and not parsed.username
            and not parsed.password and parsed.port in (None, 443)
            and not parsed.fragment, 'Public asset URL escaped its finite HTTPS origins.')


def origin(url):
    """Never retain signed query strings, paths, userinfo or authorization."""
    parsed = urllib.parse.urlsplit(url)
    return {'scheme': parsed.scheme, 'host': parsed.hostname, 'port': parsed.port}


def model_redirect_preflight(url, evidence):
    class NoFollow(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, request, response, code, message, headers, newurl):
            return None
    public_url(url)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoFollow())
    try:
        reply = opener.open(urllib.request.Request(url, method='HEAD',
            headers={'Accept-Encoding': 'identity'}), timeout=30)
    except urllib.error.HTTPError as error:
        reply = error
    with reply:
        require(sum(len(key) + len(value) for key, value in reply.headers.items()) <= 32768,
                'Model HEAD metadata exceeded its finite bound.')
        record = {'method': 'HEAD', 'status': reply.code, 'source': origin(url),
                  'response_body_read': False, 'redirect_followed': False}
        location = reply.headers.get('Location')
        if reply.code in (301, 302, 303, 307, 308):
            require(type(location) is str and 0 < len(location) <= 8192,
                    'Model HEAD did not retain a bounded redirect.')
            destination = urllib.parse.urljoin(url, location)
            record['destination'] = origin(destination)
        else:
            require(reply.code == 200, 'Model HEAD returned an unexpected status.')
            destination = url
        write_json(evidence / 'model-redirect-preflight.json', record)
        print('HYMT_MODEL_REDIRECT_PREFLIGHT ' + json.dumps(record, ensure_ascii=True), flush=True)
        public_url(destination)
        return record


class Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 6
    max_repeats = 3
    def redirect_request(self, request, response, code, message, headers, newurl):
        print('HYMT_PUBLIC_REDIRECT ' + json.dumps({'from': origin(request.full_url),
              'to': origin(newurl), 'status': code}, ensure_ascii=True), flush=True)
        public_url(newurl)
        return super().redirect_request(request, response, code, message, headers, newurl)


def acquire(url, target, *, maximum, seconds, expected_bytes=None, expected_sha256=None):
    public_url(url)
    require(not os.path.lexists(target), 'Never overwrite acquired public bytes.')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirects())
    total, hashed, deadline = 0, sha256(), time.monotonic() + seconds
    request = urllib.request.Request(url, headers={'User-Agent': 'Resonance-public-model-qualification/1',
                                                 'Accept-Encoding': 'identity'})
    with opener.open(request, timeout=min(60, seconds)) as source, target.open('xb') as output:
        public_url(source.geturl())
        require(source.status == 200 and source.headers.get('Content-Encoding') in (None, 'identity'),
                'Public source returned unexpected encoding/status.')
        length = source.headers.get('Content-Length')
        if length is not None:
            require(0 < int(length) <= maximum, 'Public download declared an excessive length.')
        while True:
            require(time.monotonic() < deadline, 'Public acquisition deadline exceeded.')
            chunk = source.read(1024**2)
            if not chunk:
                break
            total += len(chunk)
            require(total <= maximum, 'Public acquisition byte bound exceeded.')
            output.write(chunk)
            hashed.update(chunk)
    require(total > 0 and (expected_bytes is None or total == expected_bytes)
            and (expected_sha256 is None or hashed.hexdigest() == expected_sha256),
            'The acquired public file differs from its exact pin.')
    return {'bytes': total, 'sha256': hashed.hexdigest(), 'source_url': url}


def original_notices(work, evidence):
    prefix = 'https://huggingface.co/' + C.MODEL_REPOSITORY
    api = prefix.replace('huggingface.co/', 'huggingface.co/api/models/', 1) + '/revision/' + C.MODEL_REVISION + '?blobs=true'
    raw_api = evidence / 'official-model-metadata.json'
    acquire(api, raw_api, maximum=2 * 1024**2, seconds=120)
    rows = C.strict_json(raw_api.read_bytes())
    require(rows.get('sha') == C.MODEL_REVISION and rows.get('id') == C.MODEL_REPOSITORY,
            'Wrong immutable official model revision.')
    originals = {}
    for name in ('README.md', 'LICENSE.txt'):
        path = evidence / ('official-model-' + name)
        acquire(prefix + '/resolve/' + C.MODEL_REVISION + '/' + name, path,
                maximum=512 * 1024, seconds=120)
        originals[name] = path.read_bytes()
    result = C.metadata_identity(raw_api.read_bytes(), originals)
    license_path = evidence / 'official-llama-LICENSE.txt'
    acquire('https://raw.githubusercontent.com/ggml-org/llama.cpp/' + C.RUNTIME_SOURCE + '/LICENSE',
            license_path, maximum=16384, seconds=120, expected_bytes=1078,
            expected_sha256=C.RUNTIME_LICENSE_SHA256)
    require(C.blob_id(license_path.read_bytes()) == C.RUNTIME_LICENSE_GIT, 'Runtime notice Git identity changed.')
    result['llama-LICENSE'] = {'bytes': 1078, 'sha256': C.RUNTIME_LICENSE_SHA256,
                               'git_blob': C.RUNTIME_LICENSE_GIT}
    result['official_metadata_sha256'] = C.digest(raw_api.read_bytes())
    return result


def snapshot(path):
    plain(path)
    with READER(path) as stream:
        hashed, total = sha256(), 0
        while chunk := stream.read(1024**2):
            hashed.update(chunk)
            total += len(chunk)
    return {'bytes': total, 'sha256': hashed.hexdigest()}


def inventory(root):
    pending, files, aliases, entries = [root], {}, {}, 0
    while pending:
        folder = pending.pop()
        with os.scandir(folder) as listing:
            for entry in listing:
                entries += 1
                require(entries <= 2048, 'Native tree entry bound.')
                path = Path(entry.path)
                relative = path.relative_to(root).as_posix()
                key = relative.casefold()
                require(key not in aliases, 'Native tree case alias.')
                aliases[key] = relative
                info = entry.stat(follow_symlinks=False)
                require(not stat.S_ISLNK(info.st_mode)
                        and not getattr(info, 'st_file_attributes', 0) & 0x400,
                        'Native tree contains a linked/reparse entry.')
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                else:
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                            'Native tree contains a special or hardlinked file.')
                    files[relative] = snapshot(path)
    require(files, 'Empty native inventory.')
    return files


def held_file(stack, path, expected):
    stream = stack.enter_context(READER(path))
    hashed, total = sha256(), 0
    while chunk := stream.read(1024**2):
        hashed.update(chunk)
        total += len(chunk)
    require({'bytes': total, 'sha256': hashed.hexdigest()} == expected,
            'Native/model bytes changed before execution.')
    stream.seek(0)
    return stream


def extract_runtime(archive_path, native):
    native.mkdir(mode=0o700)
    with READER(archive_path) as file, zipfile.ZipFile(file) as archive:
        selected = C.archive_members(archive)
        for info in selected:
            target = native / info.filename
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with archive.open(info) as source, target.open('xb') as output:
                shutil.copyfileobj(source, output, length=1024**2)
            require(target.stat().st_size == info.file_size, 'Native extraction byte count changed.')
    files = inventory(native)
    executable = next(native / name for name in files if Path(name).name == 'llama-server.exe')
    return executable, files


def server_command(executable, model):
    return [str(executable), '--model', str(model), '--alias', C.ALIAS,
            '--host', '127.0.0.1', '--port', str(PORT), '--ctx-size', str(C.CONTEXT),
            '--predict', str(C.MAX_OUTPUT), '--parallel', '1', '--threads', '2',
            '--threads-batch', '2', '--batch-size', '128', '--ubatch-size', '128',
            '--n-gpu-layers', '0', '--fit', 'off', '--load-mode', 'mmap',
            '--no-repack', '--no-context-shift', '--no-ui', '--jinja']


def actual_pid_preflight(work, evidence, mask):
    argv = [sys.executable, '-I', '-B', '-X', 'utf8', '-c',
            'import json,os,sys; print(json.dumps(dict(pid=os.getpid(),version=list(sys.version_info[:3]),'
            'prefix=sys.prefix,base_prefix=sys.base_prefix,executable=sys.executable)))']
    owner = Owned(argv, work, evidence, 'physical-python', mask, time.monotonic() + 30)
    first = None
    try:
        require(owner.process.wait(timeout=20) == 0, 'Owned physical interpreter failed.')
    except BaseException as error:
        first = error
    finally:
        try:
            result = owner.close()
        except BaseException as error:
            if first is None:
                first = error
            else:
                first.add_note('PID cleanup also failed: ' + repr(error))
    if first is not None:
        raise first
    value = C.strict_json((evidence / 'physical-python.stdout.log').read_bytes(), 16384)
    require(value == {'pid': owner.process.pid, 'version': [3, 11, 18], 'prefix': sys.prefix,
                      'base_prefix': sys.base_prefix, 'executable': sys.executable}
            and not owner.failures, 'The actual child PID/prefix differs from its retained native owner.')
    return {'status': 'PASS', 'observed': value, 'owner': result}


def run(args):
    before = source_identity(args.source_commit)
    runtime = host()
    evidence = new_directory(args.evidence, (ROOT,))
    work = new_directory(args.work, (ROOT, evidence))
    report = {'schema': 'resonance.hy-mt3-public96-runtime/1', 'status': 'FAIL',
              'scope': 'standalone_native_model_diagnostic', 'application_integration': 'NOT_RUN',
              'installed_product': 'NOT_RUN', 'linguistic_quality': 'NOT_REVIEWED',
              'source_before': before, 'host': runtime,
              'network_boundary': 'numeric-loopback client; native process NOT_OS_SANDBOXED',
              'case_results': []}
    first, owner, native, native_rows, model = None, None, None, None, None
    held = ExitStack()
    started = time.monotonic()
    try:
        report['loaded_source_origins_before'] = load_source()
        cases = C.frozen_cases((ROOT / RELATIVE_CORPUS).read_bytes())
        report['corpus'] = {'sha256': C.CORPUS_SHA256, 'bytes': C.CORPUS_BYTES, 'cases': 96,
                            'input_peer_review_git_blob': '73505fab86a9d5c2fc7dae8ba54a4b199338b3e2'}
        mask = affinity()
        report['cpu_affinity'] = mask
        report['physical_owned_pid_preflight'] = actual_pid_preflight(work, evidence, mask)
        if args.preflight_only:
            report['status'] = 'PASS'
            report['model_acquisition'] = report['inference'] = 'NOT_RUN'
        else:
            require(args.allow_public_model and args.allow_loopback,
                    'Explicit public-model and numeric-loopback diagnostic admission required.')
            report['capacity_before_assets'] = capacity(work, before_assets=True)
            report['original_notices'] = original_notices(work, evidence)
            print('HYMT_ORIGINAL_NOTICES ' + json.dumps(report['original_notices'], ensure_ascii=True), flush=True)
            model_url = ('https://huggingface.co/' + C.MODEL_REPOSITORY + '/resolve/'
                         + C.MODEL_REVISION + '/' + C.MODEL_NAME)
            report['model_redirect_preflight'] = model_redirect_preflight(model_url, evidence)
            archive = work / C.RUNTIME_NAME
            model = work / C.MODEL_NAME
            report['runtime_archive'] = acquire(
                'https://github.com/ggml-org/llama.cpp/releases/download/b12774/' + C.RUNTIME_NAME,
                archive, maximum=C.RUNTIME_BYTES, seconds=240,
                expected_bytes=C.RUNTIME_BYTES, expected_sha256=C.RUNTIME_SHA256)
            report['model'] = acquire(model_url, model, maximum=C.MODEL_BYTES,
                seconds=900, expected_bytes=C.MODEL_BYTES, expected_sha256=C.MODEL_SHA256)
            native = work / 'native'
            executable, native_rows = extract_runtime(archive, native)
            report['native_inventory_before'] = native_rows
            held_file(held, archive, {'bytes': C.RUNTIME_BYTES, 'sha256': C.RUNTIME_SHA256})
            held_file(held, model, {'bytes': C.MODEL_BYTES, 'sha256': C.MODEL_SHA256})
            for relative, row in native_rows.items():
                held_file(held, native / relative, row)
            report['capacity_before_native'] = capacity(work, before_assets=False)
            require(listener_pids(PORT) == set(), 'The diagnostic loopback port is already occupied.')
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reserved:
                reserved.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                reserved.bind(('127.0.0.1', PORT))
            argv = server_command(executable, model)
            report['server_argv'] = argv
            owner = Owned(argv, executable.parent, evidence, 'llama-server', mask,
                          time.monotonic() + TOTAL_SECONDS)
            report['owned_server_pid'] = owner.process.pid
            wait_ready(owner, evidence)
            props = endpoint(owner, evidence, 'properties', '/props')
            require(type(props) is dict and props.get('total_slots') == 1
                    and props.get('model_alias') == C.ALIAS and props.get('is_sleeping') is False
                    and props.get('default_generation_settings', {}).get('n_ctx') == C.CONTEXT
                    and Path(props.get('model_path', '')).resolve() == model.resolve()
                    and type(props.get('chat_template')) is str and props['chat_template'],
                    'The actual native model/context/template binding differs from the command.')
            report['actual_properties'] = props
            report['actual_models'] = endpoint(owner, evidence, 'models', '/v1/models')
            report['settings'] = C.SETTINGS
            with (evidence / 'public96-pairs.jsonl').open('xb') as pair_stream:
                for index, case in enumerate(cases, 1):
                    owner.live()
                    name = '%03d-%s-%s' % (index, case['id'], case['direction'])
                    entry = dict(case, sequence=index, status='FAIL')
                    case_started = time.monotonic()
                    query = C.template_request(case['source'], case['direction'])
                    applied = endpoint(owner, evidence, name + '-template', '/apply-template', query)
                    prompt = C.rendered_prompt(applied, case['source'], case['direction'])
                    tokens = C.token_ids(endpoint(owner, evidence, name + '-tokens', '/tokenize',
                        {'content': prompt, 'add_special': True, 'parse_special': True, 'with_pieces': False}))
                    result = endpoint(owner, evidence, name + '-completion', '/completion',
                                      C.completion_request(tokens), timeout=180)
                    entry['derivative'] = result.get('content') if type(result) is dict else None
                    if type(entry['derivative']) is str:
                        entry['derivative_sha256'] = C.digest(entry['derivative'].encode('utf-8'))
                    entry['rendered_prompt_sha256'] = C.digest(prompt.encode('utf-8'))
                    entry['prompt_tokens'] = len(tokens)
                    try:
                        C.complete_response(result, tokens)
                        entry['status'] = 'COMPLETE_EOS'
                    except ValueError as error:
                        entry['native_contract_error'] = str(error)
                    entry['elapsed_seconds'] = time.monotonic() - case_started
                    raw = (json.dumps(entry, ensure_ascii=True, separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
                    pair_stream.write(raw)
                    pair_stream.flush()
                    report['case_results'].append(entry)
                    print('HYMT_PUBLIC_PAIR ' + raw.decode('utf-8').rstrip('\n'), flush=True)
            require(len(report['case_results']) == 96
                    and all(row['status'] == 'COMPLETE_EOS' for row in report['case_results']),
                    'All unchanged96 native completions must satisfy the strict runtime contract.')
            report['inference'] = 'PASS'
            report['status'] = 'PASS'
    except BaseException as error:
        first = error
    finally:
        if owner is not None:
            try:
                report['owned_server_cleanup'] = owner.close()
                require(not owner.failures, 'An owned native observer reported failure.')
                require(not listener_pids(PORT), 'The owned listener remains after native settlement.')
            except BaseException as error:
                if first is None:
                    first = error
                else:
                    first.add_note('Native cleanup/readback also failed: ' + repr(error))
        try:
            if native_rows is not None:
                report['native_inventory_after'] = inventory(native)
                require(report['native_inventory_after'] == native_rows, 'Native files changed during inference.')
            if model is not None and model.is_file():
                report['model_after'] = snapshot(model)
                require(report['model_after'] == {'bytes': C.MODEL_BYTES, 'sha256': C.MODEL_SHA256},
                        'Model bytes changed during native execution.')
            report['source_after'] = source_identity(args.source_commit)
            require(report['source_after'] == before, 'Diagnostic/core source changed during execution.')
            report['loaded_source_origins_after'] = loaded_origins()
        except BaseException as error:
            if first is None:
                first = error
            else:
                first.add_note('Final identity readback also failed: ' + repr(error))
        try:
            held.close()
        except BaseException as error:
            if first is None:
                first = error
            else:
                first.add_note('Retained byte-reader release also failed: ' + repr(error))
        report['elapsed_seconds'] = time.monotonic() - started
        if first is not None:
            report['status'] = 'FAIL'
            report['error'] = {'type': type(first).__name__, 'message': str(first),
                               'notes': list(getattr(first, '__notes__', ()))}
            (evidence / 'original-traceback.txt').write_text(
                ''.join(traceback.format_exception(first)), encoding='utf-8', newline='\n')
        if C is not None and (evidence / 'public96-pairs.jsonl').is_file():
            pair_bytes = (evidence / 'public96-pairs.jsonl').read_bytes()
            report['original_pair_stream'] = {'bytes': len(pair_bytes), 'sha256': C.digest(pair_bytes)}
        receipt = write_json(evidence / 'qualification.json', report)
        compact = {
            'status': report['status'], 'scope': report['scope'],
            'source': {name: before[name] for name in ('commit', 'tree', 'source_tree', 'bootstrap_tree')},
            'source_after_equal': report.get('source_after') == before,
            'host': runtime, 'original_notices': report.get('original_notices'),
            'corpus': report.get('corpus'), 'model_before': report.get('model'),
            'model_after': report.get('model_after'), 'runtime_archive': report.get('runtime_archive'),
            'native_inventory_before_sha256': None if native_rows is None else C.digest(C.json_bytes(native_rows)),
            'native_inventory_after_equal': None if native_rows is None else report.get('native_inventory_after') == native_rows,
            'owned_server_cleanup': report.get('owned_server_cleanup'),
            'actual_cases': len(report['case_results']),
            'complete_eos_cases': sum(row['status'] == 'COMPLETE_EOS' for row in report['case_results']),
            'original_pair_stream': report.get('original_pair_stream'), 'receipt': receipt,
            'linguistic_quality': 'NOT_REVIEWED', 'application_integration': 'NOT_RUN',
            'installed_product': 'NOT_RUN', 'error': report.get('error'),
        }
        print('HYMT_NATIVE_RESULT ' + json.dumps(compact, ensure_ascii=True, allow_nan=False), flush=True)
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    print(json.dumps({'status': report['status'], 'scope': report['scope'],
                      'actual_cases': len(report['case_results']), 'linguistic_quality': 'NOT_REVIEWED',
                      'application_integration': 'NOT_RUN', 'installed_product': 'NOT_RUN'}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--preflight-only', action='store_true')
    parser.add_argument('--allow-public-model', action='store_true')
    parser.add_argument('--allow-loopback', action='store_true')
    run(parser.parse_args())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
