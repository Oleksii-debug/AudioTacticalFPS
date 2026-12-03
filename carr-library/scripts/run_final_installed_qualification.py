"""Run the exact final installed qualification after explicit final wheel selection.
Preparation alone never installs or executes the product. This harness requires
the reviewed selection and a new clean composed commit; prior 5ed evidence stays
historical. Every complete module uses the unchanged canonical ci_check runner.
"""
from __future__ import annotations
import argparse, hashlib, importlib.metadata, importlib.util, json, os, re, shutil
from pathlib import Path
import stat, subprocess, sys, tempfile, time

BASE = "5ed318b712e13f46206d1cf14988a1927f174564"
SELECTION_SHA = "b8dd2967c2549ce38f7d6d8297152374f2a58f39e385bf3ed2b8a3494aaf1ba4"
CI_SHA = "ec85b4376b4436ea34cc3660d159c4aaad9b2dd3de34153f17998b3cbf96b491"
WHEEL_VERIFIER_SHA = "cb970e3ab12efe612dfc12e4afa168211f6a3b32a341129428108e60150e7b1c"
MAX_LOG = 32 * 1024**2
MIN_TEMP_FREE = 2 * 1024**3
VERDICT = re.compile(r"^(PASS|FAIL): (tests/[^\r\n]+\.py): junit_passed=(\d+), failed=(\d+), "
                     r"skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=([0-9.]+)$", re.MULTILINE)

def ordinary(value, *, absent=False):
    path = Path(value).absolute()
    for parent in (path, *path.parents):
        try:
            info = parent.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise ValueError("Qualification paths must not traverse links.")
    if absent:
        if path.exists():
            raise ValueError("Use a fresh owned qualification directory.")
    elif not path.exists():
        raise FileNotFoundError(path)
    return path

def snapshot(value, maximum, expected=None):
    path = ordinary(value)
    before = path.stat()
    identity = lambda row: (row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > maximum:
        raise ValueError("Expected a bounded independent regular qualification input.")
    with path.open("rb") as stream:
        if identity(os.fstat(stream.fileno())) != identity(before):
            raise ValueError("Qualification input changed before opening.")
        raw = stream.read(maximum + 1)
        if identity(os.fstat(stream.fileno())) != identity(before):
            raise ValueError("Qualification input changed while reading.")
    if identity(path.stat()) != identity(before) or len(raw) != before.st_size:
        raise ValueError("Qualification input changed during admission.")
    if expected and hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Qualification input checksum differs: " + str(path))
    return raw

def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())

def loaded(path, expected, name):
    raw = snapshot(path, 128 * 1024, expected)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module

def git(repo, *arguments):
    result = subprocess.run(["git", "--no-replace-objects", "-C", str(repo), *arguments],
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL=""),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=True)
    if len(result.stdout) + len(result.stderr) > 4 * 1024**2:
        raise ValueError("Source inspection exceeded its bounded output.")
    return result.stdout

def clean_source(repo, commit):
    if not re.fullmatch("[0-9a-f]{40}", commit) or commit == BASE:
        raise ValueError("Supply the exact newly composed source commit.")
    if (git(repo, "rev-parse", "--show-toplevel").decode().strip() != str(repo)
            or git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode().strip() != commit
            or git(repo, "status", "--porcelain=v1", "--untracked-files=all")):
        raise ValueError("The selected final checkout is not clean and exact.")

