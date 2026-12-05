"""Offline TUF repository client: publisher trust is an independent input.

python-tuf performs all role/signature/version/expiry/length/hash verification.
The default adapter has no network fetcher or production endpoint. A chosen
local repository supplies objects only beneath its own folders. Explicit
configured HTTPS transport reuses the same signed-release admission path.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import unicodedata
from urllib.parse import unquote, urlsplit

from ..storage.revisions import SCHEMAS
from ._files import (TrustError, _identity, component, directory, file_info, locked,
                     read_bytes, require_snapshot, snapshot_reader, owned_stream)


class UpdateCancelled(TrustError):
    pass


def _cancel(cancelled):
    if cancelled():
        raise UpdateCancelled('Update preparation cancelled. The installed program and library are unchanged.')


_METADATA_LIMITS = {'root': 512000, 'timestamp': 16384, 'snapshot': 2_000_000, 'targets': 5_000_000}


def relative_path(value):
    if (not isinstance(value, str) or not value or len(value) > 1024 or value.startswith('/')
            or any(unicodedata.category(c) in ('Cc', 'Cs') for c in value)):
        raise TrustError('Invalid signed target path.')
    # Keep the application-side update route compatible with the standalone
    # Windows bootstrap. Its stdlib-only verifier is not an installed module.
    if len(value.encode('utf-16-le')) // 2 > 1024:
        raise TrustError('Invalid signed target path.')
    parts = value.split('/')
    if len(parts) > 64:
        raise TrustError('Invalid signed target path.')
    for part in parts:
        component(part)
        if len(part.encode('utf-16-le')) // 2 > 240:
            raise TrustError('Invalid signed target path.')
    return tuple(parts)


@dataclass(frozen=True)
class UpdatePolicy:
    product: str
    channel: str
    bootstrap: bytes
    bootstrap_sha256: str
    current_build: int
    data_schema: int = max(SCHEMAS)
    max_package_bytes: int = 2 * 1024**3
    max_unpacked_bytes: int = 4 * 1024**3
    max_files: int = 50000

    def __post_init__(self):
        for value in (self.product, self.channel):
            if not isinstance(value, str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,127}', value):
                raise TrustError('Invalid update product or channel.')
        if (not isinstance(self.bootstrap, bytes) or not 1 <= len(self.bootstrap) <= 512000
                or hashlib.sha256(self.bootstrap).hexdigest() != self.bootstrap_sha256):
            raise TrustError('Bootstrap trust does not match the independently pinned root digest.')
        for name in ('current_build', 'data_schema', 'max_package_bytes', 'max_unpacked_bytes', 'max_files'):
            if type(getattr(self, name)) is not int or getattr(self, name) <= 0:
                raise TrustError('Invalid update budget or build identity.')
        if self.max_files > 100000 or self.max_package_bytes > 16 * 1024**3 or self.max_unpacked_bytes > 32 * 1024**3:
            raise TrustError('Update resource budget is too large.')


@dataclass(frozen=True)
class Release:
    product: str
    channel: str
    version: str
    build: int
    source_commit: str
    data_schema: int
    target: str
    length: int
    sha256: str
    notes: str


def _same_release(first, second):
    """Use one exact typed identity for the review and the package receipt."""
    return (type(first) is Release and type(second) is Release
            and all(type(getattr(first, name)) is type(getattr(second, name))
                    for name in Release.__dataclass_fields__)
            and first == second)


_TUF_VERIFIED = object()


@dataclass(frozen=True)
class VerifiedPackage:
    release: Release
    path: Path
    _proof: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if (type(self.release) is not Release or not isinstance(self.path, Path)
                or self.path != self.path.absolute()
                or type(self._proof) is not tuple or len(self._proof) != 3
                or self._proof[0] is not _TUF_VERIFIED
                or not _same_release(self.release, self._proof[1])
                or type(self.path) is not type(self._proof[2])
                or self.path != self._proof[2]):
            raise TrustError('Obtain the verified package through the TUF client; a pathname and checksum are not publisher approval.')


def require_verified_package(package):
    if type(package) is not VerifiedPackage:
        raise TrustError('A TUF-verified package receipt is required.')
    package.__post_init__()
    return package


def _verified_package(release, path):
    path = Path(path).absolute()
    # Bind the capability to the precise metadata and path. dataclasses.replace
    # must not carry a generic approval sentinel onto different release bytes.
    return VerifiedPackage(release, path, (_TUF_VERIFIED, release, path))


def _release(info, policy):
    value = info.custom
    keys = {'schema', 'kind', 'product', 'channel', 'version', 'build', 'source_commit', 'data_schema', 'notes'}
    if type(value) is not dict or set(value) != keys or type(value['schema']) is not int or value['schema'] != 1:
        raise TrustError('Unsupported signed release description.')
    if value['kind'] != 'carr-application' or (value['product'], value['channel']) != (policy.product, policy.channel):
        raise TrustError('Update belongs to a different product or channel.')
    if type(value['build']) is not int or value['build'] <= policy.current_build:
        raise TrustError('An update must advance the installed build; rollback packages are refused.')
    if value['build'] > 2**53 - 1:
        raise TrustError('Signed update build exceeds the supported protected sequence range.')
    if type(value['data_schema']) is not int or value['data_schema'] != policy.data_schema:
        raise TrustError('This update requires an unsupported data migration. Owner review is required.')
    if not isinstance(value['version'], str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}', value['version']):
        raise TrustError('Invalid release version.')
    if not isinstance(value['source_commit'], str) or not re.fullmatch('[0-9a-f]{40}', value['source_commit']):
        raise TrustError('Signed release provenance must identify an exact source commit.')
    if (not isinstance(value['notes'], str) or len(value['notes']) > 4096
            or any((ord(c) < 32 and c not in '\n\t') or 0x7F <= ord(c) <= 0x9F
                   or 0xD800 <= ord(c) <= 0xDFFF for c in value['notes'])):
        raise TrustError('Invalid signed release notes.')
    relative_path(info.path)
    digest = info.hashes.get('sha256')
    if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest):
        raise TrustError('A SHA256 target identity is required.')
    if type(info.length) is not int or not 0 < info.length <= policy.max_package_bytes:
        raise TrustError('Update target exceeds the download budget.')
    return Release(value['product'], value['channel'], value['version'], value['build'],
                   value['source_commit'], value['data_schema'], info.path, info.length, digest, value['notes'])


def _metadata_cache(root):
    """Permit TUF top-level cache and a legacy internal root alias.

    Earlier runs may have created an upstream symlink or same-inode hardlink.
    The current client always bootstraps from the independently reviewed root.
    """
    root = directory(root, create=True)
    history = root / 'root_history'
    directory(history, create=True)
    alias = root / 'root.json'
    alias_target = None
    if alias.is_symlink():
        text = os.readlink(alias)
        if not re.fullmatch(r'root_history/[1-9][0-9]*\.root\.json', text.replace('\\', '/')):
            raise TrustError('Redirected TUF root alias.')
        alias_target = history / Path(text).name
        file_info(alias_target)
    elif os.path.lexists(alias):
        info = alias.lstat()
        if (not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400
                or info.st_size > _METADATA_LIMITS['root']):
            raise TrustError('Unsafe TUF root alias.')
    count = 0
    for entry in history.iterdir():
        count += 1
        if count > 1024 or not re.fullmatch(r'[1-9][0-9]*\.root\.json', entry.name):
            raise TrustError('Unexpected or excessive TUF root history.')
        info = entry.lstat()
        if (not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400
                or info.st_size > _METADATA_LIMITS['root']):
            raise TrustError('Unsafe TUF root history.')
        if info.st_nlink != 1:
            if not (info.st_nlink == 2 and alias.exists() and not alias.is_symlink()
                    and os.path.samefile(entry, alias)):
                raise TrustError('Unexpected linked TUF root history.')
            alias_target = entry
    for entry in root.iterdir():
        if entry.name == 'root_history' or entry.name == 'root.json':
            continue
        if entry.name not in ('timestamp.json', 'snapshot.json', 'targets.json'):
            raise TrustError('Unexpected TUF metadata cache entry.')
        if file_info(entry).st_size > _METADATA_LIMITS[entry.stem]:
            raise TrustError('Oversized TUF metadata cache.')
    if os.path.lexists(alias) and not alias.is_symlink() and alias.lstat().st_nlink != 1 and alias_target is None:
        raise TrustError('Unbound TUF root alias.')


def _local_fetcher(repository, cancelled, *, max_target_bytes=2 * 1024**3):
    # Lazy optional import preserves the existing private installation.
    from tuf.api.exceptions import DownloadHTTPError
    from tuf.ngclient.fetcher import FetcherInterface

    class LocalOnlyFetcher(FetcherInterface):
        def _fetch(self, url):
            _cancel(cancelled)
            if not isinstance(url, str) or any(ord(c) < 32 or ord(c) == 127 for c in url):
                raise TrustError('Invalid offline repository URL.')
            try:
                parsed = urlsplit(url)
                path = unquote(parsed.path, errors='strict')
            except ValueError:
                raise TrustError('Invalid offline repository URL.') from None
            if parsed.scheme != 'file' or parsed.netloc or parsed.query or parsed.fragment:
                raise TrustError('Only the explicitly selected offline repository is allowed.')
            if not path.startswith(('/metadata/', '/targets/')):
                raise TrustError('Unknown offline repository path.')
            parts = relative_path(path[1:])
            maximum = max_target_bytes
            if parts[0] == 'metadata':
                match = re.fullmatch(r'(?:[1-9][0-9]*\.)?(root|timestamp|snapshot|targets)\.json', parts[-1])
                if len(parts) != 2 or match is None:
                    raise TrustError('Unsupported offline metadata role.')
                maximum = _METADATA_LIMITS[match[1]]
            source = repository.joinpath(*parts)
            try:
                before = file_info(source)
            except FileNotFoundError:
                raise DownloadHTTPError('Offline metadata or target is absent.', 404) from None
            if before.st_size > maximum:
                raise TrustError('Offline repository object exceeds its resource budget.')
            with snapshot_reader(source, before) as stream:
                remaining = before.st_size
                while remaining:
                    _cancel(cancelled)
                    require_snapshot(source, stream, before)
                    block = stream.read(min(65536, remaining))
                    if not block:
                        raise TrustError('Offline repository object was truncated.')
                    remaining -= len(block)
                    require_snapshot(source, stream, before)
                    yield block
                _cancel(cancelled)
                require_snapshot(source, stream, before)
                if stream.read(1):
                    raise TrustError('Offline repository object grew while reading.')
    return LocalOnlyFetcher()


def _target_stamp(info):
    changed = getattr(info, 'st_changetime_ns', None)
    if changed is None and os.name == 'posix':
        changed = info.st_ctime_ns
    return _identity(info), changed


def _target_admission(path, release):
    try:
        info = file_info(path)
    except FileNotFoundError:
        raise TrustError('Update package disappeared during verification.') from None
    if info.st_size != release.length:
        raise TrustError('Update package length differs from the signed target.')
    return _target_stamp(info)


def _require_target_stamp(path, release, expected):
    if _target_admission(path, release) != expected:
        raise TrustError('Update package changed during verification or publication.')


def _verify_download_bytes(path, release, cancelled, *, expected=None):
    """Check the exact signed length and SHA-256 on a held, bounded stream."""
    _cancel(cancelled)
    before = _target_admission(path, release)
    if expected is not None and before != expected:
        raise TrustError('Update package changed during verification or publication.')
    flags = (os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
    fd = os.open(path, flags)
    with owned_stream(fd, 'rb') as stream:
        if _target_stamp(os.fstat(stream.fileno())) != before:
            raise TrustError('Update package changed while opening.')
        remaining = release.length
        digest = hashlib.sha256()
        while remaining:
            _cancel(cancelled)
            block = stream.read(min(1024 * 1024, remaining))
            if not block:
                raise TrustError('Update package was truncated during verification.')
            digest.update(block)
            remaining -= len(block)
        if stream.read(1) or digest.hexdigest() != release.sha256:
            raise TrustError('Update package bytes differ from the signed target.')
        _cancel(cancelled)
        if _target_stamp(os.fstat(stream.fileno())) != before:
            raise TrustError('Update package changed during verification.')
    # The final cooperative callback may block or change the file.
    # Seal its path identity only after that callback returns.
    _cancel(cancelled)
    _require_target_stamp(path, release, before)
    return before


class LocalRepositoryClient:
    def __init__(self, cache, policy: UpdatePolicy):
        self.cache, self.policy = directory(cache, create=True), policy
        self.metadata = directory(self.cache / 'metadata', create=True)
        self.downloads = directory(self.cache / 'downloads', create=True)

    def _new_updater(self, metadata_url, target_url, fetcher):
        from tuf import __version__
        from tuf.ngclient import Updater
        from tuf.ngclient.config import UpdaterConfig
        if __version__ != '7.0.1':
            raise TrustError('The trusted update client requires the reviewed TUF 7.0.1 implementation.')

        class BootstrapBoundUpdater(Updater):
            def _update_root_symlink(self):
                """The explicit bootstrap and versioned history need no unversioned alias."""

        _metadata_cache(self.metadata)
        return BootstrapBoundUpdater(str(self.metadata), metadata_url, str(self.downloads), target_url,
            fetcher=fetcher,
            config=UpdaterConfig(max_root_rotations=32, max_delegations=0,
                                 snapshot_max_length=2_000_000, targets_max_length=5_000_000),
            bootstrap=self.policy.bootstrap)

    def _updater(self, repository, cancelled):
        repository = directory(repository)
        directory(repository / 'metadata')
        directory(repository / 'targets')
        if self.cache.is_relative_to(repository) or repository.is_relative_to(self.cache):
            raise TrustError('Update cache and offline repository must be separate.')
        return self._new_updater('file:///metadata/', 'file:///targets/',
            _local_fetcher(repository, cancelled, max_target_bytes=self.policy.max_package_bytes))

    def _transfer_bytes(self, release):
        return release.length

    def _prepare_transfer(self, info, progress):
        """Transport-specific admission only after the common signed review."""

    def _finish_transfer(self):
        """Optional cleanup after the verified package publication boundary."""

    def check(self, repository, target, *, cancelled=lambda: False):
        relative_path(target)
        _cancel(cancelled)
        with locked(self.cache):
            _cancel(cancelled)
            updater = self._updater(repository, cancelled)
            _cancel(cancelled)
            updater.refresh()
            _cancel(cancelled)
            info = updater.get_targetinfo(target)
            _cancel(cancelled)
            if info is None:
                raise TrustError('No trusted release exists at the requested target.')
            release = _release(info, self.policy)
            _cancel(cancelled)
            return release

    def download(self, repository, target, *, reviewed_sha256, reviewed_release=None,
                 cancelled=lambda: False, progress=None):
        """Refresh trust and bind the complete review when supplied.

        Digest-only callers explicitly approve package bytes, not the other
        signed release fields. The desktop review always supplies the Release.
        """
        relative_path(target)
        _cancel(cancelled)
        if reviewed_release is not None and type(reviewed_release) is not Release:
            raise TrustError('A complete release review must be a typed Release.')
        with locked(self.cache):
            _cancel(cancelled)
            updater = self._updater(repository, cancelled)
            _cancel(cancelled)
            updater.refresh()
            _cancel(cancelled)
            info = updater.get_targetinfo(target)
            _cancel(cancelled)
            if info is None:
                raise TrustError('No trusted release exists at the requested target.')
            release = _release(info, self.policy)
            if (release.sha256 != reviewed_sha256
                    or (reviewed_release is not None
                        and not _same_release(release, reviewed_release))):
                raise TrustError('The release changed after review. Review the new signed target first.')
            _cancel(cancelled)
            destination = self.downloads / (release.sha256 + '.zip')
            if os.path.lexists(destination):
                before = _target_admission(destination, release)
                if updater.find_cached_target(info, str(destination)):
                    _verify_download_bytes(destination, release, cancelled, expected=before)
                    return _verified_package(release, destination)
                raise TrustError('Cached package is corrupt. Remove it explicitly before retrying.')
            if shutil.disk_usage(self.cache).free < self._transfer_bytes(release) + 16 * 1024**2:
                raise TrustError('Not enough free space to prepare the update.')
            self._prepare_transfer(info, progress)
            _cancel(cancelled)
            with tempfile.TemporaryDirectory(prefix='.download-', dir=self.downloads) as tmp:
                candidate = Path(tmp) / 'package.zip'
                updater.download_target(info, str(candidate))
                _cancel(cancelled)
                before = _target_admission(candidate, release)
                flags = (os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
                         | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
                fd = os.open(candidate, flags)
                with owned_stream(fd, 'r+b') as stream:
                    if _target_stamp(os.fstat(stream.fileno())) != before:
                        raise TrustError('Update package changed while opening.')
                    info.verify_length_and_hashes(stream)
                    _cancel(cancelled)
                    os.fsync(stream.fileno())
                    if _target_stamp(os.fstat(stream.fileno())) != before:
                        raise TrustError('Update package changed during verification.')
                admitted = _verify_download_bytes(candidate, release, cancelled, expected=before)
                from ..audio.jobs import publish_noreplace

                def before_publication():
                    _cancel(cancelled)
                    # The shared publisher calls this again after its final
                    # flush. Windows may defer last-write timestamps until all
                    # handles close; an unchanged stat is not proof of bytes.
                    # Re-read the signed target before exposing the cache name.
                    _verify_download_bytes(candidate, release, cancelled, expected=admitted)
                    return False

                try:
                    publish_noreplace(candidate, destination, cancelled=before_publication)
                except TrustError:
                    # Preserve cancellation and this client's earlier rejection.
                    raise
                except ValueError as error:
                    # The shared publisher can now reject a substituted stage
                    # before our callback. Keep the trusted-client API boundary.
                    raise TrustError('Update package publication failed integrity admission.') from error
            # Publication is the commit boundary. A late Stop does not undo it.
            # Rename can legitimately change ctime: bind inode and signed bytes.
            published = _verify_download_bytes(destination, release, lambda: False)
            if published[0] != admitted[0]:
                raise TrustError('Published update package has a different file identity.')
            package = _verified_package(release, destination)
            self._finish_transfer()
            return package
