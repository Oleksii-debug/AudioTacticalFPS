"""Read one fixed audit ZIP without extracting or executing any member."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
ARTIFACT = 15260763308
RUN = 46138513771
SOURCE = "908f3dcc72657fa4d821db6d76f27aaba3a64bfd"
DIGEST = "4747499275fdcf4f30ca39e5d59880cf25f02a526b77876dbbee25e301aa2de5"
SIZE = 3174450
MAX_ARCHIVE = 8 * 1024 * 1024
MAX_MEMBER = 32 * 1024 * 1024
MAX_RENDERED = 6 * 1024 * 1024
EXPECTED = {
    "base": ("e5c64a5245583f8f8b404a0f042f6ca438c24d7f", "344567db5c0d99f5d6d7ad24c105645ea75b65e8"),
    "ours": ("87d1ec6a05963531c5c1907f74884faddac2093e", "f28841240a6d5163e6d8e1bdea4e8117b30650e2"),
    "incoming": ("7e8f9d2ef6922bbd7a3fcf02996860ebc57e273f", "7db1dac1a3a04872faafe6934b195dd46d45f9aa"),
}

class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        host = (target.hostname or "").lower()
        if (target.scheme != "https" or target.username or target.password or target.fragment
                or not (host == "api.github.com" or host.endswith(".blob.core.windows.net")
                        or host.endswith(".githubusercontent.com"))):
            raise RuntimeError("Artifact redirect outside reviewed HTTPS delivery hosts")
        # Signed object URLs carry their own authority. Never forward the token.
        return urllib.request.Request(newurl, headers={"Accept": "application/octet-stream"}, method="GET")

def fetch(url, maximum):
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "carr-fixed-merge-audit-reader",
    })
    try:
        with urllib.request.build_opener(Redirect()).open(request, timeout=90) as response:
            data = response.read(maximum + 1)
    except Exception:
        raise RuntimeError("Fixed artifact request did not complete; credentials/redirect URL omitted") from None
    if len(data) > maximum:
        raise RuntimeError("Bounded artifact request exceeded its limit")
    return data

def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result

def decode(data):
    return json.loads(data, object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))

prefix = "https://api.github.com/repos/" + REPOSITORY + "/actions/"
metadata = decode(fetch(prefix + "artifacts/" + str(ARTIFACT), 65536))
assert metadata["id"] == ARTIFACT and metadata["size_in_bytes"] == SIZE
assert metadata["digest"] == "sha256:" + DIGEST and metadata["expired"] is False
assert metadata["workflow_run"]["id"] == RUN and metadata["workflow_run"]["head_sha"] == SOURCE
assert metadata["name"] == "exact-incoming-merge-" + SOURCE + "-1"
archive = fetch(prefix + "artifacts/" + str(ARTIFACT) + "/zip", MAX_ARCHIVE)
assert len(archive) == SIZE and hashlib.sha256(archive).hexdigest() == DIGEST
with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
    members = zipped.infolist()
    assert len(members) == 1
    member = members[0]
    assert member.filename == "exact-merge-audit.jsonl" and not member.is_dir()
    assert not member.flag_bits & 1 and member.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
    assert 0 < member.file_size <= MAX_MEMBER
    with zipped.open(member) as stream:
        payload = stream.read(MAX_MEMBER + 1)
    assert len(payload) == member.file_size
records = [decode(line) for line in payload.splitlines() if line]
assert len(records) <= 5000 and all(set(row) == {"record", "value"} for row in records)
assert all(row["record"] in ("summary", "index", "automatic", "conflict") for row in records)
summaries = [row["value"] for row in records if row["record"] == "summary"]
indexes = [row["value"] for row in records if row["record"] == "index"]
assert len(summaries) == len(indexes) == 1
summary, index = summaries[0], indexes[0]
assert summary["schema"] == "carr.exact-incoming-merge-assessment.v1"
for name, (commit, tree) in EXPECTED.items():
    assert summary[name] == commit and summary["source_trees"][name] == tree
assert summary["repository_code_executed"] is False and summary["refs_updated"] is False
assert summary["runtime_status"] == "NOT_RUN"
paths = [row["path"] for row in index]
assert paths == sorted(set(paths))
assert len(paths) <= 5000
indexed = {row["path"]: row for row in index}
automatic = [row["value"] for row in records if row["record"] == "automatic"]
conflicts = [row["value"] for row in records if row["record"] == "conflict"]
assert len(automatic) == summary["new_automatic_blob_count"]
assert len(conflicts) == summary["conflict_count"]
assert len({item["path"] for item in automatic}) == len(automatic)
assert len({item["path"] for item in conflicts}) == len(conflicts)
converted = []
for item in automatic:
    data = base64.b64decode(item["base64"], validate=True)
    assert len(data) == item["bytes"] and hashlib.sha256(data).hexdigest() == item["sha256"]
    assert hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() == item["result"]["sha"]
    assert indexed[item["path"]]["index"] == {"0": item["result"]}
    converted.append({"record": "automatic", "value": {
        "path": item["path"], "result": item["result"], "bytes": len(data),
        "sha256": item["sha256"], "content": data.decode("utf-8", "strict"),
        "syntax": item.get("syntax"),
    }})
compact_conflicts = []
for item in conflicts:
    assert indexed[item["path"]]["index"] == item["stages"]
    body = item.get("worktree")
    compact_conflicts.append({"path": item["path"], "stages": item["stages"],
        "worktree": {key: value for key, value in (body or {}).items() if key != "base64"},
        "marker_count": item.get("marker_count"),
        "side_definition_counts": {stage: len(value.get("definitions", {}))
                                  for stage, value in item.get("side_syntax", {}).items()}})
report = [
    {"record": "reader", "value": {"status": "VERIFIED_FIXED_ARCHIVE", "artifact_id": ARTIFACT,
        "run_id": RUN, "head_sha": SOURCE, "archive_bytes": len(archive), "archive_sha256": DIGEST,
        "member": member.filename, "member_bytes": len(payload),
        "member_sha256": hashlib.sha256(payload).hexdigest(), "source_record_count": len(records),
        "archive_extracted": False, "member_imported_or_executed": False}},
    {"record": "summary", "value": summary},
    {"record": "index", "value": index},
    {"record": "conflicts", "value": compact_conflicts},
    *converted,
]
lines = [json.dumps(row, ensure_ascii=True, sort_keys=True, separators=(",", ":")) for row in report]
rendered = ("\n".join(lines) + "\n").encode()
if len(rendered) > MAX_RENDERED:
    raise RuntimeError("Complete selected report exceeds rendered bound: " + str(len(rendered)))
out = Path("merge-audit-reader-output")
out.mkdir(exist_ok=False)
(out / "verified-merge-index.jsonl").write_bytes(rendered)
print("MERGE_READER_BEGIN", flush=True)
for line in lines:
    print(line, flush=True)
print(json.dumps({"record": "end", "records": len(lines), "bytes": len(rendered),
                  "sha256": hashlib.sha256(rendered).hexdigest()}, sort_keys=True), flush=True)
print("MERGE_READER_END", flush=True)
