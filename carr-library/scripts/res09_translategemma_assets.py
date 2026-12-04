"""Fixed public TranslateGemma acquisition and retained byte-identity helpers.

No model or native process is executed here. The ordinary setup's reviewed
download, plain-path, held-reader and exact archive primitives are reused with
this distinct compiled source lock; its old family entrypoints are never called.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import stat
import ssl
from time import monotonic
import urllib.parse
import urllib.request

FAMILY = 'translategemma-27b-it-i1-iq3_xxs-public-prospective'
ORIGIN = 'http://127.0.0.1:18095'
HOST, PORT = '127.0.0.1', 18095
LOCK_SHA256 = '916a95f5a1e33d12aeaa82f6ce7cec71ce8090548eda7d62e21dce5890af671b'
MODEL_NAME = 'translategemma-27b-it.i1-IQ3_XXS.gguf'
MAX_SMALL = 128 * 1024
MAX_FILE = 10 * 1024**3
RESERVE = 512 * 1024**2


def digest(raw):
    return sha256(raw).hexdigest()


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate qualification JSON field.')
        result[key] = value
    return result


def decode(raw):
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON.')))
        def check(item):
            if type(item) is float and not math.isfinite(item):
                raise ValueError('Nonfinite JSON number.')
            if type(item) is str:
                item.encode('utf-8', errors='strict')
            elif type(item) is dict:
                for key, child in item.items():
                    check(key)
                    check(child)
            elif type(item) is list:
                for child in item:
                    check(child)
        check(value)
        return value
    except RecursionError as exc:
        raise ValueError('JSON nesting exceeds the allowance.') from exc


def check_cancel(cancelled):
    if cancelled():
        raise InterruptedError('TranslateGemma qualification cancelled.')


def retain(primary, later, label):
    if primary is None:
        return later
    if later is not primary:
        note = label + ': ' + type(later).__name__ + ': ' + str(later)
        previous = getattr(primary, '__notes__', ())
        if note not in previous and len(previous) < 32:
            primary.add_note(note)
    return primary


def load_lock(product):
    path = Path(product) / 'carr-library/packaging/translategemma-qualification/source-lock.json'
    with path.open('rb') as stream:
        raw = stream.read(MAX_SMALL + 1)
    if len(raw) > MAX_SMALL or digest(raw) != LOCK_SHA256:
        raise ValueError('The fixed TranslateGemma source lock changed.')
    lock = decode(raw)
    if (lock['schema'] != 'res09-translategemma-public-source-lock/1'
            or lock['family'] != FAMILY or lock['model']['alias'] != FAMILY
            or lock['quality'] != 'NOT_ACCEPTED'):
        raise ValueError('The selected source lock is not this explicit unqualified family.')
    return lock, raw


def asset_rows(lock):
    return {
        **{'models/' + name: row for name, row in lock['model']['files'].items()},
        'runtime/' + lock['runtime']['archive']['name']: lock['runtime']['archive'],
        **{'notices/' + name: row for name, row in lock['notices'].items()}}


def rehash(stream, row, cancelled):
    check_cancel(cancelled)
    stream.seek(0)
    result, count = sha256(), 0
    while True:
        check_cancel(cancelled)
        block = stream.read(min(1024**2, row['bytes'] - count + 1))
        if not block:
            break
        count += len(block)
        if count > row['bytes']:
            raise ValueError('A retained qualification asset grew.')
        result.update(block)
    if count != row['bytes'] or result.hexdigest() != row['sha256']:
        raise ValueError('A retained qualification asset changed.')
    stream.seek(0)


@contextmanager
def _retained_inventory(root, expected, setup, *, cancelled=lambda: False):
    """Keep the exact original readers through the complete caller-owned scope."""
    held, streams, primary = ExitStack(), {}, None
    try:
        setup._inventory(root, set(expected))
        for name, row in expected.items():
            streams[name] = setup._hold(held, root / name, row, cancelled)
        check_cancel(cancelled)
        yield streams
    except BaseException as exc:
        primary = exc
    finally:
        try:
            setup._inventory(root, set(expected))
        except BaseException as exc:
            primary = retain(primary, exc, 'Final TranslateGemma inventory')
        # Rehash the original still-held streams, not newly reopened filenames.
        for name, stream in streams.items():
            try:
                rehash(stream, expected[name], cancelled)
            except BaseException as exc:
                primary = retain(primary, exc, 'Final TranslateGemma asset ' + name)
        try:
            held.close()
        except BaseException as exc:
            primary = retain(primary, exc, 'TranslateGemma held-reader cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


@contextmanager
def held_inventory(root, expected, setup, *, cancelled=lambda: False):
    """Keep original external readers until native family cleanup is settled."""
    with _retained_inventory(setup._external(root), expected, setup,
                             cancelled=cancelled) as streams:
        yield streams


def bundled_notices(product, setup, lock, *, cancelled=lambda: False):
    """Read the exact committed runtime licenses and Gemma attribution."""
    source = Path(product) / 'carr-library/packaging/translategemma-qualification/notices'
    result = {}
    with _retained_inventory(source, lock['notices'], setup, cancelled=cancelled) as streams:
        for name, row in lock['notices'].items():
            check_cancel(cancelled)
            raw = streams[name].read(MAX_SMALL + 1)
            if len(raw) > MAX_SMALL or len(raw) != row['bytes'] or digest(raw) != row['sha256']:
                raise ValueError('A bundled original TranslateGemma notice changed.')
            result[name] = raw
    return result


def _write_notice(path, raw):
    stream, primary = None, None
    try:
        stream = path.open('xb')
        if stream.write(raw) != len(raw):
            raise OSError('A bundled notice was not written completely.')
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as exc:
        primary = exc
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as exc:
                primary = retain(primary, exc, 'Bundled notice output cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)



class NoticeRedirects(urllib.request.HTTPRedirectHandler):
    """No credentials, foreign host, HTTP downgrade, or arbitrary notice URL."""
    max_redirections, max_repeats = 4, 1

    def __init__(self, original):
        super().__init__()
        self.original = original

    def redirect_request(self, request, fp, code, message, headers, newurl):
        before, after = urllib.parse.urlsplit(self.original), urllib.parse.urlsplit(newurl)
        if (after.scheme != 'https' or after.hostname != before.hostname
                or after.username is not None or after.password is not None
                or after.port not in (None, 443) or after.fragment):
            raise ValueError('A public notice redirected outside its fixed HTTPS origin.')
        if before.hostname == 'huggingface.co':
            prefix = '/api/resolve-cache/models/mradermacher/translategemma-27b-it-i1-GGUF/'
            if (after.path != before.path and not after.path.startswith(
                    prefix + 'cfd0eeb71f384d79f07a33d3cb7b2a096e969e62/README.md')):
                raise ValueError('The publisher notice left its fixed revision/path.')
        elif after.path != before.path:
            raise ValueError('An official terms/policy notice changed path.')
        return super().redirect_request(request, fp, code, message, headers, newurl)


def download_notice(row, path, cancelled):
    """Retain original notice bytes; they never authorize model/runtime inputs."""
    url, maximum = row['url'], row['maximum_bytes']
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != 'https' or parsed.hostname not in ('huggingface.co', 'gemma.ai')
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError('Invalid fixed public notice URL.')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        NoticeRedirects(url), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    response, primary, raw, final_url, content_type = None, None, b'', None, None
    deadline = monotonic() + 120
    try:
        check_cancel(cancelled)
        response = opener.open(urllib.request.Request(url, headers={
            'Accept-Encoding': 'identity', 'User-Agent': 'Resonance-public-model-notices/1'}), timeout=20)
        if response.status != 200:
            raise ValueError('The public notice is not a complete successful response.')
        final_url, content_type = response.geturl(), response.headers.get('Content-Type')
        chunks, count = [], 0
        while True:
            check_cancel(cancelled)
            if monotonic() >= deadline:
                raise TimeoutError('The public notice exceeded its fixed deadline.')
            block = response.read1(min(64 * 1024, maximum - count + 1))
            if not block:
                break
            count += len(block)
            if count > maximum:
                raise ValueError('The public notice exceeds its fixed byte bound.')
            chunks.append(block)
        raw = b''.join(chunks)
        if not raw or b'\x00' in raw:
            raise ValueError('The public notice is empty or contains NUL.')
        raw.decode('utf-8', errors='strict')
    except BaseException as exc:
        primary = exc
    finally:
        if response is not None:
            try:
                response.close()
            except BaseException as exc:
                primary = retain(primary, exc, 'Public notice response cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    _write_notice(path, raw)
    return {'bytes': len(raw), 'sha256': digest(raw), 'url': url,
            'observed_final_url': final_url, 'content_type': content_type,
            'authority': 'Inert notice evidence only; no model/runtime hash authority.'}


def download_assets(root, setup, lock, *, product, cancelled=lambda: False):
    """Acquire fixed model/runtime bytes and inert bounded public notices."""
    root = setup._external(root, new=True)
    notices = bundled_notices(product, setup, lock, cancelled=cancelled)
    expected = asset_rows(lock)
    required = (sum(row['bytes'] for row in expected.values())
                + sum(row['bytes'] for row in lock['runtime']['files'].values()) + RESERVE)
    if shutil.disk_usage(root.parent).free < required:
        raise OSError('The fixed TranslateGemma public inputs and reserve do not fit.')
    root.mkdir(mode=0o700)
    (root / 'notices').mkdir(mode=0o700)
    for name, raw in notices.items():
        check_cancel(cancelled)
        path = root / 'notices' / name
        _write_notice(path, raw)
        if file_row(path, maximum=MAX_SMALL, cancelled=cancelled) != {
                'bytes': lock['notices'][name]['bytes'], 'sha256': lock['notices'][name]['sha256']}:
            raise ValueError('A copied original TranslateGemma notice changed.')
    for name, row in lock['public_notices'].items():
        check_cancel(cancelled)
        expected['notices/' + name] = download_notice(row, root / 'notices' / name, cancelled)
    for name, row in expected.items():
        if name.startswith('notices/'):
            continue
        check_cancel(cancelled)
        path = root / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        setup._download(row, path, cancelled)
    setup._inventory(root, set(expected))
    return expected


def file_row(path, *, maximum=MAX_FILE, cancelled=lambda: False, allow_empty=False):
    path = Path(path)
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or getattr(before, 'st_file_attributes', 0) & 0x400
            or not (0 if allow_empty else 1) <= before.st_size <= maximum):
        raise ValueError('Qualification output is not a bounded independent plain file.')
    result, count = sha256(), 0
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size) != (before.st_dev, before.st_ino, before.st_size):
            raise ValueError('Qualification output changed while opening.')
        while True:
            check_cancel(cancelled)
            block = stream.read(min(1024**2, maximum - count + 1))
            if not block:
                break
            count += len(block)
            if count > maximum:
                raise ValueError('Qualification output grew beyond its allowance.')
            result.update(block)
        after = os.fstat(stream.fileno())
    final = path.lstat()
    identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
    if count != before.st_size or identity(before) != identity(after) or identity(before) != identity(final):
        raise ValueError('Qualification output changed during observation.')
    return {'bytes': count, 'sha256': result.hexdigest()}
