"""Read-only admission and verdicts for one exact native bridge qualification.

This module executes no subprocess, installer, application import or database
operation. Its return value is an observed test input, never update authority.
The native driver separately repeats the committed wheel/Git oracle, and actual
updates still use the normal TUF and protected-anchor entry points.
"""
from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import stat
import tarfile
from zipfile import ZIP_STORED, ZipFile

A0 = "665acf2c1fdb5a30a05ef31c482eb02dcaf1e141"
A5 = "091a38bcb776c616e1f734a9064315ec19b1dd8d"
B6 = "457b7cc2ce1c2f7b4c19b149a7acbda2b604edb9"
SOURCES = {
    "a0": dict(commit=A0, tree="7113483d1d6287ed60c5115704232d66f7dde501", schema=5),
    "a5": dict(commit=A5, tree="dbdca6b4d9a465778f9aa43f446783ce6f3eb760",
               source_tree="b4e5abbcb8ec9475c9dcfef2916989211406c3c4", schema=5),
    "b6": dict(commit=B6, tree="4cae621ab52422bb8bf690599152bb56f0d227a8",
               source_tree="074eab0267df21367d12a45dea9591d047197cac", schema=6),
}
FINGERPRINTS = {
    5: "c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220",
    6: "0b51b7397dd908ac4123065a7bf6046d659a5cf93cd5e4d511313d248d545fcf",
}
A_SUITES = [
    "tests/security/test_schema5_capacity_review.py",
    "tests/storage/test_schema5_capacity_backup.py",
    "tests/storage/test_backup_boundary.py",
    "tests/storage/test_backup_content_revalidation.py",
    "tests/storage/test_backup_assistant_state.py",
    "tests/storage/test_backup_productivity_state.py",
    "tests/storage/test_backup_pending_integration.py",
    "tests/storage/test_backup_recovery_and_verify.py",
    "tests/storage/test_backup_reading_state.py",
    "tests/storage/test_backup_schema_identity.py",
    "tests/storage/test_backup_source_binding_review.py",
    "tests/storage/test_backup_v3_compatibility.py",
    "tests/storage/test_backup_unified_audio.py",
    "tests/storage/test_complete_pending_backup.py",
    "tests/storage/test_crash_backup.py",
    "tests/storage/test_canonical_common_backup.py",
    "tests/storage/test_legacy_reading_backup.py",
    "tests/storage/test_library_backup.py",
    "tests/storage/test_owned_v5_backup.py",
    "tests/storage/test_library_backup_reading_state.py",
    "tests/storage/test_recording_backup.py",
    "tests/storage/test_transcription_backup.py",
    "tests/ingest/test_asset_copy.py",
    "tests/ingest/test_catalog_asset_copy.py",
    "tests/ingest/test_writer_guard.py",
    "tests/storage/test_pending_backup.py",
    "tests/security/test_schema_transition_review.py",
    "tests/security/test_schema_transition_package.py",
    "tests/security/test_schema_transition_data.py",
    "tests/security/test_schema_transition_publication.py",
    "tests/security/test_schema_transition_database_copy.py",
    "tests/security/test_schema_transition_managed.py",
    "tests/ingest/test_writer_lease.py",
    "tests/storage/test_owned_v5_constructor.py",
    "tests/operations/test_schema_maintenance_gate.py",
    "tests/packaging/test_schema_bridge_host.py",
    "tests/security/test_schema_transition_command.py",
    "tests/operations/test_resources.py",
    "tests/operations/test_policy.py",
    "tests/operations/test_portable_policy_location.py",
    "tests/security/test_updates.py",
    "tests/security/test_installation.py",
    "tests/security/test_managed_installation.py",
    "tests/security/test_schema_transition_snapshot_mutex.py",
    "tests/audio/test_capture_startup_ownership.py",
    "tests/audio/test_capture_ownership.py",
    "tests/audio/test_owned_audio_processes.py",
    "tests/audio/test_subprocess_environment.py",
    "tests/security/test_schema_transition_admission_snapshot.py"
]
A_CASE_COUNTS = {
    "tests/audio/test_capture_ownership.py": 31,
    "tests/audio/test_capture_startup_ownership.py": 6,
    "tests/audio/test_owned_audio_processes.py": 26,
    "tests/audio/test_subprocess_environment.py": 3,
    "tests/ingest/test_asset_copy.py": 9,
    "tests/ingest/test_catalog_asset_copy.py": 8,
    "tests/ingest/test_writer_guard.py": 12,
    "tests/ingest/test_writer_lease.py": 10,
    "tests/operations/test_policy.py": 19,
    "tests/operations/test_portable_policy_location.py": 10,
    "tests/operations/test_resources.py": 19,
    "tests/operations/test_schema_maintenance_gate.py": 5,
    "tests/packaging/test_schema_bridge_host.py": 35,
    "tests/security/test_installation.py": 21,
    "tests/security/test_managed_installation.py": 33,
    "tests/security/test_schema_transition_admission_snapshot.py": 8,
    "tests/security/test_schema_transition_command.py": 28,
    "tests/security/test_schema_transition_data.py": 8,
    "tests/security/test_schema_transition_database_copy.py": 1,
    "tests/security/test_schema_transition_managed.py": 38,
    "tests/security/test_schema_transition_package.py": 14,
    "tests/security/test_schema_transition_publication.py": 17,
    "tests/security/test_schema_transition_review.py": 37,
    "tests/security/test_schema_transition_snapshot_mutex.py": 11,
    "tests/security/test_schema5_capacity_review.py": 2,
    "tests/security/test_updates.py": 23,
    "tests/storage/test_backup_assistant_state.py": 28,
    "tests/storage/test_backup_boundary.py": 6,
    "tests/storage/test_backup_content_revalidation.py": 3,
    "tests/storage/test_backup_pending_integration.py": 16,
    "tests/storage/test_backup_productivity_state.py": 6,
    "tests/storage/test_backup_reading_state.py": 40,
    "tests/storage/test_backup_recovery_and_verify.py": 13,
    "tests/storage/test_backup_schema_identity.py": 27,
    "tests/storage/test_backup_source_binding_review.py": 3,
    "tests/storage/test_backup_unified_audio.py": 18,
    "tests/storage/test_backup_v3_compatibility.py": 9,
    "tests/storage/test_canonical_common_backup.py": 37,
    "tests/storage/test_complete_pending_backup.py": 2,
    "tests/storage/test_crash_backup.py": 5,
    "tests/storage/test_legacy_reading_backup.py": 16,
    "tests/storage/test_library_backup_reading_state.py": 54,
    "tests/storage/test_library_backup.py": 38,
    "tests/storage/test_owned_v5_backup.py": 3,
    "tests/storage/test_owned_v5_constructor.py": 4,
    "tests/storage/test_pending_backup.py": 37,
    "tests/storage/test_recording_backup.py": 13,
    "tests/storage/test_schema5_capacity_backup.py": 7,
    "tests/storage/test_transcription_backup.py": 27
}
B_PROOF_IDENTITY = {
    "product": {
        "commit": "457b7cc2ce1c2f7b4c19b149a7acbda2b604edb9",
        "tree": "4cae621ab52422bb8bf690599152bb56f0d227a8",
        "source_tree": "074eab0267df21367d12a45dea9591d047197cac",
        "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
        "ci_check_blob": "889d7f304b532f5a2d97a91b92f55e72a642527a"
    },
    "control_commit": "b8ea8f0314e01787ff85e1f4319d3ee73af71d2e",
    "control_tree": "2379ed0e4681c92547e1153329e8df407d0092b0",
    "manifest_sha256": "4186c6d9c5f816431c1da3bcb96fa26145629007f2c247f32e37cd5fac8f36bf",
    "driver_sha256": "6a036582180483ab11dda41ba668f6787357c4d8c53db40b21858235a3c37077"
}
B_SOURCE_PHASES = ("identity", "common", "platform", "media", "loopback", "mixed", "final")

