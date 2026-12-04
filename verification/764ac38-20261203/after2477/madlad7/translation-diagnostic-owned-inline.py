"""Shared finite Windows Job child skeleton for translation diagnostics.

Inline in the reviewed caller. No model, backend, template or corpus selection.
Only the exact four existing application lifetime modules are source-loaded.
"""
import ctypes
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import types

OWNED_PINS = {
    "capture_types": "a94b63e644f800b80b0cb507d52377c8416052bb",
    "cleanup": "f73a023a1078cce32138bfe0d8ba88076f40da4c",
    "windows_job": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "capture_process": "f55ee680c0d1e0924f030c60e1532dcd14670da6",
}

def load_owned(root):
    if sys.platform != "win32" or not (sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError("Finite owned diagnostic requires isolated Windows")
    directory = Path(root).resolve(strict=True) / "carr-library/src/carr_library/audio"
    prefix = "_translation_diagnostic_owned"
    if any(name == prefix or name.startswith(prefix + ".") for name in sys.modules):
        raise RuntimeError("Private ownership namespace was already loaded")
    package = types.ModuleType(prefix)
    package.__path__ = [str(directory)]
    package.__package__ = prefix
    sys.modules[prefix] = package
    modules = {}
    for name, expected in OWNED_PINS.items():
        path = directory / (name + ".py")
        raw = path.read_bytes()
        actual = sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        if actual != expected:
            raise RuntimeError("Existing ownership source changed")
        module = types.ModuleType(prefix + "." + name)
        module.__package__ = prefix
        module.__file__ = str(path)
        sys.modules[module.__name__] = module
        exec(compile(raw, str(path), "exec"), module.__dict__)
        modules[name] = module
    return modules["capture_process"], modules["windows_job"]

def child_environment(temporary):
    temporary = Path(temporary).resolve(strict=True)
    if not temporary.is_dir():
        raise ValueError("Existing owned temporary directory required")
    system_root = Path(os.environ["SystemRoot"]).resolve(strict=True)
    base = Path(sys.base_prefix).resolve(strict=True)
    environment = {
        "SystemRoot": str(system_root), "WINDIR": str(system_root),
        "COMSPEC": str(system_root / "System32/cmd.exe"),
        "PATH": os.pathsep.join(map(str, (base, base / "DLLs", system_root / "System32", system_root))),
        "TEMP": str(temporary), "TMP": str(temporary),
        "OMP_NUM_THREADS": "2", "MKL_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2",
    }
    if "SystemDrive" in os.environ:
        environment["SystemDrive"] = os.environ["SystemDrive"]
    return environment

def _whole_file(path):
    result = sha256()
    total = 0
    with Path(path).open("rb") as stream:
        while block := stream.read(1024 * 1024):
            total += len(block)
            result.update(block)
    return {"bytes": total, "sha256": result.hexdigest()}

def run_owned(capture, jobs, argv, *, cwd, environment, stdout_path, stderr_path,
              receipt_path, timeout):
    if type(timeout) is not int or not 1 <= timeout <= 7200:
        raise ValueError("Explicit bounded child timeout required")
    if (not isinstance(argv, (list, tuple)) or not argv
            or Path(argv[0]).resolve(strict=True) != Path(sys.executable).resolve(strict=True)):
        raise ValueError("Use the exact recorded standalone host interpreter")
    stdout_path, stderr_path, receipt_path = map(Path, (stdout_path, stderr_path, receipt_path))
    started = time.monotonic()
    process = None
    primary = cleanup = None
    record = {
        "schema": "resonance-owned-translation-diagnostic-child/1",
        "argv": list(argv), "timeout_seconds": timeout,
        "source_host": sys.version, "parent_pid": os.getpid(),
        "stdin": "DEVNULL_NO_LEASE_READER", "private_creation_time_job": False,
        "job_settlement": "NOT_COMPLETED", "quality": "NOT_REVIEWED",
        "ownership_sources": dict(OWNED_PINS),
    }
    with stdout_path.open("xb") as out, stderr_path.open("xb") as err:
        try:
            process = capture.start_owned_process(argv, cwd=cwd, env=environment,
                stdin_pipe=False, stdout=out, stderr=err)
            record["pid"] = process.pid
            belongs = jobs.BOOL()
            if not process._api.IsProcessInJob(process._process.hProcess, process._job,
                                               ctypes.byref(belongs)) or not belongs.value:
                raise RuntimeError("Exact child handle is not in the private Job")
            record["private_creation_time_job"] = True
            record["initial_job_process_ids"] = list(process._process_ids())
            deadline = started + timeout
            while process.poll() is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Finite diagnostic child exceeded its original deadline")
                if os.fstat(out.fileno()).st_size + os.fstat(err.fileno()).st_size > 8 * 1024**2:
                    raise RuntimeError("Finite diagnostic child log allowance exceeded")
                try:
                    process.wait(timeout=min(.25, remaining))
                except subprocess.TimeoutExpired:
                    pass
            record["returncode"] = process.returncode
            if time.monotonic() > deadline:
                raise TimeoutError("Finite diagnostic child finished after its original deadline")
            if os.fstat(out.fileno()).st_size + os.fstat(err.fileno()).st_size > 8 * 1024**2:
                raise RuntimeError("Finite diagnostic child log allowance exceeded")
            if process.returncode != 0:
                raise RuntimeError("Finite diagnostic child returned failure")
        except BaseException as error:
            primary = error
        finally:
            if process is not None:
                try:
                    if capture.stop_owned_process(process) is not True:
                        raise RuntimeError("Exact owned child did not settle")
                    if (not getattr(process, "_carr_family_quiescent", False)
                            or process._job is not None or process._process.hProcess
                            or process._process.hThread or process._members
                            or process._verified_members):
                        raise RuntimeError("Native process ownership remains unsettled")
                    record["job_settlement"] = "PASS_ALL_OWNED_HANDLES_AND_JOB_CLOSED"
                    record["settled_returncode"] = process.returncode
                except BaseException as error:
                    cleanup = error
            out.flush()
            err.flush()
    record.update(
        status="PASS" if primary is None and cleanup is None else "FAIL",
        error_type=type(primary).__name__ if primary is not None else None,
        cleanup_error_type=type(cleanup).__name__ if cleanup is not None else None,
        elapsed_seconds=time.monotonic() - started,
        stdout=_whole_file(stdout_path), stderr=_whole_file(stderr_path))
    with receipt_path.open("x", encoding="ascii", newline="\n") as stream:
        json.dump(record, stream, ensure_ascii=True, sort_keys=True, indent=2)
        stream.write("\n")
    if primary is not None:
        raise primary
    if cleanup is not None:
        raise cleanup
    return record
