"""Read all five exact successor Setup assets for data-only final handoff.

Original materializer, draft/asset guards and streaming downloader stay intact.
A shared 900-second active deadline excludes only completed measured server waits.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time

APPLICATION = "48f08eea2b57d42e83d45493fda24c9df9db3898"
TREE = "9cc9e4fdd5bf4fc45bc0c988042891531b76edeb"
REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
MAX_WAIT_SECONDS = 3605
PINS = {
    "carr-library/scripts/read_successor_setup_owner_assets.py": "0d5ab3e1ff1d2fb16c3f1d534c000133168a2255",
    "carr-library/scripts/read_setup_asset_bytes.py": "267df4222b79fc6e9e975a62bb308dc1348e3445",
    "carr-library/scripts/publish_owner_draft.py": "7abbd74f15771e593894add35c5b6873ea5d23b0",
    "carr-library/scripts/observe_owner_publisher.py": "2b42f92e6ce47808215ae489dc9aacddb8a35f2e",
    "carr-library/scripts/wait_owner_publisher.py": "f1bb4ff8b29dcf924e2ffb1d7127102037ca64cf",
    "carr-library/packaging/successor-setup-nvda-owner-inputs.json": "3c9ec5d44b897ab9774038d5fb6f934e24a75c5a",
}
EXTRA_ASSETS = {
    "sources": {
        "id": 832208899,
        "name": "Resonance-Sources-48f08eea2b57-setup-dff6ebaf23b7.zip",
        "bytes": 329317432,
        "sha256": "50499359bcd1f4216e6aff373d4faf44b018b8c4f72f0e11994dae4b4f745b58"
    },
    "guide_uk": {
        "id": 832209588,
        "name": "START_SETUP_UK.txt",
        "bytes": 998,
        "sha256": "d905e7ee09287b3d364867f670bba83406984979777fbd909f409014f9d74a40"
    },
    "guide_en": {
        "id": 832209753,
        "name": "START_SETUP_EN.txt",
        "bytes": 659,
        "sha256": "7e65729285ed1c447c3cceb4b196ae425d31af9a7b373a57f2f69a598699c1a3"
    }
}
STAGE = "START"


def require(value, code):
    if not value:
        raise ValueError(code)


def finite(value):
    require(type(value) in (int, float) and math.isfinite(value) and value >= 0,
            "setup_wait_deadline_number")
    return float(value)


class ServerWaitDeadline:
    """The two numeric operations used by the unchanged streaming downloader."""
    def __init__(self, original_deadline, report):
        self.original_deadline = finite(original_deadline)
        require(type(report) is dict, "setup_wait_deadline_report")
        self.report = report
        self.initial_wait = self._total()
        self.last_wait = self.initial_wait

    def _total(self):
        total = finite(self.report.get("cumulative_wait_seconds"))
        require(total <= MAX_WAIT_SECONDS, "setup_wait_deadline_bound")
        return total

    def _value(self):
        total = self._total()
        require(total >= self.last_wait, "setup_wait_deadline_regression")
        self.last_wait = total
        return self.original_deadline + total - self.initial_wait

    def __gt__(self, current):
        return self._value() > finite(current)

    def __sub__(self, current):
        return self._value() - finite(current)


def safe_error(error, publisher):
    name = type(error).__name__
    if name not in {"DeliveryError", "ValueError", "OSError", "TimeoutError",
                    "HTTPException", "SSLError", "RuntimeError", "KeyboardInterrupt",
                    "SystemExit"}:
        name = "Exception"
    code = str(error) if isinstance(error, publisher.DeliveryError) else None
    return {"error_type": name, "bounded_error_code":
            code if code and re.fullmatch("[a-z0-9_]{1,80}", code) else None}


def source_records(root, commit):
    root = root.resolve(strict=True)
    require(re.fullmatch("[0-9a-f]{40}", commit), "qualification_commit")
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "absolute_git")
    def git(*args):
        return subprocess.check_output([str(Path(executable).resolve(strict=True)),
            "--no-replace-objects", "-C", str(root), *args], timeout=30)
    require(git("rev-parse", "HEAD").decode().strip() == commit, "qualification_head")
    git("diff", "--exit-code", "HEAD", "--")
    own = Path(__file__).resolve(strict=True)
    require(own.is_relative_to(root), "setup_wait_origin")
    records = {}
    for relative in [own.relative_to(root).as_posix(), *PINS]:
        path = root / relative
        for parent in path.parents:
            info = parent.lstat()
            require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0) & 0x400,
                    "setup_wait_source_parent")
            if parent == root:
                break
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and not path.is_symlink()
                and info.st_nlink == 1 and not getattr(info, "st_file_attributes", 0) & 0x400,
                "ordinary_setup_wait_source")
        raw = path.read_bytes()
        require(raw == git("show", commit + ":" + relative), "committed_setup_wait_source")
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        require(relative not in PINS or blob == PINS[relative], "setup_wait_pinned_source")
        records[relative] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                             "git_blob": blob}
    return records


def loaded(root, relative, name):
    spec = importlib.util.spec_from_file_location(name, root / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def finalization_contract(original, raw):
    admitted, contract_sha = original.contract(raw)
    require(set(admitted["files"]) == {"setup", "qualification"}
            and admitted["release"]["asset_count"] == 5, "finalization_original_pair")
    files = {key: dict(row) for key, row in admitted["files"].items()}
    for key, row in EXTRA_ASSETS.items():
        require(key not in files and row["id"] not in {item["id"] for item in files.values()}
                and row["name"].casefold() not in {item["name"].casefold() for item in files.values()},
                "finalization_asset_identity_collision")
        files[key] = dict(row)
    require(len(files) == 5, "finalization_complete_five")
    return {**admitted, "release": dict(admitted["release"]), "files": files}, contract_sha


def transfer(reader, publisher, waiting, observer, admitted, token, output, report, changed,
             set_stage, *, clock=time):
    with waiting.rate_waiting_publisher(publisher, observer, report, changed):
        api = publisher.GitHub(REPOSITORY, token)
        set_stage("PRIVATE_RELEASE")
        reader.guard(api, publisher, admitted)
        # Snapshot AFTER the first guard. Its completed wait cannot be credited twice.
        deadline = ServerWaitDeadline(clock.monotonic() + 900, report)
        rows = {}
        for key in ("setup", "qualification", "sources", "guide_uk", "guide_en"):
            set_stage(key.upper())
            reader.guard(api, publisher, admitted)
            rows[key] = reader.download(api, publisher, admitted["files"][key], output, deadline)
            reader.guard(api, publisher, admitted)
        return rows


def main():
    global STAGE
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--observation", type=Path, required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode,
            "native_isolated_reader")
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "repository_scope")
    STAGE = "SOURCE"
    root = args.qualification_root.resolve(strict=True)
    before = source_records(root, args.qualification_commit)
    original = loaded(root, "carr-library/scripts/read_successor_setup_owner_assets.py",
                      "_setup_successor_materializer")
    require(original.APPLICATION == APPLICATION and original.TREE == TREE
            and original.REPOSITORY == REPOSITORY and original.SECONDS == 900,
            "original_setup_materializer_scope")
    reader, publisher = original.committed_tools(root, args.qualification_commit)
    observer = loaded(root, "carr-library/scripts/observe_owner_publisher.py", "_setup_numeric_observer")
    waiting = loaded(root, "carr-library/scripts/wait_owner_publisher.py", "_setup_server_wait")
    require(waiting.MAX_CUMULATIVE_WAIT_SECONDS == MAX_WAIT_SECONDS, "reviewed_wait_bound")
    root = reader.ordinary(root).resolve(strict=True)
    STAGE = "CONTRACT"
    admitted, contract_sha = finalization_contract(original, (root / original.CONTRACT).read_bytes())
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    require(type(token) is str and len(token) >= 20, "token_missing")
    output, receipt = reader.ordinary(args.output, False), reader.ordinary(args.receipt, False)
    observation = reader.ordinary(args.observation, False)
    require(not os.path.lexists(output) and not os.path.lexists(receipt)
            and output.parent.is_dir() and receipt.parent.is_dir()
            and not output.is_relative_to(root) and not root.is_relative_to(output),
            "exclusive_materialization")
    require(not os.path.lexists(observation) and observation.parent.is_dir()
            and observation != receipt and not observation.is_relative_to(output)
            and not observation.is_relative_to(root), "new_setup_observation")
    require(shutil.disk_usage(output.parent).free >=
            sum(row["bytes"] for row in admitted["files"].values()) + 128 * 1024**2,
            "asset_capacity")
    output.mkdir()
    report = {"schema": "resonance-successor-setup-finalization-input-observation/1", "status": "RUNNING",
        "application_commit": APPLICATION, "application_tree": TREE,
        "qualification_commit": args.qualification_commit, "contract_sha256": contract_sha,
        "source_before": before, "records": [], "waits": [], "response_bodies_retained": False,
        "selected_asset_count": 5, "original_contract_asset_count": 2,
        "source_pinned_extra_assets": {key: dict(row) for key, row in EXTRA_ASSETS.items()},
        "original_materializer_changed": False, "original_downloader_changed": False,
        "genuine_visibility_guards_changed": False, "active_transfer_seconds": 900,
        "first_attempt_cause": "UNOBSERVED"}
    original_class = publisher.GitHub
    def set_stage(value):
        global STAGE
        STAGE = value
        report["stage"] = value
    with observation.open("x", encoding="utf-8", newline="\n") as stream:
        def changed():
            stream.seek(0)
            json.dump(report, stream, ensure_ascii=True, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
            stream.truncate()
            stream.flush()
            os.fsync(stream.fileno())
        changed()
        try:
            rows = transfer(reader, publisher, waiting, observer, admitted, token, output,
                            report, changed, set_stage)
            STAGE = "FINAL_IDENTITIES"
            original.committed_tools(root, args.qualification_commit)
            current, current_sha = finalization_contract(original, (root / original.CONTRACT).read_bytes())
            require(current_sha == contract_sha and current == admitted, "contract_changed")
            result = {"schema": 1, "status": "PASS", "repository": REPOSITORY,
                "application_commit": APPLICATION, "application_tree": TREE,
                "qualification_commit": args.qualification_commit, "contract_sha256": contract_sha,
                "release": admitted["release"], "inputs": rows,
                "purpose": "successor-setup-native-finalization", "selected_asset_count": 5,
                "original_contract_asset_count": 2,
                "source_pinned_extra_assets": {key: dict(row) for key, row in EXTRA_ASSETS.items()},
                "anonymous_draft_asset_denial": "PASS", "setup_execution": "NOT_RUN"}
            STAGE = "RECEIPT"
            with receipt.open("xb") as outgoing:
                outgoing.write((json.dumps(result, ensure_ascii=True, sort_keys=True, indent=2)
                                + "\n").encode("ascii"))
                outgoing.flush()
                os.fsync(outgoing.fileno())
            report["status"] = "PASS_EXACT_PRIVATE_SETUP_FINALIZATION_INPUTS_WITH_SERVER_WAIT"
        except BaseException as error:
            report["status"] = "FAIL_EXACT_PRIVATE_SETUP_FINALIZATION_INPUTS_WITH_SERVER_WAIT"
            report.update(safe_error(error, publisher))
            raise
        finally:
            report["stage"] = STAGE
            report["publisher_class_restored"] = publisher.GitHub is original_class
            try:
                report["source_after"] = source_records(root, args.qualification_commit)
                require(report["source_after"] == before and report["publisher_class_restored"],
                        "setup_wait_source_restoration")
            except BaseException as error:
                report["status"] = "FAIL_EXACT_PRIVATE_SETUP_FINALIZATION_INPUTS_WITH_SERVER_WAIT"
                report["restoration_error_type"] = type(error).__name__
                changed()
                raise
            changed()
            print(json.dumps({"status": report["status"], "stage": STAGE,
                "requests": len(report["records"]), "waits": len(report["waits"]),
                "waited_seconds": report.get("cumulative_wait_seconds", 0),
                "bounded_error_code": report.get("bounded_error_code")}, sort_keys=True))
    print('{"status":"EXACT_PRIVATE_SETUP_FINALIZATION_INPUTS_MATERIALIZED","assets":5,"setup_execution":"NOT_RUN"}')


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:
        name = type(error).__name__
        if name not in {"ValueError", "OSError", "TimeoutError", "RuntimeError",
                        "KeyboardInterrupt", "SystemExit"}:
            name = "Exception"
        print(json.dumps({"status": "EXACT_PRIVATE_SETUP_FINALIZATION_INPUTS_MATERIALIZATION_FAILED",
                          "stage": STAGE, "error_type": name}, sort_keys=True), file=sys.stderr)
        raise SystemExit(1)
