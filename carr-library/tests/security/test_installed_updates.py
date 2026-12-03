"""Real signed metadata and filesystem handoff; no Windows runtime claim."""
from dataclasses import replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import shutil
import socket
import threading
import zipfile

import pytest
from tuf.api.exceptions import RepositoryError

from carr_library.native_checks import TARGET
from carr_library.progress import ProgressHub
from carr_library.security._files import TrustError, json_bytes
from carr_library.security import installed_updates as implementation
from carr_library.security.installed_updates import InstalledUpdateController, admitted_update_source
from carr_library.security.update_source import PROFILE_PATH
from carr_library.security.updates import LocalRepositoryClient, UpdateCancelled
from tests.security.test_update_source import SOURCE, owner_document, parse
from .conftest import bundle


def complete_bundle(*, extra=False, source="2" * 40):
    # Inert bytes exercise signed acquisition, the real trusted verifier,
    # source/wheel receipts and publication. Nothing here is executed.
    with zipfile.ZipFile(io.BytesIO(bundle())) as archive:
        files = {name: archive.read(name) for name in archive.namelist()
                 if name != "bundle-manifest.json"}
    del files["wheelhouse/synthetic.whl"]
    wheel = "wheelhouse/universal_research_library-0.2.0-py3-none-any.whl"
    files[wheel] = b"synthetic inert wheel bytes; no installation claim"
    files["runtime/python.exe"] = b"synthetic inert runtime; never executed"
    files["application-source.json"] = json_bytes(dict(
        source_commit=source, project_name="universal-research-library",
        project_version="0.2.0", wheel_sha256=sha256(files[wheel]).hexdigest()))
    manifest = dict(schema=1, target=TARGET, source_commit=source,
                    bundled_python=True, bundled_model=False, bundled_ocr=False,
                    files={name: sha256(raw).hexdigest() for name, raw in files.items()})
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
        archive.writestr("bundle-manifest.json", json_bytes(manifest))
        if extra:
            archive.writestr("outside-manifest.txt", b"not sealed")
    return result.getvalue()


@pytest.fixture
def installed(tmp_path, repository, monkeypatch):
    root = tmp_path / "installed Ω"
    environment = root / ".venv"
    environment.mkdir(parents=True)
    profile = root / PROFILE_PATH
    profile.parent.mkdir()
    raw = owner_document(repository)
    profile.write_bytes(raw)
    installer = root / "install_windows.py"
    installer.write_bytes((Path(__file__).resolve().parents[2] /
                           "packaging/install_windows.py").read_bytes())
    manifest = dict(schema=1, target=TARGET, source_commit=SOURCE, source_tree="a" * 40,
                    bundled_python=True, bundled_model=False, bundled_ocr=False,
                    files={PROFILE_PATH: sha256(raw).hexdigest(),
                           "install_windows.py": sha256(installer.read_bytes()).hexdigest()})
    (root / "bundle-manifest.json").write_bytes(json_bytes(manifest))
    # This seam substitutes only the platform/layout discovery for portable
    # contracts. All profile/readers/hash/lease/TUF/package checks remain real.
    monkeypatch.setattr(implementation, "_running_installation", lambda: (root, environment))
    controller = InstalledUpdateController(parse(raw), tmp_path / "cache")
    return root, profile, manifest, controller


def downloaded(installed, repository, raw=None):
    _root, _profile, _manifest, controller = installed
    repository.publish(complete_bundle() if raw is None else raw)
    review = controller.check_repository(repository.root)
    package = controller.download_review(repository.root, review)
    return controller, package


