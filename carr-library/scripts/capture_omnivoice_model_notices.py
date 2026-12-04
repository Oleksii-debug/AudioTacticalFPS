"""Capture fixed OmniVoice GGUF repository notices as data; never fetch weights."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
PARENT = "b616d0991c3e47b335c59576b2bdaaa4ea0314fc"
PARENT_TREE = "5473152dec078c3f7e1fedeb89f5bf8b83bfba98"
PRODUCT_SOURCE = "1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c"
CORPUS_BLOB = "38e65befbed5872258cb8a0da12fa882f98d9a25"
BRANCH = "refs/heads/verification/res14-omnivoice-model-notices-20261204"
ROOT = Path(__file__).resolve().parents[2]
MODEL_REPOSITORY = "Serveurperso/OmniVoice-GGUF"
REVISION = "361609388ae572a820d085185bbbe2a2aac4b30e"
OPTIONAL_NOTICES = (
    "LICENSE", "LICENSE.txt", "LICENSE.md", "LICENSE-MODEL",
    "NOTICE", "NOTICE.txt", "NOTICE.md", "USE_POLICY.md",
    "USE_RESTRICTIONS.md", "ACCEPTABLE_USE_POLICY.md", "MODEL_LICENSE.txt")
NOTICE_FILES = ("README.md", *OPTIONAL_NOTICES)
INFO_URL = "https://huggingface.co/api/models/" + MODEL_REPOSITORY + "/revision/" + REVISION
TREE_URL = ("https://huggingface.co/api/models/" + MODEL_REPOSITORY + "/tree/"
            + REVISION + "?recursive=false&expand=false")
RAW_URLS = {name: "https://huggingface.co/" + MODEL_REPOSITORY + "/raw/"
                   + REVISION + "/" + name for name in NOTICE_FILES}
ALLOWED_URLS = frozenset((INFO_URL, TREE_URL, *RAW_URLS.values()))
CHUNK = 6144
MAX_JSON = 1024**2
MAX_SMALL = 256 * 1024
MAX_ORIGINALS = 8 * 1024**2
MAX_TREE = 256
DEADLINE = time.monotonic() + 300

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
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
        parse_constant=lambda value: require(False, "Non-finite JSON is not admitted."))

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

def consume(response, maximum, validate=lambda response: None):
    first, raw = None, None
    try:
        validate(response)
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

def checked_redirect(original, location):
    require(original in RAW_URLS.values(), "Fixed revision API redirects are not admitted.")
    location = urllib.parse.urljoin(original, location)
    parsed = urllib.parse.urlsplit(location)
    source = urllib.parse.urlsplit(original)
    repository, rest = source.path.lstrip("/").split("/raw/", 1)
    require(parsed.scheme == "https" and parsed.hostname == "huggingface.co"
            and parsed.username is None and parsed.password is None
            and parsed.port in (None, 443) and not parsed.fragment
            and urllib.parse.unquote(parsed.path) ==
                "/api/resolve-cache/models/" + repository + "/" + rest,
            "A notice redirected outside its exact repository/revision/name.")
    return location


def fetch(url, maximum):
    require(url in ALLOWED_URLS, "Only the fixed metadata and notice URLs are admitted.")
    require(type(maximum) is int and 0 < maximum <= MAX_JSON,
            "A notice acquisition requires the original finite byte cap.")
    require(time.monotonic() < DEADLINE, "The fixed notice collection deadline expired.")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    headers = {"Accept-Encoding": "identity", "User-Agent": "Resonance-read-only-model-notices"}
    target = url
    try:
        response = opener.open(urllib.request.Request(url, headers=headers), timeout=25)
    except urllib.error.HTTPError as error:
        if error.code not in (301, 302, 303, 307, 308):
            try:
                error.close()
            except BaseException as later:
                retain(error, later, "Original HTTP error close also failed")
            raise
        first = None
        try:
            target = checked_redirect(url, error.headers.get("Location", ""))
        except BaseException as later:
            first = later
        try:
            error.close()
        except BaseException as later:
            first = retain(first, later, "Redirect response close also failed")
        if first is not None:
            raise first.with_traceback(first.__traceback__)
        # No API/user credential is added, copied or inspected at either request.
        try:
            response = opener.open(urllib.request.Request(target, headers=headers), timeout=25)
        except urllib.error.HTTPError as error:
            try:
                error.close()
            except BaseException as later:
                retain(error, later, "Notice response close also failed")
            raise

    def validate(value):
        require(value.status == 200 and value.geturl() == target
                and value.headers.get("Content-Encoding", "identity") == "identity"
                and not value.headers.get("Content-Range")
                and 'rel="next"' not in value.headers.get("Link", ""),
                "Require a complete ordinary notice/API response without pagination.")
    return consume(response, maximum, validate)


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()

def binding(info, tree):
    require(type(info) is dict and info.get("id") == MODEL_REPOSITORY
            and info.get("sha") == REVISION and info.get("private") is False
            and (info.get("gated") is False or info.get("gated") is None),
            "The original API does not identify this exact public model revision.")
    require(type(tree) is list and 0 < len(tree) <= MAX_TREE,
            "The complete pinned top-level tree exceeds its finite allowance.")
    files, names = {}, set()
    for entry in tree:
        require(type(entry) is dict and type(entry.get("path")) is str,
                "The original model tree row is malformed.")
        name = entry["path"]
        require(name and name not in names and "\\" not in name
                and not name.startswith("/") and "\x00" not in name
                and str(PurePosixPath(name)) == name
                and all(part not in ("", ".", "..") for part in name.split("/")),
                "A model tree path is duplicated or noncanonical.")
        names.add(name)
        require(entry.get("type") in ("file", "directory")
                and type(entry.get("oid")) is str and re.fullmatch("[0-9a-f]{40}", entry["oid"]),
                "The model tree row lacks its exact Git object identity.")
        if name not in NOTICE_FILES:
            continue
        require(entry["type"] == "file" and "/" not in name
                and type(entry.get("size")) is int and 0 < entry["size"] <= MAX_SMALL
                and entry.get("lfs") is None,
                "An admitted notice must be a small ordinary Git file, never an LFS weight.")
        files[name] = dict(bytes=entry["size"], git_blob_sha1=entry["oid"])
    require("README.md" in files, "The exact model README is missing from the pinned tree.")
    card = info.get("cardData")
    require(card is None or type(card) is dict, "Original API card metadata is malformed.")
    return dict(repository=MODEL_REPOSITORY, revision=REVISION,
        notices={name: files[name] for name in sorted(files)},
        optional_notice_files_absent=[name for name in OPTIONAL_NOTICES if name not in files],
        original_top_level_paths=sorted(names),
        original_api_card_data=card,
        original_api_declared_license=card.get("license") if card is not None else None,
        legal_clearance="NOT_ESTABLISHED")


def notice_identity(name, raw, authority):
    require(name in authority["notices"] and type(raw) is bytes,
            "Only tree-selected fixed notice bytes are admitted.")
    expected = authority["notices"][name]
    require(len(raw) == expected["bytes"] and len(raw) <= MAX_SMALL
            and git_blob(raw) == expected["git_blob_sha1"],
            "A notice differs from its exact original Git blob/length.")
    text = raw.decode("utf-8", errors="strict")
    require("\x00" not in text and not text.startswith("version https://git-lfs.github.com/spec/"),
            "A notice cannot be binary text or an LFS pointer.")
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                git_blob_sha1=expected["git_blob_sha1"])


def readme_declarations(raw):
    text = raw.decode("utf-8", errors="strict")
    lines = text.splitlines()
    front = []
    if lines and lines[0] == "---":
        end = next((index for index, line in enumerate(lines[1:], 1) if line == "---"), None)
        require(end is not None, "The original README front matter is unterminated.")
        front = lines[1:end]
    return dict(original_top_level_license_lines=[line for line in front if re.match(r"^license\s*:", line)],
        original_front_matter_lines=front,
        raw_readme_sha256=hashlib.sha256(raw).hexdigest(),
        interpretation="NOT_PERFORMED", redistribution_rights="NOT_ESTABLISHED")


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
    require(git("rev-parse", "HEAD^1") == PARENT
            and git("rev-parse", "HEAD^1^{tree}") == PARENT_TREE,
            "The collector must be a direct child of its exact source tree.")
    require(git("rev-parse", "HEAD^:carr-library/src")
            == git("rev-parse", "HEAD:carr-library/src") == PRODUCT_SOURCE,
            "A read-only collector must preserve the complete application source tree.")
    require(git("rev-parse", "HEAD:carr-library/scripts/res09_quality_cases.py") == CORPUS_BLOB,
            "The complete original 96-pair corpus changed.")
    require(not git("status", "--porcelain=v1", "--untracked-files=all", "--ignored=matching"),
            "The collector source contains changed or extra files.")
    return dict(commit=expected, tree=git("rev-parse", "HEAD^{tree}"), clean=True)

def retain_original(originals, path, raw):
    require(type(raw) is bytes and path not in originals
            and len(raw) + sum(len(value) for value in originals.values()) <= MAX_ORIGINALS,
            "Original metadata exceeds its fixed complete retention bound.")
    originals[path] = raw
    return raw

def read_binding(fetcher, originals, phase):
    raw_info = fetcher(INFO_URL, MAX_JSON)
    retain_original(originals, "api/" + phase + "/info.json", raw_info)
    raw_tree = fetcher(TREE_URL, MAX_JSON)
    retain_original(originals, "api/" + phase + "/tree.json", raw_tree)
    return binding(decode(raw_info), decode(raw_tree))


def collect(originals, fetcher=fetch):
    before = read_binding(fetcher, originals, "before")
    notices = {}
    for name, expected in before["notices"].items():
        raw = fetcher(RAW_URLS[name], MAX_SMALL)
        retain_original(originals, "notices/" + name, raw)
        notices[name] = notice_identity(name, raw, before)
    after = read_binding(fetcher, originals, "after")
    require(before == after, "The pinned metadata/tree/card binding changed during notice collection.")
    readme = readme_declarations(originals["notices/README.md"])
    return dict(binding=before, files=notices, readme=readme,
        before_after_bindings_equal=True,
        api_original_bytes_equal={name: originals["api/before/" + name + ".json"] ==
            originals["api/after/" + name + ".json"] for name in ("info", "tree")},
        original_api_declared_license=before["original_api_declared_license"],
        original_readme_license_lines=readme["original_top_level_license_lines"],
        optional_notice_files_absent=before["optional_notice_files_absent"],
        selected_weights=[], runtime_download="NOT_RUN", model_download="NOT_RUN",
        native_execution="NOT_RUN", redistribution_rights="NOT_ESTABLISHED",
        license_interpretation="NOT_PERFORMED", delivery_clearance="NOT_ESTABLISHED")


def emit_frame(value, output=None):
    output = sys.stdout if output is None else output
    line = "RES14_OMNIVOICE_NOTICES " + json.dumps(value, ensure_ascii=True, sort_keys=True,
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

def error_record(error):
    row = dict(type=type(error).__name__)
    try:
        row["message"] = str(error)[:4096]
    except BaseException as later:
        retain(error, later, "Original error formatting also failed")
        row["message"] = "Original exception message unavailable"
    return row

def collect_and_emit(output=None, *, fetcher=fetch, source=source_identity):
    first, originals, before, after, result = None, {}, None, None, None
    try:
        before = source()
        result = collect(originals, fetcher)
    except BaseException as error:
        first = error
    try:
        after = source()
        require(before == after, "The exact notice collector source changed.")
    except BaseException as error:
        first = retain(first, error, "Final notice source admission")
    report = dict(schema="resonance-omnivoice-pinned-model-notices/1",
        status="CAPTURED_ORIGINALS" if first is None else "FAIL",
        source_before=before, source_after=after, repository=MODEL_REPOSITORY, revision=REVISION,
        result=result, originals={path: dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
            git_blob_sha1=git_blob(raw)) for path, raw in originals.items()},
        model_download="NOT_RUN", runtime_download="NOT_RUN", native_execution="NOT_RUN",
        received_code_execution="NEVER", legal_clearance="NOT_ESTABLISHED",
        redistribution_rights="NOT_ESTABLISHED", delivery_clearance="NOT_ESTABLISHED")
    if first is not None:
        report["error"] = error_record(first)
    try:
        retain_original(originals, "capture.json",
            json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8") + b"\n")
    except BaseException as error:
        first = retain(first, error, "Original notice result retention")
    for path, raw in sorted(originals.items()):
        try:
            emit_original(path, raw, output)
        except BaseException as error:
            first = retain(first, error, "Original notice evidence emission")
    try:
        emit_frame(dict(kind="notice-capture-complete",
            status="CAPTURED_ORIGINALS" if first is None else "FAIL",
            source=after, files=len(originals), model_download="NOT_RUN",
            native_execution="NOT_RUN", redistribution_rights="NOT_ESTABLISHED"), output)
    except BaseException as error:
        first = retain(first, error, "Final notice evidence footer")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return report


def main():
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
            and os.environ.get("GITHUB_REF") == BRANCH,
            "Use only the reviewed fixed read-only model-notice receiver.")
    collect_and_emit()


if __name__ == "__main__":
    main()