HOST_SCHEMA = "carr-native-schema-host-input/2"
INPUT_SCHEMA = "carr-native-schema-bridge-input/3"
RESULT_SCHEMA = "carr-native-schema-bridge/1"
FAULT = "Installed B did not complete the fixed staged-data health helper."
HELPERS = {
    "maintenance.py": "carr-library/packaging/windows_installer/maintenance.py",
    "installation_lease.py": "carr-library/src/carr_library/installation_lease.py",
    "bundle_verifier.py": "carr-library/packaging/install_windows.py",
    "managed_installation.py": "carr-library/src/carr_library/managed_installation.py",
    "windows_job.py": "carr-library/src/carr_library/audio/windows_job.py",
    "cleanup.py": "carr-library/src/carr_library/audio/cleanup.py",
    "capture_types.py": "carr-library/src/carr_library/audio/capture_types.py",
}
SETUP_FIELDS = {
    "schema", "status", "source_commit", "bundle_manifest_sha256", "application_version",
    "template_sha256", "maintenance_sha256", "release_status", "authenticode_verified",
    "windows_installation_verified", "nvda_verified", "setup_sha256", "setup_bytes",
    "toolchain", "managed_upgrade_protocol",
}
TARGET_FIELDS = {
    "schema", "kind", "source_commit", "application_version", "target", "bytes", "sha256",
    "setup_sha256", "setup_receipt_sha256", "bundle_manifest_sha256",
    "managed_upgrade_protocol", "publisher_authority", "native_update", "audio_transfer_payload",
}
REQUIRED_STEPS = (
    "all_inputs_admitted", "a0_source_baseline_installed", "a0_public_data_created",
    "ordinary_a0_to_a5_complete", "ordinary_a5_refuses_schema6", "a5_external_host_bound",
    "staged_writer_handshake", "fixed_staged_helper_nonzero",
    "precommit_a5_and_v5_restored", "a5_reopens_restored_data", "rollback_recovery_verified",
    "pre_migration_backup_verified", "fresh_signed_transition_complete",
    "installed_b_public_edits", "committed_recovery_preserves_current_bytes",
    "installed_b_reopens_current_data", "standard_uninstall_complete",
    "owned_credential_removed", "all_owned_children_quiescent", "inputs_unchanged",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checksum(value):
    require(type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None,
            "A complete lowercase SHA256 is required.")
    return value


def integer(value, minimum, maximum):
    require(type(value) is int and minimum <= value <= maximum, "Invalid bounded integer.")
    return value


def object_fields(value, fields, label):
    require(type(value) is dict and set(value) == set(fields), "Unexpected " + label + " fields.")
    return value


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON field.")
        result[key] = value
    return result


def decode(raw, maximum=2 * 1024**2):
    require(type(raw) is bytes and 0 < len(raw) <= maximum, "JSON exceeds its finite bound.")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def plain(path, *, directory=False):
    path = Path(path)
    require(path.is_absolute() and ".." not in path.parts and path != Path(path.anchor)
            and not str(path).startswith(("\\\\", "//")), "Use direct absolute local paths.")
    for parent in reversed(path.parents):
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "A native input parent is redirected.")
    info = path.lstat()
    require(not getattr(info, "st_file_attributes", 0) & 0x400 and
            (stat.S_ISDIR(info.st_mode) if directory else
             stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
            "Native inputs require ordinary unlinked files and directories.")
    return info


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink)


def _open_reader(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) |
                 getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        return os.fdopen(fd, "rb")
    except BaseException as error:
        try:
            os.close(fd)
        except BaseException as secondary:
            error.add_note("Untransferred input descriptor close also failed: " + repr(secondary))
        raise


def write_new(path, raw, maximum):
    """Create only; first write/flush/fsync error survives owned-handle cleanup."""
    require(type(raw) is bytes and len(raw) <= maximum, "Evidence exceeds its finite bound.")
    plain(Path(path).parent, directory=True)
    stream = Path(path).open("xb")
    failure = None
    try:
        require(stream.write(raw) == len(raw), "Incomplete create-only evidence write.")
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        failure = error
    try:
        stream.close()
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note("Owned evidence close also failed: " + repr(error))
    if failure is not None:
        raise failure
    return sha256(raw).hexdigest()


