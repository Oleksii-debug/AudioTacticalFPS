"""Data-only exact private dev4 failure inspection; never run payload or publish its text."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import shutil
import sys
import tempfile
import time
import zipfile

REPO = "Oleksii-debug/AudioTacticalFPS"
RELEASE = {"id":468405417,"tag":"resonance-owner-47209167675-1-4847fd8d","container_commit":"576c60ad86bae377cf5645908ad18e2c86aa72b8","asset_count":1}
ASSET = {"id":829233428,"name":"Dev4-Private-Run-Diagnostics.zip","bytes":1594613,"sha256":"2b39c759d5f99d1a3b080a7ad3fcc360749b97b34dde804d8bf75cf14ccfc3d1"}
PINS = {
 "carr-library/scripts/materialize_supplied_asr_inputs.py": "267df4222b79fc6e9e975a62bb308dc1348e3445",
 "carr-library/scripts/publish_owner_draft.py": "7abbd74f15771e593894add35c5b6873ea5d23b0",
 "carr-library/scripts/inspect_dev4_owner_metadata.py": "5bf7d1ba60e7fdbfc772112676713bceb186d7b6",
}
LIMIT = 256*1024**2
STAGE = "source"
STAGES = frozenset(("source","private_guard_before","download","inspect_archive",
    "private_guard_after","serialize_report","create_private_report","verify_private_report",
    "private_guard_final"))
SAFE_CODES = frozenset(("private_dev4_inspection_refused","draft_identity_changed",
    "remote_asset_identity","http_403","http_404","http_422","http_429","http_500",
    "http_502","http_503","http_504","asset_http_status","asset_content_length",
    "input_identity","input_deadline","materialized_identity","redirect_host",
    "redirect_limit","oversized_api_reply"))


def failure_summary(error):
    # Only locally defined labels and this public helper's line number may escape.
    line = 0
    trace = error.__traceback__
    while trace is not None:
        if trace.tb_frame.f_code.co_filename == __file__ and trace.tb_frame.f_code.co_name != "require":
            line = trace.tb_lineno
        trace = trace.tb_next
    kind = type(error).__name__
    if kind not in {"ValueError","KeyError","TypeError","FileNotFoundError","OSError",
                    "UnicodeDecodeError","JSONDecodeError","BadZipFile","Refused","DeliveryError"}:
        kind = "other_error"
    code = str(error)
    return {"status":"PRIVATE_DEV4_FAILURE_INSPECTION_FAILED",
            "stage":STAGE if STAGE in STAGES else "source",
            "error_kind":kind,"public_reader_source_line":line,
            "code":code if code in SAFE_CODES else "bounded_inspection_error"}


def require(value):
    if not value:
        raise ValueError("private_dev4_inspection_refused")


def load(root,relative,name):
    path = root/relative
    raw = path.read_bytes()
    require(hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest() == PINS[relative])
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def guard(api,publisher):
    value = api.get("/releases/"+str(RELEASE["id"]))
    publisher.draft_identity(value,RELEASE)
    require(len(value["assets"]) == 1 and value["assets"][0]["id"] == ASSET["id"])
    publisher.verify_asset(value["assets"][0],ASSET)
    api.hidden("/releases/"+str(RELEASE["id"]))
    publisher.draft_identity(api.get("/releases/"+str(RELEASE["id"])),RELEASE)


def bootstrap_inventory(value):
    """Project only the two original source identities into the private report."""
    require(type(value) is dict and type(value.get("candidate_settings")) is dict
            and type(value.get("files")) is list and type(value.get("archive_prefix")) is str)
    worker = value["candidate_settings"].get("worker")
    require(type(worker) is str and worker.endswith("/nvda_worker.py")
            and not PurePosixPath(worker).is_absolute() and ".." not in PurePosixPath(worker).parts
            and "\\" not in worker)
    bootstrap = str(PurePosixPath(worker).with_name("windows_runtime.py"))
    result = {}
    for role, relative in (("worker", worker), ("bootstrap", bootstrap)):
        name = value["archive_prefix"] + relative
        matches = [row for row in value["files"] if type(row) is dict and row.get("path") == name]
        require(len(matches) == 1)
        row = matches[0]
        require(type(row.get("bytes")) is int and 0 < row["bytes"] <= 1024**2
                and type(row.get("sha256")) is str and len(row["sha256"]) == 64
                and all(character in "0123456789abcdef" for character in row["sha256"]))
        result[role] = {"path": name, "bytes": row["bytes"], "sha256": row["sha256"]}
    return result


def inspect(path,base):
    selected = {}
    total = 0
    with zipfile.ZipFile(path) as archive:
        rows = archive.infolist()
        require(1 <= len(rows) <= 8193 and sum(row.file_size for row in rows) <= LIMIT)
        names = []
        for row in rows:
            name = base.ordinary_member(row)
            require(not row.is_dir() and row.file_size <= 64*1024**2
                    and name.casefold() not in {value.casefold() for value in names})
            names.append(name)
        require("diagnostic-inventory.json" in names)
        raw = archive.read("diagnostic-inventory.json")
        require(0 < len(raw) <= 16*1024**2)
        manifest = json.loads(raw)
        require(manifest["application_commit"] == "52d8e377992ac68c86cf598cdc3f69d15e66c726"
                and manifest["qualification_commit"] == "79b1c7f88bc6ee3e9706a5e98822401170f8ec2d")
        pins = manifest["files"]
        require(set(names) == set(pins) | {"diagnostic-inventory.json"})
        for name,pin in pins.items():
            row = archive.getinfo(name)
            require(row.file_size == pin["bytes"])
            with archive.open(row) as stream:
                require(hashlib.file_digest(stream,"sha256").hexdigest() == pin["sha256"])
            total += row.file_size
        excerpts = (
            ("control/private-native-consumer.log",10000),
            ("evidence/private-owner-driver.log",8000),
            ("evidence/consumer/stderr.log",12000),
            ("evidence/consumer/stdout.log",4000),
        )
        for name,maximum in excerpts:
            if name in pins:
                raw = archive.read(name)
                selected[name] = {"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),
                                  "tail":raw[-maximum:].decode("utf-8",errors="replace"),
                                  "truncated_to_tail":len(raw)>maximum}
        for name in ("evidence/consumer/owner.json","evidence/consumer/consumer.json",
                     "evidence/owner-firewall-cleanup.json","evidence/qualification.json"):
            if name not in pins:
                selected[name] = {"missing":True}
                continue
            require(pins[name]["bytes"] <= 16*1024**2)
            value = json.loads(archive.read(name))
            keys = ("status","phase","error_type","error","returncode","elapsed_seconds",
                    "completed_cases","observed_chunks","selected_profiles","worker_processes",
                    "worker_diagnostics","network_probes","outbound_negative_control",
                    "registered_profile_reopened","owned_processes_settled",
                    "created_rules","remaining_rules","original_profiles_restored","errors",
                    "workload_error_type")
            selected[name] = {key:value[key] for key in keys if key in value}
        for name,keys in (
            ("metadata/prepared.json",("status","addon","archive","moved","model_overlay","python_resource_version")),
            ("metadata/original-metadata.json",("candidate_settings",))):
            if name in pins:
                require(pins[name]["bytes"] <= 16*1024**2)
                value = json.loads(archive.read(name))
                selected[name] = {key:value[key] for key in keys if key in value}
                if name == "metadata/original-metadata.json":
                    selected[name]["original_bootstrap_inventory"] = bootstrap_inventory(value)
    return {"schema":"resonance-original-dev4-private-failure-inspection/1",
            "original_run":47209167675,"original_job":144621603629,
            "original_qualification":"79b1c7f88bc6ee3e9706a5e98822401170f8ec2d",
            "original_archive":ASSET,"verified_files":len(pins),"verified_uncompressed_bytes":total,
            "payload_execution":"NOT_RUN","selected":selected}


def main():
    global STAGE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualification-root",type=Path,required=True)
    parser.add_argument("--qualification-commit",required=True)
    args = parser.parse_args()
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:3] == (3,11,9)
            and os.environ.get("GITHUB_REPOSITORY") == REPO)
    root = args.qualification_root.resolve(strict=True)
    reader = load(root,"carr-library/scripts/materialize_supplied_asr_inputs.py","dev4_failure_input_reader")
    publisher = reader.tools(root,args.qualification_commit)
    own = Path(__file__).resolve(strict=True)
    require(own.read_bytes() == reader.git(root,"show",args.qualification_commit+":"+own.relative_to(root).as_posix()))
    base = load(root,"carr-library/scripts/inspect_dev4_owner_metadata.py","dev4_failure_archive_rules")
    token = os.environ.pop("GH_TOKEN",None)
    require(type(token) is str and len(token) >= 20)
    api = publisher.GitHub(REPO,token)
    with tempfile.TemporaryDirectory(prefix="private-dev4-failure-") as folder:
        STAGE = "private_guard_before"
        guard(api,publisher)
        STAGE = "download"
        item = reader.download(api,publisher,ASSET,Path(folder),time.monotonic()+180)
        STAGE = "inspect_archive"
        report = inspect(Path(item["path"]),base)
        STAGE = "private_guard_after"
        guard(api,publisher)
        require(reader.digest(Path(item["path"])) == ASSET["sha256"])
    STAGE = "serialize_report"
    body = json.dumps(report,ensure_ascii=True,sort_keys=True,indent=2)
    require(len(body.encode("utf-8")) <= 58000)
    STAGE = "create_private_report"
    state = publisher.publish(api,
        "52d8e377992ac68c86cf598cdc3f69d15e66c726", [],
        os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
        lambda value: None, application_repository=REPO)
    require(state["status"] == "PASS" and state["assets"] == [] and state["probe_only"] is False)
    STAGE = "verify_private_report"
    # Reuse the proven default-branch container and anonymous visibility probe.
    # Actual application and qualification identities remain in the report body.
    body_sha = base.append_private_body(api,publisher,state,report)
    again = api.get("/releases/"+str(state["id"]))
    publisher.draft_identity(again,state)
    require(again.get("assets") == [])
    STAGE = "private_guard_final"
    guard(api,publisher)
    print(json.dumps({"status":"PRIVATE_DEV4_FAILURE_INSPECTED","release_id":state["id"],
        "files_verified":report["verified_files"],"body_sha256":body_sha,
        "payload_execution":"NOT_RUN","original_diagnostic_release_unchanged":True}))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps(failure_summary(error)),file=sys.stderr)
        raise SystemExit(1) from None
