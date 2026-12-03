"""Read the exact completed Windows Qwen evidence artifact without executing its payload."""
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
RUN = 47098270466
JOB = 144224935365
HEAD = "29f19c41ad17b969ee350e45ff1a8a04c9918a0a"
SOURCE_TREE = "e750d974670fbdd46a77c8bd88eaf722283d2fbe"
ARTIFACT = 15718160903
SIZE = 1591966
SHA256 = "37957e4636e815dd7d253c2a5423cc7ec7fb1c2c15718d44af6e9e7fc0385125"
API = "https://api.github.com/repos/" + REPOSITORY
HEADERS = {"Authorization": "Bearer " + os.environ["GH_TOKEN"],
           "Accept": "application/vnd.github+json",
           "X-GitHub-Api-Version": "2022-11-28",
           "User-Agent": "Resonance-owned-Qwen-evidence-reader"}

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
assert run["status"] == "completed" and run["conclusion"] == "success"
assert run["path"] == ".github/workflows/res06-windows-director.yml"
job = api("/actions/jobs/" + str(JOB))
assert job["id"] == JOB and job["run_id"] == RUN and job["head_sha"] == HEAD
assert job["run_attempt"] == 1 and job["status"] == "completed" and job["conclusion"] == "success"
assert run["repository"]["full_name"] == REPOSITORY
metadata = api("/actions/artifacts/" + str(ARTIFACT))
assert metadata["id"] == ARTIFACT and metadata["workflow_run"]["id"] == RUN
assert metadata["workflow_run"]["head_sha"] == HEAD and metadata["expired"] is False
assert metadata["name"] == "res06-owned-windows-director-" + HEAD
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
    raw = response.read(SIZE + 1)
assert len(raw) == SIZE and hashlib.sha256(raw).hexdigest() == SHA256

# These exact flat filenames are produced by the pinned successful workflow.
# Required receipts and admitted optional logs are CRC-checked in memory.
# Oversized optional logs stay compressed; nothing is extracted or executed.
RECEIPTS = ("source.json", "source-tests.json", "director-preparation.json",
            "result.json", "egress.json", "native-ui.json", "qualification.json")
LOGS = ("source-tests.log", "native-ui.log", "director-preparation.log",
        "piper-preparation.log", "audio-preparation.log", "actual.log")
