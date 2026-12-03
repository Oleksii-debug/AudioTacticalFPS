"""Collect the exact completed Windows Qwen64 outputs without repeating inference."""
from __future__ import annotations
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN = 47070897675
ARTIFACT = 15711788018
SOURCE = "ccffc7912051ba51641842c6ae692483cf539b77"
PRODUCT = "6fffac9488b806f1e889b31e018329f4ae497736"
PRODUCT_TREE = "4d920dd3f5137a07e6265ed3152fcb1c846d3bf4"
PRODUCT_SRC = "40a55a68e9c79778dbc0ba639e64a004b87e3378"
ARCHIVE_SHA256 = "0ac5d96576230a225c11904b53648f79269c00bbdd811ef66d460896ca657263"
ARCHIVE_BYTES = 215003
ARTIFACT_NAME = "res09-qwen64-source-" + SOURCE
BRANCH = "verification/res09-qwen64-source-20261203"
QUALITY_BLOB = "38e65befbed5872258cb8a0da12fa882f98d9a25"
MEMBERS = ("source/qualification.json", "runtime/qualification.json",
    "runtime/corpus/runtime-evidence.json",
    "runtime/corpus/en-uk/quality-review.json", "runtime/corpus/uk-en/quality-review.json",
    "runtime/corpus/en-uk/export/structured-translation.json",
    "runtime/corpus/uk-en/export/structured-translation.json")
DEADLINE = time.monotonic() + 180

def require(condition, message):
    if not condition:
        raise ValueError(message)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return None

def read_bounded(response, maximum):
    data = bytearray()
    while True:
        require(time.monotonic() < DEADLINE, "The original archive read exceeded its deadline.")
        part = response.read(min(65536, maximum + 1 - len(data)))
        if not part:
            return bytes(data)
        data.extend(part)
        require(len(data) <= maximum, "The original archive response exceeded its byte bound.")

