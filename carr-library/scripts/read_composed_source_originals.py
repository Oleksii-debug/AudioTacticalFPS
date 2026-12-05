"""Collect exact full383 phase JSON originals after both fixed source artifacts are bound."""
from __future__ import annotations
import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN = 47523006178
ATTEMPT = 1
CONTROL = "e6d452b73c0a8d101003c94c9c51e0f9cbcba703"
CONTROL_TREE = "0f04d1e8e4601cbdc7858783bd24f776082971d5"
BRANCH = "verification/current-product-managed-fixtures-source383-20261205"
WORKFLOW = ".github/workflows/current-product-hymt3-source.yml"
CASE_BLOB = "4c6003049b311c7d98301c38ab8978e02dcfdff3"
PRODUCT = {
    "commit": "4fbf6ead8c7d9d531e9a4fb5b91c88fef5732525",
    "tree": "a35cc0a0b54092396bd28f4dd2815b5a8451c625",
    "source_tree": "9e2d381fa8d26d5a1a050a0b8c24f6d48c848c12",
    "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
    "ci_check_blob": "67fe07711fbac9685945ef806ec3abab2b3bad39",
}
PHASES = ("identity", "common", "platform", "media", "loopback", "mixed", "final")
PINS = {
    "linux": {
        "job_id": 145683273194, "job_name": "Composed source / ubuntu-24.04",
        "id": 15934666416,
        "name": "composed-source-ubuntu-24.04-e6d452b73c0a8d101003c94c9c51e0f9cbcba703-1",
        "bytes": 37193932,
        "sha256": "49cec9f58ef59d919be5839f9f4f442b4bdb9f6e35e7c5fbffca1eb4cc6164c3",
    },
    "windows": {
        "job_id": 145683273425, "job_name": "Composed source / windows-2022",
        "id": 15935179969,
        "name": "composed-source-windows-2022-e6d452b73c0a8d101003c94c9c51e0f9cbcba703-1",
        "bytes": 436989,
        "sha256": "0c815187217c4a90d9a198596c9e34faea6493f9a121b29df221649b88617266",
    },
}
DEADLINE = time.monotonic() + 240
MAX_EXPANDED = 512 * 1024**2
MAX_JSON = 8 * 1024**2
ROOT = Path(__file__).resolve().parents[2]

def require(condition, message):
    if not condition:
        raise ValueError(message)

def require_artifact_pins():
    # A prospective collector must stop before any filesystem, Git or API work.
    message = "The source run, attempt or artifact pins are UNBOUND or malformed."
    require(type(RUN) is int and RUN > 0 and type(ATTEMPT) is int and ATTEMPT > 0, message)
    require(type(PINS) is dict and set(PINS) == {"linux", "windows"}, message)
    for platform, image in (("linux", "ubuntu-24.04"), ("windows", "windows-2022")):
        pin = PINS[platform]
        require(type(pin) is dict and set(pin) ==
                {"job_id", "job_name", "id", "name", "bytes", "sha256"}, message)
        require(all(type(pin[key]) is int and pin[key] > 0
                    for key in ("job_id", "id", "bytes")), message)
        require(pin["job_name"] == "Composed source / " + image
                and pin["name"] == "composed-source-" + image + "-" + CONTROL + "-" + str(ATTEMPT),
                message)
        digest = pin["sha256"]
        require(type(digest) is str and len(digest) == 64
                and all(char in "0123456789abcdef" for char in digest), message)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return None

def read_bounded(response, maximum):
    data = bytearray()
    while True:
        require(time.monotonic() < DEADLINE, "The fixed collection deadline expired.")
        block = response.read(min(65536, maximum + 1 - len(data)))
        require(time.monotonic() < DEADLINE, "The fixed collection deadline expired after response read.")
        if not block:
            return bytes(data)
        data.extend(block)
        require(len(data) <= maximum, "A response exceeded its byte bound.")


def close_owned_response(response, failure=None):
    """Close once and admit time only after close, retaining the first failure."""
    try:
        response.close()
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note("Response close also failed: " + type(error).__name__)
    try:
        require(time.monotonic() < DEADLINE,
                "The fixed collection deadline expired after response close.")
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note("Response close admission also failed: " + type(error).__name__)
    if failure is not None:
        raise failure

def read_owned_response(response, maximum):
    """Consume an acquired API response without letting close replace its error."""
    failure = None
    payload = None
    try:
        payload = read_bounded(response, maximum)
    except BaseException as error:
        failure = error
    close_owned_response(response, failure)
    return payload

