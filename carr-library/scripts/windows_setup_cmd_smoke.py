"""Exercise the exact Setup.cmd LF regression and CRLF fix on native Windows."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

BASELINE_BLOB = "9fdcf4766b317215442382cea368709d361c4013"
CANDIDATE_BLOB = "29b284598eebfa45444aa52204613c63f710ead5"
CURRENT_CANDIDATE_BLOB = "377bf00cd15839cf424636bbad018e1f0a3a7094"
HELPER_BLOB = "23e320e961667c60231eb340ca7185dce556eedf"
LIMIT = 65536
JUNCTION_TAG = 0xA0000003


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def identity(info):
    return info.st_dev, info.st_ino


def safe_cmd_path(path):
    require(not any(char in str(path) for char in '"&|<>^%!\r\n'),
            "Use a fixture and interpreter path without CMD metacharacters.")


def run_case(name, setup, helper, work, report_path, executable, command):
    fixture = work / name
    fixture.mkdir()
    (fixture / "Setup.cmd").write_bytes(setup)
    helper_dir = fixture / "tools" / "native-setup"
    helper_dir.mkdir(parents=True)
    (helper_dir / "setup_local_native.py").write_bytes(helper)
    trap = fixture / "INSTALL_TRAP_CALLED"
    (fixture / "Install.cmd").write_bytes(
        b'@echo off\r\n> "%~dp0INSTALL_TRAP_CALLED" echo unexpected-install\r\nexit /b 91\r\n')
    require((fixture / "Setup.cmd").read_bytes() == setup, "Fixture Setup bytes changed.")
    require((helper_dir / "setup_local_native.py").read_bytes() == helper, "Fixture helper bytes changed.")
    junction = fixture / "runtime"
    owned_junction = None
    log_path = report_path.with_name(report_path.stem + "-" + name + ".log")
    row = {"fixture": str(fixture), "setup_blob": blob(setup), "helper_blob": blob(helper),
           "exit_code": None, "timed_out": False, "junction_removed": False,
           "log": str(log_path), "error": None}
    started = time.monotonic()
    try:
        linked = subprocess.run([command, "/d", "/c", "mklink", "/J",
                                 str(junction), str(executable.parent)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15, check=False)
        if os.path.lexists(junction):
            info = junction.lstat()
            require(getattr(info, "st_reparse_tag", 0) == JUNCTION_TAG,
                    "Runtime entry is not the requested directory junction.")
            owned_junction = identity(info)
        require(linked.returncode == 0 and owned_junction is not None,
                "Could not create the owned runtime junction.")
        require(os.path.samefile(junction / "python.exe", executable),
                "Runtime junction does not select the actual host interpreter.")
        # Setup bytes stay EXACT: no interpreter-token substitution or line rewriting.
        with log_path.open("xb") as log:
            process = subprocess.run([command, "/d", "/c", ".\\Setup.cmd", "--help"],
                cwd=fixture, input=b"\r\n", stdout=log, stderr=subprocess.STDOUT,
                timeout=30, check=False)
        row["exit_code"] = process.returncode
    except subprocess.TimeoutExpired:
        row["timed_out"] = True
        row["error"] = "Native fixture timed out."
    except Exception as error:
        row["error"] = type(error).__name__ + ": " + str(error)
    finally:
        # Never recursively remove a fixture while a junction can reference Python.
        # Only remove the exact junction created by this case, never its target.
        try:
            if owned_junction is not None:
                info = junction.lstat()
                require(identity(info) == owned_junction
                        and getattr(info, "st_reparse_tag", 0) == JUNCTION_TAG,
                        "Runtime junction identity changed; preserving it.")
                os.rmdir(junction)
            require(not os.path.lexists(junction), "Unadmitted runtime entry retained.")
            row["junction_removed"] = True
        except Exception as error:
            row["cleanup_error"] = type(error).__name__ + ": " + str(error)
        row["seconds"] = time.monotonic() - started
    row["install_trap_called"] = trap.exists()
    row["venv_present"] = (fixture / ".venv").exists()
    if log_path.is_file():
        row["log_bytes"] = log_path.stat().st_size
        with log_path.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
        row["log_truncated"] = len(raw) > LIMIT
        row["log_text"] = raw[:LIMIT].decode("utf-8", errors="replace")
        row["log_sha256" if not row["log_truncated"] else "log_prefix_sha256"] = hashlib.sha256(raw[:LIMIT]).hexdigest()
        row["usage_present"] = (b"usage: setup_local_native.py" in raw
                                and b"--help" in raw and b"--interactive" in raw)
        row["cmd_parse_error"] = b"is not recognized as an internal or external command" in raw
    else:
        row.update(log_bytes=0, log_truncated=False, log_text="",
                   usage_present=False, cmd_parse_error=False)
    clean = (row["error"] is None and not row["timed_out"] and row["junction_removed"]
             and not row["install_trap_called"] and not row["venv_present"]
             and not row["log_truncated"])
    expected = (row["exit_code"] == 1 and row["cmd_parse_error"] if name == "baseline_lf"
                else row["exit_code"] == 130 and row["usage_present"] and not row["cmd_parse_error"])
    row["status"] = "PASS" if clean and expected else "FAIL"
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True, help="A new fixture directory.")
    parser.add_argument("--report", type=Path, required=True, help="A new JSON report; raw logs are adjacent.")
    args = parser.parse_args(argv)
    work, report_path = args.work.absolute(), args.report.absolute()
    source = Path(__file__).resolve().parents[1] / "packaging"
    report = {"schema": 1, "status": "RUNNING", "platform": sys.platform,
              "python": sys.version, "executable": sys.executable, "cases": {},
              "baseline_blob": BASELINE_BLOB, "candidate_blob": CANDIDATE_BLOB,
              "helper_blob": HELPER_BLOB, "current_candidate_blob": CURRENT_CANDIDATE_BLOB,
              "fixture_setup_bytes": "UNMODIFIED",
              "source_files_unchanged": False, "product_installation": "NOT_RUN",
              "microsoft_installer_execution": "NOT_RUN", "network_download": "NOT_RUN"}
    try:
        require(os.name == "nt", "This regression requires actual Windows CMD.")
        require(sys.dont_write_bytecode and sys.flags.isolated,
                "Launch this smoke with Python -I -B -X utf8.")
        require(report_path.parent.is_dir() and not os.path.lexists(report_path),
                "Use an existing evidence directory and a new report filename.")
        require(not os.path.lexists(work), "Use a fresh work directory.")
        executable = Path(sys.executable).resolve(strict=True)
        command = str(Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe")
        require(executable.name.casefold() == "python.exe" and Path(command).is_file(),
                "Expected the actual native Windows Python and CMD.")
        safe_cmd_path(work)
        safe_cmd_path(executable)
        candidate = (source / "Setup.cmd").read_bytes()
        helper = (source / "setup_local_native.py").read_bytes()
        require(blob(candidate) == CURRENT_CANDIDATE_BLOB and blob(helper) == HELPER_BLOB,
                "Current Setup or helper differs from the reviewed current fix.")
        require(candidate.count(b"\r\n") == 26 and candidate.count(b"\n") == 26
                and not candidate.startswith(b"\xef\xbb\xbf"), "Expected exact CRLF Setup without BOM.")
        # The current CMD redirects chcp stdin to NUL. Keep the original exact
        # LF failure and CRLF correction, and test the actual current bytes too.
        require(candidate.count(b"chcp 65001 >nul <nul\r\n") == 1,
                "Expected the exact reviewed code-page stdin change.")
        reviewed_candidate = candidate.replace(
            b"chcp 65001 >nul <nul\r\n", b"chcp 65001 >nul\r\n", 1)
        require(blob(reviewed_candidate) == CANDIDATE_BLOB,
                "Reconstructed historical CRLF fixture is not exact.")
        baseline = reviewed_candidate.replace(b"\r\n", b"\n")
        require(blob(baseline) == BASELINE_BLOB, "Derived LF regression fixture is not exact.")
        work.mkdir()
        for name, raw in (("baseline_lf", baseline),
                          ("candidate_crlf", reviewed_candidate),
                          ("current_candidate_crlf", candidate)):
            report["cases"][name] = run_case(name, raw, helper, work, report_path, executable, command)
        report["source_files_unchanged"] = ((source / "Setup.cmd").read_bytes() == candidate
                                            and (source / "setup_local_native.py").read_bytes() == helper)
        require(report["source_files_unchanged"], "Source files changed.")
        require(all(case["status"] == "PASS" for case in report["cases"].values()),
                "Native baseline-to-candidate regression contract failed.")
        report["status"] = "PASS"
    except Exception as error:
        report.update(status="FAIL", error=type(error).__name__ + ": " + str(error))
    finally:
        rendered = json.dumps(report, indent=2, ensure_ascii=True) + "\n"
        try:
            with report_path.open("x", encoding="utf-8") as stream:
                stream.write(rendered)
        finally:
            print(rendered, end="", flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