def read_file(path, maximum, *, expected=None):
    """Preserve the first read failure if close also fails."""
    path = Path(path)
    before = plain(path)
    require(before.st_size <= maximum, "A native input exceeds its finite bound.")
    stream = _open_reader(path)
    failure, raw = None, None
    try:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Input changed on open.")
        raw = stream.read(maximum + 1)
        require(len(raw) == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(before),
                "Input changed during read.")
    except BaseException as error:
        failure = error
    try:
        stream.close()
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note("Input close also failed: " + repr(error))
    if failure is not None:
        raise failure
    require(stamp(plain(path)) == stamp(before), "Input pathname changed after read.")
    if expected is not None:
        require(sha256(raw).hexdigest() == checksum(expected), "Input SHA256 differs.")
    return raw


def file_digest(path, maximum):
    path = Path(path)
    before = plain(path)
    integer(before.st_size, 0, maximum)
    stream = _open_reader(path)
    failure, total, digest = None, 0, sha256()
    try:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Artifact changed on open.")
        while block := stream.read(1024 * 1024):
            total += len(block)
            require(total <= maximum, "Artifact grew beyond its finite bound.")
            digest.update(block)
        require(total == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(before),
                "Artifact changed during hashing.")
    except BaseException as error:
        failure = error
    try:
        stream.close()
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note("Artifact close also failed: " + repr(error))
    if failure is not None:
        raise failure
    require(stamp(plain(path)) == stamp(before), "Artifact pathname changed after hashing.")
    return dict(bytes=total, sha256=digest.hexdigest())


@dataclass(frozen=True)
class FileInput:
    path: Path
    bytes: int
    sha256: str

    def recheck(self, maximum):
        require(file_digest(self.path, maximum) == dict(bytes=self.bytes, sha256=self.sha256),
                "An admitted input changed.")
        return self


def admit_file(value, maximum):
    object_fields(value, ("path", "bytes", "sha256"), "file input")
    require(type(value["path"]) is str and "\x00" not in value["path"], "Invalid file path.")
    result = FileInput(Path(value["path"]), integer(value["bytes"], 1, maximum),
                       checksum(value["sha256"]))
    return result.recheck(maximum)



# This is the existing immutable product archive, independently retained by the
# preparer. A caller-provided inventory or resealed host receipt is never its
# authority. Actual observed archive size was 25,470,122 bytes; the read bound
# below remains finite and the exact SHA256 fixes every compressed byte.
PYTHON_ARCHIVE_SHA256 = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
PYTHON_ARCHIVE_MAX = 64 * 1024**2
RUNTIME_FILE_MAX = 256 * 1024**2
RUNTIME_TOTAL_MAX = 2 * 1024**3
RUNTIME_FILES_MAX = 50000


@contextmanager
def _closing_input(resource, label):
    """Close an owned parser stream without replacing its first failure."""
    failure = None
    try:
        yield resource
    except BaseException as error:
        failure = error
    try:
        resource.close()
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note(label + " close also failed: " + repr(error))
    if failure is not None:
        raise failure


def _runtime_member(name):
    require(type(name) is str and 0 < len(name) <= 4096 and "\\" not in name
            and not name.startswith("/") and not any(ord(ch) < 32 for ch in name),
            "Invalid pinned-runtime archive member.")
    parts = name.rstrip("/").split("/")
    reserved = {"CON", "PRN", "AUX", "NUL",
                *("COM" + str(i) for i in range(1, 10)),
                *("LPT" + str(i) for i in range(1, 10))}
    require(parts[0] == "python" and all(
        part and part not in (".", "..") and len(part) <= 255
        and part == part.rstrip(" .") and not any(ch in part for ch in '<>:"|?*')
        and part.split(".")[0].upper() not in reserved for part in parts),
        "The pinned runtime contains an unsafe or redirected path.")
    return "/".join(parts[1:])


def _runtime_layout(archive):
    require(archive.sha256 == PYTHON_ARCHIVE_SHA256,
            "The operator base must use the fixed product CPython archive.")
    raw = read_file(archive.path, PYTHON_ARCHIVE_MAX, expected=PYTHON_ARCHIVE_SHA256)
    require(len(raw) == archive.bytes, "The retained Python archive length differs.")
    files, directories, seen, total = {}, set(), set(), 0
    with _closing_input(io.BytesIO(raw), "Runtime archive memory") as source:
        with _closing_input(tarfile.open(fileobj=source, mode="r:gz"),
                            "Runtime archive parser") as package:
            for index, member in enumerate(package, 1):
                require(index <= RUNTIME_FILES_MAX and member.type in
                        (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE)
                        and not member.issparse(),
                        "The pinned runtime requires bounded ordinary archive entries.")
                relative = _runtime_member(member.name)
                alias = relative.casefold()
                require(alias not in seen, "The pinned runtime contains duplicate or aliased paths.")
                seen.add(alias)
                if member.isdir():
                    require(member.size == 0, "A runtime directory has a payload.")
                    if relative:
                        directories.add(relative)
                    continue
                require(relative and type(member.size) is int
                        and 0 <= member.size <= RUNTIME_FILE_MAX,
                        "A runtime file exceeds its finite bound.")
                total += member.size
                require(total <= RUNTIME_TOTAL_MAX, "The complete runtime exceeds its finite bound.")
                stream = package.extractfile(member)
                require(stream is not None, "A runtime file has no readable payload.")
                digest, count = sha256(), 0
                with _closing_input(stream, "Runtime member") as incoming:
                    while block := incoming.read(1024 * 1024):
                        count += len(block)
                        require(count <= member.size, "A runtime member grew during decoding.")
                        digest.update(block)
                require(count == member.size, "A runtime member is truncated.")
                files[relative] = dict(bytes=count, sha256=digest.hexdigest())
                parts = relative.split("/")
                directories.update("/".join(parts[:i]) for i in range(1, len(parts)))
    require("python.exe" in files and "python311.dll" in files,
            "The pinned runtime does not contain its actual base executable and Python DLL.")
    # Include implicit parents of explicit directory entries too, and reject
    # file/directory collisions after the complete authenticated archive parse.
    for directory in tuple(directories):
        parts = directory.split("/")
        directories.update("/".join(parts[:i]) for i in range(1, len(parts)))
    folded = {}
    for name, kind in [*((name, "file") for name in files),
                       *((name, "directory") for name in directories)]:
        old = folded.setdefault(name.casefold(), (name, kind))
        require(old == (name, kind), "A runtime path aliases another file or directory.")
    archive.recheck(PYTHON_ARCHIVE_MAX)
    return tuple((name, row["bytes"], row["sha256"]) for name, row in sorted(files.items())), \
        tuple(sorted(directories))


