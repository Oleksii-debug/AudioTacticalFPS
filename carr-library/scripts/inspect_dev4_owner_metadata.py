"""Inspect two exact protected dev4 metadata archives without payload execution."""
from __future__ import annotations

import argparse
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
INPUT_APPLICATION = "47616c6d0940060fe7286db22a475fbfc279778b"
READER = "267df4222b79fc6e9e975a62bb308dc1348e3445"
PUBLISHER = "7abbd74f15771e593894add35c5b6873ea5d23b0"
INPUT_RECEIPT = "9aaaef6a5b255cb6a2d31d1993f970f641c9dffd"
ADMITTED = {
    "release": {
        "id": 468084801,
        "tag": "resonance-owner-47149326853-2-d7b02d88",
        "container_commit": "576c60ad86bae377cf5645908ad18e2c86aa72b8",
        "asset_count": 8
    },
    "files": {
        "tools": {
            "id": 828200227,
            "name": "dordiai-core-0.13.1-dev.4-backup-tools.zip",
            "bytes": 12649,
            "sha256": "ae2c21383c23ef8884d7c0cad8b9684327aaae0d9635cca3134c992408b799fb"
        },
        "integration": {
            "id": 828198570,
            "name": "dordiai-private-current-integration-cd179.zip",
            "bytes": 2090220,
            "sha256": "f75a0e69579d6537f7f03607c27659e902abd5f0b8558b9dd41e0e68929ce032"
        }
    }
}
MAX_FILES = 4096
MAX_EXPANDED = 128 * 1024**2
MAX_MEMBER = 32 * 1024**2
MAX_REPORT = 16 * 1024**2
MAX_FACTS = 2048
MAX_BODY = 60000
SECONDS = 300
STAGE = "source"
INTERESTING_FIELD = re.compile(r"(?:python|runtime|worker|executable|launcher|entry.?point|catalog|model|engine|voice|platform|architecture|version|language|profile|optional)", re.I)
INTERESTING_PATH = re.compile(r"(?:^|[\\/])python(?:w)?\.exe$|python3?14[^\\/]*\.dll$|(?:^|[\\/])(?:runtime|local-model|model|voices|catalog|manifest|config)[^\\/]*\.(?:json|ini|toml|cfg)$|(?:worker|launcher)[^\\/]*\.(?:py|exe|json)$", re.I)
VERSION = re.compile(r"(?<![0-9])3\.14\.[0-9]+(?:[a-z]+[0-9]*)?(?![0-9])")
SENSITIVE = re.compile(r"(?:token|password|secret|authorization|signature|signed.?url|download.?url|workspace_path|transfer)", re.I)


class Refused(Exception):
    pass


def require(value, code):
    if not value:
        raise Refused(code)


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("ascii")


def save(path, value):
    raw = encoded(value)
    require(0 < len(raw) <= MAX_REPORT, "report_bound")
    with path.open("xb") as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())
    return hashlib.sha256(raw).hexdigest()


def git(root, *arguments):
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "absolute_git")
    return subprocess.check_output([str(Path(executable).resolve(strict=True)), "--no-replace-objects",
        "-C", str(root), *arguments], timeout=20, stderr=subprocess.DEVNULL)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def source(root, commit):
    require(re.fullmatch(r"[0-9a-f]{40}", commit) is not None, "qualification_commit")
    require(git(root, "rev-parse", "HEAD").decode().strip() == commit, "qualification_head")
    git(root, "diff", "--exit-code", "HEAD", "--")
    own = Path(__file__).resolve(strict=True)
    require(own.is_relative_to(root), "source_root")
    paths = {own.relative_to(root).as_posix(): None,
        "carr-library/scripts/materialize_supplied_asr_inputs.py": READER,
        "carr-library/scripts/publish_owner_draft.py": PUBLISHER}
    records = {}
    for relative, expected in paths.items():
        raw = (root / relative).read_bytes()
        require(raw == git(root, "show", commit + ":" + relative), "source_bytes")
        require(expected is None or blob(raw) == expected, "source_pin")
        records[relative] = hashlib.sha256(raw).hexdigest()
    return records


def ordinary_member(row):
    name, path = row.filename, PurePosixPath(row.filename.rstrip("/"))
    require(name and row.orig_filename == name and path.parts and str(path) != "." and not path.is_absolute()
            and "\\" not in name and ":" not in name and "\0" not in name
            and all(part not in ("", ".", "..") and part == part.rstrip(" .") for part in path.parts)
            and name == path.as_posix() + ("/" if row.is_dir() else ""), "ordinary_member")
    kind = stat.S_IFMT(row.external_attr >> 16)
    require(not row.flag_bits & 1 and kind in (0, stat.S_IFREG, stat.S_IFDIR), "ordinary_member_type")
    require((not row.is_dir() and kind != stat.S_IFDIR) or
            (row.is_dir() and kind != stat.S_IFREG and row.file_size == 0), "member_kind")
    return path.as_posix()


