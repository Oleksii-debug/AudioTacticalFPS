"""Acquire fixed official Qwen3 inputs and audit the exact conversion environment.

This module is stdlib-only. Model data is never imported. The report from the
metadata-only stage is admitted by its exact SHA before any acquisition.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import importlib.metadata as distributions
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import stat
import sys
import sysconfig
import time
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener
import zipfile

MODEL = "Qwen/Qwen3-4B-Instruct-2507"
REVISION = "cdbee75f17c01a7cc42f958dc650907174af0554"
ALIAS = "qwen3-4b-instruct-2507-q8_0"
UPSTREAM = "4762ad7316dcdec20016ab5985fb46a27902204d"
METADATA_SHA256 = "3d4b41b8f96529b40ca2a0abe077ac2353d10be76c18681d33ba5f548cfed1f7"
LOCK_SHA256 = "63432a43ce6b695edd6852242ea7f1c861be46795a58a5b5f4227b7dc3d1f9fa"
WEIGHTS = {
    "model-00001-of-00003.safetensors": (3957900840, "75311d91bb08cf0b882913da464a1e722a31fb44db35208663487efb7a3d8ed6"),
    "model-00002-of-00003.safetensors": (3987450520, "0b48adbb1f60e901153d91907ba11ce63bd4b8b584482e730f48808d055dfba1"),
    "model-00003-of-00003.safetensors": (99630640, "7dd39ccca5e4de123c74c14af44c9bf2eb75df33b4614382af0134528e060d5d"),
}
SMALL = {".gitattributes", "LICENSE", "README.md", "config.json", "generation_config.json",
         "merges.txt", "model.safetensors.index.json", "tokenizer.json", "tokenizer_config.json", "vocab.json"}
HOSTS = frozenset(("huggingface.co", "us.aws.cdn.hf.co", "cas-bridge.xethub.hf.co",
    "cdn-lfs.huggingface.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co",
    "files.pythonhosted.org", "download.pytorch.org", "download-r2.pytorch.org"))
RESERVE = 1024**3


def require(value, message):
    if not value:
        raise RuntimeError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key.")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


def regular(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not path.is_symlink(), "Expected an ordinary file.")
    return info


def same_stat(a, b):
    return (a.st_dev, a.st_ino, a.st_size, a.st_mtime_ns) == (b.st_dev, b.st_ino, b.st_size, b.st_mtime_ns)


def digest(path):
    before = regular(path)
    result, count = hashlib.sha256(), 0
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require(same_stat(before, opened), "File changed before hashing.")
        while block := stream.read(1024**2):
            result.update(block)
            count += len(block)
        require(same_stat(opened, os.fstat(stream.fileno())) and same_stat(opened, regular(path)),
                "File changed while hashing.")
    require(count == before.st_size, "File size changed while hashing.")
    return result.hexdigest()


def write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def filename(value):
    require(type(value) is str and re.fullmatch(r"[A-Za-z0-9_.+%-]+", value)
            and value not in (".", ".."), "Unsafe fixed input filename.")
    return value


def records(path, expected_sha):
    require(expected_sha == METADATA_SHA256, "Use the exact admitted official metadata digest.")
    require(regular(path).st_size <= 2 * 1024**2 and digest(path) == expected_sha,
            "Official metadata receipt changed.")
    value = decode(path.read_bytes())
    require(value["schema"] == "resonance-qwen3-official-input-metadata/1"
            and value["status"] == "OFFICIAL_METADATA_ADMITTED_NO_RUNTIME"
            and value["upstream_converter_commit"] == UPSTREAM, "Metadata stage did not admit these inputs.")
    model, conversion = value["model"], value["conversion"]
    require((model["repository"], model["revision"], model["alias"], model["license"])
            == (MODEL, REVISION, ALIAS, "Apache-2.0"), "Wrong official model identity.")
    assets = model["assets"]
    require(len(assets) == 13 and {row["path"] for row in assets} == SMALL | set(WEIGHTS),
            "Incomplete official model inventory.")
    prefix = "https://huggingface.co/" + MODEL + "/resolve/" + REVISION + "/"
    for row in assets:
        name = filename(row["path"])
        require(type(row["bytes"]) is int and row["bytes"] > 0
                and re.fullmatch("[0-9a-f]{64}", row["sha256"])
                and re.fullmatch("[0-9a-f]{40}", row["git_blob"])
                and row["url"] == prefix + name, "Changed official model asset record.")
        if name in WEIGHTS:
            require((row["bytes"], row["sha256"]) == WEIGHTS[name] and row["lfs"] is True,
                    "Changed official safetensors pin.")
        else:
            require(row["bytes"] <= 32 * 1024**2 and row["payload_read"] is True,
                    "Unreviewed auxiliary asset.")
    wheels = conversion["files"]
    require(len(wheels) == len({row["name"] for row in wheels}) == 27
            and conversion["count"] == 27
            and sum(row["bytes"] for row in wheels) == conversion["bytes"], "Wrong converter closure.")
    selected = {row["name"]: row["version"] for row in wheels}
    require(selected.get("torch") == "2.2.1+cpu" and selected.get("protobuf") == "4.25.8"
            and selected.get("transformers") == "4.57.6" and selected.get("numpy") == "1.26.4"
            and "ctranslate2" not in selected, "Wrong stock converter versions.")
    lock = ""
    for row in sorted(wheels, key=lambda item: item["name"]):
        filename(row["filename"])
        require(type(row["bytes"]) is int and 0 < row["bytes"] < 300 * 1024**2
                and re.fullmatch("[0-9a-f]{64}", row["sha256"]), "Invalid wheel pin.")
        allowed(row["url"])
        lock += row["name"] + "==" + row["version"] + " --hash=sha256:" + row["sha256"] + "\n"
    require(hashlib.sha256(lock.encode("utf-8")).hexdigest() == conversion["lock_sha256"] == LOCK_SHA256,
            "Exact converter lock changed.")
    return value, assets, wheels, lock


def allowed(url):
    item = urlsplit(url)
    require(item.scheme == "https" and item.hostname in HOSTS and not item.username
            and not item.password and not item.fragment and item.port in (None, 443),
            "Input acquisition left its fixed HTTPS authorities.")
    return url


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch(row, path, deadline):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect())
    url = allowed(row["url"])
    for _ in range(6):
        require(time.monotonic() < deadline, "Input acquisition deadline.")
        request = Request(url, headers={"Accept-Encoding": "identity", "User-Agent": "Resonance-Qwen3-inputs/1"})
        try:
            response = opener.open(request, timeout=min(30, max(1, deadline - time.monotonic())))
        except HTTPError as error:
            if error.code not in (301, 302, 303, 307, 308):
                error.close()
                raise RuntimeError("Fixed input request failed with HTTP status " + str(error.code) + ".") from None
            location = error.headers.get("Location", "")
            error.close()
            require(location, "Missing fixed-input redirect.")
            url = allowed(urljoin(url, location))
            continue
        total, value = 0, hashlib.sha256()
        with response, path.open("xb") as stream:
            require(response.status == 200 and response.headers.get("Content-Encoding", "identity") == "identity",
                    "Input response is not complete unencoded bytes.")
            while True:
                require(time.monotonic() < deadline, "Input acquisition deadline.")
                require(shutil.disk_usage(path.parent).free >= RESERVE, "Input acquisition reached its disk reserve.")
                block = response.read1(min(1024**2, row["bytes"] - total + 1))
                if not block:
                    break
                total += len(block)
                require(total <= row["bytes"], "Input exceeds its pinned size.")
                stream.write(block)
                value.update(block)
            stream.flush()
            os.fsync(stream.fileno())
        require(total == row["bytes"] and value.hexdigest() == row["sha256"]
                and digest(path) == row["sha256"], "Acquired input differs from its authoritative hash.")
        return {"file": path.name, "bytes": total, "sha256": value.hexdigest(), "final_host": urlsplit(url).hostname}
    raise RuntimeError("Too many fixed input redirects.")


def fetch(row, path, deadline):
    try:
        return _fetch(row, path, deadline)
    except (OSError, ValueError, http.client.HTTPException) as error:
        # Redirect queries can contain short-lived bearer signatures. Preserve
        # the exception class and fixed input identity, never a transport URL.
        raise RuntimeError("Fixed input transport failed (" + type(error).__name__ + ").") from None


def acquire(args, assets, wheels):
    require(not args.output.exists(), "Input output must be new.")
    args.output.mkdir(parents=True)
    selected = wheels if args.phase == "wheels" else assets
    needed = sum(row["bytes"] for row in selected) + RESERVE
    if args.phase == "model":
        needed += 6 * 1024**3
    require(shutil.disk_usage(args.output).free >= needed, "Insufficient measured space for inputs, conversion and reserve.")
    deadline = time.monotonic() + (1200 if args.phase == "wheels" else 3600)
    result = []
    for row in selected:
        name = row["filename"] if args.phase == "wheels" else row["path"]
        args.active_input = filename(name)
        result.append(fetch(row, args.output / args.active_input, deadline))
    require({p.name for p in args.output.iterdir()} == {row["file"] for row in result},
            "Unexpected acquired input file.")
    return {"status": "PINNED_INPUTS_ACQUIRED", "phase": args.phase, "files": result,
            "model_import": "NOT_RUN", "conversion": "NOT_RUN"}


def verify_model(root, assets):
    require(root.is_dir() and not root.is_symlink(), "Unsafe official model directory.")
    require({p.name for p in root.iterdir()} == {row["path"] for row in assets}, "Changed complete official model inventory.")
    result = []
    for row in assets:
        path = root / row["path"]
        require(regular(path).st_size == row["bytes"] and digest(path) == row["sha256"],
                "An official model input changed.")
        result.append({"path": row["path"], "bytes": row["bytes"], "sha256": row["sha256"]})
    return result


def distribution_record(path, name, version):
    """Only the owning wheel's top-level RECORD is regenerated by installation."""
    parts = PurePosixPath(path).parts
    if len(parts) != 2 or parts[1] != "RECORD" or not parts[0].endswith(".dist-info"):
        return False
    distribution, separator, actual_version = parts[0][:-len(".dist-info")].rpartition("-")
    canonical = re.sub(r"[-_.]+", "-", distribution).lower()
    require(separator and canonical == name and actual_version == version,
            "Original wheel has a foreign top-level RECORD.")
    return True