def _runtime_walk_error(error):
    raise error


def _runtime_inventory(root):
    root = Path(root)
    before = plain(root, directory=True)
    folders_seen, files, total = {"": stamp(before)}, {}, 0
    for current, folders, names in os.walk(root, followlinks=False, onerror=_runtime_walk_error):
        current = Path(current)
        relative = current.relative_to(root).as_posix()
        if relative == ".":
            relative = ""
        require(relative in folders_seen and stamp(plain(current, directory=True)) ==
                folders_seen[relative], "A runtime directory changed during its inventory.")
        folders.sort()
        for name in folders:
            path = current / name
            key = path.relative_to(root).as_posix()
            folders_seen[key] = stamp(plain(path, directory=True))
            require(len(folders_seen) + len(files) <= RUNTIME_FILES_MAX,
                    "The complete runtime inventory exceeds its entry bound.")
        for name in sorted(names):
            path = current / name
            key = path.relative_to(root).as_posix()
            row = file_digest(path, RUNTIME_FILE_MAX)
            total += row["bytes"]
            require(len(folders_seen) + len(files) < RUNTIME_FILES_MAX
                    and total <= RUNTIME_TOTAL_MAX,
                    "The complete runtime inventory exceeds its finite bounds.")
            files[key] = row
    for relative, identity in folders_seen.items():
        require(stamp(plain(root / relative, directory=True)) == identity,
                "The runtime directory tree changed during observation.")
    return tuple((name, row["bytes"], row["sha256"]) for name, row in sorted(files.items())), \
        tuple(sorted(name for name in folders_seen if name))


@dataclass(frozen=True)
class RuntimeInput:
    archive: FileInput
    root: Path
    files: tuple[tuple[str, int, str], ...]
    directories: tuple[str, ...]

    def value(self):
        return dict(archive=dict(path=str(self.archive.path), bytes=self.archive.bytes,
                                 sha256=self.archive.sha256), root=str(self.root))

    def recheck(self):
        require(self.archive.sha256 == PYTHON_ARCHIVE_SHA256,
                "The operator runtime is not the fixed product archive.")
        self.archive.recheck(PYTHON_ARCHIVE_MAX)
        require(_runtime_inventory(self.root) == (self.files, self.directories),
                "The actual operator base tree differs from the authenticated archive.")
        self.archive.recheck(PYTHON_ARCHIVE_MAX)
        return dict(schema="carr-native-operator-runtime-observation/1", **self.value(),
                    files=len(self.files), directories=len(self.directories),
                    bytes=sum(row[1] for row in self.files),
                    inventory_sha256=sha256(json_bytes(
                        dict(files=self.files, directories=self.directories))).hexdigest())

    def launcher(self):
        files = {name: dict(bytes=size, sha256=digest) for name, size, digest in self.files}
        # Exact CPython 3.11.18 Lib/venv/__init__.py chooses this installed
        # launcher, or its existing build-layout fallback, before shutil.copyfile.
        relative = "Lib/venv/scripts/nt/python.exe"
        if relative not in files:
            relative = "venvlauncher.exe"
        require(relative in files, "The authenticated base has no supported Windows venv launcher.")
        return files[relative]


def admit_runtime(value):
    object_fields(value, ("archive", "root"), "fixed operator runtime input")
    require(type(value["root"]) is str and "\x00" not in value["root"],
            "Invalid operator base path.")
    archive = admit_file(value["archive"], PYTHON_ARCHIVE_MAX)
    root = Path(value["root"])
    plain(root, directory=True)
    require(not archive.path.is_relative_to(root),
            "The retained archive must be outside its expanded runtime tree.")
    files, directories = _runtime_layout(archive)
    result = RuntimeInput(archive, root, files, directories)
    result.recheck()
    return result


def host_configuration(prefix, runtime, value):
    """Bind genuine venv configuration and stub to the authenticated base."""
    require(isinstance(runtime, RuntimeInput) and
            runtime.archive.sha256 == PYTHON_ARCHIVE_SHA256,
            "The operator host requires an admitted fixed runtime.")
    prefix = Path(prefix)
    plain(prefix, directory=True)
    require(not prefix.is_relative_to(runtime.root) and
            not runtime.root.is_relative_to(prefix),
            "The operator host and base runtime must be separate trees.")
    cfg = admit_file(value, 16 * 1024)
    require(cfg.path == prefix / "pyvenv.cfg", "The host configuration belongs to another venv.")
    raw = read_file(cfg.path, 16 * 1024, expected=cfg.sha256)
    fields = {}
    for line in raw.decode("utf-8").splitlines():
        require(line and "=" in line, "Unexpected venv configuration syntax.")
        key, item = (part.strip() for part in line.split("=", 1))
        require(key and item and key not in fields and "\x00" not in item,
                "Duplicate or empty venv configuration field.")
        fields[key] = item
    object_fields(fields, ("home", "include-system-site-packages", "version",
                          "executable", "command"), "fixed venv configuration")
    require(Path(fields["home"]) == runtime.root
            and Path(fields["executable"]) == runtime.root / "python.exe"
            and fields["version"] == "3.11.18"
            and fields["include-system-site-packages"] == "false",
            "The operator venv redirects or widens its fixed base runtime.")
    require(file_digest(prefix / "Scripts/python.exe", 64 * 1024**2) == runtime.launcher(),
            "The operator venv executable differs from the authenticated CPython launcher.")
    return cfg


def wheel_payload(wheel):
    raw = read_file(wheel.path, 64 * 1024**2, expected=wheel.sha256)
    result, total = {}, 0
    with ZipFile(io.BytesIO(raw)) as archive:
        seen = set()
        for info in archive.infolist():
            require(info.filename not in seen, "Duplicate wheel entry.")
            seen.add(info.filename)
            require(len(seen) <= 10000 and not info.flag_bits & 1, "Invalid bounded wheel.")
            if info.is_dir():
                continue
            total += info.file_size
            require(total <= 128 * 1024**2 and info.file_size <= 16 * 1024**2,
                    "Wheel payload exceeds its finite bound.")
            if info.filename.startswith(("carr_library/", "bootstrap/")):
                name = info.filename
                require("\\" not in name and not any(p in ("", ".", "..", "__pycache__")
                        for p in name.split("/")) and not name.endswith((".pyc", ".pyo")),
                        "Invalid runtime wheel path.")
                data = archive.read(info)
                result[name] = dict(bytes=len(data), sha256=sha256(data).hexdigest())
    require("carr_library/__init__.py" in result and "bootstrap/__init__.py" in result,
            "The wheel must contain both complete application packages.")
    return result