def open_api(path, archive_bytes=0):
    require(path.startswith("/") and not path.startswith("//"), "Invalid API path.")
    request = urllib.request.Request("https://api.github.com/repos/" + REPOSITORY + path,
        headers={"Authorization": "Bearer " + os.environ["GH_READ_TOKEN"],
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    try:
        response = opener.open(request, timeout=25)
    except urllib.error.HTTPError as error:
        if not archive_bytes or error.code not in (301, 302, 303, 307, 308):
            close_owned_response(error, error)
            raise
        location = ""
        failure = None
        try:
            location = error.headers.get("Location", "")
        except BaseException as first:
            failure = first
        close_owned_response(error, failure)
        parsed = urllib.parse.urlsplit(location)
        host = (parsed.hostname or "").lower()
        require(parsed.scheme == "https" and not parsed.username and not parsed.password
                and parsed.port in (None, 443)
                and (host.endswith(".blob.core.windows.net")
                     or host.endswith(".actions.githubusercontent.com")),
                "The archive redirect is outside the admitted artifact hosts.")
        # The repository token is deliberately absent from the signed URL request.
        try:
            body = opener.open(urllib.request.Request(location), timeout=25)
        except urllib.error.HTTPError as error:
            close_owned_response(error, error)
            raise
        return read_owned_response(body, archive_bytes)
    return read_owned_response(response, archive_bytes or 1024**2)

def validate_binding(run, jobs, artifacts):
    require(run["id"] == RUN and run["head_sha"] == CONTROL
            and run["head_branch"] == BRANCH and type(run["run_attempt"]) is int
            and run["run_attempt"] == ATTEMPT and run["status"] == "completed"
            and run["conclusion"] == "success" and run["event"] == "push"
            and run["path"] == WORKFLOW and run["pull_requests"] == [],
            "The completed run, attempt or workflow changed.")
    require(jobs["total_count"] == 2 and len(jobs["jobs"]) == 2
            and {job["id"] for job in jobs["jobs"]} == {p["job_id"] for p in PINS.values()},
            "The original attempt-specific job inventory changed.")
    by_id = {job["id"]: job for job in jobs["jobs"]}
    for platform, pin in PINS.items():
        job = by_id[pin["job_id"]]
        require(job["run_id"] == RUN and job["head_sha"] == CONTROL
                and job["name"] == pin["job_name"] and job["status"] == "completed"
                and job["conclusion"] == "success",
                "A completed source job changed: " + platform)
        artifact = artifacts[platform]
        owner = artifact["workflow_run"]
        require(artifact["id"] == pin["id"] and artifact["name"] == pin["name"]
                and artifact["size_in_bytes"] == pin["bytes"]
                and artifact["digest"] == "sha256:" + pin["sha256"]
                and artifact["expired"] is False and owner["id"] == RUN
                and owner["head_sha"] == CONTROL and owner["head_branch"] == BRANCH,
                "A fixed source artifact changed: " + platform)

def source_identity():
    expected = os.environ.get("GITHUB_SHA", "")
    require(len(expected) == 40 and all(c in "0123456789abcdef" for c in expected),
            "The collector requires its literal selected source commit.")
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    def git(*args):
        raw = subprocess.check_output(["git", "--no-replace-objects", "-c", "core.fsmonitor=false",
            "-C", str(ROOT), *args], env=env, timeout=20)
        require(len(raw) <= 1024**2, "The collector source inventory exceeds its bound.")
        return raw.decode("utf-8").strip()
    require(git("rev-parse", "HEAD") == expected, "The collector source commit changed.")
    paths = (".github/workflows", "carr-library/src", "carr-library/bootstrap",
             "carr-library/scripts", "carr-library/tests", "carr-library/packaging",
             "carr-library/pyproject.toml")
    require(not git("status", "--porcelain=v1", "--untracked-files=all",
                    "--ignored=matching", "--", *paths),
            "The collector executable source contains changed or extra files.")
    return dict(commit=expected, tree=git("rev-parse", "HEAD^{tree}"), clean=True)


def read_binding():
    run = json.loads(open_api("/actions/runs/" + str(RUN)))
    jobs = json.loads(open_api("/actions/runs/" + str(RUN) + "/attempts/"
                               + str(ATTEMPT) + "/jobs?per_page=100"))
    artifacts = {key: json.loads(open_api("/actions/artifacts/" + str(pin["id"])))
                 for key, pin in PINS.items()}
    validate_binding(run, jobs, artifacts)
    return {"run": run, "jobs": jobs, "artifacts": artifacts}

def read_archive(raw, pin):
    require(len(raw) == pin["bytes"] and hashlib.sha256(raw).hexdigest() == pin["sha256"],
            "The complete ZIP differs from its fixed authenticated digest.")
    selected, inventory, seen = {}, [], set()
    names = {phase + ".json" for phase in PHASES}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(1 <= len(entries) <= 4096
                and sum(item.file_size for item in entries) <= MAX_EXPANDED,
                "The archive exceeds its entry or expanded byte bound.")
        for item in entries:
            path = PurePosixPath(item.filename)
            canonical = str(path) + ("/" if item.is_dir() else "")
            mode = stat.S_IFMT(item.external_attr >> 16)
            require(item.orig_filename == item.filename and item.filename == canonical
                    and item.filename.casefold() not in seen and not path.is_absolute()
                    and 1 <= len(path.parts) <= 16
                    and all(part not in ("", ".", "..") and ":" not in part for part in path.parts)
                    and "\\" not in item.filename and "\x00" not in item.filename
                    and not item.flag_bits & 1
                    and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and mode in (0, stat.S_IFREG, stat.S_IFDIR)
                    and (not item.is_dir() or item.file_size == 0),
                    "An original ZIP member is ambiguous or unsafe.")
            seen.add(item.filename.casefold())
            if item.filename in names:
                require(not item.is_dir() and 0 < item.file_size <= MAX_JSON,
                        "A selected phase JSON exceeds its bound.")
            # Consume every member to EOF so zipfile verifies every CRC.
            # Never extract or execute unselected binary/native material.
            with archive.open(item) as stream:
                payload = read_bounded(stream, item.file_size)
            require(len(payload) == item.file_size, "An original member length changed.")
            inventory.append({"path": item.filename, "bytes": len(payload),
                              "sha256": hashlib.sha256(payload).hexdigest(),
                              "crc32": item.CRC, "crc_verified": True})
            if item.filename in names:
                selected[item.filename] = payload
    require(set(selected) == names, "The seven original phase reports are incomplete.")
    return selected, inventory

def validate_reports(platform, selected):
    for phase in PHASES:
        report = json.loads(selected[phase + ".json"].decode("utf-8-sig"))
        expected = "NOT_SCHEDULED" if platform == "linux" and phase == "media" else "PASS"
        require(report["schema"] == 1 and report["phase"] == phase
                and report["status"] == expected and report["source_only"] is True,
                "A required original source report is unsuccessful.")
        before = report["identity_before"]
        require(before == report["identity_after"] and before["product"] == PRODUCT
                and before["control_commit"] == CONTROL
                and before["control_tree"] == CONTROL_TREE,
                "An original report source identity changed.")

def write_raw(path, raw):
    # Never normalize original JSON whitespace, line endings, Unicode or BOM.
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        written = stream.write(raw)
        require(written == len(raw), "An original report write was incomplete.")
        stream.flush()
        os.fsync(stream.fileno())
    require(path.read_bytes() == raw, "An original report readback changed.")

def emit_original(path, raw):
    size = 12288
    chunks = max(1, (len(raw) + size - 1) // size)
    for index in range(chunks):
        frame = {"path": path, "index": index, "chunks": chunks, "bytes": len(raw),
                 "sha256": hashlib.sha256(raw).hexdigest(),
                 "base64": base64.b64encode(raw[index * size:(index + 1) * size]).decode("ascii")}
        print("RES11_ORIGINAL_JSON " + json.dumps(frame, separators=(",", ":")), flush=True)

def main():
    require_artifact_pins()
    root = Path(os.environ["RUNNER_TEMP"]) / "composed-source-originals"
    root.mkdir(exist_ok=False)
    collector_before = source_identity()
    before = read_binding()
    manifest = {
        "schema": "resonance-composed-source-original-reports/1",
        "repository": REPOSITORY, "run_id": RUN, "run_attempt": ATTEMPT,
        "control_commit": CONTROL, "product_commit": PRODUCT["commit"],
        "case_manifest_blob": CASE_BLOB, "collector": collector_before, "status": "COLLECTED_ORIGINALS", "platforms": {},
        "scope": "Original source qualification only; no application/native acceptance claim.",
    }
    outputs = {}
    for platform, pin in PINS.items():
        raw = open_api("/actions/artifacts/" + str(pin["id"]) + "/zip", pin["bytes"])
        selected, inventory = read_archive(raw, pin)
        validate_reports(platform, selected)
        files = {}
        for name, payload in selected.items():
            relative = platform + "/" + name
            write_raw(root / relative, payload)
            files[relative] = {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
            outputs[relative] = payload
        write_raw(root / (platform + "-archive-inventory.json"),
                  (json.dumps(inventory, indent=2) + "\n").encode("utf-8"))
        manifest["platforms"][platform] = {
            "job_id": pin["job_id"],
            "original_artifact": {key: pin[key] for key in ("id", "name", "bytes", "sha256")},
            "files": files, "status": "COLLECTED_ORIGINALS",
        }
    after = read_binding()
    require(source_identity() == collector_before, "The collector source identity changed.")
    write_raw(root / "api-before.json", (json.dumps(before, indent=2) + "\n").encode("utf-8"))
    write_raw(root / "api-after.json", (json.dumps(after, indent=2) + "\n").encode("utf-8"))
    raw_manifest = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    write_raw(root / "manifest.json", raw_manifest)
    for path, payload in sorted(outputs.items()):
        emit_original(path, payload)
    emit_original("manifest.json", raw_manifest)
    print("RES11_ORIGINAL_COLLECTION " + json.dumps(
        {"status": "COLLECTED_ORIGINALS", "source_run": RUN, "attempt": ATTEMPT,
         "reports": len(outputs), "application_build": "NOT_RUN",
         "application_install": "NOT_RUN"}, separators=(",", ":")), flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