def test_profile_load_and_client_creation_have_no_network(installed, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("configuration must not connect")
    monkeypatch.setattr(socket, "create_connection", forbidden)
    with admitted_update_source() as admitted:
        source, root, verifier = admitted
    assert source == installed[3].source and root == installed[0] and verifier is None
    assert installed[3].updates.metadata == installed[3].offline_updates.metadata
    assert installed[3].updates.cache == installed[3].offline_updates.cache


def test_missing_profile_has_no_update_authority_or_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(implementation, "_running_installation", lambda: None)
    controller = implementation.load_installed_update_controller()
    assert controller.updates is None
    assert "no update source approved" in controller.status_text()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("change", ["bytes", "unsealed", "source"])
def test_installed_profile_cannot_be_replaced_or_move_authority(installed, repository, change):
    root, path, manifest, controller = installed
    if change == "bytes":
        path.write_bytes(owner_document(repository, current_build=2))
    elif change == "unsealed":
        del manifest["files"][PROFILE_PATH]
        (root / "bundle-manifest.json").write_bytes(json_bytes(manifest))
    else:
        manifest["source_commit"] = "b" * 40
        (root / "bundle-manifest.json").write_bytes(json_bytes(manifest))
    with pytest.raises(TrustError):
        controller.check_repository(repository.root)


def test_changed_owner_profile_after_review_is_refused_even_if_resealed(installed, repository):
    root, path, manifest, controller = installed
    repository.publish(complete_bundle())
    review = controller.check_repository(repository.root)
    raw = owner_document(repository, current_build=2)
    path.write_bytes(raw)
    manifest["files"][PROFILE_PATH] = sha256(raw).hexdigest()
    (root / "bundle-manifest.json").write_bytes(json_bytes(manifest))
    with pytest.raises(TrustError, match="changed after it was displayed"):
        controller.download_review(repository.root, review)
    assert not list(controller.updates.downloads.glob("*.zip"))


def test_offline_and_online_mirror_cache_keeps_real_tuf_rollback_history(installed, repository):
    controller = installed[3]
    repository.publish(complete_bundle())
    assert controller.check_repository(repository.root).build == 2
    old = (repository.root / "metadata/timestamp.json").read_bytes()
    repository.advance()
    repository.publish(complete_bundle(source="3" * 40), build=3)
    # Exercise the common real metadata path through a separate local mirror.
    # HTTPS transport itself is qualified by the existing real TLS suite.
    mirror = LocalRepositoryClient(controller.updates.cache, controller.source.policy())
    assert mirror.check(repository.root, repository.target_path).build == 3
    (repository.root / "metadata/timestamp.json").write_bytes(old)
    with pytest.raises(RepositoryError):
        controller.check_repository(repository.root)


def test_real_verified_download_retains_exact_release_and_rejects_changed_review(installed, repository):
    raw = complete_bundle()
    controller, package = downloaded(installed, repository, raw)
    assert package.path.read_bytes() == raw
    assert sha256(raw).hexdigest() == package.release.sha256
    changed = replace(package.release, notes="not reviewed")
    with pytest.raises(TrustError, match="changed after review"):
        controller.download_review(repository.root, changed)


def test_cancel_before_transfer_never_publishes_a_package(installed, repository):
    controller = installed[3]
    repository.publish(complete_bundle())
    review = controller.check_repository(repository.root)
    with pytest.raises(UpdateCancelled):
        controller.download_review(repository.root, review, cancelled=lambda: True)
    assert not list(controller.updates.downloads.glob("*.zip"))


def test_late_cancel_does_not_hide_real_committed_download(installed, repository, monkeypatch):
    controller = installed[3]
    repository.publish(complete_bundle())
    review = controller.check_repository(repository.root)
    stopped = threading.Event()
    original = controller.offline_updates.download
    def completed(*args, **kwargs):
        value = original(*args, **kwargs)
        stopped.set()
        return value
    monkeypatch.setattr(controller.offline_updates, "download", completed)
    package = controller.download_review(repository.root, review, cancelled=stopped.is_set)
    assert stopped.is_set() and package is controller._reviewed_package
    assert sha256(package.path.read_bytes()).hexdigest() == package.release.sha256


def test_new_folder_uses_real_installed_verifier_and_preserves_existing_data(installed, repository, tmp_path):
    controller, package = downloaded(installed, repository)
    library = tmp_path / "research"
    library.mkdir()
    original = library / "source Ω.txt"
    original.write_bytes("Exact original. Незмінна нотатка.".encode())
    before = original.read_bytes()
    destination = tmp_path / "new application Ω"
    prepared = controller.prepare_new_folder(package, destination, protected_roots=(library,))
    assert prepared.status == "VERIFIED" and prepared.path == destination
    assert prepared.release is package.release
    assert original.read_bytes() == before
    assert (destination / "runtime/python.exe").read_bytes().startswith(b"synthetic inert")
    assert (destination / "bundle-manifest.json").is_file()
    assert not (destination / ".venv").exists()
    assert not list(tmp_path.glob(".resonance-update-*"))
    with pytest.raises(FileExistsError):
        controller.prepare_new_folder(package, destination)


@pytest.mark.parametrize("kind", ["current", "cache", "library"])
def test_new_folder_never_targets_current_program_cache_or_research(installed, repository, tmp_path, kind):
    controller, package = downloaded(installed, repository)
    library = tmp_path / "research"
    library.mkdir()
    parent = {"current": installed[0], "cache": controller.updates.cache.parent, "library": library}[kind]
    destination = parent / "new-folder"
    with pytest.raises(TrustError, match="outside"):
        controller.prepare_new_folder(package, destination, protected_roots=(library,))
    assert not destination.exists()



@pytest.mark.parametrize("kind", ["current", "cache", "library"])
def test_native_parent_alias_cannot_hide_a_protected_destination(
        installed, repository, tmp_path, monkeypatch, kind):
    controller, package = downloaded(installed, repository)
    library = tmp_path / "research"
    library.mkdir()
    protected = {"current": installed[0],
                 "cache": controller.updates.cache.parent, "library": library}[kind]
    alias = tmp_path / "native-short-name"
    alias.mkdir()
    original = implementation.checked_directory

    def native_canonical(path, **kwargs):
        admitted = original(path, **kwargs)
        # Only native alias resolution is controlled on this portable host.
        # Both directories, signed package and publication guards are real.
        return protected.resolve() if admitted == alias.resolve() else admitted

    monkeypatch.setattr(implementation, "checked_directory", native_canonical)
    with pytest.raises(TrustError, match="outside"):
        controller.prepare_new_folder(package, alias / "new-folder",
                                      protected_roots=(library,))
    assert not (alias / "new-folder").exists()
    assert not (protected / "new-folder").exists()
    assert not list(alias.glob(".resonance-update-*"))
    assert not list(protected.glob(".resonance-update-*"))


def test_native_protected_root_alias_is_resolved_before_containment(
        installed, repository, tmp_path, monkeypatch):
    controller, package = downloaded(installed, repository)
    library, alias = tmp_path / "research", tmp_path / "native-library-name"
    library.mkdir()
    alias.mkdir()
    original = implementation.checked_directory

    def native_canonical(path, **kwargs):
        admitted = original(path, **kwargs)
        return library.resolve() if admitted == alias.resolve() else admitted

    monkeypatch.setattr(implementation, "checked_directory", native_canonical)
    with pytest.raises(TrustError, match="outside"):
        controller.prepare_new_folder(package, library / "new-folder",
                                      protected_roots=(alias,))
    assert not (library / "new-folder").exists()
    assert not list(library.glob(".resonance-update-*"))


def test_new_folder_requires_same_controller_issued_package_object(installed, repository, tmp_path):
    controller, package = downloaded(installed, repository)
    with pytest.raises(TrustError, match="exact package"):
        controller.prepare_new_folder(replace(package), tmp_path / "unissued")
    assert not (tmp_path / "unissued").exists()


@pytest.mark.parametrize("kind", ["unsealed-file", "wrong-source"])
def test_new_folder_refuses_real_signed_but_incomplete_release_inventory(installed, repository, tmp_path, kind):
    raw = complete_bundle(extra=kind == "unsealed-file", source="9" * 40 if kind == "wrong-source" else "2" * 40)
    controller, package = downloaded(installed, repository, raw)
    destination = tmp_path / "rejected"
    with pytest.raises((TrustError, ValueError)):
        controller.prepare_new_folder(package, destination)
    assert not destination.exists()
    assert not list(tmp_path.glob(".resonance-update-*"))


def test_cancel_before_folder_publication_retains_source_package(installed, repository, tmp_path):
    controller, package = downloaded(installed, repository)
    raw = package.path.read_bytes()
    with pytest.raises(UpdateCancelled):
        controller.prepare_new_folder(package, tmp_path / "cancelled", cancelled=lambda: True)
    assert package.path.read_bytes() == raw
    assert not (tmp_path / "cancelled").exists()
    assert not list(tmp_path.glob(".resonance-update-*"))


def test_late_stop_after_folder_commit_is_reported_verified(installed, repository, tmp_path, monkeypatch):
    controller, package = downloaded(installed, repository)
    original, stopped = implementation.publish_noreplace, threading.Event()
    def published(*args, **kwargs):
        result = original(*args, **kwargs)
        stopped.set()
        return result
    monkeypatch.setattr(implementation, "publish_noreplace", published)
    result = controller.prepare_new_folder(package, tmp_path / "ready", cancelled=stopped.is_set)
    assert stopped.is_set() and result.status == "VERIFIED" and result.path.is_dir()


def test_parent_replacement_after_commit_never_claims_verified_at_reused_path(installed, repository, tmp_path, monkeypatch):
    controller, package = downloaded(installed, repository)
    parent = tmp_path / "destination-parent"
    parent.mkdir()
    moved = tmp_path / "moved-original-parent"
    original = implementation.publish_noreplace
    def published(*args, **kwargs):
        result = original(*args, **kwargs)
        parent.rename(moved)
        parent.mkdir()
        (parent / "unrelated.txt").write_bytes(b"leave unchanged")
        return result
    monkeypatch.setattr(implementation, "publish_noreplace", published)
    with pytest.raises((OSError, ValueError, TrustError)) as caught:
        controller.prepare_new_folder(package, parent / "ready")
    assert (moved / "ready/bundle-manifest.json").is_file()
    assert (parent / "unrelated.txt").read_bytes() == b"leave unchanged"
    assert list(moved.glob(".resonance-update-*"))
    assert any("cleanup" in note for note in getattr(caught.value, "__notes__", ()))


def test_cleanup_error_preserves_same_primary_exception(tmp_path, monkeypatch):
    error = ValueError("original preparation error")
    def failed_cleanup(path):
        raise OSError("cleanup also failed")
    monkeypatch.setattr(implementation.shutil, "rmtree", failed_cleanup)
    identity = implementation._directory_identity(tmp_path)
    with pytest.raises(ValueError) as caught:
        with implementation._owned_staging(tmp_path, identity):
            raise error
    assert caught.value is error
    assert any("cleanup also failed" in note for note in error.__notes__)


def test_progress_uses_real_byte_child_and_observer_failure_cannot_abort():
    hub = ProgressHub()
    parent = hub.start("Signed update", total=None)
    def broken(*args):
        raise RuntimeError("presentation unavailable")
    with parent.bind():
        observer = implementation._DownloadProgress(10, broken)
        observer(4, 10, "Receiving unverified bytes")
        assert observer.child.event.completed == 4 and observer.child.event.total == 10
        assert not observer.child.event.terminal
        observer.finish()
    assert observer.error
    assert observer.child.event.state == "complete" and observer.child.event.verified
    assert parent.event.total is None
