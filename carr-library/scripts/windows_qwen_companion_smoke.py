"""Actual pinned Windows Qwen owner lifecycle and installed-provider transport.

The separate eight-case Linux semantic matrix remains its own acceptance gate.
These two fixed public prompts prove only the native runtime and real installed
provider path; no downloaded model, DLL or generated text is published.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import importlib
import json
import os
from pathlib import Path
import runpy
import socket
import sys
import time
import types

PRODUCT_SHA = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
CONTROLLER_BLOB = "89e26b288c200c99c31c6493bd9553f74c0132aa"
PINS = {
    "scripts/public_windows_asr_probe.py": "cf5f7ca0ce69c07a795062bb1fbb1166a12dc280",
    "scripts/ci_check.py": "54fceacfdd960df079be325c208bc0f0c72517d5",
}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def bounded_bytes(path, maximum):
    with Path(path).open("rb") as stream:
        raw = stream.read(maximum + 1)
    require(len(raw) <= maximum, "Qualification input exceeds its byte allowance.")
    return raw


def read(path, maximum=2 * 1024**2):
    return json.loads(bounded_bytes(path, maximum).decode("utf-8"))


def write(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2, allow_nan=False)
        stream.write("\n")


def source(product, name):
    path = product / name
    require(blob(bounded_bytes(path, 2 * 1024**2)) == PINS[name],
            "The original qualification source changed: " + name)
    return path


def api_for(companion, *, bootstrap=False):
    path = companion / "qwen_companion.py"
    raw = bounded_bytes(path, 512 * 1024)
    require(blob(raw) == CONTROLLER_BLOB, "The reviewed Qwen owner source changed.")
    module = types.ModuleType("qualified_qwen_owner")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    if bootstrap:
        module.bootstrap(companion)
    return module


def installed_identity(product):
    require(os.name == "nt" and sys.flags.isolated and sys.flags.utf8_mode
            and sys.dont_write_bytecode and sys.version_info[:3] == (3, 11, 9)
            and ctypes.sizeof(ctypes.c_void_p) == 8,
            "Use the exact isolated UTF-8 Windows x64 control interpreter.")
    roots = {name: Path(importlib.import_module(name).__file__).resolve().parent
             for name in ("carr_library", "bootstrap")}
    checker = runpy.run_path(str(source(product, "scripts/ci_check.py")))
    namespace = {}
    exec(checker["INSTALLED_IDENTITY"], namespace)
    count = namespace["verify_packaged_python"](product, roots)
    return {"files": count, "roots": {name: str(path) for name, path in roots.items()},
            "source_commit": PRODUCT_SHA, "isolated": True}


def target_boundaries(companion, evidence, product, manifest_sha256):
    api = api_for(companion, bootstrap=True)
    api._host(companion)
    before = api.verify(companion, expected_sha256=manifest_sha256)
    report = {"schema": "resonance-qwen-native-boundaries/1", "status": "FAIL",
              "source_commit": PRODUCT_SHA, "python": str(Path(sys.executable).resolve())}
    try:
        native = runpy.run_path(str(source(product, "scripts/public_windows_asr_probe.py")))
        native["require_bundled_native_modules"](report, companion / "runtime",
                                                 phase="Qwen bundled controller host")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
            occupied.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            occupied.bind(("127.0.0.1", 0))
            occupied.listen(1)
            port = occupied.getsockname()[1]
            expected = {("127.0.0.1", os.getpid())}
            require(api.listener_owners(port) == expected, "The foreign socket lacks native PID ownership.")
            state = evidence / "occupied-refused"
            refused = api.CompanionSession(companion, state, port=port, expected_sha256=manifest_sha256)
            try:
                refused.start()
            except OSError:
                pass
            else:
                raise RuntimeError("The actual foreign listener was not refused.")
            require(refused.child is None and not state.exists()
                    and api.listener_owners(port) == expected and occupied.fileno() >= 0,
                    "Refusal changed the unrelated native listener.")
        cancelled = api.CompanionSession(companion, evidence / "cancelled-start",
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
            raise RuntimeError("The real owned native startup did not acknowledge cancellation.")
        require(len(seen) == 1 and cancelled.child is None
                and not any(thread.is_alive() for thread in cancelled.readers)
                and ("127.0.0.1", seen[0][0]) not in api.listener_owners(18089)
                and time.monotonic() - seen[0][1] < 15,
                "Cancelled startup did not settle its actual native family and streams.")
        require(read(evidence / "cancelled-start/stopped.json")
                == {"status": "STOPPED", "pid": seen[0][0], "family_quiescent": True},
                "Cancelled startup has no exact owned-stop receipt.")
        require(api.verify(companion, expected_sha256=manifest_sha256) == before,
                "The native boundary probes changed the complete companion.")
        report.update(status="PASS", occupied_port="REFUSED_WITH_FOREIGN_LISTENER_UNCHANGED",
                      cancelled_child_pid=seen[0][0], owned_startup_cancel="PASS",
                      complete_companion_unchanged=True, manifest_sha256=manifest_sha256)
    except BaseException as error:
        report.update(error_type=type(error).__name__, error=str(error))
        raise
    finally:
        write(evidence / "native-boundaries.json", report)


def wait_ready(process, state_parent, api, manifest_sha256):
    # The controller retains its original 90-second post-spawn deadline.
    # The wrapper also admits its preceding complete multi-GiB checksum pass.
    deadline = time.monotonic() + api.STARTUP_SECONDS + 120
    while time.monotonic() < deadline:
        require(process.poll() is None, "StartPlanner.cmd exited before readiness.")
        sessions = list(state_parent.iterdir()) if state_parent.exists() else []
        require(len(sessions) <= 1, "The native launcher created more than one planner session.")
        if sessions:
            path = sessions[0] / "ready.json"
            if path.exists():
                try:
                    row = read(path)
                except json.JSONDecodeError:
                    time.sleep(.05)
                    continue
                require(row.get("status") == "READY" and row.get("manifest_sha256") == manifest_sha256
                        and row.get("origin") == "http://127.0.0.1:18089/v1"
                        and row.get("model_id") == api.MODEL_ID
                        and type(row.get("pid")) is int and row["pid"] > 0,
                        "The native launcher did not publish the exact admitted readiness identity.")
                require(api.listener_owners(18089) == {("127.0.0.1", row["pid"])},
                        "The ready socket is not owned by the actual launched native server.")
                return sessions[0], row
        time.sleep(.05)
    raise TimeoutError("The actual StartPlanner.cmd did not reach its bounded readiness.")


def native_server_modules(pid, companion, api, product):
    """Observe only the already proven child PID; never discover or adopt one."""
    require(api.listener_owners(18089) == {("127.0.0.1", pid)}, "Native ownership changed before module inspection.")
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = [wintypes.HANDLE], wintypes.BOOL
    kernel.GetProcessId.argtypes, kernel.GetProcessId.restype = [wintypes.HANDLE], wintypes.DWORD
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    psapi.EnumProcessModulesEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE),
                                          wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
    psapi.EnumProcessModulesEx.restype = wintypes.BOOL
    psapi.GetModuleFileNameExW.argtypes = [wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    psapi.GetModuleFileNameExW.restype = wintypes.DWORD
    handle = kernel.OpenProcess(0x0400 | 0x0010, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        require(kernel.GetProcessId(handle) == pid, "The observed process handle belongs to another PID.")
        path_buffer, path_size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        if not kernel.QueryFullProcessImageNameW(handle, 0, path_buffer, ctypes.byref(path_size)):
            raise ctypes.WinError(ctypes.get_last_error())
        server = companion / "server"
        require(Path(path_buffer.value).resolve() == (server / "llama-server.exe").resolve(),
                "The owned native PID is not the exact bundled server executable.")
        modules, needed = (wintypes.HMODULE * 4096)(), wintypes.DWORD()
        if not psapi.EnumProcessModulesEx(handle, modules, ctypes.sizeof(modules), ctypes.byref(needed), 3):
            raise ctypes.WinError(ctypes.get_last_error())
        require(0 < needed.value <= ctypes.sizeof(modules)
                and needed.value % ctypes.sizeof(wintypes.HMODULE) == 0,
                "The actual native module inventory is incomplete or exceeds its allowance.")
        classifier = runpy.run_path(str(source(product, "scripts/public_windows_asr_probe.py")))["native_module_flags"]
        manifest = read(companion / "companion-manifest.json", api.MAX_MANIFEST)
        inventory = {name.casefold(): checksum for name, checksum in manifest["files"].items()}
        require(len(inventory) == len(manifest["files"]), "The complete native inventory contains a case alias.")
        server_names = {Path(name).name.casefold() for name in manifest["files"] if name.startswith("server/")}
        rows = []
        for module in modules[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:
            buffer = ctypes.create_unicode_buffer(32768)
            length = psapi.GetModuleFileNameExW(handle, module, buffer, len(buffer))
            if not 0 < length < len(buffer):
                raise ctypes.WinError(ctypes.get_last_error())
            path = Path(buffer.value).resolve()
            inside = path.is_relative_to(server)
            checksum = sha(path)
            row = {"name": path.name, "path": str(path), "sha256": checksum,
                   "in_bundled_server": inside, **classifier(path.name)}
            require(not (row["vc_or_openmp"] or path.name.casefold() in server_names) or inside,
                    "The native server borrowed a dependency outside its sealed server directory: " + path.name)
            if inside:
                require(inventory.get(path.relative_to(companion).as_posix().casefold()) == checksum,
                        "A loaded native server module differs from its complete companion inventory.")
            rows.append(row)
        names = {row["name"].casefold() for row in rows if row["in_bundled_server"]}
        require({"llama-server.exe", "llama.dll", "msvcp140_codecvt_ids.dll"} <= names,
                "The actual loaded server did not prove its required native closure.")
    finally:
        kernel.CloseHandle(handle)
    require(api.listener_owners(18089) == {("127.0.0.1", pid)}, "Native ownership changed during module inspection.")
    return sorted(rows, key=lambda row: row["path"].casefold())


def provider_requests(evidence, api, pid):
    from carr_library.providers import BudgetLedger, JobApproval, LocalPlanRequest, ProviderGateway, ProviderProfile
    profile = ProviderProfile("qwen-native-owner", "Qualified local Qwen", "openai-compatible",
        "http://127.0.0.1:18089/v1", api.MODEL_ID, ("llm",), local=True)
    ledger = BudgetLedger(evidence / "provider-ledger.sqlite")
    gateway = ProviderGateway(ledger)
    results = []
    for language, expected in (("en", "Ready"), ("uk", "Готово")):
        text = 'Return only one JSON object with exactly the key "ack" and the exact string value ' + json.dumps(expected, ensure_ascii=False) + '. Do not translate or add text.'
        request = LocalPlanRequest("llm", text)
        job = "qwen-native-" + language
        approval = JobApproval(job, profile.fingerprint, (request.fingerprint(profile),),
                               budget_micros=0, max_calls=1, mode="LOCAL_ONLY", allow_loopback=True)
        require(api.listener_owners(18089) == {("127.0.0.1", pid)}, "The native model lost socket ownership before its request.")
        raw = gateway.perform(profile, request, approval=approval, operation_id=job,
                              estimated_micros=0)
        response = json.loads(raw)
        content = response["choices"][0]["message"]["content"]
        require(json.loads(content) == {"ack": expected},
                "The actual native model did not return the exact fixed " + language + " transport fixture.")
        require(api.listener_owners(18089) == {("127.0.0.1", pid)}, "The native model lost socket ownership during its request.")
        results.append({"language": language, "status": "PASS", "request_sha256": request.fingerprint(profile),
                        "response_sha256": hashlib.sha256(raw).hexdigest(),
                        "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()})
    with ledger._db() as database:
        operations = database.execute("SELECT id,state FROM operation ORDER BY id").fetchall()
    require(operations == [("qwen-native-en", "complete"), ("qwen-native-uk", "complete")],
            "The installed provider ledger did not retain both actual completed requests.")
    return results


def qualify(companion, evidence, product, manifest_sha256):
    from carr_library.audio.capture_process import run_process, start_owned_process, stop_owned_process
    from carr_library.audio.capture_types import AudioBudget
    require(not evidence.exists(), "Use a new external evidence directory.")
    evidence.mkdir()
    report = {"schema": "resonance-qwen-windows-qualification/1", "status": "FAIL",
              "source_commit": PRODUCT_SHA, "tooling_commit": os.environ.get("TOOLING_SHA"),
              "native_windows": "NOT_RUN", "full_semantic_matrix": "SEPARATE_REQUIRED_GATE",
              "native_gui": "NOT_RUN", "nvda": "NOT_RUN", "distribution": "OWNER_LOCAL_ONLY",
              "api_loaded_weight_attestation": "NOT_ATTESTED"}
    api, process = api_for(companion), None
    try:
        report["installed_application"] = installed_identity(product)
        before = api.verify(companion, expected_sha256=manifest_sha256)
        report["companion_manifest_sha256"] = manifest_sha256
        command = [str(companion / "runtime/python.exe"), "-I", "-B", "-X", "utf8",
                   str(Path(__file__).resolve()), "--target-boundaries", "--companion", str(companion),
                   "--evidence", str(evidence), "--product", str(product), "--manifest-sha256", manifest_sha256]
        result = run_process(command, budget=AudioBudget(timeout=600, max_log_bytes=1024**2),
                             cwd=evidence, owned_tree=True, allow_failure=True)
        write(evidence / "native-boundaries-process.json",
              {"exit_code": result.returncode, "stdout": result.stdout.decode("utf-8", "backslashreplace"),
               "stderr": result.stderr.decode("utf-8", "backslashreplace")})
        require(result.returncode == 0 and read(evidence / "native-boundaries.json")["status"] == "PASS",
                "Actual bundled native boundary qualification failed.")
        local_appdata = evidence / "native planner state Ω"
        local_appdata.mkdir()
        state_parent = local_appdata / "Sceneria/Resonance/PlannerSessions"
        environment = dict(os.environ, LOCALAPPDATA=str(local_appdata),
                           PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
        with (evidence / "launcher.stdout.txt").open("xb") as stdout, (evidence / "launcher.stderr.txt").open("xb") as stderr:
            process = start_owned_process([str(cmd), "/d", "/c", ".\\StartPlanner.cmd"], cwd=companion,
                                          env=environment, stdin_pipe=True, stdout=stdout, stderr=stderr)
            try:
                state, ready = wait_ready(process, state_parent, api, manifest_sha256)
                report["loaded_native_modules"] = native_server_modules(ready["pid"], companion, api, product)
                report["provider_requests"] = provider_requests(evidence, api, ready["pid"])
                require(api.readiness(18089) is not None and process.poll() is None,
                        "The actual native model lost readiness after its installed requests.")
                report["loaded_native_modules_after_inference"] = native_server_modules(ready["pid"], companion, api, product)
                process.stdin.write(b"\r\n")
                process.stdin.flush()
                process.stdin.close()
                require(process.wait(timeout=20) == 0, "Normal Enter did not close the actual CMD launcher.")
            finally:
                stop_owned_process(process)
        require(read(state / "stopped.json")
                == {"status": "STOPPED", "pid": ready["pid"], "family_quiescent": True}
                and not api.listener_owners(18089) and getattr(process, "_carr_family_quiescent", False),
                "Normal launcher stop lacks actual native family quiescence.")
        require(api.verify(companion, expected_sha256=manifest_sha256) == before,
                "Actual model execution changed the complete companion.")
        report.update(status="PASS", native_windows="PASS", installed_provider="PASS", actual_inferences=2,
                      actual_cmd_launcher="PASS", normal_enter_stop="PASS", owned_startup_cancel="PASS",
                      occupied_port_refusal="PASS", complete_companion_unchanged=True,
                      native_boundaries_sha256=sha(evidence / "native-boundaries.json"))
    except BaseException as error:
        report.update(error_type=type(error).__name__, error=str(error))
        raise
    finally:
        already_failing = sys.exc_info()[0] is not None
        try:
            if process is not None:
                stop_owned_process(process)
        except BaseException as cleanup_error:
            report.update(status="FAIL", cleanup_error_type=type(cleanup_error).__name__,
                          cleanup_error=str(cleanup_error))
            if not already_failing:
                raise
        finally:
            write(evidence / "qualification.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("companion", "evidence", "product"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--target-boundaries", action="store_true")
    args = parser.parse_args(argv)
    # The hosted control wheel and the pinned standalone native companion have
    # distinct, explicit interpreters. Never relax the companion's f317 version.
    expected_version = (3, 11, 18) if args.target_boundaries else (3, 11, 9)
    if (os.name != "nt" or sys.version_info[:3] != expected_version
            or ctypes.sizeof(ctypes.c_void_p) != 8 or not sys.flags.utf8_mode):
        parser.error("Use actual Windows x64 CPython" + ".".join(map(str, expected_version)) +
                     " with explicit UTF-8 for this qualification role.")
    companion, product, evidence = args.companion.resolve(), args.product.resolve(), args.evidence.resolve()
    result = (target_boundaries(companion, evidence, product, args.manifest_sha256)
              if args.target_boundaries else qualify(companion, evidence, product, args.manifest_sha256))
    if result is not None:
        print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
