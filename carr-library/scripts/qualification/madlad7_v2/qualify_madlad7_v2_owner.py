"""Actual installed MADLAD7 v2 Setup, moved persistent payload and full93 source matrix.

The delivered CLI retains its exact owner and in-process CT2 worker. Reversible
observers bind the original numeric Windows egress boundary, complete native
candidate/scoring trace, unchanged application operations and normal unload.
All model/source bytes and every original output remain unchanged. Linguistic
acceptance is a separate review of the complete64, notes and both long outputs.
"""
from __future__ import annotations

import _thread
import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
import uuid

APP = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
ALIAS = "madlad7b-mt-bt-int8_float32-3a41f00-translation-v1"
ENDPOINT = "http://127.0.0.1:18093"
PROFILE_ID = "madlad7-local-v2"
PROFILE_NAME = "Local MADLAD7 translation v2"
ENGINE = "madlad7-ct2-cpu-v2"
PROTOCOL = "madlad7b-ct2-translation/2"
HERE = "carr-library/scripts/qualification/madlad7_v2/qualify_madlad7_v2_owner.py"
FIREWALL = "carr-library/scripts/qualification/res09/qwen_loopback_boundary.ps1"
PROBE = "carr-library/scripts/qualification/madlad7_v2/probe_installed_madlad7_v2.py"
ADMISSION = "carr-library/scripts/qualification/application/installed_core_identity.py"
BUILDER = "carr-library/packaging/build_madlad7_v2_owner_kit.py"
SESSION = "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_session_evidence.py"
CORE_PROTOCOL = "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_core.py"
# Historical authored-source geometry stays byte-exact; current native counts are derived.
GEOMETRY = "carr-library/scripts/qualification/madlad7_v2/frozen-request-geometry.json"
METADATA = "carr-library/scripts/qualification/madlad7_v2/runtime-inputs.json"
QUALIFICATION_PINS = {
    FIREWALL: "cc60a76e83f37759a5b40d90ab71b1216421cb5b",
    PROBE: "eba144fc9276e135af3e789bb960b0135299d9b9",
    ADMISSION: "b7f54dbcf4fb560db410516d7230cff74e5c4991",
    BUILDER: "8894b6beb24b4b44c0a6b76ea1a054dfffffb22a",
    SESSION: "79733d66a5ae8f9dcbc7aa1a97168a80bb720372",
    CORE_PROTOCOL: "981f25b24890e91667d4529238a0a0dfc14e5276",
    GEOMETRY: "87c51b0af5e7844f04bd6a0d5db1714125b2b763",
    METADATA: "f3e3c2d96c4c6c13d5795e34ec3a83dbbdc55835",
}
APPLICATION_PINS = {
    "scripts/res09_quality_cases.py": "38e65befbed5872258cb8a0da12fa882f98d9a25",
    "scripts/res09_local_runtime_probe.py": "48dfc841f65baae52cedc31f51641d00eeddbe2f",
    "scripts/verify_windows_loopback_boundary.py": "cea373c7fb71aafbcc00292198a592bc0d88ffa9",
    "src/carr_library/assistant/translation_local.py": "62841bdeba2aebc9900f5ecff84cad01e42f7d5f",
    "src/carr_library/installation_lease.py": "0114cc74398d3846d64babf8eb8cf3996b46e99d",
    "src/carr_library/native_runtime.py": "ae95261fc5d49c6df6deb3e5ca8575ee9de8beaa",
    "src/carr_library/native_file_metadata.py": "148a20112a70b0543d14782061c83a9426246a18",
    "src/carr_library/audio/capture_process.py": "f55ee680c0d1e0924f030c60e1532dcd14670da6",
    "src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
}
RUN_SECONDS = 7200
INSTALL_SECONDS = 3720
# Qualification-only full-corpus envelope; stock provider600s, worker570s and owner300s stay fixed.
# Original live/settled traces and context files are retained separately, never truncated.
# 160MiB is the fixed aggregate evidence cap; every worker/context member keeps its smaller producer cap.
MAX_EVIDENCE_BYTES = 160 * 1024**2

def require(value, message):
    if not value:
        raise AssertionError(message)