def _setup(value, source, setup, version):
    object_fields(value, SETUP_FIELDS, "setup receipt")
    require(type(value["schema"]) is int and value["schema"] == 1
            and value["status"] == "BUILT_NOT_INSTALLED"
            and value["source_commit"] == source
            and value["application_version"] == version
            and value["managed_upgrade_protocol"] == "carr-managed-upgrade/1"
            and value["release_status"] == "unsigned-private-candidate"
            and type(value["setup_bytes"]) is int
            and (value["setup_bytes"], value["setup_sha256"]) == (setup.bytes, setup.sha256),
            "The setup receipt does not bind this exact source and installer.")
    require(type(value["toolchain"]) is dict and bool(value["toolchain"]),
            "The actual installer toolchain receipt is required.")
    require(all(type(value[key]) is bool for key in (
        "authenticode_verified", "windows_installation_verified", "nvda_verified")),
        "Installer observations must be explicit booleans.")
    object_fields(value["maintenance_sha256"], HELPERS, "installer helper inventory")
    for item in (value["bundle_manifest_sha256"], value["template_sha256"],
                 *value["maintenance_sha256"].values()):
        checksum(item)
    return value


def _target(value, source, target, setup, setup_receipt, receipt):
    object_fields(value, TARGET_FIELDS, "target receipt")
    require(type(value["schema"]) is int and value["schema"] == 1
            and value["kind"] == "unsigned-managed-update-target"
            and value["source_commit"] == source
            and value["application_version"] == receipt["application_version"]
            and value["target"] == "managed-update.zip"
            and type(value["bytes"]) is int
            and (value["bytes"], value["sha256"]) == (target.bytes, target.sha256)
            and value["setup_sha256"] == setup.sha256
            and value["setup_receipt_sha256"] == setup_receipt.sha256
            and value["bundle_manifest_sha256"] == receipt["bundle_manifest_sha256"]
            and value["managed_upgrade_protocol"] == "carr-managed-upgrade/1"
            and value["publisher_authority"] == "NOT_PROVISIONED"
            and value["native_update"] == "NOT_RUN" and value["audio_transfer_payload"] is False,
            "The unsigned target receipt differs from the selected setup.")
    before = stamp(plain(target.path))
    with ZipFile(target.path) as archive:
        infos = archive.infolist()
        require(len(infos) == 2 and {i.filename for i in infos} ==
                {"ResonanceSetup.exe", "setup-build.json"}
                and all(i.compress_type == ZIP_STORED and not i.flag_bits & 1 for i in infos),
                "The target must contain only the admitted stored setup and receipt.")
        require(archive.getinfo("ResonanceSetup.exe").file_size == setup.bytes
                and archive.getinfo("setup-build.json").file_size == setup_receipt.bytes,
                "The target member lengths differ.")
        require(archive.read("setup-build.json") ==
                read_file(setup_receipt.path, 128 * 1024, expected=setup_receipt.sha256),
                "The target contains a different setup receipt.")
        digest, total = sha256(), 0
        with archive.open("ResonanceSetup.exe") as stream:
            while block := stream.read(1024 * 1024):
                total += len(block)
                require(total <= setup.bytes, "The embedded setup grew.")
                digest.update(block)
        require((total, digest.hexdigest()) == (setup.bytes, setup.sha256),
                "The target contains a different installer.")
    require(stamp(plain(target.path)) == before, "Target changed during member validation.")


@dataclass(frozen=True)
class BuildInput:
    role: str
    repository: Path
    wheel: FileInput
    wheel_receipt: FileInput
    setup: FileInput
    setup_receipt: FileInput
    target: FileInput | None
    target_receipt: FileInput | None
    version: str
    bundle_sha256: str


def admit_build(role, repository, value):
    object_fields(value, ("wheel", "wheel_receipt", "setup", "setup_receipt",
                          "target", "target_receipt"), "build input")
    plain(repository, directory=True)
    wheel = admit_file(value["wheel"], 64 * 1024**2)
    wheel_receipt = admit_file(value["wheel_receipt"], 128 * 1024)
    report = decode(read_file(wheel_receipt.path, 128 * 1024), 128 * 1024)
    fields = ("source_commit", "wheel_sha256", "project_name", "project_version",
              "payload_files", "required_runtime_files")
    # Genuine A retains its committed six-field oracle. The current B oracle
    # additionally returns the full repository tree, not the src subtree.
    if role == "b6":
        fields += ("source_tree",)
    object_fields(report, fields, "wheel source receipt")
    if role == "b6":
        require(report["source_tree"] == SOURCES[role]["tree"],
                "The B wheel receipt names another complete source tree.")
    source = SOURCES[role]["commit"]
    require(report["source_commit"] == source and report["wheel_sha256"] == wheel.sha256
            and report["project_name"] == "universal-research-library"
            and type(report["project_version"]) is str
            and re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}(?:[a-z0-9.]*)?", report["project_version"]),
            "The wheel source receipt differs from the exact selected source.")
    integer(report["payload_files"], 1, 10000)
    integer(report["required_runtime_files"], 1, report["payload_files"])
    wheel_payload(wheel)
    setup = admit_file(value["setup"], 16 * 1024**3)
    setup_receipt = admit_file(value["setup_receipt"], 128 * 1024)
    receipt = _setup(decode(read_file(setup_receipt.path, 128 * 1024), 128 * 1024),
                     source, setup, report["project_version"])
    target = target_receipt = None
    if role == "a0":
        require(value["target"] is None and value["target_receipt"] is None,
                "The A0 source baseline is installed directly; it has no update target.")
    else:
        target = admit_file(value["target"], 2 * 1024**3)
        target_receipt = admit_file(value["target_receipt"], 128 * 1024)
        _target(decode(read_file(target_receipt.path, 128 * 1024), 128 * 1024),
                source, target, setup, setup_receipt, receipt)
    return BuildInput(role, Path(repository), wheel, wheel_receipt, setup, setup_receipt,
                      target, target_receipt, report["project_version"], receipt["bundle_manifest_sha256"])