def fresh(path):
    path = ordinary(path, absent=True)
    parent = ordinary(path.parent)
    if not parent.is_dir() or parent.stat().st_uid != os.getuid():
        raise ValueError("Fresh output must be below an owned ordinary directory.")
    path.mkdir(mode=0o700)
    if stat.S_IMODE(path.stat().st_mode) != 0o700:
        raise ValueError("Qualification output must be private.")
    return path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "source-commit", "wheel", "wheel-sha256", "selection", "output", "temp-root"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--install-wheel", action="store_true",
        help="Explicitly install only the already source-verified selected wheel, without dependencies or network.")
    args = parser.parse_args()
    if sys.platform != "linux" or sys.prefix == sys.base_prefix:
        raise ValueError("Use the designated existing installed-product Linux virtual environment.")
    repo = ordinary(args.repo)
    project = repo / "carr-library"
    clean_source(repo, args.source_commit)
    selection_raw = snapshot(args.selection, 128 * 1024, SELECTION_SHA)
    selection = json.loads(selection_raw)
    if (selection["application_source_commit"] != args.source_commit
            or selection["application_wheel_sha256"] != args.wheel_sha256):
        raise ValueError("The invocation differs from the reviewed final source and wheel.")
    modules = selection["required_modules"]
    if len(modules) != 251 or len({row["path"] for row in modules}) != 251:
        raise ValueError("The reviewed complete-module selection differs.")
    for row in modules:
        name = row["path"]
        if not name.startswith("tests/") or ".." in Path(name).parts or not name.endswith(".py"):
            raise ValueError("A selected module is not a canonical explicit test path.")
        snapshot(project / name, row["bytes"], row["sha256"])
    for row in selection["composition_payloads"]:
        snapshot(repo / row["path"], row["bytes"], row["sha256"])
    prerequisites = {name: importlib.metadata.version(name) for name in selection["test_prerequisites"]}
    if prerequisites != selection["test_prerequisites"]:
        raise ValueError("The reviewed existing qualification prerequisites changed.")
    spelling = selection["spelling_wheel"]
    snapshot(spelling["path"], spelling["bytes"], spelling["sha256"])
    if not re.fullmatch("[0-9a-f]{64}", args.wheel_sha256):
        raise ValueError("Supply the actual final wheel SHA256.")
    wheel = ordinary(args.wheel)
    snapshot(wheel, 64 * 1024**2, args.wheel_sha256)
    verifier = loaded(project / "packaging/source_wheel.py", WHEEL_VERIFIER_SHA, "final_source_wheel_verifier")
    proof = verifier.verify_application_wheel(wheel, repo, args.source_commit)
    if proof["wheel_sha256"] != args.wheel_sha256 or proof["source_commit"] != args.source_commit:
        raise ValueError("The final wheel/source proof differs.")
    planned_temp = ordinary(args.temp_root, absent=True)
    planned_output = ordinary(args.output, absent=True)
    if planned_temp.parent != ordinary("/dev/shm"):
        raise ValueError("Use a fresh direct child of /dev/shm for test scratch.")
    for path in (planned_temp, planned_output):
        if path == repo or path.is_relative_to(repo) or repo.is_relative_to(path):
            raise ValueError("Qualification output and scratch must be separate from source.")
    if planned_temp == planned_output or planned_temp.is_relative_to(planned_output) or planned_output.is_relative_to(planned_temp):
        raise ValueError("The retained output and temporary test roots must be disjoint.")
    if shutil.disk_usage(planned_temp.parent).free < MIN_TEMP_FREE:
        raise ValueError("The test volume lacks its unchanged 2 GiB free-space prerequisite.")
    if shutil.disk_usage(planned_output.parent).free < 128 * 1024**2:
        raise ValueError("The stable evidence volume lacks bounded log capacity.")
    output, temporary = fresh(planned_output), fresh(planned_temp)
    environment = dict(os.environ)
    for key in ("PYTHONPATH", "PYTHONHOME", "PYTEST_ADDOPTS", "PYTEST_PLUGINS", "LD_PRELOAD", "LD_AUDIT"):
        environment.pop(key, None)
    environment.update(TMPDIR=str(temporary), TEMP=str(temporary), TMP=str(temporary),
        CARR_SPELLCHECK_WHEEL=spelling["path"], PIP_DISABLE_PIP_VERSION_CHECK="1")
    # Set the environment before importing the runner and before any tempfile use.
    os.environ.update({key: environment[key] for key in ("TMPDIR", "TEMP", "TMP")})
    tempfile.tempdir = None
    ci = loaded(project / "scripts/ci_check.py", CI_SHA, "final_installed_ci_guards")
    loopback = selection["loopback_modules"]
    if set(loopback) != {"tests/loopback/test_local_planning.py", "tests/loopback/test_translation_local_adapter.py"}:
        raise ValueError("The exact two numeric-loopback fixtures differ.")
    if not set(loopback).issubset(ci.LOOPBACK_SUITES):
        raise ValueError("The unchanged canonical runner does not authorize the selected loopback fixtures.")
    offline = [row["path"] for row in modules if row["path"] not in loopback]
    if len(offline) != 249:
        raise ValueError("The exact offline module set differs.")
    owner = ci._process_owner()
    report = dict(schema="resonance-final-installed-qualification-v2", status="RUNNING",
        source_commit=args.source_commit, source_tree=proof["source_tree"], wheel=proof,
        selected_modules=[row["path"] for row in modules], selection_sha256=SELECTION_SHA,
        changed_test_modules=[row["path"] for row in modules if row["changed_in_composition"]],
        existing_prerequisites=prerequisites, spelling_wheel=spelling, commands=[], modules=[],
        prior_5ed_evidence="Historical only; every selected module executes again on this wheel.",
        native_windows_execution="NOT_RUN", windows_nvda="NOT_RUN", actual_native_asr="SEPARATE_PENDING_SMOKE",
        started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    (output / "selection.json").write_bytes(selection_raw)
    write_json(output / "source-wheel-proof.json", proof)
    started = time.monotonic()

    def run_logged(label, command, timeout):
        stdout, stderr = output / (label + ".stdout.log"), output / (label + ".stderr.log")
        row = dict(label=label, command=command, timeout_seconds=timeout)
        report["commands"].append(row)
        print("START " + label, flush=True)
        process = None
        began = time.monotonic()
        try:
            with stdout.open("xb") as out, stderr.open("xb") as err:
                try:
                    process = owner.start_owned_process(command, cwd=output, env=environment, stdout=out, stderr=err)
                    deadline = time.monotonic() + timeout
                    while process.poll() is None:
                        if any(os.fstat(stream.fileno()).st_size > MAX_LOG for stream in (out, err)):
                            raise ValueError("A qualification phase exceeded its bounded diagnostic allowance.")
                        if time.monotonic() >= deadline:
                            raise TimeoutError("A qualification phase exceeded its deadline.")
                        time.sleep(.05)
                    if any(os.fstat(stream.fileno()).st_size > MAX_LOG for stream in (out, err)):
                        raise ValueError("Terminal qualification diagnostics exceeded their allowance.")
                    row["returncode"] = process.returncode
                finally:
                    if process is not None:
                        owner.stop_owned_process(process)
                        row["owned_family_quiescent"] = True
                if any(os.fstat(stream.fileno()).st_size > MAX_LOG for stream in (out, err)):
                    raise ValueError("Final owned-family diagnostics exceeded their allowance.")
        finally:
            row["elapsed_seconds"] = time.monotonic() - began
            write_json(output / (label + ".execution.json"), row)
        print("END " + label + " " + str(row["returncode"]), flush=True)
        return row["returncode"], snapshot(stdout, MAX_LOG), snapshot(stderr, MAX_LOG)

    def required(label, command, timeout):
        code, stdout, stderr = run_logged(label, command, timeout)
        if code != 0:
            raise RuntimeError("Required final qualification phase failed: " + label)
        return stdout

    def origins(label):
        program = ci.NETWORK_POLICY + ci.INSTALLED_IDENTITY + "\n" + (
            "import importlib,json\nfrom pathlib import Path\n"
            "selected={name:str(Path(importlib.import_module(name).__file__).resolve().parent) "
            "for name in ('carr_library','bootstrap')}\n"
            "count=verify_packaged_python(sys.argv[1],selected)\n"
            "print(json.dumps(dict(status='PASS',packages=selected,declared_python_files=count)))\n")
        raw = required(label, [sys.executable, "-I", "-B", "-c", program, "offline", str(project)], 120)
        return json.loads(raw)

    try:
        if args.install_wheel:
            required("01-install-local-wheel", [sys.executable, "-I", "-B", "-m", "pip", "install",
                "--no-index", "--no-cache-dir", "--no-deps", "--force-reinstall", str(wheel)], 180)
            report["production_install"] = "PASS"
        else:
            report["production_install"] = "PREEXISTING_CHECKED_BY_EXACT_ORIGIN"
        required("02-pip-check", [sys.executable, "-I", "-B", "-m", "pip", "check"], 120)
        report["installed_origin_before"] = origins("03-installed-origin")
        self_test = json.loads(required("04-self-test", [sys.executable, "-I", "-B", "-m",
                                                       "carr_library", "--self-test"], 120))
        expected_checks = {"original import", "scoped search", "exact quotation", "workspace isolation",
                           "saved research", "reopen persistence", "academic reading list",
                           "bibliography export", "backup and restore"}
        if self_test.get("status") != "PASS" or set(self_test.get("checks", [])) != expected_checks:
            raise ValueError("The final installed self-test did not pass all nine actual checks.")
        report["self_test"] = self_test
        all_ok = True
        for label, selected, flags in (("05-required-offline", offline, []),
                                       ("06-required-loopback", loopback, ["--allow-loopback"])):
            command = [sys.executable, "-I", "-B", str(project / "scripts/ci_check.py"),
                       "--installed", "--jobs", "2", *flags, *selected]
            code, stdout, stderr = run_logged(label, command, 1800)
            text = stdout.decode("utf-8", errors="strict")
            observed = []
            for match in VERDICT.finditer(text):
                status, path, passed, failed, skipped, exit_code, elapsed = match.groups()
                observed.append(dict(status=status, module=path, passed=int(passed), failed=int(failed),
                    skipped=int(skipped), exit_code=int(exit_code), elapsed_seconds=float(elapsed)))
            expected = set(selected)
            exact = (len(observed) == len(expected) and {row["module"] for row in observed} == expected
                     and len({row["module"] for row in observed}) == len(observed))
            ok = code == 0 and exact and all(row["status"] == "PASS" and row["passed"] > 0
                    and row["failed"] == row["skipped"] == row["exit_code"] == 0 for row in observed)
            report["modules"].extend(observed)
            write_json(output / (label + ".coverage.json"), dict(status="PASS" if ok else "FAIL",
                required_modules=selected, exact_complete_verdict_set=exact, modules=observed, returncode=code))
            all_ok = all_ok and ok
        report["installed_origin_after"] = origins("07-final-installed-origin")
        required("08-final-pip-check", [sys.executable, "-I", "-B", "-m", "pip", "check"], 120)
        clean_source(repo, args.source_commit)
        snapshot(wheel, 64 * 1024**2, args.wheel_sha256)
        if not all_ok or len(report["modules"]) != 251:
            raise RuntimeError("Some complete installed module did not pass; all diagnostics are retained.")
        report.update(status="PASS", complete_modules=251, cases_passed=sum(row["passed"] for row in report["modules"]),
            cases_failed=0, cases_skipped=0, offline_modules=249, explicit_loopback_modules=2)
    except BaseException as exc:
        report.update(status="FAIL", error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        report["elapsed_seconds"] = time.monotonic() - started
        report["completed_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        write_json(output / "qualification.json", report)
    print(json.dumps(dict(status=report["status"], source_commit=args.source_commit,
        wheel_sha256=args.wheel_sha256, complete_modules=report["complete_modules"],
        cases_passed=report["cases_passed"], output=str(output)), sort_keys=True), flush=True)

if __name__ == "__main__":
    main()