def json_facts(value, member, archive_key, facts, counters):
    pending = [("$", value, 0)]
    while pending:
        pointer, item, depth = pending.pop()
        counters["nodes"] += 1
        require(counters["nodes"] <= 1000000 and depth <= 64, "metadata_json_bounds")
        if isinstance(item, dict):
            for key, child in reversed(list(item.items())):
                require(type(key) is str, "json_key")
                if SENSITIVE.search(key):
                    continue
                location = pointer + "/" + key.replace("~", "~0").replace("/", "~1")
                is_scalar = child is None or type(child) in (str, int, float, bool)
                key_match = INTERESTING_PATH.search(key) or ("/" not in key and "\\" not in key
                    and INTERESTING_FIELD.search(key))
                path_match = type(child) is str and INTERESTING_PATH.search(child)
                if is_scalar and (key_match or path_match):
                    raw = json.dumps(child, ensure_ascii=True, allow_nan=False)
                    if len(raw) <= 2048 and not (type(child) is str and
                            ("://" in child or "\r" in child or "\n" in child)):
                        if len(facts) < MAX_FACTS:
                            facts.append({"archive": archive_key, "member": member,
                                          "field": location, "value": child})
                        else:
                            counters["facts_omitted"] += 1
                pending.append((location, child, depth + 1))
        elif isinstance(item, list):
            for index in range(len(item) - 1, -1, -1):
                pending.append((pointer + "/" + str(index), item[index], depth + 1))


