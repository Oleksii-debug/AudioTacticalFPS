"""Transport frozen original Actions artifact bytes without running their contents.

This module imports only Python's standard library. It neither imports product
code nor invokes subprocesses, tests, models or artifact-provided instructions.
A separately reviewed, frozen manifest is mandatory. No workflow is supplied.
"""
from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
MANIFEST_SCHEMA = "res11-original-artifact-transport/1"
PREFIX = "PLAN6_TRANSPORT_"
MAX_MANIFEST_BYTES = 128 * 1024
MAX_API_BYTES = 256 * 1024
MAX_ZIP_BYTES = 4 * 1024 * 1024
MAX_UNPACKED_BYTES = 32 * 1024 * 1024
MAX_MEMBER_BYTES = 8 * 1024 * 1024
MAX_MEMBERS = 4096
MAX_LOG_BYTES = 8 * 1024 * 1024
ZIP_CHUNK_CHARS = 4000
TEXT_SUFFIXES = frozenset((".json", ".jsonl", ".ndjson", ".log", ".txt", ".out", ".err"))
TEXT_BASENAMES = frozenset(("stdout", "stderr"))
TOP_FIELDS = frozenset(("schema", "state", "repository", "purpose", "artifacts"))
ITEM_FIELDS = frozenset((
    "key", "run_id", "run_attempt", "source_commit", "artifact_id",
    "name", "bytes", "sha256", "extra_text_members",
))


class TransportError(Exception):
    """Only fixed, nonsensitive diagnostic messages may be raised here."""


def require(condition, message):
    if not condition:
        raise TransportError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def strict_json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "Duplicate JSON member.")
            result[key] = value
        return result

    def nonfinite(_value):
        raise TransportError("Nonfinite JSON number.")

    return json.loads(data, object_pairs_hook=pairs, parse_constant=nonfinite)


def exact_integer(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def valid_path(value, *, directory=False):
    require(isinstance(value, str) and 0 < len(value) <= 1024,
            "Invalid ZIP member path.")
    require("\\" not in value and ":" not in value
            and not any(ord(char) < 32 or ord(char) == 127 for char in value),
            "Unsafe ZIP member path.")
    normalized = value[:-1] if directory and value.endswith("/") else value
    path = PurePosixPath(normalized)
    require(normalized and path.parts and not path.is_absolute()
            and str(path) == normalized
            and all(part not in ("", ".", "..") for part in path.parts),
            "Noncanonical ZIP member path.")
    return normalized


def read_manifest(path, selected_key):
    with path.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST_BYTES + 1)
    require(0 < len(raw) <= MAX_MANIFEST_BYTES, "Manifest byte bound exceeded.")
    manifest = strict_json(raw)
    require(type(manifest) is dict and set(manifest) == TOP_FIELDS,
            "Unexpected manifest fields.")
    require(manifest["schema"] == MANIFEST_SCHEMA
            and manifest["state"] == "FROZEN"
            and manifest["repository"] == REPOSITORY,
            "A frozen manifest for the fixed repository is required.")
    require(isinstance(manifest["purpose"], str)
            and 0 < len(manifest["purpose"]) <= 512,
            "Manifest purpose is missing or oversized.")
    items = manifest["artifacts"]
    require(type(items) is list and 1 <= len(items) <= 32,
            "Manifest artifact count is invalid.")
    keys, ids = set(), set()
    selected = None
    for item in items:
        require(type(item) is dict and set(item) == ITEM_FIELDS,
                "Unexpected artifact binding fields.")
        require(isinstance(item["key"], str)
                and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", item["key"]) is not None,
                "Invalid artifact key.")
        require(item["key"] not in keys and item["artifact_id"] not in ids,
                "Duplicate manifest artifact binding.")
        require(exact_integer(item["run_id"], 1, 10**16)
                and exact_integer(item["run_attempt"], 1, 1000)
                and exact_integer(item["artifact_id"], 1, 10**16)
                and exact_integer(item["bytes"], 1, MAX_ZIP_BYTES),
                "Invalid numeric artifact binding.")
        require(isinstance(item["source_commit"], str)
                and re.fullmatch(r"[0-9a-f]{40}", item["source_commit"]) is not None
                and isinstance(item["sha256"], str)
                and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) is not None,
                "Invalid source or ZIP digest binding.")
        require(isinstance(item["name"], str) and 0 < len(item["name"]) <= 255
                and not any(ord(char) < 32 or ord(char) == 127 for char in item["name"]),
                "Invalid artifact name binding.")
        extras = item["extra_text_members"]
        require(type(extras) is list and len(extras) <= MAX_MEMBERS,
                "Invalid additional text-member list.")
        checked = [valid_path(member) for member in extras]
        require(len(set(checked)) == len(checked), "Duplicate additional text member.")
        keys.add(item["key"])
        ids.add(item["artifact_id"])
        if item["key"] == selected_key:
            selected = item
    require(selected is not None, "Selected artifact is not in the frozen manifest.")
    return raw, manifest, selected


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def opener():
    # No environment proxy or automatic redirect can forward an API credential.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)


