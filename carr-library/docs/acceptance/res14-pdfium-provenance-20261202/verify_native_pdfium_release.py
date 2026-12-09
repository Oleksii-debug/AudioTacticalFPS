"""Bind PDFium's reviewed archive to public release/build metadata, not clearance."""
import argparse
from hashlib import sha1
import json
from pathlib import Path

BUILDER_SHA = "b9132659ca171211a8b7a996e0e4df2d317961ad"
COLLECTOR_BLOB = "7fc23036f4136db41989dc30baeb8bb91d699681"
ARCHIVE_SHA256 = "55329d5cb5de8a379a2fc563106492d7f385a1f795d18970922c71f708f9fbb4"
RELEASE_ID = 368397326
RUN_ID = 31408153081
ATTEMPT = 2
ASSET_ID = 509828922
ASSET_NAME = "pdfium-win-x64.tgz"
ASSET_BYTES = 3762593
TAG = "chromium/7999"
JOBS = {
    93707441814: ("Windows x64 / Build", ("Checkout PDFium", "Apply patches", "Configure", "Build", "Stage", "Collect licenses", "Upload artifact", "Test")),
    93709933301: ("Publish Release", ("Download artifacts", "Create tarballs", "Generate artifacts checksums", "Attest build provenance", "Publish Release")),
}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def same_fields(row, **expected):
    return isinstance(row, dict) and all(type(row.get(k)) is type(v) and row[k] == v for k, v in expected.items())


def unique(rows, key, value):
    require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), "invalid metadata rows")
    matches = [row for row in rows if row.get(key) == value]
    require(len(matches) == 1, "missing or ambiguous metadata row: " + str(value))
    return matches[0]


def verify(release, run, jobs, collector):
    require(same_fields(release, id=RELEASE_ID, tag_name=TAG, target_commitish=BUILDER_SHA, draft=False), "unexpected release identity")
    asset = unique(release.get("assets"), "name", ASSET_NAME)
    require(same_fields(asset, id=ASSET_ID, size=ASSET_BYTES, digest="sha256:" + ARCHIVE_SHA256, state="uploaded"), "unexpected release asset identity")
    require(same_fields(run, id=RUN_ID, head_sha=BUILDER_SHA, run_attempt=ATTEMPT, status="completed", conclusion="success"), "unexpected build run identity")
    require(isinstance(jobs, dict) and isinstance(jobs.get("jobs"), list) and same_fields(jobs, total_count=len(jobs["jobs"])), "incomplete build jobs")
    for job_id, (name, steps) in JOBS.items():
        job = unique(jobs["jobs"], "id", job_id)
        require(same_fields(job, id=job_id, run_id=RUN_ID, run_attempt=ATTEMPT, head_sha=BUILDER_SHA, name=name, status="completed", conclusion="success"), "unexpected build job identity")
        numbers = []
        for step in steps:
            row = unique(job.get("steps"), "name", step)
            require(same_fields(row, status="completed", conclusion="success") and type(row.get("number")) is int and row["number"] > 0, "unsuccessful build step: " + step)
            numbers.append(row["number"])
        require(numbers == sorted(set(numbers)), "unexpected build step order")
    require(type(collector) is bytes and 0 < len(collector) <= 65536, "invalid license collector bytes")
    blob = sha1(b"blob " + str(len(collector)).encode("ascii") + b"\0" + collector).hexdigest()
    require(blob == COLLECTOR_BLOB, "license collector differs from pinned Git blob")
    return {"release_id": RELEASE_ID, "tag": TAG, "builder_sha": BUILDER_SHA,
            "asset_id": ASSET_ID, "archive_sha256": ARCHIVE_SHA256, "archive_bytes": ASSET_BYTES,
            "run_id": RUN_ID, "run_attempt": ATTEMPT, "jobs": list(JOBS),
            "collector_git_blob": blob, "release_metadata": "MATCH",
            "build_job_metadata": "MATCH", "collector_source": "MATCH",
            "signed_attestation": "NOT_RUN", "native_dependency_graph": "NOT_ESTABLISHED",
            "redistribution_clearance": "NOT_ESTABLISHED"}


def read_bytes(path, maximum):
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    require(0 < len(raw) <= maximum, "invalid evidence byte count")
    return raw


def read_json(path):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate JSON key")
            result[key] = value
        return result
    def invalid_constant(value):
        raise ValueError("non-finite JSON constant")
    return json.loads(read_bytes(path, 4 * 1024 * 1024), object_pairs_hook=unique_keys, parse_constant=invalid_constant)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("release", "run", "jobs", "collector"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(read_json(args.release), read_json(args.run), read_json(args.jobs), read_bytes(args.collector, 65536)), indent=2))


if __name__ == "__main__":
    main()
