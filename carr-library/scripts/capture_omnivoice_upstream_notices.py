"""Capture four fixed upstream OmniVoice/tokenizer notice texts as data only."""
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
PARENT = "f32ee54cd4dca226b263b72a34f52de7d62ce4f8"
PARENT_TREE = "965f21180c198109945e77160cc6068318637318"
PRODUCT_SOURCE = "1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c"
CORPUS_BLOB = "38e65befbed5872258cb8a0da12fa882f98d9a25"
BRANCH = "refs/heads/verification/res14-omnivoice-upstream-notices-20261204"
ROOT = Path(__file__).resolve().parents[2]
DOCUMENTS = (
    dict(id="omnivoice-april-readme", repository="k2-fsa/OmniVoice",
         revision="1d8c8a8fd2510535edab4f55aeae328b3e8a456e", path="README.md",
         git_blob_sha1="35baac15316d81cd8bb69420ce5befee40f9351b"),
    dict(id="omnivoice-july-readme", repository="k2-fsa/OmniVoice",
         revision="c5fdb5ccb189668d56333f77ba2629f4cd7535f4", path="README.md",
         git_blob_sha1="d34ff79ef4f3c48658aa47044df30a88607ee304"),
    dict(id="omnivoice-tokenizer-license", repository="k2-fsa/OmniVoice",
         revision="c5fdb5ccb189668d56333f77ba2629f4cd7535f4", path="audio_tokenizer/LICENSE",
         git_blob_sha1="000139f87ffdc03106fc422a3bd3cebebb9808b3"),
    dict(id="higgs-tokenizer-license", repository="bosonai/higgs-audio-v2-tokenizer",
         revision="8e4ffa88afb96da78dd04984dca0415a289f872b", path="LICENSE",
         git_blob_sha1="3275de3797b6932a91d4a7b3db41494f933305e6"),
)
URLS = {}
for document in DOCUMENTS:
    parent = PurePosixPath(document["path"]).parent
    directory = "" if str(parent) == "." else "/" + str(parent)
    base = "https://huggingface.co/api/models/" + document["repository"]
    URLS[document["id"]] = dict(
        info=base + "/revision/" + document["revision"],
        tree=base + "/tree/" + document["revision"] + directory + "?recursive=false&expand=false",
        raw="https://huggingface.co/" + document["repository"] + "/raw/"
            + document["revision"] + "/" + document["path"])
RAW_URLS = {identity: urls["raw"] for identity, urls in URLS.items()}
ALLOWED_URLS = frozenset(url for urls in URLS.values() for url in urls.values())
PRIOR_GGUF_NOTICE = dict(
    proof_commit="f32ee54cd4dca226b263b72a34f52de7d62ce4f8",
    repository="Serveurperso/OmniVoice-GGUF",
    revision="361609388ae572a820d085185bbbe2a2aac4b30e",
    readme_git_blob_sha1="722917ad4cfa15681e6dbf6bdeaef14deb88b5be",
    readme_bytes=3031,
    readme_sha256="f48c3918f37603cc2821433d0a5c454d097e3dfd4a89fe463056719bab6ae00b",
    interpretation="PRESERVE_SEPARATE_HISTORICAL_ORIGINAL")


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
        require(time.monotonic() < DEADLINE, "The fixed collection deadline expired during a read.")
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
    try:
        require(time.monotonic() < DEADLINE, "The fixed collection deadline expired during response closure.")
    except BaseException as error:
        first = retain(first, error, "Original response deadline admission")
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
    headers = {"Accept-Encoding": "identity", "User-Agent": "Resonance-read-only-upstream-notices"}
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