def api_get(kind, identifier, token):
    require(kind in ("runs", "artifacts", "zip")
            and exact_integer(identifier, 1, 10**16), "Unapproved API operation.")
    endpoint = ("artifacts/" + str(identifier) + "/zip" if kind == "zip"
                else kind + "/" + str(identifier))
    url = "https://api.github.com/repos/" + REPOSITORY + "/actions/" + endpoint
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "res11-pinned-original-artifact-transport",
    })
    try:
        with opener().open(request, timeout=60) as response:
            require(kind != "zip", "Expected the original ZIP redirect.")
            data = response.read(MAX_API_BYTES + 1)
            require(len(data) <= MAX_API_BYTES, "API metadata byte bound exceeded.")
            return strict_json(data)
    except urllib.error.HTTPError as exc:
        if kind == "zip" and exc.code in (301, 302, 303, 307, 308):
            location = exc.headers.get("Location")
            require(location is not None, "Missing original ZIP redirect.")
            return location
        raise TransportError("GitHub artifact API returned an unsuccessful status.") from None
    except urllib.error.URLError:
        raise TransportError("GitHub artifact API transport failed.") from None


def allowed_storage_url(value):
    parsed = urllib.parse.urlsplit(value)
    require(parsed.scheme == "https" and parsed.hostname
            and parsed.username is None and parsed.password is None
            and parsed.port in (None, 443) and not parsed.fragment,
            "Invalid anonymous artifact HTTPS redirect.")
    host = parsed.hostname.lower()
    # A URL is accepted only from the pinned GitHub artifact API response or its
    # bounded storage redirect chain, never from a manifest or artifact member.
    # Public storage endpoints used by GitHub Actions are allowed; arbitrary
    # domains, IP literals, loopback, local networks and the API host are not.
    allowed = (
        re.fullmatch(r"[a-z0-9-]+\.blob\.core\.windows\.net", host) is not None
        or re.fullmatch(r"[a-z0-9.-]+\.actions\.githubusercontent\.com", host) is not None
        or host == "objects.githubusercontent.com"
        or re.fullmatch(r"[a-z0-9-]+\.githubusercontent\.com", host) is not None
        or re.fullmatch(r"[a-z0-9.-]+\.s3(?:[.-][a-z0-9-]+)?\.amazonaws\.com", host) is not None
    )
    require(allowed, "Artifact redirect host is outside approved storage providers.")
    return value


def download_original(location, expected_size):
    for _redirect in range(4):
        location = allowed_storage_url(location)
        # This brand-new request has no Authorization header or cookie jar.
        request = urllib.request.Request(location, headers={
            "User-Agent": "res11-pinned-original-artifact-transport",
        })
        try:
            with opener().open(request, timeout=60) as response:
                data = response.read(expected_size + 1)
            require(len(data) == expected_size, "Original ZIP size mismatch.")
            return data
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                next_location = exc.headers.get("Location")
                require(next_location is not None, "Missing anonymous storage redirect.")
                location = urllib.parse.urljoin(location, next_location)
                continue
            raise TransportError("Anonymous artifact storage returned an unsuccessful status.") from None
        except urllib.error.URLError:
            raise TransportError("Anonymous artifact download failed.") from None
    raise TransportError("Anonymous artifact redirect bound exceeded.")


def zip_inventory(payload):
    members, contents = [], {}
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        infos = archive.infolist()
        require(1 <= len(infos) <= MAX_MEMBERS, "ZIP member-count bound exceeded.")
        require(sum(info.file_size for info in infos) <= MAX_UNPACKED_BYTES,
                "ZIP unpacked-byte bound exceeded.")
        normalized_names = set()
        file_names = set()
        for info in infos:
            directory = info.is_dir()
            path = valid_path(info.filename, directory=directory)
            require(path not in normalized_names, "ZIP has duplicate or aliased member names.")
            normalized_names.add(path)
            require(0 <= info.file_size <= MAX_MEMBER_BYTES
                    and 0 <= info.compress_size <= len(payload),
                    "ZIP member-byte bound exceeded.")
            require(not (info.flag_bits & 1), "Encrypted ZIP members are unsupported.")
            require(info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    "ZIP compression is outside the Actions transport contract.")
            mode = (info.external_attr >> 16) & 0o170000
            require(mode in ((0, 0o040000) if directory else (0, 0o100000)),
                    "ZIP symlink or special-file member is forbidden.")
            require(not directory or info.file_size == 0, "Nonempty ZIP directory member.")
            data = archive.read(info)  # Each original member CRC is checked here.
            require(len(data) == info.file_size, "ZIP member size disagrees with its directory.")
            members.append(dict(path=info.filename, bytes=len(data),
                                sha256=sha256(data), directory=directory))
            if not directory:
                contents[path] = data
                file_names.add(path)
        for path in normalized_names:
            require(not any(str(parent) in file_names for parent in PurePosixPath(path).parents
                            if str(parent) != "."),
                    "ZIP file/directory path collision.")
    return sorted(members, key=lambda member: member["path"]), contents


