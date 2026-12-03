"""Diagnostic plain-output comparison on the full unchanged public EN/UK corpus.

This uses the same source application, stock model and owned native boundary,
with an explicit temporary output-format override. It is not unchanged product
qualification and cannot establish a qualified default. Original structured
outputs, new raw prompts/responses and all64 paired rows remain separate.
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

APP = "52d8e377992ac68c86cf598cdc3f69d15e66c726"
TREE = "c9abece6d9dd8a49a3280aff2ab9ad623427b492"
HERE = "carr-library/scripts/qualification/res09/qualify_qwen_full_corpus.py"
FIREWALL = "carr-library/scripts/qualification/res09/qwen_loopback_boundary.ps1"
PLAIN = "carr-library/scripts/qualification/res09/qwen_plain_output.py"
PLAIN_BLOB = "37e557b6d12ab5ca90d17940b8ca0c26ad3a3d76"
BASELINE = "carr-library/scripts/qualification/res09/qwen_structured_baseline64.json"
BASELINE_BLOB = "ae09ba6ebec82baf8b5f4b5e0e741bd626806ab1"
PINNED = {
    "packaging/setup_local_model.py": "056417b51a8a61ae2d2783a532ae5830fc8d376f",
    "packaging/qwen-setup/source-lock.json": "fe41486242086f745062a45c06d460fbad36c749",
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "scripts/res09_qwen_runtime_probe.py": "6ca3c1403d68b1f7fd70a6562dd9822ba28b6bef",
    "src/carr_library/assistant/translation_qwen.py": "ebf4672138a88bb9d1d7c84ae875f74b7478342d",
    "scripts/res09_quality_cases.py": "38e65befbed5872258cb8a0da12fa882f98d9a25",
    "scripts/res09_local_runtime_probe.py": "48dfc841f65baae52cedc31f51641d00eeddbe2f",
    "scripts/verify_windows_loopback_boundary.py": "cea373c7fb71aafbcc00292198a592bc0d88ffa9",
}
PREPARE_SECONDS = 900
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


def bound(root, commit, relative, expected=None):
    path = local(root / relative)
    raw = path.read_bytes()
    require(0 < len(raw) <= 4 * 1024**2, "Source member exceeds its bound.")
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
    tooling = {name: bound(args.qualification, args.qualification_commit, name, expected)
               for name, expected in ((HERE, None), (FIREWALL, None),
                                      (PLAIN, PLAIN_BLOB), (BASELINE, BASELINE_BLOB))}
    require(Path(__file__).resolve(strict=True) == (args.qualification / HERE).resolve(strict=True),
            "Use the exact qualification helper.")
    return {"application_commit": APP, "application_tree": TREE,
            "qualification_commit": args.qualification_commit, "application": application, "tooling": tooling}


def load_app(args):
    project = args.application / "carr-library"
    # This is an explicit SOURCE_APPLICATION route. No installed-origin claim.
    sys.path[:0] = [str(project / "src"), str(project), str(project / "scripts")]
    probe = importlib.import_module("res09_qwen_runtime_probe")
    boundary = importlib.import_module("verify_windows_loopback_boundary")
    require(Path(probe.__file__).resolve(strict=True) == project / "scripts/res09_qwen_runtime_probe.py",
            "The frozen application probe came from another source.")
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
            origins[name] = bound(args.application, APP, path.relative_to(args.application).as_posix())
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


def exact_reviews(probe, output):
    records, exports = [], []
    payload_names = {
        "translation.narration.json", "translated.txt", "original.txt", "bilingual.txt",
        "structured-translation.json", "structured-bilingual.html",
    }
    marker = "translation-provenance.json"
    require(len(probe.quality.CASES) == 32, "The original corpus count changed.")
    for direction in ("en-uk", "uk-en"):
        source, target = direction.split("-")
        folder = output / direction
        raw = (folder / "quality-review.json").read_bytes()
        review = json.loads(raw)
        require(len(review["cases"]) == 32, "The complete frozen direction is missing.")
        for actual, expected in zip(review["cases"], probe.quality.CASES, strict=True):
            require(actual["id"] == expected[0]
                    and actual["source"] == expected[1 if source == "en" else 2]
                    and actual["reference"] == expected[2 if source == "en" else 1],
                    "An original quality case or authored reference changed.")
            require(type(actual["derivative"]) is str, "A raw translated result is missing.")
            records.append({"direction": direction, **actual})
        export = local(folder / "export")
        files = sorted(export.iterdir())
        require({path.name for path in files} == payload_names | {marker},
                "The complete application export inventory changed.")
        observed = {}
        for path in files:
            local(path)
            require(path.is_file() and path.stat().st_nlink == 1, "An application export is not ordinary.")
            observed[path.name] = digest(path)
            exports.append({"path": path.relative_to(output).as_posix(),
                            "bytes": path.stat().st_size, "sha256": observed[path.name],
                            "role": "provenance" if path.name == marker else "payload"})
        provenance = json.loads((export / marker).read_bytes())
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
        original = probe.quality.render_cases(source).encode("utf-8")
        require((export / "original.txt").read_bytes() == original
                and provenance.get("source_sha256") == hashlib.sha256(original).hexdigest(),
                "The exported source differs from the frozen corpus.")
    require(len(records) == 64 and len(exports) == 14
            and sum(row["role"] == "payload" for row in exports) == 12
            and sum(row["role"] == "provenance" for row in exports) == 2,
            "The complete frozen matrix is missing.")
    return records, exports

def diagnostic_matrix(args, probe, report, endpoint):
    from carr_library.assistant import translation_qwen
    helper_path = args.qualification / PLAIN
    spec = importlib.util.spec_from_file_location("qwen_plain_output_diagnostic", helper_path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    before_raw = (args.qualification / BASELINE).read_bytes()
    baseline = json.loads(before_raw)
    require(baseline["row_count"] == 64 and len(baseline["rows"]) == 64,
            "The independently frozen structured baseline is incomplete.")
    for row in baseline["rows"]:
        require(hashlib.sha256(row["source"].encode("utf-8")).hexdigest() == row["source_sha256"]
                and hashlib.sha256(row["derivative"].encode("utf-8")).hexdigest() == row["derivative_sha256"],
                "An original structured source/output string changed.")
    with (args.evidence / "run/structured-baseline64.json").open("xb") as stream:
        stream.write(before_raw)
    record = {}
    report["plain_output_diagnostic"] = record
    report["structured_baseline"] = {"git_blob": BASELINE_BLOB, "bytes": len(before_raw),
        "sha256": hashlib.sha256(before_raw).hexdigest(), "original_run": 47172899356,
        "original_attempt": 2, "original_qualification": "3637823fff28973c643564ad47674e5eb7ef766a",
        "original_inventory_blob": "7985b8920bf67a3fcbe79e75edb5b23034362c87",
        "original_status": "FAIL_OUTER_EXPORT_CHECK_AND_MATERIAL_LINGUISTIC_FAILURES"}
    with helper.plain_output(translation_qwen, probe, args.evidence / "run", record):
        result = probe.run(SimpleNamespace(product=args.application, source_commit=APP,
            output=args.evidence / "run/matrix", origin=endpoint, direction="both", case=None))
    require(record["restoration"] == "PASS", "The temporary diagnostic override did not settle.")
    report["diagnostic_scope"] = {"temporary_adapter_override": True,
        "application_path_unchanged": False, "production_qualification": "NOT_CLAIMED",
        "raw_probe_report_status_scope": "TranslationService checks under the explicitly recorded diagnostic adapter.",
        "source_cases": 64, "input_rewriting": False, "output_rewriting": False,
        "default_promotion": "NOT_QUALIFIED"}
    return result


def paired_outputs(args, rows, posts):
    baseline = json.loads((args.qualification / BASELINE).read_bytes())["rows"]
    require(len(rows) == len(baseline) == 64, "The complete paired corpus is missing.")
    pairs = []
    for before, after in zip(baseline, rows, strict=True):
        require(all(before[name] == after[name] for name in ("direction", "id", "source", "reference")),
                "A paired frozen source/reference or order changed.")
        pairs.append({"direction": before["direction"], "id": before["id"],
            "source": before["source"], "reference": before["reference"], "checklist": before["checklist"],
            "structured_raw_output": before["derivative"], "plain_raw_output": after["derivative"],
            "source_sha256": before["source_sha256"], "structured_sha256": before["derivative_sha256"],
            "plain_sha256": hashlib.sha256(after["derivative"].encode("utf-8")).hexdigest()})
    save(args.evidence / "run/paired64-original-outputs.json",
         {"schema": "res09-plain-versus-structured-originals/1", "diagnostic_only": True,
          "source_cases": 64, "rows": pairs, "linguistic_quality": "NOT_REVIEWED",
          "default_promotion": "NOT_QUALIFIED"})
    return {"rows": 64, "path": "paired64-original-outputs.json", "actual_posts": posts}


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
        result = diagnostic_matrix(args, probe, report, setup.ENDPOINT)
        require(result["status"] == "APPLICATION_PATH_PASS"
                and [row["direction"] for row in result["directions"]] == ["en-uk", "uk-en"]
                and all(row["status"] == "APPLICATION_PATH_PASS" and row["cases"] == 32
                        for row in result["directions"]), "The complete application matrix did not pass.")
        report["application_probe"] = result
        rows, exports = exact_reviews(probe, args.evidence / "run/matrix")
        save(args.evidence / "run/all64-review.json", {"linguistic_quality": "NOT_REVIEWED", "rows": rows})
        report["exports"] = exports
        report["export_payloads"] = sum(row["role"] == "payload" for row in exports)
        report["provenance_manifests"] = sum(row["role"] == "provenance" for row in exports)
        report["quality_rows"] = len(rows)
        report["translation_posts"] = sum(row["translation_posts"] for row in result["directions"])
        require(len(report["plain_output_diagnostic"]["request_files"]) == report["translation_posts"],
                "A raw diagnostic request was not retained.")
        report["paired_outputs"] = paired_outputs(args, rows, report["translation_posts"])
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
    report = {"schema": "res09-qwen-plain64-diagnostic-windows/1", "status": "FAIL",
              "application_commit": APP, "application_tree": TREE,
              "qualification_commit": args.qualification_commit, "stage": args.stage,
              "execution": "SOURCE_APPLICATION_DIAGNOSTIC_TEMPORARY_OUTPUT_OVERRIDE", "installed_desktop": "NOT_RUN_BY_THIS_ROUTE",
              "linguistic_quality": "NOT_REVIEWED", "nvda": "NOT_RUN",
              "diagnostic_only": True, "application_path_unchanged": False,
              "production_qualification": "NOT_CLAIMED", "default_promotion": "NOT_QUALIFIED",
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
                      "application_commit": APP, "execution": "SOURCE_APPLICATION_DIAGNOSTIC_TEMPORARY_OUTPUT_OVERRIDE",
                      "quality_rows": report.get("quality_rows", 0),
                      "translation_posts": report.get("translation_posts", 0),
                      "linguistic_quality": "NOT_REVIEWED"}, sort_keys=True))


if __name__ == "__main__":
    main()
