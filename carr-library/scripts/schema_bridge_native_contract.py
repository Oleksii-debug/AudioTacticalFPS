"""Read-only admission and verdicts for one exact native bridge qualification.

This module executes no subprocess, installer, application import or database
operation. Its return value is an observed test input, never update authority.
The native driver separately repeats the committed wheel/Git oracle, and actual
updates still use the normal TUF and protected-anchor entry points.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import stat
from zipfile import ZIP_STORED, ZipFile

A0 = "665acf2c1fdb5a30a05ef31c482eb02dcaf1e141"
A5 = "86444b62b6fcbece9c836be0f68c2a75dcf7d96f"
B6 = "4110ff9924e3d284cbf14f6486b7c50567a43a19"
SOURCES = {
    "a0": dict(commit=A0, tree="7113483d1d6287ed60c5115704232d66f7dde501", schema=5),
    "a5": dict(commit=A5, tree="e756486cf7c81db38cf0375faff328a426d312f0",
               source_tree="d381bbcd701684cfc287d2328245109f2c7318fa", schema=5),
    "b6": dict(commit=B6, tree="e36f71eb9f269250485bd62a26c628c11b1ecb92",
               source_tree="1d49e8f81d45da9d141fbaf6d762c5451a766009", schema=6),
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
    "tests/audio/test_subprocess_environment.py"
]
HOST_SCHEMA = "carr-native-schema-host-input/1"
INPUT_SCHEMA = "carr-native-schema-bridge-input/1"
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


def admit_host(role, value, build):
    receipt = admit_file(value, 128 * 1024)
    report = decode(read_file(receipt.path, 128 * 1024), 128 * 1024)
    object_fields(report, ("schema", "source_commit", "wheel_sha256", "python", "prefix",
                          "site_packages", "python_sha256", "python_version", "payload_sha256"),
                  "independent host receipt")
    require(report["schema"] == HOST_SCHEMA and report["source_commit"] == SOURCES[role]["commit"]
            and report["wheel_sha256"] == build.wheel.sha256
            and report["python_version"] == [3, 11, 18],
            "The independent operator host is not bound to this exact wheel and runtime.")
    require(all(type(report[k]) is str and "\x00" not in report[k]
                for k in ("python", "prefix", "site_packages")), "Invalid host paths.")
    python, prefix, site = (Path(report[k]) for k in ("python", "prefix", "site_packages"))
    plain(prefix, directory=True)
    plain(site, directory=True)
    require(python == prefix / "Scripts/python.exe" and site == prefix / "Lib/site-packages",
            "Use the explicitly prepared independent Windows venv.")
    require(file_digest(python, 64 * 1024**2)["sha256"] == checksum(report["python_sha256"]),
            "The external host interpreter changed.")
    expected = wheel_payload(build.wheel)
    actual = {family + "/" + key: item for family in ("carr_library", "bootstrap")
              for key, item in inventory(site / family).items()}
    require(actual == expected and sha256(json_bytes(actual)).hexdigest() ==
            checksum(report["payload_sha256"]), "The independent installed host differs from its wheel.")
    return HostInput(role, receipt, python, prefix, site,
                     report["python_sha256"], report["payload_sha256"])


@dataclass(frozen=True)
class NativeInputs:
    builds: tuple[BuildInput, ...]
    hosts: tuple[HostInput, ...]
    qualification: tuple[FileInput, ...]
    input_sha256: str

    def build(self, role):
        return next(item for item in self.builds if item.role == role)

    def host(self, role):
        return next(item for item in self.hosts if item.role == role)


def _qualification(role, operating_system, value):
    file = admit_file(value, 4 * 1024**2)
    report = decode(read_file(file.path, 4 * 1024**2), 4 * 1024**2)
    require(report.get("status") == "PASS" and report.get("source_only") is True,
            "The selected source qualification did not finish successfully.")
    expected = {k: SOURCES[role][k] for k in ("commit", "tree", "source_tree")}
    if role == "a5":
        require(report.get("lane") == "A5" and report.get("source_before") == expected
                and report.get("source_after") == expected
                and report.get("runtime", {}).get("schema") == 5
                and report.get("runtime", {}).get("schema_fingerprint") == FINGERPRINTS[5],
                "The genuine A source proof belongs to another lineage.")
        rows = report.get("module_results")
        require(type(rows) is list and len(rows) == 48
                and sorted(row.get("suite") for row in rows) == sorted(A_SUITES)
                and all(row.get("status") == "PASS" and type(row.get("passed")) is int
                        and row["passed"] > 0
                        and all(type(row.get(key)) is int and row[key] == 0
                                for key in ("failed", "skipped", "pytest_exit")) for row in rows)
                and type(report.get("exit_code")) is int and report["exit_code"] == 0,
                "The genuine A proof omits a complete successful module.")
        runtime = report.get("runtime", {})
        wanted = "3.11.9" if operating_system == "windows" else "3.11.18"
        require(str(runtime.get("python", "")).split()[0:1] == [wanted],
                "A source proof names another runtime.")
    else:
        require(report.get("phase") == "final"
                and all(all(report.get(key, {}).get("product", {}).get(field) == wanted
                            for field, wanted in expected.items())
                        for key in ("identity_before", "identity_after")),
                "The B source proof belongs to another lineage.")
        require(report.get("groups") == {
            "identity": "PASS", "common": "PASS", "platform": "PASS",
            "media": "PASS" if operating_system == "windows" else "NOT_SCHEDULED",
            "loopback": "PASS"}, "The B proof omits a required source group.")
    totals = report.get("totals", {})
    wanted_modules = 48 if role == "a5" else (161 if operating_system == "windows" else 155)
    require(type(totals.get("modules")) is int and totals["modules"] == wanted_modules
            and type(totals.get("passed")) is int and totals["passed"] > 0
            and all(type(totals.get(key)) is int and totals[key] == 0
                    for key in ("failed", "skipped")),
            "The complete source qualification totals are missing.")
    return file


def admit_inputs(raw):
    """Finish all receipt, byte and prepared-host checks before any subprocess."""
    value = decode(raw)
    object_fields(value, ("schema", "authority", "repositories", "builds", "hosts",
                          "qualification"), "native bridge input")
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
    hosts = tuple(admit_host(role, value["hosts"][role], lookup[role]) for role in ("a0", "a5"))
    require(hosts[0].prefix != hosts[1].prefix, "Old and bridge operator environments must be separate.")
    qualifications = []
    for role in ("a5", "b6"):
        object_fields(value["qualification"][role], ("linux", "windows"), "platform source proofs")
        qualifications.extend(_qualification(role, platform, value["qualification"][role][platform])
                              for platform in ("linux", "windows"))
    return NativeInputs(builds, hosts, tuple(qualifications), sha256(raw).hexdigest())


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
    require(before_edits == after_recovery and bool(before_edits),
            "Committed recovery changed later B user bytes.")
    return dict(schema=RESULT_SCHEMA, status="PASS", a0_kind="source-baseline",
                source_a0=A0, source_bridge=A5, source_b=B6,
                completed=list(completed), production_publisher="NOT_QUALIFIED",
                authenticode="NOT_CLAIMED", nvda="NOT_RUN",
                crash_window="NOT_EXERCISED", postcommit_current_bytes="PRESERVED")
