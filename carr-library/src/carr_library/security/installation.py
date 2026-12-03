"""Stage authenticated bundles and replace only an idle program directory.

The existing library backup and installer verifier remain authoritative. The
host supplies an idle lease that prevents new jobs for the whole transaction.
No source file, library root, model directory or prior output is retargeted.
Failed/crashed activation retains the previous installation and backup.
"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass
import hashlib
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import tempfile
import time
from typing import Protocol
import unicodedata
import uuid
import zipfile

from ._files import TrustError, atomic_write, component, directory, file_info, json_bytes, json_value, locked, read_bytes, sync_directory
from .anchors import Anchor, AnchorStore
from .updates import Release, UpdatePolicy, VerifiedPackage, _cancel, relative_path, require_verified_package


class BundleAdapter(Protocol):
    def verify(self, root: Path) -> str | None: ...
    def prepare(self, root: Path, release: Release) -> None: ...
    def activate(self, root: Path, release: Release) -> None: ...
    def health(self, root: Path, release: Release) -> bool: ...


@dataclass(frozen=True)
class CandidatePreparation:
    """Bounded proof of a trusted local extension of an authenticated core.

    Only explicitly configured adapters may prepare a candidate. The original
    target receipt remains unchanged, and the transaction separately captures
    the actual derived manifest before any installed directory moves.
    """
    core_manifest: bytes
    binding: bytes


def verify_package(package: VerifiedPackage):
    """Verify exact receipt-bound bytes without exposing a mutable pathname."""
    require_verified_package(package)
    with _verified_snapshot(package, Path(package.path).parent, lambda: False):
        pass


@contextmanager
def _verified_snapshot(package, parent, cancelled):
    require_verified_package(package)
    _cancel(cancelled)
    info = file_info(package.path)
    if info.st_size != package.release.length:
        raise TrustError('The reviewed update package length changed.')
    parent = directory(parent)
    if shutil.disk_usage(parent).free < info.st_size + 16 * 1024**2:
        raise TrustError('Not enough free space to verify the update package.')
    with tempfile.TemporaryFile(dir=parent) as snapshot:
        descriptor = os.open(package.path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(descriptor, 'rb') as source:
            opened = os.fstat(source.fileno())
            if (opened.st_dev, opened.st_ino, opened.st_size) != (info.st_dev, info.st_ino, info.st_size):
                raise TrustError('The reviewed update package changed while opening.')
            digest, count = hashlib.sha256(), 0
            while block := source.read(65536):
                _cancel(cancelled)
                count += len(block)
                if count > package.release.length:
                    raise TrustError('The reviewed update package length changed.')
                snapshot.write(block)
                digest.update(block)
        _cancel(cancelled)
        if count != package.release.length or digest.hexdigest() != package.release.sha256:
            raise TrustError('The reviewed update package checksum changed.')
        # Only the anonymous private snapshot is used below. A path replacement
        # or in-place rewrite of the downloaded file cannot substitute bytes.
        snapshot.flush()
        snapshot.seek(0)
        yield snapshot


def _central_budget(stream, max_files, *, cancelled=lambda: False):
    """Bound the central directory before ZipFile allocates its entry objects.

    CPython's bounded EOCD/ZIP64 reader locates the directory. Fixed central
    headers are scanned without constructing ZipInfo objects or reading data.
    Only ordinary, single-volume ZIPs are supported by this update transport.
    """
    _cancel(cancelled)
    end = zipfile._EndRecData(stream)
    if (end is None or end[zipfile._ECD_DISK_NUMBER] != 0
            or end[zipfile._ECD_DISK_START] != 0
            or not 1 <= end[zipfile._ECD_ENTRIES_TOTAL] <= max_files
            or end[zipfile._ECD_ENTRIES_THIS_DISK] != end[zipfile._ECD_ENTRIES_TOTAL]
            or not 0 < end[zipfile._ECD_SIZE] <= 16 * 1024**2):
        raise TrustError('Update archive central directory exceeds its entry budget or format policy.')
    offset, size = end[zipfile._ECD_OFFSET], end[zipfile._ECD_SIZE]
    if offset < 0 or offset + size > end[zipfile._ECD_LOCATION]:
        raise TrustError('Invalid update archive central directory bounds.')
    stream.seek(offset)
    count = 0
    while stream.tell() < offset + size:
        _cancel(cancelled)
        header = stream.read(zipfile.sizeCentralDir)
        if len(header) != zipfile.sizeCentralDir:
            raise TrustError('Truncated update archive central directory.')
        fields = struct.unpack(zipfile.structCentralDir, header)
        if fields[zipfile._CD_SIGNATURE] != zipfile.stringCentralDir:
            raise TrustError('Invalid update archive central directory record.')
        count += 1
        if count > max_files or fields[zipfile._CD_FILENAME_LENGTH] > 4096:
            raise TrustError('Update archive central directory exceeds its entry budget.')
        following = (fields[zipfile._CD_FILENAME_LENGTH] + fields[zipfile._CD_EXTRA_FIELD_LENGTH]
                     + fields[zipfile._CD_COMMENT_LENGTH])
        if stream.tell() + following > offset + size:
            raise TrustError('Truncated update archive central directory fields.')
        stream.seek(following, 1)
    _cancel(cancelled)
    if stream.tell() != offset + size or count != end[zipfile._ECD_ENTRIES_TOTAL]:
        raise TrustError('Update archive central directory count mismatch.')


def _path_key(parts):
    # Compare canonical Unicode aliases without rewriting authenticated names.
    return unicodedata.normalize('NFC', '/'.join(parts)).casefold()


def unpack(package, destination, policy, *, cancelled=lambda: False):
    """Bounded extraction of a TUF-verified ZIP into a new local directory."""
    require_verified_package(package)
    if not 0 < package.release.length <= policy.max_package_bytes:
        raise TrustError('Update target exceeds the download budget.')
    destination = Path(destination).absolute()
    directory(destination.parent)
    component(destination.name)
    if os.path.lexists(destination):
        raise FileExistsError('Update staging must use a new directory.')
    with _verified_snapshot(package, destination.parent, cancelled) as snapshot:
        _central_budget(snapshot, policy.max_files, cancelled=cancelled)
        with zipfile.ZipFile(snapshot) as archive:
            infos = archive.infolist()
            if not 1 <= len(infos) <= policy.max_files:
                raise TrustError('Update archive exceeds its entry budget.')
            seen, directories, spellings, total = set(), set(), {}, 0
            members = []
            for info in infos:
                _cancel(cancelled)
                # ZipInfo may silently truncate NULs or normalize separators.
                # A signed member must retain its exact original name.
                if info.orig_filename != info.filename:
                    raise TrustError('Update archive contains a normalized or truncated member name.')
                if info.is_dir() and (info.file_size != 0 or info.CRC != 0):
                    raise TrustError('Update archive directory contains unexpected data.')
                name = info.filename[:-1] if info.is_dir() else info.filename
                parts = relative_path(name)
                for end in range(1, len(parts) + 1):
                    spelling = '/'.join(parts[:end])
                    prior = spellings.setdefault(_path_key(parts[:end]), spelling)
                    if prior != spelling:
                        raise TrustError('Update archive aliases a directory or file spelling.')
                key = _path_key(parts)
                if key in seen:
                    raise TrustError('Update archive contains duplicate or aliased paths.')
                seen.add(key)
                kind = stat.S_IFMT(info.external_attr >> 16)
                if (info.flag_bits & 1 or kind not in (0, stat.S_IFREG, stat.S_IFDIR)
                        or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        or (kind == stat.S_IFDIR) != info.is_dir() and kind != 0):
                    raise TrustError('Update archive contains an encrypted, linked or unsupported entry.')
                if parts[0].casefold() == '.venv':
                    raise TrustError('A bundle cannot inject an already installed environment.')
                for end in range(1, len(parts)):
                    directories.add(_path_key(parts[:end]))
                if info.is_dir():
                    directories.add(key)
                total += info.file_size
                if info.file_size < 0 or total > policy.max_unpacked_bytes:
                    raise TrustError('Update archive exceeds its unpacked-byte budget.')
                members.append((info, parts))
            files = {_path_key(parts) for info, parts in members if not info.is_dir()}
            if files & directories:
                raise TrustError('Update archive aliases a file with a directory.')
            if shutil.disk_usage(destination.parent).free < total + 16 * 1024**2:
                raise TrustError('Not enough free space to stage the update.')
            _cancel(cancelled)
            destination.mkdir(mode=0o700)
            # Never publish this partial directory as the current application.
            for info, parts in members:
                _cancel(cancelled)
                output = destination.joinpath(*parts)
                directory(output.parent, create=True)
                if info.is_dir():
                    output.mkdir(exist_ok=True)
                    continue
                written = 0
                with archive.open(info) as source, output.open('xb') as target:
                    while block := source.read(65536):
                        _cancel(cancelled)
                        written += len(block)
                        if written > info.file_size:
                            raise TrustError('Update member exceeded its declared length.')
                        target.write(block)
                    if written != info.file_size:
                        raise TrustError('Update member length mismatch.')
                    target.flush()
                    os.fsync(target.fileno())
            sync_directory(destination)
    _cancel(cancelled)
    return destination


class WindowsBundleAdapter:
    """Use the installed, reviewed packaging verifier and signed bundle installer.

    verify_bundle is packaging/install_windows.py:verify from the trusted host
    installation, not code imported from the proposed bundle during preview.
    Actual Windows release/installer acceptance is a separate native gate.
    """
    def __init__(self, verify_bundle, *, bootstrap_python: Path | None = None, timeout=900):
        if not 1 <= timeout <= 1800:
            raise TrustError('Invalid installer timeout.')
        self.verify_bundle = verify_bundle
        self.bootstrap_python = Path(bootstrap_python) if bootstrap_python is not None else None
        self.timeout = timeout

    @staticmethod
    def _require_portable(root):
        root = Path(root)
        if root.name.casefold() == 'app' and os.path.lexists(root.parent / 'managed-install.ini'):
            raise TrustError('This managed installation requires its reviewed setup/maintenance procedure. '
                             'A program-only update cannot replace installer ownership receipts.')

    def verify(self, root):
        self._require_portable(root)
        root = directory(root)
        path = root / 'bundle-manifest.json'
        raw = read_bytes(path, 16 * 1024**2)
        self.verify_bundle(root, manifest_bytes=raw)
        if read_bytes(path, 16 * 1024**2) != raw:
            raise TrustError('Bundle manifest changed during verification.')
        return hashlib.sha256(raw).hexdigest()

    def _verify_release(self, root, release):
        # Bind the trusted verifier to the same bounded manifest snapshot whose
        # source identity we compare with the authenticated TUF target metadata.
        raw = read_bytes(root / 'bundle-manifest.json', 16 * 1024**2)
        manifest = json_value(raw, maximum=16 * 1024**2)
        if type(manifest) is not dict or manifest.get('source_commit') != release.source_commit:
            raise TrustError('The bundle source commit differs from the signed release.')
        self.verify_bundle(root, manifest_bytes=raw)
        # The refresh producer also includes its existing exact-wheel receipt.
        # Standard bundles need no additional provenance schema here.
        proof_path = root / 'application-source.json'
        files = manifest['files']
        if os.path.lexists(proof_path) or 'application-source.json' in files:
            proof_raw = read_bytes(proof_path, 16384)
            if hashlib.sha256(proof_raw).hexdigest() != files.get('application-source.json'):
                raise TrustError('The application source receipt is outside the verified inventory.')
            proof = json_value(proof_raw, maximum=16384)
            wheels = [digest for name, digest in files.items()
                      if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]
            if (type(proof) is not dict or proof.get('source_commit') != release.source_commit
                    or proof.get('project_name') != 'universal-research-library'
                    or proof.get('project_version') != release.version
                    or len(wheels) != 1 or proof.get('wheel_sha256') != wheels[0]):
                raise TrustError('The application source receipt differs from the signed release or wheel.')

    @staticmethod
    def _environment():
        env = {key: value for key, value in os.environ.items()
               if not key.upper().startswith(('PYTHON', 'PIP_'))}
        env.update(PIP_NO_INDEX='1', PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
        return env

    def _run_owned(self, command, *, root, timeout):
        from ..audio.capture_process import run_process, wait_for_cleanup
        from ..audio.capture_types import AudioBudget, AudioCleanupPending, AudioError
        try:
            return run_process([str(value) for value in command], cwd=root,
                env=self._environment(), owned_tree=True, allow_failure=True,
                budget=AudioBudget(timeout=timeout, max_log_bytes=4 * 1024**2)).returncode
        except AudioCleanupPending as error:
            # The external maintenance worker retains its idle and installation
            # leases while native shutdown is uncertain. Rolling the directory
            # back before the owned child stops could retarget a live installer.
            # This wait occurs off the desktop thread, with the owner still
            # retrying its bounded native cleanup. There is no success fallback.
            wait_for_cleanup(error)
            raise TrustError('The installer needed deferred native cleanup. The update was not accepted.') from None
        except (AudioError, OSError, subprocess.SubprocessError):
            raise TrustError('The owned installer could not complete within its selected limits.') from None

    def prepare(self, root, release):
        self._require_portable(root)
        if os.name != 'nt':
            raise TrustError('The production bundle installer requires native Windows.')
        self._verify_release(root, release)
        python = root / 'runtime' / 'python.exe'
        if not python.is_file():
            python = self.bootstrap_python
        if python is None:
            raise TrustError('No reviewed installation Python is available.')
        file_info(python)
        if os.path.lexists(root / '.venv'):
            raise TrustError('A staged update cannot contain an existing virtual environment.')

    def activate(self, root, release):
        # The existing installer embeds absolute venv/runtime paths. Build the
        # environment only at its final path, while the host holds its idle
        # lease and A is retained for rollback. A running UI must use an owner
        # restart helper outside the program directory to call this method.
        self.prepare(root, release)
        python = root / 'runtime' / 'python.exe'
        if not python.is_file():
            python = self.bootstrap_python
        status = self._run_owned([python, '-I', '-B', '-X', 'utf8', root / 'install_windows.py'],
                                 root=root, timeout=self.timeout)
        if status or not (root / '.venv' / '.installation-complete').is_file():
            raise TrustError('The offline installer did not complete. The installed application is unchanged.')

    def health(self, root, release):
        python = root / '.venv' / 'Scripts' / 'python.exe'
        file_info(python)
        self._verify_release(root, release)
        status = self._run_owned([python, '-I', '-B', '-X', 'utf8', '-m', 'carr_library', '--self-test'],
                                 root=root, timeout=min(180, self.timeout))
        if status:
            return False
        identity = self._run_owned([python, '-I', '-B', '-X', 'utf8', '-c',
            "from importlib.metadata import version; import sys; sys.exit(version('universal-research-library') != sys.argv[1])",
            release.version], root=root, timeout=min(60, self.timeout))
        return identity == 0


class UpdateTransaction:
    def __init__(self, app, installed, work, policy: UpdatePolicy,
                 anchor: AnchorStore, adapter: BundleAdapter, *, idle_lease, clock=time.time):
        self.app = app
        self.installed = Path(installed).absolute()
        directory(self.installed.parent)
        component(self.installed.name)
        if os.path.lexists(self.installed):
            directory(self.installed)
        self.work = directory(work, create=True)
        self.policy, self.anchor, self.adapter = policy, anchor, adapter
        self.idle_lease, self.clock = idle_lease, clock
        for first, second in ((self.installed, app.root), (self.work, app.root), (self.work, self.installed)):
            if first.is_relative_to(second) or second.is_relative_to(first):
                raise TrustError('Program, update workspace and research data must be separate directories.')
        if self.work.stat().st_dev != self.installed.parent.stat().st_dev:
            raise TrustError('Update workspace must share the program filesystem for atomic activation.')
        self.journal = self.work / 'activation.json'
        if not self.installed.exists() and not self.journal.exists():
            raise TrustError('The installed program is absent and no update recovery journal exists.')

    def _write(self, record, phase):
        record['phase'] = phase
        atomic_write(self.journal, json_bytes(record))
        self._note_phase(record)

    def _note_phase(self, record):
        observer = getattr(self.adapter, 'note_phase', None)
        if observer is not None:
            observer(self.installed, self.journal, record)

    def _maintenance(self):
        lease = getattr(self.adapter, 'maintenance_lease', None)
        return nullcontext() if lease is None else lease(self.installed, self.journal)

    def _record(self):
        value = json_value(read_bytes(self.journal, 16384), maximum=16384)
        keys = {'version', 'phase', 'program', 'data', 'transaction', 'stage', 'previous', 'failed',
                'backup', 'backup_sha256', 'before', 'release'}
        if (type(value) is not dict or type(value.get('version')) is not int
                or value['version'] not in (1, 2, 3)):
            raise TrustError('Unsupported update recovery journal.')
        if value['version'] in (2, 3):
            keys.update(('previous_manifest_sha256', 'candidate_manifest_sha256'))
        if value['version'] == 3:
            keys.update(('core_manifest_sha256', 'native_binding_sha256'))
        if set(value) != keys:
            raise TrustError('Unsupported update recovery journal.')
        if value['version'] in (2, 3):
            digests = ['previous_manifest_sha256', 'candidate_manifest_sha256']
            if value['version'] == 3:
                digests.extend(('core_manifest_sha256', 'native_binding_sha256'))
            for name in digests:
                digest = value[name]
                if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                    raise TrustError('Invalid captured bundle manifest digest.')
        if value['phase'] not in ('prepared', 'old-moved', 'new-active', 'health-checked', 'complete', 'rolled-back'):
            raise TrustError('Invalid update recovery phase.')
        if value['program'] != str(self.installed) or value['data'] != str(self.app.root):
            raise TrustError('Update recovery belongs to a different program or data root.')
        token = value['transaction']
        if not isinstance(token, str) or len(token) != 32 or any(c not in '0123456789abcdef' for c in token):
            raise TrustError('Invalid update transaction identity.')
        expected = {'stage': 'stage-' + token, 'previous': '.carr-previous-' + token,
                    'failed': 'failed-' + token, 'backup': 'backup-' + token}
        if any(value[key] != name for key, name in expected.items()):
            raise TrustError('Update recovery paths do not match their transaction.')
        before = Anchor.decode(json_bytes(value['before']))
        if not isinstance(value['release'], dict) or set(value['release']) != set(Release.__dataclass_fields__):
            raise TrustError('Invalid update release checkpoint.')
        release = Release(**value['release'])
        if (release.product, release.channel, release.data_schema) != (
                self.policy.product, self.policy.channel, self.policy.data_schema):
            raise TrustError('Update recovery product, channel or schema does not match.')
        if type(release.build) is not int or release.build <= before.sequence:
            raise TrustError('Invalid update recovery build.')
        if (type(release.data_schema) is not int or type(release.length) is not int
                or not 0 < release.length <= self.policy.max_package_bytes):
            raise TrustError('Invalid update recovery schema or package length.')
        for digest in (release.sha256, value['backup_sha256']):
            if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                raise TrustError('Invalid update recovery digest.')
        return value, before, release

    def _paths(self, record):
        return (self.work / record['stage'], self.installed.parent / record['previous'],
                self.work / record['failed'])

    def _proof_paths(self, record):
        # Names are derived only from the validated transaction identity. A
        # recovery record never supplies arbitrary metadata or native paths.
        return (self.work / ('core-manifest-' + record['transaction'] + '.json'),
                self.work / ('native-binding-' + record['transaction'] + '.json'))

    def _capture_preparation(self, root, record, preparation, original):
        if (type(preparation) is not CandidatePreparation
                or type(preparation.core_manifest) is not bytes
                or type(preparation.binding) is not bytes
                or not 0 < len(preparation.core_manifest) <= 16 * 1024**2
                or not 0 < len(preparation.binding) <= 16384
                or preparation.core_manifest != original):
            raise TrustError('Local preparation changed the authenticated core identity.')
        record.update(version=3,
            core_manifest_sha256=hashlib.sha256(original).hexdigest(),
            native_binding_sha256=hashlib.sha256(preparation.binding).hexdigest())
        self._check_binding(root, record, original, preparation.binding)
        for path, raw in zip(self._proof_paths(record), (original, preparation.binding)):
            if os.path.lexists(path):
                raise TrustError('Local update proof unexpectedly exists.')
            atomic_write(path, raw)

    def _check_binding(self, root, record, core_raw, binding_raw):
        if (hashlib.sha256(core_raw).hexdigest() != record['core_manifest_sha256']
                or hashlib.sha256(binding_raw).hexdigest() != record['native_binding_sha256']):
            raise TrustError('The captured local update proof changed.')
        binding = json_value(binding_raw, maximum=16384)
        if (type(binding) is not dict
                or binding.get('core_manifest_sha256') != record['core_manifest_sha256']
                or binding.get('derived_manifest_sha256') != record['candidate_manifest_sha256']
                or binding.get('source_commit') != record['release']['source_commit']):
            raise TrustError('The local update proof differs from the signed release or captured manifests.')
        verifier = getattr(self.adapter, 'verify_binding', None)
        if not callable(verifier):
            raise TrustError('This update requires its trusted local preparation verifier.')
        verifier(root, core_raw, binding_raw)

    @staticmethod
    def _anchor_committed(before, release, current):
        return (current.sequence == release.build and current.digest == release.sha256
                and current.max_utc >= before.max_utc)

    @classmethod
    def _terminal_phase(cls, record, before, release, current):
        phase = record['phase']
        if phase == 'complete':
            if not cls._anchor_committed(before, release, current):
                raise TrustError('Completed update journal disagrees with protected state. Reviewed recovery is required.')
            return phase
        if phase == 'rolled-back':
            if current != before:
                raise TrustError('Rolled-back update journal disagrees with protected state. Reviewed recovery is required.')
            return phase
        return None

    def _verify_previous(self, root, record):
        directory(root)
        actual = self.adapter.verify(root)
        if record.get('version') in (2, 3) and actual != record['previous_manifest_sha256']:
            raise TrustError('The retained previous bundle manifest changed. Reviewed recovery is required.')

    def _verify_candidate(self, root, record):
        directory(root)
        actual = self.adapter.verify(root)
        if record.get('version') in (2, 3) and actual != record['candidate_manifest_sha256']:
            raise TrustError('The verified update bundle manifest changed. Reviewed recovery is required.')
        if record.get('version') == 3:
            core, binding = self._proof_paths(record)
            self._check_binding(root, record, read_bytes(core, 16 * 1024**2),
                                read_bytes(binding, 16384))

    def _verify_terminal_program(self, record, release):
        if record['phase'] == 'rolled-back':
            self._verify_previous(self.installed, record)
        else:
            # Terminal receipt validation must not execute a second installer
            # or run a replaced executable just to report the journal phase.
            self._verify_candidate(self.installed, record)

    def _rollback(self, record):
        stage, previous, failed = self._paths(record)
        if os.path.lexists(previous):
            self._verify_previous(previous, record)
            if os.path.lexists(self.installed):
                directory(self.installed)
                if os.path.lexists(failed):
                    raise TrustError('Failed update directory already exists. Manual recovery is required.')
                os.rename(self.installed, failed)
            os.rename(previous, self.installed)
            sync_directory(self.installed.parent)
        else:
            # The old program may never have moved, or rollback may have
            # already restored it before a journal-write failure. Without a
            # retained stage or failed candidate, do not report recovery.
            stage_exists, failed_exists = os.path.lexists(stage), os.path.lexists(failed)
            if (not os.path.lexists(self.installed) or stage_exists == failed_exists
                    or (record['phase'] == 'prepared' and not stage_exists)
                    or (record['phase'] in ('new-active', 'health-checked') and not failed_exists)):
                raise TrustError('Previous installation is unavailable. Keep the backup and ask the owner to recover.')
            for path in (stage, failed):
                if os.path.lexists(path):
                    directory(path)
            sync_directory(self.installed.parent)
        self._verify_previous(self.installed, record)
        self._write(record, 'rolled-back')

    def recover(self):
        """After restart, finish a committed healthy update or roll back to A."""
        if not os.path.lexists(self.journal) and getattr(self.adapter, 'maintenance_lease', None) is None:
            return 'nothing-to-recover'
        with locked(self.work, '.update.lock'), self.idle_lease(), self._maintenance():
            if not os.path.lexists(self.journal):
                return 'nothing-to-recover'
            record, before, release = self._record()
            current = self.anchor.load()
            terminal = self._terminal_phase(record, before, release, current)
            if terminal is not None:
                self._verify_terminal_program(record, release)
                self._note_phase(record)
                return terminal
            if self._anchor_committed(before, release, current):
                self._verify_candidate(self.installed, record)
                if not self.adapter.health(self.installed, release):
                    raise TrustError('A committed update failed recovery health checks. Preserve data and use owner recovery.')
                self._verify_candidate(self.installed, record)
                self._write(record, 'complete')
                return 'complete'
            if current != before:
                raise TrustError('Protected update state changed. Automatic rollback is refused.')
            self._rollback(record)
            return 'rolled-back'

    def apply(self, package: VerifiedPackage, *, cancelled=lambda: False):
        from ..library_backup import create_backup
        from ..ingest.writer_guard import exclusive_writer
        _cancel(cancelled)
        require_verified_package(package)
        release = package.release
        if (release.product, release.channel, release.data_schema) != (
                self.policy.product, self.policy.channel, self.policy.data_schema):
            raise TrustError('Update product, channel or schema does not match.')
        with locked(self.work, '.update.lock'), self.idle_lease(), self._maintenance():
            _cancel(cancelled)
            existing = self._record() if os.path.lexists(self.journal) else None
            before, now = self.anchor.load(), int(self.clock())
            _cancel(cancelled)
            if existing is not None:
                if self._terminal_phase(*existing, before) is None:
                    raise TrustError('Recover the interrupted update before preparing another.')
            if now + 300 < before.max_utc:
                raise TrustError('The system clock moved backwards; update approval requires review.')
            if release.build <= max(before.sequence, self.policy.current_build):
                raise TrustError('Protected update state refuses a rollback or replay.')
            if existing is not None:
                self._verify_terminal_program(existing[0], existing[2])
                _cancel(cancelled)
            prior_manifest = self.adapter.verify(self.installed)
            if prior_manifest is not None and (not isinstance(prior_manifest, str) or len(prior_manifest) != 64
                    or any(c not in '0123456789abcdef' for c in prior_manifest)):
                raise TrustError('Invalid verified previous bundle manifest digest.')
            _cancel(cancelled)
            token = uuid.uuid4().hex
            record = dict(version=1, phase='prepared', program=str(self.installed), data=str(self.app.root),
                          transaction=token, stage='stage-' + token, previous='.carr-previous-' + token,
                          failed='failed-' + token, backup='backup-' + token, backup_sha256='',
                          before=json_value(before.encode()), release=asdict(release))
            if prior_manifest is not None:
                record['version'] = 2
                record['previous_manifest_sha256'] = prior_manifest
            stage, previous, failed = self._paths(record)
            unpack(package, stage, self.policy, cancelled=cancelled)
            _cancel(cancelled)
            candidate_manifest = self.adapter.verify(stage)
            if prior_manifest is not None:
                if (not isinstance(candidate_manifest, str) or len(candidate_manifest) != 64
                        or any(c not in '0123456789abcdef' for c in candidate_manifest)):
                    raise TrustError('Invalid verified candidate bundle manifest digest.')
                record['candidate_manifest_sha256'] = candidate_manifest
            preparer = getattr(self.adapter, 'prepare_candidate', None)
            original = None
            if preparer is not None:
                if not callable(preparer) or prior_manifest is None:
                    raise TrustError('Local preparation requires captured previous and core manifests.')
                original = read_bytes(stage / 'bundle-manifest.json', 16 * 1024**2)
                if hashlib.sha256(original).hexdigest() != candidate_manifest:
                    raise TrustError('The authenticated core changed before local preparation.')
            _cancel(cancelled)
            self.adapter.prepare(stage, release)
            _cancel(cancelled)
            if preparer is not None:
                if read_bytes(stage / 'bundle-manifest.json', 16 * 1024**2) != original:
                    raise TrustError('Core validation changed the authenticated candidate.')
                preparation = preparer(stage, release, installed=self.installed,
                                       previous_manifest_sha256=prior_manifest, cancelled=cancelled)
                _cancel(cancelled)
                derived_manifest = self.adapter.verify(stage)
                if (not isinstance(derived_manifest, str) or len(derived_manifest) != 64
                        or any(c not in '0123456789abcdef' for c in derived_manifest)):
                    raise TrustError('Invalid verified locally prepared manifest digest.')
                record['candidate_manifest_sha256'] = derived_manifest
                self._capture_preparation(stage, record, preparation, original)
                _cancel(cancelled)
            record['backup_sha256'] = create_backup(self.app, self.work / record['backup'], cancelled=cancelled)
            _cancel(cancelled)
            if os.path.lexists(previous) or os.path.lexists(failed):
                raise TrustError('Update transaction destination unexpectedly exists.')
            self._verify_previous(self.installed, record)
            _cancel(cancelled)
            self._verify_candidate(stage, record)
            _cancel(cancelled)
            self._write(record, 'prepared')
            with exclusive_writer(self.app.root):
                try:
                    _cancel(cancelled)
                    os.rename(self.installed, previous)
                    sync_directory(self.installed.parent)
                    self._write(record, 'old-moved')
                    _cancel(cancelled)
                    os.rename(stage, self.installed)
                    sync_directory(self.installed.parent)
                    self._write(record, 'new-active')
                    _cancel(cancelled)
                    self._verify_candidate(self.installed, record)
                    _cancel(cancelled)
                    self.adapter.activate(self.installed, release)
                    _cancel(cancelled)
                    self._verify_candidate(self.installed, record)
                    _cancel(cancelled)
                    if not self.adapter.health(self.installed, release):
                        raise TrustError('The new application failed its health check.')
                    _cancel(cancelled)
                    self._verify_candidate(self.installed, record)
                    _cancel(cancelled)
                    self._write(record, 'health-checked')
                    _cancel(cancelled)
                    replacement = Anchor(release.build, release.sha256, max(before.max_utc, now))
                    self.anchor.compare_and_set(before, replacement, guard=lambda: _cancel(cancelled))
                except Exception:
                    # A committed anchor must never be rolled back after a
                    # final-journal write failure. Recover() can finalize it.
                    current = self.anchor.load()
                    if current == before:
                        self._rollback(record)
                    raise
            self._write(record, 'complete')
            return {'status': 'complete', 'version': release.version, 'build': release.build,
                    'backup': str(self.work / record['backup']), 'backup_sha256': record['backup_sha256'],
                    'previous': str(previous), 'source_commit': release.source_commit}
