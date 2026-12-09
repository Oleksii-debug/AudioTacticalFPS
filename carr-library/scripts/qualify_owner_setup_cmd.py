"""Qualify the advertised Setup.cmd on a fresh copy of the public sealed base.

Only a final newline is supplied. A missing registered Microsoft prerequisite
therefore refuses before download or installer UI; no license answer is supplied.
The separate owner-local bootstrap qualification remains a separate workflow gate.
"""
from __future__ import annotations

import argparse
import ast
from contextlib import ExitStack
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import time
import zipfile

PROJECT = Path(__file__).absolute().parents[1]
CHUNK = 1024 * 1024
MAX_COPY = 2 * 1024 ** 3 - 1
MAX_WHEEL_EXPANDED = 4 * 1024 ** 3
MAX_LOG = 8 * CHUNK
MAX_JSON = CHUNK
TOTAL_SECONDS = 780
SETUP_SECONDS = 600
IDENTITY_SECONDS = 120
SOURCE_FILES = (
    "packaging/Setup.cmd", "packaging/Install.cmd",
    "packaging/setup_local_native.py", "packaging/install_windows.py",
    "scripts/ci_check.py", "src/carr_library/audio/capture_process.py",
    "src/carr_library/audio/windows_job.py",
)

IDENTITY = r'''
import importlib, json, os, stat, sys
from pathlib import Path
bundle, source, commit, tree = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
environment = bundle / ".venv"
if not (Path(sys.prefix).samefile(environment)
        and Path(sys.base_prefix).samefile(bundle / "runtime")
        and Path(sys.executable).samefile(environment / "Scripts/python.exe")
        and sys.flags.isolated and sys.dont_write_bytecode):
    raise RuntimeError("The installed interpreter or bundled base prefix differs.")
marker = environment / ".installation-complete"
info = marker.lstat()
if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != 0:
    raise RuntimeError("The installer did not publish its ordinary empty completion marker.")
selected = {}
for name in ("carr_library", "bootstrap"):
    path = Path(importlib.import_module(name).__file__).resolve(strict=True)
    if not path.is_relative_to(environment.resolve(strict=True)) or "site-packages" not in path.parts:
        raise RuntimeError("An application package was imported outside the installed environment.")
    selected[name] = path.parent
checked = verify_packaged_python(source, selected)
if type(checked) is not int or checked <= 0:
    raise RuntimeError("No declared installed package files were verified.")
print(json.dumps({"status": "PASS", "source_commit": commit, "source_tree": tree,
    "python_files_checked": checked, "executable": sys.executable,
    "prefix": sys.prefix, "base_prefix": sys.base_prefix,
    "packages": {k: str(v) for k, v in selected.items()}}, sort_keys=True), flush=True)
'''


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def plain(path, *, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    require(kind(info.st_mode) and not path.is_symlink()
            and not getattr(info, "st_file_attributes", 0) & 0x400
            and (directory or info.st_nlink == 1), "An ordinary local path is required: " + str(path))
    return info


def local(path, *, exists=True):
    path = Path(path).absolute()
    require(not str(path).startswith(("\\\\", "//")) and ".." not in path.parts
            and not any(":" in part for part in path.parts[1:]), "Use a plain local path.")
    for parent in reversed(path.parents):
        plain(parent, directory=True)
    if exists:
        plain(path, directory=True)
    else:
        require(not os.path.lexists(path), "The owned destination must be fresh: " + str(path))
    return path


def digest(path, maximum):
    before = plain(path)
    require(before.st_size <= maximum, "File exceeds its byte budget: " + str(path))
    value, total = hashlib.sha256(), 0
    with path.open("rb", buffering=0) as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), "File identity changed.")
        while block := stream.read(CHUNK):
            total += len(block)
            require(total <= maximum, "File grew beyond its byte budget.")
            value.update(block)
        after = os.fstat(stream.fileno())
    final = plain(path)
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
            == (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns)
            and total == before.st_size, "File changed while reading.")
    return {"bytes": total, "sha256": value.hexdigest()}


