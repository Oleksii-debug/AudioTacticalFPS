"""Signed repository client: publisher trust is an independent input.

python-tuf performs all role/signature/version/expiry/length/hash verification.
Offline folders remain supported. An explicitly configured HTTPS origin needs
fresh operation consent and supplies only bytes to the same TUF authority.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from urllib.parse import unquote, urlsplit

from ..storage.revisions import SCHEMAS
from ._files import TrustError, component, directory, file_info, locked, read_bytes, sync_directory


TRUSTED_CLIENT_VERSIONS = {
    'cryptography': '50.0.2', 'tuf': '7.0.1', 'securesystemslib': '1.6.0',
    'urllib3': '2.8.0', 'cffi': '2.1.1', 'pycparser': '3.12',
}


def require_update_runtime():
    """Check the selected runtime only; never construct a client or authority."""
    from importlib import import_module
    from importlib.metadata import version

    message = ('The reviewed signed-update runtime is unavailable in this profile. '
               'Use the supplied complete FULL installer or the independently '
               'provisioned trusted-client profile; no update source was enabled.')
    try:
        actual = {name: version(name) for name in TRUSTED_CLIENT_VERSIONS}
        if actual != TRUSTED_CLIENT_VERSIONS:
            raise TrustError(message)
        for name, entrypoint in (
                ('cryptography.hazmat.primitives.asymmetric.ed25519', 'Ed25519PublicKey'),
                ('tuf.ngclient', 'Updater'), ('tuf.ngclient.config', 'UpdaterConfig'),
                ('tuf.api.metadata', 'Metadata'), ('securesystemslib.signer', 'SSlibKey'),
                ('urllib3', 'PoolManager'), ('cffi', 'FFI'), ('pycparser', 'CParser')):
            module = import_module(name)
            if not callable(getattr(module, entrypoint, None)):
                raise TrustError(message)
    except (ImportError, OSError) as error:
        raise TrustError(message) from error
    return actual


class UpdateCancelled(TrustError):
    pass


def _cancel(cancelled):
    if cancelled():
        raise UpdateCancelled('Update preparation cancelled. The installed program and library are unchanged.')


def relative_path(value):
    if not isinstance(value, str) or not value or len(value) > 1024 or value.startswith('/'):
        raise TrustError('Invalid signed target path.')
    parts = value.split('/')
    for part in parts:
        component(part)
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
                or self._proof[1:] != (self.release, self.path)):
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
    if type(value['data_schema']) is not int or value['data_schema'] != policy.data_schema:
        raise TrustError('This update requires an unsupported data migration. Owner review is required.')
    if not isinstance(value['version'], str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}', value['version']):
        raise TrustError('Invalid release version.')
    if not isinstance(value['source_commit'], str) or not re.fullmatch('[0-9a-f]{40}', value['source_commit']):
        raise TrustError('Signed release provenance must identify an exact source commit.')
    if (not isinstance(value['notes'], str) or len(value['notes']) > 4096
            or any(ord(c) < 32 and c not in '\n\t' for c in value['notes'])):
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
    """Permit only TUF top-level cache and its exact internal root alias.

    TUF 7 uses a symlink on POSIX or a same-inode hardlink on unprivileged
    Windows for root.json. It is never trusted as bootstrap by this client.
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
        if not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise TrustError('Unsafe TUF root alias.')
    count = 0
    for entry in history.iterdir():
        count += 1
        if count > 1024 or not re.fullmatch(r'[1-9][0-9]*\.root\.json', entry.name):
            raise TrustError('Unexpected or excessive TUF root history.')
        info = entry.lstat()
        if (not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400
                or info.st_size > 512000):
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
        if file_info(entry).st_size > 5_000_000:
            raise TrustError('Oversized TUF metadata cache.')
    if os.path.lexists(alias) and not alias.is_symlink() and alias.lstat().st_nlink != 1 and alias_target is None:
        raise TrustError('Unbound TUF root alias.')