def inventory(root, *, maximum_files=10000, maximum_bytes=128 * 1024**2):
    root = Path(root)
    plain(root, directory=True)
    result, total = {}, 0
    for current, folders, files in os.walk(root, followlinks=False):
        for name in folders:
            plain(Path(current) / name, directory=True)
        folders[:] = sorted(name for name in folders if name != "__pycache__")
        for name in sorted(files):
            path = Path(current) / name
            require(not name.endswith((".pyc", ".pyo")), "Bytecode outside its cache is not admitted.")
            record = file_digest(path, 16 * 1024**2)
            total += record["bytes"]
            require(len(result) < maximum_files and total <= maximum_bytes,
                    "Package inventory exceeds its finite bound.")
            result[path.relative_to(root).as_posix()] = record
    return result


@dataclass(frozen=True)
class HostInput:
    role: str
    receipt: FileInput
    python: Path
    prefix: Path
    site_packages: Path
    python_sha256: str
    payload_sha256: str
    pyvenv_cfg: FileInput


def admit_host(role, value, build, runtime):
    require(role in ("a0", "a5"), "Only an exact A operator host is admitted.")
    receipt = admit_file(value, 128 * 1024)
    report = decode(read_file(receipt.path, 128 * 1024), 128 * 1024)
    object_fields(report, ("schema", "source_commit", "wheel_sha256", "python", "prefix",
                          "site_packages", "python_sha256", "python_version", "payload_sha256",
                          "runtime_root", "pyvenv_cfg"),
                  "independent host receipt")
    require(report["schema"] == HOST_SCHEMA and report["source_commit"] == SOURCES[role]["commit"]
            and report["wheel_sha256"] == build.wheel.sha256
            and report["python_version"] == [3, 11, 18]
            and report["runtime_root"] == str(runtime.root),
            "The independent operator host is not bound to this exact wheel and runtime.")
    require(all(type(report[k]) is str and "\x00" not in report[k]
                for k in ("python", "prefix", "site_packages")), "Invalid host paths.")
    python, prefix, site = (Path(report[k]) for k in ("python", "prefix", "site_packages"))
    plain(prefix, directory=True)
    plain(site, directory=True)
    require(python == prefix / "Scripts/python.exe" and site == prefix / "Lib/site-packages",
            "Use the explicitly prepared independent Windows venv.")
    cfg = host_configuration(prefix, runtime, report["pyvenv_cfg"])
    require(file_digest(python, 64 * 1024**2)["sha256"] == checksum(report["python_sha256"]),
            "The external host interpreter changed.")
    expected = wheel_payload(build.wheel)
    actual = {family + "/" + key: item for family in ("carr_library", "bootstrap")
              for key, item in inventory(site / family).items()}
    require(actual == expected and sha256(json_bytes(actual)).hexdigest() ==
            checksum(report["payload_sha256"]), "The independent installed host differs from its wheel.")
    cfg.recheck(16 * 1024)
    receipt.recheck(128 * 1024)
    return HostInput(role, receipt, python, prefix, site,
                     report["python_sha256"], report["payload_sha256"], cfg)


@dataclass(frozen=True)
class NativeInputs:
    builds: tuple[BuildInput, ...]
    hosts: tuple[HostInput, ...]
    runtime: RuntimeInput
    qualification: tuple[FileInput, ...]
    input_sha256: str

    def build(self, role):
        return next(item for item in self.builds if item.role == role)

    def host(self, role):
        return next(item for item in self.hosts if item.role == role)

    def recheck_runtime(self):
        # Called before every actual native command and after its full Job
        # family has settled. The expected tree comes only from the fixed tar.
        observed = self.runtime.recheck()
        rows = []
        for host in self.hosts:
            repeated = admit_host(host.role, dict(path=str(host.receipt.path),
                bytes=host.receipt.bytes, sha256=host.receipt.sha256),
                self.build(host.role), self.runtime)
            require(repeated == host, "An admitted operator host changed.")
            rows.append(dict(role=host.role, prefix=str(host.prefix),
                python_sha256=host.python_sha256, pyvenv_cfg_sha256=host.pyvenv_cfg.sha256,
                payload_sha256=host.payload_sha256, receipt_sha256=host.receipt.sha256))
        # A cfg/host observer cannot silently change base bytes after the first
        # check; its complete archive-derived inventory is checked again.
        require(self.runtime.recheck() == observed, "The operator base changed during host admission.")
        return dict(runtime=observed, hosts=rows)


def _source_report(file):
    report = decode(read_file(file.path, 4 * 1024**2), 4 * 1024**2)
    require(type(report) is dict and report.get("source_only") is True
            and not any(key in report for key in ("error", "identity_after_error")),
            "The selected source qualification did not finish without an error.")
    return report


def _qualification(role, operating_system, value):
    """Retain every original admitted proof; this grants no package authority."""
    require(role == "a5" and operating_system in ("linux", "windows"),
            "Use the complete per-phase current B source proof.")
    file = admit_file(value, 4 * 1024**2)
    report = _source_report(file)
    expected = {k: SOURCES[role][k] for k in ("commit", "tree", "source_tree")}
    require(report.get("status") == "PASS" and report.get("lane") == "A5"
            and report.get("source_before") == expected and report.get("source_after") == expected
            and report.get("runtime", {}).get("schema") == 5
            and report.get("runtime", {}).get("schema_fingerprint") == FINGERPRINTS[5],
            "The genuine A source proof belongs to another lineage.")
    rows = report.get("module_results")
    require(type(rows) is list and len(rows) == 49 and all(type(row) is dict for row in rows),
            "The genuine A proof omits its exact complete 49-module inventory.")
    require(sorted(row.get("suite", "") for row in rows) == sorted(A_SUITES)
            and all(row.get("status") == "PASS" and type(row.get("passed")) is int
                    and row["passed"] == A_CASE_COUNTS[row["suite"]]
                    and all(type(row.get(key)) is int and row[key] == 0
                            for key in ("failed", "skipped", "pytest_exit")) for row in rows)
            and type(report.get("exit_code")) is int and report["exit_code"] == 0,
            "The genuine A proof omits a complete successful module.")
    require(type(report.get("totals")) is dict
            and all(type(report["totals"].get(key)) is int
                    for key in ("modules", "passed", "failed", "skipped"))
            and report["totals"] == dict(modules=49, passed=846, failed=0, skipped=0),
            "The genuine A source proof differs from its actual complete verdict.")
    runtime = report.get("runtime", {})
    wanted = "3.11.9" if operating_system == "windows" else "3.11.18"
    require(str(runtime.get("python", "")).split()[0:1] == [wanted],
            "A source proof names another runtime.")
    return file


