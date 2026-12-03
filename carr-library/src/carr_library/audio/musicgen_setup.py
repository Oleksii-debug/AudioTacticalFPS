"""Explicit local MusicGen setup from a reviewed native ZIP and fixed models.

No executable, package installer or model is run during setup. The full
runtime/model inventory is admitted before one local profile is registered.
"""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import ssl
import stat
import sys
import tempfile
import time
from urllib.parse import urlsplit
import urllib.request
import zipfile

from .jobs import (atomic_json, checked_directory, regular_file, publish_noreplace,
                   _replacement_identity, verified_reader)
from .model_manifest import (LocalModelManifest, ModelManifestError, digest_file, local_path,
                             MAX_MODEL_FILES, MAX_MODEL_DIRECTORY_ENTRIES, MAX_MODEL_MANIFEST_BYTES)
from .paths import filename_component
from .musicgen_assets import ASSETS, AUDIOCRAFT_REVISION, MODEL_REVISION, T5_REVISION, WINDOWS_RUNTIME
from ..data_paths import guard_data_directory
from ..operations import ResourceBroker, ResourceRequest
from ..runtime_settings import EngineProfileStore, _label

ENGINE = "musicgen"
PACK_SCHEMA = "resonance-musicgen-runtime-pack/1"
GIB = 1024 ** 3
HOSTS = frozenset(("huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs.hf.co",
                  "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co", "cas-bridge.xethub.hf.co",
                  "us.aws.cdn.hf.co", "eu.aws.cdn.hf.co"))


def _stop(cancelled):
    if cancelled():
        raise InterruptedError("MusicGen setup was cancelled.")


def _runtime():
    value = WINDOWS_RUNTIME
    fields = {"archive_sha256", "archive_bytes", "manifest_sha256", "source_commit", "workflow_run_id",
              "files", "unpacked_bytes"}
    if (type(value) is not dict or set(value) != fields
            or any(type(value[key]) is not int or value[key] <= 0 for key in
                   ("archive_bytes", "workflow_run_id", "files", "unpacked_bytes"))
            or value["files"] + 16 > MAX_MODEL_FILES
            or value["archive_bytes"] > 4 * GIB or value["unpacked_bytes"] > 8 * GIB
            or any(type(value[key]) is not str or re.fullmatch("[0-9a-f]{64}", value[key]) is None
                   for key in ("archive_sha256", "manifest_sha256"))
            or type(value["source_commit"]) is not str
            or re.fullmatch("[0-9a-f]{40}", value["source_commit"]) is None):
        raise ModelManifestError("This version has no qualified MusicGen runtime release. Install the complete release before setup.")
    return dict(value)


def _asset_path(destination):
    if destination.startswith("t5/"):
        return "hf-cache/hub/models--t5-base/snapshots/" + T5_REVISION + "/" + destination[3:]
    return destination


def plan():
    if sys.platform != "win32" or platform.machine().casefold() not in ("amd64", "x86_64"):
        raise ModelManifestError("The reviewed MusicGen setup requires Windows x64.")
    runtime = _runtime()
    files = [{"path": _asset_path(destination), "bytes": size, "sha256": checksum,
              "url": "https://huggingface.co/" + repository + "/resolve/" + revision + "/" + name}
             for repository, revision, name, destination, size, checksum in ASSETS]
    return {"schema": "resonance-musicgen-setup/1", "engine": ENGINE, "runtime": runtime,
            "model": "facebook/musicgen-small", "model_revision": MODEL_REVISION,
            "license": "CC-BY-NC-4.0", "personal_noncommercial": True,
            "files": files, "download_bytes": sum(row["bytes"] for row in files),
            "disk_allowance_bytes": runtime["unpacked_bytes"] + sum(row["bytes"] for row in files)
                                    + 256 * 1024 ** 2,
            "automatic_runtime_download": False}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ModelManifestError("Duplicate runtime manifest field.")
        result[key] = value
    return result


def _name(value):
    if type(value) is not str or not value or "\\" in value or ":" in value:
        raise ModelManifestError("Invalid runtime archive member.")
    path = PurePosixPath(value)
    if path.is_absolute() or path.as_posix() != value:
        raise ModelManifestError("Noncanonical runtime archive member.")
    for part in value.split("/"):
        filename_component(part)
    return value