def write_json(path, data):
    raw = (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    require(len(raw) <= MAX_JSON, "The diagnostic JSON exceeded its limit.")
    if os.path.lexists(path):
        plain(path)
    with path.open("wb") as stream:
        stream.write(raw)


def source_snapshot():
    names = (*SOURCE_FILES, Path(__file__).absolute().relative_to(PROJECT).as_posix())
    return {name: digest(PROJECT / name, 2 * CHUNK) for name in names}


def installer():
    path = PROJECT / "packaging/install_windows.py"
    spec = importlib.util.spec_from_file_location("public_owner_setup_verifier", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def error_details(error):
    return {"type": type(error).__name__, "message": str(error),
            "notes": list(getattr(error, "__notes__", ()))}


def attach(primary, secondary, phase):
    if primary is None:
        return secondary
    primary.add_note(phase + ": " + type(secondary).__name__ + ": " + str(secondary))
    return primary


def run_owned(command, cwd, evidence, name, seconds, overall_deadline, owner, *, input_bytes=b""):
    row = {"command": command, "cwd": str(cwd), "status": "NOT_STARTED",
           "pid": None, "returncode": None, "family_quiescent": False,
           "deadline_seconds": seconds, "stream_limit_bytes": MAX_LOG}
    record = evidence / (name + ".owner.json")
    write_json(record, row)
    process = None
    failure = None
    started = time.monotonic()
    environment = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "PIP_"))}
    environment.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
                       PYTHONNOUSERSITE="1", PIP_NO_INDEX="1", PIP_CONFIG_FILE=os.devnull)
    with ExitStack() as stack:
        incoming_path = evidence / (name + ".stdin")
        with incoming_path.open("xb") as written:
            written.write(input_bytes)
        incoming = stack.enter_context(incoming_path.open("rb"))
        stdout = stack.enter_context((evidence / (name + ".stdout.log")).open("xb", buffering=0))
        stderr = stack.enter_context((evidence / (name + ".stderr.log")).open("xb", buffering=0))
        try:
            require(started < overall_deadline, "The overall setup deadline expired.")
            process = owner.start_owned_process(command, cwd=cwd, env=environment,
                stdin_file=incoming, stdout=stdout, stderr=stderr)
            row.update(status="RUNNING", pid=process.pid)
            write_json(record, row)
            deadline = min(started + seconds, overall_deadline)
            while process.poll() is None:
                require(time.monotonic() < deadline, "The owned setup command exceeded its deadline.")
                require(max(os.fstat(stdout.fileno()).st_size, os.fstat(stderr.fileno()).st_size)
                        <= MAX_LOG, "The owned setup command exceeded its output budget.")
                time.sleep(.05)
            row["returncode"] = process.poll()
            require(row["returncode"] == 0, "The owned setup command returned " + str(row["returncode"]) + ".")
        except BaseException as error:
            failure = error
        finally:
            if process is not None:
                try:
                    settled = owner.stop_owned_process(process)
                    require(settled is True and getattr(process, "_carr_family_quiescent", False),
                            "The owned setup process family did not settle.")
                    row["family_quiescent"] = True
                except BaseException as error:
                    failure = attach(failure, error, "Owned process cleanup")
            try:
                require(max(os.fstat(stdout.fileno()).st_size, os.fstat(stderr.fileno()).st_size)
                        <= MAX_LOG, "The final setup output exceeded its budget.")
            except BaseException as error:
                failure = attach(failure, error, "Final output admission")
    row["elapsed_seconds"] = time.monotonic() - started
    row["status"] = "PASS" if failure is None and row["family_quiescent"] else "FAIL"
    try:
        row["stdout"] = digest(evidence / (name + ".stdout.log"), MAX_LOG)
        row["stderr"] = digest(evidence / (name + ".stderr.log"), MAX_LOG)
    except BaseException as error:
        failure = attach(failure, error, "Output retention")
        row["status"] = "FAIL"
    if failure is not None:
        row["error"] = error_details(failure)
    try:
        write_json(record, row)
    except BaseException as error:
        failure = attach(failure, error, "Ownership receipt retention")
    if failure is not None:
        raise failure
    return row


