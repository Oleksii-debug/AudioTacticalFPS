"""Qualify actual local assistant proposals through the stock owned Windows Qwen runtime.

Uses authored public fixtures and unchanged production requests, validation,
review, persistence and Studio handoff. The caller retains the existing exact
asset verification, native ownership and numeric-loopback firewall boundary.
This route qualifies SOURCE_APPLICATION and does not claim installed desktop use.
"""
from __future__ import annotations

import _thread
import argparse
from contextlib import contextmanager
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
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

APP = "5339dd90f0600028c3a8adfe97d7d161b6a2ad47"
TREE = "1d8174ddc6fbec7f67500a9a914c0368906c709b"
HERE = "carr-library/scripts/qualification/res09/qualify_qwen_assistant.py"
PROBE = "carr-library/scripts/qualification/res09/qwen_assistant_probe.py"
FIREWALL = "carr-library/scripts/qualification/res09/qwen_loopback_boundary.ps1"
PINNED = {
    "packaging/setup_local_model.py": "056417b51a8a61ae2d2783a532ae5830fc8d376f",
    "packaging/qwen-setup/source-lock.json": "fe41486242086f745062a45c06d460fbad36c749",
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "src/carr_library/assistant/llm.py": "d64237e0c34d80100eaad6f6b64e34c1b99a55dc",
    "src/carr_library/providers.py": "ab2cc125e3d75efc2b857ae85a367c15f443d416",
    "src/carr_library/assistant/service.py": "ff9203a0223b673d546b940462882ac9c4a59bdf",
    "src/carr_library/assistant/models.py": "a7ca04dd22ed13df3776f7c5283443a36b36285d",
    "src/carr_library/assistant/production.py": "8d9c769d2edd23b3bead4c976629d3ee224d6a5d",
    "src/carr_library/assistant/studio_handoff.py": "703a79fa37b4d5475c71349780830f918cbee886",
    "scripts/verify_windows_loopback_boundary.py": "cea373c7fb71aafbcc00292198a592bc0d88ffa9",
}
PREPARE_SECONDS = 1800
RUN_SECONDS = 3000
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