def _manifest(archive, reviewed):
    info = archive.getinfo("runtime-pack.json")
    if info.file_size > MAX_MODEL_MANIFEST_BYTES:
        raise ModelManifestError("Runtime archive manifest exceeds its byte allowance.")
    raw = archive.read(info)
    if hashlib.sha256(raw).hexdigest() != reviewed["manifest_sha256"]:
        raise ModelManifestError("Runtime archive manifest differs from the reviewed release.")
    document = json.loads(raw, object_pairs_hook=_unique)
    if (type(document) is not dict or document.get("schema") != PACK_SCHEMA
            or document.get("platform") != "windows-x64" or document.get("engine") != ENGINE
            or document.get("source_commit") != reviewed["source_commit"]
            or document.get("workflow_run_id") != reviewed["workflow_run_id"]
            or document.get("audiocraft_source") != AUDIOCRAFT_REVISION
            or document.get("model_revision") != MODEL_REVISION
            or document.get("model_id") != "facebook/musicgen-small"
            or document.get("model_files_included") is not False
            or document.get("generated_audio_included") is not False
            or document.get("unpacked_bytes") != reviewed["unpacked_bytes"]):
        raise ModelManifestError("Runtime archive provenance differs from the reviewed release.")
    rows = document.get("files")
    if type(rows) is not dict or len(rows) != reviewed["files"]:
        raise ModelManifestError("Runtime archive inventory count differs.")
    seen, directories, total = set(), set(), 0
    for name, row in rows.items():
        name = _name(name)
        if name.casefold() in seen:
            raise ModelManifestError("Aliased runtime archive files.")
        seen.add(name.casefold())
        if (type(row) is not dict or set(row) != {"bytes", "sha256"}
                or type(row["bytes"]) is not int or not 0 <= row["bytes"] <= reviewed["unpacked_bytes"]
                or type(row["sha256"]) is not str or re.fullmatch("[0-9a-f]{64}", row["sha256"]) is None):
            raise ModelManifestError("Invalid runtime archive inventory identity.")
        total += row["bytes"]
        directories.update(p.as_posix().casefold() for p in PurePosixPath(name).parents if p != PurePosixPath("."))
    if (total != reviewed["unpacked_bytes"] or seen & directories
            or len(seen) + len(directories) + 32 > MAX_MODEL_DIRECTORY_ENTRIES
            or "runtime-pack.json" in seen):
        raise ModelManifestError("Runtime archive inventory is incomplete or exceeds its directory allowance.")
    if not {"runtime/python.exe", "runtime/pythonw.exe", "SOURCE-MATERIALS.json"} <= set(rows):
        raise ModelManifestError("Runtime executable or retained source materials are missing.")
    return raw, rows