def copy_base(base, destination, raw, manifest, verifier, deadline):
    rows, total, expanded = [], len(raw), 0
    for name in sorted(manifest["files"]):
        path = base / name
        info = verifier._file_info(base, path)
        total += info.st_size
        require(total <= MAX_COPY, "The sealed copy exceeds its 2 GiB limit.")
        rows.append((name, info))
        if name.startswith("wheelhouse/") and name.endswith(".whl"):
            with verifier._snapshot_reader(base, path, info) as stream, zipfile.ZipFile(stream) as archive:
                infos = archive.infolist()
                require(len(infos) <= 50000, "A wheel inventory is oversized.")
                expanded += sum(item.file_size for item in infos)
                require(expanded <= MAX_WHEEL_EXPANDED, "The installed wheel expansion budget is exceeded.")
    required = total + expanded + 512 * CHUNK + 4 * MAX_LOG
    free = shutil.disk_usage(destination.parent).free
    require(free >= required, "Not enough space for the fresh copy, installed wheels and reserve.")
    destination.mkdir()
    for name, info in rows:
        require(time.monotonic() < deadline, "The setup copy deadline expired.")
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        value, size = hashlib.sha256(), 0
        with verifier._snapshot_reader(base, base / name, info) as incoming, target.open("xb") as output:
            while block := incoming.read(CHUNK):
                size += len(block)
                require(size <= info.st_size, "A sealed source file grew while copying.")
                output.write(block)
                value.update(block)
        require(size == info.st_size and value.hexdigest() == manifest["files"][name],
                "A copied file differs from the sealed source: " + name)
    with (destination / "bundle-manifest.json").open("xb") as stream:
        stream.write(raw)
    verifier.verify(destination, manifest_bytes=raw)
    return {"files": len(rows), "copy_bytes": total, "wheel_expanded_bytes": expanded,
            "free_bytes_before": free, "required_bytes": required,
            "volume": str(destination.anchor), "fresh_destination": str(destination)}