def b_source_manifest():
    path = Path(__file__).with_name("schema_bridge_native_suites.json")
    raw = read_file(path, 256 * 1024, expected=B_PROOF_IDENTITY["manifest_sha256"])
    manifest = decode(raw, 256 * 1024)
    require(manifest.get("product") == B_PROOF_IDENTITY["product"],
            "The native receiver's complete B inventory changed.")
    return manifest


def _b_source_qualification(operating_system, value):
    object_fields(value, B_SOURCE_PHASES, "complete current B source proof")
    manifest = b_source_manifest()
    files = tuple(admit_file(value[phase], 4 * 1024**2) for phase in B_SOURCE_PHASES)
    reports = {phase: _source_report(file) for phase, file in zip(B_SOURCE_PHASES, files)}
    statuses = {phase: ("NOT_SCHEDULED" if phase == "media" and operating_system == "linux"
                        else "PASS") for phase in B_SOURCE_PHASES}
    for phase, report in reports.items():
        require(report.get("phase") == phase and report.get("status") == statuses[phase]
                and report.get("identity_before") == B_PROOF_IDENTITY
                and report.get("identity_after") == B_PROOF_IDENTITY
                and str(report.get("python", "")).split()[0:1] == ["3.11.18"]
                and report.get("application_build") == report.get("application_install") == "NOT_RUN",
                "The complete B source proof belongs to another source, control or outcome.")
    runtime = reports["identity"].get("runtime", {})
    require(runtime.get("schema") == 6 and runtime.get("application_distribution") == "ABSENT"
            and runtime.get("isolated") == 1 and runtime.get("dont_write_bytecode") is True
            and runtime.get("utf8_mode") == 1,
            "The actual B source runtime prerequisite is missing.")
    groups = manifest["groups"]
    expected_groups = dict(common=groups["common"], platform=groups[operating_system],
                           media=groups["windows_media"] if operating_system == "windows" else [],
                           loopback=groups["loopback"], mixed=groups["mixed"])
    all_rows = []
    for phase, suites in expected_groups.items():
        report = reports[phase]
        rows = report.get("module_results", [])
        require(report.get("required_suites") == suites and type(rows) is list
                and len(rows) == len(suites) and all(type(row) is dict for row in rows)
                and sorted(row.get("suite", "") for row in rows) == sorted(suites),
                "A B source group omits or duplicates a complete module.")
        if suites and phase != "mixed":
            require(type(report.get("exit_code")) is int and report["exit_code"] == 0,
                    "A complete B source group did not exit successfully.")
        for row in rows:
            require(row.get("status") == "PASS" and type(row.get("passed")) is int
                    and row["passed"] > 0 and type(row.get("failed")) is int and row["failed"] == 0
                    and type(row.get("pytest_exit")) is int and row["pytest_exit"] == 0
                    and type(row.get("skipped")) is int and row["skipped"] >= 0,
                    "A B module contains an unaccepted result.")
            if phase != "mixed":
                require(row["skipped"] == 0, "A strict B source module was skipped.")
        require(type(report.get("modules")) is int and report["modules"] == len(rows)
                and all(type(report.get(key)) is int and report[key] ==
                        sum(row[key] for row in rows) for key in ("passed", "failed", "skipped")),
                "A B source group's totals differ from its complete module rows.")
        all_rows.extend(rows)
    obligation = manifest["mixed_platform"][operating_system]
    expected_nodes = manifest["mixed_platform"]["node_ids"]
    actual_nodes = []
    for row in reports["mixed"]["module_results"]:
        nodes = row.get("node_results")
        wanted = [node for node in expected_nodes if node.startswith(row["suite"] + "::")]
        require(type(nodes) is list and len(nodes) == len(wanted)
                and all(type(node) is dict for node in nodes)
                and sorted(node.get("nodeid", "") for node in nodes) == sorted(wanted),
                "A complete mixed B module omitted, duplicated or added a case.")
        skipped = []
        for node in nodes:
            object_fields(node, ("nodeid", "status", "skip_reason"), "actual platform case")
            if node["nodeid"] in obligation["expected_skip_ids"]:
                require(node["status"] == "SKIPPED" and type(node["skip_reason"]) is str,
                        "The required native-platform skip observation changed.")
                skipped.append(node["nodeid"])
            else:
                require(node["status"] == "PASSED" and node["skip_reason"] is None,
                        "A required mixed-platform case did not actually pass.")
        require(row["skipped"] == len(skipped) and row["passed"] == len(nodes) - len(skipped),
                "Mixed B module counts differ from the actual case outcomes.")
        actual_nodes.extend(nodes)
    mixed = reports["mixed"]
    require(mixed.get("expected_skip_ids") == obligation["expected_skip_ids"]
            and mixed["passed"] == obligation["expected_passed"]
            and mixed["skipped"] == obligation["expected_skipped"]
            and len(actual_nodes) == 16,
            "The complete platform obligations differ from their reviewed exact set.")
    final = reports["final"]
    expected_statuses = {phase: status for phase, status in statuses.items() if phase != "final"}
    total_modules = 211 if operating_system == "windows" else 204
    expected_totals = dict(modules=total_modules, offline_modules=total_modules - 3,
                           loopback_modules=3, passed=sum(row["passed"] for row in all_rows),
                           failed=0, skipped=obligation["expected_skipped"])
    require(len(all_rows) == total_modules and len({row["suite"] for row in all_rows}) == total_modules
            and final.get("groups") == expected_statuses
            and type(final.get("totals")) is dict
            and all(type(final["totals"].get(key)) is int for key in expected_totals)
            and final["totals"] == expected_totals
            and final.get("platform_skip_obligations") == obligation
            and type(final.get("strict_groups_skipped")) is int and final["strict_groups_skipped"] == 0,
            "The final B source proof is incomplete or hides a failure or skip.")
    if operating_system == "windows":
        media = reports["media"]
        before = media.get("media_runtime_before")
        require(type(before) is dict and before.get("native_validation", {}).get("status") == "PASS"
                and media.get("media_runtime_after") == before,
                "The exact native media source prerequisite changed or is missing.")
    return files


