"""Compose checked library backups with explicit, offline snapshot transport.

The transport never opens a live database. A portable checkpoint is an immutable
backup, not a live shared SQLite file. Restoring creates a separate data folder;
publishing requires the locally remembered history to agree with the vault.
An optional pure content cancellation query keeps final media validation
responsive without moving ordinary operation observers into its content fence.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..data_paths import guard_data_directory
from ..ingest.writer_guard import _regular_if_present
from ..library_backup import create_backup, restore_backup
from ..native_file_metadata import stream_change_time
from .archive import (INVENTORY, cancelled_check, hash_file, local_path, pack_directory,
                      read_json, unpack_archive, write_json, _open_regular, _verified_blocks,
                      _identity, _scan_tree, _verify_packed_tree)


STATE = 'portable-sync-state.json'
TOKEN = re.compile(r'[0-9a-f]{64}\Z')


class SyncConflict(ValueError):
    """Local and portable history differ; neither side was overwritten."""


class SyncPublishedError(RuntimeError):
    """A checkpoint exists, but local history completion was not confirmed."""
    def __init__(self, receipt):
        super().__init__('Checkpoint published; local history completion could not be confirmed.')
        self.receipt = receipt


class SyncRestoredError(RuntimeError):
    """A verified library exists, but finalization needs explicit review."""
    def __init__(self, destination, token, *, durability_confirmed=False):
        super().__init__('Library restored; final durability or staging cleanup could not be confirmed.')
        self.destination = str(destination)
        self.token = token
        self.durability_confirmed = durability_confirmed


def _token(value):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise ValueError('Enter the complete 64-character transfer code kept by the publishing device.')
    return value


def _message(callback, text):
    if callback is not None:
        callback(text)


def _atomic_json(path, value):
    path = local_path(path)
    _regular_if_present(path)
    temporary = path.with_name('.' + path.name + '-' + uuid4().hex)
    try:
        checksum = write_json(temporary, value)
        _regular_if_present(path)
        os.replace(temporary, path)
        if os.name != 'nt':
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        return checksum
    finally:
        temporary.unlink(missing_ok=True)


def _label(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 200
            or any(ord(ch) < 32 or 127 <= ord(ch) < 160 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)):
        raise ValueError('Use a checkpoint label of 1 to 200 printable characters.')
    return value.strip()


def _transfer_metadata(unpacked):
    if {p.name for p in unpacked.iterdir()} != {INVENTORY, 'backup'}:
        raise ValueError('Unexpected portable checkpoint contents.')
    metadata = read_json(unpacked / INVENTORY)
    if (type(metadata) is not dict or set(metadata) != {'kind', 'version', 'family_id', 'backup_checksum', 'label', 'created_at'}
            or metadata['kind'] != 'carr-portable-backup'
            or type(metadata['version']) is not int or metadata['version'] != 1
            or not isinstance(metadata['family_id'], str)
            or not re.fullmatch(r'[0-9a-f]{32}', metadata['family_id'])):
        raise ValueError('Unsupported portable library metadata.')
    _token(metadata['backup_checksum'])
    _label(metadata['label'])
    if not isinstance(metadata['created_at'], str) or len(metadata['created_at']) > 64:
        raise ValueError('Invalid portable checkpoint timestamp.')
    try:
        if datetime.fromisoformat(metadata['created_at']).tzinfo is None:
            raise ValueError('Missing checkpoint timezone.')
    except ValueError as exc:
        raise ValueError('Invalid portable checkpoint timestamp.') from exc
    return metadata


def _copy_verified_tree(source, destination, cancelled):
    """Copy a privately verified restore and retain source-byte identities.

    The receiving filesystem is read back before the service publishes the
    copied library; a successful write/flush alone is not that verification.
    """
    cancelled_check(cancelled)
    source = local_path(source, exists=True, directory=True)
    destination = local_path(destination)
    if destination.is_relative_to(source):
        raise ValueError('The restored stage must be outside its source directory.')
    cancelled_check(cancelled)
    destination.mkdir(mode=0o700)
    directories, native_pins = set(), {}
    def unreadable(error):
        raise error
    for directory, subdirs, names in os.walk(source, followlinks=False, onerror=unreadable):
        cancelled_check(cancelled)
        directory = local_path(directory, exists=True, directory=True)
        relative = directory.relative_to(source)
        for name in subdirs:
            cancelled_check(cancelled)
            local_path(directory / name, exists=True, directory=True)
            (destination / relative / name).mkdir(mode=0o700)
            directories.add((relative / name).as_posix())
        for name in names:
            cancelled_check(cancelled)
            source_file = directory / name
            incoming, before = _open_regular(source_file)
            target = destination / relative / name
            digest = sha256()
            with incoming, target.open('xb') as outgoing:
                os.chmod(target, 0o600)
                for block in _verified_blocks(source_file, incoming, before, cancelled):
                    digest.update(block)
                    outgoing.write(block)
                outgoing.flush()
                os.fsync(outgoing.fileno())
            # Reopen after closing the writer: Windows can finalize last-write
            # metadata on close. The expected digest still comes from source.
            copied, admitted = _open_regular(target)
            with copied:
                native_pins[target] = (_identity(admitted), stream_change_time(copied),
                                       digest.hexdigest())
            cancelled_check(cancelled)
        if os.name != 'nt':
            fd = os.open(destination / relative, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    cancelled_check(cancelled)
    return directories, native_pins


def _verify_restored_copy(destination, directories, native_pins, cancelled):
    """Reuse bounded archive readback for the final library, without its envelope."""
    root_identity, entries, _, _ = _scan_tree(destination, cancelled, require_inventory=False)
    if ({relative for relative, _, is_directory, _ in entries if is_directory} != directories
            or {path for _, path, is_directory, _ in entries if not is_directory} != set(native_pins)):
        raise ValueError('The copied library contents changed before publication.')
    # A restored data folder has no outer carr-transfer.json. Its namespace and
    # exact bytes come from the verified copy, including the new local history.
    _verify_packed_tree(destination, root_identity, entries, native_pins, cancelled,
                        require_inventory=False)


def _pending_exists(job, cancelled):
    """Retain incomplete legacy preparations without accepting their bytes."""
    cancelled_check(cancelled)
    try:
        job.lstat()
    except FileNotFoundError:
        return False
    local_path(job, exists=True, directory=True)
    try:
        (job / 'ready.json').lstat()
    except FileNotFoundError:
        # Older releases created the final cache directory before its receipt.
        # Preserve these uncertain bytes, but don't let them block a new retry.
        from .vault import _publish_directory
        cancelled_check(cancelled)
        quarantine = job.with_name('.incomplete-' + job.name + '-' + uuid4().hex)
        _publish_directory(job, quarantine)
        cancelled_check(cancelled)
        return False
    return True  # A present receipt must pass the normal strict validation.


def _prepare_pending_transfer(job, transient, backup, transfer, identity, password, cancelled, on_status):
    """Publish an inert, complete local cache only after its receipt is durable."""
    from .vault import _publish_directory, _sync_directory
    cancelled_check(cancelled)
    stage = transient / 'pending-transfer'
    stage.mkdir(mode=0o700)
    payload = stage / 'payload'
    payload.mkdir(mode=0o700)
    source = transient / 'source'
    source.mkdir(mode=0o700)
    os.rename(backup, source / 'backup')
    write_json(source / INVENTORY, transfer)
    archive = transient / 'prepared.zip'
    archive_info = pack_directory(source, archive, cancelled=cancelled, on_status=on_status)
    if password is not None:
        from .crypto import encrypt_file
        _message(on_status, 'Encrypting the checkpoint in private local staging.')
        encrypt_file(archive, payload / 'snapshot.carr', password, cancelled=cancelled)
    else:
        os.rename(archive, payload / 'snapshot.zip')
    content = payload / ('snapshot.carr' if password is not None else 'snapshot.zip')
    write_json(stage / 'ready.json', {'identity': identity, 'backup_checksum': transfer['backup_checksum'],
        'encrypted': password is not None, 'archive_sha256': archive_info['sha256'],
        'payload_sha256': hash_file(content, cancelled=cancelled)})
    _sync_directory(payload)
    _sync_directory(stage)
    cancelled_check(cancelled)
    # The outer TemporaryDirectory owns only the still-private stage. If the
    # rename commits but its parent flush fails, the complete cache survives.
    _publish_directory(stage, job)


class SyncService:
    def __init__(self, app):
        self.app = app
        self.root = local_path(app.root, exists=True, directory=True)
        self.database = local_path(app.database, exists=True)
        self._root_identity = (self.root.stat().st_dev, self.root.stat().st_ino)
        self._database_identity = (self.database.stat().st_dev, self.database.stat().st_ino)
        if self.database.parent != self.root:
            raise ValueError('The library database is outside its data folder.')
        self.state_path = self.root / STATE
        self.cache_root = self.root.parent / ('.carr-portable-' + sha256(str(self.root).encode()).hexdigest()[:20])

    def _bound(self):
        if (Path(self.app.root).absolute() != self.root
                or Path(self.app.database).absolute() != self.database):
            raise ValueError('The library data folder changed. Reopen Portable snapshots.')
        local_path(self.root, exists=True, directory=True)
        local_path(self.database, exists=True)
        if ((self.root.stat().st_dev, self.root.stat().st_ino) != self._root_identity
                or (self.database.stat().st_dev, self.database.stat().st_ino) != self._database_identity):
            raise ValueError('The library data folder was replaced. Reopen Portable snapshots.')

    def _vault_path(self, folder):
        path = local_path(guard_data_directory(folder, purpose='portable snapshot'))
        if (path.is_relative_to(self.root) or self.root.is_relative_to(path)
                or path.is_relative_to(self.cache_root) or self.cache_root.is_relative_to(path)):
            raise ValueError('Choose a portable folder separate from the live library and its private staging.')
        return path

    def _state(self):
        self._bound()
        if not os.path.lexists(self.state_path):
            return {'kind': 'carr-portable-state', 'version': 1, 'family_id': uuid4().hex, 'vaults': {}}
        value = read_json(self.state_path)
        if (type(value) is not dict or set(value) != {'kind', 'version', 'family_id', 'vaults'}
                or value['kind'] != 'carr-portable-state' or type(value['version']) is not int or value['version'] != 1
                or not isinstance(value['family_id'], str) or not re.fullmatch(r'[0-9a-f]{32}', value['family_id'])
                or type(value['vaults']) is not dict or len(value['vaults']) > 4096):
            raise ValueError('Invalid portable-snapshot history. Existing data was not changed.')
        for key, record in value['vaults'].items():
            _token(key)
            if (type(record) is not dict or set(record) != {'head', 'label'}
                    or not isinstance(record['label'], str)):
                raise ValueError('Invalid portable-snapshot history entry.')
            _token(record['head'])
            _label(record['label'])
        return value

    @contextmanager
    def _operation(self):
        self._bound()
        from filelock import FileLock, Timeout
        lock_path = self.root / '.carr-portable.lock'
        _regular_if_present(lock_path, empty=True)
        lock = FileLock(lock_path, mode=0o600)
        try:
            lock.acquire(timeout=0)
        except Timeout as exc:
            raise RuntimeError('Another portable-snapshot operation is using this library.') from exc
        try:
            self._bound()
            yield
        finally:
            lock.release()

    def _cache(self):
        local_path(self.cache_root)
        if not os.path.lexists(self.cache_root):
            self.cache_root.mkdir(mode=0o700)
        return local_path(self.cache_root, exists=True, directory=True)

    @staticmethod
    def _vault_key(path):
        return sha256(os.fsencode(path)).hexdigest()

    def list(self, folder):
        from .vault import Vault
        self._bound()
        path = self._vault_path(folder)
        try:
            local_path(path, exists=True, directory=True)
        except FileNotFoundError:
            return []
        if not any(path.iterdir()):
            return []  # A read never initializes the chosen empty folder.
        vault = Vault.open_existing(path)
        head = vault.head()
        result = []
        for receipt in vault.list_snapshots():
            result.append({'id': receipt.snapshot_id, 'parent': receipt.parent,
                'label': receipt.label, 'created_at': receipt.created_at,
                'files': receipt.file_count, 'bytes': receipt.total_bytes,
                'head': receipt.snapshot_id == head, 'encrypted': None})
        return sorted(result, key=lambda row: (row['created_at'], row['id']), reverse=True)

    def publish(self, folder, label, expected_head, password=None, *,
                cancelled=lambda: False, content_cancelled=None, on_status=None):
        from .vault import Vault
        label = _label(label)
        if expected_head is not None:
            _token(expected_head)
        if password is not None and (not isinstance(password, str) or not password):
            raise ValueError('An encryption password cannot be empty.')
        result = None
        try:
            with self._operation():
                path = self._vault_path(folder)
                key = self._vault_key(path)
                state = self._state()
                remembered = state['vaults'].get(key, {}).get('head')
                vault = Vault(path)
                actual = vault.head()
                if actual != expected_head:
                    raise SyncConflict('The portable folder changed. Refresh and review it before publishing.')
                if actual != remembered:
                    raise SyncConflict('This device has a different checkpoint history. Restore the reviewed checkpoint to a new folder, or publish to a separate empty portable folder.')
                # Establish the local identity before external publication. No key or
                # password is persisted. An interrupted upload reuses verified chunks.
                _atomic_json(self.state_path, state)
                cancelled_check(cancelled)
                _message(on_status, 'Creating a checked backup of all libraries in this data folder.')
                cache = self._cache()
                with TemporaryDirectory(prefix='prepare-', dir=cache) as transient:
                    transient = Path(transient)
                    backup = transient / 'backup'
                    checksum = create_backup(self.app, backup, cancelled=cancelled,
                                             content_cancelled=content_cancelled)
                    cancelled_check(cancelled)
                    identity = sha256(json.dumps([key, checksum, label, expected_head,
                        password is not None], ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
                    job = cache / identity
                    payload = job / 'payload'
                    ready = job / 'ready.json'
                    if _pending_exists(job, cancelled):
                        metadata = read_json(ready)
                        if (type(metadata) is not dict or set(metadata) != {'identity', 'backup_checksum', 'encrypted', 'archive_sha256', 'payload_sha256'}
                                or metadata.get('backup_checksum') != checksum
                                or metadata.get('encrypted') is not (password is not None)
                                or metadata.get('identity') != identity):
                            raise ValueError('The pending transfer cache is inconsistent. No checkpoint was published.')
                        content = local_path(payload / ('snapshot.carr' if password is not None else 'snapshot.zip'), exists=True)
                        if {p.name for p in payload.iterdir()} != {content.name}:
                            raise ValueError('Unexpected pending transfer contents.')
                        _token(metadata['payload_sha256']); _token(metadata['archive_sha256'])
                        if hash_file(content, cancelled=cancelled) != metadata['payload_sha256']:
                            raise ValueError('The prepared transfer changed. No checkpoint was published.')
                        if password is not None:
                            from .crypto import decrypt_file
                            _message(on_status, 'Authenticating the existing encrypted transfer before resuming.')
                            decrypt_file(content, transient / 'resume-check.zip', password, cancelled=cancelled)
                            if hash_file(transient / 'resume-check.zip', cancelled=cancelled) != metadata['archive_sha256']:
                                raise ValueError('The cached encrypted transfer does not match its prepared backup.')
                        archive = transient / 'resume-check.zip' if password is not None else content
                        cached = unpack_archive(archive, transient / 'resume-unpacked', cancelled=cancelled)
                        transfer = _transfer_metadata(cached)
                        if (transfer['backup_checksum'] != checksum or transfer['family_id'] != state['family_id']
                                or transfer['label'] != label):
                            raise ValueError('The pending transfer belongs to different library contents or history.')
                        restore_backup(cached / 'backup', transient / 'resume-verified', checksum,
                                       cancelled=cancelled, content_cancelled=content_cancelled)
                        cancelled_check(cancelled)
                    else:
                        transfer = {'kind': 'carr-portable-backup', 'version': 1,
                            'family_id': state['family_id'], 'backup_checksum': checksum,
                            'label': label, 'created_at': datetime.now(timezone.utc).isoformat()}
                        _prepare_pending_transfer(job, transient, backup, transfer, identity,
                                                  password, cancelled, on_status)
                # Finish private preparation cleanup before the externally visible
                # commit. Its failure must not hide a published transfer code.
                cancelled_check(cancelled)
                def progress(value):
                    _message(on_status, f'Publishing checkpoint: {value.bytes_completed} of {value.total_bytes} bytes; {value.chunks_reused} verified chunks reused.')
                receipt = vault.publish(payload, expected_head=expected_head,
                    label='Encrypted checkpoint' if password is not None else label,
                    cancelled=cancelled, on_progress=progress)
                result = {'id': receipt.snapshot_id, 'token': receipt.transfer_token,
                    'head': receipt.snapshot_id, 'encrypted': password is not None,
                    'files': receipt.file_count, 'bytes': receipt.total_bytes,
                    'durability_confirmed': receipt.durability_confirmed,
                    'lock_cleanup_pending': receipt.lock_cleanup_pending, 'history_saved': False,
                    'scope': 'All libraries in this data folder'}
                state['vaults'][key] = {'head': receipt.snapshot_id, 'label': label}
                try:
                    _atomic_json(self.state_path, state)
                    result['history_saved'] = True
                except (OSError, ValueError) as exc:
                    raise SyncPublishedError(result) from exc
                # No user callback or cancellation check follows publication.
                # Cleanup is best effort; the immutable receipt remains authoritative.
                cleanup_pending = False
                try:
                    shutil.rmtree(job)
                except OSError:
                    cleanup_pending = True
                warnings = []
                if not receipt.durability_confirmed:
                    warnings.append('Snapshot files and history are visible, but final storage durability was not confirmed. Keep the transfer code and verify the checkpoint before relying on it.')
                if receipt.lock_cleanup_pending:
                    warnings.append('The snapshot writer lock needs cleanup before another publication.')
                if cleanup_pending:
                    warnings.append('Private transfer cache cleanup is pending.')
                result.update(status='complete' if receipt.durability_confirmed and not receipt.lock_cleanup_pending else 'attention',
                    cleanup_pending=cleanup_pending, warnings=warnings,
                    message=' '.join(['Checkpoint published and local history saved. Keep the transfer code separately from the portable folder.', *warnings]))
                return result
        except OSError:
            if result is None:
                raise
            result.update(status='attention', operation_cleanup_pending=True,
                message='Checkpoint published; local history or operation-lock cleanup needs review. Keep its transfer code.')
            result.setdefault('warnings', []).append(result['message'])
            return result

    @contextmanager
    def _opened(self, folder, token, password, cancelled, on_status, *,
                pending_destination=None, content_cancelled=None):
        from .vault import Vault, VaultMaterializedError
        self._bound()
        token = _token(token)
        path = self._vault_path(folder)
        with TemporaryDirectory(prefix='read-', dir=self._cache()) as transient:
            transient = Path(transient)
            vault = Vault.open_existing(path)
            materialized = transient / 'payload'
            try:
                vault.materialize(token, materialized, expected_token=token, cancelled=cancelled)
            except VaultMaterializedError as exc:
                # This is private staging, never the user's restored library.
                # Continue only for the exact committed tree and retained token;
                # decryption and canonical backup validation still run below.
                if exc.destination != materialized or exc.transfer_token != token:
                    raise
                local_path(materialized, exists=True, directory=True)
            children = {entry.name for entry in materialized.iterdir()}
            encrypted = children == {'snapshot.carr'}
            if encrypted:
                if password is None:
                    raise ValueError('This checkpoint is encrypted. Enter its password for this operation.')
                from .crypto import decrypt_file
                _message(on_status, 'Authenticating and decrypting the selected checkpoint locally.')
                archive = transient / 'checked.zip'
                decrypt_file(materialized / 'snapshot.carr', archive, password, cancelled=cancelled)
            elif children == {'snapshot.zip'}:
                if password is not None:
                    raise ValueError('This checkpoint is not encrypted. No password was used.')
                archive = materialized / 'snapshot.zip'
            else:
                raise ValueError('This is not a supported portable library checkpoint.')
            unpacked = unpack_archive(archive, transient / 'unpacked', cancelled=cancelled, on_status=on_status)
            metadata = _transfer_metadata(unpacked)
            cancelled_check(cancelled)
            _message(on_status, 'Verifying database, originals, citations and backup identities.')
            verified = transient / 'verified-library'
            # Inspect uses the private verification root; a real restore binds
            # pending jobs to the chosen final root before staging is removed.
            options = {} if pending_destination is None else {'_pending_destination': pending_destination}
            restore_backup(unpacked / 'backup', verified,
                           expected_manifest_sha256=metadata['backup_checksum'], cancelled=cancelled,
                           content_cancelled=content_cancelled, **options)
            cancelled_check(cancelled)
            manifest = read_json(unpacked / 'backup' / 'manifest.json', max_bytes=8 * 1024 * 1024)
            # Read only the validated staging database, never the live library.
            with closing(sqlite3.connect((verified / 'library.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
                db.execute('PRAGMA trusted_schema=OFF')
                libraries = [str(row[0]) for row in db.execute('SELECT name FROM workspace_meta ORDER BY workspace')]
            warnings = []
            if manifest.get('version', 0) <= 2:
                warnings.append('This source backup format includes registered libraries and originals. Reading bookmarks, pending imports and optional studio state require their separate exports.')
            warnings.append('Only registered data and explicitly supported sidecars are included. External files, API credentials and unsupported project state require separate recovery arrangements.')
            if not manifest.get('generated_audio_included', False):
                warnings.append('Generated audio is not included in this library checkpoint. Keep the Audio Studio project backup and finished exports separately.')
            file_count = total_bytes = 0
            for item in verified.rglob('*'):
                cancelled_check(cancelled)
                if item.is_file():
                    file_count += 1
                    total_bytes += item.stat().st_size
            summary = {'id': token, 'token': token, 'encrypted': encrypted,
                'scope': 'All libraries in the published data folder', 'libraries': libraries,
                'schema_version': manifest['schema_version'], 'files': file_count,
                'bytes': total_bytes,
                'backup_checksum': metadata['backup_checksum'], 'warnings': warnings,
                'restore_mode': 'new-folder-only', 'verified': True, 'label': metadata['label']}
            yield verified, metadata, summary

    def inspect(self, folder, token, password=None, *, cancelled=lambda: False,
                content_cancelled=None, on_status=None):
        with self._operation(), self._opened(folder, token, password, cancelled, on_status,
                                            content_cancelled=content_cancelled) as (_, _, result):
            return result

    def preview_merge(self, sources, *, passwords=None, cancelled=lambda: False,
                      content_cancelled=None, on_status=None):
        """Verify two snapshots and preview their keep-both collection."""
        from .collection import preview_merge
        return preview_merge(self, sources, passwords=passwords, cancelled=cancelled,
                             content_cancelled=content_cancelled, on_status=on_status)

    def merge_snapshots(self, review, new_destination, *, keep_both=False, passwords=None,
                        cancelled=lambda: False, content_cancelled=None, on_status=None):
        """Publish complete separately usable histories in one new collection."""
        from .collection import merge_snapshots
        return merge_snapshots(self, review, new_destination, keep_both=keep_both,
                               passwords=passwords, cancelled=cancelled,
                               content_cancelled=content_cancelled, on_status=on_status)

    def restore(self, folder, token, new_destination, password=None, *,
                cancelled=lambda: False, content_cancelled=None, on_status=None):
        published, durable = False, False
        try:
            with self._operation():
                destination = local_path(guard_data_directory(new_destination, purpose='restored library'))
                vault_path = self._vault_path(folder)
                for source in (self.root, self.cache_root, vault_path):
                    if destination.is_relative_to(source) or source.is_relative_to(destination):
                        raise ValueError('Restore to a separate new directory outside the live library and portable folder.')
                if os.path.lexists(destination):
                    raise FileExistsError('The restore destination already exists. Choose a new directory.')
                local_path(destination.parent, exists=True, directory=True)
                from .vault import _publish_directory
                def committed():
                    nonlocal published
                    published = True
                try:
                    with TemporaryDirectory(prefix='.carr-portable-restore-', dir=destination.parent) as staging:
                        prepared = Path(staging) / 'library'
                        with self._opened(folder, token, password, cancelled, on_status,
                                          pending_destination=destination,
                                          content_cancelled=content_cancelled) as (verified, metadata, _):
                            cancelled_check(cancelled)
                            _message(on_status, 'Restoring the checked checkpoint to the new data folder.')
                            cancelled_check(cancelled)
                            state = {'kind': 'carr-portable-state', 'version': 1,
                                'family_id': metadata['family_id'],
                                'vaults': {self._vault_key(vault_path): {'head': token, 'label': metadata['label']}}}
                            directories, native_pins = _copy_verified_tree(verified, prepared, cancelled)
                            history = prepared / STATE
                            history_checksum = _atomic_json(history, state)
                            stream, before = _open_regular(history)
                            with stream:
                                native_pins[history] = (_identity(before), stream_change_time(stream),
                                                        history_checksum)
                        # Authenticated staging is closed before the commit. The
                        # internal observer records rename success before fsync.
                        _verify_restored_copy(prepared, directories, native_pins, cancelled)
                        _publish_directory(prepared, destination, _committed=committed)
                        durable = True
                except Exception as exc:
                    if published:
                        raise SyncRestoredError(destination, token, durability_confirmed=durable) from exc
                    raise
                return {'id': token, 'token': token, 'destination': str(destination),
                        'verified': True, 'durability_confirmed': True, 'status': 'complete',
                        'message': 'Checkpoint restored to a separate folder. Open that library folder when ready.'}
        except OSError as exc:
            if published:
                raise SyncRestoredError(destination, token, durability_confirmed=durable) from exc
            raise
