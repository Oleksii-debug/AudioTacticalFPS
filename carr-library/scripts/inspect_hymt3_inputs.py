"""Inspect fixed public Hy-MT3 metadata and b6099 ZIP bytes; never execute inputs."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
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
PARENT = "7506be8e9a5caac998a11fa91a7f33052e848524"
PARENT_TREE = "a45b618ce2cbb83b1e1322a7f3fd2fc76af1a30e"
PRODUCT_SOURCE = "1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c"
CORPUS_BLOB = "38e65befbed5872258cb8a0da12fa882f98d9a25"
BRANCH = "refs/heads/verification/res09-hymt3-generation-bos-20261204"
ROOT = Path(__file__).resolve().parents[2]
RUNTIME_REPOSITORY = "ggml-org/llama.cpp"
RUNTIME_TAG = "b6099"
RUNTIME_COMMIT = "25726898e855ec6dffba227f2233a63c57184036"
RELEASE_ID = 237909930
ASSET_ID = 279867192
ARCHIVE_NAME = "llama-b6099-bin-win-cpu-x64.zip"
ARCHIVE_BYTES = 14492619
ARCHIVE_SHA256 = "f4c815459375aec5da1ad065722fa65976d6e80d3a8bcdbd6e7fecfeca55830c"
ARCHIVE_URL = "https://github.com/ggml-org/llama.cpp/releases/download/b6099/" + ARCHIVE_NAME
MODEL_NAME = "Hy-MT3-7B-Q8_0.gguf"
MODEL_BYTES = 8725748608
PREVIOUS_MODEL_BYTES = 7981928896
MODEL_SHA256 = "f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849"
HF = {
    "base": dict(repository="tencent/Hy-MT3-7B",
        revision="769b1a2c00af445807aa1b623a43f21549b9feae",
        files=("LICENSE.txt", "README.md", "config.json", "generation_config.json",
               "tokenizer_config.json", "special_tokens_map.json", "chat_template.jinja")),
    "gguf": dict(repository="tencent/Hy-MT3-7B-GGUF",
        revision="4447cb3fa166b0a9b7219fe942a7fa979ac46423",
        files=("LICENSE.txt", "README.md", MODEL_NAME)),
}
EXPECTED_CONFIG = dict(architectures=["HunYuanDenseV1ForCausalLM"],
    model_type="hunyuan_v1_dense", hidden_size=4096, intermediate_size=14336, num_hidden_layers=32,
    num_attention_heads=32, num_key_value_heads=8, head_dim=128, vocab_size=128167,
    bos_token_id=127958, eos_token_id=127960, use_qk_norm=True, use_cla=False,
    tie_word_embeddings=True)
EXPECTED_TEMPLATE = "{% set ns = namespace(has_head=true) %}{% set loop_messages = messages %}{% for message in loop_messages %}{% set content = message['content'] %}{% if loop.index0 == 0 %}{% if content == '' %}{% set ns.has_head = false %}{% elif message['role'] == 'system' %}{% set content = '<|startoftext|>' + content + '<|extra_4|>' %}{% endif %}{% endif %}{% if message['role'] == 'user' %}{% if loop.index0 == 1 and ns.has_head %}{% set content = content + '<|extra_0|>' %}{% else %}{% set content = '<|startoftext|>' + content + '<|extra_0|>' %}{% endif %}{% elif message['role'] == 'assistant' %}{% set content = content + '<|eos|>' %}{% endif %}{{ content }}{% endfor %}"

EXPECTED_CONTROL_IDS = {"<|endoftext|>": 127957, "<|startoftext|>": 127958,
    "<|eos|>": 127960, "<|pad|>": 127961, "<|extra_0|>": 127962,
    "<|extra_4|>": 127966, "<|extra_5|>": 127967}
SPECIAL_IDS = tuple(range(127957, 128166))
GENERATION_EOS_IDS = (127960, 127967)

CHUNK = 6144
MAX_JSON = 1024**2
MAX_SMALL = 256 * 1024
MAX_ORIGINALS = 8 * 1024**2
MAX_MEMBERS = 256
MAX_MEMBER = 64 * 1024**2
MAX_EXPANDED = 256 * 1024**2
DEADLINE = time.monotonic() + 300
API = "https://api.github.com/repos/" + RUNTIME_REPOSITORY
GITHUB_INPUTS = dict(release=API + "/releases/" + str(RELEASE_ID),
    tag=API + "/git/ref/tags/" + RUNTIME_TAG,
    asset=API + "/releases/assets/" + str(ASSET_ID))


def hf_urls(row):
    repository, revision = row["repository"], row["revision"]
    api = "https://huggingface.co/api/models/" + repository
    return dict(info=api + "/revision/" + revision,
                tree=api + "/tree/" + revision + "?recursive=false&expand=false")


SMALL_INPUTS = {
    "hf/" + role + "/" + name:
    "https://huggingface.co/" + row["repository"] + "/raw/" + row["revision"] + "/" + name
    for role, row in HF.items() for name in row["files"]
}
ALLOWED_URLS = frozenset((ARCHIVE_URL, *GITHUB_INPUTS.values(),
    *(url for row in HF.values() for url in hf_urls(row).values()), *SMALL_INPUTS.values()))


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
    location = urllib.parse.urljoin(original, location)
    parsed = urllib.parse.urlsplit(location)
    require(parsed.scheme == "https" and not parsed.username and not parsed.password
            and parsed.port in (None, 443) and not parsed.fragment,
            "A fixed public input redirected outside ordinary HTTPS.")
    if original == ARCHIVE_URL:
        require(parsed.hostname in ("release-assets.githubusercontent.com", "objects.githubusercontent.com"),
                "The fixed release redirected outside its public asset hosts.")
    else:
        require(original in SMALL_INPUTS.values(), "Pinned metadata API redirects are not admitted.")
        source = urllib.parse.urlsplit(original)
        repository, rest = source.path.lstrip("/").split("/raw/", 1)
        require(parsed.hostname == "huggingface.co"
                and urllib.parse.unquote(parsed.path) == "/api/resolve-cache/models/" + repository + "/" + rest,
                "A small pinned HF file redirected to another repository, revision or file.")
    return location


def fetch(url, maximum):
    require(url in ALLOWED_URLS, "Only fixed public inspector inputs are admitted.")
    require(type(maximum) is int and 0 < maximum <= ARCHIVE_BYTES,
            "A fixed input read requires a bounded positive size.")
    require(time.monotonic() < DEADLINE, "The fixed inspection deadline expired.")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    headers = {"Accept-Encoding": "identity", "User-Agent": "Resonance-read-only-input-inspector"}
    if url in GITHUB_INPUTS.values():
        headers.update(Accept="application/vnd.github+json", **{"X-GitHub-Api-Version": "2022-11-28"})
        token = os.environ.get("GH_READ_TOKEN", "")
        if token:
            headers["Authorization"] = "Bearer " + token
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
        # No credential, API header or arbitrary second redirect crosses this boundary.
        try:
            response = opener.open(urllib.request.Request(target, headers={
                "Accept-Encoding": "identity", "User-Agent": headers["User-Agent"]}), timeout=25)
        except urllib.error.HTTPError as error:
            try:
                error.close()
            except BaseException as later:
                retain(error, later, "Public asset HTTP error close also failed")
            raise

    def validate(value):
        require(value.status == 200 and value.geturl() == target
                and value.headers.get("Content-Encoding", "identity") == "identity"
                and not value.headers.get("Content-Range")
                and 'rel="next"' not in value.headers.get("Link", ""),
                "Require complete unredirected original input bytes, without pagination.")
    return consume(response, maximum, validate)


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def asset_identity(asset):
    require(type(asset) is dict and asset.get("id") == ASSET_ID
            and asset.get("name") == ARCHIVE_NAME and asset.get("state") == "uploaded"
            and asset.get("size") == ARCHIVE_BYTES
            and asset.get("digest") == "sha256:" + ARCHIVE_SHA256
            and asset.get("browser_download_url") == ARCHIVE_URL,
            "The exact official runtime release asset changed.")
    return {key: asset[key] for key in
            ("id", "name", "state", "size", "digest", "browser_download_url")}


def runtime_binding(release, tag, asset):
    require(type(release) is dict and release.get("id") == RELEASE_ID
            and release.get("tag_name") == RUNTIME_TAG
            and release.get("target_commitish") == RUNTIME_COMMIT
            and release.get("draft") is False and release.get("prerelease") is False,
            "The fixed official runtime release changed.")
    require(type(tag) is dict and tag.get("ref") == "refs/tags/" + RUNTIME_TAG
            and tag.get("object", {}).get("type") == "commit"
            and tag["object"].get("sha") == RUNTIME_COMMIT,
            "The fixed runtime tag no longer names its exact reviewed source commit.")
    rows = release.get("assets")
    require(type(rows) is list and len(rows) <= 128, "Require the bounded complete release inventory.")
    selected = [row for row in rows if row.get("id") == ASSET_ID or row.get("name") == ARCHIVE_NAME]
    require(len(selected) == 1, "Require exactly one fixed runtime release asset.")
    identity = asset_identity(asset)
    require(asset_identity(selected[0]) == identity, "Release and asset endpoints disagree.")
    return dict(repository=RUNTIME_REPOSITORY, release_id=RELEASE_ID,
                tag=RUNTIME_TAG, commit=RUNTIME_COMMIT, asset=identity)


def hf_binding(role, info, tree):
    row = HF[role]
    require(type(info) is dict and info.get("id") == row["repository"]
            and info.get("sha") == row["revision"] and info.get("private") is False
            and info.get("gated") is False and info.get("disabled", False) is False
            and info.get("cardData", {}).get("license") == "apache-2.0",
            "The pinned public HF repository/revision or declared license changed.")
    require(type(tree) is list and 1 <= len(tree) <= 256, "Require the bounded complete root tree.")
    paths = [item.get("path") for item in tree if type(item) is dict]
    require(len(paths) == len(tree) and all(type(name) is str for name in paths)
            and len(paths) == len(set(paths)), "The pinned HF tree contains ambiguous paths.")
    selected = {}
    for name in row["files"]:
        matches = [item for item in tree if item["path"] == name]
        require(len(matches) == 1, "A fixed small metadata file or model pointer is absent.")
        item = matches[0]
        require(item.get("type") == "file" and type(item.get("oid")) is str
                and re.fullmatch("[0-9a-f]{40}", item["oid"]) and type(item.get("size")) is int,
                "A selected HF entry lacks its ordinary Git object identity.")
        if name == MODEL_NAME:
            lfs = item.get("lfs", {})
            require(item["size"] == MODEL_BYTES and lfs.get("size") == MODEL_BYTES
                    and lfs.get("oid") == MODEL_SHA256,
                    "The exact GGUF pointer identity changed; weights are never requested.")
            selected[name] = dict(oid=item["oid"], size=item["size"],
                                  lfs_sha256=lfs["oid"], pointer=True)
        else:
            require(0 < item["size"] <= MAX_SMALL and not item.get("lfs"),
                    "Only bounded ordinary metadata blobs may be downloaded.")
            selected[name] = dict(oid=item["oid"], size=item["size"], pointer=False)
    return dict(repository=row["repository"], revision=row["revision"], files=selected,
                declared_license="apache-2.0")


def admit_small(name, raw, binding):
    require(type(raw) is bytes and 0 < len(raw) <= (1024 if binding["pointer"] else MAX_SMALL)
            and git_blob(raw) == binding["oid"], "Pinned metadata bytes differ from the HF Git object.")
    if binding["pointer"]:
        expected = ("version https://git-lfs.github.com/spec/v1\n"
                    "oid sha256:" + MODEL_SHA256 + "\nsize " + str(MODEL_BYTES) + "\n").encode("ascii")
        require(name == MODEL_NAME and raw == expected, "Require the exact raw LFS pointer, never weights.")
    else:
        require(len(raw) == binding["size"], "Pinned metadata length differs from its Git tree.")
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(), git_blob_sha1=git_blob(raw))


def metadata_observations(raw):
    config = decode(raw["hf/base/config.json"])
    require(type(config) is dict and all(type(config.get(key)) is type(value) and config[key] == value
            for key, value in EXPECTED_CONFIG.items()), "The actual dense-model configuration differs.")
    template = raw["hf/base/chat_template.jinja"].decode("utf-8")
    require(template == EXPECTED_TEMPLATE, "The actual official chat template differs.")
    tokenizer = decode(raw["hf/base/tokenizer_config.json"])
    special = decode(raw["hf/base/special_tokens_map.json"])
    generation = decode(raw["hf/base/generation_config.json"])
    require(all(type(value) is dict for value in (tokenizer, special, generation)),
            "Tokenizer/special-token/generation metadata must be original JSON objects.")
    def content(value):
        return value if type(value) is str else value.get("content") if type(value) is dict else None
    for key, value in (("bos_token", "<|startoftext|>"), ("eos_token", "<|eos|>"), ("pad_token", "<|pad|>")):
        require(content(tokenizer.get(key)) == value and content(special.get(key)) == value,
                "The actual special-token configuration differs.")
    decoder = tokenizer.get("added_tokens_decoder")
    require(type(decoder) is dict and set(decoder) == {str(value) for value in SPECIAL_IDS},
            "Require the unique complete 209 declared special-token IDs, without aliases or gaps.")
    rows, pieces = [], set()
    for token_id in SPECIAL_IDS:
        row = decoder[str(token_id)]
        require(type(row) is dict and type(row.get("content")) is str
                and row["content"] and row.get("special") is True
                and row["content"] not in pieces,
                "Every declared special token requires a unique original string and special=true.")
        pieces.add(row["content"])
        rows.append(dict(token_id=token_id, original=row))
    token_ids = {}
    for marker, expected in EXPECTED_CONTROL_IDS.items():
        ids = [key for key, value in decoder.items() if value["content"] == marker]
        require(ids == [str(expected)], "An observed control marker differs from its exact unique ID.")
        token_ids[marker] = expected
    require(token_ids["<|startoftext|>"] == config["bos_token_id"]
            and token_ids["<|eos|>"] == config["eos_token_id"],
            "Tokenizer and model BOS/EOS IDs disagree.")
    generation_bos_declared = "bos_token_id" in generation
    require(not generation_bos_declared or
            (type(generation["bos_token_id"]) is int
             and generation["bos_token_id"] == token_ids["<|startoftext|>"]),
            "Any declared generation BOS must match the exact integer tokenizer BOS ID.")
    require(type(generation.get("pad_token_id")) is int
            and generation["pad_token_id"] == token_ids["<|pad|>"],
            "The original generation pad ID disagrees with the complete tokenizer metadata.")
    eos_ids = generation.get("eos_token_id")
    require(type(eos_ids) is list and all(type(value) is int for value in eos_ids)
            and tuple(eos_ids) == GENERATION_EOS_IDS,
            "Require both exact original generation EOS IDs in their observed order.")
    original_files = {path: dict(bytes=len(raw[path]), sha256=hashlib.sha256(raw[path]).hexdigest())
        for path in ("hf/base/config.json", "hf/base/generation_config.json",
            "hf/base/tokenizer_config.json", "hf/base/special_tokens_map.json",
            "hf/base/chat_template.jinja")}
    return dict(config=config, checked_config_fields=EXPECTED_CONFIG,
        template=dict(bytes=len(raw["hf/base/chat_template.jinja"]),
            sha256=hashlib.sha256(raw["hf/base/chat_template.jinja"]).hexdigest(),
            execution="NOT_RUN", single_user_form="<|startoftext|>{content}<|extra_0|>"),
        actual_special_token_ids=token_ids, original_special_tokens=rows,
        original_special_token_count=len(rows), all_declared_special_tokens_retained=True,
        generation_configuration=generation,
        generation_bos=dict(declaration="DECLARED" if generation_bos_declared else "ABSENT",
            value=generation.get("bos_token_id"), model_config_bos=config["bos_token_id"],
            tokenizer_bos=token_ids["<|startoftext|>"], native_role="NOT_OBSERVED"),
        generation_eos=dict(ids=eos_ids, pieces=[decoder[str(value)]["content"] for value in eos_ids],
            native_eog_equivalence="NOT_OBSERVED"),
        original_metadata_files=original_files,
        model_pointer=dict(bytes=MODEL_BYTES, sha256=MODEL_SHA256,
            previous_hymt2_model_bytes=PREVIOUS_MODEL_BYTES,
            size_difference_bytes=MODEL_BYTES - PREVIOUS_MODEL_BYTES,
            size_difference_reason="NOT_OBSERVED"),
        weights="NOT_DOWNLOADED", model_header_download="NOT_RUN",
        gguf_header_and_tensors="NOT_OBSERVED", full_vocabulary_and_merges="NOT_OBSERVED",
        native_token_roles="NOT_OBSERVED", native_eog_set="NOT_OBSERVED",
        runtime_execution="NOT_RUN", runtime_compatibility="NOT_ESTABLISHED",
        license_scope="Original pinned bytes and declared identifier only; no distribution clearance")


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
            if not item.is_dir() and (Path(item.filename).name.lower().startswith(("license", "notice", "copying"))
                    or Path(item.filename).suffix.lower() in (".txt", ".md")):
                require(len(payload) <= MAX_SMALL, "An original runtime notice exceeds its bound.")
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
    require(len(inventory) == len(entries), "Every original runtime member must be inspected.")
    require(sum(not row["directory"] and PurePosixPath(row["path"]).name == "llama-server.exe"
                for row in inventory) == 1, "Require one original CPU server in the inspected archive.")
    return selected, inventory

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
    values = {}
    for label, url in GITHUB_INPUTS.items():
        raw = retain_original(originals, "api/" + phase + "/runtime-" + label + ".json",
                              fetcher(url, MAX_JSON))
        values[label] = decode(raw)
    binding = dict(runtime=runtime_binding(values["release"], values["tag"], values["asset"]), hf={})
    for role, row in HF.items():
        values = {}
        for label, url in hf_urls(row).items():
            raw = retain_original(originals, "api/" + phase + "/" + role + "-" + label + ".json",
                                  fetcher(url, MAX_JSON))
            values[label] = decode(raw)
        binding["hf"][role] = hf_binding(role, values["info"], values["tree"])
    return binding


def inspect_inputs(originals, fetcher=fetch):
    before = read_binding(fetcher, originals, "before")
    archive = fetcher(ARCHIVE_URL, ARCHIVE_BYTES)
    notices, inventory = read_archive(archive, expected_bytes=ARCHIVE_BYTES, expected_sha256=ARCHIVE_SHA256)
    retain_original(originals, "runtime-inventory.json", (json.dumps(dict(
        kind="DERIVED_FROM_COMPLETE_ORIGINAL_ZIP", bytes=len(archive),
        sha256=hashlib.sha256(archive).hexdigest(), full_crc="PASS", inventory=inventory),
        ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("ascii"))
    for path, raw in notices.items():
        retain_original(originals, "runtime-notices/" + path, raw)
    identities = {}
    for path, url in SMALL_INPUTS.items():
        role, name = path.split("/", 2)[1:]
        raw = retain_original(originals, path, fetcher(url, 1024 if name == MODEL_NAME else MAX_SMALL))
        identities[path] = admit_small(name, raw, before["hf"][role]["files"][name])
    metadata = metadata_observations(originals)
    after = read_binding(fetcher, originals, "after")
    require(before == after, "The fixed input metadata changed during byte inspection.")
    return dict(binding=before, archive=dict(bytes=len(archive),
        sha256=hashlib.sha256(archive).hexdigest(), full_crc="PASS",
        extracted=False, executed=False, inventory=inventory),
        metadata_files=identities, metadata=metadata)


def emit_frame(value, output=None):
    output = sys.stdout if output is None else output
    line = "RES09_HYMT3_INPUT " + json.dumps(value, ensure_ascii=True, sort_keys=True,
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


def inspect_and_emit(output=None, *, fetcher=fetch, source=source_identity):
    originals, result, first, before = {}, None, None, None
    try:
        before = source()
        result = inspect_inputs(originals, fetcher)
    except BaseException as error:
        first = error
    try:
        after = source()
        require(before is not None and after == before, "The inspector source changed during inspection.")
    except BaseException as error:
        first = retain(first, error, "Inspector source readback also failed")
    report = dict(schema="resonance-hymt3-read-only-input-inspection/1",
        status="INSPECTED_NOT_EXECUTED" if first is None else "FAIL",
        source=before, result=result, model_download="NOT_RUN", model_execution="NOT_RUN",
        model_header_download="NOT_RUN", runtime_execution="NOT_RUN",
        gguf_header_and_tensors="NOT_OBSERVED", native_token_roles="NOT_OBSERVED",
        runtime_compatibility="NOT_ESTABLISHED",
        application_build="NOT_RUN", application_install="NOT_RUN", quality="NOT_ACCEPTED",
        native_acceptance_limits=dict(cpu_threads=2, context_tokens=2048, request_seconds=180,
            readiness_seconds=600, probe_seconds=10800, total_seconds=14400,
            maximum_model_file_bytes=10 * 1024**3),
        corpus_git_blob_sha1=CORPUS_BLOB, original_directional_pairs=96,
        originals={path: dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
                   for path, raw in sorted(originals.items())})
    if first is not None:
        report["error"] = error_record(first)
    for path, raw in sorted(originals.items()):
        try:
            emit_original(path, raw, output)
        except BaseException as error:
            first = retain(first, error, "Original metadata framing also failed")
    if first is not None:
        report["status"] = "FAIL"
        report["error"] = error_record(first)
    try:
        emit_original("inspection.json", (json.dumps(report, ensure_ascii=True,
            sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii"), output)
        emit_frame(dict(kind="inspection-complete", status=report["status"],
            source=before, files=len(originals) + 1, quality="NOT_ACCEPTED",
            runtime_executed=False, model_downloaded=False), output)
    except BaseException as error:
        first = retain(first, error, "Inspection outcome framing also failed")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return report


def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1
            and sys.version_info[:3] == (3, 11, 9)
            and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
            and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_REF") == BRANCH,
            "Use the one reviewed hosted read-only inspector.")
    inspect_and_emit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
