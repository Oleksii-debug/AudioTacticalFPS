"""Protected two-file exchange of consented reference profiles, never runtimes."""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import os
import stat
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, BadZipFile, ZipFile

from ..native_file_metadata import stream_change_time
from ..sync import archive, crypto
from .jobs import file_identity, publish_new, verified_reader
from .voice_profiles import (MAX_REFERENCE_BYTES, MAX_STATE_BYTES, VoiceProfileStore,
    _cancel, _regular, validate_catalog, validate_version)

MAX_PACKAGE_BYTES = MAX_REFERENCE_BYTES + MAX_STATE_BYTES + 1024**2
PACKAGE_KIND = 'carr-managed-voice-reference/1'


def _store(value):
    if not isinstance(value, VoiceProfileStore):
        raise TypeError('Use the current managed voice reference store.')
    value._root()
    return value


def _destination(store, value):
    path = archive.local_path(value)
    if path.is_relative_to(store.library_root):
        raise ValueError('Export protected voice profiles outside private library storage.')
    archive.local_path(path.parent, exists=True, directory=True)
    if path.exists():
        raise FileExistsError('The protected voice profile destination already exists.')
    return path


def export_profile(store, identity, new_destination, passphrase, *, expected_revision,
                   confirm_export, cancelled=lambda: False, on_progress=None):
    _cancel(cancelled)
    store = _store(store)
    if confirm_export is not True:
        raise ValueError('Explicitly approve this protected reference export.')
    destination = _destination(store, new_destination)
    if on_progress is not None and not callable(on_progress):
        raise ValueError('Invalid protected reference progress callback.')
    result = None
    try:
        with store.writer(create=False, cancelled=cancelled):
            before = store._expected(expected_revision)
            profile = before.profile(identity)
            if profile['state'] != 'prepared':
                raise ValueError('Revoked or deleted voice profiles cannot be exported for new use.')
            row = profile['versions'][-1]
            if row['consent']['protected_export'] is not True:
                raise ValueError('This reference has no explicit protected-export permission.')
            reference = store._verified_version(row, cancelled)
            with TemporaryDirectory(prefix='.voice-transfer-', dir=store.library_root.parent) as temporary:
                root = Path(temporary)
                payload = root / 'payload'
                payload.mkdir(mode=0o700)
                publish_new(reference.path, payload / 'reference.wav', cancelled=cancelled,
                            expected_identity=reference.identity)
                if archive.hash_file(payload / 'reference.wav', cancelled=cancelled) != reference.sha256:
                    raise ValueError('The export reference differs from its reviewed bytes.')
                metadata_sha = archive.write_json(payload / archive.INVENTORY,
                    dict(kind=PACKAGE_KIND, profile_id=identity, version=row))
                packed = root / 'profile.zip'
                packed_receipt = archive.pack_directory(payload, packed, cancelled=cancelled)
                packed_info = _regular(packed)
                if not 0 < packed_info.st_size <= MAX_PACKAGE_BYTES:
                    raise ValueError('The protected reference package exceeds its byte allowance.')
                packed_identity = file_identity(packed_info)
                with verified_reader(packed, expected_identity=packed_identity) as stream:
                    native_before = stream_change_time(stream)
                    if _package_digest(stream, packed_info.st_size, cancelled) != packed_receipt['sha256']:
                        raise ValueError('The reference package changed after archiving.')
                    with _checked_package_zip(stream, packed_info.st_size, cancelled) as zipped:
                        for filename, expected, expected_size in (
                                (archive.INVENTORY, metadata_sha, None),
                                ('reference.wav', reference.sha256, reference.size_bytes)):
                            member = zipped.getinfo(filename)
                            if expected_size is not None and member.file_size != expected_size:
                                raise ValueError('The archived reference size differs from its reviewed bytes.')
                            with zipped.open(member) as incoming:
                                if _package_digest(incoming, member.file_size, cancelled) != expected:
                                    raise ValueError('The archived voice package differs from its reviewed bytes.')
                    _check_package(packed, stream, packed_info, native_before)
                    if store.snapshot().sha256 != before.sha256:
                        raise ValueError('The voice profile changed during export preparation.')
                    _cancel(cancelled)

                    def guarded_progress(done, total):
                        if total != packed_info.st_size:
                            raise ValueError('The reference package size changed before encryption.')
                        _check_package(packed, stream, packed_info, native_before)
                        if on_progress is not None:
                            on_progress(done, total)
                        _check_package(packed, stream, packed_info, native_before)

                    receipt = crypto.encrypt_file(packed, destination, passphrase,
                        cancelled=cancelled, on_progress=guarded_progress)
                    # A returned encryption receipt wins over a later stop or
                    # private staging cleanup/identity observation after commit.
                    result = dict(state='exported', path=str(receipt.path),
                        sha256=receipt.sha256, size_bytes=receipt.size,
                        encrypted=True, profile_id=identity, version=row['version'],
                        activation_included=False, cloning='NOT_CONFIGURED', cleanup_warning=None)
    except (OSError, RuntimeError, ValueError) as exc:
        if result is None:
            raise
        result['cleanup_warning'] = type(exc).__name__
    return result


