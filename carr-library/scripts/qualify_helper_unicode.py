"""Compare the sealed helper's nested ensurepip with and without trusted UTF-8.

Run with the already verified Windows x64 CPython 3.11.18. Upload only the
top-level .txt and .json files in work; the two venvs contain runtime payloads.
Exit 0 means the original UnicodeEncodeError reproduced and the fixed pip
passed. Exit 2 means NOT_REPRODUCED; it is never evidence of a causal fix.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import types


MAX_LOG = 2 * 1024 * 1024
RETAINED = []
PROBE = """import ctypes, ensurepip, json, locale, os, sys
k = ctypes.WinDLL('kernel32', use_last_error=True)
print(json.dumps(dict(version=list(sys.version_info[:3]), executable=sys.executable,
    prefix=sys.prefix, base_prefix=sys.base_prefix, stdout_encoding=sys.stdout.encoding,
    stderr_encoding=sys.stderr.encoding, utf8_mode=sys.flags.utf8_mode,
    preferred_encoding=locale.getpreferredencoding(False), locale_encoding=locale.getencoding(),
    acp=k.GetACP(), oemcp=k.GetOEMCP(), console_input_cp=k.GetConsoleCP(),
    console_output_cp=k.GetConsoleOutputCP(), pythonutf8=os.environ.get('PYTHONUTF8'),
    temp=os.environ.get('TEMP'), tmp=os.environ.get('TMP'),
    ensurepip_version=ensurepip.version()), ensure_ascii=True))