def _download_stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink


def _partial_unchanged(resume, stream=None):
    expected = resume['stamp']
    if (expected is None or _download_stamp(file_info(resume['path'])) != expected
            or (stream is not None and _download_stamp(os.fstat(stream.fileno())) != expected)):
        raise TrustError('The retained update prefix changed. Review the local download cache before retrying.')


def _discard_partial(resume):
    """Remove only the exact ordinary checkpoint owned by this operation."""
    try:
        _partial_unchanged(resume)
    except (OSError, TrustError):
        return False
    os.unlink(resume['path'])
    sync_directory(resume['path'].parent)
    return True


def _local_fetcher(repository, cancelled, *, max_target_bytes=2 * 1024**3, resume=None, transport=None):
    # Lazy optional import preserves the existing private installation.
    from tuf.api.exceptions import DownloadHTTPError
    from tuf.ngclient.fetcher import FetcherInterface

    class LocalOnlyFetcher(FetcherInterface):
        @contextmanager
        def download_file(self, url, max_length):
            if not resume or not url.startswith('file:///targets/'):
                if transport is not None:
                    with transport.download_file(self, url, max_length) as stream:
                        yield stream
                else:
                    with super().download_file(url, max_length) as stream:
                        yield stream
                return
            if max_length != resume['length']:
                raise TrustError('The resumed target does not match the current signed length.')
            path = resume['path']
            existed = os.path.lexists(path)
            before = file_info(path) if existed else None
            if before is not None and before.st_size > max_length:
                raise TrustError('The retained update prefix exceeds the current signed target.')
            flags = os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
            if not existed:
                flags |= os.O_CREAT | os.O_EXCL
            descriptor = os.open(path, flags, 0o600)
            keep = False
            try:
                with os.fdopen(descriptor, 'r+b', buffering=0) as stream:
                    opened = os.fstat(stream.fileno())
                    if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                            or getattr(opened, 'st_file_attributes', 0) & 0x400
                            or (before is not None and _download_stamp(opened) != _download_stamp(before))):
                        raise TrustError('The retained update prefix changed while opening.')
                    resume['stamp'] = _download_stamp(opened)
                    _partial_unchanged(resume, stream)
                    if not existed:
                        os.fsync(stream.fileno())
                        sync_directory(path.parent)
                    prefix, offset = opened.st_size, 0
                    copied = hashlib.sha256()
                    chunks = self.fetch(url)
                    try:
                        for block in chunks:
                            _cancel(cancelled)
                            if offset + len(block) > max_length:
                                raise TrustError('The source exceeds the current signed target length.')
                            _partial_unchanged(resume, stream)
                            retained = min(len(block), max(0, prefix - offset))
                            if retained and stream.read(retained) != block[:retained]:
                                raise TrustError('The retained update prefix no longer matches the selected source.')
                            if retained < len(block):
                                addition = block[retained:]
                                if stream.write(addition) != len(addition):
                                    raise OSError('The update prefix could not be written completely.')
                                stream.flush()
                                os.fsync(stream.fileno())
                                after = os.fstat(stream.fileno())
                                if ((after.st_dev, after.st_ino) != (opened.st_dev, opened.st_ino)
                                        or after.st_size != offset + len(block) or after.st_nlink != 1):
                                    raise TrustError('The retained update prefix changed while copying.')
                                resume['stamp'] = _download_stamp(after)
                                _partial_unchanged(resume, stream)
                            copied.update(block)
                            offset += len(block)
                        if offset != max_length:
                            raise TrustError('The source is shorter than the current signed target length.')
                        _partial_unchanged(resume, stream)
                        # Windows can retain old timestamps while a write handle is
                        # open. Compare actual copied bytes too; this detects local
                        # mutation and never substitutes for signed TUF verification.
                        stream.seek(0)
                        observed, remaining = hashlib.sha256(), max_length
                        while remaining:
                            _cancel(cancelled)
                            block = stream.read(min(65536, remaining))
                            if not block:
                                keep = True
                                raise TrustError('The retained update prefix changed while copying.')
                            observed.update(block)
                            remaining -= len(block)
                        _cancel(cancelled)
                        if stream.read(1) or observed.digest() != copied.digest():
                            keep = True
                            raise TrustError('The retained update prefix changed while copying.')
                        _partial_unchanged(resume, stream)
                        stream.seek(0)
                        # Updater.download_target still verifies all signed lengths
                        # and hashes before copying this inert file to its candidate.
                        yield stream
                    finally:
                        chunks.close()
                    keep = True
            except (UpdateCancelled, KeyboardInterrupt, SystemExit, OSError):
                keep = True
                raise
            except BaseException:
                # Keep every pre-existing checkpoint for explicit review, including
                # changes while TUF reads it: open Windows handles can delay times.
                # A newly copied invalid target still follows the original cleanup.
                keep = keep or existed
                raise
            finally:
                if not keep and resume.get('stamp') is not None:
                    _discard_partial(resume)

        def _fetch(self, url):
            if transport is not None:
                signed_length = (resume['length'] if resume and url.startswith('file:///targets/')
                                 else None)
                yield from transport.fetch(url, max_length=signed_length)
                return
            parsed = urlsplit(url)
            if parsed.scheme != 'file' or parsed.netloc or parsed.query or parsed.fragment:
                raise TrustError('Only the explicitly selected offline repository is allowed.')
            path = unquote(parsed.path, errors='strict')
            if not path.startswith(('/metadata/', '/targets/')):
                raise TrustError('Unknown offline repository path.')
            parts = relative_path(path[1:])
            maximum = max_target_bytes
            if parts[0] == 'metadata':
                match = re.fullmatch(r'(?:[1-9][0-9]*\.)?(root|timestamp|snapshot|targets)\.json', parts[-1])
                if len(parts) != 2 or match is None:
                    raise TrustError('Unsupported offline metadata role.')
                maximum = {'root': 512000, 'timestamp': 16384, 'snapshot': 2_000_000, 'targets': 5_000_000}[match[1]]
            source = repository.joinpath(*parts)
            try:
                before = file_info(source)
            except FileNotFoundError:
                raise DownloadHTTPError('Offline metadata or target is absent.', 404) from None
            if before.st_size > maximum:
                raise TrustError('Offline repository object exceeds its resource budget.')
            fd = os.open(source, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
            with os.fdopen(fd, 'rb') as stream:
                if (os.fstat(stream.fileno()).st_ino, os.fstat(stream.fileno()).st_dev) != (before.st_ino, before.st_dev):
                    raise TrustError('Offline repository file changed while opening.')
                used = 0
                while block := stream.read(65536):
                    _cancel(cancelled)
                    used += len(block)
                    if used > maximum:
                        raise TrustError('Offline repository object exceeded its resource budget.')
                    yield block
                after = os.fstat(stream.fileno())
                if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
                    raise TrustError('Offline repository file changed while reading.')
    return LocalOnlyFetcher()


class LocalRepositoryClient:
    def __init__(self, cache, policy: UpdatePolicy, *, https=None):
        from .update_https import HTTPSRepository
        if https is not None and type(https) is not HTTPSRepository:
            raise TrustError('Use an explicit canonical HTTPS repository configuration.')
        self.https = https
        self.endpoint = https.endpoint if https is not None else None
        self.cache, self.policy = directory(cache, create=True), policy
        self.metadata = directory(self.cache / 'metadata', create=True)
        self.downloads = directory(self.cache / 'downloads', create=True)

    def _operation(self, repository, cancelled, allow_network):
        if type(allow_network) is not bool:
            raise TrustError('Network consent must be an explicit boolean choice.')
        if type(repository) is str and '://' in repository:
            if self.https is None or repository != self.https.endpoint:
                raise TrustError('Only the independently configured HTTPS repository is allowed.')
            if allow_network is not True:
                raise TrustError('Explicit consent is required before contacting the configured HTTPS repository.')
            from .update_https import HTTPSOperation
            operation = HTTPSOperation(self.https, self.downloads,
                                       self.policy.max_package_bytes, lambda: _cancel(cancelled))
            operation.check()
            return operation
        return None

    def _updater(self, repository, cancelled, *, resume=None, transport=None):
        from tuf.ngclient import Updater
        from tuf.ngclient.config import UpdaterConfig
        if transport is None:
            repository = directory(repository)
            directory(repository / 'metadata')
            directory(repository / 'targets')
            if self.cache.is_relative_to(repository) or repository.is_relative_to(self.cache):
                raise TrustError('Update cache and offline repository must be separate.')
        _metadata_cache(self.metadata)
        return Updater(str(self.metadata), 'file:///metadata/', str(self.downloads), 'file:///targets/',
                       fetcher=_local_fetcher(repository, cancelled, max_target_bytes=self.policy.max_package_bytes,
                                              resume=resume, transport=transport),
                       config=UpdaterConfig(max_root_rotations=32, max_delegations=0,
                                            snapshot_max_length=2_000_000, targets_max_length=5_000_000),
                       bootstrap=self.policy.bootstrap)

    def check(self, repository, target, *, cancelled=lambda: False, allow_network=False):
        relative_path(target)
        transport = self._operation(repository, cancelled, allow_network)
        if transport is not None:
            self.https.resource('file:///targets/' + target, self.policy.max_package_bytes)
            cancelled = lambda: (transport.check(), False)[1]
        with locked(self.cache):
            updater = self._updater(repository, cancelled, transport=transport)
            updater.refresh()
            info = updater.get_targetinfo(target)
            if info is None:
                raise TrustError('No trusted release exists at the requested target.')
            _cancel(cancelled)
            return _release(info, self.policy)

    def download(self, repository, target, *, reviewed_sha256, cancelled=lambda: False, allow_network=False):
        relative_path(target)
        transport = self._operation(repository, cancelled, allow_network)
        if transport is not None:
            cancelled = lambda: (transport.check(), False)[1]
        with locked(self.cache):
            resume = {}
            updater = self._updater(repository, cancelled, resume=resume, transport=transport)
            updater.refresh()
            info = updater.get_targetinfo(target)
            if info is None:
                raise TrustError('No trusted release exists at the requested target.')
            release = _release(info, self.policy)
            if release.sha256 != reviewed_sha256:
                raise TrustError('The release changed after review. Review the new signed target first.')
            _cancel(cancelled)
            destination = self.downloads / (release.sha256 + '.zip')
            if os.path.lexists(destination):
                file_info(destination)
                if updater.find_cached_target(info, str(destination)):
                    _cancel(cancelled)
                    return _verified_package(release, destination)
                raise TrustError('Cached package is corrupt. Remove it explicitly before retrying.')
            partial = self.downloads / ('.partial-' + release.sha256 + '.zip')
            retained = file_info(partial).st_size if os.path.lexists(partial) else 0
            if retained > release.length:
                raise TrustError('The retained update prefix exceeds the current signed target.')
            if shutil.disk_usage(self.cache).free < 2 * release.length - retained + 16 * 1024**2:
                raise TrustError('Not enough free space to prepare the update.')
            resume.update(path=partial, length=release.length, stamp=None)
            with tempfile.TemporaryDirectory(prefix='.download-', dir=self.downloads) as tmp:
                candidate = Path(tmp) / 'package.zip'
                updater.download_target(info, str(candidate))
                _cancel(cancelled)
                with candidate.open('r+b') as stream:
                    info.verify_length_and_hashes(stream)
                    os.fsync(stream.fileno())
                _cancel(cancelled)
                os.link(candidate, destination)
                sync_directory(self.downloads)
            if not _discard_partial(resume):
                raise TrustError('The verified package is retained, but its download checkpoint changed. Review the cache.')
            return _verified_package(release, destination)
