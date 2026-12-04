"""Pinned Gemma4 inputs: bounded HTTPS data, GGUF observation and native ZIP admission.

This module never imports model code, executes native files or accepts a caller-
selected model. The full download identity is independent of the bounded header
inspection. A header receipt is not a full tensor-data verification.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import http.client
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
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener
import zipfile

ENGINE = 'gemma4-llama-cpu'
PROTOCOL = 'gemma4-12b-translation/1'
REVISION = 'gemma4-12b-qat-q4_0-29d0977-translation-v1'
MODEL = {
    'repository': 'google/gemma-4-12B-it-qat-q4_0-gguf',
    'revision': '29d097773436b69ff9feafd636ab4cf873786537',
    'file': 'gemma-4-12b-it-qat-q4_0.gguf',
    'bytes': 6975879296,
    'sha256': '93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b',
}
NATIVE = {
    'repository': 'ggml-org/llama.cpp',
    'commit': '171527522610996f5f0acf12334e185156ca8f44',
    'tag': 'b12774',
    'archive': 'llama-b12774-bin-win-cpu-x64.zip',
    'archive_bytes': 25288075,
    'archive_sha256': '44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836',
    'executable': 'native/llama-server.exe',
}
MODEL_URL = ('https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf/resolve/'
             '29d097773436b69ff9feafd636ab4cf873786537/gemma-4-12b-it-qat-q4_0.gguf')
NATIVE_URL = ('https://github.com/ggml-org/llama.cpp/releases/download/b12774/'
              'llama-b12774-bin-win-cpu-x64.zip')
MODEL_ROW = dict(file=MODEL['file'], bytes=MODEL['bytes'], sha256=MODEL['sha256'], url=MODEL_URL)
NATIVE_ROW = dict(file=NATIVE['archive'], bytes=NATIVE['archive_bytes'],
                  sha256=NATIVE['archive_sha256'], url=NATIVE_URL)
# The fixed full-file hash is authoritative after a complete download. This
# first metadata-only operation records the embedded template and every scalar/
# array identity; it does not pre-authorize an unobserved executable prompt.
CONTROL_TOKEN_STRINGS = (
    '<bos>', '<eos>', '<turn|>', '<|turn>', '<|channel>', '<channel|>',
    '<|think|>', '<|tool_call>', '<tool_call|>', '<|tool_response>',
    '<tool_response|>', '<|tool>', '<tool|>', '<|"|>',
)
TEMPLATE_LIMIT = 64 * 1024
ALLOWED_HOSTS = frozenset({
    'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com',
    'huggingface.co', 'us.aws.cdn.hf.co', 'cas-bridge.xethub.hf.co',
})
HEADER_LIMIT = 64 * 1024**2
SMALL_LIMIT = 16 * 1024**2
RESERVE = 512 * 1024**2
MAX_ARCHIVE_FILES = 512
MAX_NATIVE_EXPANDED = 256 * 1024**2
DOWNLOAD_SECONDS = 3600
KV_BYTES = 1073741824
SCRATCH_BYTES = 2 * 1024**3
DISK_EXTRA = 2 * 1024**3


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


class Header:
    """Bounded GGUF-v3 metadata reader; does not execute or decode tensor payloads."""

    _SCALARS = {0: '<B', 1: '<b', 2: '<H', 3: '<h', 4: '<I', 5: '<i',
                6: '<f', 7: '<?', 10: '<Q', 11: '<q', 12: '<d'}

    def __init__(self, stream):
        self.stream = stream
        self.count = 0
        self.digest = hashlib.sha256()

    def raw(self, size):
        require(type(size) is int and size >= 0 and self.count + size <= HEADER_LIMIT,
                'GGUF metadata exceeds its byte bound.')
        value = self.stream.read(size)
        require(type(value) is bytes and len(value) == size, 'GGUF metadata is incomplete.')
        self.count += size
        self.digest.update(value)
        return value

    def scalar(self, kind):
        require(kind in self._SCALARS, 'Unsupported GGUF scalar type.')
        if kind == 7:
            value = self.raw(1)
            require(value in (b'\x00', b'\x01'), 'Invalid GGUF boolean.')
            return value == b'\x01'
        format_ = self._SCALARS[kind]
        value = struct.unpack(format_, self.raw(struct.calcsize(format_)))[0]
        require(not isinstance(value, float) or math.isfinite(value), 'Non-finite GGUF scalar.')
        return value

    def string(self):
        size = self.scalar(10)
        require(size <= 1024**2, 'GGUF metadata string exceeds its bound.')
        return self.raw(size).decode('utf-8', errors='strict')

    def value(self, kind):
        if kind == 8:
            return self.string()
        if kind == 9:
            subtype, count = self.scalar(4), self.scalar(10)
            require(subtype in (*self._SCALARS, 8) and count <= 1000000,
                    'GGUF metadata array has an unsupported shape.')
            return [self.value(subtype) for _ in range(count)]
        return self.scalar(kind)


def inspect_gguf(stream):
    """Observe fixed-model metadata without claiming full weights or prompt admission."""
    stream.seek(0)
    reader = Header(stream)
    require(reader.raw(4) == b'GGUF' and reader.scalar(4) == 3, 'Expected GGUF version 3.')
    tensors, fields = reader.scalar(10), reader.scalar(10)
    require(1 <= tensors <= 10000 and 1 <= fields <= 4096, 'GGUF inventory exceeds its bounds.')
    values, types = {}, {}
    for _ in range(fields):
        key = reader.string()
        require(re.fullmatch(r'[A-Za-z0-9_.-]{1,200}', key) is not None and key not in values,
                'Invalid or duplicate GGUF metadata key.')
        kind = reader.scalar(4)
        values[key] = reader.value(kind)
        types[key] = kind
    expected = {
        'general.architecture': 'gemma4',
        'general.file_type': 2,
        'gemma4.block_count': 48,
        'gemma4.embedding_length': 3840,
        'gemma4.attention.head_count': 16,
        'gemma4.attention.sliding_window': 1024,
        'tokenizer.ggml.model': 'gemma4',
        'tokenizer.ggml.bos_token_id': 2,
        'tokenizer.ggml.eos_token_id': 1,
    }
    for key, wanted in expected.items():
        require(key in values and type(values[key]) is type(wanted) and values[key] == wanted,
                'Pinned GGUF metadata differs at ' + key + '.')
    kv_heads = values.get('gemma4.attention.head_count_kv')
    require(type(kv_heads) is list and len(kv_heads) == 48
            and all(type(value) is int for value in kv_heads)
            and kv_heads == [8, 8, 8, 8, 8, 1] * 8,
            'Pinned GGUF sliding/global KV head pattern differs.')
    for key, wanted in (
            ('gemma4.attention.key_length', 512),
            ('gemma4.attention.value_length', 512),
            ('gemma4.attention.key_length_swa', 256),
            ('gemma4.attention.value_length_swa', 256)):
        require(type(values.get(key)) is int and values[key] == wanted,
                'Pinned GGUF attention head length differs at ' + key + '.')
    tokens = values.get('tokenizer.ggml.tokens')
    require(type(tokens) is list and len(tokens) == 262144 and
            all(type(token) is str for token in tokens), 'Pinned GGUF vocabulary differs.')
    controls = {}
    for text in CONTROL_TOKEN_STRINGS:
        matches = [number for number, token in enumerate(tokens) if token == text]
        require(len(matches) == 1, 'GGUF must contain one exact control token.')
        controls[text] = matches[0]
    require(controls['<bos>'] == 2 and controls['<eos>'] == 1
            and controls['<turn|>'] == 106, 'Pinned GGUF role token mapping differs.')
    merges = values.get('tokenizer.ggml.merges')
    require(type(merges) is list and 0 < len(merges) <= 1000000
            and all(type(item) is str and 0 < len(item.encode('utf-8')) <= 4096 for item in merges),
            'Pinned GGUF BPE merges differ in structure.')
    text = values.get('tokenizer.chat_template')
    require(type(text) is str, 'GGUF chat template is absent.')
    template = text.encode('utf-8')
    require(0 < len(template) <= TEMPLATE_LIMIT and '\x00' not in text
            and all(marker in text for marker in
                    ('bos_token', 'enable_thinking', 'add_generation_prompt',
                     '<|turn>', '<turn|>', '<|channel>thought', '<channel|>')),
            'Gemma4 template structure is not observable within its bound.')
    arrays = {key: {'count': len(value),
                    'canonical_sha256': hashlib.sha256(encoded(value)).hexdigest()}
              for key, value in values.items() if type(value) is list}
    scalars = {key: value for key, value in values.items()
               if type(value) is not list and key != 'tokenizer.chat_template'}
    result = {
        'schema': 'resonance-gemma4-gguf-header/1',
        'status': 'PASS_METADATA_STRUCTURE_ONLY', 'version': 3,
        'tensor_count': tensors, 'metadata_count': fields,
        'metadata_bytes': reader.count, 'metadata_sha256': reader.digest.hexdigest(),
        'critical': {key: values[key] for key in expected},
        'scalar_metadata': scalars, 'metadata_types': types,
        'template': {'bytes': len(template), 'sha256': hashlib.sha256(template).hexdigest(),
                     'text': text, 'protocol_template_admitted': False},
        'vocabulary_count': len(tokens), 'bos_token_id': 2, 'eos_token_id': 1,
        'end_of_turn_token_id': 106, 'control_tokens': controls, 'arrays': arrays,
        'full_tensor_payload_verified': False,
    }
    require(len(encoded(result)) <= SMALL_LIMIT, 'Complete metadata observation exceeds its bound.')
    return result


def relative(value):
    require(type(value) is str and value and len(value) <= 240 and '\\' not in value
        and not any(char in value for char in ':*?"<>|\x00')
        and all(ord(char) >= 32 for char in value), 'Invalid native archive member.')
    path = PurePosixPath(value)
    require(not path.is_absolute() and path.as_posix() == value and
        all(part not in ('', '.', '..') and part.rstrip(' .') == part for part in path.parts),
        'Invalid native archive path.')
    for part in path.parts:
        stem = part.split('.', 1)[0].casefold()
        require(stem not in {'con', 'prn', 'aux', 'nul'} and
                re.fullmatch(r'(?:com|lpt)[1-9]', stem) is None,
                'Reserved native archive path.')
    return value


def _pe_machine(prefix):
    require(len(prefix) >= 64 and prefix[:2] == b'MZ', 'Native PE header is missing.')
    offset = struct.unpack_from('<I', prefix, 0x3c)[0]
    require(64 <= offset <= 1024**2 - 6 and offset + 6 <= len(prefix)
            and prefix[offset:offset + 4] == b'PE\x00\x00', 'Native PE header is invalid.')
    machine = struct.unpack_from('<H', prefix, offset + 4)[0]
    require(machine == 0x8664, 'Native executable is not Windows AMD64.')
    return machine


def inspect_native(stream):
    stream.seek(0)
    result, seen, count, total = {}, set(), 0, 0
    with zipfile.ZipFile(stream) as archive:
        entries = archive.infolist()
        require(0 < len(entries) <= MAX_ARCHIVE_FILES, 'Native ZIP inventory exceeds its bound.')
        for entry in entries:
            require(entry.filename == entry.orig_filename,
                    'The native ZIP member name was normalized.')
            name = relative(entry.filename[:-1] if entry.is_dir() else entry.filename)
            folded = name.casefold()
            require(folded not in seen and not (entry.flag_bits & 1),
                    'Duplicate or encrypted native archive member.')
            seen.add(folded)
            mode = (entry.external_attr >> 16) & 0xffff
            require(stat.S_IFMT(mode) in ((0, stat.S_IFDIR) if entry.is_dir() else (0, stat.S_IFREG))
                    and not (entry.external_attr & 0x400), 'Linked native archive member.')
            if entry.is_dir():
                require(entry.file_size == 0, 'Nonempty native archive directory.')
                continue
            count += 1
            total += entry.file_size
            require(0 < entry.file_size <= MAX_NATIVE_EXPANDED and total <= MAX_NATIVE_EXPANDED
                    and entry.file_size <= max(1, entry.compress_size) * 200,
                    'Native ZIP expansion exceeds its bound.')
            digest, size, first = hashlib.sha256(), 0, bytearray()
            with archive.open(entry, 'r') as source:
                while True:
                    block = source.read(1024**2)
                    if not block:
                        break
                    size += len(block)
                    require(size <= entry.file_size, 'Native ZIP member grew past its bound.')
                    digest.update(block)
                    if len(first) < 1024**2:
                        first.extend(block[:1024**2 - len(first)])
            require(size == entry.file_size, 'Native ZIP member is incomplete.')
            row = {'bytes': size, 'sha256': digest.hexdigest()}
            if name.lower().endswith(('.exe', '.dll')):
                row['pe_machine'] = _pe_machine(first)
            result[name] = row
    require('llama-server.exe' in result and result['llama-server.exe'].get('pe_machine') == 0x8664,
            'Native ZIP lacks the exact Windows server.')
    return {'schema': 'resonance-gemma4-native-archive/1', 'status': 'PASS',
            'files': result, 'file_count': count, 'expanded_bytes': total,
            'all_member_bytes_rechecked': True, 'all_crc_checked': True,
            'native_execution': 'NOT_RUN'}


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


def capacity(directory, *, model_missing, native_expanded_bytes):
    require(type(model_missing) is bool and type(native_expanded_bytes) is int
            and 0 < native_expanded_bytes <= MAX_NATIVE_EXPANDED, 'Invalid capacity inputs.')
    root = parent_chain(directory)
    observed = memory()
    observed['free_disk_bytes'] = shutil.disk_usage(root).free
    observed['required_free_memory_bytes'] = MODEL['bytes'] + KV_BYTES + SCRATCH_BYTES
    observed['required_free_disk_bytes'] = ((MODEL['bytes'] if model_missing else 0)
        + 2 * native_expanded_bytes + NATIVE['archive_bytes'] + DISK_EXTRA)
    require(observed['free_memory_bytes'] >= observed['required_free_memory_bytes'],
            'Insufficient free physical memory for the fixed Gemma4 profile.')
    require(observed['free_disk_bytes'] >= observed['required_free_disk_bytes'],
            'Insufficient disk space for the fixed Gemma4 profile.')
    observed.update(schema='resonance-gemma4-capacity/1', status='PASS',
                    model_missing=model_missing, context_tokens=8192,
                    kv_cache_bytes=KV_BYTES, scratch_reserve_bytes=SCRATCH_BYTES,
                    peak_memory='NOT_MEASURED')
    return observed


def inspect_inputs(output, receipt):
    output, receipt = Path(output).absolute(), Path(receipt).absolute()
    parent_chain(output.parent)
    parent_chain(receipt.parent)
    require(not output.exists() and not receipt.exists(), 'Inspection destinations must be new.')
    output.mkdir()
    result = {'schema': 'resonance-gemma4-input-inspection/1', 'status': 'FAIL',
              'engine': ENGINE, 'protocol': PROTOCOL, 'revision': REVISION,
              'model': MODEL, 'native': NATIVE, 'model_execution': 'NOT_RUN'}
    stage = 'native_download'
    try:
        native_path = output / NATIVE['archive']
        result['native_download'] = transfer(NATIVE_ROW, native_path)
        stage = 'native_inventory'
        with native_path.open('rb') as stream:
            result['native_inventory'] = inspect_native(stream)
        stage = 'model_header_download'
        prefix_path = output / 'model-header-prefix.bin'
        result['model_header_download'] = transfer(MODEL_ROW, prefix_path, prefix=True, seconds=300)
        stage = 'model_header'
        with prefix_path.open('rb') as stream:
            result['model_header'] = inspect_gguf(stream)
        result['status'] = 'PASS_METADATA_ONLY'
        result['full_model_sha256_verified'] = False
        return result
    except BaseException as error:
        result['status'] = 'FAIL'
        result['failure'] = {'stage': stage, 'exception_class': type(error).__name__}
        raise RuntimeError('Pinned input inspection failed at ' + stage + ': ' +
                           type(error).__name__) from None
    finally:
        with receipt.open('xb') as stream:
            stream.write(encoded(result))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--receipt', required=True)
    args = parser.parse_args(argv)
    result = inspect_inputs(args.output, args.receipt)
    print(json.dumps({'status': result['status'], 'full_model_sha256_verified': False,
                      'model_execution': 'NOT_RUN'}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
