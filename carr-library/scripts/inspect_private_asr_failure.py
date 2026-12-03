"""Read one retained failure; disclose only exact messages in the public preparer."""
from __future__ import annotations
import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
APPLICATION = "52d8e377992ac68c86cf598cdc3f69d15e66c726"
FAILED_QUALIFICATION = "6bde4b2ae7bf27a0ba66c1bf864441d3292171bc"
READER = "267df4222b79fc6e9e975a62bb308dc1348e3445"
PREPARER = "a79f55191a5d2f6b99a3976e2168f7732f681359"
ADMITTED = {
    "release": {"id": 468128778, "tag": "resonance-owner-47165508573-1-d0054e9c",
                "container_commit": "576c60ad86bae377cf5645908ad18e2c86aa72b8", "asset_count": 1},
    "files": {"diagnostics": {"id": 828341656, "name": "ASR-Private-Run-Diagnostics.zip",
              "bytes": 11487, "sha256": "bb4485aaeaae200a15979824784c7f904bf4f806d5e02fc28b6da75fe7511919"}},
}
LOG = "control/private-preparation-controller.log"
MAXIMUM = 16 * 1024**2


def require(value, code):
    if not value:
        raise ValueError(code)


def git(root, *arguments):
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "absolute_git")
    return subprocess.check_output([str(Path(executable).resolve(strict=True)), "--no-replace-objects",
        "-C", str(root), *arguments], timeout=20, stderr=subprocess.PIPE)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def source(root, commit):
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "commit")
    require(git(root, "rev-parse", "HEAD").decode().strip() == commit, "head")
    git(root, "diff", "--exit-code", "HEAD", "--")
    paths = {Path(__file__).resolve(strict=True).relative_to(root).as_posix(): None,
        "carr-library/scripts/materialize_supplied_asr_inputs.py": READER,
        "carr-library/scripts/prepare_supplied_asr_owner_pack.py": PREPARER}
    records = {}
    for relative, expected in paths.items():
        raw = (root / relative).read_bytes()
        require(raw == git(root, "show", commit + ":" + relative), "source_bytes")
        require(expected is None or blob(raw) == expected, "source_pin")
        records[relative] = hashlib.sha256(raw).hexdigest()
    return records


def private_log(archive_path):
    with zipfile.ZipFile(archive_path) as archive:
        rows = archive.infolist()
        require(0 < len(rows) <= 256 and sum(row.file_size for row in rows) <= MAXIMUM, "archive_bounds")
        names = set()
        for row in rows:
            name, path = row.filename, PurePosixPath(row.filename)
            require(not row.is_dir() and name == path.as_posix() and not path.is_absolute()
                and "\\" not in name and ":" not in name and "\0" not in name
                and all(part not in ("", ".", "..") for part in path.parts), "ordinary_member")
            require(not row.flag_bits & 1 and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG),
                "ordinary_member")
            require(name not in names, "duplicate_member")
            names.add(name)
        require("diagnostic-inventory.json" in names and LOG in names, "required_members")
        inventory = json.loads(archive.read("diagnostic-inventory.json"))
        require(inventory.get("schema") == 1 and inventory.get("application_commit") == APPLICATION
            and inventory.get("qualification_commit") == FAILED_QUALIFICATION, "original_source_binding")
        files = inventory["files"]
        require(type(files) is dict and names == set(files) | {"diagnostic-inventory.json"}, "complete_inventory")
        for name, pin in files.items():
            require(type(pin) is dict and set(pin) == {"bytes", "sha256"}
                and type(pin["bytes"]) is int and 0 <= pin["bytes"] <= MAXIMUM
                and type(pin["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", pin["sha256"]), "member_pin")
            raw = archive.read(name)
            require(len(raw) == pin["bytes"] and hashlib.sha256(raw).hexdigest() == pin["sha256"], "member_identity")
        raw = archive.read(LOG)
        return raw, {"members": len(rows), "expanded_bytes": sum(row.file_size for row in rows),
            "log_bytes": len(raw), "log_sha256": hashlib.sha256(raw).hexdigest(),
            "inventory_sha256": hashlib.sha256(archive.read("diagnostic-inventory.json")).hexdigest()}


def classify(raw, preparer_source):
    parsed = ast.parse(preparer_source)
    public_messages = {node.args[1].value for node in ast.walk(parsed)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "require"
        and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)
        and isinstance(node.args[1].value, str)}
    public_functions = {node.name for node in ast.walk(parsed) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    public_line_count = len(preparer_source.splitlines())
    lines = [line.strip() for line in raw.decode("utf-8-sig").splitlines() if line.strip()]
    result = {"classification": "PRIVATE_DETAILS_SUPPRESSED", "exception_type": "UNOBSERVED",
              "public_source_message": None, "public_helper_frames": []}
    for line in lines:
        match = re.fullmatch(r'File ".*[\\/]prepare_supplied_asr_owner_pack\.py", line ([0-9]+), in ([A-Za-z_][A-Za-z0-9_]*)', line)
        if match and match.group(2) in public_functions and 1 <= int(match.group(1)) <= public_line_count:
            result["public_helper_frames"].append({"line": int(match.group(1)), "function": match.group(2)})
    require(len(result["public_helper_frames"]) <= 32, "frame_bound")
    if lines:
        match = re.fullmatch(r"(ValueError|RuntimeError|FileNotFoundError|ModuleNotFoundError|ImportError|TypeError|KeyError|AssertionError|PermissionError):(?: (.*))?", lines[-1])
        if match:
            result["exception_type"] = match.group(1)
            if match.group(1) == "ValueError" and match.group(2) in public_messages:
                result.update(classification="EXACT_PUBLIC_REQUIRE_MESSAGE", public_source_message=match.group(2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
        and sys.flags.isolated and sys.dont_write_bytecode, "isolated_host")
    require(os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "repository_scope")
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    require(type(token) is str and len(token) >= 20, "token")
    root = args.qualification_root.resolve(strict=True)
    before = source(root, args.qualification_commit)
    path = root / "carr-library/scripts/materialize_supplied_asr_inputs.py"
    spec = importlib.util.spec_from_file_location("reviewed_asr_diagnostic_reader", path)
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    publisher = reader.tools(root, args.qualification_commit)
    api = publisher.GitHub(REPOSITORY, token)
    with tempfile.TemporaryDirectory(prefix="resonance-private-asr-inspect-") as directory:
        reader.guard(api, publisher, ADMITTED)
        row = reader.download(api, publisher, ADMITTED["files"]["diagnostics"], Path(directory),
                              time.monotonic() + 120)
        reader.guard(api, publisher, ADMITTED)
        raw, inventory = private_log(Path(row["path"]))
        observed = classify(raw, (root / "carr-library/scripts/prepare_supplied_asr_owner_pack.py").read_bytes())
    require(source(root, args.qualification_commit) == before, "source_changed")
    report = {"schema": 1, "status": "EXACT_PRIVATE_ARCHIVE_INSPECTED",
        "application_commit": APPLICATION, "original_qualification": FAILED_QUALIFICATION,
        "run_id": 47165508573, "job_id": 144464379998,
        "archive_sha256": ADMITTED["files"]["diagnostics"]["sha256"],
        "private_payload_execution": "NOT_RUN", "private_bytes_published": False, **inventory, **observed}
    print("PRIVATE_ASR_FAILURE_SAFE_JSON " + json.dumps(report, sort_keys=True, ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print('{"status":"PRIVATE_DIAGNOSTIC_INSPECTOR_FAILED"}', file=sys.stderr)
        raise SystemExit(1)
