"""Read the exact original TG27 artifact; never extract or execute received code."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
REPOSITORY_ID = 1341777614
RUN = 47254614852
ATTEMPT = 1
CONTROL = "ed585208df80ebbb2ede59a7ca90e97a44fc129e"
CONTROL_TREE = "c2a232cbcb3df8a526c16c84e73c41e9ce904c3f"
SOURCE_BRANCH = "verification/res09-translategemma27b-warmup-native-20261204"
SOURCE_WORKFLOW = ".github/workflows/res09-translategemma-warmup.yml"
BRANCH = "refs/heads/verification/res09-translategemma27b-warmup-evidence-20261204"
ARTIFACT = 15802369317
ARTIFACT_NAME = "res09-translategemma27b-warmup-windows-" + CONTROL + "-1"
ARCHIVE_BYTES = 167535
ARCHIVE_SHA256 = "446a1a8c5fa80c73b761e5215f88bc55b1c069e0c7ca459bd718327a6e9a2b3c"
ROOT = Path(__file__).resolve().parents[2]
CHUNK = 6144
MAX_MEMBERS = 256
MAX_MEMBER = 8 * 1024**2
MAX_EXPANDED = 32 * 1024**2
MAX_JSON = 1024**2
DEADLINE = time.monotonic() + 240


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(first, later, label):
    if first is None:
        return later
    if later is not first:
        try:
            first.add_note(label + ": " + type(later).__name__ + ": " + str(later))
        except BaseException:
            pass
    return first


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "An original API response contains duplicate JSON keys.")
            result[key] = value
        return result
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return None


def read_bounded(response, maximum):
    data = bytearray()
    while True:
        require(time.monotonic() < DEADLINE, "The fixed collection deadline expired.")
        block = response.read(min(65536, maximum + 1 - len(data)))
        if not block:
            return bytes(data)
        data.extend(block)
        require(len(data) <= maximum, "An original response exceeded its byte bound.")


def consume(response, maximum):
    first, raw = None, None
    try:
        raw = read_bounded(response, maximum)
    except BaseException as error:
        first = error
    try:
        response.close()
    except BaseException as error:
        first = retain(first, error, "Original response close also failed")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return raw


def open_api(path, archive_bytes=0):
    require(path.startswith("/") and not path.startswith("//"), "Invalid own-repository API path.")
    request = urllib.request.Request("https://api.github.com/repos/" + REPOSITORY + path,
        headers={"Authorization": "Bearer " + os.environ["GH_READ_TOKEN"],
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    try:
        response = opener.open(request, timeout=25)
    except urllib.error.HTTPError as error:
        if not archive_bytes or error.code not in (301, 302, 303, 307, 308):
            try:
                error.close()
            except BaseException as later:
                retain(error, later, "Original API error close also failed")
            raise
        location = error.headers.get("Location", "")
        error.close()
        parsed = urllib.parse.urlsplit(location)
        host = (parsed.hostname or "").lower()
        require(parsed.scheme == "https" and not parsed.username and not parsed.password
                and parsed.port in (None, 443) and not parsed.fragment
                and (host.endswith(".blob.core.windows.net")
                     or host.endswith(".actions.githubusercontent.com")),
                "The original artifact redirect is outside the admitted HTTPS artifact hosts.")
        # Never forward the repository token to a signed artifact URL.
        response = opener.open(urllib.request.Request(location), timeout=25)
    return consume(response, archive_bytes or MAX_JSON)


def validate_binding(run, artifact):
    require(run.get("id") == RUN and run.get("head_sha") == CONTROL
            and run.get("head_branch") == SOURCE_BRANCH
            and type(run.get("run_attempt")) is int and run["run_attempt"] == ATTEMPT
            and run.get("status") == "completed" and run.get("conclusion") == "failure"
            and run.get("event") == "push" and run.get("path") == SOURCE_WORKFLOW
            and run.get("pull_requests") == []
            and run.get("repository", {}).get("id") == REPOSITORY_ID
            and run.get("repository", {}).get("full_name") == REPOSITORY,
            "The exact completed original failed run or attempt changed.")
    owner = artifact.get("workflow_run", {})
    require(artifact.get("id") == ARTIFACT and artifact.get("name") == ARTIFACT_NAME
            and artifact.get("size_in_bytes") == ARCHIVE_BYTES
            and artifact.get("digest") == "sha256:" + ARCHIVE_SHA256
            and artifact.get("expired") is False
            and owner.get("id") == RUN and owner.get("head_sha") == CONTROL
            and owner.get("head_branch") == SOURCE_BRANCH
            and owner.get("repository_id") == REPOSITORY_ID
            and owner.get("head_repository_id") == REPOSITORY_ID,
            "The fixed original Windows artifact identity or ownership changed.")
    return dict(repository=REPOSITORY, run_id=RUN, run_attempt=ATTEMPT,
        source_commit=CONTROL, source_branch=SOURCE_BRANCH, original_run_conclusion="failure",
        artifact_id=ARTIFACT, name=ARTIFACT_NAME, bytes=ARCHIVE_BYTES, sha256=ARCHIVE_SHA256)


def read_binding():
    run = open_api("/actions/runs/" + str(RUN) + "/attempts/" + str(ATTEMPT))
    artifact = open_api("/actions/artifacts/" + str(ARTIFACT))
    identity = validate_binding(decode(run), decode(artifact))
    return identity, {"run.json": run, "artifact.json": artifact}


def source_identity():
    expected = os.environ.get("GITHUB_SHA", "")
    require(len(expected) == 40 and all(c in "0123456789abcdef" for c in expected),
            "The collector requires its literal selected source commit.")
    tool = shutil.which("git")
    require(tool is not None and Path(tool).is_absolute() and Path(tool).is_file(),
            "The existing absolute host Git tool is unavailable.")
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith("GIT_")
           and key.upper() not in {"GH_READ_TOKEN", "GITHUB_TOKEN", "GH_TOKEN", "ACTIONS_RUNTIME_TOKEN"}}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1",
               GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    def git(*args):
        result = subprocess.run([tool, "--no-replace-objects", "-c", "core.fsmonitor=false",
            "-C", str(ROOT), *args], env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, check=True)
        require(len(result.stdout) <= MAX_JSON and len(result.stderr) <= MAX_JSON,
                "The read-only collector source inventory exceeds its bound.")
        return result.stdout.decode("utf-8").strip()
    require(git("rev-parse", "HEAD") == expected, "The collector source commit changed.")
    require(git("rev-parse", "HEAD^1") == CONTROL
            and git("rev-parse", "HEAD^1^{tree}") == CONTROL_TREE,
            "The collector must be a direct child of its exact source tree.")
    require(git("rev-parse", "HEAD^:carr-library/src")
            == git("rev-parse", "HEAD:carr-library/src"),
            "A read-only collector must preserve the complete application source tree.")
    require(not git("status", "--porcelain=v1", "--untracked-files=all", "--ignored=matching"),
            "The collector source contains changed or extra files.")
    return dict(commit=expected, tree=git("rev-parse", "HEAD^{tree}"), clean=True)


def read_archive(raw, *, expected_bytes=ARCHIVE_BYTES, expected_sha256=ARCHIVE_SHA256):
    require(type(raw) is bytes and len(raw) == expected_bytes
            and hashlib.sha256(raw).hexdigest() == expected_sha256,
            "The complete original ZIP differs from its fixed authenticated bytes.")
    selected, inventory, aliases, files, dirs, seen = {}, [], {}, set(), set(), set()
    archive, first = None, None
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
        entries = archive.infolist()
        require(1 <= len(entries) <= MAX_MEMBERS
                and sum(item.file_size for item in entries) <= MAX_EXPANDED,
                "The complete original archive exceeds its entry or expanded bound.")
        for item in entries:
            path = PurePosixPath(item.filename)
            canonical = str(path) + ("/" if item.is_dir() else "")
            mode = stat.S_IFMT(item.external_attr >> 16)
            require(item.orig_filename == item.filename and item.filename == canonical
                    and item.filename not in seen and not path.is_absolute()
                    and 1 <= len(path.parts) <= 16
                    and all(part not in ("", ".", "..") and ":" not in part for part in path.parts)
                    and "\\" not in item.filename and not any(ord(c) < 32 for c in item.filename)
                    and not item.flag_bits & 1
                    and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and mode in (0, stat.S_IFREG, stat.S_IFDIR)
                    and 0 <= item.file_size <= MAX_MEMBER
                    and (not item.is_dir() or item.file_size == 0),
                    "An original archive member is ambiguous, unsafe or oversized.")
            seen.add(item.filename)
            for depth in range(1, len(path.parts) + 1):
                prefix = "/".join(path.parts[:depth])
                key = unicodedata.normalize("NFC", prefix).casefold()
                require(aliases.setdefault(key, prefix) == prefix, "Original archive path aliases differ.")
                if depth < len(path.parts):
                    dirs.add(prefix)
            (dirs if item.is_dir() else files).add(str(path))
        require(not files.intersection(dirs), "An original archive file is also a directory.")
        for item in entries:
            payload = consume(archive.open(item), item.file_size)
            require(len(payload) == item.file_size, "An original archive member changed length.")
            selected[item.filename] = payload
            inventory.append(dict(path=item.filename, bytes=len(payload),
                sha256=hashlib.sha256(payload).hexdigest(), crc32=item.CRC,
                crc_verified=True, directory=item.is_dir()))
    except BaseException as error:
        first = error
    if archive is not None:
        try:
            archive.close()
        except BaseException as error:
            first = retain(first, error, "Original archive close also failed")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    require(len(selected) == len(inventory), "Every original archive member must be retained.")
    return selected, inventory


def emit_frame(value, output=None):
    output = sys.stdout if output is None else output
    line = "RES09_TG27_ORIGINAL " + json.dumps(value, ensure_ascii=True, sort_keys=True,
        separators=(",", ":"), allow_nan=False) + "\n"
    require(len(line.encode("ascii")) <= 16384, "An original transport frame exceeds its bound.")
    require(output.write(line) == len(line), "An original transport frame write was incomplete.")
    output.flush()


def emit_original(path, raw, output=None):
    identity = dict(path=path, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                    chunks=(len(raw) + CHUNK - 1) // CHUNK)
    emit_frame(dict(kind="file", **identity), output)
    for index, offset in enumerate(range(0, len(raw), CHUNK)):
        emit_frame(dict(kind="data", path=path, index=index,
            base64=base64.b64encode(raw[offset:offset + CHUNK]).decode("ascii")), output)
    emit_frame(dict(kind="complete", **identity), output)


def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1
            and sys.version_info[:3] == (3, 11, 9)
            and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
            and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_REF") == BRANCH,
            "Use the one reviewed hosted read-only collector.")
    before_source = source_identity()
    before, before_raw = read_binding()
    raw = open_api("/actions/artifacts/" + str(ARTIFACT) + "/zip", ARCHIVE_BYTES)
    members, inventory = read_archive(raw)
    after, after_raw = read_binding()
    require(after == before, "The exact original metadata binding changed during its read.")
    after_source = source_identity()
    require(after_source == before_source, "The complete collector source changed.")
    manifest = dict(schema="resonance-tg27-original-artifact-collection/1",
        status="COLLECTED_ORIGINALS", collector=before_source, original=before,
        archive_inventory=inventory, full_crc="PASS", complete_original_zip=True,
        original_run_conclusion="failure", source_native_outcomes="RETAINED_WITHOUT_PROMOTION",
        application_build="NOT_RUN", application_install="NOT_RUN", model_execution="NOT_RUN")
    emit_original("original-artifact.zip", raw)
    for name, payload in sorted(members.items()):
        emit_original("members/" + name, payload)
    for phase, values in (("before", before_raw), ("after", after_raw)):
        for name, payload in sorted(values.items()):
            emit_original("api-" + phase + "/" + name, payload)
    emit_original("manifest.json", (json.dumps(manifest, ensure_ascii=True,
        sort_keys=True, indent=2) + "\n").encode("ascii"))
    emit_frame(dict(kind="collection-complete", status="COLLECTED_ORIGINALS",
        collector_commit=os.environ["GITHUB_SHA"], original_run=RUN, original_attempt=ATTEMPT,
        archive_sha256=ARCHIVE_SHA256, members=len(members), files=len(members) + 6,
        full_crc="PASS", original_run_conclusion="failure"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