def qualify(args):
    require(os.name == "nt" and sys.version_info[:2] == (3, 11), "Use the public Windows Python 3.11 job.")
    require(re.fullmatch("[0-9a-f]{40}", args.source_commit)
            and re.fullmatch("[0-9a-f]{40}", args.source_tree), "Exact source identities are required.")
    base, work = local(args.base), local(args.work, exists=False)
    evidence = local(args.evidence, exists=False)
    require(all(not a.is_relative_to(b) and not b.is_relative_to(a)
                for a, b in ((base, work), (base, evidence), (work, evidence))),
            "Use separate base, fresh install and evidence directories.")
    evidence.mkdir()
    report = {"schema": 1, "status": "FAIL", "scope": "PUBLIC_ADVERTISED_SETUP_CMD",
              "source_commit": args.source_commit, "source_tree": args.source_tree,
              "microsoft_installer_ui": "NOT_RUN", "license_answer_supplied": False,
              "stdin": "One newline only; missing prerequisite must refuse.",
              "setup_owner": None, "installed_identity": None}
    failure = None
    raw = before = verifier = None
    deadline = time.monotonic() + TOTAL_SECONDS
    try:
        before = source_snapshot()
        report["source_before"] = before
        verifier = installer()
        raw = verifier._read_metadata(base, base / "bundle-manifest.json", verifier.MAX_MANIFEST)
        manifest = verifier._manifest(base, raw)
        require(manifest.get("source_commit") == args.source_commit
                and manifest.get("source_tree") == args.source_tree, "The base belongs to another source.")
        require(not manifest.get("bundled_native_runtime") and not manifest.get("bundled_audio_runtime")
                and not os.path.lexists(base / "native-runtime") and not os.path.lexists(base / ".venv"),
                "Use the unchanged transferable base without a supplemental runtime or installation.")
        required = ("Setup.cmd", "Install.cmd", "install_windows.py",
                    "tools/native-setup/setup_local_native.py", "runtime/python.exe")
        require(all(name in manifest["files"] for name in required), "The advertised setup closure is missing.")
        for original, shipped in (("packaging/Setup.cmd", "Setup.cmd"),
                ("packaging/Install.cmd", "Install.cmd"), ("packaging/install_windows.py", "install_windows.py"),
                ("packaging/setup_local_native.py", "tools/native-setup/setup_local_native.py")):
            require(before[original]["sha256"] == manifest["files"][shipped], "A shipped setup helper differs.")
        verifier.verify(base, manifest_bytes=raw)
        report["manifest_sha256"] = hashlib.sha256(raw).hexdigest()
        report["copy"] = copy_base(base, work, raw, manifest, verifier, deadline)
        owner = importlib.import_module("carr_library.audio.capture_process")
        job = importlib.import_module("carr_library.audio.windows_job")
        report["owner_origins"] = {}
        for module, name in ((owner, "capture_process.py"), (job, "windows_job.py")):
            selected = Path(module.__file__).resolve(strict=True)
            require(selected.is_relative_to(Path(sys.prefix).resolve(strict=True))
                    and "site-packages" in selected.parts,
                    "The public controller machinery is not in the workflow host environment.")
            actual = digest(selected, 2 * CHUNK)
            require(actual == before["src/carr_library/audio/" + name],
                    "The installed public controller machinery differs from this checkout.")
            report["owner_origins"][name] = {"path": str(selected), **actual}
        system = Path(os.environ["SystemRoot"]) / "System32"
        cmd = system / "cmd.exe"
        cmd_info = cmd.lstat()
        require(cmd.is_absolute() and stat.S_ISREG(cmd_info.st_mode) and not cmd.is_symlink()
                and not getattr(cmd_info, "st_file_attributes", 0) & 0x400,
                "The ordinary Windows command interpreter is missing.")
        report["setup_owner"] = run_owned([str(cmd), "/d", "/c", ".\\Setup.cmd", "--details"],
            work, evidence, "setup", SETUP_SECONDS, deadline, owner, input_bytes=b"\n")
        setup_output = (evidence / "setup.stdout.log").read_bytes().decode("utf-8")
        prerequisites = []
        for line in setup_output.splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if type(item) is dict and item.get("download") == "NOT_NEEDED":
                prerequisites.append(item)
        require(len(prerequisites) == 1 and prerequisites[0].get("application_installation") == "NOT_RUN"
                and prerequisites[0].get("prerequisite", {}).get("status") == "PASS",
                "The real Setup.cmd did not confirm the preinstalled registered prerequisite.")
        report["prerequisite"] = prerequisites[0]["prerequisite"]
        require((work / ".venv/.installation-complete").is_file(), "No fresh completed environment was installed.")
        tree = ast.parse((PROJECT / "scripts/ci_check.py").read_text(encoding="utf-8"))
        literals = [node.value for node in tree.body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == "INSTALLED_IDENTITY" for target in node.targets)]
        require(len(literals) == 1, "The existing installed byte verifier is missing or ambiguous.")
        code = ast.literal_eval(literals[0])
        require(type(code) is str and len(code) < 65536, "The installed verifier literal is invalid.")
        code += "\n" + IDENTITY
        executable = work / ".venv/Scripts/python.exe"
        report["identity_owner"] = run_owned([str(executable), "-I", "-B", "-X", "utf8", "-c", code,
            str(work), str(PROJECT), args.source_commit, args.source_tree],
            work, evidence, "identity", IDENTITY_SECONDS, deadline, owner)
        identity = json.loads((evidence / "identity.stdout.log").read_text(encoding="utf-8"))
        require(identity.get("status") == "PASS" and identity.get("source_commit") == args.source_commit
                and identity.get("source_tree") == args.source_tree, "The installed identity receipt differs.")
        report["installed_identity"] = identity
        verifier.verify(work, manifest_bytes=raw)
        require(verifier._read_metadata(work, work / "bundle-manifest.json", verifier.MAX_MANIFEST) == raw,
                "The installed copy manifest changed.")
        report["status"] = "PASS"
    except BaseException as error:
        failure = error
    finally:
        try:
            if verifier is not None and raw is not None:
                verifier.verify(base, manifest_bytes=raw)
                require(verifier._read_metadata(base, base / "bundle-manifest.json", verifier.MAX_MANIFEST) == raw,
                        "The transferable manifest changed.")
                require(not os.path.lexists(base / ".venv"), "The transferable base acquired an installation.")
                report["transfer_base_unchanged"] = True
            if before is not None:
                report["source_after"] = source_snapshot()
                require(report["source_after"] == before, "Public setup-control source changed.")
                report["source_unchanged"] = True
        except BaseException as error:
            failure = attach(failure, error, "Final source and transfer readback")
        if failure is not None:
            report["status"] = "FAIL"
            report["error"] = error_details(failure)
        try:
            write_json(evidence / "acceptance.json", report)
        except BaseException as error:
            failure = attach(failure, error, "Final acceptance retention")
    if failure is not None:
        raise failure
    print(json.dumps({"status": "PASS", "scope": report["scope"], "source_commit": args.source_commit,
        "source_tree": args.source_tree, "python_files_checked": report["installed_identity"]["python_files_checked"],
        "acceptance": str(evidence / "acceptance.json")}, sort_keys=True), flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "work", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--source-tree", required=True)
    return qualify(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
