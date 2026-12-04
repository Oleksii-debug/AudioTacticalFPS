"""Exact TranslateGemma Q6 acquisition and held native-runtime admission.

Public model acquisition and the private binary donor are separate authorities.
The earlier Gemma semantic verdict is not inherited. No model or native program
is executed by this module; the owned diagnostic caller supplies that lifetime.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
import ctypes
import hashlib
import http.client
import importlib.util
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import stat
import struct
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener
import zipfile

APPLICATION = '48f08eea2b57d42e83d45493fda24c9df9db3898'
APPLICATION_TREE = '9cc9e4fdd5bf4fc45bc0c988042891531b76edeb'
REPOSITORY = 'Oleksii-debug/AudioTacticalFPS'
ENGINE = 'translategemma-llama-cpu'
PROTOCOL = 'translategemma-12b-translation/1'
REVISION = 'translategemma-12b-q6_k-41d7c8a-translation-v1'
MODEL = {
    'repository': 'mradermacher/translategemma-12b-it-GGUF',
    'revision': '41d7c8aa650b26791225ad9d0597e674e680da96',
    'file': 'translategemma-12b-it.Q6_K.gguf',
    'bytes': 9660827392,
    'sha256': 'c30995b3c145e6ef3b3a6fda63749186d83d9c8f16725ff1403c904b5e0ead8c',
}
NATIVE = {
    'repository': 'ggml-org/llama.cpp',
    'commit': '171527522610996f5f0acf12334e185156ca8f44',
    'tag': 'b12774', 'archive': 'llama-b12774-bin-win-cpu-x64.zip',
    'archive_bytes': 25288075,
    'archive_sha256': '44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836',
    'executable': 'native/llama-server.exe',
}
MODEL_URL = ('https://huggingface.co/mradermacher/translategemma-12b-it-GGUF/resolve/'
             '41d7c8aa650b26791225ad9d0597e674e680da96/translategemma-12b-it.Q6_K.gguf')
NATIVE_URL = ('https://github.com/ggml-org/llama.cpp/releases/download/b12774/'
              'llama-b12774-bin-win-cpu-x64.zip')
MODEL_ROW = dict(file=MODEL['file'], bytes=MODEL['bytes'], sha256=MODEL['sha256'], url=MODEL_URL)
# Kept for the byte-exact original transfer function. This caller never fetches it:
# the complete measured native/CRT file set is admitted from the exact small kit.
NATIVE_ROW = dict(file=NATIVE['archive'], bytes=NATIVE['archive_bytes'],
                 sha256=NATIVE['archive_sha256'], url=NATIVE_URL)
ALLOWED_HOSTS = frozenset({
    'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com',
    'huggingface.co', 'us.aws.cdn.hf.co', 'cas-bridge.xethub.hf.co',
})
HEADER_LIMIT = 64 * 1024**2
SMALL_LIMIT = 16 * 1024**2
RESERVE = 512 * 1024**2
DOWNLOAD_SECONDS = 3600
MAX_WAIT_SECONDS = 3605
MAX_NATIVE_EXPANDED = 256 * 1024**2
METADATA_BYTES = 6530566
METADATA_SHA256 = 'fb9e4f2e8676c1368fef5dce2750203bd5b6d91878bd7119f9ca5ffd5678defd'
TEMPLATE_SHA256 = '5e85514635b80a62b64c9982810bfdfbdd482be9a59ed12c25ded2bf3aabddaf'
# Conservative all-48-layer full-context F16 KV allowance. Sliding attention
# can reduce actual use, but does not reduce this admission reservation.
KV_BYTES = 48 * 8 * 256 * 4096 * 2 * 2
SCRATCH_BYTES = 2 * 1024**3
DISK_EXTRA = 2 * 1024**3
INVENTORY = 'carr-library/scripts/qualification/translategemma12/native-input-inventory.json'
INVENTORY_BLOB = '4f76d61d8e98723364ab6c63c7bb2aa3b5890d67'
TOOLS = {
    'reader': ('carr-library/scripts/read_setup_asset_bytes.py',
               '267df4222b79fc6e9e975a62bb308dc1348e3445'),
    'publisher': ('carr-library/scripts/publish_owner_draft.py',
                  '7abbd74f15771e593894add35c5b6873ea5d23b0'),
    'observer': ('carr-library/scripts/observe_owner_publisher.py',
                 '2b42f92e6ce47808215ae489dc9aacddb8a35f2e'),
    'waiting': ('carr-library/scripts/wait_owner_publisher.py',
                'f1bb4ff8b29dcf924e2ffb1d7127102037ca64cf'),
}
DONOR_RELEASE = {
    'id': 469341608, 'tag': 'resonance-owner-47351833378-1-1f0a06da',
    'container_commit': '576c60ad86bae377cf5645908ad18e2c86aa72b8', 'asset_count': 3,
}
DONOR_ASSET = {
    'id': 832725451, 'name': 'Resonance-Gemma4-Translation-Kit.zip',
    'bytes': 27149752,
    'sha256': 'af0aa1df30415c235afd245296b5e4e22787de719efc86157f59edd99a88b998',
}
RUNTIME_ARCHIVE = {
    'path': 'tools/gemma4-setup/gemma4-runtime.zip', 'bytes': 26929656,
    'sha256': '2e8c9bf431f1f80f9386e2af2f3ccb9c56bdb008355b051cee49ccbda3db6a6c',
}

def require(value, message):
    if not value:
        raise ValueError(message)

def cancelled_check(cancelled):
    if cancelled():
        raise InterruptedError('Gemma4 operation cancelled.')

def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON field.')
        result[key] = value
    return result

def decode(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Non-finite JSON value.')))

def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')

def plain(path, *, directory=False):
    path = Path(path)
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not
        (getattr(info, 'st_file_attributes', 0) & 0x400), 'Linked input path is refused.')
    require(stat.S_ISDIR(info.st_mode) if directory else
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'Input is not an ordinary owned path.')
    return info

def parent_chain(path):
    path = Path(path)
    require(path.is_absolute() and '..' not in path.parts, 'An absolute plain path is required.')
    for parent in reversed((path,) + tuple(path.parents)):
        plain(parent, directory=True)
    return path.resolve(strict=True)

def ordinary(path):
    path = Path(path)
    parent_chain(path.parent)
    return plain(path)

def read(path, maximum=SMALL_LIMIT):
    before = ordinary(path)
    require(0 < before.st_size <= maximum, 'Data file exceeds its size bound.')
    with Path(path).open('rb') as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino, opened.st_size) ==
                (before.st_dev, before.st_ino, before.st_size), 'Data file changed at open.')
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    final = ordinary(path)
    require(len(raw) == before.st_size and
        (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) ==
        (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
        (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns),
        'Data file changed while reading.')
    return raw

def file_row(path, *, maximum=MODEL['bytes'], cancelled=lambda: False):
    before = ordinary(path)
    require(0 <= before.st_size <= maximum, 'Data file exceeds its hash bound.')
    digest = hashlib.sha256()
    count = 0
    with Path(path).open('rb') as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino, opened.st_size) ==
                (before.st_dev, before.st_ino, before.st_size), 'Data file changed at open.')
        while True:
            cancelled_check(cancelled)
            block = stream.read(1024**2)
            if not block:
                break
            count += len(block)
            require(count <= maximum, 'Data file grew past its bound.')
            digest.update(block)
        after = os.fstat(stream.fileno())
    final = ordinary(path)
    require(count == before.st_size and
        (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) ==
        (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
        (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns),
        'Data file changed while hashing.')
    return {'bytes': count, 'sha256': digest.hexdigest()}

def authority(url):
    require(type(url) is str and len(url) <= 16384 and
            all(ord(char) >= 33 and ord(char) != 127 for char in url),
            'Download URL has an invalid shape.')
    try:
        value = urlsplit(url)
        port = value.port
    except ValueError:
        raise ValueError('Download URL has an invalid authority.') from None
    require(value.scheme == 'https' and value.hostname in ALLOWED_HOSTS
            and port in (None, 443) and value.username is None and value.password is None
            and not value.fragment and value.path.startswith('/'),
            'Download URL is outside the pinned HTTPS authorities.')
    return url

class Redirects(HTTPRedirectHandler):
    max_redirections = 4
    max_repeats = 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        authority(request.full_url)
        authority(newurl)
        require(request.get_method() == 'GET', 'Only data GET redirects are admitted.')
        return super().redirect_request(request, fp, code, message, headers, newurl)

def opener():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return build_opener(ProxyHandler({}), Redirects(), HTTPSHandler(context=context))

def _response_header(response, name):
    values = response.headers.get_all(name, [])
    require(len(values) <= 1, 'Download has a repeated framing header.')
    return values[0] if values else None

def transfer(row, destination, *, prefix=False, cancelled=lambda: False,
             seconds=DOWNLOAD_SECONDS, transport=None):
    """NEW file only; fixed complete identity or fixed-size, correctly framed prefix.

    Exception text from HTTPS is deliberately not retained: signed redirect URLs
    are never a public diagnostic. Callers can record the fixed filename/stage.
    """
    require(row == MODEL_ROW or row == NATIVE_ROW, 'Unreviewed download identity.')
    require(type(prefix) is bool and (not prefix or row == MODEL_ROW),
            'Only the pinned model has a header-prefix operation.')
    require(type(seconds) in (int, float) and 0 < seconds <= DOWNLOAD_SECONDS,
            'Invalid download deadline.')
    destination = Path(destination)
    parent_chain(destination.parent)
    require(not destination.exists() and not destination.is_symlink(),
            'Download destination already exists.')
    expected = HEADER_LIMIT if prefix else row['bytes']
    require(shutil.disk_usage(destination.parent).free >= expected + RESERVE,
            'Insufficient disk space for the pinned download.')
    headers = {'Accept-Encoding': 'identity', 'User-Agent': 'Resonance-Gemma4-Setup/1'}
    if prefix:
        headers['Range'] = 'bytes=0-' + str(HEADER_LIMIT - 1)
    request = Request(authority(row['url']), headers=headers, method='GET')
    digest, count = hashlib.sha256(), 0
    deadline = time.monotonic() + seconds
    created = None
    def remove_created():
        if created is None:
            return
        try:
            final = ordinary(destination)
            if (final.st_dev, final.st_ino) == created:
                destination.unlink()
        except (OSError, ValueError):
            pass
    try:
        cancelled_check(cancelled)
        with (transport or opener()).open(request, timeout=min(30, seconds)) as response:
            authority(response.geturl())
            require(response.status == (206 if prefix else 200),
                    'Pinned download returned an unexpected HTTP status.')
            encoding = _response_header(response, 'Content-Encoding')
            require(encoding in (None, 'identity'), 'Encoded download bodies are refused.')
            length = _response_header(response, 'Content-Length')
            if length is not None:
                require(re.fullmatch(r'[0-9]+', length) is not None and int(length) == expected,
                        'Download length differs from its exact bound.')
            content_range = _response_header(response, 'Content-Range')
            require(content_range == ('bytes 0-' + str(HEADER_LIMIT - 1) + '/' +
                    str(MODEL['bytes'])) if prefix else content_range is None,
                    'Download range differs from its exact bound.')
            with destination.open('xb') as output:
                opened = os.fstat(output.fileno())
                created = (opened.st_dev, opened.st_ino)
                while True:
                    cancelled_check(cancelled)
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Pinned download exceeded its time bound.')
                    require(shutil.disk_usage(destination.parent).free >= RESERVE,
                            'Pinned download reached its disk reserve.')
                    reader = getattr(response, 'read1', response.read)
                    block = reader(min(1024**2, expected - count + 1))
                    if not block:
                        break
                    count += len(block)
                    require(count <= expected, 'Download body exceeds its exact byte bound.')
                    output.write(block)
                    digest.update(block)
                output.flush()
                os.fsync(output.fileno())
        cancelled_check(cancelled)
        require(count == expected, 'Download body is incomplete.')
        if not prefix:
            require(digest.hexdigest() == row['sha256'], 'Download body has the wrong SHA256.')
        actual = file_row(destination, maximum=expected, cancelled=cancelled)
        require(actual == {'bytes': count, 'sha256': digest.hexdigest()},
                'Downloaded file changed after transfer.')
        return dict(actual, scope='bounded_header_prefix' if prefix else 'complete_pinned_asset',
                    complete_model_verified=not prefix and row == MODEL_ROW)
    except InterruptedError:
        remove_created()
        raise
    except (OSError, ValueError, http.client.HTTPException, URLError) as error:
        remove_created()
        raise RuntimeError('Pinned input transfer failed: ' + type(error).__name__) from None
    except BaseException:
        remove_created()
        raise

def memory():
    require(sys.platform == 'win32' and struct.calcsize('P') == 8,
            'Gemma4 owner requires Windows x64.')

    class Status(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong),
                    ('total_phys', ctypes.c_ulonglong), ('avail_phys', ctypes.c_ulonglong),
                    ('total_page', ctypes.c_ulonglong), ('avail_page', ctypes.c_ulonglong),
                    ('total_virtual', ctypes.c_ulonglong), ('avail_virtual', ctypes.c_ulonglong),
                    ('avail_extended', ctypes.c_ulonglong)]
    status = Status()
    status.length = ctypes.sizeof(status)
    call = ctypes.WinDLL('kernel32', use_last_error=True).GlobalMemoryStatusEx
    call.argtypes = [ctypes.POINTER(Status)]
    call.restype = ctypes.c_int
    require(bool(call(ctypes.byref(status))), 'Windows physical-memory measurement failed.')
    return {'total_memory_bytes': int(status.total_phys), 'free_memory_bytes': int(status.avail_phys)}

def finite(value):
    require(type(value) in (int, float) and math.isfinite(value) and value >= 0,
            "setup_wait_deadline_number")
    return float(value)

class ServerWaitDeadline:
    """The two numeric operations used by the unchanged streaming downloader."""
    def __init__(self, original_deadline, report):
        self.original_deadline = finite(original_deadline)
        require(type(report) is dict, "setup_wait_deadline_report")
        self.report = report
        self.initial_wait = self._total()
        self.last_wait = self.initial_wait

    def _total(self):
        total = finite(self.report.get("cumulative_wait_seconds"))
        require(total <= MAX_WAIT_SECONDS, "setup_wait_deadline_bound")
        return total

    def _value(self):
        total = self._total()
        require(total >= self.last_wait, "setup_wait_deadline_regression")
        self.last_wait = total
        return self.original_deadline + total - self.initial_wait

    def __gt__(self, current):
        return self._value() > finite(current)

    def __sub__(self, current):
        return self._value() - finite(current)

def git_blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def source_bytes(root, relative, expected):
    root = parent_chain(Path(root).absolute())
    require(type(relative) is str and PurePosixPath(relative).as_posix() == relative
            and '..' not in PurePosixPath(relative).parts
            and not PurePosixPath(relative).is_absolute(), 'Invalid pinned source path.')
    raw = read(root / relative, 128 * 1024)
    require(git_blob(raw) == expected, 'Pinned diagnostic source changed.')
    return raw


def loaded(root, relative, expected, name):
    raw = source_bytes(root, relative, expected)
    require(name not in sys.modules, 'Diagnostic source namespace already exists.')
    path = Path(root) / relative
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, 'Diagnostic source loader missing.')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        exec(compile(raw, str(path), 'exec'), module.__dict__)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def inventory(root):
    value = decode(source_bytes(root, INVENTORY, INVENTORY_BLOB))
    require(value.get('schema') == 'resonance-translategemma-native-source-inventory/1'
            and value.get('release') == DONOR_RELEASE and value.get('asset') == DONOR_ASSET
            and value.get('runtime_archive') == RUNTIME_ARCHIVE
            and value.get('native') == NATIVE, 'Exact donor inventory identity changed.')
    require(type(value.get('outer_files')) is dict and len(value['outer_files']) == 13
            and type(value.get('runtime_files')) is dict and len(value['runtime_files']) == 82
            and value.get('runtime_file_count') == 82
            and value.get('runtime_expanded_bytes') == 71707657,
            'Complete donor inventory counts changed.')
    return value


def save_new(path, value):
    path = Path(path)
    parent_chain(path.parent)
    raw = encoded(value)
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def capacity(directory, *, model_missing):
    require(type(model_missing) is bool, 'Capacity mode must be a plain boolean.')
    root = parent_chain(Path(directory).absolute())
    observed = memory()
    observed['free_disk_bytes'] = shutil.disk_usage(root).free
    observed['required_free_memory_bytes'] = MODEL['bytes'] + KV_BYTES + SCRATCH_BYTES
    observed['required_free_disk_bytes'] = ((MODEL['bytes'] if model_missing else 0)
        + 2 * 71707657 + DONOR_ASSET['bytes'] + DISK_EXTRA)
    require(type(observed['free_memory_bytes']) is int and
            observed['free_memory_bytes'] >= observed['required_free_memory_bytes'],
            'Insufficient measured free RAM for the fixed Q6 diagnostic.')
    require(type(observed['free_disk_bytes']) is int and
            observed['free_disk_bytes'] >= observed['required_free_disk_bytes'],
            'Insufficient measured disk space for the fixed Q6 diagnostic.')
    observed.update(schema='resonance-translategemma-capacity/1', status='PASS',
        model_missing=model_missing, context_tokens=4096, kv_cache_bytes=KV_BYTES,
        scratch_reserve_bytes=SCRATCH_BYTES, peak_memory='NOT_MEASURED')
    return observed


def exact_model(path, *, full=True):
    path = Path(path)
    before = ordinary(path)
    require(before.st_size == MODEL['bytes'], 'Fixed Q6 model size changed.')
    if full:
        require(file_row(path, maximum=MODEL['bytes']) ==
                {key: MODEL[key] for key in ('bytes', 'sha256')},
                'Complete fixed Q6 model SHA256 changed.')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns) ==
                (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns),
                'Model changed before metadata read.')
        raw = stream.read(METADATA_BYTES)
        after = os.fstat(stream.fileno())
    final = ordinary(path)
    require(len(raw) == METADATA_BYTES and raw[:8] == b'GGUF\x03\0\0\0'
            and hashlib.sha256(raw).hexdigest() == METADATA_SHA256
            and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) ==
                (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns),
            'Complete observed Q6 metadata changed.')
    return {'model': dict(MODEL), 'complete_file_verified': full,
            'metadata_bytes': METADATA_BYTES, 'metadata_sha256': METADATA_SHA256,
            'template_sha256': TEMPLATE_SHA256, 'model_execution': 'NOT_RUN'}


def member_path(name):
    require(type(name) is str and 0 < len(name) <= 240
            and '\0' not in name and '\\' not in name and ':' not in name,
            'ZIP member path is invalid.')
    path = PurePosixPath(name)
    require(not path.is_absolute() and path.as_posix() == name
            and all(part not in ('', '.', '..') and part == part.rstrip(' .')
                    and not re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', part)
                    for part in path.parts), 'ZIP member alias is refused.')
    return path


def audit_archive(stream, expected):
    require(type(expected) is dict and 0 < len(expected) <= 512,
            'Complete ZIP inventory is required.')
    names = set()
    for name, row in expected.items():
        member_path(name)
        require(name.casefold() not in names and type(row) is dict
                and set(row) == {'bytes', 'sha256'}
                and type(row['bytes']) is int and 0 <= row['bytes'] <= MAX_NATIVE_EXPANDED
                and type(row['sha256']) is str
                and re.fullmatch('[0-9a-f]{64}', row['sha256']) is not None,
                'Invalid exact ZIP inventory.')
        names.add(name.casefold())
    require(sum(row['bytes'] for row in expected.values()) <= MAX_NATIVE_EXPANDED,
            'Expanded archive exceeds its fixed allowance.')
    stream.seek(0)
    values, result = {}, {}
    with zipfile.ZipFile(stream) as archive:
        entries = archive.infolist()
        require(len(entries) == len(expected), 'ZIP member count changed.')
        seen = set()
        for item in entries:
            name = item.filename
            member_path(name)
            require(item.orig_filename == name and name.casefold() not in seen
                    and name in expected and not item.is_dir()
                    and not item.flag_bits & 1 and item.compress_type in
                        (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG),
                    'ZIP member is not an exact ordinary file.')
            seen.add(name.casefold())
            require(item.file_size == expected[name]['bytes'], 'ZIP expanded size changed.')
            with archive.open(item) as source:
                raw = source.read(expected[name]['bytes'] + 1)
                require(source.read(1) == b'', 'ZIP member grew after its exact bound.')
            row = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
            require(row == expected[name], 'ZIP member SHA256 changed.')
            values[name], result[name] = raw, row
    require(set(result) == set(expected), 'Complete ZIP member set changed.')
    return values, result


def tree_rows(directory):
    directory = parent_chain(Path(directory).absolute())
    rows = {}
    for folder, directories, files in os.walk(directory, followlinks=False):
        plain(folder, directory=True)
        for name in directories:
            plain(Path(folder) / name, directory=True)
        for name in files:
            path = Path(folder) / name
            relative = path.relative_to(directory).as_posix()
            member_path(relative)
            rows[relative] = file_row(path, maximum=MAX_NATIVE_EXPANDED)
    require(len(rows) <= 512 and len({name.casefold() for name in rows}) == len(rows),
            'Extracted runtime has aliases or extra files.')
    return rows


def extract_runtime(kit, output, admitted):
    kit, output = Path(kit), Path(output).absolute()
    require(file_row(kit, maximum=DONOR_ASSET['bytes']) ==
            {key: DONOR_ASSET[key] for key in ('bytes', 'sha256')},
            'Exact donor kit changed before inspection.')
    require(not os.path.lexists(output), 'Runtime output must be new.')
    parent_chain(output.parent)
    with kit.open('rb') as stream:
        outer, outer_rows = audit_archive(stream, admitted['outer_files'])
    archive = outer[RUNTIME_ARCHIVE['path']]
    require(len(archive) == RUNTIME_ARCHIVE['bytes']
            and hashlib.sha256(archive).hexdigest() == RUNTIME_ARCHIVE['sha256'],
            'Exact nested runtime archive changed.')
    values, rows = audit_archive(io.BytesIO(archive), admitted['runtime_files'])
    # All metadata and every CRC/hash are admitted before any extraction.
    output.mkdir()
    for name in sorted(values):
        path = output.joinpath(*member_path(name).parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        parent_chain(path.parent)
        with path.open('xb') as stream:
            stream.write(values[name])
            stream.flush()
            os.fsync(stream.fileno())
    require(tree_rows(output) == rows, 'Extracted runtime changed.')
    require(file_row(kit, maximum=DONOR_ASSET['bytes']) ==
            {key: DONOR_ASSET[key] for key in ('bytes', 'sha256')},
            'Donor kit changed during inspection.')
    return {'schema': 'resonance-translategemma-native-materialization/1', 'status': 'PASS',
            'kit': dict(DONOR_ASSET), 'original_outer_files': outer_rows,
            'runtime_archive': dict(RUNTIME_ARCHIVE), 'runtime_files': rows,
            'runtime_files_count': len(rows), 'native_execution': 'NOT_RUN',
            'scope': 'Binary and CRT reuse only; old Gemma Python files are inert historical data.'}


def private_donor(root, output, observation):
    admitted = {'release': dict(DONOR_RELEASE), 'files': {'native_kit': dict(DONOR_ASSET)}}
    source_before = {name: hashlib.sha256(source_bytes(root, relative, expected)).hexdigest()
                     for name, (relative, expected) in TOOLS.items()}
    modules = {name: loaded(root, relative, expected, '_tg_private_' + name)
               for name, (relative, expected) in TOOLS.items()}
    reader, publisher, observer, waiting = (modules[name] for name in
                                           ('reader', 'publisher', 'observer', 'waiting'))
    require(waiting.MAX_CUMULATIVE_WAIT_SECONDS == MAX_WAIT_SECONDS, 'Wait scope changed.')
    token = os.environ.pop('GH_TOKEN', None) or os.environ.pop('GITHUB_TOKEN', None)
    os.environ.pop('GH_TOKEN', None)
    os.environ.pop('GITHUB_TOKEN', None)
    require(type(token) is str and len(token) >= 20, 'Private donor token is absent.')
    output, observation = Path(output), Path(observation)
    parent_chain(output)
    parent_chain(observation.parent)
    report = {'schema': 'resonance-translategemma-native-donor-observation/1',
        'status': 'RUNNING', 'release': dict(DONOR_RELEASE), 'asset': dict(DONOR_ASSET),
        'records': [], 'waits': [], 'response_bodies_retained': False,
        'active_transfer_seconds': 900, 'source_before': source_before,
        'purpose': 'Independent native and CRT bytes only; no translation quality admission.'}
    original_class = publisher.GitHub
    primary = restoration = None
    with observation.open('x', encoding='ascii', newline='\n') as stream:
        def changed():
            stream.seek(0)
            json.dump(report, stream, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False)
            stream.write('\n')
            stream.truncate()
            stream.flush()
            os.fsync(stream.fileno())
        changed()
        try:
            with waiting.rate_waiting_publisher(publisher, observer, report, changed):
                api = publisher.GitHub(REPOSITORY, token)
                reader.guard(api, publisher, admitted)
                deadline = ServerWaitDeadline(time.monotonic() + 900, report)
                row = reader.download(api, publisher, admitted['files']['native_kit'], output, deadline)
                reader.guard(api, publisher, admitted)
            report['status'] = 'PASS_EXACT_BINARY_DONOR'
            report['materialized'] = {key: row[key] for key in ('id', 'name', 'bytes', 'sha256')}
        except BaseException as error:
            primary = error
            report.update(status='FAIL', error_type=type(error).__name__)
        finally:
            report['publisher_class_restored'] = publisher.GitHub is original_class
            try:
                report['source_after'] = {
                    name: hashlib.sha256(source_bytes(root, relative, expected)).hexdigest()
                    for name, (relative, expected) in TOOLS.items()}
                require(report['source_after'] == source_before and report['publisher_class_restored'],
                        'Private donor helper source or publisher class changed.')
            except BaseException as error:
                restoration = error
                report.update(status='FAIL', restoration_error_type=type(error).__name__)
            changed()
    if primary is not None:
        raise primary
    if restoration is not None:
        raise restoration
    return output / DONOR_ASSET['name']


def acquire(root, output, evidence):
    root = parent_chain(Path(root).absolute())
    output, evidence = Path(output).absolute(), parent_chain(Path(evidence).absolute())
    parent_chain(output.parent)
    require(not os.path.lexists(output) and not output.is_relative_to(root)
            and not root.is_relative_to(output)
            and not evidence.is_relative_to(output), 'New separated input directory required.')
    admitted = inventory(root)
    report = {'schema': 'resonance-translategemma-input-acquisition/1', 'status': 'FAIL',
        'application_commit': APPLICATION, 'application_tree': APPLICATION_TREE,
        'engine': ENGINE, 'protocol': PROTOCOL, 'model': dict(MODEL),
        'native': dict(NATIVE), 'stage': 'capacity', 'model_execution': 'NOT_RUN'}
    try:
        report['capacity_before'] = capacity(output.parent, model_missing=True)
        output.mkdir()
        report['stage'] = 'private_binary_donor'
        kit = private_donor(root, output, evidence / 'private-native-donor-observation.json')
        report['stage'] = 'complete_binary_inventory'
        report['native_materialization'] = extract_runtime(kit, output / 'runtime', admitted)
        report['stage'] = 'complete_public_Q6_download'
        model = output / MODEL['file']
        report['model_transfer'] = transfer(MODEL_ROW, model, seconds=DOWNLOAD_SECONDS)
        report['stage'] = 'complete_model_and_metadata_admission'
        report['model_admission'] = exact_model(model)
        report['capacity_after'] = capacity(output, model_missing=False)
        manifest = {'schema': 'resonance-translategemma-runtime-manifest/1',
            'application_commit': APPLICATION, 'application_tree': APPLICATION_TREE,
            'engine': ENGINE, 'protocol': PROTOCOL, 'revision': REVISION,
            'model': dict(MODEL), 'native': dict(NATIVE),
            'model_relative_path': MODEL['file'], 'runtime_relative_path': 'runtime',
            'metadata_bytes': METADATA_BYTES, 'metadata_sha256': METADATA_SHA256,
            'template_sha256': TEMPLATE_SHA256,
            'runtime_files': admitted['runtime_files'],
            'binary_donor': {'release': dict(DONOR_RELEASE), 'asset': dict(DONOR_ASSET),
                'inventory_git_blob': INVENTORY_BLOB, 'runtime_archive': dict(RUNTIME_ARCHIVE),
                'producer': admitted['producer'], 'scope': admitted['scope']},
            'provenance': {'base_model': 'google/translategemma-12b-it',
                'quantization_publisher': MODEL['repository'],
                'official_source_small_files': '401_GATED_NOT_BYPASSED',
                'official_conversion_source_revision': 'NOT_ESTABLISHED',
                'official_license': 'Gemma terms; retained exact observed terms separately',
                'quality_acceptance': 'NOT_REVIEWED', 'owner_publication': 'NOT_RUN'}}
        report['manifest'] = save_new(output / 'runtime-manifest.json', manifest)
        save_new(evidence / 'runtime-manifest.json', manifest)
        report.update(stage='complete', status='PASS_EXACT_INPUTS')
    except BaseException as error:
        report['error_type'] = type(error).__name__
        raise
    finally:
        save_new(evidence / 'input-acquisition.json', report)
    return report


def validate_manifest(value, admitted):
    require(type(value) is dict
            and value.get('schema') == 'resonance-translategemma-runtime-manifest/1'
            and value.get('application_commit') == APPLICATION
            and value.get('application_tree') == APPLICATION_TREE
            and value.get('engine') == ENGINE and value.get('protocol') == PROTOCOL
            and value.get('revision') == REVISION and value.get('model') == MODEL
            and value.get('native') == NATIVE
            and value.get('model_relative_path') == MODEL['file']
            and value.get('runtime_relative_path') == 'runtime'
            and value.get('metadata_bytes') == METADATA_BYTES
            and value.get('metadata_sha256') == METADATA_SHA256
            and value.get('template_sha256') == TEMPLATE_SHA256
            and value.get('runtime_files') == admitted['runtime_files'],
            'Fixed runtime manifest identity changed.')
    donor = value.get('binary_donor')
    require(type(donor) is dict and donor.get('release') == DONOR_RELEASE
            and donor.get('asset') == DONOR_ASSET
            and donor.get('inventory_git_blob') == INVENTORY_BLOB
            and donor.get('runtime_archive') == RUNTIME_ARCHIVE
            and donor.get('producer') == admitted['producer'],
            'Binary donor provenance changed.')
    return value


def held_file_row(worker, stream, path, expected):
    before = worker.regular(path)
    opened = os.fstat(stream.fileno())
    require(worker.file_identity(before) == worker.file_identity(opened),
            'Held input file identity changed.')
    stream.seek(0)
    digest, count = hashlib.sha256(), 0
    while True:
        block = stream.read(1024**2)
        if not block:
            break
        count += len(block)
        require(count <= expected['bytes'], 'Held input grew beyond its exact bound.')
        digest.update(block)
    after = os.fstat(stream.fileno())
    row = {'bytes': count, 'sha256': digest.hexdigest()}
    require(row == expected and
            worker.file_identity(before) == worker.file_identity(after) ==
            worker.file_identity(worker.regular(path)), 'Held input bytes changed.')
    stream.seek(0)
    return row


@contextmanager
def held_runtime(root, inputs, worker, evidence):
    """Original held_reader/hold_hash own every immutable file for the full run."""
    inputs = parent_chain(Path(inputs).absolute())
    evidence = parent_chain(Path(evidence).absolute())
    admitted = inventory(root)
    manifest_path = inputs / 'runtime-manifest.json'
    raw = read(manifest_path, 128 * 1024)
    manifest = validate_manifest(decode(raw), admitted)
    manifest_row = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
    runtime, model = inputs / 'runtime', inputs / MODEL['file']
    report = {'schema': 'resonance-translategemma-held-inputs/1', 'status': 'FAIL',
        'manifest_sha256': manifest_row['sha256'], 'before': {}, 'after': {},
        'handles_held_for_native_lifetime': True, 'post_native_hashing': 'NOT_COMPLETED'}
    primary = post = None
    entries = [('runtime-manifest.json', manifest_path, manifest_row),
               (MODEL['file'], model, {key: MODEL[key] for key in ('bytes', 'sha256')})]
    entries += [('runtime/' + name, runtime.joinpath(*member_path(name).parts), row)
                for name, row in sorted(admitted['runtime_files'].items())]
    streams = []
    try:
        with ExitStack() as held:
            require(tree_rows(runtime) == admitted['runtime_files'], 'Runtime tree changed before hold.')
            report['capacity'] = capacity(inputs, model_missing=False)
            for name, path, row in entries:
                stream = worker.hold_hash(held, path, row['sha256'],
                                         maximum=row['bytes'], exact_size=row['bytes'])
                streams.append((name, path, row, stream))
                report['before'][name] = dict(row)
            exact_model(model, full=False)
            identity = {
                'schema': 'resonance-translategemma12-admitted-runtime/1', 'admission': 'PASS',
                'manifest_sha256': manifest_row['sha256'], 'model': dict(MODEL),
                'runtime': {'device': 'cpu', 'threads': 2, 'context_tokens': 4096,
                    'native_commit': NATIVE['commit'],
                    'native_archive_sha256': NATIVE['archive_sha256']},
                'metadata': {'metadata_sha256': METADATA_SHA256,
                             'template_sha256': TEMPLATE_SHA256},
                'binary_donor': manifest['binary_donor'],
                'admitted_file_count': len(entries),
                'native_worker': 'Original pinned Native implementation; new dedicated core/backend.',
            }
            save_new(evidence / 'runtime-admission.json', identity)
            try:
                yield identity
            except BaseException as error:
                primary = error
            finally:
                try:
                    for name, path, row, stream in streams:
                        report['after'][name] = held_file_row(worker, stream, path, row)
                    require(tree_rows(runtime) == admitted['runtime_files']
                            and report['before'] == report['after'],
                            'Complete held runtime changed during the diagnostic.')
                    report['post_native_hashing'] = 'PASS'
                except BaseException as error:
                    post = error
                    report['post_native_error_type'] = type(error).__name__
        report['all_input_read_handles_closed'] = all(stream.closed for _, _, _, stream in streams)
        require(report['all_input_read_handles_closed'], 'An admitted input reader did not close.')
        report['status'] = 'PASS' if primary is None and post is None else 'FAIL'
    except BaseException as error:
        if primary is None:
            primary = error
        report['admission_or_cleanup_error_type'] = type(error).__name__
    finally:
        report['all_input_read_handles_closed'] = all(stream.closed for _, _, _, stream in streams)
        report['error_type'] = type(primary).__name__ if primary is not None else None
        save_new(evidence / 'held-inputs.json', report)
    if primary is not None:
        raise primary
    if post is not None:
        raise post


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qualification-root', type=Path, required=True)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    require(sys.platform == 'win32' and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode, 'Use the reviewed isolated Windows source host.')
    acquire(args.qualification_root, args.inputs, args.evidence)


if __name__ == '__main__':
    try:
        main()
    except BaseException as error:
        print(json.dumps({'status': 'TRANSLATEGEMMA_INPUT_FAILURE',
                          'error_type': type(error).__name__}, sort_keys=True), file=sys.stderr)
        raise SystemExit(1)
