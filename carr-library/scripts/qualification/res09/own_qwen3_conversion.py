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

CHILD_BLOB = "3b7b88cde2c9fa74a55dd360730591359bbcc9d2"
INPUT_BLOB = "11a5f5076f458813138895a463f3c5464fcd7ccc"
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


def failure_tail(path):
    """Transport only a bounded owned offline child tail as inert JSON text."""
    record = {"owned_child_log_tail": None, "maximum_tail_bytes": 65536}
    try:
        if path.exists():
            with path.open("rb") as stream:
                size = os.fstat(stream.fileno()).st_size
                stream.seek(max(0, size - 65536))
                raw = stream.read(65536)
            record.update(log_bytes=size, owned_child_log_tail=raw.decode("utf-8", errors="replace"))
    except OSError as error:
        record["tail_error_type"] = type(error).__name__
    return json.dumps(record, ensure_ascii=True, allow_nan=False).replace("#", "\\u0023").replace("::", "\\u003a\\u003a")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "convert"))
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--wheels", type=Path, required=True)
    parser.add_argument("--host-netns", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--child-receipt", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    require(sys.platform == "linux" and os.getuid() != 0 and sys.flags.isolated
            and sys.dont_write_bytecode, "Use the ordinary isolated Linux runner inside its native namespace.")
    require(os.readlink("/proc/self/ns/net") != args.host_netns, "Controller is not in the private network namespace.")
    require(args.python.is_absolute() and args.python.is_file()
            and (args.python.parent.parent / "pyvenv.cfg").is_file(),
            "Use the lexical private venv interpreter path, not its resolved base target.")
    child = Path(__file__).with_name("convert_qwen3_offline.py")
    inputs = Path(__file__).with_name("prepare_qwen3_conversion.py")
    require(blob(child) == CHILD_BLOB and blob(inputs) == INPUT_BLOB, "Changed qualification child/auditor source.")
    for path in (args.receipt, args.child_receipt, args.log, args.scratch):
        require(path.is_absolute() and not os.path.lexists(path), "Owned output must be new and absolute.")
    if args.mode == "convert":
        require(args.inputs and args.output and args.output.is_absolute() and not os.path.lexists(args.output),
                "Conversion output must be new.")
    else:
        require(not args.inputs and not args.output, "ABI preflight must not access model weights.")
    args.scratch.mkdir(parents=True)
    report = {"schema": "resonance-qwen3-conversion-owner/1", "status": "FAIL", "mode": args.mode,
              "child_blob": CHILD_BLOB, "input_auditor_blob": INPUT_BLOB,
              "python_invoked": str(args.python), "python_physical_target": str(args.python.resolve(strict=True)),
              "memory_before": memory_available(), "disk_before": shutil.disk_usage(args.scratch)._asdict(),
              "cleanup_settled": False, "model_quality": "NOT_REVIEWED"}
    command = [str(args.python), "-I", "-B", "-X", "utf8", str(child), args.mode,
               "--upstream", str(args.upstream), "--metadata", str(args.metadata),
               "--wheels", str(args.wheels), "--host-netns", args.host_netns,
               "--receipt", str(args.child_receipt)]
    if args.mode == "convert":
        command += ["--inputs", str(args.inputs), "--output", str(args.output)]
    environment = {key: value for key, value in os.environ.items() if key not in {
        "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "NO_LOCAL_GGUF",
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy",
        "GITHUB_TOKEN", "GH_TOKEN", "SSLKEYLOGFILE"}}
    environment.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        HF_HOME=str(args.scratch / "hf-cache"), DO_NOT_TRACK="1", PYTHONDONTWRITEBYTECODE="1",
        OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="2", NUMEXPR_NUM_THREADS="2",
        TOKENIZERS_PARALLELISM="false", TMPDIR=str(args.scratch))
    limit = 600 if args.mode == "preflight" else 1800
    started, process, failure = time.monotonic(), None, None
    saved = {number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGINT)}
    def stopped(number, frame):
        raise SystemExit("Owned conversion interrupted.")
    try:
        if args.mode == "convert":
            require(report["memory_before"]["available_bytes"] >= 8 * 1024**3,
                    "Insufficient measured available RAM for the bounded lazy Q8 conversion.")
            require(report["disk_before"]["free"] >= 7 * 1024**3,
                    "Insufficient measured free disk for Q8 output and reserve.")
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
        expected = "PASS_ABI_AND_OFFLINE_SOURCE_PREFLIGHT" if args.mode == "preflight" else "PASS_STOCK_CONVERSION"
        require(result["status"] == expected, "The child did not complete its exact admission gates.")
        report["child_receipt_sha256"] = hashlib.sha256(args.child_receipt.read_bytes()).hexdigest()
        report["status"] = expected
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
        print(failure_tail(args.log), flush=True)
        raise failure


if __name__ == "__main__":
    main()
