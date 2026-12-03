"""Actual Windows job/handle checks for the isolated Zotero acceptance harness."""
from argparse import ArgumentParser
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep
import traceback


CHILD = r"""
import os, sys, time
from pathlib import Path
pid_file, stop_file = map(Path, sys.argv[1:])
pid_file.write_text(str(os.getpid()), encoding="ascii")
pid_file.with_suffix(".ready").write_text("ready", encoding="ascii")
deadline = time.monotonic() + 60
while not stop_file.exists():
    if time.monotonic() >= deadline:
        raise SystemExit(27)
    time.sleep(.02)
"""
LAUNCHER = r"""
import subprocess, sys
subprocess.Popen([sys.executable, "-c", sys.argv[1], *sys.argv[2:]])
"""


def require(value, message):
    if not value:
        raise AssertionError(message)


def load_probe():
    path = Path(__file__).with_name("zotero_desktop_interoperability_smoke.py")
    spec = importlib.util.spec_from_file_location("zotero_desktop_process_probe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_arguments(probe, root):
    executable = Path(sys.executable).resolve()
    profile, data = (root / "Профіль with space").resolve(), (root / "Дані with space").resolve()
    arguments = [str(executable), "-profile", str(profile), "-datadir", str(data)]
    require(probe.exact_scope_arguments(subprocess.list2cmdline(arguments), executable, profile, data)
            == tuple(arguments), "Native argument parsing lost the exact Unicode profile paths.")
    rejected = 0
    for candidate in (
            [str(executable), "-profile", str(profile) + "-foreign", "-datadir", str(data)],
            arguments + ["--profile", str(profile)],
            arguments + ["/datadir", str(data)],
            arguments + ["--profile=" + str(profile)],
            arguments + ["-contentproc"],
            [str(executable), "-profile", str(profile), "-datadir"]):
        try:
            probe.exact_scope_arguments(subprocess.list2cmdline(candidate), executable, profile, data)
        except AssertionError:
            rejected += 1
        else:
            raise AssertionError("A conflicting, missing or foreign scope was accepted.")
    require(rejected == 6, "Every negative native command-line case must execute.")
    return {"status": "PASS", "negative_cases": rejected}


def check_family(probe, root, *, forced):
    from carr_library.audio.windows_job import JobProcess

    executable = Path(sys.executable).resolve()
    root.mkdir()
    pid_file, stop_file = root / "child.pid", root / "child.stop"
    family = member = None
    report = {"forced_cleanup": forced}
    with (root / "child.log").open("wb") as log:
        try:
            family = JobProcess([str(executable), "-c", LAUNCHER, CHILD,
                                 str(pid_file), str(stop_file)], stdout=log, stderr=log)
            deadline = monotonic() + 15
            while not pid_file.with_suffix(".ready").is_file() and monotonic() < deadline:
                sleep(.05)
            require(pid_file.with_suffix(".ready").is_file(), "The real owned child did not report its PID.")
            pid = int(pid_file.read_text(encoding="ascii"))
            require(family.wait(timeout=10) == 0 and pid != family.pid,
                    "This case requires an exited launcher and a distinct live child.")
            require(pid in family._process_ids(), "The child escaped its creation-time job.")
            try:
                probe.BoundJobProcess(family, os.getpid(), executable)
            except AssertionError:
                pass
            else:
                raise AssertionError("An unrelated process was admitted to the job.")
            try:
                probe.BoundJobProcess(family, pid, executable.with_name("different.exe"))
            except AssertionError:
                pass
            else:
                raise AssertionError("A mismatched executable was admitted.")
            member = probe.BoundJobProcess(family, pid, executable)
            require(member.poll() is None, "The exact child handle is not live.")
            report.update(launcher_pid=family.pid, launcher_exit=family.returncode,
                          application_pid=pid, unrelated_pid_rejected=True,
                          mismatched_executable_rejected=True)
            if forced:
                family.close()
                require(member.wait(timeout=5) != 0,
                        "Forced family cleanup was falsely reported as a normal child exit.")
            else:
                stop_file.write_text("stop", encoding="ascii")
                require(member.wait(timeout=10) == 0, "The owned child did not exit normally.")
                deadline = monotonic() + 5
                while (family._process_ids() or family._active_processes()) and monotonic() < deadline:
                    sleep(.02)
                require(not family._process_ids() and family._active_processes() == 0,
                        "Normal shutdown left an owned descendant.")
                family.close()
            require(family._job is None, "The job handle was not released after confirmed drain.")
            report.update(status="PASS", application_exit=member.returncode, owned_job_closed=True)
            return report
        finally:
            if family is not None:
                family.close()
            if member is not None:
                member.release()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {"status": "FAIL", "scope": "real Windows process-owner harness checks",
              "zotero_interoperability": "NOT_RUN", "checks": {}, "failures": []}
    try:
        require(sys.platform == "win32", "This owner qualification requires actual Windows.")
        import carr_library.audio.windows_job as owner_module
        checkout = Path(__file__).resolve().parents[2]
        require(not Path(owner_module.__file__).resolve().is_relative_to(checkout),
                "The process owner must come from the installed application wheel.")
        probe = load_probe()
        report["checks"]["arguments"] = check_arguments(probe, output)
        report["checks"]["normal_child_after_launcher_exit"] = check_family(
            probe, output / "normal", forced=False)
        report["checks"]["forced_cleanup_after_launcher_exit"] = check_family(
            probe, output / "forced", forced=True)
        report["status"] = "PASS"
    except BaseException:
        report["failures"].append(traceback.format_exc())
    (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
