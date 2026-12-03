"""Install or select the actually qualified owner-supplied recognition package.

The native picker supplies a local archive or directory, never an executable
command, download address or checksum. Import only verifies and copies bytes;
the existing transcription service owns every later explicit recognition job.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from hashlib import sha256
import os
from pathlib import Path
import shutil
import stat
import tempfile
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from .audio.jobs import (
    _replacement_identity, checked_directory, file_identity, publish_noreplace,
    regular_file, verified_reader,
)
from .audio.model_manifest import (
    LocalModelManifest, MAX_MODEL_FILES, MAX_MODEL_MANIFEST_BYTES, _relative, local_path,
)
from .local_companion_install import _cancel
from .runtime_settings import EngineProfileStore
from .transcription_receipt import DEFAULT_SETTINGS, validate_settings
from .transcription_service import review_runtime

# Independently observed in private Windows run 47053701345, job 144071711216:
# original worker, seven actual inputs, 28 verified exports and unchanged files.
# These identities contain no private source, assets or download credentials.
QUALIFIED_MANIFESTS = frozenset((
    "1b0cf0b09aa47a43792c18826afaa82146378f4fab34f535272f61d23f40e3d1",
))
QUALIFIED_ARCHIVES = {
    "751c0ab7e7cc3a88b10886e164dcfb85a64f345669973b61a81769ebe8bb0548": {
        "bytes": 560754534,
        "manifest_sha256": "1b0cf0b09aa47a43792c18826afaa82146378f4fab34f535272f61d23f40e3d1",
    },
}
MANIFEST = "runtime-manifest.json"
ARCHIVE_PREFIX = "Resonance-ASR-Windows/"
MAX_EXPANDED_BYTES = 8 * 1024**3
CHUNK = 1024**2


def _host():
    from .installed_setup import _running_installation
    return _running_installation()[0]


def _notify(progress, phase, completed=None, total=None):
    if progress is not None:
        try:
            progress({"phase": phase, "completed": completed, "total": total})
        except Exception:
            # Presentation is an observer. Cancellation has its own callback.
            pass


def _parent_identity(path):
    info = checked_directory(path).lstat()
    return info.st_dev, info.st_ino


def _separate(root, library, application):
    for retained in (library, application):
        if root.is_relative_to(retained) or retained.is_relative_to(root):
            raise ValueError("Keep the recognition package separate from the library and application.")


@contextmanager
def _owned_directory(parent, expected):
    """Remove only our retained temporary directory under the admitted parent."""
    if _parent_identity(parent) != expected:
        raise ValueError("The recognition installation parent changed.")
    work = Path(tempfile.mkdtemp(prefix=".resonance-recognition-", dir=parent))
    identity = _parent_identity(work)
    failure = None
    try:
        if _parent_identity(parent) != expected:
            raise ValueError("The recognition installation parent changed.")
        yield work
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            if (_parent_identity(parent) != expected
                    or _parent_identity(work) != identity):
                raise RuntimeError("The temporary recognition directory changed; ambiguous files were retained.")
            shutil.rmtree(work)
        except (OSError, ValueError, RuntimeError) as cleanup:
            if failure is None:
                raise
            failure.add_note("Temporary recognition cleanup did not remove an ambiguous directory: " + str(cleanup))


def _settings(manifest, current):
    values = validate_settings(dict(DEFAULT_SETTINGS) if current is None else current)
    declared = manifest.settings
    values = dict(values, model=declared.get("model"))
    for field, choices, fallback in (
        ("device", declared.get("devices", ["cpu"]), "cpu"),
        ("compute_type", declared.get("compute_types", ["int8"]), "int8"),
        ("task", declared.get("tasks", ["transcribe"]), "transcribe"),
    ):
        if type(choices) is not list or fallback not in choices:
            raise ValueError("The qualified recognition package has an unsupported processing profile.")
        if values[field] not in choices:
            values[field] = fallback
    if values["language"] != "auto" and values["language"] not in declared.get("languages", []):
        values["language"] = "auto"
    return validate_settings(values)


def _review(path, settings, cancelled, progress, *, expected=None):
    _cancel(cancelled)
    manifest = LocalModelManifest.load(path, engine="supplied-whisper", expected_sha256=expected)
    if manifest.manifest_sha256 not in QUALIFIED_MANIFESTS:
        raise ValueError("This recognition package has not been qualified for this application.")
    _notify(progress, "verifying")
    return review_runtime(path, _settings(manifest, settings),
                          expected_sha256=manifest.manifest_sha256, cancelled=cancelled)


def _register(store, root, reviewed, name, cancelled, progress, outcome):
    _cancel(cancelled)
    manifest_path = root / MANIFEST
    checksum = reviewed.manifest.manifest_sha256
    snapshot = store.snapshot()
    same = next((row for row in snapshot.profiles
                 if row.engine == "supplied-whisper" and row.manifest_path == str(manifest_path)
                 and row.manifest_sha256 == checksum), None)
    if same is not None:
        label = same.name
    else:
        base = name or "Local recognition (" + reviewed.settings["model"] + ")"
        names = {row.name.casefold() for row in snapshot.profiles}
        label, index = base, 2
        while label.casefold() in names:
            label = base + " (" + str(index) + ")"
            index += 1
    _notify(progress, "registering")
    profile = store.register(manifest_path, name=label, expected_sha256=checksum,
                             enabled=True, cancelled=cancelled)
    return {"status": "VERIFIED", "outcome": outcome, "root": str(root),
            "manifest_sha256": checksum, "profile": profile,
            "settings": reviewed.settings, "recognition_started": False}


def select_installed(root, library_root, *, approved=False, settings=None, name=None,
                     cancelled=lambda: False, progress=None):
    """Register an explicitly chosen qualified directory without executing it."""
    if approved is not True:
        raise PermissionError("Approve selection of this local recognition package.")
    _cancel(cancelled)
    application = local_path(_host())
    store = EngineProfileStore(library_root)
    root = checked_directory(local_path(root))
    _separate(root, store.library_root, application)
    reviewed = _review(root / MANIFEST, settings, cancelled, progress)
    return _register(store, root, reviewed, name, cancelled, progress, "SELECTED")


def _entries(archive):
    rows = archive.infolist()
    if not 1 <= len(rows) <= MAX_MODEL_FILES + 1:
        raise ValueError("The recognition ZIP exceeds its file allowance.")
    result, folded, total = {}, set(), 0
    for row in rows:
        name = row.filename
        if not name.startswith(ARCHIVE_PREFIX):
            raise ValueError("The recognition ZIP contains a path outside its package.")
        relative = name[len(ARCHIVE_PREFIX):]
        _relative(relative)
        mode = stat.S_IFMT(row.external_attr >> 16)
        if (row.orig_filename != name or row.is_dir() or row.flag_bits & 1
                or row.external_attr & 0x10 or mode not in (0, stat.S_IFREG)
                or row.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
                or relative.casefold() in folded):
            raise ValueError("Recognition ZIP entries must be ordinary unaliased files.")
        total += row.file_size
        if total > MAX_EXPANDED_BYTES:
            raise ValueError("The recognition ZIP exceeds its expanded byte allowance.")
        result[relative] = row
        folded.add(relative.casefold())
    for name in folded:
        parts = name.split("/")
        if any("/".join(parts[:index]) in folded for index in range(1, len(parts))):
            raise ValueError("The recognition ZIP contains a file/directory alias.")
    if MANIFEST not in result or result[MANIFEST].file_size > MAX_MODEL_MANIFEST_BYTES:
        raise ValueError("The recognition ZIP has no bounded complete runtime manifest.")
    return result, total


def install_package(archive_path, output, library_root, *, approved=False, settings=None,
                    name=None, cancelled=lambda: False, progress=None):
    """Copy one fixed private archive into a new directory and register it.

    The held source is closed and rechecked before identity-bound exclusive
    publication. Cancellation can retain an already committed package, but never
    starts recognition or deletes/replaces an existing installation.
    """
    if approved is not True:
        raise PermissionError("Approve installation of this local recognition package.")
    _cancel(cancelled)
    application = local_path(_host())
    store = EngineProfileStore(library_root)
    output = local_path(output, must_exist=False)
    _separate(output, store.library_root, application)
    parent_identity = _parent_identity(output.parent)
    if os.path.lexists(output):
        raise FileExistsError("Choose a new recognition installation folder.")
    archive_path = local_path(archive_path)
    if archive_path.is_relative_to(output):
        raise ValueError("Keep the supplied recognition ZIP outside its destination.")
    info = regular_file(archive_path)
    if (info.st_nlink != 1
            or info.st_size not in {row["bytes"] for row in QUALIFIED_ARCHIVES.values()}):
        raise ValueError("Choose the complete qualified recognition ZIP.")
    with ExitStack() as held:
        stream = held.enter_context(verified_reader(archive_path, expected_identity=file_identity(info)))
        digest, count = sha256(), 0
        _notify(progress, "checking", 0, info.st_size)
        for block in iter(lambda: stream.read(CHUNK), b""):
            _cancel(cancelled)
            count += len(block)
            if count > info.st_size:
                raise ValueError("The recognition ZIP changed while reading.")
            digest.update(block)
            _notify(progress, "checking", count, info.st_size)
        _cancel(cancelled)
        pin = QUALIFIED_ARCHIVES.get(digest.hexdigest())
        if pin is None or count != info.st_size or count != pin["bytes"]:
            raise ValueError("The recognition ZIP differs from the qualified package.")
        checksum = pin["manifest_sha256"]
        if checksum not in QUALIFIED_MANIFESTS:
            raise ValueError("The recognition ZIP has no admitted runtime identity.")
        stream.seek(0)
        with _owned_directory(output.parent, parent_identity) as work:
            stage = work / "package"
            stage.mkdir()
            with ZipFile(stream) as archive:
                entries, total = _entries(archive)
                if shutil.disk_usage(output.parent).free < total + 64 * CHUNK:
                    raise OSError("The selected drive has insufficient space for the recognition package.")
                with archive.open(entries[MANIFEST]) as incoming:
                    manifest_bytes = incoming.read(MAX_MODEL_MANIFEST_BYTES + 1)
                if sha256(manifest_bytes).hexdigest() != checksum:
                    raise ValueError("The archived recognition manifest differs from its qualified identity.")
                with (stage / MANIFEST).open("xb") as outgoing:
                    outgoing.write(manifest_bytes)
                manifest = LocalModelManifest.load(stage / MANIFEST, engine="supplied-whisper",
                                                   expected_sha256=checksum)
                expected = dict(manifest.files)
                if set(entries) != set(expected) | {MANIFEST}:
                    raise ValueError("The recognition ZIP does not match its complete manifest.")
                completed = len(manifest_bytes)
                _notify(progress, "extracting", completed, total)
                for relative, row in entries.items():
                    _cancel(cancelled)
                    if relative == MANIFEST:
                        continue
                    target = stage.joinpath(*_relative(relative).parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    observed, size = sha256(), 0
                    with archive.open(row) as incoming, target.open("xb") as outgoing:
                        for block in iter(lambda: incoming.read(CHUNK), b""):
                            _cancel(cancelled)
                            size += len(block)
                            if size > row.file_size:
                                raise ValueError("A recognition ZIP entry exceeded its declared size.")
                            outgoing.write(block)
                            observed.update(block)
                            completed += len(block)
                            _notify(progress, "extracting", completed, total)
                    if size != row.file_size or observed.hexdigest() != expected[relative]:
                        raise ValueError("A recognition ZIP entry differs from its retained source.")
                if completed != total:
                    raise ValueError("The recognition ZIP has an incomplete expanded inventory.")
            stage_identity = _replacement_identity(checked_directory(stage).lstat())
            reviewed = _review(stage / MANIFEST, settings, cancelled, progress, expected=checksum)
            # Closing every held input rechecks its identity before publication.
            held.close()
            publish_noreplace(stage, output, cancelled=cancelled,
                expected_parent_identity=parent_identity, expected_stage_identity=stage_identity)
    _cancel(cancelled)
    try:
        return _register(store, output, reviewed, name, cancelled, progress, "INSTALLED")
    except InterruptedError:
        raise
    except Exception as error:
        raise RuntimeError("Recognition package files remain at " + str(output)
                           + "; registration did not complete. Select that installed folder to retry.") from error