def line(kind, value):
    # ASCII JSON escapes original text controls and embedded newlines. Decoding
    # content reconstructs the exact original UTF-8 bytes; binary text is base64.
    return PREFIX + kind + " " + json.dumps(
        value, ensure_ascii=True, separators=(",", ":"), allow_nan=False,
    ) + "\n"


def plan_output(manifest_raw, manifest, item, run, payload, members, contents):
    key = item["key"]
    selected_paths = {
        path for path in contents
        if PurePosixPath(path).suffix.lower() in TEXT_SUFFIXES
        or PurePosixPath(path).name.lower() in TEXT_BASENAMES
    }
    extras = set(item["extra_text_members"])
    require(extras <= set(contents), "A frozen additional text member is absent.")
    selected_paths.update(extras)
    lines = [line("ARTIFACT", dict(
        key=key, repository=REPOSITORY, artifact_id=item["artifact_id"],
        name=item["name"], bytes=len(payload), sha256=sha256(payload),
        original_run_id=item["run_id"], original_run_attempt=item["run_attempt"],
        original_source_commit=item["source_commit"], original_run_status=run["status"],
        original_run_conclusion=run["conclusion"], manifest_sha256=sha256(manifest_raw),
        transport_script_sha256=sha256(Path(__file__).read_bytes()),
        read_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        crc="PASS", members=members, text_members=sorted(selected_paths),
        model_calls=0, product_imports=0, subprocesses=0, remote_mutations=0,
    ))]
    encoded = base64.b64encode(payload).decode("ascii")
    parts = (len(encoded) + ZIP_CHUNK_CHARS - 1) // ZIP_CHUNK_CHARS
    for index in range(parts):
        lines.append(line("ZIP", dict(
            key=key, part=index, parts=parts,
            data=encoded[index * ZIP_CHUNK_CHARS:(index + 1) * ZIP_CHUNK_CHARS],
        )))
    for path in sorted(selected_paths):
        data = contents[path]
        try:
            content, encoding = data.decode("utf-8", errors="strict"), "utf-8"
        except UnicodeError:
            content, encoding = base64.b64encode(data).decode("ascii"), "base64"
        lines.append(line("FILE", dict(
            key=key, path=path, bytes=len(data), sha256=sha256(data),
            encoding=encoding, content=content,
        )))
    lines.append(line("END", dict(
        key=key, status="ORIGINAL_BYTES_READ_COMPLETE",
        original_run_conclusion=run["conclusion"],
        original_zip_sha256=item["sha256"], original_members=len(members),
        emitted_text_members=len(selected_paths),
        purpose=manifest["purpose"], maximum_transport_log_bytes=MAX_LOG_BYTES,
        automatic_retry=False, model_calls=0, product_imports=0,
        scope="Original stored bytes only. This receipt does not assert product or semantic acceptance.",
    )))
    total = sum(len(value.encode("utf-8")) for value in lines)
    require(total <= MAX_LOG_BYTES,
            "Transport would exceed 8 MiB; no original payload was emitted.")
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--artifact", required=True,
                        help="Exact artifact key in the frozen manifest.")
    args = parser.parse_args()
    raw, manifest, item = read_manifest(args.manifest, args.artifact)
    token = os.environ.pop("RES11_ARTIFACT_READ_TOKEN", "")
    require(isinstance(token, str) and 0 < len(token) <= 4096,
            "A scoped read-only Actions token is required.")
    run = api_get("runs", item["run_id"], token)
    require(type(run) is dict and run["id"] == item["run_id"]
            and run["run_attempt"] == item["run_attempt"]
            and run["head_sha"] == item["source_commit"]
            and run["status"] == "completed" and run["conclusion"] is not None
            and run["repository"]["full_name"] == REPOSITORY
            and run["head_repository"]["full_name"] == REPOSITORY,
            "Original completed run identity does not match the frozen manifest.")
    metadata = api_get("artifacts", item["artifact_id"], token)
    require(type(metadata) is dict and metadata["id"] == item["artifact_id"]
            and metadata["name"] == item["name"]
            and metadata["size_in_bytes"] == item["bytes"]
            and metadata["digest"] == "sha256:" + item["sha256"]
            and metadata["expired"] is False
            and metadata["workflow_run"]["id"] == item["run_id"]
            and metadata["workflow_run"]["head_sha"] == item["source_commit"],
            "Original Actions artifact identity does not match the frozen manifest.")
    location = api_get("zip", item["artifact_id"], token)
    del token
    payload = download_original(location, item["bytes"])
    del location
    require(sha256(payload) == item["sha256"], "Original ZIP SHA-256 mismatch.")
    members, contents = zip_inventory(payload)
    output = plan_output(raw, manifest, item, run, payload, members, contents)
    # All bytes and the entire log budget have been validated before output.
    for output_line in output:
        sys.stdout.write(output_line)
    sys.stdout.flush()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never print request headers, credentials, signed storage URLs or
        # external exception strings, including ZIP member contents.
        message = str(exc) if isinstance(exc, TransportError) else "Transport stopped; external exception detail withheld."
        sys.stdout.write(line("ERROR", dict(type=type(exc).__name__, message=message)))
        sys.stdout.flush()
        raise SystemExit(1)
