"""Acquire or audit only the already pinned NLLB qualification inputs.

No package installation, framework import, conversion or inference occurs here.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
import argparse
import base64
import csv
import hashlib
import importlib.metadata as metadata
import importlib.util
import io
import json
import os
import stat
import sys
import sysconfig
import time
import urllib.parse
import urllib.request
import zipfile

LOCK_SHA = "962b8a2135d2a31c0d9047efede46365a5f009e213eda993d7c0903df86f69fc"
WHEEL_BYTES = 266054507
WHEEL_MEMBERS = 18774
WHEEL_EXPANDED = 969242128
REVISION = "f8d333a098d19b4fd9a8b18f94170487ad3f821d"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            result.update(block)
    return result.hexdigest()


def module(path):
    spec = importlib.util.spec_from_file_location("_nllb_input_conversion", path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def records(lock, metadata_path):
    raw = lock.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == LOCK_SHA, "Wrong original conversion lock")
    receipt = json.loads(metadata_path.read_text(encoding="utf-8"))
    rows = receipt["files"]
    rebuilt = "".join(f"{r['name']} @ {r['url']} --hash=sha256:{r['sha256']}\n"
                      for r in sorted(rows, key=lambda row: row["name"])).encode()
    require(rebuilt == raw and len(rows) == 27
            and len({r["name"] for r in rows}) == 27
            and sum(r["bytes"] for r in rows) == WHEEL_BYTES,
            "Recovered metadata differs from the complete original lock")
    for row in rows:
        require(Path(row["filename"]).name == row["filename"]
                and row["filename"].endswith(".whl")
                and type(row["bytes"]) is int and row["bytes"] > 0,
                "Invalid selected wheel metadata")
    return rows


def fetch(row, destination, deadline):
    require(not destination.exists() and not destination.is_symlink(), "Input path already exists")
    temporary = destination.with_name(destination.name + ".partial")
    request = urllib.request.Request(row["url"], headers={"Accept-Encoding": "identity",
                                                        "User-Agent": "Resonance-NLLB-pin/1"})
    digest_sha = hashlib.sha256()
    digest_git = hashlib.sha1(b"blob " + str(row["bytes"]).encode("ascii") + b"\0")
    count = 0
    with urllib.request.urlopen(request, timeout=30) as response, temporary.open("xb") as stream:
        require(urllib.parse.urlsplit(response.url).scheme == "https", "Non-HTTPS input redirect")
        while block := response.read(1024 * 1024):
            require(time.monotonic() < deadline, "Input acquisition deadline")
            count += len(block)
            require(count <= row["bytes"], "Input exceeded the exact published size")
            digest_sha.update(block)
            digest_git.update(block)
            stream.write(block)
        stream.flush()
        os.fsync(stream.fileno())
    require(count == row["bytes"], "Input ended before the exact published size")
    actual = {"sha256": digest_sha.hexdigest(), "git_blob": digest_git.hexdigest()}
    require(actual[row["authority"]] == row["digest"], "Input differs from its published digest")
    os.link(temporary, destination)
    temporary.unlink()
    return {**row, "local": str(destination), "measured_sha256": actual["sha256"],
            "measured_git_blob": actual["git_blob"]}


def acquire(args, rows):
    args.output.mkdir(parents=True, exist_ok=False)
    for subdir in ("official-model", "wheels"):
        (args.output / subdir).mkdir()
    converter = module(args.converter)
    inputs = [(dict(row, authority="sha256", digest=row["sha256"]),
               args.output / "wheels" / row["filename"]) for row in rows]
    for name, (size, kind, expected) in sorted(converter.ASSETS.items()):
        row = {"filename": name, "bytes": size, "authority": kind, "digest": expected,
               "url": "https://huggingface.co/facebook/nllb-200-distilled-600M/resolve/" + REVISION + "/" + name}
        inputs.append((row, args.output / "official-model" / name))
    require(len(inputs) == 35 and sum(row["bytes"] for row, _ in inputs) == 2748708478,
            "Wrong complete qualification input inventory")
    deadline = time.monotonic() + 1200
    with ThreadPoolExecutor(max_workers=2) as pool:
        completed = list(pool.map(lambda pair: fetch(*pair, deadline), inputs))
    converter.verify_assets(args.output / "official-model")
    lock = "".join(f"{r['name']}=={r['version']} --hash=sha256:{r['sha256']}\n"
                   for r in sorted(rows, key=lambda row: row["name"]))
    (args.output / "offline-conversion.lock").write_text(lock, encoding="utf-8")
    return {"status": "PINNED_INPUT_ACQUISITION_PASS", "files": completed,
            "official_lock_sha256": LOCK_SHA, "bytes": 2748708478, "files_count": 35,
            "conversion": "NOT_RUN", "inference": "NOT_RUN"}


def installed(args, rows):
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated,
            "Audit through the isolated pinned CPython 3.12 runtime")
    canonical = lambda name: name.lower().replace("_", "-").replace(".", "-")
    expected = {r["name"]: r["version"] for r in rows}
    selected = {}
    for distribution in metadata.distributions():
        name = canonical(distribution.metadata["Name"])
        require(name not in selected, "Duplicate installed distribution")
        selected[name] = distribution.version
    require(selected == expected, "Installed conversion environment differs from its exact27 closure")
    site = Path(sysconfig.get_path("purelib")).resolve(strict=True)
    prefix = Path(sys.prefix).resolve(strict=True)
    require(site.is_relative_to(prefix), "Conversion site-packages escaped the private prefix")
    files, seen, expanded, members = [], set(), 0, 0
    for row in sorted(rows, key=lambda item: item["name"]):
        wheel = args.wheels / row["filename"]
        require(wheel.is_file() and not wheel.is_symlink()
                and wheel.stat().st_size == row["bytes"] and digest(wheel) == row["sha256"],
                "Pinned input wheel changed")
        with zipfile.ZipFile(wheel) as archive:
            infos = archive.infolist()
            members += len(infos)
            expanded += sum(info.file_size for info in infos)
            names = [entry.filename for entry in infos]
            require(len(names) == len(set(names)), "Duplicate archive member")
            for entry in infos:
                path = PurePosixPath(entry.filename)
                require(not path.is_absolute() and all(p not in ("", ".", "..") for p in path.parts)
                        and "\\" not in entry.filename
                        and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG, stat.S_IFDIR)
                        and not entry.flag_bits & 1, "Unsafe pinned wheel member")
                if entry.is_dir() or entry.filename.endswith(".dist-info/RECORD"):
                    continue
                if ".data/" in entry.filename:
                    head, tail = entry.filename.split(".data/", 1)
                    scheme, slash, relative = tail.partition("/")
                    require(slash and scheme == "data", "Unexpected wheel data scheme")
                    target = prefix / relative
                else:
                    target = site / entry.filename
                require(target.resolve(strict=True).is_relative_to(prefix)
                        and not target.is_symlink()
                        and stat.S_ISREG(target.lstat().st_mode), "Unsafe installed wheel member")
                require(target not in seen, "Overlapping installed wheel payload")
                seen.add(target)
                payload = archive.read(entry)
                expected_hash = hashlib.sha256(payload).hexdigest()
                require(target.stat().st_size == len(payload) and digest(target) == expected_hash,
                        "Installed conversion wheel member differs: " + entry.filename)
                files.append({"distribution": row["name"], "path": str(target.relative_to(prefix)),
                              "bytes": len(payload), "sha256": expected_hash})
    require((members, expanded) == (WHEEL_MEMBERS, WHEEL_EXPANDED),
            "Complete wheel archive inventory changed")
    return {"status": "INSTALLED_ORIGINAL_WHEEL_BYTES_PASS", "lock_sha256": LOCK_SHA,
            "versions": selected, "installed_prefix": str(prefix),
            "original_archive_members": members, "original_expanded_bytes": expanded,
            "original_installed_files": files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("acquire", "installed"))
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--converter", type=Path)
    parser.add_argument("--wheels", type=Path)
    args = parser.parse_args()
    rows = records(args.lock, args.metadata)
    if args.mode == "acquire":
        require(args.converter is not None, "Converter identity constants required")
        report = acquire(args, rows)
        receipt = args.output / "acquisition.json"
    else:
        require(args.wheels is not None, "Original input wheels required")
        report = installed(args, rows)
        receipt = args.output
    with receipt.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({key: value for key, value in report.items()
                      if key not in {"files", "original_installed_files"}}), flush=True)


if __name__ == "__main__":
    main()