def binding(document, info, tree):
    require(type(info) is dict and info.get("id") == document["repository"]
            and info.get("sha") == document["revision"] and info.get("private") is False
            and (info.get("gated") is False or info.get("gated") is None),
            "The original API does not identify this exact public upstream revision.")
    require(type(tree) is list and 0 < len(tree) <= MAX_TREE,
            "The complete pinned notice-directory tree exceeds its finite allowance.")
    selected, names = None, set()
    parent = PurePosixPath(document["path"]).parent
    for entry in tree:
        require(type(entry) is dict and type(entry.get("path")) is str,
                "The original upstream tree row is malformed.")
        name = entry["path"]
        require(name and name not in names and "\\" not in name
                and not name.startswith("/") and "\x00" not in name
                and str(PurePosixPath(name)) == name
                and all(part not in ("", ".", "..") for part in name.split("/"))
                and PurePosixPath(name).parent == parent,
                "An upstream tree path is duplicated, noncanonical or outside its exact directory.")
        names.add(name)
        require(entry.get("type") in ("file", "directory")
                and type(entry.get("oid")) is str and re.fullmatch("[0-9a-f]{40}", entry["oid"]),
                "The upstream tree row lacks its exact Git object identity.")
        if name != document["path"]:
            continue
        require(entry["type"] == "file"
                and type(entry.get("size")) is int and 0 < entry["size"] <= MAX_SMALL
                and entry.get("lfs") is None
                and entry["oid"] == document["git_blob_sha1"],
                "The fixed notice is not its pinned small ordinary Git file.")
        selected = dict(bytes=entry["size"], git_blob_sha1=entry["oid"])
    require(selected is not None, "The one fixed upstream notice is absent from its exact directory.")
    card = info.get("cardData")
    require(card is None or type(card) is dict, "Original upstream card metadata is malformed.")
    return dict(document=dict(document), notice=selected,
        original_directory_paths=sorted(names),
        original_api_card_data=card,
        original_api_declared_license=card.get("license") if card is not None else None,
        legal_clearance="NOT_ESTABLISHED")

def notice_identity(document, raw, authority):
    require(authority.get("document") == document and type(raw) is bytes,
            "Only the one fixed document's original bytes are admitted.")
    expected = authority["notice"]
    require(len(raw) == expected["bytes"] and len(raw) <= MAX_SMALL
            and git_blob(raw) == expected["git_blob_sha1"] == document["git_blob_sha1"],
            "An upstream notice differs from its fixed Git blob and original length.")
    text = raw.decode("utf-8", errors="strict")
    require("\x00" not in text and not text.startswith("version https://git-lfs.github.com/spec/"),
            "An upstream notice cannot be binary text or an LFS pointer.")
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

def read_binding(document, fetcher, originals, phase):
    urls = URLS[document["id"]]
    prefix = "api/" + document["id"] + "/" + phase + "/"
    raw_info = fetcher(urls["info"], MAX_JSON)
    retain_original(originals, prefix + "info.json", raw_info)
    raw_tree = fetcher(urls["tree"], MAX_JSON)
    retain_original(originals, prefix + "tree.json", raw_tree)
    return binding(document, decode(raw_info), decode(raw_tree))


def collect(originals, fetcher=fetch):
    captures = []
    for document in DOCUMENTS:
        before = read_binding(document, fetcher, originals, "before")
        raw = fetcher(RAW_URLS[document["id"]], MAX_SMALL)
        path = "notices/" + document["id"] + "/" + document["path"]
        retain_original(originals, path, raw)
        identity = notice_identity(document, raw, before)
        after = read_binding(document, fetcher, originals, "after")
        require(before == after,
                "The fixed upstream metadata/tree/card binding changed during notice collection.")
        prefix = "api/" + document["id"] + "/"
        captures.append(dict(document=dict(document), binding=before, original=dict(path=path, **identity),
            before_after_bindings_equal=True,
            api_original_bytes_equal={name: originals[prefix + "before/" + name + ".json"] ==
                originals[prefix + "after/" + name + ".json"] for name in ("info", "tree")},
            readme=readme_declarations(raw) if document["path"] == "README.md" else None))
    return dict(captures=captures, prior_gguf_notice=PRIOR_GGUF_NOTICE,
        selected_weights=[], runtime_download="NOT_RUN", model_download="NOT_RUN",
        native_execution="NOT_RUN", redistribution_rights="NOT_ESTABLISHED",
        upstream_weight_revision_mapping="NOT_ESTABLISHED",
        license_interpretation="NOT_PERFORMED", delivery_clearance="NOT_ESTABLISHED")

def emit_frame(value, output=None):
    output = sys.stdout if output is None else output
    line = "RES14_OMNIVOICE_UPSTREAM_NOTICES " + json.dumps(value, ensure_ascii=True, sort_keys=True,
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
    report = dict(schema="resonance-omnivoice-fixed-upstream-notices/1",
        status="CAPTURED_ORIGINALS" if first is None else "FAIL",
        source_before=before, source_after=after, documents=list(DOCUMENTS), prior_gguf_notice=PRIOR_GGUF_NOTICE,
        result=result, originals={path: dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
            git_blob_sha1=git_blob(raw)) for path, raw in originals.items()},
        model_download="NOT_RUN", runtime_download="NOT_RUN", native_execution="NOT_RUN",
        received_code_execution="NEVER", legal_clearance="NOT_ESTABLISHED",
        upstream_weight_revision_mapping="NOT_ESTABLISHED",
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
