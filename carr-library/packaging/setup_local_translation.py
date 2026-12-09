"""Explicit external Hy-MT3 setup and owned start for installed Resonance.

The installed main environment is unchanged. Setup only admits and copies pinned
original assets; Start owns one native CPU process and a numeric-loopback bridge.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import struct
import sys
import tempfile
import time
import types
import urllib.parse
import urllib.request
import zipfile

from carr_library.audio.jobs import checked_directory, verified_reader
from carr_library.audio.model_manifest import _complete_inventory, local_path
from carr_library.file_publication import publish_directory_no_replace
from carr_library.installation_lease import installed_entrypoint, plain

HERE = Path(__file__).absolute().parent
SUPPORT = HERE if HERE.name == 'hymt3-setup' else HERE / 'hymt3-setup'
LOCK_SHA256 = '18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51'
FAMILY = 'hy-mt3-7b-q8_0-llama-cpu-1'
MANIFEST = 'local-translator-runtime.json'
HOST, DEFAULT_PORT = '127.0.0.1', 18090
MAX_META, MAX_FILE = 8 * 1024**2, 12 * 1024**3
MAX_ENTRIES, MAX_TOTAL, RESERVE = 4096, 12 * 1024**3, 512 * 1024**2
WORKING_DISK = 12 * 1024**3
# Exact multi-GiB assets need a bounded size-proportional transfer allowance.
DOWNLOAD_BASE_SECONDS, DOWNLOAD_RATE, DOWNLOAD_MARGIN_SECONDS = 1800, 1024**2, 300
HOSTS = frozenset(('github.com', 'release-assets.githubusercontent.com',
    'objects.githubusercontent.com', 'raw.githubusercontent.com', 'huggingface.co',
    'cdn-lfs.huggingface.co', 'cdn-lfs.hf.co', 'cas-bridge.xethub.hf.co',
    'us.aws.cdn.hf.co', 'us.gcp.cdn.hf.co', 'cdn-lfs-us-1.hf.co', 'cdn-lfs-eu-1.hf.co'))
CODE = ('resonance_hymt3_protocol.py', 'resonance_hymt3_bridge.py')
COLUMNS = frozenset(('bytes', 'sha256'))
# The immutable acquisition lock and prepared manifests remain unchanged.
# This separate first-party wire revision executes only hash-admitted bytes.
CONTEXT_SUPPORT = {
    "resonance_hymt3_protocol.py": {
        "bytes": 15683,
        "sha256": "301c4d4d9777e673830396d2607c3f62e3867625040cb4012c41e931acbf5e1f"
    },
    "resonance_hymt3_bridge.py": {
        "bytes": 29834,
        "sha256": "9c1a4aa47976cccec74ce58f548c00fe4660a286d5c2b3e95b43b534e14ea87c"
    }
}


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError('Local translator operation cancelled.')


def _decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate local translator field.')
            result[key] = value
        return result
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite translator value.')))


def _row(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def _read(path, maximum=MAX_META):
    info = plain(path)
    if not 0 <= info.st_size <= maximum:
        raise ValueError('Local translator metadata exceeds its limit.')
    with verified_reader(path) as stream:
        raw = stream.read(maximum + 1)
    if len(raw) != info.st_size:
        raise ValueError('Local translator metadata changed while reading.')
    return raw


def _relative(value):
    if type(value) is not str or not value or '\\' in value or ':' in value:
        raise ValueError('Use a regular relative runtime path.')
    parts = value.split('/')
    if any(not part or part in ('.', '..') or part.endswith((' ', '.'))
           or any(ord(c) < 32 or c in '<>"|?*' for c in part)
           or re.fullmatch(r'(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', part)
           for part in parts):
        raise ValueError('Unsafe or nonportable runtime path.')
    if PurePosixPath(value).is_absolute() or PurePosixPath(value).as_posix() != value:
        raise ValueError('Noncanonical runtime path.')
    return value


def _port(value):
    if type(value) is not int or not 1024 <= value <= 65535:
        raise ValueError('Choose a fixed local port from 1024 to 65535.')
    return value


def _endpoint(port):
    return 'http://' + HOST + ':' + str(_port(port))


def _windows():
    if (sys.platform != 'win32' or sys.implementation.name != 'cpython'
            or struct.calcsize('P') != 8 or sys.version_info[:3] != (3, 11, 18)):
        raise ValueError('Use the installed Windows x64 CPython 3.11.18 controller.')


def _external(value, *, new=False):
    value = Path(value)
    if not value.is_absolute() or '..' in value.parts:
        raise ValueError('Choose an absolute local directory without parent traversal.')
    result = local_path(value, must_exist=not new)
    installed = local_path(HERE.parent.parent if HERE.parent.name == 'tools' else HERE.parent)
    if result.is_relative_to(installed) or installed.is_relative_to(result):
        raise ValueError('Keep the optional translator outside the application installation.')
    if new and os.path.lexists(result):
        raise FileExistsError('Choose a new translator folder; an existing folder is never replaced.')
    return result


def inputs():
    raw = _read(SUPPORT / 'source-lock.json', 128 * 1024)
    if _row(raw)['sha256'] != LOCK_SHA256:
        raise ValueError('The reviewed local translator setup lock changed.')
    lock = _decode(raw)
    if (type(lock) is not dict or set(lock) != {
            'schema', 'family', 'platform', 'python', 'runtime', 'assets', 'support', 'qualification'}
            or lock['schema'] != 'resonance.hymt3-setup-lock/1' or lock['family'] != FAMILY
            or lock['platform'] != 'win_amd64' or lock['python'] != '3.11.18'
            or set(lock['support']) != set(CODE) | {'NOTICES.txt'}
            or set(lock['assets']) != {'model', 'model_card', 'model_license', 'runtime_license'}):
        raise ValueError('The selected translator support profile differs.')
    support = {}
    for name, expected in lock['support'].items():
        _relative(name)
        content = _read(SUPPORT / name, 256 * 1024)
        if _row(content) != expected:
            raise ValueError('A fixed translator helper or notice changed.')
        support[name] = content
    for item in [lock['runtime'], *lock['assets'].values()]:
        if (type(item) is not dict or set(item) != {'filename', 'destination', 'url', 'bytes', 'sha256'}
                or '/' in _relative(item['filename']) or type(item['bytes']) is not int
                or not 0 < item['bytes'] <= MAX_FILE
                or not re.fullmatch('[0-9a-f]{64}', item['sha256'])):
            raise ValueError('The compiled native/model asset row is invalid.')
        _relative(item['destination'])
        _url(item['url'])
    return lock, raw, support


def _qualified(lock):
    value = lock['qualification']
    if (type(value) is not dict or set(value) != {
            'status', 'cases', 'corpus_sha256', 'runtime_receipt_sha256', 'quality_receipt_sha256',
            'machine_translation', 'review_required', 'known_errors'}
            or value['status'] != 'ACCEPTED_FOR_EN_UK_PROFILE'
            or value['cases'] != 96 or type(value['cases']) is not int
            or value['machine_translation'] is not True or value['review_required'] is not True
            or value['known_errors'] != ['en-uk/Q004', 'en-uk/Q028', 'uk-en/H005']
            or any(type(value[key]) is not str or re.fullmatch('[0-9a-f]{64}', value[key]) is None
                   for key in ('corpus_sha256', 'runtime_receipt_sha256', 'quality_receipt_sha256'))):
        raise ValueError('This translator profile is awaiting actual native and language review. No acquisition or start was performed.')


def _rows(value, *, maximum=MAX_FILE):
    if type(value) is not dict or not 0 < len(value) <= MAX_ENTRIES:
        raise ValueError('The runtime inventory exceeds its file allowance.')
    total, aliases = 0, {}
    for name, row in value.items():
        _relative(name)
        parts = name.split('/')
        for index in range(1, len(parts) + 1):
            prefix = '/'.join(parts[:index])
            old = aliases.setdefault(prefix.casefold(), prefix)
            if old != prefix:
                raise ValueError('Case aliases are not accepted in the runtime.')
        if (type(row) is not dict or set(row) != COLUMNS or type(row['bytes']) is not int
                or not 0 <= row['bytes'] <= maximum or type(row['sha256']) is not str
                or re.fullmatch('[0-9a-f]{64}', row['sha256']) is None):
            raise ValueError('Invalid runtime byte inventory.')
        total += row['bytes']
        if total > MAX_TOTAL:
            raise ValueError('The complete runtime exceeds its byte allowance.')
    return value


def plan():
    lock, raw, support = inputs()
    return {'action': 'PLAN_ONLY', 'family': FAMILY, 'python': 'Installed CPython 3.11.18 / Windows x64',
        'default_endpoint': _endpoint(DEFAULT_PORT), 'source_lock_sha256': LOCK_SHA256,
        'download_bytes': lock['runtime']['bytes'] + sum(row['bytes'] for row in lock['assets'].values()),
        'disk_working_space_bytes': WORKING_DISK,
        'qualification': lock['qualification']['status'], 'model_license': 'Apache-2.0',
        'machine_translation': True, 'review_required': True,
        'known_errors': list(lock['qualification']['known_errors']),
        'notices': str(SUPPORT / 'NOTICES.txt'), 'registered': False}


def _url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in HOSTS or parsed.username is not None
            or parsed.password is not None or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError('Only the fixed public HTTPS asset hosts are accepted.')
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self):
        self.hops = 0

    def redirect_request(self, request, fp, code, message, headers, newurl):
        self.hops += 1
        if self.hops > 5:
            raise ValueError('Too many asset redirects.')
        _url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _download(row, destination, cancelled):
    maximum = row.get('bytes', row.get('max_bytes'))
    if type(maximum) is not int or not 0 < maximum <= MAX_FILE:
        raise ValueError('The compiled download bound is invalid.')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()), _Redirects())
    request = urllib.request.Request(_url(row['url']), headers={
        'Accept-Encoding': 'identity', 'User-Agent': 'Resonance-explicit-local-translator-setup/1'})
    allowance = DOWNLOAD_BASE_SECONDS
    if 'bytes' in row:
        allowance = max(allowance, (maximum + DOWNLOAD_RATE - 1) // DOWNLOAD_RATE
                        + DOWNLOAD_MARGIN_SECONDS)
    deadline, total, digest = time.monotonic() + allowance, 0, hashlib.sha256()
    _cancel(cancelled)
    with opener.open(request, timeout=15) as response, destination.open('xb') as output:
        _url(response.geturl())
        if response.status != 200:
            raise ValueError('The fixed asset response is incomplete.')
        while True:
            _cancel(cancelled)
            if time.monotonic() >= deadline:
                raise TimeoutError('A translator asset download exceeded its time allowance.')
            read = getattr(response, 'read1', response.read)
            block = read(min(1024**2, maximum - total + 1))
            _cancel(cancelled)
            if time.monotonic() >= deadline:
                raise TimeoutError('A translator asset download exceeded its time allowance.')
            if not block:
                break
            total += len(block)
            if total > maximum or shutil.disk_usage(destination.parent).free < RESERVE:
                raise OSError('Asset download exceeded its byte or free-space allowance.')
            output.write(block)
            digest.update(block)
        output.flush()
        os.fsync(output.fileno())
    _cancel(cancelled)
    actual = {'bytes': total, 'sha256': digest.hexdigest()}
    if total == 0 or digest.hexdigest() != row['sha256'] or (
            'bytes' in row and total != row['bytes']):
        raise ValueError('A downloaded asset differs from its exact original identity.')
    return actual


def _hold(held, path, row, cancelled):
    _cancel(cancelled)
    info = plain(path)
    if info.st_size != row['bytes']:
        raise ValueError('A retained runtime file changed size.')
    stream = held.enter_context(verified_reader(path))
    digest, count = hashlib.sha256(), 0
    while True:
        _cancel(cancelled)
        block = stream.read(min(1024**2, row['bytes'] - count + 1))
        if not block:
            break
        count += len(block)
        if count > row['bytes']:
            raise ValueError('A retained runtime file exceeded its byte limit.')
        digest.update(block)
    if count != row['bytes'] or digest.hexdigest() != row['sha256']:
        raise ValueError('A retained runtime file changed bytes.')
    stream.seek(0)
    return stream


def _asset(row, destination, cancelled, assets):
    if assets is None:
        return _download(row, destination, cancelled)
    source = local_path(assets / row['filename'])
    with ExitStack() as held:
        stream = _hold(held, source, {key: row[key] for key in COLUMNS}, cancelled)
        digest, count = hashlib.sha256(), 0
        with destination.open('xb') as output:
            while True:
                _cancel(cancelled)
                block = stream.read(1024**2)
                if not block:
                    break
                count += len(block)
                if count > row['bytes'] or shutil.disk_usage(destination.parent).free < RESERVE:
                    raise OSError('The offline asset exceeds its admitted size or free-space allowance.')
                digest.update(block)
                output.write(block)
            output.flush()
            os.fsync(output.fileno())
        actual = {'bytes': count, 'sha256': digest.hexdigest()}
        if actual != {key: row[key] for key in COLUMNS}:
            raise ValueError('The original offline asset changed while copying.')
    return actual


def _module(name, raw):
    # Compile only already hash-admitted bytes, never a mutable import search path.
    module = types.ModuleType(name)
    module.__file__ = str(SUPPORT / (name + '.py'))
    exec(compile(raw, module.__file__, 'exec'), module.__dict__)
    return module


def context_inputs():
    """Admit the exact reviewed context wire without reauthorizing runtime assets."""
    result = {}
    for name in CODE:
        raw = _read(SUPPORT / 'context-v1' / name, 256 * 1024)
        if _row(raw) != CONTEXT_SUPPORT[name]:
            raise ValueError('The reviewed local translator context helper changed.')
        result[name] = raw
    return result


def _protocol(support):
    return _module('resonance_hymt3_protocol', support['resonance_hymt3_protocol.py'])


def _layout(archive, protocol, *, destination=None, cancelled=lambda: False):
    """Rebuild execution authority from the held exact original archive."""
    archive.seek(0)
    rows = {}
    with zipfile.ZipFile(archive) as selected:
        for item in protocol.archive_members(selected):
            _cancel(cancelled)
            name = 'native/' + _relative(item.filename)
            digest, count = hashlib.sha256(), 0
            target = destination / name if destination is not None else None
            if target is not None:
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with ExitStack() as files:
                source = files.enter_context(selected.open(item))
                output = files.enter_context(target.open('xb')) if target is not None else None
                while True:
                    _cancel(cancelled)
                    block = source.read(1024**2)
                    if not block:
                        break
                    count += len(block)
                    if count > item.file_size:
                        raise ValueError('The extracted native member exceeds its exact size.')
                    digest.update(block)
                    if output is not None:
                        output.write(block)
                if count != item.file_size:
                    raise ValueError('The native member is incomplete.')
                if output is not None:
                    output.flush()
                    os.fsync(output.fileno())
            rows[name] = {'bytes': count, 'sha256': digest.hexdigest()}
    return _rows(rows)


def _inventory(root, expected, cancelled):
    actual = _complete_inventory(root, root.parent / '.translator-outside-inventory', cancelled=cancelled)
    if actual != set(expected):
        raise ValueError('The optional translator contains missing or unlisted files.')
    _rows({name: {'bytes': 0, 'sha256': '0' * 64} for name in actual})


def _fixed_files(lock, raw, support):
    result = {'provenance/source-lock.json': _row(raw)}
    result.update({'provenance/' + name: _row(content) for name, content in support.items()})
    for item in [lock['runtime'], *lock['assets'].values()]:
        name = _relative(item['destination'])
        if name in result:
            raise ValueError('Two assets claim the same prepared path.')
        result[name] = {key: item[key] for key in COLUMNS}
    return _rows(result)


@contextmanager
def verified_runtime(manifest, *, cancelled=lambda: False, approved_manifest_sha256=None):
    lock, raw, support = inputs()
    _qualified(lock)
    manifest = _external(manifest)
    if manifest.name != MANIFEST:
        raise ValueError('Choose the prepared local-translator-runtime.json.')
    root = manifest.parent
    with ExitStack() as held:
        content = _read(manifest)
        manifest_row = _row(content)
        if approved_manifest_sha256 is not None and manifest_row['sha256'] != approved_manifest_sha256:
            raise ValueError('The prepared translator manifest changed after confirmation; confirm again.')
        _hold(held, manifest, manifest_row, cancelled)
        value = _decode(content)
        if (type(value) is not dict or set(value) != {
                'schema', 'family', 'source_lock_sha256', 'license_accepted', 'port', 'endpoint', 'files'}
                or value['schema'] != 'resonance.local-hymt3/1' or value['family'] != FAMILY
                or value['source_lock_sha256'] != LOCK_SHA256 or value['license_accepted'] is not True
                or value['endpoint'] != _endpoint(value['port'])):
            raise ValueError('The prepared translator manifest differs from this profile.')
        declared = _rows(value['files'])
        expected = _fixed_files(lock, raw, support)
        # A self-edited manifest is not authority for the fixed resources.
        # Reject cheap inventory failures before reading the multi-GiB model.
        if any(declared.get(name) != row for name, row in expected.items()):
            raise ValueError('The manifest cannot authorize changed or extra native/model bytes.')
        _inventory(root, set(declared) | {MANIFEST}, cancelled)
        model_name = _relative(lock['assets']['model']['destination'])
        readers = {name: _hold(held, root / name, row, cancelled)
                   for name, row in expected.items() if name != model_name}
        protocol = _protocol(support)
        code = _layout(readers[lock['runtime']['destination']], protocol, cancelled=cancelled)
        if set(code) & set(expected):
            raise ValueError('Native execution paths overlap fixed assets.')
        expected.update(code)
        if declared != expected:
            raise ValueError('The manifest cannot authorize changed or extra native/model bytes.')
        for name, row in code.items():
            _hold(held, root / name, row, cancelled)
        # Keep the original full byte check and hold the model until exit.
        _hold(held, root / model_name, expected[model_name], cancelled)
        _inventory(root, set(expected) | {MANIFEST}, cancelled)
        primary = None
        try:
            yield root, value, {'family': FAMILY, 'manifest_sha256': manifest_row['sha256'],
                'source_lock_sha256': LOCK_SHA256,
                'model_sha256': lock['assets']['model']['sha256'],
                'native_archive_sha256': lock['runtime']['sha256']}
        except BaseException as error:
            primary = error
        finally:
            try:
                _inventory(root, set(expected) | {MANIFEST}, cancelled=lambda: False)
            except BaseException as error:
                if primary is None:
                    primary = error
                else:
                    primary.add_note('Translator inventory readback also failed: ' + type(error).__name__)
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__)


def prepare(output, *, port=DEFAULT_PORT, assets=None, cancelled=lambda: False):
    _windows()
    lock, raw, support = inputs()
    _qualified(lock)  # No directory or acquisition before the reviewed profile admission.
    _cancel(cancelled)
    context_inputs()  # Start requires the reviewed wire; refuse unusable preparation.
    port = _port(port)
    output = _external(output, new=True)
    # Validate small notices before acquiring the multi-gigabyte model.
    asset_rows = [lock['assets'][key] for key in ('model_card', 'model_license', 'runtime_license')]
    asset_rows.extend((lock['runtime'], lock['assets']['model']))
    if assets is not None:
        assets = local_path(assets)
        checked_directory(assets)
        if assets.is_relative_to(output) or output.is_relative_to(assets):
            raise ValueError('The original asset folder and new output must be disjoint.')
        # Reject incomplete offline inventories before creating any staging files.
        for item in asset_rows:
            _cancel(cancelled)
            if plain(local_path(assets / item['filename'])).st_size != item['bytes']:
                raise ValueError('An original offline asset differs from its admitted size.')
    _cancel(cancelled)
    checked_directory(output.parent, create=True)
    if shutil.disk_usage(output.parent).free < WORKING_DISK:
        raise OSError('Preparation needs at least 12 GiB of free working space.')
    protocol = _protocol(support)
    with tempfile.TemporaryDirectory(prefix='.translator-prepare-', dir=output.parent) as temporary:
        temporary = checked_directory(temporary)
        stage = temporary / 'prepared'
        stage.mkdir(mode=0o700)
        (stage / 'provenance').mkdir(mode=0o700)
        (stage / 'provenance/source-lock.json').write_bytes(raw)
        for name, content in support.items():
            (stage / 'provenance' / name).write_bytes(content)
        rows = _fixed_files(lock, raw, support)
        for item in asset_rows:
            target = stage / item['destination']
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            _asset(item, target, cancelled, assets)
        with ExitStack() as held:
            readers = {name: _hold(held, stage / name, row, cancelled) for name, row in rows.items()}
            code = _layout(readers[lock['runtime']['destination']], protocol,
                           destination=stage, cancelled=cancelled)
            if set(code) & set(rows):
                raise ValueError('Native execution paths overlap fixed assets.')
            rows.update(code)
            # Read the actual extracted files; original archive rows alone are not readback.
            for name, row in code.items():
                _hold(held, stage / name, row, cancelled)
            value = {'schema': 'resonance.local-hymt3/1', 'family': FAMILY,
                'source_lock_sha256': LOCK_SHA256, 'license_accepted': True, 'port': port,
                'endpoint': _endpoint(port), 'files': _rows(rows)}
            with (stage / MANIFEST).open('x', encoding='utf-8', newline='\n') as stream:
                json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
        with verified_runtime(stage / MANIFEST, cancelled=cancelled):
            pass
        _cancel(cancelled)
        context_inputs()  # Recheck after potentially lengthy acquisition.
        _cancel(cancelled)
        publish_directory_no_replace(stage, output)
    return {'status': 'PREPARED', 'manifest': str(output / MANIFEST),
            'endpoint': _endpoint(port), 'family': FAMILY, 'registered': False}


def run(manifest, *, cancelled=lambda: False, on_ready=lambda info: None,
        approved_manifest_sha256=None):
    _windows()
    lock, raw, support = inputs()
    _qualified(lock)
    _cancel(cancelled)
    context = context_inputs()  # Reject bad helpers before hashing the large runtime.
    with verified_runtime(manifest, cancelled=cancelled,
                          approved_manifest_sha256=approved_manifest_sha256) as (root, value, identity):
        _cancel(cancelled)
        protocol = _protocol(context)
        bridge = _module('resonance_hymt3_bridge', context['resonance_hymt3_bridge.py'])
        identity = {**identity, 'wire_revision': 'explicit-context/1+terminology/1',
                    'context_protocol_sha256': _row(context['resonance_hymt3_protocol.py'])['sha256'],
                    'context_bridge_sha256': _row(context['resonance_hymt3_bridge.py'])['sha256']}
        executables = [root / name for name in value['files']
                       if name.startswith('native/') and Path(name).name == 'llama-server.exe']
        if len(executables) != 1:
            raise ValueError('The prepared native inventory does not select exactly one server.')
        with tempfile.TemporaryDirectory(prefix='resonance-local-translator-') as temporary:
            temporary = checked_directory(temporary)
            _cancel(cancelled)
            return bridge.serve(protocol, executables[0], root / lock['assets']['model']['destination'],
                temporary, port=value['port'], cancelled=cancelled, on_ready=on_ready, identity=identity)


def _default_root():
    base = os.environ.get('LOCALAPPDATA')
    if not base:
        raise ValueError('LOCALAPPDATA is unavailable; choose an explicit absolute folder.')
    return Path(base) / 'Resonance/runtimes/hy-mt3-7b-en-uk-q8'


def _choose(prompt, default):
    answer = input(prompt + '\n[' + str(default) + ']\n> ').strip()
    return Path(answer) if answer else default


def _review_notice():
    print('Машинний переклад потребує редакторської перевірки. Перед публікацією звірте зміст, '
          'імена, багатозначні слова й терміни зі збереженим оригіналом.\n'
          'Machine translation requires editorial review. Before publication, compare meaning, '
          'names, ambiguous words and terminology with the retained original.', flush=True)


def _announce(info):
    print('\nГотово / Ready: ' + info['endpoint'], flush=True)
    print('Модель / Model: ' + info['family'], flush=True)
    _review_notice()
    print('Залиште це вікно відкритим. Ctrl+C або закриття вікна зупиняє перекладач.\n'
          'Keep this window open. Ctrl+C or closing it stops this translator.', flush=True)


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--interactive', action='store_true')
    action.add_argument('--download', action='store_true')
    action.add_argument('--start-interactive', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--assets', type=Path)
    parser.add_argument('--port', type=int)
    parser.add_argument('--accept-licenses', action='store_true')
    args = parser.parse_args(argv)
    if args.download and not args.accept_licenses:
        parser.error('Review the notices and provide --accept-licenses for explicit acquisition.')
    if args.manifest is not None and not args.start_interactive:
        parser.error('--manifest belongs to --start-interactive.')
    if args.start_interactive and any(value is not None for value in (args.output, args.port, args.assets)):
        parser.error('The prepared manifest supplies the start inputs; start never acquires assets.')
    try:
        if not (args.interactive or args.download or args.start_interactive):
            print(json.dumps(plan(), ensure_ascii=False, indent=2))
            return 0
        if args.start_interactive:
            manifest = args.manifest or _choose(
                'Виберіть local-translator-runtime.json / Choose local-translator-runtime.json',
                _default_root() / MANIFEST)
            manifest = _external(manifest)
            selected_raw = _read(manifest)
            selected = _decode(selected_raw)
            approved_manifest_sha256 = _row(selected_raw)['sha256']
            print('Локальна адреса / Local endpoint: ' + _endpoint(selected['port']))
            print('Файли буде перевірено. Завантаження не виконується.\n'
                  'Files are checked before start. No download is performed.')
            if input('Запустити? / Start? Enter YES: ').strip() != 'YES':
                return 0
            print('Перевірка файлів і запуск / Verifying files and starting…', flush=True)
            run(manifest, on_ready=_announce, approved_manifest_sha256=approved_manifest_sha256)
            return 0
        output = args.output or (_choose('Нова папка перекладача / New translator folder',
                                         _default_root()) if args.interactive else _default_root())
        output = _external(output, new=True)
        port = _port(args.port if args.port is not None else DEFAULT_PORT)
        assets = args.assets
        info = plan()
        if args.interactive:
            entered = input('Постійний локальний порт / Stable local port [' + str(port) + ']\n> ').strip()
            if entered:
                port = _port(int(entered))
            if assets is None:
                entered = input('Папка вже отриманих оригінальних файлів, або Enter для завантаження:\n'
                                'Folder with original assets, or Enter to download:\n> ').strip()
                assets = Path(entered) if entered else None
            print('Hy-MT3-7B EN ↔ UK / Q8_0 / Windows x64 CPU')
            print('Завантаження / Download: ' + str(info['download_bytes']) + ' bytes.')
            print('Вільне місце / Free working space: 12 GiB. Start requires 10 GiB available RAM.')
            print('Модель / Model: Apache-2.0; llama.cpp: MIT. Original notices are retained.')
            print('Умови / Notices: ' + info['notices'])
            print('Папка / Folder: ' + str(output))
            print('Адреса / Endpoint: ' + _endpoint(port))
            print('Режим / Mode: ' + ('offline original assets' if assets is not None else 'explicit download'))
            print('Профіль не додається автоматично. / No profile is added automatically.')
            if input('Прийняти умови та підготувати? / Accept licenses and prepare? Enter YES: ').strip() != 'YES':
                return 0
        result = prepare(output, port=port, assets=assets)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        _review_notice()
        print('Далі: Інструменти → Запустити локальний перекладач…\n'
              'Next: Tools → Start local translator…')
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