def open_api(path, *, archive=False):
    request = urllib.request.Request("https://api.github.com/repos/" + REPOSITORY + path,
        headers={"Authorization": "Bearer " + os.environ["GH_READ_TOKEN"],
                 "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    opener = urllib.request.build_opener(NoRedirect)
    try:
        response = opener.open(request, timeout=25)
    except urllib.error.HTTPError as error:
        if not archive or error.code not in (301, 302, 303, 307, 308):
            raise
        location = error.headers.get("Location", "")
        error.close()
        parsed = urllib.parse.urlsplit(location)
        host = (parsed.hostname or "").lower()
        require(parsed.scheme == "https" and not parsed.username and not parsed.password
                and parsed.port in (None, 443)
                and (host.endswith(".blob.core.windows.net")
                     or host.endswith(".actions.githubusercontent.com")),
                "Original archive redirect is outside admitted artifact hosts.")
        with opener.open(urllib.request.Request(location), timeout=25) as body:
            return read_bounded(body, ARCHIVE_BYTES)  # No repository token on the redirect.
    with response:
        return read_bounded(response, ARCHIVE_BYTES if archive else 131072)

def git(root, *arguments):
    return subprocess.check_output(["git", "--no-replace-objects", *arguments],
        cwd=root, encoding="utf-8", timeout=25).strip()

def frozen_quality():
    root = Path(__file__).resolve().parents[1]
    helper = root / "scripts/res09_quality_cases.py"
    require(git(root, "rev-parse", "HEAD") == os.environ["GITHUB_SHA"],
            "Collector checkout changed.")
    require(git(root, "hash-object", "--no-filters", str(helper)) == QUALITY_BLOB
            and not git(root, "status", "--porcelain=v1", "--untracked-files=all",
                        "--ignored=matching", "--", "scripts", "src", "bootstrap", "packaging"),
            "The frozen source-only corpus helper changed.")
    spec = importlib.util.spec_from_file_location("original_qwen_frozen_quality", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    require(len(module.CASES) == 32, "Frozen corpus inventory changed.")
    return module

def original_members(raw):
    selected = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(1 <= len(entries) <= 4096
                and sum(item.file_size for item in entries) <= 32 * 1024**2,
                "Original archive exceeds its bounded inventory.")
        names = set()
        for item in entries:
            name = PurePosixPath(item.filename)
            require(item.filename not in names and not name.is_absolute()
                    and 1 <= len(name.parts) <= 10
                    and all(part not in ("", ".", "..") and ":" not in part for part in name.parts)
                    and "\\" not in item.filename and "\x00" not in item.filename
                    and not item.flag_bits & 1 and not stat.S_ISLNK(item.external_attr >> 16),
                    "Unsafe or duplicate original archive member.")
            names.add(item.filename)
            for required in MEMBERS:
                if item.filename == required or item.filename.endswith("/" + required):
                    require(required not in selected and not item.is_dir()
                            and 0 < item.file_size <= 4 * 1024**2,
                            "Required original member is duplicated, empty or oversized.")
                    payload = archive.read(item)  # Actual member CRC is checked.
                    require(len(payload) == item.file_size, "Original member size changed.")
                    selected[required] = (item.filename, payload)
        require(set(selected) == set(MEMBERS), "Original full-corpus documents are incomplete.")
    return selected

def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use isolated no-bytecode UTF-8 execution.")
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "Wrong repository.")
    for name in ("universal-research-library", "carr-library"):
        require(not list(importlib.metadata.distributions(name=name)), "The application must remain absent.")
    quality = frozen_quality()
    evidence = Path(os.environ["RUNNER_TEMP"]) / "original-qwen64-windows"
    evidence.mkdir(exist_ok=False)
    report = dict(schema="res09-original-qwen64-windows-collection/1", status="FAIL",
        source_run=RUN, source_artifact=ARTIFACT, source_commit=SOURCE, product_commit=PRODUCT,
        application_build="NOT_RUN", application_install="NOT_RUN", inference="NOT_REPEATED",
        linguistic_quality="NOT_REVIEWED", human_review="NOT_RUN", python=sys.version)
    try:
        original_run = json.loads(open_api("/actions/runs/" + str(RUN)))
        require(original_run["id"] == RUN and original_run["head_sha"] == SOURCE
                and original_run["head_branch"] == BRANCH and original_run["run_attempt"] == 1
                and original_run["status"] == "completed" and original_run["conclusion"] == "success",
                "The original run did not complete successfully at its exact identity.")
        metadata = json.loads(open_api("/actions/artifacts/" + str(ARTIFACT)))
        run = metadata["workflow_run"]
        require(metadata["id"] == ARTIFACT and metadata["name"] == ARTIFACT_NAME
                and metadata["size_in_bytes"] == ARCHIVE_BYTES
                and metadata["digest"] == "sha256:" + ARCHIVE_SHA256 and metadata["expired"] is False
                and run["id"] == RUN and run["head_sha"] == SOURCE and run["head_branch"] == BRANCH,
                "Retained artifact metadata differs from the exact original.")
        raw = open_api("/actions/artifacts/" + str(ARTIFACT) + "/zip", archive=True)
        require(len(raw) == ARCHIVE_BYTES and digest(raw) == ARCHIVE_SHA256,
                "Downloaded original ZIP differs from its recorded size or digest.")
        report["archive"] = dict(bytes=len(raw), sha256=digest(raw),
                                 downloaded_and_hashed=True, metadata=metadata)
        selected = original_members(raw)
        documents = {key: json.loads(value[1].decode("utf-8-sig")) for key, value in selected.items()}
        source = documents["source/qualification.json"]
        execution = documents["runtime/qualification.json"]
        probe = documents["runtime/corpus/runtime-evidence.json"]
        require(source.get("status") == "PASS" and source.get("source_commit") == PRODUCT
                and source.get("control_commit") == SOURCE, "Original source result differs.")
        require(execution.get("schema") == "res09-qwen64-source-runtime/1"
                and execution.get("status") == "APPLICATION_PATH_PASS"
                and execution.get("source_commit") == PRODUCT and execution.get("control_commit") == SOURCE
                and execution.get("product_tree") == PRODUCT_TREE and execution.get("source_tree") == PRODUCT_SRC
                and execution.get("linguistic_quality") == "NOT_REVIEWED",
                "Original runtime result differs or carries an unsupported quality assertion.")
        require(probe.get("schema") == "res09-qwen-runtime-probe/1"
                and probe.get("status") == "APPLICATION_PATH_PASS" and probe.get("source_commit") == PRODUCT
                and probe.get("linguistic_quality") == "NOT_REVIEWED",
                "Original complete-corpus result differs.")
        directions = probe.get("directions")
        require(type(directions) is list and [r.get("direction") for r in directions] == ["en-uk", "uk-en"]
                and all(r.get("cases") == 32 and r.get("status") == "APPLICATION_PATH_PASS" for r in directions),
                "Partial corpus cannot qualify as the original 64 outputs.")
        records = []
        for path, (archive_path, payload) in selected.items():
            if path.startswith("runtime/corpus/"):
                expected = execution.get("files", {}).get(path.removeprefix("runtime/"))
                require(expected == dict(bytes=len(payload), sha256=digest(payload)),
                        "Original runtime file inventory does not bind a selected document.")
            destination = evidence / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(payload)
            records.append(dict(path=path, archive_path=archive_path, bytes=len(payload),
                                sha256=digest(payload), crc_verified=True))
        output_rows = []
        for direction, source_language in (("en-uk", "en"), ("uk-en", "uk")):
            review_path = "runtime/corpus/" + direction + "/quality-review.json"
            review = documents[review_path]
            structured = documents["runtime/corpus/" + direction + "/export/structured-translation.json"]
            require(type(structured.get("documents")) is list and len(structured["documents"]) == 1,
                    "Original export has a different document inventory.")
            sections = structured["documents"][0]["sections"]
            require(review == quality.collect_review(sections, source_language),
                    "Original review differs from the frozen source and actual exported translations.")
            original = quality.render_cases(source_language)
            require("".join(row["text"] for row in sections) == original,
                    "Original complete frozen source differs.")
            row = next(row for row in directions if row["direction"] == direction)
            require(row["review_sha256"] == digest(selected[review_path][1])
                    and row["source_sha256"] == digest(original.encode("utf-8")),
                    "Original direction hashes do not bind the selected review and frozen source.")
            for case in review["cases"]:
                require(case["source_sha256"] == digest(case["source"].encode("utf-8"))
                        and case["derivative_sha256"] == digest(case["derivative"].encode("utf-8")),
                        "Original case content changed from its recorded digest.")
                item = dict(probe="frozen-64", direction=direction, **case)
                output_rows.append(item)
        require(len(output_rows) == 64
                and len({(row["direction"], row["id"]) for row in output_rows}) == 64,
                "Original case inventory is incomplete or duplicated.")
        encoded = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in output_rows).encode("utf-8")
        (evidence / "quality-pairs.from-original-artifact.jsonl").write_bytes(encoded)
        for row in output_rows:
            print("ORIGINAL_QWEN_QUALITY_PAIR " + json.dumps(row, ensure_ascii=True), flush=True)
        report.update(status="COLLECTED", cases=64, members=records, source_result=source,
            runtime_result={key: value for key, value in execution.items() if key != "files"},
            pairs=dict(bytes=len(encoded), sha256=digest(encoded)), frozen_quality_blob=QUALITY_BLOB)
    except BaseException as error:
        report["error_type"] = type(error).__name__  # Never print authenticated request objects.
        raise
    finally:
        (evidence / "collection.json").write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
        print("ORIGINAL_QWEN_COLLECTION " + json.dumps(report, ensure_ascii=True), flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
