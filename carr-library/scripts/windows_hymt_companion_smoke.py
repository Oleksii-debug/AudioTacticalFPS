"""Actual Windows Hy-MT3 package, installed host and owned runtime boundaries.

This candidate-only probe verifies the complete new package, installed host and
owned startup/stop boundaries. It sends no completion request and grants no
model admission or semantic acceptance.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import importlib
import json
import os
from pathlib import Path
import runpy
import socket
import stat
import subprocess
import sys
import time
import types

PRODUCT_SHA = "ff015675ea3d52b1f4291b9b1f4d8ca53ca5065d"
PRODUCT_TREE = "87864b401d2f86e93f8886eea75571171fa9ce58"
PORT = 18090
F317 = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
CONTROLLER_BLOB = "a93f832aa80234527f1ada1249ddee80923ac822"
PINS = {
    "scripts/public_windows_asr_probe.py": "cf5f7ca0ce69c07a795062bb1fbb1166a12dc280",
    "scripts/ci_check.py": "ccfe191b1999cc68719663a633896b28587807b5",
    "src/carr_library/local_companion_host.py": "280e55c2cf04502f90bf8cc1bbd71a9a5685453f",
    "src/carr_library/local_hymt_runtime.py": "85bbf2dc925c706e92c74db60a655e2770810e47",
    "scripts/hymt_companion.py": "a93f832aa80234527f1ada1249ddee80923ac822",
    "scripts/windows_companion_process.py": "b5ebe9e69ac0374a6708114f57648bf0804c38e0",
    "packaging/build_hymt_companion.py": "00324589c0e186fd88c751eb8f23773fe3c8b124",
    "packaging/hymt-owner-inputs.json": "bf75cf7c19d4c8c8c078e0cff6d859c63efd7375",
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "packaging/native-runtime/source-lock.json": "f6452ed7bd1c13da81b04835edf546038e4ee1b6",
    "packaging/build_windows_bundle.py": "8dd8fb549faf6bb207dbdd95cc70b4a51b443376",
    "packaging/install_windows.py": "3d9093f3a6a6c66361080814c5c3e5052cf940bc"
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
    path = companion / "hymt_companion.py"
    raw = bounded_bytes(path, 512 * 1024)
    require(blob(raw) == CONTROLLER_BLOB, "The reviewed Hy-MT3 owner source changed.")
    module = types.ModuleType("qualified_hymt_owner")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    if bootstrap:
        module.bootstrap(companion)
    return module



def checked_directory(path):
    path = Path(path).absolute()
    require(not str(path).startswith(("\\\\", "//")) and ".." not in path.parts,
            "Use an ordinary local qualification directory.")
    for parent in (path, *path.parents):
        item = parent.lstat()
        require(stat.S_ISDIR(item.st_mode) and not stat.S_ISLNK(item.st_mode)
                and not getattr(item, "st_file_attributes", 0) & 0x400,
                "Qualification directories cannot contain links or reparse points.")
    return path.resolve(strict=True)


def checked_evidence(path, protected):
    path = Path(path).absolute()
    parent = checked_directory(path.parent)
    require(not os.path.lexists(path), "Use a new external evidence directory.")
    path = parent / path.name
    for root in protected:
        require(not path.is_relative_to(root) and not root.is_relative_to(path),
                "Qualification output must be separate from every protected tree.")
    return path


def finish_report(path, report, primary):
    try:
        write(path, report)
    except BaseException as observation:
        if primary is None:
            raise
        primary.add_note("Native report retention also failed: " +
                         type(observation).__name__ + ": " + str(observation)[:512])


def source_identity(product):
    repo = product.parent
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args],
                                       text=True, encoding="utf-8").strip()
    require(git("rev-parse", "HEAD") == PRODUCT_SHA and
            git("rev-parse", "HEAD^{tree}") == PRODUCT_TREE,
            "Use the fixed current package source and tree.")
    require(not git("diff", "--name-only") and not git("diff", "--cached", "--name-only"),
            "Tracked qualification product source changed.")
    for name in PINS:
        source(product, name)
    return {"source_commit": PRODUCT_SHA, "source_tree": PRODUCT_TREE,
            "source_blobs": dict(PINS)}


def installed_identity(product):
    require(os.name == "nt" and sys.flags.isolated and sys.flags.utf8_mode
            and sys.dont_write_bytecode and sys.version_info[:3] == (3, 11, 18)
            and ctypes.sizeof(ctypes.c_void_p) == 8,
            "Use the actual isolated UTF-8 full-f317 installed host.")
    from carr_library.installed_setup import _running_installation
    from carr_library import local_hymt_runtime
    root, environment = _running_installation()
    require(Path(sys.executable).resolve() == (environment / "Scripts/python.exe").resolve(),
            "Use the admitted installed application interpreter.")
    require(type(local_hymt_runtime.QUALIFIED_MANIFESTS) is frozenset
            and not local_hymt_runtime.QUALIFIED_MANIFESTS,
            "Native candidate qualification cannot extend model admission.")
    roots = {name: Path(importlib.import_module(name).__file__).resolve().parent
             for name in ("carr_library", "bootstrap")}
    checker = runpy.run_path(str(source(product, "scripts/ci_check.py")))
    namespace = {}
    exec(checker["INSTALLED_IDENTITY"], namespace)
    count = namespace["verify_packaged_python"](product, roots)
    return {"files": count, "roots": {name: str(path) for name, path in roots.items()},
            "source_commit": PRODUCT_SHA, "source_tree": PRODUCT_TREE,
            "installation_root": str(root), "environment": str(environment),
            "isolated": True, "python_archive_sha256": F317,
            "qualification_authority": "EMPTY"}


def candidate_record(companion, api, expected):
    before = api.verify(companion, expected_sha256=expected)
    preparation = read(companion / "provenance/preparation.json")
    lock = api.input_lock(companion)
    require(preparation["schema"] == "resonance-hymt3-preparation/1"
            and preparation["status"] == "PREPARED"
            and preparation["controller_git_blob"] == CONTROLLER_BLOB
            and preparation["launch_profile"] == api.LAUNCH_PROFILE
            and preparation["python_archive_sha256"] == F317
            and preparation["runtime"]["archive_sha256"] == lock["runtime"]["sha256"]
            and preparation["runtime"]["files"] == 36
            and preparation["runtime_source_commit"] == lock["runtime"]["source_commit"]
            and preparation["model_repository"] == lock["model"]["repository"]
            and preparation["model_revision"] == lock["model"]["revision"]
            and preparation["model_license"]["sha256"] == api.MODEL_LICENSE_SHA256
            and preparation["model_license"]["bytes"] == lock["model"]["license_bytes"]
            and preparation["native_binary_modification"] == "NONE"
            and preparation["windows_execution"] == "NOT_RUN"
            and preparation["semantic_acceptance"] == "NOT_RUN"
            and preparation["distribution"] == "NOT_CLEARED",
            "The actual new package must retain its original independent input authority.")
    require(api._blob(bounded_bytes(companion / "hymt_companion.py", 512 * 1024))
            == CONTROLLER_BLOB, "The built controller is not the reviewed source.")
    return before


@contextmanager
def held_remaining_payload(companion, api, manifest_sha256):
    from carr_library.audio.jobs import verified_reader
    from carr_library.audio.model_manifest import _relative
    # admitted_companion_host already holds every runtime and bootstrap file.
    # Hold the model, server, notices and provenance too while the native child
    # reads them. This does not replace or extend the independent manifest.
    with ExitStack() as held:
        manifest_stream = held.enter_context(verified_reader(companion / api.MANIFEST))
        raw = manifest_stream.read(api.MAX_MANIFEST + 1)
        require(len(raw) <= api.MAX_MANIFEST and
                hashlib.sha256(raw).hexdigest() == manifest_sha256,
                "The same held candidate manifest changed.")
        manifest = json.loads(raw.decode("utf-8"))
        count = total = 0
        for name, expected in sorted(manifest["files"].items()):
            _relative(name)
            if name.startswith("runtime/") or name in ("hymt_companion.py", "windows_companion_process.py"):
                continue
            stream = held.enter_context(verified_reader(companion / name))
            digest = hashlib.sha256()
            size = 0
            for block in iter(lambda: stream.read(65536), b""):
                size += len(block)
                require(total + size <= api.MAX_TOTAL, "The held candidate exceeds its original bound.")
                digest.update(block)
            require(digest.hexdigest() == expected, "A held candidate payload changed: " + name)
            count += 1
            total += size
        yield {"files": count, "bytes": total, "scope": "COMPLETE_NON_RUNTIME_PAYLOAD"}


def confirmed_stop(process, stop):
    result = stop(process)
    require(result is True and getattr(process, "_carr_family_quiescent", False) is True
            and process.poll() is not None, "The owned process family has not settled.")
    return result


@contextmanager
def owned_launcher(command, *, cwd, env, stdout, stderr):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    process = start_owned_process(command, cwd=cwd, env=env, stdin_pipe=True,
                                  stdout=stdout, stderr=stderr)
    primary = None
    try:
        yield process
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            if not getattr(process, "_carr_family_quiescent", False):
                confirmed_stop(process, stop_owned_process)
        except BaseException as cleanup:
            if primary is None:
                raise
            primary.add_note("Owned native launcher cleanup also failed: " +
                             type(cleanup).__name__ + ": " + str(cleanup)[:512])


def observe_special_tokens(api):
    status, value = api._post_json(PORT, "/tokenize", {
        "content": "<|startoftext|><|extra_0|><|eos|><|extra_5|>",
        "add_special": False, "parse_special": True, "with_pieces": False,
    }, timeout=.5)
    require(status == 200 and type(value) is dict and set(value) == {"tokens"}
            and type(value["tokens"]) is list
            and all(type(item) is int for item in value["tokens"])
            and value["tokens"] == [127958, 127962, 127960, 127967],
            "The actual native token identity differs from the fixed original model.")
    return {"http_status": status, "response": value}


EXTERNAL_SOCKET_CODE = """import json, socket
value = socket.socket()
value.settimeout(3)
try:
    value.connect(("1.1.1.1", 443))