def encoded(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("utf-8")

def save(path, value):
    with Path(path).open("xb") as stream:
        stream.write(encoded(value))
        stream.flush()
        os.fsync(stream.fileno())

def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def git(root, *arguments):
    program = shutil.which("git")
    require(program and Path(program).is_absolute(), "Use absolute Git.")
    result = subprocess.check_output([program, "--no-replace-objects", "-C", str(root), *arguments], timeout=20)
    require(len(result) <= 8 * 1024**2, "Git output exceeds its bound.")
    return result

def local(value, *, exists=True):
    path = Path(value).absolute()
    require(path.drive and not str(path).startswith(("\\\\", "//")) and ".." not in path.parts,
            "Use an ordinary absolute Windows path.")
    for parent in (path, *path.parents):
        if not os.path.lexists(parent):
            continue
        info = parent.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Linked or reparse paths are not admitted.")
    require(not exists or path.exists(), "A declared local path is missing.")
    return path

def bound(root, commit, relative, expected=None):
    path = local(root / relative)
    raw = path.read_bytes()
    require(0 < len(raw) <= 4 * 1024**2, "Source member exceeds its bound.")
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    require(raw == git(root, "show", commit + ":" + relative)
            and (expected is None or blob == expected), "Committed source member differs: " + relative)
    return {"blob": blob, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

def load_file(name, path):
    require(name not in sys.modules, "A selected helper name is already imported.")
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, "The selected helper cannot be loaded.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[name]
        raise
    require(Path(module.__file__).resolve(strict=True) == path.resolve(strict=True),
            "The selected helper came from a different file.")
    return module

def source_identity(args):
    require(git(args.application, "rev-parse", "HEAD").decode().strip() == APP
            and git(args.application, "rev-parse", "HEAD^{tree}").decode().strip() == TREE,
            "Use the exact current application.")
    require(git(args.qualification, "rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "Qualification source identity changed.")
    git(args.application, "diff", "--exit-code", "HEAD", "--")
    git(args.qualification, "diff", "--exit-code", "HEAD", "--")
    application = {name: bound(args.application, APP, "carr-library/" + name, blob)
                   for name, blob in APPLICATION_PINS.items()}
    tooling = {name: bound(args.qualification, args.qualification_commit, name, blob)
               for name, blob in QUALIFICATION_PINS.items()}
    tooling[HERE] = bound(args.qualification, args.qualification_commit, HERE)
    require(Path(__file__).resolve(strict=True) == (args.qualification / HERE).resolve(strict=True),
            "Use the exact qualification helper.")
    return {"application_commit": APP, "application_tree": TREE,
            "qualification_commit": args.qualification_commit, "application": application, "tooling": tooling}

def installed_module_origins(args):
    site = (args.bundle / ".venv/Lib/site-packages").resolve(strict=True)
    result = {}
    forbidden = (args.application, args.qualification)
    for value in sys.path:
        if not value:
            continue
        path = Path(value).resolve()
        require(not any(path == root or path.is_relative_to(root) for root in forbidden),
                "A checkout entered the installed interpreter search path.")
    for name, module in tuple(sys.modules.items()):
        if not (name in ("carr_library", "bootstrap") or name.startswith(("carr_library.", "bootstrap."))):
            continue
        expected = site.joinpath(*name.split("."))
        filename = vars(module).get("__file__")
        if filename is None:
            paths = tuple(Path(value).resolve(strict=True) for value in vars(module).get("__path__", ()))
            require(paths == (expected.resolve(strict=True),), "An installed namespace escaped its exact directory.")
            result[name] = {"namespace": expected.relative_to(site).as_posix()}
        else:
            path = Path(filename).resolve(strict=True)
            expected = expected / "__init__.py" if "__path__" in vars(module) else expected.with_suffix(".py")
            require(path == expected.resolve(strict=True), "An application module escaped its installed location.")
            relative = path.relative_to(site).as_posix()
            source = "carr-library/" + ("" if relative.startswith("bootstrap/") else "src/") + relative
            raw = path.read_bytes()
            require(raw == git(args.application, "show", APP + ":" + source),
                    "An imported installed module differs from its committed source.")
            result[name] = {"relative": relative, "sha256": hashlib.sha256(raw).hexdigest()}
    require("carr_library" in result and "bootstrap" in result, "The installed application roots were not observed.")
    return result

def load_helpers(args):
    admission = load_file("madlad7_v2_current_core_admission", args.qualification / ADMISSION)
    args.source_root, args.qualification_root = args.application / "carr-library", args.qualification
    before = admission.installed_identity(args)
    builder = load_file("madlad7_v2_owner_kit_packager", args.qualification / BUILDER)
    load_file("res09_quality_cases", args.application / "carr-library/scripts/res09_quality_cases.py")
    probe = load_file("madlad7_v2_installed_corpus_probe", args.qualification / PROBE)
    numeric = load_file("madlad7_v2_exact_numeric_boundary",
                        args.application / "carr-library/scripts/verify_windows_loopback_boundary.py")
    session = load_file("madlad7_v2_native_session_observation", args.qualification / SESSION)
    core = load_file("madlad7_v2_fixed_native_protocol", args.qualification / CORE_PROTOCOL)
    original = session.geometry(args.qualification / GEOMETRY)
    require(core.MODEL_ALIAS == ALIAS and core.ENGINE == ENGINE and core.PROTOCOL == PROTOCOL
            and core.PROFILE_ID == PROFILE_ID and core.PROFILE_NAME == PROFILE_NAME,
            "The exact v2 inference/profile identity differs.")
    return admission, builder, probe, numeric, before, session, core, original


def kit_identity(args, builder):
    require(digest(args.kit_receipt) == args.kit_receipt_sha256, "The actual builder receipt changed.")
    report = builder.decode(builder.read(args.kit_receipt))
    require(report["schema"] == "resonance-madlad7-v2-owner-kit-build/2"
            and report["status"] == "KIT_READY_FOR_INSTALLED_QUALIFICATION"
            and report["application"] == builder.APPLICATION
            and report["qualification_commit"] == args.qualification_commit
            and report["archive"]["all_member_bytes_rechecked"] is True
            and report["original_inputs_unchanged"] is True
            and report["source_before"] == report["source_after"]
            and report["native_setup_start_and_quality"] == "NOT_RUN",
            "Use the complete current actual kit build.")
    require(local(report["extracted"]["root"]) == args.kit
            and report["extracted"]["all_member_bytes_rechecked"] is True
            and report["model_payload_included"] is False,
            "The complete small ZIP-extracted setup kit is required.")
    value, inventory = builder.verify_kit(args.kit)
    require(inventory == report["extracted"]["files"] == report["archive"]["members"]
            and len(inventory) == report["archive"]["member_count"] == 45
            and value["application"] == builder.APPLICATION
            and value["source_lock_sha256"] == report["source_lock_sha256"]
            and report["runtime"]["python"] == "3.11.18"
            and set(report["runtime"]["files"]) == set(builder.RUNTIME_SOURCES)
            and report["runtime"]["wheels"] == report["original_wheels"]
            and report["runtime"]["persistent_payload_layout"] ==
                ["model", "wheels", "site", "manifest.json"]
            and report["runtime"]["target_site_installation"] == "NOT_RUN",
            "Kit source, exact small inventory or persistent payload contract changed.")
    builder.check_row(local(report["archive"]["path"]), report["archive"])
    support = args.kit / builder.DELIVERED_SUPPORT
    require(digest(support / "setup_madlad7_translation.py") == report["setup_sha256"],
            "The generated setup changed.")
    return report


def input_identity(args, builder, kit_report):
    support = args.kit / builder.DELIVERED_SUPPORT
    lock = builder.decode(builder.read(support / "source-lock.json"))
    wheels = builder.inventory(support / "wheels")
    expected = {item["filename"]: {key: item[key] for key in ("bytes", "sha256")}
                for item in builder.WHEELS}
    metadata = builder.row(args.qualification / METADATA)
    require(wheels == expected == kit_report["original_wheels"]
            == lock["provenance"]["original_wheels"]
            and metadata == builder.row(support / "runtime-inputs.json")
            == kit_report["input_observation_provenance"]
            == lock["provenance"]["input_observation_provenance"],
            "The complete original four wheels or immutable model metadata changed.")
    components = builder.decode(builder.read(support / "RUNTIME_COMPONENTS.json"))
    require(kit_report["wheel_audit"] == components["wheel_audit"]
            and kit_report["wheel_audit"]["status"] == "PASS"
            and kit_report["wheel_audit"]["dependency_closure"]["status"] == "PASS"
            and builder.row(support / "RUNTIME_COMPONENTS.json") == kit_report["runtime_components"]
            and lock["model"] == builder.MODEL_INPUT,
            "The full original wheel/closure/model provenance differs.")
    return {"original_wheels": wheels, "model_metadata": metadata,
            "runtime_components": kit_report["runtime_components"],
            "target_site_file_count": components["target_site_file_count"],
            "model_files": builder.MODEL_FILES, "model_payload_included_in_kit": False}


@contextmanager
def deadline(seconds):
    stopped = threading.Event()
    expired = threading.Event()
    def abort():
        expired.set()
        stopped.set()
        _thread.interrupt_main()
    timer = threading.Timer(seconds, abort)
    timer.daemon = True
    previous = signal.getsignal(signal.SIGTERM)
    def terminate(signum, frame):
        stopped.set()
        raise SystemExit("Qualification termination requested.")
    signal.signal(signal.SIGTERM, terminate)
    timer.start()
    try:
        yield stopped, expired
        require(not expired.is_set(), "The qualification deadline expired.")
    finally:
        stopped.set()
        timer.cancel()
        timer.join(timeout=2)
        signal.signal(signal.SIGTERM, previous)


class Boundary:
    def __init__(self, args, helper, folder, programs):
        self.args, self.helper, self.folder = args, helper, folder
        self.programs = sorted({os.path.normcase(os.path.abspath(path)) for path in programs})
        require(2 <= len(self.programs) <= 64, "Unexpected exact program inventory.")
        self.config = folder / "firewall-config.json"
        self.record = {"schema": 1, "group": "resonance-qwen64-" + uuid.uuid4().hex,
                       "programs": self.programs}
        save(self.config, self.record)
        self.checksum = digest(self.config)
        self.calls = []
        self.powershell = local(Path(os.environ["ProgramFiles"]) / "PowerShell/7/pwsh.exe")

    def call(self, action):
        require(digest(self.config) == self.checksum, "Owned firewall configuration changed.")
        bound(self.args.qualification, self.args.qualification_commit, FIREWALL)
        result = subprocess.run([str(self.powershell), "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "Bypass", "-File", str(self.args.qualification / FIREWALL),
            "-Action", action, "-Config", str(self.config)], stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=180, check=False)
        for label, raw in (("stdout", result.stdout), ("stderr", result.stderr)):
            require(len(raw) <= 1024 * 1024, "Firewall command output exceeded its bound.")
            (self.folder / ("firewall-" + str(len(self.calls)) + "-" + action + "-" + label + ".log")).write_bytes(raw)
        require(result.returncode == 0, "Owned firewall operation failed: " + action)
        value = json.loads(result.stdout.decode("utf-8-sig"))
        require(value["status"] == "PASS" and value["config_sha256"] == self.checksum
                and value["group"] == self.record["group"], "Native firewall receipt binding differs.")
        if action != "Cleanup":
            require(set(value["profiles_enabled"]) == {"Domain", "Private", "Public"}
                    and len(value["rules"]) == len(self.programs), "Native firewall inventory differs.")
            observed = []
            for row in value["rules"]:
                require(row["direction"] == "Outbound" and row["action"] == "Block"
                        and row["enabled"] is True, "Native firewall rule is not an active outbound block.")
                self.helper.require_exact_boundary(row["expected"], row["observed"])
                observed.append(os.path.normcase(os.path.abspath(row["program"])))
            require(sorted(observed) == self.programs, "Native firewall program inventory differs.")
        else:
            require(value["errors"] == [], "Owned firewall cleanup did not settle.")
        self.calls.append({"action": action, "receipt": value})
        return value


def negative_control():
    observations = []
    for host in ("1.1.1.1", "2001:4860:4860::8888"):
        try:
            connection = socket.create_connection((host, 443), timeout=3)
        except OSError as error:
            observations.append({"host": host, "port": 443, "connected": False,
                                 "error_type": type(error).__name__, "errno": error.errno,
                                 "winerror": getattr(error, "winerror", None)})
        else:
            connection.close()
            raise AssertionError("The firewall-covered interpreter reached a non-loopback address.")
    return observations


def exact_reviews(probe, output, result):
    records, exports = [], []
    payload_names = set(probe.FILES)
    marker = "translation-provenance.json"
    require(len(probe.quality.CASES) == 32 and len(result["directions"]) == 2,
            "The original corpus or direction count changed.")
    for direction, evidence in zip(("en-uk", "uk-en"), result["directions"], strict=True):
        source, target = direction.split("-")
        raw = (output / ("quality-review-" + direction + ".json")).read_bytes()
        review = json.loads(raw)
        require(evidence["direction"] == direction and len(review["cases"]) == 32
                and evidence["quality_review"]["sha256"] == hashlib.sha256(raw).hexdigest()
                and evidence["quality_review"]["cases"] == 32,
                "The complete frozen direction is missing.")
        for actual, expected in zip(review["cases"], probe.quality.CASES, strict=True):
            require(actual["id"] == expected[0]
                    and actual["source"] == expected[1 if source == "en" else 2]
                    and actual["reference"] == expected[2 if source == "en" else 1],
                    "An original quality case or authored reference changed.")
            require(type(actual["derivative"]) is str, "A raw translated result is missing.")
            records.append({"direction": direction, **actual})
        folder = local(output / direction)
        paths = sorted(folder.iterdir())
        require({path.name for path in paths} == payload_names | {marker},
                "The complete application export inventory changed.")
        observed = {}
        for path in paths:
            local(path)
            require(path.is_file() and path.stat().st_nlink == 1, "An application export is not ordinary.")
            observed[path.name] = digest(path)
            exports.append({"path": path.relative_to(output).as_posix(),
                            "bytes": path.stat().st_size, "sha256": observed[path.name],
                            "role": "provenance" if path.name == marker else "payload"})
        provenance = json.loads((folder / marker).read_bytes())
        require(type(provenance) is dict
                and provenance.get("schema") == "carr-translation-export/4"
                and provenance.get("source_language") == source
                and provenance.get("target_language") == target
                and provenance.get("source_is_immutable") is True
                and provenance.get("quotation_authority") is False
                and type(provenance.get("files")) is dict
                and set(provenance["files"]) == payload_names,
                "The complete application export provenance changed.")
        require(provenance["files"] == {name: observed[name] for name in payload_names},
                "An application export differs from its final provenance marker.")
        original = (folder / "original.txt").read_bytes()
        require(hashlib.sha256(original).hexdigest() == evidence["source_sha256"]
                and provenance.get("source_sha256") == evidence["source_sha256"]
                and len(original.decode("utf-8")) == evidence["source_characters"],
                "The complete original note/corpus/long-document export changed.")
    require(len(records) == 64 and len(exports) == 14
            and sum(row["role"] == "payload" for row in exports) == 12
            and sum(row["role"] == "provenance" for row in exports) == 2,
            "The complete frozen matrix is missing.")
    return records, exports


def payload_stamp(root, expected):
    """Observe complete ordinary names/sizes/file identities across same-volume relocation."""
    found = {}
    for path in sorted(root.rglob("*")):
        local(path)
        if path.is_dir():
            continue
        relative = path.relative_to(root).as_posix()
        info = path.stat()
        require(path.is_file() and info.st_nlink == 1 and relative in expected
                and info.st_size == expected[relative]["bytes"],
                "The complete persistent payload shape or size changed.")
        found[relative] = {"bytes": info.st_size, "device": info.st_dev,
                           "inode": info.st_ino, "mtime_ns": info.st_mtime_ns}
    require(set(found) == set(expected), "An original persistent payload file is missing.")
    return found


def retain_original(path, output, maximum):
    """Retain bytes as data, including empty or partial failure diagnostics."""
    path, output = local(path), Path(output)
    info = path.stat()
    require(path.is_file() and info.st_nlink == 1 and 0 <= info.st_size <= maximum,
            "An original evidence member exceeds its ordinary-file bound.")
    stamp = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    with path.open("rb") as source:
        opened = os.fstat(source.fileno())
        require((opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns) == stamp,
                "An original evidence file changed before reading.")
        raw = source.read(maximum + 1)
        after = os.fstat(source.fileno())
    current = path.stat()
    require(len(raw) == info.st_size
            and (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) == stamp
            and (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns) == stamp,
            "An original evidence file changed during reading.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def retain_worker_originals(temporary, output):
    limits = {"madlad7-v2-native-diagnostics.json": 36 * 1024**2,
        "runtime-context/capacity-before.json": 64 * 1024,
        "runtime-context/runtime-admission.json": 16 * 1024**2,
        "runtime-context/runtime-after.json": 16 * 1024**2,
        "runtime-context/runtime-after-failure.json": 16 * 1024**2}
    require(not os.path.lexists(output), "Original worker evidence output must be new.")
    output.mkdir()
    files = {}
    # Preserve fixed original bytes before optional JSON parsing can reject a partial file.
    for relative, maximum in limits.items():
        source = temporary / relative
        if os.path.lexists(source):
            files[relative] = retain_original(source, output / relative, maximum)
    found = {path.relative_to(temporary).as_posix() for path in temporary.rglob("*") if path.is_file()}
    require(found == set(files)
            and all(path.relative_to(temporary).as_posix() == "runtime-context"
                    for path in temporary.rglob("*") if path.is_dir()),
            "An unlisted worker temporary file or model copy was created.")
    return {"status": "RETAINED_ORIGINAL_BYTES", "files": files,
            "parsing_required_for_retention": False, "temporary_model_copy_bytes": 0}


def install_and_move(args, setup, report, stopped):
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    require(not os.path.lexists(args.runtime) and not os.path.lexists(args.moved_runtime),
            "Both optional-runtime locations must be new.")
    require(args.runtime.parent == args.moved_runtime.parent,
            "Move the complete runtime on the same volume.")
    lock, _ = setup.inputs()
    command = [str(Path(sys.executable)), "-I", "-B", "-X", "utf8", str(Path(setup.__file__)),
               "--install", "--accept-licenses", "--output", str(args.runtime)]
    report["setup_cli"] = {"argv": command, "explicit_license_acceptance": True, "status": "NOT_COMPLETED"}
    result = run_process(command, budget=AudioBudget(timeout=INSTALL_SECONDS, max_log_bytes=2 * 1024**2),
                         cancelled=stopped.is_set, owned_tree=True, allow_failure=True)
    for label, raw in (("stdout", result.stdout), ("stderr", result.stderr)):
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        (args.evidence / ("setup-" + label + ".log")).write_bytes(raw)
    require(result.returncode == 0, "The delivered installed-entrypoint Setup CLI failed.")
    original = args.runtime / setup.MANIFEST
    manifest_raw = setup._read(original)
    outer = setup._decode(manifest_raw)
    with setup.verified_runtime(original, cancelled=stopped.is_set) as (observed, streams):
        require(observed == lock and len(streams) == len(outer["files"]),
                "Setup did not verify every immutable owner source and receipt.")
    stdout = result.stdout.encode("utf-8") if isinstance(result.stdout, str) else result.stdout
    text = stdout.decode("utf-8", errors="strict").lstrip()
    prepared, end = json.JSONDecoder().raw_decode(text)
    require(set(prepared) == {"status", "manifest", "endpoint", "profile_id", "profile_name", "model_label"}
            and text[end:].strip() == "Далі відкрийте StartMadlad7V2.cmd / Next open StartMadlad7V2.cmd."
            and prepared["status"] == "PREPARED" and local(prepared["manifest"]) == original
            and prepared["model_label"] == ALIAS and prepared["endpoint"] == ENDPOINT
            and prepared["profile_id"] == PROFILE_ID and prepared["profile_name"] == PROFILE_NAME,
            "The actual delivered Setup returned another profile or output.")
    payload_raw = setup._read(args.runtime / "payload/manifest.json", maximum=4 * 1024**2)
    payload = setup._decode(payload_raw)
    payload_row = {"bytes": len(payload_raw), "sha256": hashlib.sha256(payload_raw).hexdigest()}
    require(payload_row == outer["payload_manifest"]
            and payload["schema"] == "resonance-madlad7-owner-runtime/2"
            and payload["status"] == "PREPARED" and payload["model"] == setup.MODEL_FILES
            and payload["wheels"] == setup.WHEELS and payload["runtime"] == setup.RUNTIME,
            "The complete persistent model/site/wheel manifest differs.")
    inputs = dict(payload["files"]); inputs["manifest.json"] = payload_row
    before_payload = payload_stamp(args.runtime / "payload", inputs)
    preparation = {}
    prepared_output = args.evidence / "preparation"
    prepared_output.mkdir()
    for name, expected in outer["preparation"].items():
        maximum = 64 * 1024 if name.startswith("capacity-") else 16 * 1024**2
        item = retain_original(args.runtime / "preparation" / name, prepared_output / name, maximum)
        require(item == expected, "An actual original preparation receipt changed.")
        preparation[name] = item
    require(set(preparation) == setup.PREPARATION_FILES,
            "The complete four original preparation reports are required.")
    receipt = setup._decode((prepared_output / "preparation.json").read_bytes())
    wheel_audit = setup._decode((prepared_output / "wheel-audit.json").read_bytes())
    expected_acquired = {"model/" + name: row for name, row in setup.MODEL_FILES.items()}
    expected_acquired.update({"wheels/" + row["filename"]: {key: row[key] for key in ("bytes", "sha256")}
                              for row in setup.WHEELS})
    require(receipt["schema"] == "resonance-madlad7-owner-runtime-preparation/2"
            and receipt["status"] == "PASS" and receipt["manifest"] == payload_row
            and receipt["files"] == payload["files"] and receipt["owner"] == payload["owner"]
            and receipt["model_import"] == receipt["inference"] == "NOT_RUN"
            and set(receipt["acquired"]) == set(expected_acquired)
            and wheel_audit["status"] == "PASS"
            and wheel_audit["dependency_closure"]["status"] == "PASS",
            "The actual delivered Setup did not admit every original model and wheel file.")
    for name, expected in expected_acquired.items():
        actual = receipt["acquired"][name]
        require(actual["status"] == "PASS"
                and {key: actual[key] for key in ("bytes", "sha256")} == expected
                and (actual.get("source") == "PINNED_OWNER_KIT_ORIGINAL_WHEEL"
                     if name.startswith("wheels/") else type(actual.get("final_host")) is str),
                "An original acquired input has another complete byte identity.")
    active = receipt["actual_preparation_process"]
    require(active["mode"] == "INSTALLED_CORE_VENV_CONTROLLER"
            and Path(active["executable"]) == Path(sys.executable)
            and Path(active["base_executable"]) == Path(sys._base_executable)
            and active["isolated"] is True and active["dont_write_bytecode"] is True
            and payload["python"]["application_commit"] == APP
            and payload["python"]["application_tree"] == TREE,
            "The delivered Setup used another installed CORE interpreter.")
    report["setup_cli"].update(status="PASS", manifest_sha256=hashlib.sha256(manifest_raw).hexdigest(),
        files=outer["files"], actual_cli_result=prepared, payload_manifest=payload_row,
        payload_file_count=len(inputs), preparation_files=preparation,
        actual_acquired_inputs=receipt["acquired"], actual_preparation_process=active,
        model_import="NOT_RUN", inference="NOT_RUN", persistent_model=True)
    require(not stopped.is_set(), "Qualification stopped before the complete-runtime move.")
    os.rename(args.runtime, args.moved_runtime)
    moved = args.moved_runtime / setup.MANIFEST
    require(not os.path.lexists(args.runtime) and moved.read_bytes() == manifest_raw
            and (args.moved_runtime / "payload/manifest.json").read_bytes() == payload_raw,
            "The old runtime survived or a relative manifest changed during the move.")
    with setup.verified_runtime(moved, cancelled=stopped.is_set) as (observed, streams):
        require(observed == lock and len(streams) == len(outer["files"]),
                "The complete relocated owner sources did not verify.")
    after_payload = payload_stamp(args.moved_runtime / "payload", inputs)
    require(after_payload == before_payload, "A persistent payload file changed across same-volume relocation.")
    report["relocation"] = {"old_root": str(args.runtime), "new_root": str(args.moved_runtime),
        "old_root_absent": True, "owner_manifest_bytes_unchanged": True,
        "payload_manifest_bytes_unchanged": True, "same_volume_file_identities_unchanged": True,
        "manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(), "payload_manifest": payload_row,
        "static_sources_verified_before_after": True, "persistent_payload_file_count": len(inputs),
        "complete_payload_hash_admission": "REQUIRED_BY_MOVED_START_AND_NORMAL_AFTER_AUDIT",
        "files": outer["files"]}
    return moved


def callable_identity(function):
    import inspect
    original = inspect.unwrap(function)
    code = original.__code__
    return {"module": original.__module__, "qualname": original.__qualname__,
            "file": str(Path(code.co_filename).resolve(strict=True)), "line": code.co_firstlineno,
            "source_sha256": hashlib.sha256(inspect.getsource(original).encode("utf-8")).hexdigest()}


def run_delivered_start(args, setup, probe, numeric, report, stopped, manifest,
                        session, core, original):
    original_owner, original_announce = setup._own_session, setup._announce
    original_run, original_main, original_health = setup.run, setup.main, setup._health
    original_start = setup.start_owned_process
    absent = object()
    original_input = vars(setup).get("input", absent)
    observed_names = ("_own_session", "_announce", "_health", "run", "main", "start_owned_process")
    identity_before = {name: callable_identity(getattr(setup, name)) for name in observed_names}
    calls, prompts, health_observations, processes, witnesses = [], [], [], [], []
    live_after = None
    report["session_observations"] = calls
    report["start_cli_observation"] = {
        "argv": ["--start-interactive", "--manifest", str(manifest)],
        "original_callable_sources": identity_before,
        "temporary_symbols": ["input", "_announce", "_own_session", "_health", "start_owned_process"],
        "behavior": "Supply exact YES; delegate unchanged shipped owner, process launch, health and announcement; retain full original CT2 candidate/scoring data and the same worker handle; run unchanged installed matrix; then close the normal lease for idle unload. No inference or wire override.",
        "production_adapter_or_wire_override": False, "restoration": "PENDING",
        "gui_or_keyboard_automation": "NOT_RUN", "confirmation_prompts": prompts,
        "stock_health_observations": health_observations}
    report["original_fixture_identity"] = session.fixture_identity(probe, original)
    def health(expected):
        require(not health_observations, "The stock owner readiness health repeated.")
        health_observations.append(json.loads(json.dumps(expected)))
        return original_health(expected)
    def start(*arguments, **options):
        from carr_library.audio.windows_job import JobProcess
        require(not processes, "Only one original owned worker process may start.")
        process = original_start(*arguments, **options)
        processes.append(process)
        try:
            require(type(process) is JobProcess and process._job and process.poll() is None,
                    "The original creation-time Windows Job owner is missing.")
        except BaseException:
            # The original owner has not yet received this return value.
            # Settle our just-returned child before propagating an observation failure.
            setup.stop_owned_process(process)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
            raise
        report["stock_owned_launch"] = {"pid": process.pid, "creation_time_private_job": True,
                                        "launch_count": len(processes)}
        return process
    def observed(command, native, temporary, manifest_sha256, cancelled, on_ready, diagnostics):
        require(not calls, "Only the single stock owned server session is admitted.")
        lock, _ = setup.inputs()
        payload = manifest.parent / "payload"
        payload_manifest = payload / "manifest.json"
        require(Path(native) == manifest.parent / "runtime"
                and list(command) == setup._command(native, manifest_sha256, payload)
                and Path(command[0]) == Path(sys._base_executable).resolve(strict=True)
                and list(command[1:4]) == ["-I", "-S", "-B"]
                and Path(command[-2]) == payload and command[-1] == manifest_sha256
                and not payload.is_relative_to(temporary)
                and not temporary.is_relative_to(payload)
                and digest(payload_manifest) == manifest_sha256,
                "The stock isolated worker or persistent payload command differs.")
        programs = [Path(sys.executable), Path(sys._base_executable)]
        for path in (Path(sys.executable).with_name("pythonw.exe"),
                     Path(sys._base_executable).with_name("pythonw.exe")):
            if path.is_file():
                programs.append(path)
        for path in programs:
            local(path)
            require(path.is_file(), "A declared installed executable is missing.")
        entry = {"command": list(map(str, command)), "stock_owner_returned": False,
                 "runtime_root": str(native), "persistent_payload": str(payload),
                 "payload_manifest": str(payload_manifest),
                 "model_copied_into_temporary_runtime": False,
                 "runtime_manifest_sha256": manifest_sha256,
                 "runtime_file_count": len(lock["runtime"]["files"]),
                 "runtime_expanded_bytes": sum(row["bytes"] for row in lock["runtime"]["files"].values())}
        calls.append(entry)
        boundary = Boundary(args, numeric, args.evidence / "run", programs)
        primary = None
        def retained_diagnostics(raw):
            require(isinstance(raw, bytes) and len(raw) <= 256 * 1024,
                    "The owned native log exceeds its bound.")
            (args.evidence / "run/owned-server.log").write_bytes(raw)
            if diagnostics is not None:
                diagnostics(raw)
        try:
            entry["firewall_before"] = boundary.call("Apply")
            entry["controller_egress"] = negative_control()
            entry["native_program_sha256"] = {str(path): digest(path) for path in programs}
            value = original_owner(command, native, temporary, manifest_sha256,
                lambda: cancelled() or stopped.is_set(), on_ready, retained_diagnostics)
            entry["stock_owner_returned"] = True
            entry["shutdown"] = value
            return value
        except BaseException as error:
            primary = error
            entry["error"] = type(error).__name__ + ": " + str(error)
            raise
        finally:
            errors = []
            if witnesses:
                try:
                    entry["parent_job_settlement"] = witnesses[0].settlement()
                except BaseException as error:
                    errors.append(error)
                    entry["parent_job_settlement_error"] = type(error).__name__ + ": " + str(error)
                finally:
                    try:
                        witnesses[0].close()
                    except BaseException as error:
                        errors.append(error)
            try:
                originals = retain_worker_originals(temporary, args.evidence / "run/worker-evidence")
                entry["original_worker_evidence"] = originals
                optional = setup._optional_failure_diagnostics(temporary)
                summary = {key: optional[key] for key in ("schema", "status", "complete")}
                summary["retained_originals"] = originals
                summary["runtime_context_status"] = optional.get("runtime_context", {}).get("status")
                summary["runtime_context_files"] = {
                    name: {key: row[key] for key in ("bytes", "sha256")}
                    for name, row in optional.get("runtime_context", {}).get("files", {}).items()}
                summary["representation"] = "Compact constructed observation; all original bytes are separate files."
                save(args.evidence / "run/optional-native-diagnostics.json", summary)
                entry["optional_native_diagnostics"] = summary
                if primary is None:
                    require(live_after is not None and entry["stock_owner_returned"] is True
                            and "parent_job_settlement" in entry,
                            "Successful lifetime needs the original complete live trace and retained Job proof.")
                    entry["normal_shutdown"] = session.verify_shutdown(
                        optional, entry["shutdown"], live_after, report["owned_server"],
                        entry["parent_job_settlement"])
                    require(originals["files"]["madlad7-v2-native-diagnostics.json"]
                            == entry["normal_shutdown"]["original_sink"],
                            "The complete original final sink differs from the normal after-audit.")
                    for name, row in entry["normal_shutdown"]["runtime_context_files"].items():
                        require(originals["files"]["runtime-context/" + name] == row,
                                "An original context file differs from the normal after-audit.")
            except BaseException as error:
                errors.append(error)
                entry["optional_native_diagnostics_error"] = type(error).__name__
            try:
                entry["firewall_after"] = boundary.call("Check")
            except BaseException as error:
                errors.append(error)
                entry["firewall_check_error"] = type(error).__name__ + ": " + str(error)
            try:
                entry["firewall_cleanup"] = boundary.call("Cleanup")
            except BaseException as error:
                errors.append(error)
                entry["firewall_cleanup_error"] = type(error).__name__ + ": " + str(error)
            entry["boundary_calls"] = boundary.calls
            if errors:
                if primary is None:
                    raise RuntimeError("Native parent ownership, evidence or firewall cleanup did not settle.") from errors[0]
                primary.add_note("Controller evidence/settlement retention also failed: " + type(errors[0]).__name__)
    ready_count = 0
    def announce(info):
        nonlocal ready_count, live_after
        ready_count += 1
        require(ready_count == 1 and len(health_observations) == len(processes) == 1,
                "The stock readiness callback, process or exact health identity differs.")
        original_announce(info)
        health_identity = health_observations[0]
        require(info["endpoint"] == ENDPOINT and info["model_label"] == ALIAS
                and info["source_lock_sha256"] == setup.LOCK_SHA256
                and info["protocol"] == core.PROTOCOL and info["engine"] == ENGINE
                and info["profile_id"] == PROFILE_ID and info["profile_name"] == PROFILE_NAME
                and info["core_sha256"] == session.CORE_SHA256
                and info["recipe_sha256"] == session.RECIPE_SHA256
                and info["pid"] == health_identity["pid"] == processes[0].pid
                and info["manifest_sha256"] == health_identity["manifest_sha256"],
                "The native owner identity changed.")
        report["owned_server"] = info
        lock, _ = setup.inputs()
        raw, live = session.read_live(info)
        session.check_live(live, info, core, completed=False)
        (args.evidence / "run/native-live-before.json").write_bytes(raw)
        report["native_live_before"] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        witness = session.NativeWitness(processes[0], info["pid"],
            Path(calls[0]["persistent_payload"]), live["runtime_admission"], args.bundle)
        witnesses.append(witness)
        report["native_modules_before"] = witness.modules()
        matrix = args.evidence / "run/matrix"
        try:
            result = probe.run(ENDPOINT, ALIAS, matrix, product=args.application, source_commit=APP)
        except BaseException:
            try:
                failed_raw, _ = session.read_live(info)
                (args.evidence / "run/native-live-failed.json").write_bytes(failed_raw)
                report["partial_native_trace"] = {"bytes": len(failed_raw),
                                                 "sha256": hashlib.sha256(failed_raw).hexdigest()}
            except BaseException as error:
                report["partial_native_trace_error"] = type(error).__name__
            raise
        report["application_probe"] = result
        require(result["status"] == "APPLICATION_PATH_PASS"
                and result["application_commit"] == APP
                and [row["direction"] for row in result["directions"]] == ["en-uk", "uk-en"]
                and all(row["quality_review"]["cases"] == 32 for row in result["directions"]),
                "The complete installed matrix did not pass.")
        rows, exports = exact_reviews(probe, matrix, result)
        save(args.evidence / "run/all64-review.json", {"linguistic_quality": "NOT_REVIEWED", "rows": rows})
        report["exports"] = exports
        report["export_payloads"] = sum(row["role"] == "payload" for row in exports)
        report["provenance_manifests"] = sum(row["role"] == "provenance" for row in exports)
        report["quality_rows"] = len(rows)
        report["translation_posts"] = sum(row["posts"] for row in result["directions"])
        wire = result["raw_wire"]
        require(report["translation_posts"] == 93 and len(wire) == 94
                and sum(row["method"] == "GET" for row in wire) == 1
                and sum(row["method"] == "POST" for row in wire) == 93,
                "The complete source-derived generic matrix call inventory differs.")
        request_files = sorted((matrix / "wire").glob("request-*.json"))
        require(len(request_files) == 93, "A raw original translation request is missing.")
        report["raw_requests"] = [{"path": path.relative_to(args.evidence).as_posix(),
                                  "bytes": path.stat().st_size, "sha256": digest(path)} for path in request_files]
        for observed_wire in wire:
            suffix = str(observed_wire["index"]) + ".json"
            response = matrix / "wire" / ("response-" + suffix)
            require(digest(response) == observed_wire["response_sha256"], "A raw model response changed.")
            if observed_wire["method"] == "POST":
                request = response.with_name("request-" + suffix)
                require(digest(request) == observed_wire["request_sha256"], "A raw request changed.")
        # This complete live trace is mandatory while the owned native process
        # still exists. A forced-stop child's optional final sink is not proof.
        raw, live = session.read_live(info)
        (args.evidence / "run/native-live-after.json").write_bytes(raw)
        live_after = live
        report["native_live_after"] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "native_pid": info["pid"], "native_is_owned_worker": True,
            "trace_records": live["trace"]["total_records"],
            "trace_bytes": live["trace"]["retained_bytes"],
            "actual_runtime_process": live["runtime_admission"]["actual_runtime_process"]}
        report["native_wire_binding"] = session.verify_native_matrix(
            core, live, info, original, result, matrix, Path(calls[0]["payload_manifest"]))
        report["native_modules_after"] = witness.modules()
        try:
            setup.run(manifest, cancelled=lambda: True)
        except RuntimeError as error:
            require("already in use" in str(error), "Unexpected second-start refusal.")
            report["occupied_endpoint"] = "REFUSED_WITH_EXISTING_OWNER_ALIVE"
        else:
            raise AssertionError("A second model launch adopted the occupied endpoint.")
        original_health(health_identity)
        report["same_owned_health_after_second_start"] = health_identity
        stopped.set()
    def confirmed(prompt):
        require(prompt == "Запустити? / Start? Enter YES: " and not prompts,
                "The delivered Start CLI asked an unexpected question.")
        prompts.append({"prompt": prompt, "answer": "YES", "explicit_qa_owner_consent": True})
        return "YES"
    setup._own_session, setup._announce, setup._health, setup.input = observed, announce, health, confirmed
    setup.start_owned_process = start
    try:
        report["start_cli_exit"] = setup.main(["--start-interactive", "--manifest", str(manifest)])
    finally:
        setup._own_session, setup._announce, setup._health = original_owner, original_announce, original_health
        setup.start_owned_process = original_start
        if original_input is absent:
            del setup.input
        else:
            setup.input = original_input
        restored = (setup._own_session is original_owner and setup._announce is original_announce
                    and setup._health is original_health and setup.run is original_run
                    and setup.main is original_main and setup.start_owned_process is original_start
                    and vars(setup).get("input", absent) is original_input)
        report["start_cli_observation"]["restoration"] = "PASS" if restored else "FAIL"
        after = {name: callable_identity(getattr(setup, name)) for name in observed_names}
        report["start_cli_observation"]["restored_callable_sources"] = after
        require(restored and after == identity_before, "A temporary setup observer did not restore.")
    require(report["start_cli_exit"] == 0 and ready_count == 1 and len(calls) == len(processes) == len(witnesses) == 1
            and calls[0]["stock_owner_returned"] is True and len(prompts) == 1
            and calls[0]["parent_job_settlement"]["exact_native_handle_signaled"] is True
            and calls[0]["normal_shutdown"]["status"] == "PASS_NORMAL_UNLOAD_AND_PARENT_SETTLEMENT",
            "The delivered Start CLI did not complete its actual owned lifetime.")
    with setup._reserve_endpoint():
        report["endpoint_released"] = True
    with setup.verified_runtime(manifest) as (lock, streams):
        report["unchanged_asset_inventory"] = json.loads(manifest.read_bytes())["files"]
        require(len(streams) == len(report["unchanged_asset_inventory"]), "The stock runtime inventory changed.")
        report["model"] = lock["model"]
        report["runtime"] = setup.RUNTIME
        report["recipe"] = lock["recipe"]
        report["recipe_sha256"] = lock["recipe_sha256"]
        report["core_sha256"] = lock["core_sha256"]
        report["profile_id"] = PROFILE_ID
        report["profile_name"] = PROFILE_NAME
        report["complete_model_after_audit"] = True
        report["complete_source_after_audit"] = True
        report["startup_model_copy_bytes"] = 0
    report["owned_family_stopped"] = True
    report["server_egress"] = "EXACT_NATIVE_PROGRAM_WFP_RULES_BEFORE_AND_AFTER"
    report["network_scope"] = "Numeric IPv4 loopback only; all other IPv4 and all IPv6 blocked. Controller negative controls executed; no extra native model request was generated."


def evidence_inventory(root):
    files = {}
    total = 0
    for path in sorted(root.rglob("*")):
        local(path)
        if path.is_dir():
            continue
        info = path.stat()
        require(path.is_file() and info.st_nlink == 1, "Evidence contains a nonordinary file.")
        total += info.st_size
        require(total <= MAX_EVIDENCE_BYTES and len(files) < 4096, "Evidence exceeds its finite bounds.")
        files[path.relative_to(root).as_posix()] = {"bytes": info.st_size, "sha256": digest(path)}
    return files


def run(args):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18)
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the exact installed Windows CORE with -I -B -X utf8.")
    for name in ("application", "qualification", "bundle", "source_proof", "kit", "kit_receipt",
                 "evidence"):
        setattr(args, name, local(getattr(args, name)).resolve(strict=True))
    args.runtime = local(args.runtime, exists=False)
    args.moved_runtime = local(args.moved_runtime, exists=False)
    require(args.application != args.qualification
            and not args.application.is_relative_to(args.qualification)
            and not args.qualification.is_relative_to(args.application), "Keep the two source checkouts separate.")
    for path in (args.bundle, args.kit, args.runtime, args.moved_runtime, args.evidence):
        require(not any(path == root or path.is_relative_to(root) for root in (args.application, args.qualification)),
                "Owned runtime/data/output must stay outside both checkouts.")
    require(not args.runtime.is_relative_to(args.evidence) and not args.moved_runtime.is_relative_to(args.evidence)
            and not args.evidence.is_relative_to(args.runtime) and not args.evidence.is_relative_to(args.moved_runtime),
            "Keep public evidence separate from model payloads.")
    require(not any(os.environ.get(name) for name in ("GITHUB_TOKEN", "GH_TOKEN", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN")),
            "The installed model controller must not receive acquisition or publication credentials.")
    require(re.fullmatch("[0-9a-f]{64}", args.source_proof_sha256)
            and re.fullmatch("[0-9a-f]{64}", args.kit_receipt_sha256), "Missing independently passed receipt pins.")
    (args.evidence / "run").mkdir(exist_ok=False)
    report = {"schema": "res09-madlad7-v2-installed-owner64/2", "status": "FAIL",
              "engine": ENGINE, "protocol": PROTOCOL, "profile_id": PROFILE_ID,
              "profile_name": PROFILE_NAME, "endpoint": ENDPOINT, "model_label": ALIAS,
              "application_commit": APP, "application_tree": TREE,
              "qualification_commit": args.qualification_commit, "python": sys.version,
              "executable": sys.executable, "execution": "INSTALLED_APPLICATION_AND_DELIVERED_OWNER_CLI",
              "linguistic_quality": "NOT_REVIEWED", "default_promotion": "NOT_QUALIFIED",
              "gui_or_nvda": "NOT_RUN_BY_THIS_ROUTE", "model_requests": "NOT_STARTED",
              "application_or_other_model_runtime_modified": False}
    started = time.monotonic()
    admission = builder = None
    primary = None
    try:
        report["source_before"] = source_identity(args)
        admission, builder, probe, numeric, before, session, core, original = load_helpers(args)
        report["installed_before"] = before
        kit_before = kit_identity(args, builder)
        report["kit_before"] = kit_before
        inputs_before = input_identity(args, builder, kit_before)
        report["acquisition_inputs_before"] = inputs_before
        setup_path = args.kit / "tools/madlad7-v2-setup/setup_madlad7_translation.py"
        setup = load_file("delivered_madlad7_v2_translation_setup", setup_path)
        lock, _ = setup.inputs()
        require(setup.MODEL == ALIAS and setup.ENDPOINT == ENDPOINT
                and setup.LOCK_SHA256 == kit_before["source_lock_sha256"]
                and setup.PROTOCOL == PROTOCOL and setup.ENGINE == ENGINE
                and setup.PROFILE_ID == PROFILE_ID and setup.PROFILE_NAME == PROFILE_NAME
                and setup.CORE_SHA256 == session.CORE_SHA256
                and setup.RECIPE_SHA256 == session.RECIPE_SHA256
                and setup.RECIPE == core.RECIPE, "The delivered setup identity changed.")
        report["loaded_module_origins_before"] = installed_module_origins(args)
        with deadline(INSTALL_SECONDS + 120) as (stopped, expired):
            manifest = install_and_move(args, setup, report, stopped)
        with deadline(RUN_SECONDS) as (stopped, expired):
            report["model_requests"] = "STARTED_BY_STOCK_OWNED_SERVER"
            run_delivered_start(args, setup, probe, numeric, report, stopped, manifest, session, core, original)
        require(report["owned_family_stopped"] is True and report["quality_rows"] == 64
                and report["translation_posts"] == 93
                and report["native_wire_binding"]["native_generation_calls"] == 328
                and report["native_wire_binding"]["native_score_calls"] == 2624
                and report["complete_model_after_audit"] is True,
                "The installed workload or exact complete idle after-audit is incomplete.")
        report["source_after"] = source_identity(args)
        report["installed_after"] = admission.installed_identity(args)
        report["kit_after"] = kit_identity(args, builder)
        report["acquisition_inputs_after"] = input_identity(args, builder, kit_before)
        report["loaded_module_origins_after"] = installed_module_origins(args)
        require(report["source_after"] == report["source_before"]
                and report["installed_after"] == before and report["kit_after"] == kit_before
                and report["acquisition_inputs_after"] == inputs_before,
                "Source, installed CORE, owner kit or original acquisition inputs changed.")
        report["evidence"] = evidence_inventory(args.evidence)
        report["status"] = "PASS"
    except BaseException as error:
        primary = error
        report["error"] = type(error).__name__ + ": " + str(error)
        raise
    finally:
        if "source_before" in report and "source_after" not in report:
            try:
                report["source_after"] = source_identity(args)
            except BaseException as error:
                report["source_after_error"] = type(error).__name__ + ": " + str(error)
        if admission is not None and "installed_after" not in report:
            try:
                report["installed_after"] = admission.installed_identity(args)
            except BaseException as error:
                report["installed_after_error"] = type(error).__name__ + ": " + str(error)
        report["seconds"] = round(time.monotonic() - started, 3)
        try:
            save(args.evidence / "qualification.json", report)
        except BaseException as report_error:
            if primary is not None:
                primary.add_note("Qualification report preservation also failed: " + type(report_error).__name__)
            else:
                raise
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("application", "qualification", "bundle", "source-proof", "kit", "kit-receipt",
                 "runtime", "moved-runtime", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("qualification-commit", "source-proof-sha256", "kit-receipt-sha256"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    result = run(args)
    print(json.dumps({"status": result["status"], "application_commit": APP,
                      "quality_rows": result.get("quality_rows", 0),
                      "translation_posts": result.get("translation_posts", 0),
                      "linguistic_quality": "NOT_REVIEWED", "default_promotion": "NOT_QUALIFIED"}, sort_keys=True))

if __name__ == "__main__":
    main()
