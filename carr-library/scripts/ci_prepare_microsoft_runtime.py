"""Provision the reviewed Microsoft prerequisite on a disposable CI runner.

This script is never copied into a delivery bundle. End-user setup retains its
ordinary Microsoft UI, license review and Windows permission request.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
HELPER = PROJECT / "packaging/setup_local_native.py"


def _ci_destination(output):
    if (os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("CARR_DISPOSABLE_WINDOWS_CI") != "1"):
        raise RuntimeError("Unattended prerequisite setup is restricted to the explicit disposable CI job.")
    temporary = os.environ.get("RUNNER_TEMP")
    if not temporary or not Path(temporary).is_absolute():
        raise RuntimeError("A runner-owned temporary directory is required.")
    temporary, output = Path(temporary).absolute(), Path(output).absolute()
    if (output == temporary or not output.is_relative_to(temporary)
            or ".." in output.parts):
        raise ValueError("Choose a fresh evidence directory beneath RUNNER_TEMP.")
    return temporary, output


def _source_identity(expected):
    if not isinstance(expected, str) or re.fullmatch("[0-9a-f]{40}", expected) is None:
        raise ValueError("An exact source commit is required.")
    actual = subprocess.check_output(
        ["git", "-C", str(PROJECT), "rev-parse", "HEAD"], text=True).strip()
    if actual != expected:
        raise ValueError("The prerequisite qualification source changed.")
    return sha256(HELPER.read_bytes()).hexdigest()


def _load_helper():
    spec = importlib.util.spec_from_file_location("ci_official_microsoft_prerequisite", HELPER)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper


def _run_installer(installer, output):
    # Reuse the application's bounded, owned Windows process family. This is a
    # trusted source qualification host, before the application wheel is built.
    original = list(sys.path)
    sys.path[:0] = [str(PROJECT / "src"), str(PROJECT)]
    try:
        import carr_library
        if (Path(carr_library.__file__).resolve() != PROJECT / "src/carr_library/__init__.py"
                or [Path(path).resolve() for path in carr_library.__path__]
                != [PROJECT / "src/carr_library"]):
            raise RuntimeError("The CI process owner came from another application package.")
        from carr_library.audio.capture_process import run_process, wait_for_cleanup
        from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
        command = [str(installer), "/install", "/quiet", "/norestart",
                   "/log", str(output / "microsoft-install.log")]
        try:
            result = run_process(command, cwd=output, owned_tree=True, allow_failure=True,
                budget=AudioBudget(timeout=600, max_log_bytes=4 * 1024**2,
                                   max_output_bytes=64 * 1024**2))
        except AudioCleanupPending as error:
            wait_for_cleanup(error)
            raise
        for name, data in (("installer-stdout.txt", result.stdout),
                           ("installer-stderr.txt", result.stderr)):
            with (output / name).open("xb") as stream:
                stream.write(data)
        return result.returncode
    finally:
        sys.path[:] = original


def prepare(output, source_commit):
    temporary, output = _ci_destination(output)
    helper_hash = _source_identity(source_commit)
    helper = _load_helper()
    helper._windows()
    helper._plain(temporary, directory=True)
    helper._plain(output.parent, directory=True)
    if os.path.lexists(output):
        raise FileExistsError("CI prerequisite evidence must have a new destination.")
    output.mkdir()
    report = dict(schema=1, status="FAIL", scope="disposable-ci-dependency-provisioning",
        source_commit=source_commit, helper_sha256=helper_hash,
        end_user_setup="NOT_RUN", owner_terms_acceptance="NOT_PERFORMED",
        installer_execution="NOT_RUN", native_runtime="NOT_RUN")
    try:
        installed = helper._installed_version()
        report["registered_before"] = list(installed) if installed is not None else None
        if installed is not None and installed >= helper.VERSION:
            report["installer_execution"] = "NOT_NEEDED"
            report["native_runtime"] = {"status": "FAIL"}
            report["native_runtime"] = helper._native_check()
        else:
            # The executable remains in this private runner cache. Only text
            # evidence is written to output; no Microsoft payload is uploaded.
            cache = Path(tempfile.mkdtemp(prefix="resonance-msvc-ci-", dir=temporary))
            installer = helper._download(cache)
            with helper._held_installer(installer):
                report["authenticity"] = helper._authenticity(installer)
                report["installer_sha256"] = helper.SHA256
                report["installer_version"] = list(helper.VERSION)
                report["installer_bytes"] = installer.stat().st_size
                code = _run_installer(installer, output)
                report["installer_exit_code"] = code
                if code == 3010:
                    report["status"] = "RESTART_REQUIRED"
                    report["installer_execution"] = "RESTART_REQUIRED"
                    raise RuntimeError("Microsoft requires a restart; the application gate must not continue.")
                if code != 0:
                    report["installer_execution"] = "FAIL"
                    raise RuntimeError("Microsoft prerequisite installation failed: " + str(code))
                report["installer_execution"] = "PASS"
            report["native_runtime"] = {"status": "FAIL"}
            report["native_runtime"] = helper._native_check()
        if report["native_runtime"].get("status") != "PASS":
            raise RuntimeError("The real registered System32 runtime did not pass verification.")
        report["status"] = "PASS"
        return report
    except BaseException as error:
        report["error"] = type(error).__name__ + ": " + str(error)
        raise
    finally:
        helper._write_report(output, "prerequisite.json", report)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    args = parser.parse_args(argv)
    result = prepare(args.output, args.source_commit)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
