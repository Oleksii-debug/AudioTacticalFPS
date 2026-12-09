import ctypes, json, os, subprocess, sys, traceback
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
from carr_library.audio.capture_process import start_owned_process, stop_owned_process
from carr_library.audio.windows_job import BOOL, JobProcess

activation, bundle, probe, portable, output, language = sys.argv[1:]
assert sys.platform == "win32" and language in ("en", "uk")
environment = (Path(bundle) / ".venv").resolve(strict=True)
assert Path(sys.prefix).resolve(strict=True) == environment
assert Path(sys.executable).resolve(strict=True) == (environment / "Scripts/python.exe").resolve(strict=True)
assert sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.utf8_mode
folder = Path(output).resolve()
receipt_path = folder.parent / (language + "-ownership.json")
log_path = folder.parent / (language + "-child.log")
assert folder.name == language and not folder.exists() and not receipt_path.exists()
receipt = {"schema": 1, "status": "RUNNING", "source_sha": os.environ["GITHUB_SHA"],
           "language": language, "pid": None, "returncode": None, "process_type": None,
           "timeout_seconds": 300, "family_settled": False,
           "verified_family_pids": [], "membership_method": "retained_handle_IsProcessInJob",
           "log_limit_bytes": 8 * 1024 * 1024, "log_bytes": None, "log_sha256": None,
           "errors": []}
def save_receipt():
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
failures = []
def remember(error):
    receipt["errors"].append("".join(traceback.format_exception(error)))
    if failures:
        failures[0].add_note("Additional ownership or evidence failure: " + repr(error))
    else:
        failures.append(error)
save_receipt()
child = None
stream = None
try:
    stream = log_path.open("xb")
    command = [sys.executable, "-I", "-B", "-X", "utf8", "-c", activation,
               bundle, probe, "--nvda-root", portable, "--output", output,
               "--ui-language", language, "--speech-output", "text"]
    child = start_owned_process(command, stdout=stream, stderr=stream)
    assert isinstance(child, JobProcess)
    receipt["pid"], receipt["process_type"] = child.pid, "JobProcess"
    save_receipt()
    deadline = monotonic() + receipt["timeout_seconds"]
    verified = set()
    while True:
        if monotonic() >= deadline:
            raise subprocess.TimeoutExpired(command, receipt["timeout_seconds"])
        if log_path.stat().st_size > receipt["log_limit_bytes"]:
            raise RuntimeError("Owned research stdout/stderr exceeded its 8 MiB limit.")
        child._capture_members(min(deadline, monotonic() + 5))
        changed = False
        for pid, handle in tuple(child._members.items()):
            if pid in verified:
                continue
            belongs = BOOL()
            if not child._api.IsProcessInJob(handle, child._job, ctypes.byref(belongs)):
                raise ctypes.WinError(ctypes.get_last_error())
            if belongs.value:
                verified.add(pid)
                changed = True
        if changed:
            receipt["verified_family_pids"] = sorted(verified)
            save_receipt()
        code = child.poll()
        if log_path.stat().st_size > receipt["log_limit_bytes"]:
            raise RuntimeError("Owned research stdout/stderr exceeded its 8 MiB limit.")
        if code is not None:
            receipt["returncode"] = code
            break
        sleep(min(.05, max(0, deadline - monotonic())))
except BaseException as error:
    remember(error)
finally:
    if child is not None:
        try:
            if stop_owned_process(child) is not True:
                raise RuntimeError("Owned research process family did not confirm settlement.")
            receipt["family_settled"] = True
        except BaseException as error:
            remember(error)
    if stream is not None and receipt["family_settled"]:
        try:
            stream.close()
        except BaseException as error:
            remember(error)
if receipt["family_settled"]:
    try:
        digest, size, parts = sha256(), 0, []
        with log_path.open("rb") as saved:
            for block in iter(lambda: saved.read(65536), b""):
                size += len(block)
                digest.update(block)
                if size <= receipt["log_limit_bytes"]:
                    parts.append(block)
        receipt["log_bytes"], receipt["log_sha256"] = size, digest.hexdigest()
        if size != log_path.stat().st_size:
            raise RuntimeError("Settled research stdout/stderr changed during retention.")
        if size > receipt["log_limit_bytes"]:
            raise RuntimeError("Owned research stdout/stderr exceeded its 8 MiB limit.")
        for block in parts:
            sys.stdout.buffer.write(block)
        sys.stdout.buffer.flush()
    except BaseException as error:
        remember(error)
receipt["status"] = ("PASS" if receipt["family_settled"]
                     and receipt["returncode"] == 0 and not failures else "FAIL")
try:
    save_receipt()
except BaseException as error:
    remember(error)
if failures:
    raise failures[0]
if not receipt["family_settled"]:
    raise RuntimeError("Research process family remains unconfirmed; do not release its scopes.")
raise SystemExit(receipt["returncode"])