def audit(args, wheels):
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:3] == (3, 12, 16)
            and sys.platform == "linux", "Use the exact isolated Linux conversion interpreter.")
    canonical = lambda name: re.sub(r"[-_.]+", "-", name).lower()
    expected = {row["name"]: row["version"] for row in wheels}
    actual = {}
    for item in distributions.distributions():
        name = canonical(item.metadata["Name"])
        require(name not in actual, "Duplicate installed distribution.")
        actual[name] = item.version
    require(actual == expected, "Installed distributions differ from the exact27 input closure.")
    prefix, site = Path(sys.prefix).resolve(strict=True), Path(sysconfig.get_path("purelib")).resolve(strict=True)
    require(site.is_relative_to(prefix), "Conversion package path escaped the private prefix.")
    require({p.name for p in args.wheels.iterdir()} == {row["filename"] for row in wheels}, "Changed wheel directory.")
    inventory, installed, seen, members, expanded, record_count = [], [], set(), 0, 0, 0
    for row in sorted(wheels, key=lambda item: item["name"]):
        args.active_input = filename(row["filename"])
        wheel = args.wheels / args.active_input
        require(regular(wheel).st_size == row["bytes"] and digest(wheel) == row["sha256"], "Changed original wheel.")
        with zipfile.ZipFile(wheel) as archive:
            entries = archive.infolist()
            names = [entry.filename for entry in entries]
            require(len(names) == len(set(names)), "Duplicate original wheel member.")
            local_rows, wheel_records = [], 0
            for entry in entries:
                relative = PurePosixPath(entry.filename)
                mode = stat.S_IFMT(entry.external_attr >> 16)
                require(not relative.is_absolute() and all(p not in ("", ".", "..") for p in relative.parts)
                        and "\\" not in entry.filename and ":" not in entry.filename
                        and mode in (0, stat.S_IFREG, stat.S_IFDIR) and not entry.flag_bits & 1,
                        "Unsafe original wheel member.")
                members += 1
                expanded += entry.file_size
                require(members < 50000 and expanded < 3 * 1024**3, "Unexpected converter wheel geometry.")
                if entry.is_dir():
                    continue
                value, count = hashlib.sha256(), 0
                with archive.open(entry) as stream:
                    while block := stream.read(1024**2):
                        value.update(block)
                        count += len(block)
                require(count == entry.file_size, "Incomplete original wheel member.")
                local_rows.append({"path": entry.filename, "bytes": count, "sha256": value.hexdigest()})
                if distribution_record(entry.filename, row["name"], row["version"]):
                    record_count += 1
                    wheel_records += 1
                    continue
                if ".data/" in entry.filename:
                    _, tail = entry.filename.split(".data/", 1)
                    scheme, slash, rest = tail.partition("/")
                    require(slash and scheme == "data", "Unreviewed fixed wheel data scheme.")
                    target = prefix / rest
                else:
                    target = site / entry.filename
                require(target.resolve(strict=True).is_relative_to(prefix) and target not in seen,
                        "Installed file escapes or overlaps its private prefix.")
                seen.add(target)
                require(regular(target).st_size == count and digest(target) == value.hexdigest(),
                        "Installed bytes differ from the original pinned wheel: " + entry.filename)
                installed.append({"distribution": row["name"], "path": str(target.relative_to(prefix)),
                                  "bytes": count, "sha256": value.hexdigest()})
        require(wheel_records == 1, "Original wheel must contain exactly its one top-level RECORD.")
        require(digest(wheel) == row["sha256"], "Original wheel changed during installed audit.")
        inventory.append({"filename": row["filename"], "sha256": row["sha256"], "members": local_rows})
    require(record_count == 27, "Incomplete original distribution RECORD coverage.")
    return {"status": "ALL_ORIGINAL_WHEEL_BYTES_MATCH", "versions": actual, "installed_prefix": str(prefix),
            "wheel_count": 27, "original_archive_members": members, "original_expanded_bytes": expanded,
            "original_record_members": record_count, "original_wheels": inventory, "installed_files": installed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("acquire", "audit"))
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--metadata-sha256", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--phase", choices=("wheels", "model"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--wheels", type=Path)
    args = parser.parse_args()
    require(not args.receipt.exists(), "Receipt must be new.")
    result = {"status": "FAIL", "mode": args.mode, "phase": args.phase,
              "metadata_sha256": args.metadata_sha256}
    try:
        result["stage"] = "metadata_admission"
        _, assets, wheels, _ = records(args.metadata, args.metadata_sha256)
        result["stage"] = args.mode
        if args.mode == "acquire":
            require(args.phase and args.output and not args.wheels, "Invalid acquisition arguments.")
            result["disk_before"] = shutil.disk_usage(args.output.parent)._asdict()
            result["required_free_bytes"] = sum(row["bytes"] for row in
                (wheels if args.phase == "wheels" else assets)) + RESERVE
            if args.phase == "model":
                result["required_free_bytes"] += 6 * 1024**3
            result.update(acquire(args, assets, wheels))
            result["disk_after"] = shutil.disk_usage(args.output.parent)._asdict()
        else:
            require(args.wheels and not args.phase and not args.output, "Invalid installed audit arguments.")
            result.update(audit(args, wheels))
    except BaseException as error:
        result["status"] = "FAIL"
        result["error_type"] = type(error).__name__
        result["error"] = str(error) if type(error) is RuntimeError else "Fixed input operation failed."
        raise
    finally:
        if hasattr(args, "active_input"):
            result["active_input"] = args.active_input
        write_json(args.receipt, result)


if __name__ == "__main__":
    main()