def _package_digest(stream, size, cancelled):
    digest = sha256()
    remaining = size
    while remaining:
        _cancel(cancelled)
        block = stream.read(min(archive.CHUNK, remaining))
        if not block:
            raise ValueError('The reference package was truncated.')
        digest.update(block)
        remaining -= len(block)
    if stream.read(1):
        raise ValueError('The reference package grew during verification.')
    _cancel(cancelled)
    return digest.hexdigest()


def _check_package(source, stream, before, native_before):
    expected = file_identity(before)
    if (stream_change_time(stream) != native_before
            or file_identity(os.fstat(stream.fileno())) != expected
            or file_identity(_regular(source)) != expected):
        raise ValueError('The reference package changed during inspection or extraction.')


@contextmanager
def _checked_package_zip(stream, size, cancelled):
    stream.seek(0)
    try:
        count = archive._preflight(stream, size, cancelled)
        if count != 2:
            raise ValueError('A voice package contains exactly metadata and one reference WAV.')
        with ZipFile(stream, 'r') as zipped:
            entries = zipped.infolist()
            if (len(entries) != 2 or {row.orig_filename for row in entries} != {archive.INVENTORY, 'reference.wav'}
                    or any(row.is_dir() for row in entries)):
                raise ValueError('A voice package contains unsupported files or directories.')
            for row in entries:
                _cancel(cancelled)
                limit = MAX_STATE_BYTES if row.orig_filename == archive.INVENTORY else MAX_REFERENCE_BYTES
                if (not 0 < row.file_size <= limit or row.compress_type != ZIP_STORED
                        or row.compress_size != row.file_size or row.flag_bits & 1
                        or row.filename != row.orig_filename
                        or stat.S_IFMT(row.external_attr >> 16) not in (0, stat.S_IFREG)):
                    raise ValueError('A voice package member exceeds its typed allowance or uses an unsupported format.')
            yield zipped
    except (BadZipFile, struct.error) as exc:
        raise ValueError('Invalid or damaged protected reference package.') from exc


def _package(source, destination, cancelled, *, expected_size, expected_sha256):
    """Verify the authenticated ZIP and extract the same admitted descriptor."""
    _cancel(cancelled)
    target = archive.local_path(destination)
    if os.path.lexists(target):
        raise FileExistsError('Snapshot unpack directory already exists.')
    stream, before = archive._open_regular(source)
    try:
        with stream:
            if not 0 < before.st_size <= MAX_PACKAGE_BYTES or before.st_size != expected_size:
                raise ValueError('The reference package exceeds its byte allowance or changed after decryption.')
            native_before = stream_change_time(stream)
            if _package_digest(stream, before.st_size, cancelled) != expected_sha256:
                raise ValueError('The reference package changed after decryption.')
            _check_package(source, stream, before, native_before)
            with _checked_package_zip(stream, before.st_size, cancelled):
                pass
            _cancel(cancelled)
            _check_package(source, stream, before, native_before)
            stream.seek(0)
            payload = archive._unpack_open(stream, before, 2, target, cancelled, None)
            _check_package(source, stream, before, native_before)
            _cancel(cancelled)
            return payload
    except (BadZipFile, RuntimeError, struct.error) as exc:
        raise ValueError('Invalid or damaged protected reference package.') from exc


