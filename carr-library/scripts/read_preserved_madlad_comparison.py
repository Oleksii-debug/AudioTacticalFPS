"""Read one exact completed MADLAD diagnostic artifact; no inference or acceptance rerun."""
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
RUN = 47063227945
HEAD = "ae81ea41dbbba9d3604fb38263697f173f71ceac"
PRODUCT_SOURCE = "8f1b3e10468d826575a47f0f221ad9b7c858109f"
ARTIFACT = 15708037223
SIZE = 465258
SHA256 = "a63761bc0f0ffc05cb0bb46aa91727cc475fdce093cea0622462a8f70580bd14"
API = "https://api.github.com/repos/" + REPOSITORY
HEADERS = {"Authorization": "Bearer " + os.environ["GH_TOKEN"],
           "Accept": "application/vnd.github+json",
           "X-GitHub-Api-Version": "2022-11-28",
           "User-Agent": "Resonance-owned-MADLAD-diagnostics"}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

client = urllib.request.build_opener(NoRedirect())

def api(path):
    with client.open(urllib.request.Request(API + path, headers=HEADERS), timeout=30) as response:
        raw = response.read(1024 * 1024 + 1)
    assert len(raw) <= 1024 * 1024
    return json.loads(raw)

def emit(marker, value):
    print(marker + " " + json.dumps(value, ensure_ascii=False, sort_keys=True), flush=True)

run = api("/actions/runs/" + str(RUN))
assert run["id"] == RUN and run["head_sha"] == HEAD and run["run_attempt"] == 1
assert run["status"] == "completed" and run["conclusion"] == "failure"
assert run["repository"]["full_name"] == REPOSITORY
metadata = api("/actions/artifacts/" + str(ARTIFACT))
assert metadata["id"] == ARTIFACT and metadata["workflow_run"]["id"] == RUN
assert metadata["workflow_run"]["head_sha"] == HEAD and metadata["expired"] is False
assert metadata["name"] == "res09-decoding-evidence-" + HEAD
assert metadata["size_in_bytes"] == SIZE and metadata["digest"] == "sha256:" + SHA256
request = urllib.request.Request(API + "/actions/artifacts/" + str(ARTIFACT) + "/zip", headers=HEADERS)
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
assert len(raw) == SIZE and hashlib.sha256(raw).hexdigest() == SHA256
with zipfile.ZipFile(io.BytesIO(raw)) as archive:
    members = archive.infolist()
    assert len(members) == 71 and len({member.filename for member in members}) == 71
    assert sum(member.file_size for member in members) <= 16 * 1024 * 1024
    inventory = []
    for member in members:
        path = PurePosixPath(member.filename)
        assert not path.is_absolute() and ".." not in path.parts and "\\" not in member.filename
        assert not member.is_dir() and path.as_posix() == member.filename
        assert member.file_size <= 8 * 1024 * 1024 and not member.flag_bits & 1
        assert (member.external_attr >> 16) & 0o170000 != 0o120000
        content = archive.read(member)
        inventory.append({"path": member.filename, "bytes": len(content),
                          "sha256": hashlib.sha256(content).hexdigest()})
    assert archive.testzip() is None
    names = {member.filename for member in members}
    if "comparison/experiment.json" in names:
        report = json.loads(archive.read("comparison/experiment.json"))
        assert report["schema"] == "res09-decoding-experiment/1"
        assert report["source_commit"] == PRODUCT_SOURCE
        assert report["linguistic_quality"] == "NOT_RUN" and report["production_change"] == "NONE"
    # Preserve the actual child/tee codes; the outer bash code 1 does not prove either.
    if "execution-exit.json" in names:
        exit_receipt = json.loads(archive.read("execution-exit.json"))
        assert type(exit_receipt["namespace_exit_code"]) is int
        assert type(exit_receipt["tee_exit_code"]) is int
    emit("RES09_PRESERVED_INDEX", {
        "schema": "res09-preserved-comparison-diagnostics/1", "original_run": RUN,
        "diagnostic_head": HEAD, "product_source": PRODUCT_SOURCE, "artifact_id": ARTIFACT,
        "artifact_sha256": SHA256, "original_status": "failure", "inventory": inventory,
        "inference_rerun": "NOT_RUN", "acceptance_change": "NONE",
        "linguistic_quality": "NOT_RUN", "production_change": "NONE"})
    selected = ["execution-exit.json", "comparison/predeclaration.json",
                "comparison/experiment.json", "comparison/experiment-failure.log",
                "comparison/full-comparison.json"]
    for beam in (2, 4):
        prefix = "comparison/beam" + str(beam) + "/"
        selected.extend(prefix + name for name in (
            "exit-receipt.json", "failure.log", "server-exit.json", "model-loaded.json",
            "controls.json", "ui-control-results.jsonl", "probe/runtime-evidence.json",
            "server.stdout.log", "server.stderr.log", "probe.stdout.log", "probe.stderr.log",
            "probe/quality-review-en-uk.json", "probe/quality-review-uk-en.json",
            "probe/en-uk/structured-translation.json", "probe/uk-en/structured-translation.json"))
        trace_name = prefix + "inference.jsonl"
        if trace_name in names:
            trace_raw = archive.read(trace_name)
            lines = trace_raw.splitlines(keepends=True)
            complete_lines = [line for line in lines if line.endswith(b"\n")]
            rows = [json.loads(line) for line in complete_lines]
            counts = {}
            for row in rows:
                event = row.get("event", "<missing>")
                counts[event] = counts.get(event, 0) + 1
            emit("RES09_PRESERVED_TRACE", {"path": trace_name,
                 "sha256": hashlib.sha256(trace_raw).hexdigest(), "events": counts,
                 "trailing_partial_bytes": 0 if not lines or lines[-1].endswith(b"\n") else len(lines[-1]),
                 "last_events": rows[-8:]})
    emitted = 0
    for name in selected:
        if name not in names:
            emit("RES09_PRESERVED_MISSING", {"path": name})
            continue
        content = archive.read(name)
        # Long stdout/stderr is retained in the original artifact; expose a bounded tail.
        tail_log = name.endswith(("stdout.log", "stderr.log"))
        omitted = max(0, len(content) - 32768) if tail_log else 0
        shown = content[omitted:]
        assert len(shown) <= 512 * 1024
        emitted += len(shown)
        assert emitted <= 2 * 1024 * 1024
        text = shown.decode("utf-8", errors="replace" if tail_log else "strict")
        emit("RES09_PRESERVED_FILE", {"path": name, "bytes": len(content),
             "sha256": hashlib.sha256(content).hexdigest(), "omitted_prefix_bytes": omitted,
             "text": text})
    emit("RES09_PRESERVED_COMPLETE", {"original_run": RUN, "artifact_id": ARTIFACT,
         "artifact_sha256": SHA256, "original_status": "failure",
         "reader_status": "COMPLETE", "inference_rerun": "NOT_RUN",
         "linguistic_quality": "NOT_RUN", "production_change": "NONE"})