"""


def identity(path):
    size = path.stat().st_size
    sha256 = hashlib.sha256()
    git_blob = hashlib.sha1(b"blob " + str(size).encode() + b"\0")
    remaining = size
    with path.open("rb") as stream:
        while remaining:
            chunk = stream.read(min(1024 * 1024, remaining))
            if not chunk:
                raise ValueError("A diagnostic file changed while hashing.")
            sha256.update(chunk)
            git_blob.update(chunk)
            remaining -= len(chunk)
        if stream.read(1):
            raise ValueError("A diagnostic file grew while hashing.")
    return {"path": str(path), "bytes": size,
            "sha256": sha256.hexdigest(), "git_blob_sha1": git_blob.hexdigest()}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def job_factory(directory, report):
    """Reuse the existing stdlib-only native job owner, without app startup."""
    name = "_resonance_helper_unicode_owner"
    package = types.ModuleType(name)
    package.__path__ = [str(directory)]
    package.__package__ = name
    sys.modules[name] = package
    report["owner_source"] = {}
    for leaf in ("capture_types", "cleanup", "windows_job"):
        path = directory / (leaf + ".py")
        report["owner_source"][leaf] = identity(path)
        module = load(name + "." + leaf, path)
    return module.JobProcess


def run(command, *, environment, work, evidence, label, factory, timeout=180):
    command = [str(part) for part in command]
    path = evidence / (label + ".txt")
    row = {"command": command, "status": "RUNNING", "cleanup": "NOT_STARTED"}
    process, started = None, time.monotonic()
    try:
        with path.open("xb", buffering=0) as stream:
            try:
                process = factory(command, cwd=str(work), env=environment,
                                  stdout=stream, stderr=stream)
                RETAINED.append(process)
                while True:
                    if os.fstat(stream.fileno()).st_size > MAX_LOG:
                        raise ValueError("Diagnostic log exceeds its byte limit.")
                    remaining = started + timeout - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("Diagnostic child exceeded its deadline.")
                    try:
                        row["exit_code"] = process.wait(timeout=min(1, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if os.fstat(stream.fileno()).st_size > MAX_LOG:
                    raise ValueError("Diagnostic log exceeds its byte limit.")
                row["status"] = "PASS" if row["exit_code"] == 0 else "FAIL"
            finally:
                if process is not None:
                    row["cleanup"] = "UNCONFIRMED"
                    process.close()
                    RETAINED.remove(process)
                    row["cleanup"] = "CONFIRMED"
    except BaseException as error:
        row.update(status="FAIL", error={"type": type(error).__name__, "message": str(error)})
        raise
    finally:
        row["elapsed_seconds"] = time.monotonic() - started
        if path.exists():
            row["log"] = identity(path)
        with (evidence / (label + ".json")).open("x", encoding="utf-8") as output:
            json.dump(row, output, ensure_ascii=True, indent=2)
            output.write("\n")
    return row


def verdict(baseline, fixed, fixed_pip, baseline_log):
    reproduced = (baseline["exit_code"] != 0 and
                  re.search(rb"UnicodeEncodeError:.*(?:can't encode|cannot encode)", baseline_log) is not None)
    fixed_passed = fixed["exit_code"] == 0 and fixed_pip is not None and fixed_pip["exit_code"] == 0
    return ("PASS" if reproduced else "NOT_REPRODUCED") if fixed_passed else "FAIL", reproduced


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--helper", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True, help="New owned directory; never overwritten.")
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--runtime-archive-sha256",
                        help="Archive digest already verified by the invoking workflow; provenance only.")
    parser.add_argument("--owner-source", type=Path,
                        help="Existing src/carr_library/audio directory; defaults beside helper packaging/.")
    args = parser.parse_args(argv)
    if (sys.platform != "win32" or sys.implementation.name != "cpython" or
            sys.version_info[:3] != (3, 11, 18) or struct.calcsize("P") != 8):
        parser.error("Use the already verified Windows x64 CPython 3.11.18 interpreter.")
    if re.fullmatch("[0-9a-f]{40}", args.source_commit) is None:
        parser.error("A full exact source commit is required.")
    if (args.runtime_archive_sha256 is not None and
            re.fullmatch("[0-9a-f]{64}", args.runtime_archive_sha256) is None):
        parser.error("The verified runtime archive digest must be lowercase SHA256.")
    sys.dont_write_bytecode = True
    helper_path = args.helper.absolute()
    helper_identity = identity(helper_path)
    helper = load("_resonance_selected_local_helper", helper_path)
    work = helper._path(args.work)
    work.mkdir(mode=0o700, exist_ok=False)
    evidence = work
    report = {"schema": 1, "status": "FAIL", "source_commit": args.source_commit,
              "helper_source": helper_identity, "diagnostic_source": identity(Path(__file__)),
              "interpreter": identity(Path(sys.executable)), "version": sys.version,
              "driver_stdout_encoding": sys.stdout.encoding, "acp": ctypes.windll.kernel32.GetACP(),
              "workflow_verified_runtime_archive_sha256": args.runtime_archive_sha256,
              "network": "No network command; ensurepip uses CPython's bundled wheels only.",
              "cases": {}, "causal_reproduction": False, "product_installation": "NOT_RUN"}
    try:
        import ensurepip
        report["ensurepip_source"] = identity(Path(ensurepip.__file__))
        report["bundled_pip_version"] = ensurepip.version()
        factory = job_factory(args.owner_source or helper_path.parent.parent / "src/carr_library/audio", report)
        unicode_root = work / "Підготовка helper Ω з пробілами"
        unicode_root.mkdir()
        temporary = unicode_root / "Тимчасові файли Ω"
        temporary.mkdir()
        clean = helper._clean_environment()
        report["helper_cleaner_utf8"] = clean.get("PYTHONUTF8")
        if clean.get("PYTHONUTF8") != "1":
            raise ValueError("The selected fixed helper must itself supply trusted PYTHONUTF8=1.")
        clean.update(TEMP=str(temporary), TMP=str(temporary))
        environments = {"baseline": dict(clean), "fixed": dict(clean)}
        environments["baseline"].pop("PYTHONUTF8")
        assert {k: v for k, v in environments["fixed"].items() if k != "PYTHONUTF8"} == environments["baseline"]
        for label in ("baseline", "fixed"):
            env = environments[label]
            row = report["cases"][label] = {"environment": {key: env.get(key) for key in (
                "PYTHONUTF8", "PYTHONNOUSERSITE", "PYTHONSAFEPATH", "PYTHONDONTWRITEBYTECODE",
                "PIP_NO_INDEX", "PIP_CONFIG_FILE", "TEMP", "TMP")}}
            venv = unicode_root / label
            options = dict(environment=env, work=work, evidence=evidence, factory=factory)
            row["venv"] = run([sys.executable, "-I", "-B", "-X", "utf8", "-m", "venv",
                               "--without-pip", "--copies", venv], label=label + "-venv", **options)
            if row["venv"]["exit_code"] != 0:
                raise RuntimeError(label + " without-pip venv creation failed.")
            python = venv / "Scripts/python.exe"
            row["interpreter"] = identity(python)
            # The second probe uses the argv prefix of ensurepip's nested pip,
            # which does not inherit the outer interpreter's -X utf8 flag.
            for kind, prefix in (("outer", ["-B", "-X", "utf8", "-s", "-P"]),
                                 ("nested", ["-W", "ignore::DeprecationWarning"])):
                probe_label = label + "-" + kind
                probe = run([python, *prefix, "-c", PROBE], label=probe_label, **options)
                if probe["exit_code"] != 0:
                    raise RuntimeError(probe_label + " encoding probe failed.")
                row[kind + "_encoding"] = json.loads((evidence / (probe_label + ".txt")).read_bytes())
                row[kind + "_probe"] = probe
            row["ensurepip"] = run([python, "-B", "-X", "utf8", "-s", "-P", "-m", "ensurepip",
                                    "--upgrade", "--default-pip"], label=label + "-ensurepip", **options)
            if label == "fixed" and row["ensurepip"]["exit_code"] == 0:
                row["pip"] = run([python, "-I", "-B", "-X", "utf8", "-m", "pip", "--version"],
                                 label="fixed-pip-version", **options)
                if row["pip"]["exit_code"] == 0:
                    text = (evidence / "fixed-pip-version.txt").read_text(encoding="utf-8")
                    if str(venv).casefold() not in text.casefold():
                        raise ValueError("The successful pip did not identify this fixed venv.")
        baseline, fixed = report["cases"]["baseline"], report["cases"]["fixed"]
        report["status"], report["causal_reproduction"] = verdict(
            baseline["ensurepip"], fixed["ensurepip"], fixed.get("pip"),
            (evidence / "baseline-ensurepip.txt").read_bytes())
        if identity(helper_path) != helper_identity:
            raise ValueError("The selected helper changed during diagnosis.")
    except BaseException as error:
        report.update(status="FAIL", error={"type": type(error).__name__, "message": str(error)})
        if RETAINED or getattr(error, "cleanup_owner", None) is not None:
            report["process_cleanup"] = "UNCONFIRMED"
    finally:
        with (evidence / "result.json").open("x", encoding="utf-8") as output:
            json.dump(report, output, ensure_ascii=True, indent=2)
            output.write("\n")
    print(json.dumps({"status": report["status"], "causal_reproduction": report["causal_reproduction"],
                      "evidence": str(evidence)}, ensure_ascii=True))
    return 0 if report["status"] == "PASS" else 2 if report["status"] == "NOT_REPRODUCED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
