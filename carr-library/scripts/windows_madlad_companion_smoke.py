"""Actual Windows owner-companion, installed-client and launcher qualification.

Only the frozen synthetic research corpus is submitted. Model/service identity,
native ownership and complete immutable bytes are checked separately from output
quality. The existing eight material linguistic defects are not cleared here.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import runpy
import socket
import sys
import time

PRODUCT_SHA = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
PINS = {
    "scripts/public_windows_asr_probe.py": "cf5f7ca0ce69c07a795062bb1fbb1166a12dc280",
    "scripts/ci_check.py": "54fceacfdd960df079be325c208bc0f0c72517d5",
    "scripts/res09_local_runtime_probe.py": "48dfc841f65baae52cedc31f51641d00eeddbe2f",
    "scripts/res09_quality_cases.py": "d77768b0b158f978cb94d514e5902cb31966c126",
}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def source(product, name):
    path = product / name
    raw = path.read_bytes()
    require(blob(raw) == PINS[name], "A retained qualification source changed: " + name)
    return path


def write_new(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def read(path, limit=2 * 1024**2):
    raw = Path(path).read_bytes()
    require(len(raw) <= limit, "Qualification record exceeds its byte allowance.")
    return json.loads(raw.decode("utf-8"))


def api_for(companion, *, bootstrap=False):
    api = runpy.run_path(str(companion / "madlad_companion.py"))
    if bootstrap:
        api["bootstrap"](companion)
    return api


def installed_identity(product):
    require(os.name == "nt" and sys.flags.isolated and sys.flags.utf8_mode,
            "Use an actual isolated UTF-8 Windows qualification interpreter.")
    roots = {name: Path(importlib.import_module(name).__file__).resolve().parent
             for name in ("carr_library", "bootstrap")}
    checker = runpy.run_path(str(source(product, "scripts/ci_check.py")))
    namespace = {}
    exec(checker["INSTALLED_IDENTITY"], namespace)
    checked = namespace["verify_packaged_python"](product, roots)
    return {"files": checked, "roots": {name: str(path) for name, path in roots.items()},
            "source_commit": PRODUCT_SHA, "isolated": True}


def target_boundaries(companion, evidence, product, manifest_sha256):
    """Run in the actual bundled interpreter; never import the full application."""
    api = api_for(companion, bootstrap=True)
    api["_host"](companion)
    before = api["verify"](companion, expected_sha256=manifest_sha256)
    report = {"schema": "resonance-madlad-native-boundaries/1", "status": "FAIL",
              "source_commit": PRODUCT_SHA, "python": str(Path(sys.executable).resolve())}
    try:
        versions = {}
        for name, expected in api["PACKAGES"].items():
            import importlib.metadata
            actual = importlib.metadata.version(name)
            module = importlib.import_module("yaml" if name == "pyyaml" else name)
            require(actual == expected and Path(module.__file__).resolve().is_relative_to(companion / "runtime"),
                    "The actual native package escaped the admitted runtime: " + name)
            versions[name] = actual
        import ctranslate2
        require("int8" in ctranslate2.get_supported_compute_types("cpu"),
                "The actual Windows CPU runtime does not support requested int8.")
        native = runpy.run_path(str(source(product, "scripts/public_windows_asr_probe.py")))
        native["require_bundled_native_modules"](report, companion / "runtime", phase="madlad-native-imports")
        report["packages"] = versions
        # A real listener owned by this probe must survive the refused startup.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
            occupied.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            occupied.bind(("127.0.0.1", 0))
            occupied.listen(1)
            port = occupied.getsockname()[1]
            expected = {("127.0.0.1", os.getpid())}
            require(api["listener_owners"](port) == expected, "The occupied-port fixture lacks native PID ownership.")
            refused_state = evidence / "occupied-refused"
            refused = api["CompanionSession"](companion, refused_state, port=port,
                                              expected_sha256=manifest_sha256)
            try:
                refused.start()
            except OSError:
                pass
            else:
                raise RuntimeError("A foreign occupied port was not refused.")
            require(refused.child is None and not refused_state.exists()
                    and api["listener_owners"](port) == expected and occupied.fileno() >= 0,
                    "Refused startup changed the unrelated native listener.")
        # Deterministic cancellation after a real owned child is created,
        # before readiness. No sleep or fake process stands in for native cleanup.
        cancelled = api["CompanionSession"](companion, evidence / "cancelled-start",
                                            expected_sha256=manifest_sha256)
        seen = []
        def cancel_after_spawn():
            if cancelled.child is not None:
                seen.append((cancelled.child.pid, time.monotonic()))
                return True
            return False
        try:
            cancelled.start(cancelled=cancel_after_spawn)
        except InterruptedError:
            pass
        else:
            raise RuntimeError("The actual owned startup did not acknowledge cancellation.")
        require(len(seen) == 1 and cancelled.child is None
                and not any(thread.is_alive() for thread in cancelled.readers)
                and ("127.0.0.1", seen[0][0]) not in api["listener_owners"](5000)
                and time.monotonic() - seen[0][1] < 15,
                "Cancelled startup did not settle its exact native family and diagnostic streams.")
        stopped = read(evidence / "cancelled-start/stopped.json")
        require(stopped == {"status": "STOPPED", "pid": seen[0][0], "family_quiescent": True},
                "Cancellation has no actual owned-stop receipt.")
        require(api["verify"](companion, expected_sha256=manifest_sha256) == before,
                "Native imports or cancellation changed the complete companion.")
        report.update(status="PASS", occupied_port="REFUSED_WITH_FOREIGN_LISTENER_UNCHANGED",
                      cancelled_child_pid=seen[0][0], owned_startup_cancel="PASS",
                      complete_companion_unchanged=True, manifest_sha256=manifest_sha256)
    except BaseException as error:
        report.update(error_type=type(error).__name__, error=str(error))
        raise
    finally:
        write_new(evidence / "native-boundaries.json", report)
    return report


def wait_ready(process, state_parent, api, expected_sha256):
    deadline = time.monotonic() + api["STARTUP_SECONDS"] + 120
    while time.monotonic() < deadline:
        require(process.poll() is None, "The actual CMD launcher exited before service readiness.")
        sessions = list(state_parent.iterdir()) if state_parent.exists() else []
        require(len(sessions) <= 1, "The launcher created more than one translation session.")
        if sessions:
            path = sessions[0] / "ready.json"
            if path.exists():
                try:
                    row = read(path)
                except json.JSONDecodeError:
                    time.sleep(.05)
                    continue
                require(row.get("status") == "READY" and row.get("manifest_sha256") == expected_sha256
                        and row.get("origin") == "http://127.0.0.1:5000"
                        and type(row.get("pid")) is int and row["pid"] > 0
                        and row.get("languages") == api["CATALOG"],
                        "The actual launcher did not publish the exact admitted readiness identity.")
                require(api["listener_owners"](5000) == {("127.0.0.1", row["pid"])},
                        "The ready socket does not belong to the actual launched worker.")
                return sessions[0], row
        time.sleep(.05)
    raise TimeoutError("The actual StartTranslation.cmd did not become ready within its bounded allowance.")


def qualify(companion, evidence, product, parts_manifest):
    from carr_library.audio.capture_process import run_process, start_owned_process, stop_owned_process
    from carr_library.audio.capture_types import AudioBudget
    require(not evidence.exists(), "Use a new qualification evidence directory.")
    evidence.mkdir()
    report = {"schema": "resonance-madlad-windows-qualification/1", "status": "FAIL",
              "source_commit": PRODUCT_SHA, "tooling_commit": os.environ.get("TOOLING_SHA"),
              "native_windows": "NOT_RUN",
              "professional_linguistic_acceptance": "FAIL", "prior_material_defects": 8,
              "human_bilingual_review": "NOT_RUN", "nvda": "NOT_RUN",
              "distribution": "OWNER_PRIVATE_ONLY", "api_loaded_weight_attestation": "NOT_ATTESTED"}
    api = api_for(companion)
    process = None
    try:
        report["installed_application"] = installed_identity(product)
        parts = read(parts_manifest, 65536)
        require(parts.get("schema") == "resonance-madlad-parts/1"
                and parts.get("source_commit") == PRODUCT_SHA, "Wrong private delivery record.")
        manifest_sha256 = parts["companion_manifest_sha256"]
        before = api["verify"](companion, expected_sha256=manifest_sha256)
        report["companion_manifest_sha256"] = manifest_sha256
        report["delivery"] = parts
        report["parts_manifest_sha256"] = hashlib.sha256(parts_manifest.read_bytes()).hexdigest()
        target = companion / "runtime/python.exe"
        command = [str(target), "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
                   "--target-boundaries", "--companion", str(companion), "--evidence", str(evidence),
                   "--product", str(product), "--parts-manifest", str(parts_manifest)]
        result = run_process(command, budget=AudioBudget(timeout=600, max_log_bytes=1024**2),
                             cwd=evidence, owned_tree=True, allow_failure=True)
        write_new(evidence / "native-boundaries-process.json",
                  {"exit_code": result.returncode, "stdout": result.stdout.decode("utf-8", errors="backslashreplace"),
                   "stderr": result.stderr.decode("utf-8", errors="backslashreplace")})
        require(result.returncode == 0 and read(evidence / "native-boundaries.json")["status"] == "PASS",
                "Actual bundled native boundaries failed.")
        local_appdata = evidence / "native launcher state Ω"
        local_appdata.mkdir()
        state_parent = local_appdata / "Sceneria/Resonance/TranslationSessions"
        environment = dict(os.environ, LOCALAPPDATA=str(local_appdata),
                           PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
        # Same fixed relative-name/cwd pattern as the existing native launcher
        # gate; no user path is interpolated into command-interpreter syntax.
        with (evidence / "launcher.stdout.txt").open("xb") as stdout, \
                (evidence / "launcher.stderr.txt").open("xb") as stderr:
            process = start_owned_process([str(cmd), "/d", "/c", ".\\StartTranslation.cmd"],
                cwd=companion, env=environment, stdin_pipe=True, stdout=stdout, stderr=stderr)
            try:
                state, ready = wait_ready(process, state_parent, api, manifest_sha256)
                identity = read(state / "worker-identity.json")
                require(identity["pid"] == ready["pid"] and identity["manifest_sha256"] == manifest_sha256
                        and Path(identity["python"]).resolve() == target.resolve()
                        and identity["device"] == "cpu" and identity["compute_type"] == "int8",
                        "The actual service worker identity differs from the launcher admission.")
                quality_path = source(product, "scripts/res09_quality_cases.py")
                require("res09_quality_cases" not in sys.modules, "Unexpected preloaded quality fixture.")
                spec = importlib.util.spec_from_file_location("res09_quality_cases", quality_path)
                quality = importlib.util.module_from_spec(spec)
                sys.modules["res09_quality_cases"] = quality
                spec.loader.exec_module(quality)
                client = runpy.run_path(str(source(product, "scripts/res09_local_runtime_probe.py")))
                application = client["run"](ready["origin"], "MADLAD admitted owner companion",
                                            evidence / "application", quality_review=True)
                require(application["status"] == "APPLICATION_PATH_PASS"
                        and [(row["direction"], row["posts"], len(row["files"])) for row in application["directions"]]
                            == [("en-uk", 40, 6), ("uk-en", 40, 6)],
                        "The unchanged bilingual application corpus did not complete every required request/export.")
                require(api["listener_owners"](5000) == {("127.0.0.1", ready["pid"])}
                        and process.poll() is None, "The actual service lost native ownership during application execution.")
                process.stdin.write(b"\r\n")
                process.stdin.flush()
                process.stdin.close()
                require(process.wait(timeout=20) == 0, "Normal Enter stop did not close the actual CMD launcher.")
            finally:
                stop_owned_process(process)
        stopped = read(state / "stopped.json")
        require(stopped == {"status": "STOPPED", "pid": ready["pid"], "family_quiescent": True}
                and not api["listener_owners"](5000)
                and getattr(process, "_carr_family_quiescent", False),
                "Normal launcher stop did not acknowledge complete native family closure.")
        require(api["verify"](companion, expected_sha256=manifest_sha256) == before,
                "Actual model/client execution changed the complete installed companion.")
        require(hashlib.sha256(parts_manifest.read_bytes()).hexdigest() == report["parts_manifest_sha256"],
                "The private delivery record changed during execution.")
        report.update(status="PASS", native_windows="PASS", installed_client="PASS",
                      actual_translation_posts=80, exported_files=12, actual_cmd_launcher="PASS",
                      normal_enter_stop="PASS", owned_startup_cancel="PASS", occupied_port_refusal="PASS",
                      complete_companion_unchanged=True, source_originals_retained=True,
                      application_report_sha256=hashlib.sha256((evidence / "application/runtime-evidence.json").read_bytes()).hexdigest(),
                      native_boundaries_sha256=hashlib.sha256((evidence / "native-boundaries.json").read_bytes()).hexdigest())
    except BaseException as error:
        report.update(error_type=type(error).__name__, error=str(error))
        raise
    finally:
        if process is not None:
            stop_owned_process(process)
        write_new(evidence / "qualification.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("companion", "evidence", "product", "parts-manifest"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--target-boundaries", action="store_true")
    args = parser.parse_args(argv)
    require(os.name == "nt" and sys.flags.isolated and sys.flags.utf8_mode,
            "This probe requires actual isolated UTF-8 Windows execution.")
    for name in ("companion", "product", "parts_manifest"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    args.evidence = args.evidence.absolute()
    if args.target_boundaries:
        manifest_sha256 = read(args.parts_manifest, 65536)["companion_manifest_sha256"]
        report = target_boundaries(args.companion, args.evidence, args.product, manifest_sha256)
    else:
        report = qualify(args.companion, args.evidence, args.product, args.parts_manifest)
    print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

