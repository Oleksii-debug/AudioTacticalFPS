"""Recover the fixed public core artifact as exact raw originals in small shards.

This collector neither reruns the source/native qualification nor readmits its
application result. Its inventory is derived from the authenticated artifact;
the unavailable original job-log inventory is not reconstructed or invented.

ZIP/framing structure derives from public read_composed_source_originals.py
6980b50c6223e39714785384af40125a59224b57 and the public bc88f24f binary collector.
Only the exact public 3de555 HTTP owner classes are reused, under the one
collector deadline. No prerequisite download, installer or native API is called.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
import hashlib
import http.client
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import ssl
import stat
import subprocess
import sys
import time
import types
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
SOURCE = {
    "run_id": 47530013610, "run_attempt": 1, "job_id": 145704862040,
    "job_name": "Windows / actual public current-core Inno lifecycle",
    "commit": "17e9b2d5b7bd23ec794f08dc237303a3edee0b39",
    "tree": "eebdcc9e1a968f286a116703f7fd300531f78462",
    "branch": "verification/current-public-core-inno-observer-trace-20261205",
    "workflow": ".github/workflows/current-public-core-inno.yml",
}
PRODUCT = {
    "commit": "4fbf6ead8c7d9d531e9a4fb5b91c88fef5732525",
    "tree": "a35cc0a0b54092396bd28f4dd2815b5a8451c625",
    "source_tree": "9e2d381fa8d26d5a1a050a0b8c24f6d48c848c12",
    "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
}
ARTIFACT = {
    "id": 15936269640, "name": "public-current-core-inno-originals-47530013610-1",
    "bytes": 1542356,
    "sha256": "db7193efaad7188a357ccf46d78ab2f2f4d5c411b8559e9ca5b9f25c2eefd898",
}
BRANCH = "verification/current-public-core-inno-originals-retry-20261205"
WORKFLOW = ".github/workflows/current-public-core-inno-originals.yml"
SCRIPT = "carr-library/scripts/collect_public_core_inno_originals.py"
TEST = "carr-library/tests/packaging/test_public_core_inno_originals.py"
HTTP_SOURCE = "carr-library/packaging/setup_local_native.py"
FIXED_SOURCES = {
    HTTP_SOURCE: "3de555288b2b1f4e64d492fc12c8e43b9726035f",
    "carr-library/scripts/qualify_public_core_inno.py": "772de8f3344a0e49217b41cfeb61a7db349877ca",
    "carr-library/scripts/windows_standard_installer_smoke_trace.py": "4075580b6d13a41c371a73a41c1ec75c2febe51d",
    ".github/workflows/current-public-core-inno.yml": "903241fa22d4aac9e77ecf65993ce19abc3f008c",
}
SOURCE_PATHS = (SCRIPT, TEST, WORKFLOW, *FIXED_SOURCES)
ROOT = Path(__file__).absolute().parents[2]
SECONDS = 240
MAX_ORIGINALS = 32 * 1024**2
MAX_FILE = 16 * 1024**2
MAX_SOURCE = 1024**2
MAX_API_SNAPSHOT = 512 * 1024
MAX_MANIFEST = 512 * 1024
CHUNK = 6144
SHARD_CHUNKS = 128
MAX_FRAME = 16384
MAX_PRIMARY = 4 * 1024**2
SCOPE = "AUTHENTICATED_ARTIFACT_BYTES_ONLY_NOT_NATIVE_OR_SOURCE_ACCEPTANCE"
ORIGINALS = (
    "control-before/stdout.log",
    "control-before/stderr.log",
    "product-before/stdout.log",
    "product-before/stderr.log",
    "product-status-before/stdout.log",
    "product-status-before/stderr.log",
    "control-status-before/stdout.log",
    "control-status-before/stderr.log",
    "product-tree/stdout.log",
    "product-tree/stderr.log",
    "tools/stdout.log",
    "tools/stderr.log",
    "dependencies/stdout.log",
    "dependencies/stderr.log",
    "application/stdout.log",
    "application/stderr.log",
    "zig/stdout.log",
    "zig/stderr.log",
    "launcher/stdout.log",
    "launcher/stderr.log",
    "inno/stdout.log",
    "inno/stderr.log",
    "bundle/stdout.log",
    "bundle/stderr.log",
    "prerequisite/stdout.log",
    "prerequisite/stderr.log",
    "compile/stdout.log",
    "compile/stderr.log",
    "lifecycle/stdout.log",
    "lifecycle/stderr.log",
    "product-status-after/stdout.log",
    "product-status-after/stderr.log",
    "control-status-after/stdout.log",
    "control-status-after/stderr.log",
    "product-after/stdout.log",
    "product-after/stderr.log",
    "control-after/stdout.log",
    "control-after/stderr.log",
    "lifecycle/busy-repair-process.log",
    "lifecycle/busy-repair.log",
    "lifecycle/busy-uninstall-process.log",
    "lifecycle/busy-uninstall.log",
    "lifecycle/create-library.log",
    "lifecycle/foreign-shortcut-process.log",
    "lifecycle/foreign-shortcut.log",
    "lifecycle/inspect-shortcuts.ps1",
    "lifecycle/install-process.log",
    "lifecycle/install.log",
    "lifecycle/installed-native-check.log",
    "lifecycle/installed-native-self-test.log",
    "lifecycle/modified-uninstall-process.log",
    "lifecycle/modified-uninstall.log",
    "lifecycle/native-prelaunch-refused.log",
    "lifecycle/repair-process.log",
    "lifecycle/repair.log",
    "lifecycle/repaired-native-check.log",
    "lifecycle/result.json",
    "lifecycle/shortcuts-process.log",
    "lifecycle/shortcuts.json",
    "lifecycle/uninstall-process.log",
    "lifecycle/uninstall-residual.json",
    "lifecycle/uninstall.log",
    "bundle/bundle-manifest.json",
    "bundle/application-source.json",
    "bundle/install.lock",
    "bundle/runtime-sbom.cdx.json",
    "bundle/python-provenance.json",
    "bundle/native-launcher-build.json",
    "before.json",
    "after.json",
    "result.json",
    "controller.json",
    "setup-build.json",
    "toolchain-receipt.json",
    "launcher-build.json",

)
DIRECTORIES = tuple(dict.fromkeys(str(PurePosixPath(name).parent) + "/"
                                 for name in ORIGINALS if "/" in name))
MAX_ENTRIES = len(ORIGINALS) + len(DIRECTORIES)
MAX_GLOBAL_CHUNKS = (MAX_ORIGINALS + CHUNK - 1) // CHUNK + len(ORIGINALS) - 1
MAX_SHARDS = (MAX_GLOBAL_CHUNKS + SHARD_CHUNKS - 1) // SHARD_CHUNKS
API_ROUTES = {
    "run": "/actions/runs/" + str(SOURCE["run_id"]),
    "jobs": "/actions/runs/" + str(SOURCE["run_id"]) + "/attempts/"
            + str(SOURCE["run_attempt"]) + "/jobs?per_page=100",
    "artifact": "/actions/artifacts/" + str(ARTIFACT["id"]),
    "zip": "/actions/artifacts/" + str(ARTIFACT["id"]) + "/zip",
}
META_PATHS = tuple("api-" + when + "/" + role + ".json"
                  for when in ("before", "after") for role in ("run", "jobs", "artifact"))
PREFIXES = ("PUBLIC_CORE_ARCHIVE_META_CHUNK", "PUBLIC_CORE_ARCHIVE_ORIGINAL_CHUNK",
            "PUBLIC_CORE_ARCHIVE_SHARD", "PUBLIC_CORE_ARCHIVE_COLLECTION")


def require(value, message):
    if not value:
        raise ValueError(message)


def keep(first, later, label):
    if first is None:
        return later
    try:
        first.add_note(label + ": " + type(later).__name__)
    except BaseException:
        pass
    return first


def fingerprint(raw):
    require(type(raw) is bytes, "A byte fingerprint requires original bytes.")
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
        git_blob=hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest())


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False,
                       separators=(",", ":")) + "\n").encode("ascii")


def unique(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, "Duplicate API JSON member.")
        value[key] = item
    return value


def decode(raw):
    return json.loads(raw.decode("utf-8-sig", errors="strict"), object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite API JSON.")))


class Window:
    def __init__(self):
        self.start = time.monotonic()
        self.deadline = self.start + SECONDS

    def check(self):
        if time.monotonic() >= self.deadline:
            raise TimeoutError("The original240-second collection window expired.")

    def remaining(self, maximum=15):
        self.check()
        value = min(maximum, self.deadline - time.monotonic())
        require(value > 0, "No time remains in the original collection window.")
        return value


@contextmanager
def owned(resource, window):
    first = None
    try:
        yield resource
    except BaseException as error:
        first = error
    try:
        resource.close()
    except BaseException as error:
        first = keep(first, error, "Owned resource close")
    try:
        window.check()
    except BaseException as error:
        first = keep(first, error, "Original window after close")
    if first is not None:
        raise first


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns)


def ordinary(path, *, directory=False):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path, "An ordinary canonical path is required.")
    for item in (path, *path.parents):
        info = item.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Links and reparse points are not admitted.")
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) if directory else
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "The ordinary path type changed.")
    return info


def read_file(path, window, maximum=MAX_SOURCE):
    window.check()
    before = ordinary(path)
    require(0 <= before.st_size <= maximum, "A complete source file exceeds its bound.")
    stream, first, raw = None, None, None
    try:
        stream = Path(path).open("rb")
        opened = os.fstat(stream.fileno())
        require(stamp(opened) == stamp(before), "A source file changed during open.")
        parts, total = [], 0
        while True:
            window.check()
            block = stream.read(min(65536, maximum + 1 - total))
            if block:
                parts.append(block)
                total += len(block)
            window.check()
            require(total <= maximum, "A source file grew past its bound.")
            if not block:
                break
        raw = b"".join(parts)
        require(len(raw) == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(opened),
                "A source descriptor changed during read.")
    except BaseException as error:
        first = error
    if stream is not None:
        try:
            stream.close()
        except BaseException as error:
            first = keep(first, error, "Source reader close")
    try:
        require(stamp(ordinary(path)) == stamp(before), "A source path changed after close.")
        window.check()
    except BaseException as error:
        first = keep(first, error, "Source after-close admission")
    if first is not None:
        raise first
    return raw


def require_pins():
    require(len(ORIGINALS) == len(set(ORIGINALS)) == 75
            and len(DIRECTORIES) == 19 and MAX_ENTRIES == 94
            and MAX_GLOBAL_CHUNKS == 5536 and MAX_SHARDS == 44,
            "The fixed complete original geometry changed.")
    require(all(type(SOURCE[key]) is int and SOURCE[key] > 0
                for key in ("run_id", "run_attempt", "job_id"))
            and all(re.fullmatch("[0-9a-f]{40}", SOURCE[key]) for key in ("commit", "tree"))
            and type(ARTIFACT["id"]) is int and ARTIFACT["id"] > 0
            and type(ARTIFACT["bytes"]) is int and 0 < ARTIFACT["bytes"] <= 2 * 1024**2
            and re.fullmatch("[0-9a-f]{64}", ARTIFACT["sha256"])
            and ARTIFACT["name"] == "public-current-core-inno-originals-"
                + str(SOURCE["run_id"]) + "-" + str(SOURCE["run_attempt"]),
            "The fixed original run/artifact binding is UNBOUND or malformed.")


def collection_environment():
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_REF") == "refs/heads/" + BRANCH
            and os.environ.get("GITHUB_WORKFLOW_REF") ==
                REPOSITORY + "/" + WORKFLOW + "@refs/heads/" + BRANCH,
            "Only the selected public artifact collection workflow is admitted.")
    result = dict(repository=REPOSITORY, commit=os.environ.get("GITHUB_SHA", ""),
        run_id=os.environ.get("GITHUB_RUN_ID", ""), run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT", ""),
        branch=BRANCH, workflow=WORKFLOW)
    require(re.fullmatch("[0-9a-f]{40}", result["commit"])
            and all(re.fullmatch("[1-9][0-9]*", result[key]) for key in ("run_id", "run_attempt")),
            "The actual collector execution identity is incomplete.")
    require(sys.platform == "linux" and platform.python_implementation() == "CPython"
            and sys.version_info[:3] == (3, 11, 9) and sys.flags.isolated == 1
            and sys.flags.utf8_mode == 1 and sys.dont_write_bytecode,
            "Use the fixed isolated Linux CPython3.11.9 collector.")
    return result


def source_identity(window, execution):
    ordinary(ROOT, directory=True)
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    environment.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
                       GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    def git(*arguments):
        window.check()
        result = subprocess.run(["git", "--no-replace-objects", "-c", "core.fsmonitor=false",
            "-C", str(ROOT), *arguments], env=environment, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=window.remaining(15), check=False)
        window.check()
        require(result.returncode == 0 and len(result.stdout) <= MAX_SOURCE
                and len(result.stderr) <= MAX_SOURCE, "The bounded source identity command failed.")
        return result.stdout
    require(git("rev-parse", "HEAD").decode("ascii").strip() == execution["commit"],
            "The actual collector checkout changed.")
    tree = git("rev-parse", "HEAD^{tree}").decode("ascii").strip()
    require(re.fullmatch("[0-9a-f]{40}", tree), "A genuine collector tree is required.")
    require(not git("status", "--porcelain=v1", "--untracked-files=all", "--ignored=matching",
                    "--", *SOURCE_PATHS), "A collection source contains changed or extra files.")
    listing = git("ls-tree", "-z", "HEAD", "--", *SOURCE_PATHS)
    rows = {}
    for item in listing.split(b"\0"):
        if item:
            metadata, path = item.split(b"\t", 1)
            mode, kind, digest = metadata.decode("ascii").split(" ")
            name = path.decode("utf-8", errors="strict")
            require(mode == "100644" and kind == "blob" and name in SOURCE_PATHS and name not in rows,
                    "The exact collection source tree changed.")
            rows[name] = digest
    require(set(rows) == set(SOURCE_PATHS), "The complete collection source closure is missing.")
    files = []
    for name in SOURCE_PATHS:
        raw = read_file(ROOT / name, window)
        actual = fingerprint(raw)
        require(actual["git_blob"] == rows[name]
                and (name not in FIXED_SOURCES or rows[name] == FIXED_SOURCES[name]),
                "An exact collection source blob changed.")
        files.append(dict(path=name, **actual))
    return dict(**execution, tree=tree, files=files)


@contextmanager
def http_source(window):
    path = ROOT / HTTP_SOURCE
    before = read_file(path, window)
    require(fingerprint(before)["git_blob"] == FIXED_SOURCES[HTTP_SOURCE],
            "The exact public HTTP owner source changed.")
    name = "_public_core_original_http_owner"
    require(name not in sys.modules, "The HTTP source module name is already occupied.")
    module, first = types.ModuleType(name), None
    module.__file__ = str(path)
    sys.modules[name] = module
    try:
        exec(compile(before, str(path), "exec"), module.__dict__)
        window.check()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
            module._Redirects(), module._DownloadHTTPS(context=context))
        window.check()
        yield opener
    except BaseException as error:
        first = error
    try:
        require(sys.modules.get(name) is module, "The owned HTTP source module was replaced.")
        del sys.modules[name]
    except BaseException as error:
        first = keep(first, error, "HTTP module removal")
    try:
        require(read_file(path, window) == before, "The original HTTP source changed after use.")
        window.check()
    except BaseException as error:
        first = keep(first, error, "HTTP source closure")
    if first is not None:
        raise first


def response_body(response, maximum, window, partial):
    require(isinstance(response, http.client.HTTPResponse), "The ordinary owned HTTPS response is required.")
    require(not response.headers.get_all("Transfer-Encoding", []),
            "Transfer-Encoding is outside this fixed artifact reader.")
    encodings = response.headers.get_all("Content-Encoding", [])
    require(not encodings or len(encodings) == 1 and encodings[0].strip().lower() == "identity",
            "The response must preserve original bytes.")
    lengths = response.headers.get_all("Content-Length", [])
    declared = None
    if lengths:
        require(len(lengths) == 1 and lengths[0].isascii() and lengths[0].isdigit()
                and int(lengths[0]) <= maximum, "The response declared size is invalid.")
        declared = int(lengths[0])
    while declared is None or len(partial) < declared:
        window.check()
        sock = getattr(getattr(response.fp, "raw", None), "_sock", None)
        require(sock is not None and callable(getattr(sock, "settimeout", None)),
                "An owned response socket is required.")
        sock.settimeout(window.remaining(15))
        block = response.read1(min(65536, maximum + 1 - len(partial)))
        if block:
            partial.extend(block)
        window.check()
        require(len(partial) <= maximum, "A response exceeded its original byte bound.")
        if not block:
            break
    require(declared is None or len(partial) == declared, "The response ended before its declared length.")
    window.check()
    return bytes(partial)


def signed_artifact_url(value):
    require(type(value) is str and 0 < len(value) <= 16384, "An ordinary signed artifact URL is required.")
    parsed = urllib.parse.urlsplit(value)
    host = (parsed.hostname or "").lower()
    require(parsed.scheme == "https" and parsed.username is None and parsed.password is None
            and parsed.port in (None, 443) and not parsed.fragment
            and (host.endswith(".blob.core.windows.net") or host.endswith(".actions.githubusercontent.com")),
            "The artifact redirect left the fixed storage hosts.")
    return value


def open_response(opener, request, window):
    request._resonance_download_deadline = window.deadline
    try:
        response = opener.open(request, timeout=window.remaining(15))
    except urllib.error.HTTPError as error:
        with owned(error, window):
            raise error
    return response


def api_get(role, maximum, opener, window, partial):
    require(role in API_ROUTES and type(maximum) is int and 0 < maximum <= 2 * 1024**2,
            "Only one of the four fixed read-only API routes is admitted.")
    token = os.environ.get("GH_READ_TOKEN", "")
    require(type(token) is str and 0 < len(token) <= 16384 and token.isascii()
            and all(33 <= ord(char) <= 126 for char in token), "The read token is absent or malformed.")
    request = urllib.request.Request("https://api.github.com/repos/" + REPOSITORY + API_ROUTES[role],
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "Accept-Encoding": "identity", "X-GitHub-Api-Version": "2022-11-28",
                 "User-Agent": "Resonance-public-core-original-recovery"})
    location = None
    with owned(open_response(opener, request, window), window) as response:
        if role == "zip" and response.status in (301, 302, 303, 307, 308):
            locations = response.headers.get_all("Location", [])
            require(len(locations) == 1, "The artifact redirect is missing or ambiguous.")
            location = signed_artifact_url(locations[0])
            # Do not drain redirect bodies. Close the API response before the next request.
        else:
            require(response.status == 200, "The fixed API response was not successful.")
            return response_body(response, maximum, window, partial)
    # A new request has no API token, cookies or inherited headers. A further redirect is refused.
    redirected = urllib.request.Request(location, headers={"Accept-Encoding": "identity",
        "User-Agent": "Resonance-public-core-original-recovery"})
    with owned(open_response(opener, redirected, window), window) as response:
        require(response.status == 200, "The signed artifact response was not successful.")
        return response_body(response, maximum, window, partial)


def validate_binding(run, jobs, artifact):
    require(type(run) is dict and run.get("id") == SOURCE["run_id"]
            and type(run.get("run_attempt")) is int and run["run_attempt"] == SOURCE["run_attempt"]
            and run.get("head_sha") == SOURCE["commit"] and run.get("head_branch") == SOURCE["branch"]
            and run.get("path") == SOURCE["workflow"] and run.get("event") == "push"
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and run.get("pull_requests") == []
            and run.get("repository", {}).get("full_name") == REPOSITORY,
            "The original successful source run identity changed.")
    require(type(jobs) is dict and jobs.get("total_count") == 1
            and type(jobs.get("jobs")) is list and len(jobs["jobs"]) == 1,
            "The exact attempt-specific source job list changed.")
    job = jobs["jobs"][0]
    require(job.get("id") == SOURCE["job_id"] and job.get("run_id") == SOURCE["run_id"]
            and job.get("head_sha") == SOURCE["commit"] and job.get("name") == SOURCE["job_name"]
            and job.get("status") == "completed" and job.get("conclusion") == "success",
            "The original native job metadata changed.")
    require(type(artifact) is dict and artifact.get("id") == ARTIFACT["id"]
            and artifact.get("name") == ARTIFACT["name"] and artifact.get("size_in_bytes") == ARTIFACT["bytes"]
            and artifact.get("digest") == "sha256:" + ARTIFACT["sha256"] and artifact.get("expired") is False
            and artifact.get("workflow_run", {}).get("id") == SOURCE["run_id"]
            and artifact["workflow_run"].get("head_sha") == SOURCE["commit"]
            and artifact["workflow_run"].get("head_branch") == SOURCE["branch"],
            "The fixed original artifact metadata changed.")


def api_snapshot(when, opener, window, emitter):
    require(when in ("before", "after"), "An undeclared API observation was requested.")
    originals, total = {}, 0
    for role in ("run", "jobs", "artifact"):
        partial, raw, first = bytearray(), None, None
        name = "api-" + when + "/" + role + ".json"
        try:
            raw = api_get(role, MAX_API_SNAPSHOT - total, opener, window, partial)
        except BaseException as error:
            first = error
        if first is not None:
            if partial:
                try:
                    emitter.metadata(name, bytes(partial[:MAX_API_SNAPSHOT - total]), complete=False)
                except BaseException as error:
                    first = keep(first, error, "Partial API original emission")
            raise first
        total += len(raw)
        require(total <= MAX_API_SNAPSHOT, "The raw API snapshot exceeds its aggregate bound.")
        emitter.metadata(name, raw, complete=True)
        originals[role] = raw
    values = {name: decode(raw) for name, raw in originals.items()}
    validate_binding(values["run"], values["jobs"], values["artifact"])
    return originals


def read_archive(raw, window):
    require(type(raw) is bytes and len(raw) == ARTIFACT["bytes"]
            and hashlib.sha256(raw).hexdigest() == ARTIFACT["sha256"],
            "The complete artifact ZIP differs from its fixed original fingerprint.")
    selected, inventory, seen = {}, [], set()
    with owned(io.BytesIO(raw), window) as buffer:
        with owned(zipfile.ZipFile(buffer), window) as archive:
            entries = archive.infolist()
            require(1 <= len(entries) <= MAX_ENTRIES
                    and sum(item.file_size for item in entries) <= MAX_ORIGINALS,
                    "The original ZIP exceeds its fixed entry or expanded-byte bound.")
            for item in entries:
                window.check()
                path = PurePosixPath(item.filename)
                directory = item.is_dir()
                canonical = str(path) + ("/" if directory else "")
                mode = stat.S_IFMT(item.external_attr >> 16)
                require(item.orig_filename == item.filename and item.filename == canonical
                        and not path.is_absolute() and "\\" not in item.filename and "\0" not in item.filename
                        and all(part not in ("", ".", "..") and ":" not in part for part in path.parts)
                        and item.filename.casefold() not in seen and not item.flag_bits & 0x41
                        and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and 0 <= item.compress_size <= len(raw)
                        and (item.filename in DIRECTORIES and mode in (0, stat.S_IFDIR) and item.file_size == 0
                             if directory else item.filename in ORIGINALS and mode in (0, stat.S_IFREG)
                             and 0 <= item.file_size <= MAX_FILE),
                        "A ZIP member is undeclared, ambiguous or unsafe.")
                seen.add(item.filename.casefold())
                with owned(archive.open(item), window) as stream:
                    body = bytearray()
                    while True:
                        window.check()
                        part = stream.read(min(65536, item.file_size + 1 - len(body)))
                        if part:
                            body.extend(part)
                        window.check()
                        require(len(body) <= item.file_size, "A ZIP member grew beyond its declared size.")
                        if not part:
                            break
                    require(len(body) == item.file_size, "A ZIP member ended before its declared size.")
                    payload = bytes(body)
                inventory.append(dict(path=item.filename, kind="directory" if directory else "file",
                    **fingerprint(payload), crc32=item.CRC, crc_verified=True))
                if not directory:
                    selected[item.filename] = payload
    require(set(selected) <= set(ORIGINALS) and sum(map(len, selected.values())) <= MAX_ORIGINALS,
            "The complete original selection exceeds its fixed scope.")
    window.check()
    return selected, inventory


def build_manifest(selected, inventory, collector):
    require(type(selected) is dict and set(selected) <= set(ORIGINALS)
            and all(type(raw) is bytes and len(raw) <= MAX_FILE for raw in selected.values())
            and sum(map(len, selected.values())) <= MAX_ORIGINALS,
            "Only the exact bounded original paths enter the shard plan.")
    rows, chunks = [], 0
    for name in ORIGINALS:
        if name not in selected:
            rows.append(dict(path=name, archive_presence="ABSENT"))
        else:
            raw = selected[name]
            count = (len(raw) + CHUNK - 1) // CHUNK
            rows.append(dict(path=name, archive_presence="PRESENT", **fingerprint(raw),
                             first_chunk=chunks, chunks=count))
            chunks += count
    shards = (chunks + SHARD_CHUNKS - 1) // SHARD_CHUNKS
    require(chunks <= MAX_GLOBAL_CHUNKS and 0 <= shards <= MAX_SHARDS,
            "The actual nonempty shard plan exceeds its derived ceiling.")
    value = dict(schema="resonance-public-core-artifact-originals/1", scope=SCOPE,
        status="AUTHENTICATED_ARTIFACT_INVENTORY", source=SOURCE, product=PRODUCT, artifact=ARTIFACT,
        collector=collector, archive_presence_inventory=rows, archive_inventory=inventory,
        inventory_origin="DERIVED_FROM_AUTHENTICATED_ARTIFACT_NOT_ORIGINAL_PRIMARY",
        original_primary="UNAVAILABLE_TRANSPORT_FAILED_NO_BODY_RECEIVED_NOT_RETRIED",
        original_primary_inventory="UNAVAILABLE", original_primary_terminal="UNAVAILABLE",
        native_acceptance="NOT_READMITTED_BY_COLLECTOR", source_acceptance="NOT_READMITTED_BY_COLLECTOR",
        archive_extraction="NOT_RUN", archive_member_execution="NOT_RUN", native_operations="NOT_RUN",
        originals=len(ORIGINALS), present=len(selected), absent=len(ORIGINALS)-len(selected),
        raw_bytes=sum(map(len, selected.values())), chunk_bytes=CHUNK, chunks=chunks,
        shard_chunks=SHARD_CHUNKS, shards=shards,
        metadata_originals=list(META_PATHS), metadata_in_manifest=False)
    require(len(encoded(value)) <= MAX_MANIFEST, "The complete derived manifest exceeds its bound.")
    return value


class Emitter:
    def __init__(self, window, stream=None):
        self.window, self.stream, self.bytes = window, sys.stdout if stream is None else stream, 0

    def frame(self, kind, value):
        self.window.check()
        require(kind in PREFIXES, "An undeclared frame type was requested.")
        line = kind + " " + encoded(value).decode("ascii")
        size = len(line.encode("ascii"))
        require(size <= MAX_FRAME and self.bytes + size <= MAX_PRIMARY,
                "The complete frame or job output exceeds its unchanged bound.")
        self.bytes += size
        require(self.stream.write(line) == len(line), "An original frame write was short.")
        self.stream.flush()
        self.window.check()

    def metadata(self, name, raw, *, complete=True):
        require(name in (*META_PATHS, "manifest.json") and type(raw) is bytes
                and len(raw) <= MAX_MANIFEST and type(complete) is bool
                and (name != "manifest.json" or complete),
                "An undeclared or oversized metadata original was requested.")
        count = max(1, (len(raw) + CHUNK - 1) // CHUNK)
        for index in range(count):
            block = raw[index*CHUNK:(index+1)*CHUNK]
            self.frame(PREFIXES[0], dict(path=name, status="COMPLETE" if complete else "PARTIAL_UNADMITTED",
                index=index, chunks=count, **fingerprint(raw),
                base64=base64.b64encode(block).decode("ascii")))


def emit_shard(manifest, selected, number, emitter):
    require(type(number) is int and 0 <= number < manifest["shards"],
            "Only an actual nonempty original shard is admitted.")
    manifest_pin = fingerprint(encoded(manifest))
    start = number * SHARD_CHUNKS
    end = min(start + SHARD_CHUNKS, manifest["chunks"])
    require(start < end, "Empty shard jobs are not admitted.")
    emitter.frame(PREFIXES[2], dict(schema="resonance-public-core-artifact-shard/1",
        scope=SCOPE, shard=number, shards=manifest["shards"], first_chunk=start, end_chunk=end,
        manifest=manifest_pin, source=SOURCE, artifact=ARTIFACT))
    emitted, total = 0, 0
    for row in manifest["archive_presence_inventory"]:
        if row["archive_presence"] == "ABSENT":
            require(row["path"] not in selected, "An absent original was introduced.")
            continue
        raw = selected[row["path"]]
        require(fingerprint(raw) == {key: row[key] for key in ("bytes", "sha256", "git_blob")},
                "An admitted original changed before emission.")
        for index in range(row["chunks"]):
            absolute = row["first_chunk"] + index
            if start <= absolute < end:
                part = raw[index*CHUNK:(index+1)*CHUNK]
                emitter.frame(PREFIXES[1], dict(path=row["path"], index=index, chunks=row["chunks"],
                    bytes=row["bytes"], sha256=row["sha256"], git_blob=row["git_blob"],
                    global_chunk=absolute, shard=number, shards=manifest["shards"],
                    manifest_sha256=manifest_pin["sha256"], base64=base64.b64encode(part).decode("ascii")))
                emitted += 1
                total += len(part)
    require(emitted == end-start and 0 < total <= SHARD_CHUNKS * CHUNK,
            "The complete shard did not cover its exact original range.")
    return dict(shard=number, shards=manifest["shards"], chunks=emitted, raw_bytes=total)


def write_plan(shards, manifest_pin, window):
    require(type(shards) is int and 0 <= shards <= MAX_SHARDS
            and re.fullmatch("[0-9a-f]{64}", manifest_pin), "The exact inspect shard plan is required.")
    path = Path(os.environ["GITHUB_OUTPUT"])
    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    ordinary(temp, directory=True)
    require(path.is_absolute() and path.is_relative_to(temp), "The output file is outside runner temp.")
    before = read_file(path, window)
    old = ordinary(path)
    line = ("shards=" + json.dumps(list(range(shards)), separators=(",", ":")) + "\n"
            + "manifest_sha256=" + manifest_pin + "\n"
            + "has_shards=" + ("true" if shards else "false") + "\n").encode("ascii")
    stream, first = None, None
    try:
        stream = path.open("ab")
        require(stamp(os.fstat(stream.fileno())) == stamp(old), "The plan output changed during open.")
        require(stream.write(line) == len(line), "The exact shard plan write was short.")
        stream.flush()
        os.fsync(stream.fileno())
        require(os.fstat(stream.fileno()).st_size == old.st_size + len(line), "The plan output length changed.")
    except BaseException as error:
        first = error
    if stream is not None:
        try:
            stream.close()
        except BaseException as error:
            first = keep(first, error, "Plan writer close")
    try:
        require(read_file(path, window) == before + line, "The exact plan changed after writer close.")
        window.check()
    except BaseException as error:
        first = keep(first, error, "Plan readback and original deadline")
    if first is not None:
        raise first


def collect(phase, number, expected_manifest, window, emitter):
    require_pins()
    execution = collection_environment()
    before = source_identity(window, execution)
    with http_source(window) as opener:
        api_snapshot("before", opener, window, emitter)
        raw = api_get("zip", ARTIFACT["bytes"], opener, window, bytearray())
        selected, inventory = read_archive(raw, window)
        api_snapshot("after", opener, window, emitter)
    after = source_identity(window, execution)
    require(after == before, "The complete collector source closure changed.")
    manifest = build_manifest(selected, inventory, before)
    manifest_raw = encoded(manifest)
    pin = fingerprint(manifest_raw)
    if phase == "shard":
        require(expected_manifest == pin["sha256"], "The fresh artifact differs from the exact inspect manifest.")
    emitter.metadata("manifest.json", manifest_raw)
    if phase == "inspect":
        write_plan(manifest["shards"], pin["sha256"], window)
        result = dict(status="COLLECTED_ARTIFACT_INVENTORY", shards=manifest["shards"],
                      chunks=manifest["chunks"], raw_bytes=manifest["raw_bytes"])
    else:
        result = dict(status="COLLECTED_ARTIFACT_ORIGINAL_SHARD",
                      **emit_shard(manifest, selected, number, emitter))
    window.check()
    emitter.frame(PREFIXES[3], dict(**result, schema="resonance-public-core-artifact-collection/1",
        scope=SCOPE, phase=phase, source=SOURCE, artifact=ARTIFACT, manifest=pin,
        native_acceptance="NOT_READMITTED_BY_COLLECTOR", source_acceptance="NOT_READMITTED_BY_COLLECTOR",
        original_primary="UNAVAILABLE_NOT_RETRIED", original_window_seconds=SECONDS))
    window.check()
    return 0


def main(argv=None):
    window = Window()
    emitter = Emitter(window)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("inspect", "shard"), required=True)
    parser.add_argument("--shard", type=int)
    parser.add_argument("--manifest-sha256")
    args = parser.parse_args(argv)
    try:
        require(args.phase == "inspect" and args.shard is None and args.manifest_sha256 is None
                or args.phase == "shard" and type(args.shard) is int and 0 <= args.shard < MAX_SHARDS
                and type(args.manifest_sha256) is str and re.fullmatch("[0-9a-f]{64}", args.manifest_sha256),
                "Use a complete inspect or an exact inspect-bound original shard.")
        return collect(args.phase, args.shard, args.manifest_sha256, window, emitter)
    except BaseException as first:
        try:
            emitter.frame(PREFIXES[3], dict(schema="resonance-public-core-artifact-collection/1",
                status="FAIL_INCOMPLETE_RECOVERY", scope=SCOPE, phase=args.phase,
                error_type=type(first).__name__, native_acceptance="NOT_READMITTED_BY_COLLECTOR",
                source_acceptance="NOT_READMITTED_BY_COLLECTOR", original_primary="UNAVAILABLE_NOT_RETRIED"))
        except BaseException as later:
            keep(first, later, "Failure diagnostic emission")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
