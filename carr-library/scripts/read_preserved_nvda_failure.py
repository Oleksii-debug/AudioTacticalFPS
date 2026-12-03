"""Read the exact already-produced NVDA artifacts; never rerun or alter acceptance."""
import hashlib
import io
import json
import os
from pathlib import PurePosixPath
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN = 47058679368
SOURCE = "8f1b3e10468d826575a47f0f221ad9b7c858109f"
ARTIFACTS = (
    ("uk", 15705552318, 83818, "9a7438c300765fc2d3bcd24f668c47811e6fb4d14407ef082f99fa18587c3c59"),
    ("en", 15704813409, 79185, "68b2608c2cc7ce828339f6cfae3aa0897e5314935022affbb65c2eaa508973b0"),
)
API = "https://api.github.com/repos/" + REPOSITORY
HEADERS = {"Authorization": "Bearer " + os.environ["GH_TOKEN"],
           "Accept": "application/vnd.github+json",
           "X-GitHub-Api-Version": "2022-11-28",
           "User-Agent": "Resonance-owned-NVDA-diagnostics"}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

client = urllib.request.build_opener(NoRedirect())

def api(path):
    with client.open(urllib.request.Request(API + path, headers=HEADERS), timeout=30) as response:
        raw = response.read(1024 * 1024 + 1)
    assert len(raw) <= 1024 * 1024
    return json.loads(raw)

run = api("/actions/runs/" + str(RUN))
assert run["id"] == RUN and run["head_sha"] == SOURCE and run["status"] == "completed"
assert run["repository"]["full_name"] == REPOSITORY
for language, artifact_id, size, expected_sha in ARTIFACTS:
    metadata = api("/actions/artifacts/" + str(artifact_id))
    assert metadata["id"] == artifact_id and metadata["workflow_run"]["id"] == RUN
    assert metadata["workflow_run"]["head_sha"] == SOURCE and metadata["expired"] is False
    assert metadata["size_in_bytes"] == size and metadata["digest"] == "sha256:" + expected_sha
    request = urllib.request.Request(API + "/actions/artifacts/" + str(artifact_id) + "/zip", headers=HEADERS)
    try:
        client.open(request, timeout=30)
    except urllib.error.HTTPError as redirect:
        assert redirect.code == 302, "The artifact must return its normal temporary download redirect."
        location = redirect.headers["Location"]
        redirect.close()
    else:
        raise AssertionError("The artifact did not return the expected download redirect.")
    parsed = urllib.parse.urlsplit(location)
    assert parsed.scheme == "https" and parsed.port in (None, 443)
    assert parsed.username is None and parsed.password is None
    assert parsed.hostname and (parsed.hostname.endswith(".blob.core.windows.net")
                                or parsed.hostname.endswith(".actions.githubusercontent.com"))
    # A fresh request deliberately carries no GitHub bearer to artifact storage.
    with client.open(urllib.request.Request(location, headers={"User-Agent": HEADERS["User-Agent"]}),
                     timeout=30) as response:
        raw = response.read(1024 * 1024 + 1)
    assert len(raw) == size and hashlib.sha256(raw).hexdigest() == expected_sha
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        assert len(members) == 18 and len({member.filename for member in members}) == 18
        assert sum(member.file_size for member in members) <= 16 * 1024 * 1024
        for member in members:
            path = PurePosixPath(member.filename)
            assert not path.is_absolute() and ".." not in path.parts and "\\" not in member.filename
            assert member.file_size <= 8 * 1024 * 1024
            assert (member.external_attr >> 16) & 0o170000 != 0o120000
        assert archive.testzip() is None
        names = {member.filename for member in members}
        observations = sorted(name for name in names if PurePosixPath(name).name == "nvda-observations.jsonl")
        assert len(observations) == 2
        modes = set()
        for name in observations:
            sibling = str(PurePosixPath(name).parent / "result.json")
            report = json.loads(archive.read(sibling))
            assert report["commit"] == SOURCE and report["ui_language"] == language
            assert report["status"] == "FAIL" and report["mode"] in ("source", "installed")
            assert report["mode"] not in modes
            modes.add(report["mode"])
            transcript = archive.read(name)
            assert transcript.endswith(b"\n")
            assert hashlib.sha256(transcript).hexdigest() == report["observations_sha256"]
            rows = [json.loads(line) for line in transcript.splitlines() if line]
            nonce = report["nvda_startup"]["nonce"]
            assert all(row["sequence"] == index and row["nonce"] == nonce
                       for index, row in enumerate(rows, 1))
            assert rows[-1]["kind"] == "observer_stopped"
            failed_rows = [row for row in rows if row["sequence"] > 23]
            print(json.dumps({"schema": "res02-preserved-nvda-diagnostics/1", "source_commit": SOURCE,
                "original_run": RUN, "artifact_id": artifact_id, "artifact_sha256": expected_sha,
                "transcript_sha256": report["observations_sha256"], "ui_language": language,
                "mode": report["mode"], "original_status": report["status"],
                "original_passed_checks": len(report["checks"]), "original_errors": report["errors"],
                "total_rows": len(rows), "failed_phase_row_count": len(failed_rows),
                "omitted_older_failed_phase_rows": max(0, len(failed_rows) - 256),
                "failed_phase_rows": failed_rows[-256:], "native_rerun": "NOT_RUN",
                "acceptance_change": "NONE"}, ensure_ascii=False, sort_keys=True), flush=True)
        assert modes == {"source", "installed"}
