"""Run the finite current-product source inventory; never build or install the app."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import traceback

CONTROL = Path(__file__).resolve().parents[1]
MANIFEST = CONTROL / "tests/composed_source_cases.json"
CHECKED = ("src", "bootstrap", "scripts", "tests", "packaging", "pyproject.toml",
           "docs/reference/kx47/studio-fixture")
VERDICT = re.compile(
    r"^(PASS|FAIL): ((?:tests|scripts/qualification|docs/reference)/[^\s:]+\.py): "
    r"junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(-?\d+), "
    r"elapsed_seconds=([0-9.]+)\r?$", re.MULTILINE)
EXPECTED_GROUP_COUNTS = dict(common=152, linux=1, windows=2, windows_media=5, loopback=3)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(project, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args], cwd=project, timeout=30,
        text=True, encoding="utf-8").strip()


def inventory():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("schema") != 1 or manifest.get("kind") != "resonance-composed-source-qualification":
        raise ValueError("Unexpected composed qualification manifest.")
    groups = manifest["groups"]
    if set(groups) != set(EXPECTED_GROUP_COUNTS):
        raise ValueError("Unexpected suite group.")
    for key, count in EXPECTED_GROUP_COUNTS.items():
        values = groups[key]
        if (not isinstance(values, list) or len(values) != count or len(set(values)) != count
                or any(not isinstance(item, str) or re.fullmatch(
                    r"(?:tests|scripts/qualification|docs/reference)/[a-zA-Z0-9_/-]+\.py", item) is None
                       for item in values)):
            raise ValueError("The explicit full-module inventory is malformed: " + key)
    offline = [item for key in ("common", "linux", "windows", "windows_media")
               for item in groups[key]]
    if (len(offline) != 160 or len(set(offline)) != 160
            or set(offline).intersection(groups["loopback"])):
        raise ValueError("The finite suite union contains a duplicate or wrong count.")
    if manifest["counts"] != dict(unique_offline=160, common=152, linux_offline=153,
                                  windows_offline=159, loopback=3):
        raise ValueError("The reviewed platform inventory counts changed.")
    return manifest


def clean_source(project):
    subprocess.run(["git", "--no-replace-objects", "diff", "--exit-code", "HEAD",
                    "--", *CHECKED], cwd=project, timeout=30, check=True)
    changed = git(project, "status", "--porcelain=v1", "--untracked-files=all",
                  "--ignored=matching", "--", *CHECKED)
    if changed:
        raise AssertionError("Executable source inventory contains changed or extra files: " + changed)


def identity(project, manifest, control_commit):
    observed = dict(
        commit=git(project, "rev-parse", "HEAD"),
        tree=git(project, "rev-parse", "HEAD^{tree}"),
        source_tree=git(project, "rev-parse", "HEAD:carr-library/src"),
        bootstrap_tree=git(project, "rev-parse", "HEAD:carr-library/bootstrap"),
        ci_check_blob=git(project, "hash-object", "scripts/ci_check.py"))
    if observed != manifest["product"]:
        raise AssertionError("Product source differs from the immutable reviewed identity.")
    if git(CONTROL, "rev-parse", "HEAD") != control_commit:
        raise AssertionError("Qualification control differs from the requested exact checkout.")
    clean_source(project)
    clean_source(CONTROL)
    for values in manifest["groups"].values():
        for name in values:
            path = (project / name).resolve(strict=True)
            if not path.is_relative_to(project) or not path.is_file():
                raise AssertionError("A declared complete module is not a source file: " + name)
    return dict(product=observed, control_commit=control_commit,
                control_tree=git(CONTROL, "rev-parse", "HEAD^{tree}"),
                manifest_sha256=digest(MANIFEST), driver_sha256=digest(Path(__file__)))


def runtime(project):
    if platform.python_implementation() != "CPython" or sys.version_info[:3] != (3, 11, 18):
        raise AssertionError("Use the product-pinned CPython 3.11.18.")
    if (not sys.flags.isolated or not sys.dont_write_bytecode or not sys.flags.utf8_mode
            or sys.prefix == sys.base_prefix):
        raise AssertionError("Use a fresh venv with isolated, no-bytecode, explicit UTF-8 invocation.")
    for name in ("universal-research-library", "carr-library"):
        try:
            metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        raise AssertionError("The application distribution must remain absent: " + name)
    for name, expected in (("pillow", "13.0.0"), ("numpy", "2.3.5"),
                           ("py3langid", "0.4.0"), ("reportlab", "4.4.9"),
                           ("charset-normalizer", "3.5.3")):
        if metadata.version(name) != expected:
            raise AssertionError("An admitted source-test dependency pin changed: " + name)
    if any(name == "carr_library" or name.startswith("carr_library.") for name in sys.modules):
        raise AssertionError("Source origin proof needs a fresh process.")
    sys.path[:0] = [str(project / "src"), str(project)]
    import bootstrap
    import carr_library
    from carr_library.storage import revisions
    origins = {}
    for module, relative in ((bootstrap, "bootstrap/__init__.py"),
                             (carr_library, "src/carr_library/__init__.py"),
                             (revisions, "src/carr_library/storage/revisions.py")):
        file = Path(module.__file__).resolve(strict=True)
        if file != (project / relative).resolve(strict=True):
            raise AssertionError("A source import resolved outside the product checkout.")
        origins[module.__name__] = dict(path=str(file), sha256=digest(file))
    if revisions.CURRENT_SCHEMA_VERSION != 6:
        raise AssertionError("The current source qualification must preserve schema 6.")
    native = None
    if os.name == "nt":
        import wx
        import comtypes
        native = dict(wx=wx.version(), comtypes=comtypes.__version__)
    return dict(python=sys.version, executable=str(Path(sys.executable).resolve()),
                operating_system=platform.platform(), isolated=sys.flags.isolated,
                dont_write_bytecode=sys.dont_write_bytecode, utf8_mode=sys.flags.utf8_mode,
                application_distribution="ABSENT", source_origins=origins,
                schema=revisions.CURRENT_SCHEMA_VERSION, native_dependencies=native,
                dependencies=sorted((dict(name=item.metadata["Name"], version=item.version)
                                     for item in metadata.distributions()),
                                    key=lambda item: item["name"].lower()))


def group_modules(manifest, phase):
    groups = manifest["groups"]
    if phase == "platform":
        return groups["windows" if os.name == "nt" else "linux"]
    if phase == "media":
        return groups["windows_media"] if os.name == "nt" else []
    return groups[phase]


def run_group(project, evidence, phase, manifest, report):
    modules = group_modules(manifest, phase)
    report["required_suites"] = modules
    if not modules:
        if phase != "media" or os.name == "nt":
            raise AssertionError("An unexpected group has no complete modules.")
        report.update(status="NOT_SCHEDULED",
                      reason=manifest["scheduling"]["windows_media"]["reason"],
                      modules=0, passed=0, failed=0, skipped=0)
        return
    command = [sys.executable, "-I", "-B", "-X", "utf8",
               str(project / "scripts/ci_check.py"), "--jobs", "2"]
    if phase == "loopback":
        command.append("--allow-loopback")
    command.extend(modules)
    report["command"] = command
    report["network_scope"] = "NUMERIC_LOOPBACK_FIXTURES_ONLY" if phase == "loopback" else "OFFLINE"
    save(evidence / (phase + "-invocation.json"), dict(command=command, cwd=str(project),
         source=report["identity_before"], required_suites=modules, started_at=report["started_at"]))
    log_path = evidence / (phase + ".log")
    environment = dict(os.environ)
    if phase == "media":
        sys.path[:0] = [str(project / "src"), str(project)]
        from carr_library.audio import runtime as media_runtime
        if Path(media_runtime.__file__).resolve() != project / "src/carr_library/audio/runtime.py":
            raise AssertionError("Media runtime admission resolved outside the selected source.")
        media_root = Path(environment["COMPOSED_FFMPEG_DIR"]).resolve(strict=True)
        media = media_runtime.verify_runtime(media_root)
        if media.get("native_validation", {}).get("status") != "PASS":
            raise AssertionError("The pinned media runtime has no completed native preparation.")
        report["media_runtime_before"] = media
        environment["CARR_FFMPEG"] = str(media_root / "ffmpeg.exe")
        environment["PATH"] = str(media_root) + os.pathsep + environment["PATH"]
    with log_path.open("xb") as stream:
        result = subprocess.run(command, cwd=project, env=environment,
                                stdout=stream, stderr=subprocess.STDOUT, check=False)
    if log_path.stat().st_size > 64 * 1024**2:
        raise AssertionError("The original group log exceeds the bounded evidence read limit.")
    raw = log_path.read_bytes()
    report["exit_code"] = result.returncode
    report["log"] = dict(path=log_path.name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    rows = [dict(status=row[0], suite=row[1], passed=int(row[2]), failed=int(row[3]),
                 skipped=int(row[4]), pytest_exit=int(row[5]), elapsed_seconds=float(row[6]))
            for row in VERDICT.findall(raw.decode("utf-8", errors="replace"))]
    report["module_results"] = rows
    report.update(modules=len(rows), passed=sum(x["passed"] for x in rows),
                  failed=sum(x["failed"] for x in rows), skipped=sum(x["skipped"] for x in rows))
    # Preserve the original stream in the artifact and job log, without treating
    # displayed text as the oracle. The unchanged ci_check return and exact JUnit
    # verdict inventory are both mandatory.
    print(raw.decode("utf-8", errors="replace"), end="", flush=True)
    suite_failure = None
    if (result.returncode != 0 or len(rows) != len(modules)
            or sorted(x["suite"] for x in rows) != sorted(modules)
            or any(x["status"] != "PASS" or x["passed"] <= 0 or x["failed"] != 0
                   or x["skipped"] != 0 or x["pytest_exit"] != 0 for x in rows)):
        suite_failure = AssertionError(
            "Every declared full module must finish with positive cases and zero failures/skips.")
    if phase == "media":
        try:
            after = media_runtime.verify_runtime(media_root)
            report["media_runtime_after"] = after
            if after != report["media_runtime_before"]:
                raise AssertionError("The admitted media runtime receipt changed during qualification.")
        except BaseException as exc:
            report["media_verification_error"] = type(exc).__name__ + ": " + str(exc)
            if suite_failure is None:
                raise
            suite_failure.add_note("Post-suite media verification also failed: "
                                   + report["media_verification_error"])
    if suite_failure is not None:
        raise suite_failure
    report["status"] = "PASS"


def finalize(evidence, manifest, control_commit, report):
    phases = ("identity", "common", "platform", "media", "loopback")
    records = {}
    for phase in phases:
        row = json.loads((evidence / (phase + ".json")).read_text(encoding="utf-8"))
        expected_status = "NOT_SCHEDULED" if phase == "media" and os.name != "nt" else "PASS"
        if (row.get("phase") != phase or row.get("status") != expected_status
                or row.get("identity_before", {}).get("product") != manifest["product"]
                or row.get("identity_before", {}).get("control_commit") != control_commit):
            raise AssertionError("A required exact-source group is missing or unsuccessful: " + phase)
        records[phase] = row
    tested = [x for phase in ("common", "platform", "media", "loopback")
              for x in records[phase].get("module_results", [])]
    required = [x for phase in ("common", "platform", "media", "loopback")
                for x in group_modules(manifest, phase)]
    if sorted(x["suite"] for x in tested) != sorted(required):
        raise AssertionError("Final group inventory is incomplete or duplicated.")
    report.update(status="PASS", groups={key: row["status"] for key, row in records.items()},
                  totals=dict(modules=len(tested), offline_modules=len(required) - 3,
                              loopback_modules=3, passed=sum(x["passed"] for x in tested),
                              failed=sum(x["failed"] for x in tested),
                              skipped=sum(x["skipped"] for x in tested)),
                  not_scheduled=(
                      {"linux_only": manifest["scheduling"]["linux_only"]} if os.name == "nt"
                      else {key: manifest["scheduling"][key]
                            for key in ("windows_only", "windows_media")}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True,
                        choices=("identity", "common", "platform", "media", "loopback", "final"))
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    args = parser.parse_args(argv)
    evidence = args.evidence.resolve(strict=True)
    project = args.project.resolve(strict=True)
    report = dict(schema=1, phase=args.phase, status="FAIL", started_at=stamp(),
                  source_only=True, python=sys.version, actual_models="NOT_RUN",
                  application_build="NOT_RUN", application_install="NOT_RUN",
                  native_uia_msaa_acceptance="NOT_RUN", nvda_acceptance="NOT_RUN",
                  managed_windows_update="NOT_RUN")
    failure = None
    try:
        manifest = inventory()
        report["identity_before"] = identity(project, manifest, args.control_commit)
        if args.phase == "identity":
            report["runtime"] = runtime(project)
            report["status"] = "PASS"
        elif args.phase == "final":
            finalize(evidence, manifest, args.control_commit, report)
        else:
            run_group(project, evidence, args.phase, manifest, report)
    except BaseException as exc:
        failure = exc
        report["status"] = "FAIL"
        report["error"] = type(exc).__name__ + ": " + str(exc)
        report["error_notes"] = list(getattr(exc, "__notes__", ()))
        (evidence / (args.phase + "-failure.txt")).write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        try:
            report["identity_after"] = identity(project, inventory(), args.control_commit)
        except BaseException as exc:
            report["status"] = "FAIL"
            report["identity_after_error"] = type(exc).__name__ + ": " + str(exc)
            if failure is None:
                failure = exc
        report["finished_at"] = stamp()
        save(evidence / (args.phase + ".json"), report)
        print(json.dumps(dict(phase=args.phase, status=report["status"],
                              modules=report.get("modules"), passed=report.get("passed"),
                              failed=report.get("failed"), skipped=report.get("skipped"),
                              totals=report.get("totals"), error=report.get("error")),
                         ensure_ascii=True), flush=True)
    return 0 if failure is None and report["status"] in ("PASS", "NOT_SCHEDULED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
