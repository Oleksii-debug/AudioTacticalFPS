"""Own one bounded offline stock-converter child and retain its exact outcome.

This controller runs as the ordinary runner user inside the private namespace.
Its child gets a new POSIX session; termination always settles that session
before its log is closed. It neither downloads nor imports model/package code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import time

CHILD_BLOBS = {
    "convert_marian_pair_safely.py": "4874a8a9788e634cccbe24accd4dba5ed1912a83",
    "prepare_marian_inputs.py": "6efbaa5bf4c022c6440db6a0b19d6adf4df074c4",
    "preflight_marian_runtime.py": "5f9d450d14ba8bdb723a1628168d5cf44e9ce90e",
    "check_marian_long_sources.py": "2a7f078672bc7bbc48bb736616ac7fcbd6139374",
    "marian_pair_core.py": "3d10587b9feaa13724e6adb8b817332221fd36f2",
}
LOG_LIMIT = 32 * 1024**2


def require(value, message):
    if not value:
        raise RuntimeError(message)


def blob(path):
    require(path.is_file() and not path.is_symlink(), "Expected an ordinary qualification helper.")
    raw = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def group_alive(pid):
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return False
    return True


def settle(process):
    """The group was created solely by Popen(start_new_session=True)."""
    for number, seconds in ((signal.SIGTERM, 3), (signal.SIGKILL, 10)):
        try:
            os.killpg(process.pid, number)
        except ProcessLookupError:
            pass
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            process.poll()
            if not group_alive(process.pid):
                process.wait(timeout=1)
                return
            time.sleep(.05)
    raise RuntimeError("The owned conversion family did not become quiescent.")


def memory_available():
    rows = {}
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        key, value = line.split(":", 1)
        rows[key] = int(value.split()[0]) * 1024
    return {"physical_bytes": rows["MemTotal"], "available_bytes": rows["MemAvailable"]}


def write(path, value):
    with path.open("xb") as stream:
        stream.write((json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "convert", "long-sources"))
    for name in ("python", "metadata", "wheels", "receipt", "child-receipt", "log", "scratch"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--host-netns", required=True)
    for name in ("source", "output", "contract", "license-file", "application", "pair"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--direction", choices=("en-uk", "uk-en"))
    args = parser.parse_args()
    require(sys.platform == "linux" and os.getuid() != 0 and sys.flags.isolated
            and sys.dont_write_bytecode, "Use the ordinary isolated Linux runner inside its native namespace.")
    require(os.readlink("/proc/self/ns/net") != args.host_netns, "Controller is not in the private network namespace.")
    require(args.python.is_absolute() and args.python.is_file()
            and (args.python.parent.parent / "pyvenv.cfg").is_file(),
            "Use the lexical private venv interpreter path, not its resolved base target.")
    helper_root = Path(__file__).resolve(strict=True).parent
    require(all(blob(helper_root / name) == expected for name, expected in CHILD_BLOBS.items()),
            "Changed exact Marian child/auditor source.")
    for path in (args.receipt, args.child_receipt, args.log, args.scratch):
        require(path.is_absolute() and not os.path.lexists(path), "Owned output must be new and absolute.")
    if args.mode == "convert":
        require(args.source and args.output and args.contract and args.license_file and args.direction
                and args.output.is_absolute() and not os.path.lexists(args.output)
                and not args.application and not args.pair, "Exact conversion inputs and new output required.")
        child, limit, expected = "convert_marian_pair_safely.py", 1800, "PASS"
        arguments = ["--source", str(args.source), "--output", str(args.output),
                     "--direction", args.direction, "--contract", str(args.contract),
                     "--contract-sha256", "2b1761c99bad1a1a6e50820af23270432dcdf8cac17fe635f90d751da9aa8317",
                     "--license-file", str(args.license_file),
                     "--license-sha256", "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"]
    elif args.mode == "long-sources":
        require(args.application and args.pair and args.contract and not args.source
                and not args.output and not args.direction and not args.license_file,
                "Use the two already converted directions for tokenizer-only admission.")
        child, limit, expected = "check_marian_long_sources.py", 180, "PASS"
        arguments = ["--application", str(args.application), "--core", str(helper_root / "marian_pair_core.py"),
                     "--converted-pair", str(args.pair), "--contract", str(args.contract)]
    else:
        require(not any((args.source, args.output, args.contract, args.license_file,
                         args.application, args.pair, args.direction)),
                "ABI preflight must not access model weights or converted output.")
        child, limit, expected = "preflight_marian_runtime.py", 600, "PASS_ABI_AND_OFFLINE_SOURCE_PREFLIGHT"
        arguments = ["--metadata", str(args.metadata), "--wheels", str(args.wheels),
                     "--host-netns", args.host_netns]
    args.scratch.mkdir(parents=True)
    report = {"schema": "resonance-marian-conversion-owner/1", "status": "FAIL", "mode": args.mode,
              "direction": args.direction, "child_blob": CHILD_BLOBS[child],
              "input_auditor_blob": CHILD_BLOBS["prepare_marian_inputs.py"],
              "python_invoked": str(args.python), "python_physical_target": str(args.python.resolve(strict=True)),
              "memory_before": memory_available(), "disk_before": shutil.disk_usage(args.scratch)._asdict(),
              "host_netns": args.host_netns, "native_netns": os.readlink("/proc/self/ns/net"),
              "owned_uid": os.getuid(), "limit_seconds": limit,
              "cleanup_settled": False, "model_quality": "NOT_REVIEWED"}
    command = [str(args.python), "-I", "-B", "-X", "utf8", str(helper_root / child),
               *arguments, "--receipt", str(args.child_receipt)]
    environment = {key: value for key, value in os.environ.items() if key not in {
        "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "NO_LOCAL_GGUF",
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy",
        "GITHUB_TOKEN", "GH_TOKEN", "SSLKEYLOGFILE"}}
    environment.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        HF_HOME=str(args.scratch / "hf-cache"), DO_NOT_TRACK="1", PYTHONDONTWRITEBYTECODE="1",
        OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="2", NUMEXPR_NUM_THREADS="2",
        TOKENIZERS_PARALLELISM="false", TMPDIR=str(args.scratch))
    started, process, failure = time.monotonic(), None, None
    saved = {number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGINT)}
    def stopped(number, frame):
        raise SystemExit("Owned conversion interrupted.")
    try:
        if args.mode == "convert":
            require(report["memory_before"]["available_bytes"] >= 4 * 1024**3,
                    "Insufficient measured available RAM for the bounded stock Marian conversion.")
            require(report["disk_before"]["free"] >= 3 * 1024**3,
                    "Insufficient measured free disk for complete direction output and reserve.")
        for number in saved:
            signal.signal(number, stopped)
        with args.log.open("xb") as stream:
            try:
                process = subprocess.Popen(command, cwd=args.scratch, env=environment,
                    stdin=subprocess.DEVNULL, stdout=stream, stderr=stream, close_fds=True, start_new_session=True)
                report["owned_pid"] = process.pid
                while process.poll() is None:
                    require(time.monotonic() - started < limit, "Owned conversion deadline reached.")
                    require(os.fstat(stream.fileno()).st_size <= LOG_LIMIT, "Owned conversion log exceeded its limit.")
                    time.sleep(.1)
                report["child_returncode"] = process.wait(timeout=1)
                require(os.fstat(stream.fileno()).st_size <= LOG_LIMIT, "Owned conversion log exceeded its limit.")
            finally:
                for number in saved:
                    signal.signal(number, signal.SIG_IGN)
                if process is not None:
                    settle(process)
                report["cleanup_settled"] = True
        require(report["child_returncode"] == 0, "The stock-conversion child failed.")
        result = json.loads(args.child_receipt.read_text(encoding="utf-8"))
        require(result["status"] == expected, "The child did not complete its exact admission gates.")
        report["child_receipt_sha256"] = hashlib.sha256(args.child_receipt.read_bytes()).hexdigest()
        report["child_status"] = expected
        report["status"] = "PASS"
    except BaseException as error:
        failure = error
        report["error"] = type(error).__name__ + ": " + str(error)
    finally:
        for number, handler in saved.items():
            signal.signal(number, handler)
        report["elapsed_seconds"] = time.monotonic() - started
        report["memory_after"] = memory_available()
        report["disk_after"] = shutil.disk_usage(args.scratch)._asdict()
        if args.log.exists():
            report["log"] = {"bytes": args.log.stat().st_size,
                "sha256": hashlib.sha256(args.log.read_bytes()).hexdigest()}
        write(args.receipt, report)
    if failure is not None:
        raise failure


if __name__ == "__main__":
    main()