def inspect(path, archive_key, deadline):
    records, documents, facts, versions = [], [], [], []
    counters = {"nodes": 0, "facts_omitted": 0}
    names = set()
    with zipfile.ZipFile(path) as archive:
        rows = archive.infolist()
        require(0 < len(rows) <= MAX_FILES and
                sum(row.file_size for row in rows) <= MAX_EXPANDED, "archive_bounds")
        for row in rows:
            require(time.monotonic() < deadline, "inspection_deadline")
            name = ordinary_member(row)
            require(name.casefold() not in names, "duplicate_member")
            names.add(name.casefold())
            require(0 <= row.file_size <= MAX_MEMBER, "member_bound")
            if row.is_dir():
                continue
            raw = archive.read(row)
            require(len(raw) == row.file_size, "member_bytes")
            pin = {"path": row.filename, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            records.append(pin)
            suffix = PurePosixPath(row.filename).suffix.lower()
            if suffix not in (".json", ".toml", ".ini", ".cfg", ".txt", ".md"):
                continue
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                continue
            for match in VERSION.finditer(text):
                if len(versions) < 256:
                    versions.append({"archive": archive_key, "member": row.filename,
                                     "version": match.group(0),
                                     "line": text.count("\n", 0, match.start()) + 1,
                                     "classification": "METADATA_STRING_ONLY"})
            if suffix == ".json":
                value = json.loads(text)
                keys = sorted(value)[:64] if type(value) is dict else []
                documents.append({"path": row.filename, "bytes": len(raw), "sha256": pin["sha256"],
                                  "root_type": type(value).__name__, "top_keys": keys})
                json_facts(value, row.filename, archive_key, facts, counters)
    return {"archive": archive_key, "member_count": len(rows), "files": records,
            "expanded_bytes": sum(row.file_size for row in rows),
            "member_inventory_sha256": hashlib.sha256(encoded(records)).hexdigest(),
            "json_documents": documents, "facts": facts, "python_version_candidates": versions,
            "metadata_nodes": counters["nodes"], "facts_omitted": counters["facts_omitted"],
            "archive_members_executed": False, "archive_members_extracted": False}


def body_projection(report, report_sha):
    result = {key: report[key] for key in ("schema", "status", "application_commit",
        "input_application_commit", "qualification_commit", "input_provenance", "payload_execution")}
    result["report_sha256"] = report_sha
    result["archives"] = [{key: archive[key] for key in
        ("archive", "member_count", "expanded_bytes", "member_inventory_sha256", "facts_omitted")}
        for archive in report["archives"]]
    result["python_version_candidates"] = [row for archive in report["archives"]
        for row in archive["python_version_candidates"]][:64]
    result["facts"] = []
    candidates = [row for archive in report["archives"] for row in archive["facts"]]
    candidates.sort(key=lambda row: (0 if "python" in row["field"].casefold() or
        (type(row["value"]) is str and "python" in row["value"].casefold()) else
        1 if re.search(r"worker|launcher|executable|entry.?point", row["field"], re.I) else 2,
        row["archive"], row["member"], row["field"]))
    for row in candidates:
        result["facts"].append(row)
        if len(encoded(result)) > 50000:
            result["facts"].pop()
            break
    result["facts_projected"] = len(result["facts"])
    result["facts_available"] = len(candidates)
    require(len(encoded(result)) < 55000, "body_projection_bound")
    return result


def append_private_body(api, publisher, state, projection):
    suffix = "/releases/" + str(state["id"])
    before = api.get(suffix)
    publisher.draft_identity(before, state)
    expected_assets = {row["id"] for row in state["assets"]}
    require({row.get("id") for row in before["assets"]} == expected_assets, "private_asset_set")
    api.hidden(suffix)
    body = encoded({"owner_handoff_notice": before["body"], "private_dev4_metadata": projection}).decode("ascii")
    require(len(body.encode("utf-8")) <= MAX_BODY, "private_body_bound")
    patch = {"tag_name": state["tag"], "target_commitish": state["container_commit"],
             "name": "Resonance dev4 private metadata inspection", "body": body,
             "draft": True, "prerelease": True, "make_latest": "false",
             "generate_release_notes": False}
    reply = api.request("PATCH", api.base + suffix, body=patch)
    for value in (reply, api.get(suffix)):
        publisher.draft_identity(value, state)
        require(value.get("body") == body and value.get("name") == patch["name"]
                and {row.get("id") for row in value["assets"]} == expected_assets,
                "private_projection_changed")
    api.hidden(suffix)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def main():
    global STAGE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.dont_write_bytecode, "isolated_host")
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "repository_scope")
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("SSLKEYLOGFILE", None)
    require(type(token) is str and len(token) >= 20, "token")
    run, attempt = os.environ.get("GITHUB_RUN_ID", ""), os.environ.get("GITHUB_RUN_ATTEMPT", "")
    require(run.isdigit() and attempt.isdigit(), "run_identity")
    root = args.qualification_root.resolve(strict=True)
    before = source(root, args.qualification_commit)
    spec = importlib.util.spec_from_file_location("reviewed_dev4_private_reader",
        root / "carr-library/scripts/materialize_supplied_asr_inputs.py")
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    publisher = reader.tools(root, args.qualification_commit)
    api = publisher.GitHub(REPOSITORY, token)
    with tempfile.TemporaryDirectory(prefix="resonance-dev4-metadata-") as directory:
        work = Path(directory)
        require(shutil.disk_usage(work).free >= MAX_EXPANDED + 64 * 1024**2, "metadata_capacity")
        deadline = time.monotonic() + SECONDS
        materialized, observations = {}, []
        reader.guard(api, publisher, ADMITTED)
        for key, row in ADMITTED["files"].items():
            STAGE = "acquire_" + key
            reader.guard(api, publisher, ADMITTED)
            materialized[key] = reader.download(api, publisher, row, work, deadline)
            reader.guard(api, publisher, ADMITTED)
            STAGE = "inspect_" + key
            observations.append(inspect(Path(materialized[key]["path"]), key, deadline))
        require(source(root, args.qualification_commit) == before, "source_changed")
        report = {"schema": 1, "status": "EXACT_PRIVATE_DEV4_METADATA_INSPECTED",
                  "application_commit": APPLICATION, "input_application_commit": INPUT_APPLICATION,
                  "qualification_commit": args.qualification_commit,
                  "input_provenance": {"receipt": INPUT_RECEIPT, "release": ADMITTED["release"],
                                       "assets": ADMITTED["files"]},
                  "source_sha256": before, "archives": observations,
                  "payload_execution": "NOT_RUN", "full_addon_acquisition": "NOT_RUN",
                  "private_payload_published": False}
        report_path = work / "Dev4-Metadata-Inspection.json"
        report_sha = save(report_path, report)
        manifest_path = work / "inspection-manifest.json"
        save(manifest_path, {"schema": 1, "application_commit": APPLICATION,
            "files": [{"file": report_path.name, "name": report_path.name,
                       "bytes": report_path.stat().st_size, "sha256": report_sha}]})
        files = publisher.read_manifest(work, manifest_path, APPLICATION)
        STAGE = "publish_private_metadata"
        with (work / "private-publication-receipt.json").open("x", encoding="utf-8") as receipt:
            def progress(value):
                receipt.seek(0)
                json.dump(value, receipt, sort_keys=True, indent=2)
                receipt.write("\n")
                receipt.truncate()
                receipt.flush()
                os.fsync(receipt.fileno())
            state = publisher.publish(api, APPLICATION, files, run, attempt, progress,
                                      application_repository=REPOSITORY)
            require(state["status"] == "PASS" and len(state["assets"]) == 1, "private_report_delivery")
            STAGE = "private_metadata_projection"
            projection = body_projection(report, report_sha)
            body_sha = append_private_body(api, publisher, state, projection)
            state["inspection_body_sha256"] = body_sha
            progress(state)
        require(source(root, args.qualification_commit) == before, "final_source_changed")
        print(json.dumps({"status": "PRIVATE_DEV4_METADATA_INSPECTED",
            "input_archives": 2, "input_bytes": sum(row["bytes"] for row in ADMITTED["files"].values()),
            "archive_members": sum(item["member_count"] for item in observations),
            "metadata_report_sha256": report_sha, "private_body_sha256": body_sha,
            "private_release_id": state["id"], "private_assets": 1,
            "payload_execution": "NOT_RUN", "full_addon_acquisition": "NOT_RUN"}))


if __name__ == "__main__":
    try:
        main()
    except Refused as error:
        print(json.dumps({"status": "DEV4_METADATA_FAILED", "stage": STAGE, "code": str(error)}),
              file=sys.stderr)
        raise SystemExit(1) from None
    except Exception:
        print(json.dumps({"status": "DEV4_METADATA_FAILED", "stage": STAGE,
                          "code": "bounded_transport_or_metadata_error"}), file=sys.stderr)
        raise SystemExit(1) from None