except OSError as error:
    result = {"external_socket": "DENIED", "errno": error.errno, "winerror": getattr(error, "winerror", None)}
    print(json.dumps(result, ensure_ascii=True))
    if result["winerror"] != 10013:
        raise SystemExit("The socket did not fail with the required Windows access-denied result.")
else:
    raise SystemExit("An external socket succeeded despite the required firewall.")
finally:
    value.close()
"""


def checked_socket_observation(value):
    require(type(value) is dict and set(value) == {"external_socket", "errno", "winerror"}
            and value["external_socket"] == "DENIED"
            and type(value["winerror"]) is int and value["winerror"] == 10013
            and type(value["errno"]) is int,
            "Only the actual Windows access-denied socket observation is accepted.")
    return value


def native_external_sockets(host, evidence):
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    # The installed process is already the admitted running host. The only new
    # interpreter starts after admitted_companion_host holds its original bytes.
    namespace = {}
    exec(compile(EXTERNAL_SOCKET_CODE, "<fixed-native-external-socket>", "exec"), namespace)
    installed = checked_socket_observation(namespace["result"])
    write(evidence / "external-installed.json", installed)
    result = run_process([str(host["python"]), "-I", "-S", "-B", "-X", "utf8",
                          "-c", EXTERNAL_SOCKET_CODE],
        budget=AudioBudget(timeout=10, max_log_bytes=65536),
        cwd=evidence, owned_tree=True, allow_failure=True)
    write(evidence / "external-companion-process.json", {
        "exit_code": result.returncode,
        "stdout": result.stdout.decode("utf-8", "backslashreplace"),
        "stderr": result.stderr.decode("utf-8", "backslashreplace")})
    require(result.returncode == 0, "The actual held companion socket proof failed.")
    companion = checked_socket_observation(json.loads(result.stdout.decode("utf-8")))
    return [
        {"role": "installed", "program": str(Path(sys.executable).resolve()),
         "observation": installed},
        {"role": "companion", "program": str(host["python"].resolve()),
         "observation": companion},
    ]


def target_boundaries(companion, evidence, product, manifest_sha256):
    api = api_for(companion, bootstrap=True)
    api._host(companion)
    before = candidate_record(companion, api, manifest_sha256)
    report = {"schema": "resonance-hymt-native-boundaries/1", "status": "FAIL",
              "source_commit": PRODUCT_SHA, "source_tree": PRODUCT_TREE,
              "python": str(Path(sys.executable).resolve()),
              "completion_requests": 0, "product_admission": False}
    cancelled = None
    primary = None
    try:
        native = runpy.run_path(str(source(product, "scripts/public_windows_asr_probe.py")))
        native["require_bundled_native_modules"](report, companion / "runtime",
                                                 phase="Hy-MT3 bundled controller host")
        api.refuse_occupied_port(PORT)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
            occupied.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            occupied.bind(("127.0.0.1", PORT))
            occupied.listen(1)
            expected = {("127.0.0.1", os.getpid())}
            require(api.listener_owners(PORT) == expected,
                    "The actual fixed-port foreign socket lacks native PID ownership.")
            state = evidence / "occupied-refused"
            refused = api.CompanionSession(companion, state, expected_sha256=manifest_sha256)
            try:
                refused.start()
            except OSError:
                pass
            else:
                raise RuntimeError("The actual foreign listener was not refused.")
            require(refused.child is None and not state.exists()
                    and api.listener_owners(PORT) == expected and occupied.fileno() >= 0,
                    "Refusal changed the unrelated native listener.")
        require(not api.listener_owners(PORT), "The owned foreign-listener fixture did not close.")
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
            raise RuntimeError("The actual native startup did not acknowledge cancellation.")
        require(len(seen) == 1 and cancelled.child is None
                and not any(thread.is_alive() for thread in cancelled.readers)
                and ("127.0.0.1", seen[0][0]) not in api.listener_owners(PORT)
                and time.monotonic() - seen[0][1] < 15,
                "Cancelled startup did not settle its actual native family and streams.")
        require(read(evidence / "cancelled-start/stopped.json")
                == {"status": "STOPPED", "pid": seen[0][0], "family_quiescent": True},
                "Cancelled startup lacks its exact real stop receipt.")
        require(api.verify(companion, expected_sha256=manifest_sha256) == before,
                "The boundary probes changed the complete candidate.")
        report.update(status="PASS", occupied_port="REFUSED_WITH_FOREIGN_LISTENER_UNCHANGED",
                      cancelled_child_pid=seen[0][0], owned_startup_cancel="PASS",
                      complete_companion_unchanged=True, manifest_sha256=manifest_sha256)
    except BaseException as error:
        primary = error
        report.update(error_type=type(error).__name__, error=str(error)[:2048])
        raise
    finally:
        try:
            if cancelled is not None and cancelled.child is not None:
                cancelled.stop()
        except BaseException as error:
            report.update(status="FAIL", cleanup_error=str(error)[:1024])
            if primary is None:
                primary = error
                raise
            primary.add_note("Native boundary cleanup also failed: " + str(error)[:512])
        finally:
            finish_report(evidence / "native-boundaries.json", report, primary)

def wait_ready(process, state_parent, api, manifest_sha256):
    # The controller retains its original 90-second post-spawn deadline.
    # The wrapper also admits its preceding complete multi-GiB checksum pass.
    deadline = time.monotonic() + api.STARTUP_SECONDS + 120
    while time.monotonic() < deadline:
        require(process.poll() is None, "StartTranslation.cmd exited before readiness.")
        sessions = list(state_parent.iterdir()) if state_parent.exists() else []
        require(len(sessions) <= 1, "The native launcher created more than one translator session.")
        if sessions:
            path = sessions[0] / "ready.json"
            if path.exists():
                try:
                    row = read(path)
                except json.JSONDecodeError:
                    time.sleep(.05)
                    continue
                require(row.get("status") == "READY" and row.get("manifest_sha256") == manifest_sha256
                        and row.get("origin") == "http://127.0.0.1:18090"
                        and row.get("model_id") == api.MODEL_ID
                        and type(row.get("pid")) is int and row["pid"] > 0,
                        "The native launcher did not publish the exact admitted readiness identity.")
                require(api.listener_owners(18090) == {("127.0.0.1", row["pid"])},
                        "The ready socket is not owned by the actual launched native server.")
                return sessions[0], row
        time.sleep(.05)
    raise TimeoutError("The actual StartTranslation.cmd did not reach its bounded readiness.")


def native_server_modules(pid, companion, api, product):
    """Observe only the already proven child PID; never discover or adopt one."""
    require(api.listener_owners(18090) == {("127.0.0.1", pid)}, "Native ownership changed before module inspection.")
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
    require(api.listener_owners(18090) == {("127.0.0.1", pid)}, "Native ownership changed during module inspection.")
    return sorted(rows, key=lambda row: row["path"].casefold())



def qualify(companion, evidence, product, manifest_sha256):
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    from carr_library.audio.jobs import verified_reader
    from carr_library.local_companion_host import admitted_companion_host
    from carr_library import local_hymt_runtime

    evidence.mkdir()
    report = {"schema": "resonance-hymt-package-native/1", "status": "FAIL",
              "source_commit": PRODUCT_SHA, "source_tree": PRODUCT_TREE,
              "tooling_commit": os.environ.get("GITHUB_SHA"),
              "scope": "CANDIDATE_PACKAGE_AND_OWNED_RUNTIME_ONLY",
              "native_windows": "NOT_RUN", "translation_execution": "NOT_RUN",
              "linguistic_quality": "NOT_REVIEWED", "native_gui": "NOT_RUN",
              "completion_requests": 0, "product_admission": False,
              "api_loaded_weight_attestation": "NOT_ATTESTED"}
    primary = process = None
    api = api_for(companion)
    try:
        report["source"] = source_identity(product)
        report["installed_application"] = installed_identity(product)
        expected_probe = os.environ.get("HYMT_PROBE_BLOB", "")
        require(len(expected_probe) == 40 and all(c in "0123456789abcdef" for c in expected_probe),
                "The qualifier needs its independently pinned source identity.")
        with verified_reader(Path(__file__).resolve()) as probe_stream:
            probe_raw = probe_stream.read(1024**2)
            require(blob(probe_raw) == expected_probe, "The held native qualifier source changed.")
            before = candidate_record(companion, api, manifest_sha256)
            report["companion_manifest_sha256"] = manifest_sha256
            report["companion_inventory"] = before
            with local_hymt_runtime._tools() as tools, admitted_companion_host(
                    "translation-hymt", companion, expected_manifest_sha256=manifest_sha256) as host, \
                    held_remaining_payload(companion, api, manifest_sha256) as payload:
                require(tools["raw"]["scripts/hymt_companion.py"]
                        == bounded_bytes(companion / "hymt_companion.py", 512 * 1024),
                        "The installed and built controller sources differ.")
                report["installed_setup_files"] = len(tools["raw"])
                report["admitted_host"] = {name: str(value) if isinstance(value, Path) else value
                                          for name, value in host.items()}
                report["held_candidate_payload"] = payload
                require(host["python_archive_sha256"] == F317 and host["bootstrap_files"] == 2
                        and host["controller"] == companion / "hymt_companion.py"
                        and host["installation_root"] == tools["installation_root"],
                        "The native run is not under the original installed full-f317 host.")
                report["native_external_sockets"] = native_external_sockets(host, evidence)
                command = [str(host["python"]), "-I", "-B", "-X", "utf8",
                           str(Path(__file__).resolve()), "--target-boundaries",
                           "--companion", str(companion), "--evidence", str(evidence),
                           "--product", str(product), "--manifest-sha256", manifest_sha256]
                result = run_process(command, budget=AudioBudget(timeout=600, max_log_bytes=1024**2),
                                     cwd=evidence, owned_tree=True, allow_failure=True)
                write(evidence / "native-boundaries-process.json", {
                    "exit_code": result.returncode,
                    "stdout": result.stdout.decode("utf-8", "backslashreplace"),
                    "stderr": result.stderr.decode("utf-8", "backslashreplace")})
                boundaries = read(evidence / "native-boundaries.json")
                require(result.returncode == 0 and boundaries["status"] == "PASS"
                        and boundaries["completion_requests"] == 0
                        and boundaries["product_admission"] is False,
                        "The actual bundled boundary qualification failed.")
                local_appdata = evidence / "native translator state Ω"
                local_appdata.mkdir()
                state_parent = local_appdata / "Sceneria/Resonance/TranslationSessions"
                environment = dict(os.environ, LOCALAPPDATA=str(local_appdata),
                                   PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
                cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
                with (evidence / "launcher.stdout.txt").open("xb") as stdout, \
                        (evidence / "launcher.stderr.txt").open("xb") as stderr, \
                        owned_launcher([str(cmd), "/d", "/c", ".\\StartTranslation.cmd"],
                            cwd=companion, env=environment, stdout=stdout, stderr=stderr) as process:
                    state, ready = wait_ready(process, state_parent, api, manifest_sha256)
                    report["ready"] = ready
                    report["loaded_native_modules"] = native_server_modules(
                        ready["pid"], companion, api, product)
                    model = api.readiness(PORT)
                    require(model is not None and process.poll() is None,
                            "The actual native model lost its exact readiness contract.")
                    report["actual_special_tokens"] = observe_special_tokens(api)
                    report["loaded_model_catalog"] = model
                    process.stdin.write(b"\r\n")
                    process.stdin.flush()
                    process.stdin.close()
                    require(process.wait(timeout=20) == 0,
                            "Normal Enter did not close the actual native CMD launcher.")
                require(read(state / "stopped.json") == {
                            "status": "STOPPED", "pid": ready["pid"], "family_quiescent": True}
                        and not api.listener_owners(PORT),
                        "Normal launcher stop lacks actual native family and port quiescence.")
                require(api.verify(companion, expected_sha256=manifest_sha256) == before,
                        "Actual native startup changed the complete candidate.")
            report["held_contexts_exited"] = True
            require(installed_identity(product) == report["installed_application"],
                    "The actual installed application changed during qualification.")
            require(source_identity(product) == report["source"],
                    "The pinned source changed during qualification.")
        report.update(status="PASS", native_windows="PASS", actual_cmd_launcher="PASS",
                      normal_enter_stop="PASS", owned_startup_cancel="PASS",
                      occupied_port_refusal="PASS", installed_full_f317_host="PASS",
                      complete_companion_unchanged=True, owned_cleanup="PASS",
                      native_boundaries_sha256=sha(evidence / "native-boundaries.json"))
    except BaseException as error:
        primary = error
        report.update(error_type=type(error).__name__, error=str(error)[:2048])
        raise
    finally:
        finish_report(evidence / "qualification.json", report, primary)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("companion", "evidence", "product"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--target-boundaries", action="store_true")
    args = parser.parse_args(argv)
    require(os.name == "nt" and sys.version_info[:3] == (3, 11, 18)
            and ctypes.sizeof(ctypes.c_void_p) == 8 and sys.flags.utf8_mode
            and sys.flags.isolated and sys.dont_write_bytecode,
            "Use the exact actual isolated Windows x64 full-f317 role.")
    companion, product = checked_directory(args.companion), checked_directory(args.product)
    require(len(args.manifest_sha256) == 64 and
            all(c in "0123456789abcdef" for c in args.manifest_sha256),
            "An exact candidate manifest digest is required.")
    evidence = (checked_directory(args.evidence) if args.target_boundaries
                else checked_evidence(args.evidence, (companion, product)))
    require(all(not evidence.is_relative_to(root) and not root.is_relative_to(evidence)
                for root in (companion, product)),
            "Evidence must remain separate from the original package and product.")
    result = (target_boundaries(companion, evidence, product, args.manifest_sha256)
              if args.target_boundaries else qualify(companion, evidence, product, args.manifest_sha256))
    if result is not None:
        print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
