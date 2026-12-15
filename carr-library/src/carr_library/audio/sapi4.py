"""Explicitly reviewed installed SAPI 4 voices, through a fixed 32-bit worker.

Registrations are machine-local. A discovery result is not an available voice:
prepare_profile must produce real, finite PCM using the selected mode before
the existing EngineProfileStore can register it. No engine is downloaded,
installed, substituted, or configured by a portable document.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import hashlib
import json
import locale
import math
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
from uuid import UUID, uuid4
import wave

from .engines import (EngineUnavailable, Voice, _cancelled, _number, _output,
                      _request, _run, _timeout, _wave_info)
from .jobs import (checked_directory, regular_file, verified_reader,
                   _finish_owned_stage, _replacement_identity, publish_noreplace)
from .model_manifest import (LocalModelManifest, ModelManifestError, digest_file,
                             local_path, offline_environment, _read_json_snapshot)
from .sapi4_worker import CSHARP, MAX_REQUEST_BYTES, PROTOCOL, SOURCE_SHA256, SAFE_REASONS, command

ADAPTER = 'sapi4-reviewed-1'
MAX_VOICES = 256
MAX_FILES = 256
MAX_RUNTIME = 256
MAX_OPEN_FILES = 384
MAX_ASSET_BYTES = 2 * 1024**3
MAX_REVIEW_BYTES = 1024 * 1024
GUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')
SHA = re.compile(r'[0-9a-f]{64}')
MODE_TEXT = ('mode_id', 'engine_id', 'name', 'manufacturer', 'product', 'speaker',
             'style', 'dialect', 'language')
MODE_INTS = ('lcid', 'gender', 'age', 'features', 'interfaces', 'engine_features')
REGISTRATIONS = ('d67c0280-c743-11cd-80e5-00aa003e4b50', 'd4623720-e4b9-11cf-8d56-00a0c9034a7e')


def _directory_identity(path):
    info = checked_directory(path).lstat()
    return info.st_dev, info.st_ino


@contextmanager
def _private_stage(prefix, parent=None, *, cleanup_guard=lambda: True):
    """Clean only the private directory created under the admitted original parent."""
    root = checked_directory(tempfile.gettempdir() if parent is None else parent)
    parent_identity = _directory_identity(root)
    stage = Path(tempfile.mkdtemp(prefix=prefix, dir=root))
    identity = _directory_identity(stage)
    primary = None
    try:
        if _directory_identity(root) != parent_identity:
            raise ModelManifestError('The SAPI 4 staging parent changed.')
        yield stage
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            if (_directory_identity(root) == parent_identity
                    and _directory_identity(stage) == identity and cleanup_guard()):
                shutil.rmtree(stage)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as cleanup:
            if primary is None:
                raise
            primary.add_note('The owned SAPI 4 staging directory could not be completely removed.')


def _plain(value, maximum, *, empty=False):
    if (type(value) is not str or len(value) > maximum or '\x00' in value
            or (not empty and not value.strip())):
        raise ModelManifestError('Invalid SAPI 4 review text.')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise ModelManifestError('Invalid SAPI 4 review text.') from exc
    return value


def _integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ModelManifestError('Invalid SAPI 4 review number.')
    return value


def _sha(value):
    if type(value) is not str or not SHA.fullmatch(value):
        raise ModelManifestError('Expected an exact SAPI 4 file SHA-256.')
    return value


def _mode(value):
    if type(value) is not dict or set(value) != set(MODE_TEXT + MODE_INTS):
        raise ModelManifestError('Unexpected SAPI 4 voice descriptor fields.')
    for name in MODE_TEXT:
        _plain(value[name], 261, empty=name in {'manufacturer', 'product', 'speaker', 'style', 'dialect'})
    for name in ('mode_id', 'engine_id'):
        if not GUID.fullmatch(value[name]) or UUID(value[name]).int == 0:
            raise ModelManifestError('Choose a concrete canonical SAPI 4 mode and engine identity.')
    for name in MODE_INTS:
        _integer(value[name], 0, 65535 if name in {'lcid', 'gender', 'age'} else 0xffffffff)
    # LCID is authoritative. Never invent an English fallback for an unknown locale.
    expected = locale.windows_locale.get(value['lcid'])
    if expected is None or expected.replace('_', '-').casefold() != value['language'].casefold():
        raise ModelManifestError('The selected SAPI 4 voice has no matching explicit Windows language.')
    if not value['name'].strip():
        raise ModelManifestError('The selected SAPI 4 voice has no name.')
    return value


def _controls(mode, value):
    if type(value) is not dict:
        raise ModelManifestError('Invalid native SAPI 4 controls.')
    expected = {name for name, flag in (('volume', 2), ('rate', 4), ('pitch', 8))
                if mode['features'] & flag}
    if set(value) != expected:
        raise ModelManifestError('Native SAPI 4 controls differ from the advertised features.')
    for name, number in value.items():
        _integer(number, 0 if name == 'volume' else 1, 65535 if name == 'pitch' else 0xffffffff)
    return value


def _file_record(path, *, cancelled):
    path = local_path(path)
    info = regular_file(path)
    if not 1 <= info.st_size <= MAX_ASSET_BYTES:
        raise ModelManifestError('A SAPI 4 runtime asset exceeds its size budget.')
    return {'path': str(path), 'bytes': info.st_size,
            'sha256': digest_file(path, cancelled=cancelled, max_bytes=MAX_ASSET_BYTES)}


def _records(value, *, limit):
    if type(value) is not list or not 1 <= len(value) <= limit:
        raise ModelManifestError('The reviewed SAPI 4 file inventory is missing or oversized.')
    seen = set()
    for row in value:
        if type(row) is not dict or set(row) != {'path', 'bytes', 'sha256'}:
            raise ModelManifestError('Unexpected SAPI 4 runtime record fields.')
        path_text = _plain(row['path'], 32700)
        if not Path(path_text).is_absolute():
            raise ModelManifestError('SAPI 4 runtime records require absolute local paths.')
        path = local_path(path_text)
        if os.path.normcase(str(path)) != os.path.normcase(path_text):
            raise ModelManifestError('SAPI 4 runtime paths must be canonical.')
        key = os.path.normcase(str(path))
        if key in seen:
            raise ModelManifestError('Duplicate SAPI 4 runtime file.')
        seen.add(key)
        _integer(row['bytes'], 1, MAX_ASSET_BYTES)
        _sha(row['sha256'])
    if sum(row['bytes'] for row in value) > MAX_ASSET_BYTES:
        raise ModelManifestError('The SAPI 4 runtime inventory exceeds its total byte budget.')
    return value


def _includes(records, wanted):
    return any(os.path.normcase(row['path']) == os.path.normcase(wanted['path'])
               and row['bytes'] == wanted['bytes'] and row['sha256'] == wanted['sha256']
               for row in records)


def _registration_records(value):
    if type(value) is not list or len(value) != 2:
        raise ModelManifestError('Both reviewed SAPI 4 COM runtime registrations are required.')
    for row, clsid in zip(value, REGISTRATIONS):
        if type(row) is not dict or set(row) != {'clsid', 'path', 'bytes', 'sha256'} or row['clsid'] != clsid:
            raise ModelManifestError('A SAPI 4 COM class identity changed.')
        _records([{key: item for key, item in row.items() if key != 'clsid'}], limit=1)
    return value


def host32():
    """Use the installed OS host, never a PATH executable or an owner-supplied command."""
    if os.name != 'nt':
        raise EngineUnavailable('SAPI 4 compatibility requires Windows and its 32-bit PowerShell host.')
    import ctypes
    size = 32768
    buffer = ctypes.create_unicode_buffer(size)
    query = ctypes.WinDLL('kernel32', use_last_error=True).GetWindowsDirectoryW
    query.argtypes, query.restype = (ctypes.c_wchar_p, ctypes.c_uint), ctypes.c_uint
    count = query(buffer, size)
    if not 0 < count < size:
        raise EngineUnavailable('The Windows system directory could not be identified.')
    root = local_path(buffer.value)
    # On 64-bit Windows this is unambiguously x86; System32 is used only on x86.
    wow = root / 'SysWOW64' / 'WindowsPowerShell/v1.0/powershell.exe'
    path = wow if wow.is_file() else root / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    path = local_path(path)
    with verified_reader(path) as stream:
        header = stream.read(64)
        if len(header) != 64 or header[:2] != b'MZ':
            raise EngineUnavailable('The fixed SAPI 4 host has no valid PE header.')
        offset = struct.unpack_from('<I', header, 60)[0]
        if not 64 <= offset <= 1024 * 1024:
            raise EngineUnavailable('The fixed SAPI 4 PE header exceeds its bound.')
        stream.seek(offset)
        signature = stream.read(6)
        if len(signature) != 6 or signature[:4] != b'PE\0\0' or struct.unpack_from('<H', signature, 4)[0] != 0x14c:
            raise EngineUnavailable('SAPI 4 requires a real x86 host; no 64-bit substitute is allowed.')
    return path


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ModelManifestError('Duplicate SAPI 4 response field.')
        result[key] = value
    return result


def _call(request, staging, *, cancelled, timeout=300):
    _cancelled(cancelled)
    payload = json.dumps({'protocol': PROTOCOL, **request}, ensure_ascii=True,
                         separators=(',', ':'), allow_nan=False).encode('ascii')
    if len(payload) > MAX_REQUEST_BYTES:
        raise ValueError('The SAPI 4 request exceeds its byte budget.')
    directory = checked_directory(staging)
    source = directory / 'sapi4-worker.cs'
    with source.open('xb') as stream:
        stream.write(CSHARP.encode('utf-8'))
    host = host32()
    # The parent retains the exact source and OS executable against Windows writes/renames.
    with verified_reader(source), verified_reader(host):
        try:
            raw = _run(command(host, source), data=payload, cancelled=cancelled, timeout=_timeout(timeout),
                       env=offline_environment(), cwd=directory, output=request.get('output'))
        except EngineUnavailable as primary:
            failure = directory / 'failure.json'
            try:
                detail, _ = _read_json_snapshot(failure, max_bytes=4096)
            except (OSError, ValueError, RuntimeError):
                raise primary
            if (type(detail) is not dict or set(detail) != {'protocol', 'reason', 'hresult'}
                    or detail['protocol'] != PROTOCOL or type(detail['reason']) is not str
                    or detail['reason'] not in SAFE_REASONS
                    or type(detail['hresult']) is not str or not re.fullmatch('[0-9A-F]{8}', detail['hresult'])):
                raise primary
            raise EngineUnavailable(detail['reason'] + ' HRESULT ' + detail['hresult'] + '.') from primary
    if len(raw) > MAX_REVIEW_BYTES:
        raise EngineUnavailable('The SAPI 4 worker exceeded its response byte budget.')
    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError('Nonfinite JSON.')
        return number

    try:
        reply = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique,
                           parse_float=finite_float,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON.')))
    except (ValueError, RecursionError) as exc:
        raise EngineUnavailable('The SAPI 4 worker returned an invalid response.') from exc
    if (type(reply) is not dict or set(reply) != {'protocol', 'architecture', 'operation', 'result'}
            or reply['protocol'] != PROTOCOL or type(reply['architecture']) is not int
            or reply['architecture'] != 32 or reply['operation'] != request['operation']):
        raise EngineUnavailable('The SAPI 4 worker identity or request binding changed.')
    _cancelled(cancelled)
    return reply['result']


def discover(*, consent=False, cancelled=lambda: False):
    """Explicit local COM discovery, without registration or availability claims."""
    if consent is not True:
        raise ValueError('Review permission to load the installed SAPI 4 providers before discovery.')
    with _private_stage('carr-sapi4-discovery-') as directory:
        result = _call({'operation': 'voices'}, directory, cancelled=cancelled, timeout=60)
    if type(result) is not list or not 1 <= len(result) <= MAX_VOICES:
        raise EngineUnavailable('No installed SAPI 4 Unicode voices were found.')
    seen = set()
    for row in result:
        _mode(row)
        if row['mode_id'] in seen:
            raise EngineUnavailable('The installed SAPI 4 inventory contains a duplicate ModeID.')
        seen.add(row['mode_id'])
    return tuple(result)


def _folder(root, *, cancelled):
    root = checked_directory(root)
    rows, pending, directories, entries_seen, total = [], [root], 0, 0, 0
    while pending:
        _cancelled(cancelled)
        current = pending.pop()
        directories += 1
        if directories > MAX_FILES:
            raise ModelManifestError('The selected voice directory has too many subdirectories.')
        with os.scandir(current) as entries:
            for entry in entries:
                entries_seen += 1
                if entries_seen > 2 * MAX_FILES:
                    raise ModelManifestError('The selected SAPI 4 voice folder exceeds its traversal budget.')
                _cancelled(cancelled)
                info = entry.stat(follow_symlinks=False)
                if entry.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
                    raise ModelManifestError('A selected SAPI 4 voice directory contains a link.')
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    if len(rows) >= MAX_FILES:
                        raise ModelManifestError('Choose the specific installed voice folder, not a system or library root.')
                    total += info.st_size
                    if total > MAX_ASSET_BYTES:
                        raise ModelManifestError('The selected voice folder exceeds its byte budget.')
                    rows.append(_file_record(entry.path, cancelled=cancelled))
                else:
                    raise ModelManifestError('A selected SAPI 4 voice directory contains a special file.')
    if not rows or sum(row['bytes'] for row in rows) > MAX_ASSET_BYTES:
        raise ModelManifestError('The selected SAPI 4 voice inventory is empty or oversized.')
    return sorted(rows, key=lambda row: os.path.normcase(row['path']))


@contextmanager
def _pinned(rows, *, cancelled):
    unique = {}
    for row in rows:
        key = os.path.normcase(row['path'])
        if key in unique and (unique[key]['bytes'], unique[key]['sha256']) != (row['bytes'], row['sha256']):
            raise ModelManifestError('Conflicting SAPI 4 file identities.')
        unique[key] = row
    if len(unique) > MAX_OPEN_FILES:
        raise ModelManifestError('The selected SAPI 4 runtime exceeds its held-file budget.')
    with ExitStack() as held:
        for row in unique.values():
            _cancelled(cancelled)
            stream = held.enter_context(verified_reader(row['path']))
            if os.fstat(stream.fileno()).st_size != row['bytes']:
                raise ModelManifestError('A reviewed SAPI 4 runtime file changed.')
            digest = hashlib.sha256()
            remaining = row['bytes']
            while remaining:
                _cancelled(cancelled)
                block = stream.read(min(1024 * 1024, remaining))
                if not block:
                    raise ModelManifestError('A reviewed SAPI 4 runtime file was truncated.')
                remaining -= len(block)
                digest.update(block)
            if digest.hexdigest() != row['sha256']:
                raise ModelManifestError('A reviewed SAPI 4 runtime file changed.')
        _cancelled(cancelled)
        yield
        _cancelled(cancelled)


def license_review(path):
    """Read only the explicitly selected, bounded local license document."""
    path = local_path(path)
    with verified_reader(path) as stream:
        raw = stream.read(256 * 1024 + 1)
    if not raw or len(raw) > 256 * 1024:
        raise ValueError('Choose a nonempty license text of at most 256 KiB.')
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = raw.decode('utf-16')
    else:
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeError:
            text = raw.decode('cp1252')
    if '\x00' in text:
        raise ValueError('Choose a text license document.')
    return text, {'path': str(path), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def _render_result(result, mode):
    if (type(result) is not dict
            or set(result) != {'complete', 'mode', 'controls', 'runtime', 'registrations'}
            or result['complete'] is not True or _mode(result['mode']) != mode):
        raise EngineUnavailable('SAPI 4 did not confirm the exact selected voice and completed render.')
    _controls(mode, result['controls'])
    _records(result['runtime'], limit=MAX_RUNTIME)
    _registration_records(result['registrations'])
    return result


def _non_silent(path, *, cancelled):
    with verified_reader(path) as stream, wave.open(stream, 'rb') as audio:
        remaining, active = audio.getnframes(), False
        while remaining:
            _cancelled(cancelled)
            count = min(32768, remaining)
            data = audio.readframes(count)
            if len(data) != count * audio.getnchannels() * 2:
                raise ValueError('The SAPI 4 verification WAV was truncated.')
            active = active or any(data)
            remaining -= count
    if not active:
        raise EngineUnavailable('The selected SAPI 4 voice produced only digital silence.')


def prepare_profile(voice_root, license_path, mode, text, destination, *,
                    accepted=False, license_sha256=None, cancelled=lambda: False):
    """Verify one owner-selected installed combination; publish no manifest on failure."""
    if accepted is not True:
        raise ValueError('Explicitly accept terms permitting direct application synthesis and WAV export.')
    _mode(mode)
    _request(text, mode['language'], 0, 0, 1)
    voice_root = checked_directory(voice_root)
    license_record = None
    if license_path is not None:
        _, license_record = license_review(license_path)
        if license_record['sha256'] != _sha(license_sha256):
            raise ModelManifestError('The license changed after review; read and accept its current bytes again.')
    elif license_sha256 is not None:
        raise ModelManifestError('A license digest without a selected document is invalid.')
    inventory = _folder(voice_root, cancelled=cancelled)
    host = _file_record(host32(), cancelled=cancelled)
    destination = local_path(destination, must_exist=False)
    parent_before = checked_directory(destination.parent).lstat()
    origin_parent = (parent_before.st_dev, parent_before.st_ino)
    def unchanged_parent():
        current = checked_directory(destination.parent).lstat()
        if (current.st_dev, current.st_ino) != origin_parent:
            raise ModelManifestError('The SAPI 4 profile publication parent changed.')
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if destination.is_relative_to(voice_root) or voice_root.is_relative_to(destination):
        raise ValueError('Store the local SAPI 4 review separately from the installed voice files.')
    with _pinned(inventory + [host] + ([license_record] if license_record is not None else []), cancelled=cancelled):
        with _private_stage('.sapi4-review-', destination.parent) as directory:
            stage = Path(directory)
            output = stage / 'speech.wav'
            result = _render_result(_call({'operation': 'probe', 'mode': mode, 'text': text,
                'output': str(output), 'controls': {}, 'runtime': None, 'registrations': None,
                'voice_root': str(voice_root)},
                stage, cancelled=cancelled), mode)
            geometry = _wave_info(output, cancelled=cancelled)
            _non_silent(output, cancelled=cancelled)
            if geometry['frames'] / geometry['sample_rate'] > 240:
                raise EngineUnavailable('The SAPI 4 local verification exceeded its duration budget.')
            if _folder(voice_root, cancelled=cancelled) != inventory:
                raise ModelManifestError('The SAPI 4 voice installation changed during verification.')
            runtime = result['runtime']
            if not _includes(runtime, host) or not any(Path(row['path']).is_relative_to(voice_root) for row in runtime):
                raise ModelManifestError('Select the actual voice installation containing an observed engine module.')
            registrations = result['registrations']
            for row in registrations:
                exact = {key: value for key, value in row.items() if key != 'clsid'}
                if not any((os.path.normcase(item['path']), item['bytes'], item['sha256']) ==
                           (os.path.normcase(exact['path']), exact['bytes'], exact['sha256']) for item in runtime):
                    raise ModelManifestError('The SAPI 4 COM runtime was not present in the observed module inventory.')
            first_wav_sha256 = digest_file(output, cancelled=cancelled)
            with _pinned(runtime, cancelled=cancelled):
                # Exercise the production admission route in a new process while all
                # observed runtime and selected voice bytes remain held against writes.
                with _private_stage('.sapi4-admitted-', destination.parent) as verified:
                    final_output = Path(verified) / 'speech.wav'
                    final = _render_result(_call({'operation': 'render', 'mode': mode, 'text': text,
                        'output': str(final_output), 'controls': result['controls'],
                        'runtime': runtime, 'registrations': registrations, 'voice_root': str(voice_root)},
                        verified, cancelled=cancelled), mode)
                    if (final['controls'] != result['controls'] or final['registrations'] != registrations
                            or any(not _includes(runtime, item) for item in final['runtime'])):
                        raise ModelManifestError('The admitted SAPI 4 render changed its reviewed runtime.')
                    final_geometry = _wave_info(final_output, cancelled=cancelled)
                    _non_silent(final_output, cancelled=cancelled)
                    if final_geometry['frames'] / final_geometry['sample_rate'] > 240:
                        raise EngineUnavailable('The admitted SAPI 4 verification exceeded its duration budget.')
                    receipt = {'schema': 1, 'adapter': ADAPTER, 'worker_sha256': SOURCE_SHA256,
                        'architecture': 32, 'mode': mode, 'controls': result['controls'],
                        'voice_root': str(voice_root), 'voice_files': inventory, 'runtime': runtime,
                        'registrations': registrations, 'license': license_record,
                        'direct_use_accepted': True, 'probe': {
                            'text_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(),
                            'discovery_wav_sha256': first_wav_sha256,
                            'wav_sha256': digest_file(final_output, cancelled=cancelled), **final_geometry}}
                    encoded = _json(receipt)
                    if len(encoded) > MAX_REVIEW_BYTES:
                        raise ModelManifestError('The SAPI 4 review exceeds its byte budget.')
    # Stop, held-file checks and worker family cleanup have all settled before publication.
    _cancelled(cancelled)
    revision = hashlib.sha256(encoded).hexdigest()
    manifest = {'schema_version': 1, 'engine': 'sapi4', 'model_id': mode['name'],
        'revision': revision, 'license': 'Owner-reviewed installed SAPI 4 voice; see verification.json',
        'files': {'verification.json': revision},
        'settings': {'verification': 'verification.json', 'adapter': ADAPTER},
        'license_accepted': True, 'trusted_weights': True}
    unchanged_parent()
    destination.mkdir()
    parent = destination.lstat()
    parent_identity = (parent.st_dev, parent.st_ino)
    owned = []
    try:
        for name, data in (('verification.json', encoded), ('local-model.json', _json(manifest))):
            _cancelled(cancelled)
            unchanged_parent()
            current = checked_directory(destination).lstat()
            if (current.st_dev, current.st_ino) != parent_identity:
                raise ModelManifestError('The SAPI 4 review directory changed.')
            target = destination / name
            with target.open('xb') as stream:
                identity = os.fstat(stream.fileno())
                owned.append((target, (identity.st_dev, identity.st_ino)))
                stream.write(data)
        path = destination / 'local-model.json'
        review_profile(LocalModelManifest.load(path, engine='sapi4'), cancelled=cancelled)
        _cancelled(cancelled)
        unchanged_parent()
        final_directory = checked_directory(destination).lstat()
        if (final_directory.st_dev, final_directory.st_ino) != parent_identity:
            raise ModelManifestError('The SAPI 4 review directory changed before completion.')
        return path
    except BaseException as primary:
        for target, owner in reversed(owned):
            _finish_owned_stage(target, owner, parent_identity, primary)
        try:
            current = checked_directory(destination).lstat()
            if (current.st_dev, current.st_ino) == parent_identity:
                destination.rmdir()  # Never removes a substituted or nonempty directory.
        except (OSError, ValueError):
            pass
        raise

def _json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                       allow_nan=False) + '\n').encode('utf-8')


def _receipt(manifest):
    if manifest.engine != 'sapi4' or manifest.settings != {'verification': 'verification.json', 'adapter': ADAPTER}:
        raise ModelManifestError('Unsupported local SAPI 4 registration.')
    if not manifest.license_accepted or not manifest.trusted_weights:
        raise ModelManifestError('Review the exact installed SAPI 4 voice and its direct-use license first.')
    if tuple(name for name, _ in manifest.files) != ('verification.json',):
        raise ModelManifestError('A SAPI 4 profile contains unexpected executable or asset declarations.')
    row, receipt_sha = _read_json_snapshot(manifest.asset('verification.json'), max_bytes=MAX_REVIEW_BYTES)
    if receipt_sha != dict(manifest.files)['verification.json']:
        raise ModelManifestError('The SAPI 4 verification receipt changed after manifest admission.')
    fields = {'schema', 'adapter', 'worker_sha256', 'architecture', 'mode', 'controls',
              'voice_root', 'voice_files', 'runtime', 'registrations', 'license', 'direct_use_accepted', 'probe'}
    if (type(row) is not dict or set(row) != fields or type(row['schema']) is not int or row['schema'] != 1
            or row['adapter'] != ADAPTER or row['worker_sha256'] != SOURCE_SHA256
            or type(row['architecture']) is not int or row['architecture'] != 32
            or row['direct_use_accepted'] is not True):
        raise ModelManifestError('The SAPI 4 local verification is missing, stale or incompatible.')
    mode = _mode(row['mode'])
    _controls(mode, row['controls'])
    _records(row['runtime'], limit=MAX_RUNTIME)
    _records(row['voice_files'], limit=MAX_FILES)
    if row['license'] is not None:
        _records([row['license']], limit=1)
    _registration_records(row['registrations'])
    root = checked_directory(row['voice_root'])
    runtime_keys = {(os.path.normcase(item['path']), item['bytes'], item['sha256']) for item in row['runtime']}
    if not any(Path(item['path']).is_relative_to(root) for item in row['runtime']):
        raise ModelManifestError('The SAPI 4 review has no observed module in its voice installation.')
    if any((os.path.normcase(item['path']), item['bytes'], item['sha256']) not in runtime_keys
           for item in row['registrations']):
        raise ModelManifestError('A SAPI 4 COM registration is outside its pinned runtime inventory.')
    if any(not Path(item['path']).is_relative_to(root) for item in row['voice_files']):
        raise ModelManifestError('A SAPI 4 asset is outside its reviewed voice installation.')
    probe = row['probe']
    if type(probe) is not dict or set(probe) != {'text_sha256', 'discovery_wav_sha256', 'wav_sha256', 'frames', 'sample_rate', 'channels', 'sample_width'}:
        raise ModelManifestError('A real local PCM verification receipt is required.')
    _sha(probe['text_sha256'])
    _sha(probe['discovery_wav_sha256'])
    _sha(probe['wav_sha256'])
    _integer(probe['sample_rate'], 8000, 192000)
    _integer(probe['channels'], 1, 2)
    _integer(probe['frames'], 1, 240 * probe['sample_rate'])
    if type(probe['sample_width']) is not int or probe['sample_width'] != 2:
        raise ModelManifestError('The local SAPI 4 verification must produce PCM16.')
    if (manifest.revision != dict(manifest.files)['verification.json'] or manifest.model_id != mode['name']):
        raise ModelManifestError('The SAPI 4 model identity differs from its verified voice.')
    return row


@contextmanager
def admitted(manifest, *, cancelled):
    _cancelled(cancelled)
    manifest.verify(require_complete=True, cancelled=cancelled)
    row = _receipt(manifest)
    if not _same_registrations(_current_registrations(cancelled=cancelled), row['registrations']):
        raise ModelManifestError('A reviewed SAPI 4 COM registration changed; verify this combination again.')
    host = _file_record(host32(), cancelled=cancelled)
    if not _includes(row['runtime'], host):
        raise ModelManifestError('The reviewed SAPI 4 x86 host changed; verify this combination again.')
    inventory = _folder(row['voice_root'], cancelled=cancelled)
    if inventory != row['voice_files']:
        raise ModelManifestError('The reviewed SAPI 4 voice installation changed.')
    if manifest.root.is_relative_to(Path(row['voice_root'])) or Path(row['voice_root']).is_relative_to(manifest.root):
        raise ModelManifestError('The SAPI 4 review and voice installation must be separate.')
    manifest_record = _file_record(manifest.path, cancelled=cancelled)
    receipt_record = _file_record(manifest.asset('verification.json'), cancelled=cancelled)
    if (manifest_record['sha256'] != manifest.manifest_sha256
            or receipt_record['sha256'] != dict(manifest.files)['verification.json']):
        raise ModelManifestError('The SAPI 4 approval changed before its files were pinned.')
    with _pinned(row['runtime'] + row['voice_files'] + [manifest_record, receipt_record] +
                 ([row['license']] if row['license'] is not None else []),
                 cancelled=cancelled):
        yield row
        if _folder(row['voice_root'], cancelled=cancelled) != row['voice_files']:
            raise ModelManifestError('The SAPI 4 voice installation changed during use.')
        if not _same_registrations(_current_registrations(cancelled=cancelled), row['registrations']):
            raise ModelManifestError('A SAPI 4 COM registration changed during use.')
        LocalModelManifest.load(manifest.path, engine='sapi4', expected_sha256=manifest.manifest_sha256)


def _current_registrations(*, cancelled):
    """Read only the two fixed effective x86 COM server paths; do not load COM."""
    if os.name != 'nt':
        raise EngineUnavailable('SAPI 4 registration review requires Windows.')
    import winreg
    rows = []
    for clsid in REGISTRATIONS:
        _cancelled(cancelled)
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, 'CLSID\\{' + clsid + '}\\InprocServer32',
                            0, winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as key:
            value, kind = winreg.QueryValueEx(key, '')
        if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) or type(value) is not str:
            raise ModelManifestError('The effective SAPI 4 COM server path is invalid.')
        value = winreg.ExpandEnvironmentStrings(value)
        if value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        if not Path(value).is_absolute():
            raise ModelManifestError('The effective SAPI 4 COM server path must be absolute.')
        rows.append({'clsid': clsid, **_file_record(value, cancelled=cancelled)})
    return rows


def _same_registrations(actual, expected):
    return (len(actual) == len(expected) and all(
        left['clsid'] == right['clsid'] and os.path.normcase(left['path']) == os.path.normcase(right['path'])
        and left['bytes'] == right['bytes'] and left['sha256'] == right['sha256']
        for left, right in zip(actual, expected)))


def review_profile(manifest, *, cancelled=lambda: False):
    with admitted(manifest, cancelled=cancelled) as row:
        return row


class SAPI4Engine:
    id = 'sapi4'
    max_segment_chars = 1500

    def __init__(self, manifest, *, timeout=300):
        self.manifest = LocalModelManifest.load(manifest, engine=self.id)
        self.timeout = _timeout(timeout)

    def _voice(self, row, voice):
        expected = self.id + ':' + row['mode']['mode_id']
        if voice != expected:
            raise EngineUnavailable('Choose this explicitly verified SAPI 4 ModeID. No substitute was used.')
        return expected

    def voices(self, *, cancelled=lambda: False):
        with admitted(self.manifest, cancelled=cancelled) as row:
            mode = row['mode']
            return (Voice(self.id + ':' + mode['mode_id'], mode['name'], (mode['language'],), self.id,
                          controls=tuple(sorted(row['controls'])), license=self.manifest.license,
                          revision=self.manifest.revision),)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        with admitted(self.manifest, cancelled=cancelled) as row:
            self._voice(row, voice)
            return {**self.manifest.cache_identity(), 'adapter': ADAPTER, 'voice': voice,
                    'mode_id': row['mode']['mode_id'], 'engine_id': row['mode']['engine_id'],
                    'lcid': row['mode']['lcid'], 'architecture': 32,
                    'worker_sha256': SOURCE_SHA256, 'verification_sha256': self.manifest.revision}

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1,
                   cancelled=lambda: False):
        _request(text, language, rate, pitch, volume)
        target = _output(output)
        parent_identity = _directory_identity(target.parent)
        pcm_identity = None
        def owned_pcm():
            if pcm_identity is None:
                return True
            try:
                return _replacement_identity(regular_file(temporary)) == pcm_identity
            except FileNotFoundError:
                return True  # A successful publication moved the owned PCM out.
            except (OSError, ValueError):
                return False
        with _private_stage('.sapi4-', target.parent, cleanup_guard=owned_pcm) as stage:
            stage_identity = _directory_identity(stage)
            temporary = stage / 'speech.wav'
            def unchanged_paths():
                _cancelled(cancelled)
                if (_directory_identity(target.parent) != parent_identity
                        or _directory_identity(stage) != stage_identity):
                    raise ModelManifestError('The SAPI 4 output publication directory changed.')
            unchanged_paths()
            with admitted(self.manifest, cancelled=cancelled) as row:
                self._voice(row, voice)
                actual_language = row['mode']['language'].lower().replace('_', '-')
                selected_language = language.lower().replace('_', '-')
                if selected_language not in {actual_language, actual_language.split('-')[0]}:
                    raise EngineUnavailable('The selected SAPI 4 voice does not advertise this language.')
                controls = dict(row['controls'])
                for name, value, neutral in (('rate', rate, 0), ('pitch', pitch, 0), ('volume', volume, 1)):
                    if name not in controls and value != neutral:
                        raise EngineUnavailable('This SAPI 4 voice does not support the requested ' + name + '.')
                if 'rate' in controls:
                    controls['rate'] = round(controls['rate'] * 2 ** (rate / 10))
                if 'pitch' in controls:
                    controls['pitch'] = round(controls['pitch'] * 2 ** (pitch / 12))
                if 'volume' in controls:
                    channel = round(65535 * volume)
                    controls['volume'] = channel | (channel << 16)
                _controls(row['mode'], controls)
                result = _render_result(_call({'operation': 'render', 'mode': row['mode'],
                    'text': text, 'output': str(temporary), 'controls': controls,
                    'runtime': row['runtime'], 'registrations': row['registrations'], 'voice_root': row['voice_root']},
                    stage, cancelled=cancelled, timeout=self.timeout), row['mode'])
                if (result['controls'] != controls or result['registrations'] != row['registrations']
                        or any(not _includes(row['runtime'], item) for item in result['runtime'])):
                    raise EngineUnavailable('SAPI 4 changed the reviewed runtime or requested native controls.')
                unchanged_paths()
                pcm_identity = _replacement_identity(regular_file(temporary))
                _wave_info(temporary, cancelled=cancelled)
                if _replacement_identity(regular_file(temporary)) != pcm_identity:
                    raise ModelManifestError('The verified SAPI 4 PCM changed.')
            # Source admission and Stop settle before the existing owned no-replace commit.
            unchanged_paths()
            publish_noreplace(temporary, target, cancelled=unchanged_paths,
                              expected_stage_identity=pcm_identity,
                              expected_parent_identity=parent_identity)
        return target