def _extract(path, stage, reviewed, *, cancelled, progress):
    archive_path = local_path(path)
    if regular_file(archive_path).st_size != reviewed["archive_bytes"]:
        raise ModelManifestError("Choose the exact reviewed MusicGen runtime ZIP.")
    with verified_reader(archive_path) as stream:
        checksum, count = hashlib.sha256(), 0
        while block := stream.read(1024 * 1024):
            _stop(cancelled)
            count += len(block)
            if count > reviewed["archive_bytes"]:
                raise ModelManifestError("The runtime ZIP grew during review.")
            checksum.update(block)
            progress("Runtime ZIP", count, reviewed["archive_bytes"])
        if count != reviewed["archive_bytes"] or checksum.hexdigest() != reviewed["archive_sha256"]:
            raise ModelManifestError("The runtime ZIP differs from the exact reviewed SHA-256.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            members = archive.infolist()
            if len(members) != reviewed["files"] + 1:
                raise ModelManifestError("Runtime ZIP entry count differs from its reviewed release.")
            names = []
            for item in members:
                _stop(cancelled)
                names.append(_name(item.filename))
                mode = item.external_attr >> 16
                if item.is_dir() or item.flag_bits & 1 or stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                    raise ModelManifestError("Runtime ZIP contains a nonregular or encrypted entry.")
            if len(names) != len(set(name.casefold() for name in names)):
                raise ModelManifestError("Runtime ZIP contains aliased entries.")
            raw, rows = _manifest(archive, reviewed)
            if set(names) != set(rows) | {"runtime-pack.json"}:
                raise ModelManifestError("Runtime ZIP contains missing or unlisted files.")
            for index, (name, record) in enumerate(sorted(rows.items()), 1):
                _stop(cancelled)
                if archive.getinfo(name).file_size != record["bytes"]:
                    raise ModelManifestError("Runtime ZIP file length differs from its inventory.")
                target = stage.joinpath(*PurePosixPath(name).parts)
                checked_directory(target.parent, create=True)
                checksum, count = hashlib.sha256(), 0
                with archive.open(name) as incoming, target.open("xb") as output:
                    while block := incoming.read(1024 * 1024):
                        _stop(cancelled)
                        count += len(block)
                        if count > record["bytes"]:
                            raise ModelManifestError("Runtime ZIP file exceeds its allowance.")
                        checksum.update(block)
                        output.write(block)
                    output.flush()
                    os.fsync(output.fileno())
                if count != record["bytes"] or checksum.hexdigest() != record["sha256"]:
                    raise ModelManifestError("Runtime ZIP file failed its exact byte check.")
                progress("Runtime files", index, len(rows))
            with (stage / "runtime-pack.json").open("xb") as output:
                output.write(raw)
    return {**{name: row["sha256"] for name, row in rows.items()},
            "runtime-pack.json": hashlib.sha256(raw).hexdigest()}


def _url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in HOSTS or parsed.port not in (None, 443)
            or parsed.username is not None or parsed.password is not None or parsed.fragment):
        raise ModelManifestError("The fixed model download redirected outside reviewed HTTPS hosts.")
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 4
    max_repeats = 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _download(row, target, *, cancelled, progress):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                        urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(_url(row["url"]), headers={
        "User-Agent": "Resonance-explicit-MusicGen-setup/1", "Accept-Encoding": "identity"})
    checked_directory(target.parent, create=True)
    deadline, checksum, count = time.monotonic() + 3600, hashlib.sha256(), 0
    with target.open("xb") as output, opener.open(request, timeout=10) as response:
        _url(response.geturl())
        if response.status != 200 or response.headers.get("Content-Encoding") not in (None, "identity"):
            raise ModelManifestError("The model server did not return one complete unencoded file.")
        while True:
            _stop(cancelled)
            if time.monotonic() >= deadline:
                raise TimeoutError("The MusicGen model download exceeded its time budget.")
            block = response.read1(min(1024 * 1024, row["bytes"] - count + 1))
            if not block:
                break
            count += len(block)
            if count > row["bytes"]:
                raise ModelManifestError("The model download exceeded its exact byte allowance.")
            if shutil.disk_usage(target.parent).free < len(block) + 256 * 1024 ** 2:
                raise OSError("MusicGen setup stopped to preserve free disk space.")
            checksum.update(block)
            output.write(block)
            progress(row["path"], count, row["bytes"])
        _stop(cancelled)
        if count != row["bytes"] or checksum.hexdigest() != row["sha256"]:
            raise ModelManifestError("A MusicGen model file differs from its pinned size or SHA-256.")
        output.flush()
        os.fsync(output.fileno())


