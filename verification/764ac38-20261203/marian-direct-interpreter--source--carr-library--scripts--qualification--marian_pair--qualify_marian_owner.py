"""Actual installed Marian pair Setup, moved-runtime Start and unchanged full64.

The generated delivered CLI retains its exact owner and worker. A reversible
observer applies the already reviewed numeric Windows egress boundary before
the owned child starts, records its readiness and runs the original generic
local translation approval/pause/reopen/export matrix with both long documents.
No tokenizer, model, segmentation, decoder or application behavior is replaced.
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

APP = "9bb3a812678d4b58001db98bd7d06fcdfa0ae983"
TREE = "6e1784170dfb0e4fb5fe466c847e44d818ec24fa"
ALIAS = "opus-marian-pair-en-uk-634fdc4-uk-en-1b9a2a0-v1"
ENDPOINT = "http://127.0.0.1:18091"
HERE = "carr-library/scripts/qualification/marian_pair/qualify_marian_owner.py"
FIREWALL = "carr-library/scripts/qualification/res09/qwen_loopback_boundary.ps1"
PROBE = "carr-library/scripts/qualification/marian_pair/probe_installed_marian_pair.py"
ADMISSION = "carr-library/scripts/qualify_musicgen_owner_kit.py"
BUILDER = "carr-library/packaging/build_marian_owner_kit.py"
QUALIFICATION_PINS = {
    FIREWALL: "cc60a76e83f37759a5b40d90ab71b1216421cb5b",
    PROBE: "f4ccf855a7109eb781d7654669da629acc4c9cf6",
    ADMISSION: "504248217e601b2a4aea79e6515c1ef88adc44c4",
    BUILDER: "8a3efcc02210dc5799715bd60c15f933afcc00bd",
    "carr-library/scripts/qualification/marian_pair/marian-input-metadata.json": "6e642b8e1e379442f018ab28a9182f338eec9521",
}
APPLICATION_PINS = {
    "scripts/res09_quality_cases.py": "38e65befbed5872258cb8a0da12fa882f98d9a25",
    "scripts/res09_local_runtime_probe.py": "48dfc841f65baae52cedc31f51641d00eeddbe2f",
    "scripts/verify_windows_loopback_boundary.py": "cea373c7fb71aafbcc00292198a592bc0d88ffa9",
    "src/carr_library/assistant/translation_local.py": "62841bdeba2aebc9900f5ecff84cad01e42f7d5f",
    "src/carr_library/installation_lease.py": "0114cc74398d3846d64babf8eb8cf3996b46e99d",
    "src/carr_library/native_runtime.py": "ae95261fc5d49c6df6deb3e5ca8575ee9de8beaa",
    "src/carr_library/native_file_metadata.py": "148a20112a70b0543d14782061c83a9426246a18",
}
RUN_SECONDS = 3000
INSTALL_SECONDS = 900
MAX_EVIDENCE_BYTES = 64 * 1024**2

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
    admission = load_file("marian_current_core_admission", args.qualification / ADMISSION)
    args.source_root, args.qualification_root = args.application / "carr-library", args.qualification
    before = admission.installed_identity(args)
    builder = load_file("marian_owner_kit_packager", args.qualification / BUILDER)
    load_file("res09_quality_cases", args.application / "carr-library/scripts/res09_quality_cases.py")
    probe = load_file("marian_installed_corpus_probe", args.qualification / PROBE)
    numeric = load_file("marian_exact_numeric_boundary", args.application / "carr-library/scripts/verify_windows_loopback_boundary.py")
    return admission, builder, probe, numeric, before

def kit_identity(args, builder):
    require(digest(args.kit_receipt) == args.kit_receipt_sha256, "The actual builder receipt changed.")
    report = builder.decode(builder.read(args.kit_receipt))
    require(report["status"] == "KIT_READY_FOR_INSTALLED_QUALIFICATION"
            and report["application"] == {"commit": APP, "tree": TREE}
            and report["qualification_commit"] == args.qualification_commit
            and report["archive"]["all_member_bytes_rechecked"] is True
            and report["original_inputs_unchanged"] is True,
            "Use the complete current actual kit build.")
    require(local(report["extracted"]["root"]) == args.kit
            and report["complete_model_runtime_included"] is True,
            "The complete ZIP-extracted setup kit is required.")
    value, inventory = builder.verify_kit(args.kit)
    require(inventory == report["extracted"]["files"] == report["archive"]["members"]
            and len(inventory) == report["archive"]["member_count"]
            and value["application_commit"] == APP and value["application_tree"] == TREE
            and value["source_lock_sha256"] == report["source_lock_sha256"],
            "Kit source or exact inventory changed.")
    builder.check_row(local(report["archive"]["path"]), report["archive"])
    require(digest(args.kit / "tools/marian-pair-setup/setup_marian_translation.py")
            == report["setup_sha256"], "The generated setup changed.")
    return report

def input_identity(args, builder, kit_report):
    value = builder.admitted_conversion(args.converted_inputs,
        kit_report["conversion_provenance_sha256"])
    require(value == kit_report["conversion_inputs"],
            "The admitted complete two-direction conversion input changed.")
    return value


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
    manifest_raw = original.read_bytes()
    with setup.verified_runtime(original, cancelled=stopped.is_set) as (observed, streams):
        require(observed == lock, "The prepared source lock changed.")
        files = json.loads(manifest_raw)["files"]
        require(len(streams) == len(files), "Setup did not verify every optional runtime file.")
    report["setup_cli"].update(status="PASS", manifest_sha256=hashlib.sha256(manifest_raw).hexdigest(),
                                files=files)
    require(not stopped.is_set(), "Qualification stopped before the complete-runtime move.")
    os.rename(args.runtime, args.moved_runtime)
    moved = args.moved_runtime / setup.MANIFEST
    require(not os.path.lexists(args.runtime) and moved.read_bytes() == manifest_raw,
            "The old runtime survived or its relative manifest changed during the move.")
    with setup.verified_runtime(moved, cancelled=stopped.is_set) as (observed, streams):
        require(observed == lock and len(streams) == len(files),
                "The complete relocated runtime did not verify.")
    report["relocation"] = {"old_root": str(args.runtime), "new_root": str(args.moved_runtime),
                            "old_root_absent": True, "manifest_bytes_unchanged": True,
                            "manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
                            "all_files_verified_before_after": True, "files": files}
    return moved


def callable_identity(function):
    import inspect
    original = inspect.unwrap(function)
    code = original.__code__
    return {"module": original.__module__, "qualname": original.__qualname__,
            "file": str(Path(code.co_filename).resolve(strict=True)), "line": code.co_firstlineno,
            "source_sha256": hashlib.sha256(inspect.getsource(original).encode("utf-8")).hexdigest()}


def run_delivered_start(args, setup, probe, numeric, report, stopped, manifest):
    original_owner, original_announce = setup._own_session, setup._announce
    original_run, original_main, original_health = setup.run, setup.main, setup._health
    absent = object()
    original_input = vars(setup).get("input", absent)
    observed_names = ("_own_session", "_announce", "_health", "run", "main")
    identity_before = {name: callable_identity(getattr(setup, name)) for name in observed_names}
    calls, prompts, health_observations = [], [], []
    report["session_observations"] = calls
    report["start_cli_observation"] = {
        "argv": ["--start-interactive", "--manifest", str(manifest)],
        "original_callable_sources": identity_before,
        "temporary_symbols": ["input", "_announce", "_own_session", "_health"],
        "behavior": "Supply exact YES, delegate the shipped owner/health/announcement, run the unchanged installed matrix at readiness, and signal its normal cancellation callback. Observe one same-owner health after occupied-port refusal.",
        "production_adapter_or_wire_override": False, "restoration": "PENDING",
        "gui_or_keyboard_automation": "NOT_RUN", "confirmation_prompts": prompts,
        "stock_health_observations": health_observations}
    def health(expected):
        require(not health_observations, "The stock owner readiness health repeated.")
        health_observations.append(json.loads(json.dumps(expected)))
        return original_health(expected)
    def observed(command, native, temporary, manifest_sha256, cancelled, on_ready, diagnostics):
        require(not calls, "Only the single stock owned server session is admitted.")
        lock, _ = setup.inputs()
        executables = [native / name for name in lock["runtime"]["files"] if name.lower().endswith(".exe")]
        require(list(command) == setup._command(native, manifest_sha256)
                and Path(command[0]) == Path(sys._base_executable).resolve(strict=True)
                and list(command[1:4]) == ["-I", "-S", "-B"],
                "The stock isolated worker command differs.")
        require(digest(native / "manifest.json") == manifest_sha256,
                "The actual extracted worker manifest changed.")
        programs = [Path(sys.executable), Path(sys._base_executable), *executables]
        for path in (Path(sys.executable).with_name("pythonw.exe"), Path(sys._base_executable).with_name("pythonw.exe")):
            if path.is_file():
                programs.append(path)
        for path in programs:
            local(path)
            require(path.is_file(), "A declared native executable is missing.")
        entry = {"command": list(map(str, command)), "stock_owner_returned": False,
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
            return value
        except BaseException as error:
            primary = error
            entry["error"] = type(error).__name__ + ": " + str(error)
            raise
        finally:
            errors = []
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
            if errors and primary is None:
                raise RuntimeError("The native firewall boundary or cleanup did not settle.") from errors[0]
    ready_count = 0
    def announce(info):
        nonlocal ready_count
        ready_count += 1
        require(ready_count == 1 and len(health_observations) == 1,
                "The stock owner readiness callback or exact health identity differs.")
        original_announce(info)
        health_identity = health_observations[0]
        require(info["endpoint"] == ENDPOINT and info["model_label"] == ALIAS
                and info["source_lock_sha256"] == setup.LOCK_SHA256
                and info["protocol"] == "opus-marian-pair-ct2/1"
                and info["model_pair"] == setup.MODEL_PAIR
                and info["pid"] == health_identity["pid"]
                and info["manifest_sha256"] == health_identity["manifest_sha256"],
                "The native owner identity changed.")
        report["owned_server"] = info
        result = probe.run(ENDPOINT, ALIAS, args.evidence / "run/matrix",
                           product=args.application, source_commit=APP)
        report["application_probe"] = result
        require(result["status"] == "APPLICATION_PATH_PASS"
                and result["application_commit"] == APP
                and [row["direction"] for row in result["directions"]] == ["en-uk", "uk-en"]
                and all(row["quality_review"]["cases"] == 32 for row in result["directions"]),
                "The complete installed matrix did not pass.")
        rows, exports = exact_reviews(probe, args.evidence / "run/matrix", result)
        save(args.evidence / "run/all64-review.json", {"linguistic_quality": "NOT_REVIEWED", "rows": rows})
        report["exports"] = exports
        report["export_payloads"] = sum(row["role"] == "payload" for row in exports)
        report["provenance_manifests"] = sum(row["role"] == "provenance" for row in exports)
        report["quality_rows"] = len(rows)
        report["translation_posts"] = sum(row["posts"] for row in result["directions"])
        wire = result["raw_wire"]
        require(report["translation_posts"] == 80 and len(wire) == 81
                and sum(row["method"] == "GET" for row in wire) == 1
                and sum(row["method"] == "POST" for row in wire) == 80,
                "The unchanged full generic matrix call inventory differs.")
        request_files = sorted((args.evidence / "run/matrix/wire").glob("request-*.json"))
        require(len(request_files) == 80, "A raw stock translation request is missing.")
        report["raw_requests"] = [{"path": path.relative_to(args.evidence).as_posix(),
                                  "bytes": path.stat().st_size, "sha256": digest(path)} for path in request_files]
        for observed_wire in wire:
            suffix = str(observed_wire["index"]) + ".json"
            response = args.evidence / "run/matrix/wire" / ("response-" + suffix)
            require(digest(response) == observed_wire["response_sha256"], "A raw model response changed.")
            if observed_wire["method"] == "POST":
                request = response.with_name("request-" + suffix)
                require(digest(request) == observed_wire["request_sha256"], "A raw request changed.")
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
    try:
        report["start_cli_exit"] = setup.main(["--start-interactive", "--manifest", str(manifest)])
    finally:
        setup._own_session, setup._announce, setup._health = original_owner, original_announce, original_health
        if original_input is absent:
            del setup.input
        else:
            setup.input = original_input
        restored = (setup._own_session is original_owner and setup._announce is original_announce
                    and setup._health is original_health and setup.run is original_run
                    and setup.main is original_main and vars(setup).get("input", absent) is original_input)
        report["start_cli_observation"]["restoration"] = "PASS" if restored else "FAIL"
        after = {name: callable_identity(getattr(setup, name)) for name in observed_names}
        report["start_cli_observation"]["restored_callable_sources"] = after
        require(restored and after == identity_before, "A temporary setup observer did not restore.")
    require(report["start_cli_exit"] == 0 and ready_count == 1 and len(calls) == 1
            and calls[0]["stock_owner_returned"] is True and len(prompts) == 1,
            "The delivered Start CLI did not complete its actual owned lifetime.")
    with setup._reserve_endpoint():
        report["endpoint_released"] = True
    with setup.verified_runtime(manifest) as (lock, streams):
        report["unchanged_asset_inventory"] = json.loads(manifest.read_bytes())["files"]
        require(len(streams) == len(report["unchanged_asset_inventory"]), "The stock runtime inventory changed.")
        report["runtime_versions"] = lock["runtime"]["versions"]
        report["model_pair"] = lock["model_pair"]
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
                 "converted_inputs", "evidence"):
        setattr(args, name, local(getattr(args, name)).resolve(strict=True))
    args.runtime = local(args.runtime, exists=False)
    args.moved_runtime = local(args.moved_runtime, exists=False)
    require(args.application != args.qualification
            and not args.application.is_relative_to(args.qualification)
            and not args.qualification.is_relative_to(args.application), "Keep the two source checkouts separate.")
    for path in (args.bundle, args.kit, args.converted_inputs, args.runtime, args.moved_runtime, args.evidence):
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
    report = {"schema": "res09-marian-installed-owner64/1", "status": "FAIL",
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
        admission, builder, probe, numeric, before = load_helpers(args)
        report["installed_before"] = before
        kit_before = kit_identity(args, builder)
        report["kit_before"] = kit_before
        inputs_before = input_identity(args, builder, kit_before)
        report["converted_inputs_before"] = inputs_before
        setup_path = args.kit / "tools/marian-pair-setup/setup_marian_translation.py"
        setup = load_file("delivered_marian_translation_setup", setup_path)
        lock, _ = setup.inputs()
        require(setup.MODEL == ALIAS and setup.ENDPOINT == ENDPOINT
                and setup.LOCK_SHA256 == kit_before["source_lock_sha256"]
                and setup.PROTOCOL == "opus-marian-pair-ct2/1", "The delivered setup identity changed.")
        report["loaded_module_origins_before"] = installed_module_origins(args)
        with deadline(INSTALL_SECONDS + 120) as (stopped, expired):
            manifest = install_and_move(args, setup, report, stopped)
        with deadline(RUN_SECONDS) as (stopped, expired):
            report["model_requests"] = "STARTED_BY_STOCK_OWNED_SERVER"
            run_delivered_start(args, setup, probe, numeric, report, stopped, manifest)
        require(report["owned_family_stopped"] is True and report["quality_rows"] == 64,
                "The installed workload is incomplete.")
        report["source_after"] = source_identity(args)
        report["installed_after"] = admission.installed_identity(args)
        report["kit_after"] = kit_identity(args, builder)
        report["converted_inputs_after"] = input_identity(args, builder, kit_before)
        report["loaded_module_origins_after"] = installed_module_origins(args)
        require(report["source_after"] == report["source_before"]
                and report["installed_after"] == before and report["kit_after"] == kit_before
                and report["converted_inputs_after"] == inputs_before,
                "Source, installed CORE, owner kit or original conversion inputs changed.")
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
        save(args.evidence / "qualification.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("application", "qualification", "bundle", "source-proof", "kit", "kit-receipt",
                 "converted-inputs", "runtime", "moved-runtime", "evidence"):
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