def admit_qualifications(value):
    """Admit the exact A49 and complete B source records, without executing code."""
    object_fields(value, ("a5", "b6"), "source qualification")
    result = []
    for role in ("a5", "b6"):
        object_fields(value[role], ("linux", "windows"), "platform source proofs")
        for platform in ("linux", "windows"):
            if role == "a5":
                result.append(_qualification(role, platform, value[role][platform]))
            else:
                result.extend(_b_source_qualification(platform, value[role][platform]))
    return tuple(result)


def admit_inputs(raw):
    """Finish all receipt, byte and prepared-host checks before any subprocess."""
    value = decode(raw)
    object_fields(value, ("schema", "authority", "repositories", "builds", "hosts",
                          "qualification", "operator_runtime"), "native bridge input")
    require(value["schema"] == INPUT_SCHEMA and value["authority"] == "ISOLATED_SYNTHETIC_TEST_ONLY",
            "This receiver has only explicit isolated test authority.")
    object_fields(value["repositories"], SOURCES, "source repositories")
    object_fields(value["builds"], SOURCES, "prepared builds")
    object_fields(value["hosts"], ("a0", "a5"), "external operator hosts")
    object_fields(value["qualification"], ("a5", "b6"), "source qualification")
    builds = tuple(admit_build(role, Path(value["repositories"][role]), value["builds"][role])
                   for role in SOURCES)
    lookup = {item.role: item for item in builds}
    require(len({item.setup.sha256 for item in builds}) == 3
            and len({item.wheel.sha256 for item in builds}) == 3,
            "The baseline, bridge and B artifacts must be distinct.")
    runtime = admit_runtime(value["operator_runtime"])
    hosts = tuple(admit_host(role, value["hosts"][role], lookup[role], runtime)
                  for role in ("a0", "a5"))
    require(hosts[0].prefix != hosts[1].prefix, "Old and bridge operator environments must be separate.")
    qualifications = admit_qualifications(value["qualification"])
    return NativeInputs(builds, hosts, runtime, qualifications, sha256(raw).hexdigest())


def command_records(raw):
    require(type(raw) is bytes and len(raw) <= 4 * 1024**2, "The command log exceeds its bound.")
    rows = []
    for line in raw.splitlines():
        if line.startswith(b"{"):
            value = decode(line, 512 * 1024)
            require(type(value) is dict, "A command record must be an object.")
            rows.append(value)
    return rows


def bridge_success(code, raw, action, *, source=A5, wheel_sha256, expected_status):
    require(type(code) is int and code == 0, "The actual bridge command did not exit successfully.")
    rows = command_records(raw)
    operations = [r for r in rows if r.get("operation") == action]
    hosts = [r for r in rows if r.get("schema") == "carr-schema5-bridge-host/1"]
    require(len(operations) == len(hosts) == 1 and hosts[0].get("status") == "host-unchanged"
            and hosts[0].get("source_commit") == source
            and hosts[0].get("wheel_sha256") == wheel_sha256,
            "A partial operation without the final exact external-host proof cannot pass.")
    result = operations[0]
    require(result.get("status") == expected_status
            and result.get("bridge_source_commit") == source
            and rows.index(hosts[0]) > rows.index(result),
            "The bridge command returned another outcome or a premature host proof.")
    if action == "review":
        require(expected_status == "review-only" and result.get("executable_authority") is False,
                "The review was incorrectly represented as execution authority.")
    else:
        require(result.get("data_directory_replaced") is False,
                "A bridge result cannot replace the live data directory.")
        require(result.get("source_commit") == B6
                and result.get("schema") == (6 if expected_status == "complete" else 5),
                "The command outcome names another program or schema.")
    return result, hosts[0]


def fault_observation(code, raw, handshake, *, transaction, live, stage, plan_sha256):
    require(type(code) is int and code != 0 and FAULT.encode("ascii") in raw,
            "The actual fixed B helper nonzero boundary was not observed.")
    require(type(handshake) is dict
            and handshake.get("schema") == "carr-native-schema-stage-owner/1"
            and handshake.get("status") == "LOCK_HELD"
            and handshake.get("transaction") == transaction
            and handshake.get("live_root") == str(live)
            and handshake.get("staged_root") == str(stage)
            and handshake.get("plan_sha256") == plan_sha256
            and type(handshake.get("pid")) is int and handshake["pid"] > 0,
            "The independent staged writer handshake is missing or mismatched.")
    require(stage != live and stage.name == "staged-data", "A fault may never own the live data root.")
    return dict(observed="fixed_staged_helper_nonzero_after_staged_writer_handshake",
                child_stderr_reason="NOT_OBSERVED", production_fault_injection=False)


def final_result(completed, *, processes, before_edits, after_recovery, failure=None):
    require(failure is None, "A failed or cleanup-pending scenario cannot pass.")
    require(tuple(completed) == REQUIRED_STEPS and len(set(completed)) == len(REQUIRED_STEPS),
            "Native acceptance stopped before the complete ordered scenario.")
    require(bool(processes) and all(item.get("quiescent") is True
            and item.get("cleanup_error") is None for item in processes),
            "Every actual owned process family must settle.")
    require(all(type(item.get("operator_runtime_before")) is dict and bool(item["operator_runtime_before"])
                and item.get("operator_runtime_after") == item["operator_runtime_before"]
                and item.get("runtime_error") is None for item in processes),
            "Every native command must retain its fixed base-runtime observation.")
    require(before_edits == after_recovery and bool(before_edits),
            "Committed recovery changed later B user bytes.")
    return dict(schema=RESULT_SCHEMA, status="PASS", a0_kind="source-baseline",
                source_a0=A0, source_bridge=A5, source_b=B6,
                completed=list(completed), production_publisher="NOT_QUALIFIED",
                authenticode="NOT_CLAIMED", nvda="NOT_RUN",
                crash_window="NOT_EXERCISED", postcommit_current_bytes="PRESERVED")
