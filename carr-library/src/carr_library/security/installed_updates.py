"""Explicit signed-update setup for the running installed Windows application.

All network and package work is started by a user action on the existing worker.
The owner's sealed profile is reopened for every operation. Offline repositories
use the same independent bootstrap and rollback-protected metadata cache.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile
import types

from ..audio.jobs import checked_directory, verified_reader, _replacement_identity, publish_noreplace
from ..delivery_contract import IntegrationContext
from ..installation_lease import application_lease, plain
from ..native_checks import _manifest
from ._files import TrustError, component, directory
from .controller import TrustController
from .installation import WindowsBundleAdapter, unpack
from .update_source import OwnerUpdateSource, PROFILE_PATH, MAX_PROFILE_BYTES, parse_owner_source
from .update_transport import HttpsRepositoryClient
from .updates import LocalRepositoryClient, Release, UpdateCancelled, _cancel, require_verified_package


NOT_CONFIGURED = (
    "This copy has no update source approved by its owner. Obtain a complete new "
    "application package from the owner and install it in a new folder. Your research "
    "library is separate; reading, export, backups and prior outputs remain available."
)


def _running_installation():
    from ..installed_setup import _running_installation as running, SetupUnavailable
    try:
        return running()
    except SetupUnavailable:
        return None


def _read_held(held, path, digest, maximum):
    info = plain(path)
    if not 0 < info.st_size <= maximum:
        raise TrustError("The installed update setup exceeds its file bound.")
    stream = held.enter_context(verified_reader(path))
    raw = stream.read(maximum + 1)
    if len(raw) != info.st_size or sha256(raw).hexdigest() != digest:
        raise TrustError("The installed update setup differs from its sealed inventory.")
    return raw


@contextmanager
def admitted_update_source(*, expected=None, verifier=False, cancelled=lambda: False):
    """Hold this installed profile and optional trusted verifier through use."""
    _cancel(cancelled)
    installed = _running_installation()
    if installed is None:
        if expected is not None:
            raise TrustError("The running signed-update installation is unavailable.")
        yield None
        return
    root, environment = installed
    with application_lease(prefix=environment), ExitStack() as held:
        plain(root / "bundle-manifest.json")
        held.enter_context(verified_reader(root / "bundle-manifest.json"))
        manifest = _manifest(root)
        digest = manifest["files"].get(PROFILE_PATH)
        if digest is None:
            if expected is not None or os.path.lexists(root / PROFILE_PATH):
                raise TrustError("The owner update source is not sealed in this installation.")
            yield None
            return
        source_commit = manifest.get("source_commit")
        raw = _read_held(held, root / PROFILE_PATH, digest, MAX_PROFILE_BYTES)
        source = parse_owner_source(raw, expected_sha256=digest, source_commit=source_commit)
        if expected is not None and (type(expected) is not OwnerUpdateSource or source != expected):
            raise TrustError("The owner update source changed after it was displayed.")
        verify_bundle = None
        if verifier:
            checksum = manifest["files"].get("install_windows.py")
            if checksum is None:
                raise TrustError("The installed bundle verifier is not sealed.")
            code = _read_held(held, root / "install_windows.py", checksum, 1024 * 1024)
            module = types.ModuleType("_resonance_installed_update_verifier")
            module.__file__ = str(root / "install_windows.py")
            # Execute only this installation's already trusted verifier bytes.
            # No module or executable from the candidate package is imported.
            exec(compile(code, module.__file__, "exec"), module.__dict__)
            verify_bundle = module.verify
        _cancel(cancelled)
        yield source, root, verify_bundle


class _DownloadProgress:
    """Measured bytes on the existing progress hub; observers cannot abort work."""
    def __init__(self, total, callback=None):
        self.total, self.callback, self.child = total, callback, None
        self.error = False
        try:
            from ..progress import current_progress, report_progress
            report_progress(phase="Verifying signed update metadata", total=None)
            parent = current_progress()
            if parent is not None:
                self.child = parent.child("Update package bytes", total=total, unit="bytes")
        except Exception:
            self.error = True

    def _observe(self, callback):
        try:
            callback()
        except Exception:
            self.error = True

    def __call__(self, received, total, message):
        if self.child is not None:
            self._observe(lambda: self.child.update(
                completed=received, total=total, phase=message))
        if self.callback is not None:
            self._observe(lambda: self.callback(received, total, message))

    def finish(self):
        if self.child is not None:
            self._observe(lambda: self.child.update(
                completed=self.total, total=self.total, phase="Signed package verified"))
            self._observe(lambda: self.child.complete(verified=True))

    def failed(self, error):
        if self.child is not None:
            method = self.child.cancel if isinstance(error, UpdateCancelled) else self.child.fail
            self._observe(lambda: method(str(error)))


@dataclass(frozen=True)
class PreparedUpdateFolder:
    path: Path
    release: Release
    manifest_sha256: str
    directory_identity: tuple[int, int]
    status: str = "VERIFIED"


def _directory_identity(path):
    info = checked_directory(path).lstat()
    return info.st_dev, info.st_ino


@contextmanager
def _owned_staging(parent, expected_parent):
    """Retain ambiguous paths and the original failure on cleanup errors."""
    if _directory_identity(parent) != expected_parent:
        raise TrustError("The new application folder parent changed.")
    work = Path(tempfile.mkdtemp(prefix=".resonance-update-", dir=parent))
    owner = _directory_identity(work)
    primary = None
    try:
        if _directory_identity(parent) != expected_parent:
            raise TrustError("The new application folder parent changed.")
        yield work
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            unchanged = (_directory_identity(parent) == expected_parent
                         and _directory_identity(work) == owner)
            if not unchanged:
                raise TrustError("Update staging identity changed; ambiguous files were retained.")
            shutil.rmtree(work)
        except Exception as cleanup:
            if primary is None:
                raise
            primary.add_note("Update staging cleanup also failed: " +
                             type(cleanup).__name__ + ": " + str(cleanup))



def _verify_new_bundle(root, adapter, release, policy, cancelled):
    adapter._verify_release(root, release)
    manifest = _manifest(root)
    if (manifest.get("bundled_python") is not True
            or not {"Install.cmd", "ResearchLibrary.cmd", "runtime/python.exe", "application-source.json"}
            <= manifest["files"].keys()):
        raise TrustError("The signed target is not a complete standalone Windows bundle.")
    actual, paths = set(), 0
    for parent, directories, filenames in os.walk(root, followlinks=False):
        _cancel(cancelled)
        paths += len(directories) + len(filenames)
        if paths > 2 * policy.max_files + 1:
            raise TrustError("The prepared update exceeds its inventory bound.")
        for name in directories:
            checked_directory(Path(parent) / name)
        for name in filenames:
            path = Path(parent) / name
            plain(path)
            actual.add(path.relative_to(root).as_posix())
    if actual != set(manifest["files"]) | {"bundle-manifest.json"}:
        raise TrustError("The prepared update contains files outside its sealed inventory.")
    return sha256((root / "bundle-manifest.json").read_bytes()).hexdigest()

class InstalledUpdateController(TrustController):
    def __init__(self, source, cache):
        if type(source) is not OwnerUpdateSource:
            raise TypeError("Use an admitted owner update source.")
        policy = source.policy()
        cache = directory(cache, create=True)
        # Both routes are mirrors of the same owner policy. Share the lock and
        # versioned metadata so switching to offline media cannot reset TUF's
        # already observed rollback history.
        repository_cache = cache / "repository"
        online = HttpsRepositoryClient(repository_cache, policy, endpoint=source.endpoint)
        self.offline_updates = LocalRepositoryClient(repository_cache, policy)
        self.source = source
        self._reviewed_package = None
        super().__init__(updates=online, target=source.target,
            context=IntegrationContext(source.product, source.source_commit, source.channel))

    def status_text(self):
        return super().status_text().replace(
            "Signed offline update checks are available.",
            "Signed updates are available from the owner's configured HTTPS source or an offline repository.")

    @property
    def online_endpoint(self):
        return self.source.endpoint

    def _client(self, repository):
        if type(repository) is str and repository == self.source.endpoint:
            return self.updates
        if isinstance(repository, Path):
            return self.offline_updates
        raise TrustError("Choose the configured HTTPS source or an explicit local repository folder.")

    def check_repository(self, repository, *, cancelled=lambda: False):
        with admitted_update_source(expected=self.source, cancelled=cancelled):
            return self._client(repository).check(repository, self.target, cancelled=cancelled)

    def download_review(self, repository, release, *, cancelled=lambda: False, progress=None):
        if type(release) is not Release:
            raise TrustError("A complete signed release review is required.")
        observer = _DownloadProgress(release.length, progress)
        try:
            with admitted_update_source(expected=self.source, cancelled=cancelled):
                package = self._client(repository).download(
                    repository, self.target, reviewed_sha256=release.sha256,
                    reviewed_release=release, cancelled=cancelled, progress=observer)
            require_verified_package(package)
        except BaseException as error:
            observer.failed(error)
            raise
        self._reviewed_package = package
        observer.finish()
        if observer.error:
            self._notice = "The signed package is verified. Progress reporting was unavailable."
        return package

    def prepare_new_folder(self, package, destination, *, protected_roots=(), cancelled=lambda: False):
        """Prepare a verified new bundle; never replace or activate the running app."""
        require_verified_package(package)
        if package is not self._reviewed_package:
            raise TrustError("Prepare the exact package returned by this controller after signed review.")
        requested = Path(destination).absolute()
        component(requested.name)
        # Compare the canonical existing directories: Windows short and long
        # names may identify the same folder despite different path spellings.
        parent = checked_directory(directory(requested.parent))
        destination = parent / requested.name
        if os.path.lexists(destination):
            raise FileExistsError("Choose a new application folder.")
        parent_identity = _directory_identity(parent)
        with admitted_update_source(expected=self.source, verifier=True, cancelled=cancelled) as admitted:
            source, installed_root, verifier = admitted
            forbidden = tuple(checked_directory(directory(path)) for path in
                              (installed_root, self.updates.cache.parent, *protected_roots))
            if any(destination == path or destination.is_relative_to(path) for path in forbidden):
                raise TrustError("Prepare updates outside the running installation, update cache and research library.")
            with _owned_staging(parent, parent_identity) as work:
                stage = unpack(package, work / "application", source.policy(), cancelled=cancelled)
                stage_identity = _replacement_identity(stage.lstat())
                adapter = WindowsBundleAdapter(verifier)
                manifest_digest = _verify_new_bundle(stage, adapter, package.release,
                                                     source.policy(), cancelled)

                def before_publication():
                    _cancel(cancelled)
                    if _verify_new_bundle(stage, adapter, package.release,
                                          source.policy(), cancelled) != manifest_digest:
                        raise TrustError("The prepared bundle manifest changed.")
                    return False

                publish_noreplace(stage, destination, cancelled=before_publication,
                    expected_stage_identity=stage_identity, expected_parent_identity=parent_identity)
                # A Stop after this commit does not undo a verified new folder.
                return PreparedUpdateFolder(destination, package.release, manifest_digest,
                                            _directory_identity(destination))


def load_installed_update_controller(*, cancelled=lambda: False):
    """Called on the existing worker after the user opens signed-update status."""
    with admitted_update_source(cancelled=cancelled) as admitted:
        if admitted is None:
            controller = TrustController()
            controller._notice = NOT_CONFIGURED
            return controller
        source, _root, _verifier = admitted
        from importlib.metadata import version
        expected = {"tuf": "7.0.1", "securesystemslib": "1.6.0", "urllib3": "2.8.0",
                    "cryptography": "50.0.2", "cffi": "2.1.1", "pycparser": "3.12"}
        if any(version(name) != wanted for name, wanted in expected.items()):
            raise TrustError("Repair this installation with its reviewed signed-update runtime profile.")
        from platformdirs import user_cache_path
        cache = user_cache_path("Universal Research Library", appauthor=False) / "signed-updates" / source.cache_key
        return InstalledUpdateController(source, cache)