def bound(root, commit, relative, expected=None, *, allow_empty_package_initializer=False):
    path = local(root / relative)
    raw = path.read_bytes()
    empty_package_initializer = (allow_empty_package_initializer is True
                                 and path.name == "__init__.py" and len(raw) == 0)
    require(0 < len(raw) <= 4 * 1024**2 or empty_package_initializer,
            "Source member exceeds its bound.")
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    require(raw == git(root, "show", commit + ":" + relative)
            and (expected is None or blob == expected), "Committed source member differs: " + relative)
    return {"blob": blob, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def source_identity(args):
    require(git(args.application, "rev-parse", "HEAD").decode().strip() == APP
            and git(args.application, "rev-parse", "HEAD^{tree}").decode().strip() == TREE,
            "Use the immutable merged application.")
    require(git(args.qualification, "rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "Qualification source identity changed.")
    git(args.application, "diff", "--exit-code", "HEAD", "--")
    git(args.qualification, "diff", "--exit-code", "HEAD", "--")
    application = {name: bound(args.application, APP, "carr-library/" + name, blob)
                   for name, blob in PINNED.items()}
    tooling = {name: bound(args.qualification, args.qualification_commit, name)
               for name in (HERE, FIREWALL, PROBE)}
    require(Path(__file__).resolve(strict=True) == (args.qualification / HERE).resolve(strict=True),
            "Use the exact qualification helper.")
    return {"application_commit": APP, "application_tree": TREE,
            "qualification_commit": args.qualification_commit, "application": application, "tooling": tooling}


def load_app(args):
    project = args.application / "carr-library"
    # This is an explicit SOURCE_APPLICATION route. No installed-origin claim.
    sys.path[:0] = [str(project / "src"), str(project), str(project / "scripts")]
    probe_path = args.qualification / PROBE
    probe_spec = importlib.util.spec_from_file_location("actual_qwen_assistant_probe", probe_path)
    probe = importlib.util.module_from_spec(probe_spec)
    probe_spec.loader.exec_module(probe)
    boundary = importlib.import_module("verify_windows_loopback_boundary")
    require(Path(probe.__file__).resolve(strict=True) == probe_path.resolve(strict=True),
            "The actual assistant probe came from another qualification source.")
    require(Path(boundary.__file__).resolve(strict=True) == project / "scripts/verify_windows_loopback_boundary.py",
            "The numeric boundary helper came from another source.")
    path = project / "packaging/setup_local_model.py"
    spec = importlib.util.spec_from_file_location("stock_qwen_local_setup", path)
    setup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setup)
    return setup, probe, boundary


def module_origins(args):
    project = args.application / "carr-library"
    origins = {}
    for name, module in tuple(sys.modules.items()):
        if not (name in ("carr_library", "bootstrap")
                or name.startswith(("carr_library.", "bootstrap."))):
            continue
        root = project / ("src" if name.startswith("carr_library") else "")
        expected = root.joinpath(*name.split("."))
        filename = getattr(module, "__file__", None)
        if filename is None:
            paths = tuple(Path(value).resolve(strict=True) for value in getattr(module, "__path__", ()))
            require(paths == (expected.resolve(strict=True),), "A source namespace escaped its exact directory.")
            origins[name] = {"namespace": expected.relative_to(args.application).as_posix()}
        else:
            path = Path(filename).resolve(strict=True)
            expected = expected / "__init__.py" if hasattr(module, "__path__") else expected.with_suffix(".py")
            require(path == expected.resolve(strict=True), "An application module came from another environment.")
            origins[name] = bound(args.application, APP, path.relative_to(args.application).as_posix(),
                                  allow_empty_package_initializer=hasattr(module, "__path__"))
    return origins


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


def full_runtime(args, setup, probe, numeric, report, stopped):
    manifest = args.runtime / setup.MANIFEST
    prepared = json.loads((args.evidence / "prepare/qualification.json").read_bytes())
    require(prepared["status"] == "PASS" and prepared["application_commit"] == APP
            and prepared["application_tree"] == TREE
            and prepared["manifest_sha256"] == digest(manifest), "The exact stock preparation is not ready.")
    original = setup._own_session
    calls = []
    report["session_observations"] = calls
    def observed(command, native, temporary, cancelled, on_ready, diagnostics):
        require(not calls, "Only the single stock owned server session is admitted.")
        lock, _ = setup.inputs()
        executables = [native / name for name in lock["runtime"]["files"] if name.lower().endswith(".exe")]
        require(Path(command[0]) == native / "llama-server.exe", "The stock native server changed.")
        programs = [Path(sys.executable), Path(sys._base_executable), *executables]
        for path in (Path(sys.executable).with_name("pythonw.exe"),
                     Path(sys._base_executable).with_name("pythonw.exe")):
            if path.is_file():
                programs.append(path)
        for path in programs:
            local(path)
            require(path.is_file(), "A declared native executable is missing.")
        entry = {"command": list(map(str, command)), "stock_owner_returned": False}
        calls.append(entry)
        boundary = Boundary(args, numeric, args.evidence / "run", programs)
        primary = None
        try:
            entry["firewall_before"] = boundary.call("Apply")
            entry["controller_egress"] = negative_control()
            entry["native_executable_sha256"] = {path.name: digest(path) for path in executables}
            value = original(command, native, temporary, cancelled, on_ready, diagnostics)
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
                # This also runs if Apply partially enabled profiles or rules.
                entry["firewall_cleanup"] = boundary.call("Cleanup")
            except BaseException as error:
                errors.append(error)
                entry["firewall_cleanup_error"] = type(error).__name__ + ": " + str(error)
            entry["boundary_calls"] = boundary.calls
            if errors and primary is None:
                raise RuntimeError("The native firewall boundary or cleanup did not settle.") from errors[0]
    setup._own_session = observed
    ready_count = 0
    def ready(info):
        nonlocal ready_count
        ready_count += 1
        require(ready_count == 1, "The stock owner callback repeated.")
        report["owned_server"] = info
        result = probe.run(SimpleNamespace(product=args.application, source_commit=APP,
            output=args.evidence / "run/planning", origin=setup.ENDPOINT,
            model_alias=setup.MODEL, cancelled=stopped.is_set))
        require(result["status"] == "PASS" and len(result["cases"]) == 6
                and result["model_requests"] == 6
                and all(row["status"] == "PASS" for row in result["cases"]),
                "The complete actual assistant model path did not pass.")
        report["application_probe"] = result
        report["planning_cases"] = len(result["cases"])
        report["model_requests"] = result["model_requests"]
        try:
            setup.run(manifest, cancelled=lambda: True)
        except RuntimeError as error:
            require("already in use" in str(error), "Unexpected second-start refusal.")
            report["occupied_endpoint"] = "REFUSED_WITH_EXISTING_OWNER_ALIVE"
        else:
            raise AssertionError("A second model launch adopted the occupied endpoint.")
        require(setup._ready(), "The refused second launch disturbed the owned server.")
        stopped.set()
    try:
        report["shutdown"] = setup.run(manifest, cancelled=stopped.is_set, on_ready=ready,
            diagnostics=lambda raw: (args.evidence / "run/owned-server.log").write_bytes(raw))
    finally:
        setup._own_session = original
    require(ready_count == 1 and len(calls) == 1
            and report["shutdown"]["owned_family_stopped"] is True, "The stock native owner did not settle.")
    with setup._reserve_endpoint():
        report["endpoint_released"] = True
    with setup.verified_runtime(manifest) as (lock, streams):
        report["unchanged_asset_inventory"] = json.loads(manifest.read_bytes())["files"]
        require(len(streams) == len(report["unchanged_asset_inventory"]), "The stock runtime inventory changed.")
        report["runtime_release"] = lock["runtime"]["release"]
        report["model_revision"] = lock["model"]["revision"]
    report["server_egress"] = "EXACT_NATIVE_PROGRAM_WFP_RULES_BEFORE_AND_AFTER"
    report["network_scope"] = "Numeric IPv4 loopback only; all other IPv4 and all IPv6 blocked. Controller negative controls were executed; no separate native server egress request was generated."


def run(args):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18)
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the exact Windows CPython3.11.18 with -I -B -X utf8.")
    args.application = local(args.application).resolve(strict=True)
    args.qualification = local(args.qualification).resolve(strict=True)
    args.runtime = local(args.runtime, exists=args.stage == "run")
    args.evidence = local(args.evidence)
    require(args.application != args.qualification
            and not args.application.is_relative_to(args.qualification)
            and not args.qualification.is_relative_to(args.application), "Keep application and qualification separate.")
    for source in (args.application, args.qualification):
        require(not args.runtime.is_relative_to(source) and not args.evidence.is_relative_to(source),
                "Keep runtime and evidence outside both source checkouts.")
    require(not args.runtime.is_relative_to(args.evidence) and not args.evidence.is_relative_to(args.runtime),
            "Keep evidence separate from model payloads.")
    output = args.evidence / args.stage
    output.mkdir(exist_ok=False)
    before = source_identity(args)
    setup, probe, numeric = load_app(args)
    report = {"schema": "resonance-qwen-assistant-windows/1", "status": "FAIL",
              "application_commit": APP, "application_tree": TREE,
              "qualification_commit": args.qualification_commit, "stage": args.stage,
              "execution": "SOURCE_APPLICATION", "installed_desktop": "NOT_RUN_BY_THIS_ROUTE",
              "planning_semantics": "EXACT_AUTHORED_FIXTURES", "nvda": "NOT_RUN",
              "server_egress": "NO_SERVER_STARTED", "source_before": before,
              "python": sys.version, "executable": sys.executable}
    started, primary = time.monotonic(), None
    try:
        with deadline(PREPARE_SECONDS if args.stage == "prepare" else RUN_SECONDS) as (stopped, expired):
            if args.stage == "prepare":
                require(not os.path.lexists(args.runtime), "The stock model output directory must be new.")
                report["preparation"] = setup.prepare(args.runtime, cancelled=stopped.is_set)
                report["manifest_sha256"] = digest(args.runtime / setup.MANIFEST)
            else:
                full_runtime(args, setup, probe, numeric, report, stopped)
            report["source_after"] = source_identity(args)
            require(report["source_after"] == before, "Source inputs changed during qualification.")
            report["loaded_module_origins"] = module_origins(args)
            report["status"] = "PASS"
    except BaseException as error:
        primary = error
        report["error"] = type(error).__name__ + ": " + str(error)
        raise
    finally:
        report["seconds"] = round(time.monotonic() - started, 3)
        if "source_after" not in report:
            try:
                report["source_after"] = source_identity(args)
            except BaseException as error:
                report["source_after_error"] = type(error).__name__ + ": " + str(error)
        save(output / "qualification.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "run"))
    for name in ("application", "qualification", "runtime", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    report = run(args)
    print(json.dumps({"status": report["status"], "stage": args.stage,
                      "application_commit": APP, "execution": "SOURCE_APPLICATION",
                      "planning_cases": report.get("planning_cases", 0),
                      "model_requests": report.get("model_requests", 0),
                      "planning_semantics": "EXACT_AUTHORED_FIXTURES"}, sort_keys=True))


if __name__ == "__main__":
    main()