def install(library_root, destination, archive, approved_plan, *, approved=False,
            profile_name="MusicGen-small", cancelled=lambda: False, progress=lambda *_: None):
    if approved is not True:
        raise PermissionError("Approve the local runtime, model downloads and personal noncommercial profile first.")
    if type(approved_plan) is not dict or approved_plan != plan():
        raise ModelManifestError("The reviewed MusicGen setup plan changed.")
    _stop(cancelled)
    profile_name = _label(profile_name)
    library = checked_directory(guard_data_directory(Path(library_root)))
    database = local_path(library / "library.sqlite")
    initial_database = regular_file(database)
    if initial_database.st_nlink != 1:
        raise ModelManifestError("The selected library database is not an independent regular file.")
    database_identity = (initial_database.st_dev, initial_database.st_ino)
    def library_cancelled():
        current = regular_file(database)
        if ((current.st_dev, current.st_ino) != database_identity or current.st_nlink != 1
                or os.path.lexists(library / ".restore-incomplete")):
            raise ModelManifestError("The selected library changed during MusicGen setup.")
        return cancelled()
    if os.path.lexists(library / ".restore-incomplete"):
        raise ModelManifestError("Finish restoring the library before adding local engines.")
    store = EngineProfileStore(library)
    store.snapshot()
    if any(row.name.casefold() == profile_name.casefold() for row in store.snapshot().profiles):
        raise ModelManifestError("Choose a distinct local profile name.")
    output = local_path(destination, must_exist=False)
    products = [Path(__file__).absolute().parents[2]]
    from ..native_runtime import _discover, _bundle_admission
    bundle = _discover()
    if bundle is not None:
        _, outer_digest = _bundle_admission(bundle)
        if outer_digest is not None:
            products.append(bundle)
    if (output.is_relative_to(library) or library.is_relative_to(output)
            or any(output.is_relative_to(product) or product.is_relative_to(output) for product in products)):
        raise ModelManifestError("Choose a new model folder outside the library and application.")
    if os.path.lexists(output):
        raise FileExistsError("Choose a new MusicGen folder; existing files are never overwritten.")
    parent = checked_directory(output.parent)
    parent_info = parent.stat()
    parent_identity = parent_info.st_dev, parent_info.st_ino
    broker = ResourceBroker.for_app(library, cancelled=cancelled)
    request = ResourceRequest(cpu_slots=1, memory_bytes=128 * 1024 ** 2,
                              disk_bytes=approved_plan["disk_allowance_bytes"], disk_path=parent)
    with broker.reserve(request, operation_id="musicgen-setup", cancelled=cancelled, timeout=0):
        stage = Path(tempfile.mkdtemp(prefix=".musicgen-", dir=parent))
        owner = stage.stat()
        try:
            files = _extract(archive, stage, approved_plan["runtime"], cancelled=cancelled, progress=progress)
            for row in approved_plan["files"]:
                _download(row, stage.joinpath(*PurePosixPath(row["path"]).parts), cancelled=cancelled, progress=progress)
                files[row["path"]] = row["sha256"]
            cache = {"hf-cache/hub/models--t5-base/refs/main": T5_REVISION.encode("ascii"),
                     "hf-cache/hub/version.txt": b"1"}
            for name, raw in cache.items():
                path = stage.joinpath(*PurePosixPath(name).parts)
                checked_directory(path.parent, create=True)
                with path.open("xb") as output_file:
                    output_file.write(raw)
                files[name] = hashlib.sha256(raw).hexdigest()
            atomic_json(stage / "local-model.json", {
                "schema_version": 1, "engine": ENGINE, "model_id": "facebook/musicgen-small",
                "revision": MODEL_REVISION, "license": "CC-BY-NC-4.0",
                "license_accepted": True, "trusted_weights": True, "personal_noncommercial": True,
                "files": files, "settings": {"source_revision": AUDIOCRAFT_REVISION, "device": "cpu",
                                             "python": "runtime/python.exe", "timeout_seconds": 600}})
            manifest = LocalModelManifest.load(stage / "local-model.json", engine=ENGINE)
            manifest.verify(cancelled=cancelled, require_complete=True, require_unlinked=True)
            store.snapshot()
            _stop(library_cancelled)
            publish_noreplace(stage, output, cancelled=cancelled,
                expected_stage_identity=_replacement_identity(stage.stat()), expected_parent_identity=parent_identity)
            try:
                profile = store.register(output / "local-model.json", name=profile_name,
                    expected_sha256=manifest.manifest_sha256, cancelled=library_cancelled)
                if store.snapshot().profile(profile.id) != profile:
                    raise ModelManifestError("The local registration changed after setup.")
                return profile
            except Exception as error:
                raise ModelManifestError("The verified MusicGen runtime is retained at " + str(output)
                    + ". Registration did not finish: " + str(error)) from error
        finally:
            if os.path.lexists(stage):
                current, current_parent = stage.lstat(), checked_directory(parent).stat()
                if ((current.st_dev, current.st_ino) == (owner.st_dev, owner.st_ino)
                        and (current_parent.st_dev, current_parent.st_ino) == parent_identity
                        and stat.S_ISDIR(current.st_mode)):
                    shutil.rmtree(stage)