def import_profile(store, source, passphrase, *, expected_revision,
                   cancelled=lambda: False, on_progress=None):
    _cancel(cancelled)
    store = _store(store)
    source = archive.local_path(source, exists=True)
    source_info = _regular(source)
    if source_info.st_size > crypto._serialized_size(MAX_PACKAGE_BYTES):
        raise ValueError('The protected reference package exceeds its byte allowance.')
    source_identity = file_identity(source_info)
    if on_progress is not None and not callable(on_progress):
        raise ValueError('Invalid protected reference progress callback.')

    def bounded_progress(done, total):
        if total > MAX_PACKAGE_BYTES:
            raise ValueError('The decrypted reference package exceeds its byte allowance.')
        if on_progress is not None:
            on_progress(done, total)
    result = None
    try:
        with store.writer(cancelled=cancelled):
            before = store._expected(expected_revision)
            with TemporaryDirectory(prefix='.voice-transfer-', dir=store.library_root.parent) as temporary:
                root = Path(temporary)
                packed = root / 'profile.zip'
                with verified_reader(source, expected_identity=source_identity):
                    receipt = crypto.decrypt_file(source, packed, passphrase,
                        cancelled=cancelled, on_progress=bounded_progress)
                payload = _package(packed, root / 'payload', cancelled,
                    expected_size=receipt.plaintext_size, expected_sha256=receipt.sha256)
                _cancel(cancelled)
                value = archive.read_json(payload / archive.INVENTORY, max_bytes=MAX_STATE_BYTES)
                if (type(value) is not dict or set(value) != {'kind', 'profile_id', 'version'}
                        or value['kind'] != PACKAGE_KIND):
                    raise ValueError('Unsupported protected voice reference package.')
                row = validate_version(value['version'])
                if row['consent']['protected_export'] is not True:
                    raise ValueError('This reference has no explicit protected-export permission.')
                profile = dict(id=value['profile_id'], state='prepared', versions=[row],
                    last_version=row['version'], revocation=None, pending_delete=[])
                profiles = [*deepcopy(before.profiles), profile]
                if any(item['id'] == profile['id'] for item in before.profiles):
                    raise ValueError('This identity already exists; import cannot overwrite or undo revocation.')
                validate_catalog(dict(kind='managed-voice-references', schema=1,
                    revision=before.revision + 1, profiles=profiles))
                if any(item['state'] != 'deleted'
                       and item['versions'][-1]['name'].casefold() == row['name'].casefold()
                       for item in before.profiles):
                    raise ValueError('A different managed profile already uses that name.')
                incoming = store.inspect_reference(payload / 'reference.wav', cancelled=cancelled)
                ref = row['reference']
                if (incoming.sha256 != ref['sha256'] or incoming.size_bytes != ref['size_bytes']
                        or incoming.audio != row['audio']):
                    raise ValueError('The protected reference differs from its passive metadata.')
                store.reserve_reference(incoming.size_bytes, cancelled=cancelled)
                target, published = store.root / ref['filename'], False
                try:
                    publish_new(incoming.path, target, cancelled=cancelled, expected_identity=incoming.identity)
                    published = True
                    store._verified_version(row, cancelled)
                    bindings = store._bindings()
                    if profile['id'] in bindings:
                        del bindings[profile['id']]
                        store._save_bindings(bindings)
                    _cancel(cancelled)
                    saved = store._save(before, profiles)
                except BaseException:
                    try:
                        retained = any(version['reference']['filename'] == ref['filename']
                            for item in store.snapshot().profiles for version in item['versions'])
                        if published and not retained and archive.hash_file(target) == ref['sha256']:
                            target.unlink()
                    except (OSError, ValueError, RuntimeError):
                        pass
                    raise
                result = dict(state='saved', profile=saved.profile(profile['id']), revision=saved.revision,
                    local_binding='REVIEW_REQUIRED', cloning='NOT_CONFIGURED', cleanup_warning=None)
    except OSError as exc:
        if result is None:
            raise
        result['cleanup_warning'] = type(exc).__name__
    return result