EXPECTED_FILES = set(RECEIPTS + LOGS)
with zipfile.ZipFile(io.BytesIO(raw)) as archive:
    members = archive.infolist()
    assert len(members) == 13 and len({member.orig_filename for member in members}) == 13
    assert {member.orig_filename for member in members} == EXPECTED_FILES
    by_name = {}
    for member in members:
        name = member.orig_filename
        path = PurePosixPath(name)
        assert not path.is_absolute() and ".." not in path.parts and "\\" not in name
        assert not member.is_dir() and path.as_posix() == name == member.filename
        assert not member.flag_bits & 1
        assert (member.external_attr >> 16) & 0o170000 != 0o120000
        by_name[name] = member
    emit("RES06_PRESERVED_ARCHIVE", {
        "artifact_id": ARTIFACT, "artifact_sha256": SHA256,
        "declared_members": [{"path": member.orig_filename, "bytes": member.file_size,
                              "compressed_bytes": member.compress_size}
                             for member in members],
        "declared_sizes_are_not_decompression_or_crc_verification": True})
    # The first reader honestly stopped at its 16 MiB aggregate allowance.
    # Preserve both limits; spend the read budget on all mandatory receipts first.
    assert all(by_name[name].file_size <= 8 * 1024 * 1024 for name in RECEIPTS)
    assert sum(by_name[name].file_size for name in RECEIPTS) <= 16 * 1024 * 1024
    inventory, contents, consumed = [], {}, 0
    for name in RECEIPTS + LOGS:
        member = by_name[name]
        if name in LOGS and (member.file_size > 8 * 1024 * 1024
                             or consumed + member.file_size > 16 * 1024 * 1024):
            inventory.append({"path": name, "status": "SKIPPED_NOT_DECOMPRESSED",
                              "declared_bytes": member.file_size,
                              "compressed_bytes": member.compress_size,
                              "crc_verification": "NOT_RUN", "sha256": None})
            continue
        assert member.file_size <= 8 * 1024 * 1024
        assert consumed + member.file_size <= 16 * 1024 * 1024
        # ZipFile.read verifies this member's CRC when it reaches EOF.
        content = archive.read(member)
        assert len(content) == member.file_size
        consumed += len(content)
        assert consumed <= 16 * 1024 * 1024
        contents[name] = content
        inventory.append({"path": name, "status": "READ_FULL", "bytes": len(content),
                          "crc_verification": "VERIFIED",
                          "sha256": hashlib.sha256(content).hexdigest()})
    # Do not call testzip(): that would decompress skipped optional logs outside
    # the read budget. This reader does not claim a whole-archive CRC check.
    parsed_receipts = {name: json.loads(contents[name].decode("utf-8-sig")) for name in RECEIPTS}
    source = parsed_receipts["source.json"]
    tests = parsed_receipts["source-tests.json"]
    prepared = parsed_receipts["director-preparation.json"]
    result = parsed_receipts["result.json"]
    egress = parsed_receipts["egress.json"]
    native = parsed_receipts["native-ui.json"]
    qualification = parsed_receipts["qualification.json"]

    assert source["schema"] == "res06-windows-source/1" and source["compile"] == "PASS"
    assert source["source_commit"] == prepared["source_commit"] == result["source_commit"] == HEAD
    assert source["source_tree"] == SOURCE_TREE
    assert tests["schema"] == "res06-windows-source-tests/1" and tests["status"] == "PASS"
    assert tests["pytest_exit"] == 0 and tests["test_count"] == len(tests["passed"]) == 172
    assert len(tests["collected"]) == len(set(tests["collected"])) == 172
    assert set(tests["collected"]) == set(tests["passed"]) and not tests["nonpassing"]
    assert native["status"] == "PASS" and native["actual_library_action"] is True
    assert native["manager_boundary"] == "inert-recording-double"
    assert native["model_inference"] == native["native_server"] == native["nvda_speech"] == "NOT_RUN"
    assert [row["language"] for row in native["languages"]] == ["en", "uk"]
    assert all(row["status"] == "PASS" and row["checks_count"] == 22 and not row["failures"]
               for row in native["languages"])
    assert result["status"] == result["neural_synthesis"] == result["owned_model_cleanup"] == "PASS"
    expected_phases = {
        "cancel_before_model_dispatch", "actual_qwen_exact_review",
        "typed_plan_and_editable_project_reload", "cancel_before_neural_synthesis",
        "actual_piper_two_line_render", "completed_render_reuse",
        "selective_real_speech_rerender", "independent_audio_restore",
        "owned_windows_model_start", "owned_model_release_before_execution",
        "owned_model_restart_and_final_cleanup",
    }
    assert len(result["phases"]) == len(expected_phases)
    assert {row["name"] for row in result["phases"]} == expected_phases
    assert all(row["status"] == "PASS" for row in result["phases"])
    assert result["model_calls"] == 1 and len(result["actual_synthesis_calls"]) == 3
    assert result["estimated_micros"] == 0 and result["application_origin"] == "installed-wheel"
    assert result["standard_installed_product"] == "NOT_RUN"
    assert egress["schema"] == "res06-windows-program-egress/1"
    assert egress["status"] == "ENFORCED" and len(egress["rules"]) == 5
    assert qualification["schema"] == "res06-owned-windows-director-qualification/1"
    assert qualification["status"] == "PASS" and qualification["source_commit"] == HEAD
    assert qualification["source_tree"] == SOURCE_TREE
    assert qualification["source_cases"] == 172 and qualification["native_ui_checks"] == 44
    assert qualification["phases"] == 11 and qualification["model_calls"] == 1
    assert qualification["piper_synthesis_calls"] == 3
    assert qualification["standard_exe_installed_product"] == "NOT_RUN"
    assert qualification["human_quality"] == "NOT_QUALIFIED"
    assert qualification["physical_audio_and_NVDA"] == "NOT_RUN"
    assert qualification["payload_uploads"] == "NONE"
    observed = qualification["observations"]
    assert set(observed) == set(RECEIPTS) - {"qualification.json"}
    assert all(observed[name] == hashlib.sha256(contents[name]).hexdigest() for name in observed)
    emit("RES06_PRESERVED_INDEX", {
        "schema": "res06-preserved-director-evidence/1", "original_run": RUN, "original_job": JOB,
        "source_commit": HEAD, "source_tree": SOURCE_TREE, "artifact_id": ARTIFACT,
        "artifact_sha256": SHA256, "original_status": "success", "inventory": inventory,
        "whole_archive_crc": "NOT_CLAIMED", "required_receipts_crc": "VERIFIED",
        "inference_rerun": "NOT_RUN", "payload_execution": "NOT_RUN", "acceptance_change": "NONE",
        "standard_exe_installed_product": "NOT_RUN", "human_quality": "NOT_QUALIFIED",
        "physical_audio_and_NVDA": "NOT_RUN"})
    emitted = 0
    for name in RECEIPTS + LOGS:
        if name not in contents:
            emit("RES06_PRESERVED_SKIPPED", next(row for row in inventory if row["path"] == name))
            continue
        content = contents[name]
        # Complete original text stays in the exact hash-verified artifact.
        # JSON receipts are printed whole; long logs expose only an explicit bounded tail.
        omitted = max(0, len(content) - 32768) if name in LOGS else 0
        shown = content[omitted:]
        assert len(shown) <= 512 * 1024
        emitted += len(shown)
        assert emitted <= 2 * 1024 * 1024
        text = shown.decode("utf-8", errors="replace" if omitted else "strict")
        emit("RES06_PRESERVED_FILE", {"path": name, "bytes": len(content),
             "sha256": hashlib.sha256(content).hexdigest(), "omitted_prefix_bytes": omitted,
             "text": text})
    emit("RES06_PRESERVED_COMPLETE", {
        "original_run": RUN, "original_job": JOB, "artifact_id": ARTIFACT,
        "artifact_sha256": SHA256, "original_status": "success",
        "reader_status": "COMPLETE", "source_cases": 172, "native_ui_checks": 44,
        "whole_archive_crc": "NOT_CLAIMED", "required_receipts_crc": "VERIFIED",
        "optional_logs_skipped": [name for name in LOGS if name not in contents],
        "model_phases": 11, "inference_rerun": "NOT_RUN", "payload_execution": "NOT_RUN",
        "acceptance_change": "NONE", "standard_exe_installed_product": "NOT_RUN",
        "human_quality": "NOT_QUALIFIED", "physical_audio_and_NVDA": "NOT_RUN"})
