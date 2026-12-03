"""Read-only verification of the losslessly retained original text evidence.

python -I -B verify_originals.py [--zip path/to/original-artifact.zip]
No application imports, HTML rendering, extraction, network or model execution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path, PurePosixPath

ARTIFACT_BYTES = 1494498
ARTIFACT_SHA256 = "ca8debf1100a32821381b64a5ddf71731f58f1a22175b773d5925debc4d5533d"


def require(value: object, message: str) -> None:
    if not value:
        raise ValueError(message)


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    index_bytes = (root / "original-texts-index.json").read_bytes()
    require(len(index_bytes) < 256 * 1024, "Index is too large")
    index = json.loads(index_bytes)
    require(index["schema"] == "resonance.lossless-original-text-evidence/1", "Unexpected schema")
    require(index["artifact"]["bytes"] == ARTIFACT_BYTES and index["artifact"]["sha256"] == ARTIFACT_SHA256, "Wrong original artifact identity")
    require(index["original_members"] == 413 and index["original_expanded_bytes"] == 5309903, "Wrong original counts")
    require(len(index["members"]) == 413 and 1 <= len(index["containers"]) <= 32, "Wrong index population")
    contents = {}
    aliases = set()
    container_names = set()
    unique_count = 0
    retained_bytes = 0
    for container in index["containers"]:
        name = container["path"]
        require(re.fullmatch(r"originals/texts-[0-9]{2}\.jsonl", name), "Unexpected container path")
        require(name not in container_names, "Duplicate container")
        container_names.add(name)
        data = (root / name).read_bytes()
        require(len(data) <= 2 * 1024 * 1024 and len(data) == container["bytes"] and digest(data) == container["sha256"], "Container bytes differ")
        retained_bytes += len(data)
        require(retained_bytes <= 16 * 1024 * 1024, "Container total is too large")
        for line in data.decode("utf-8", errors="strict").splitlines():
            record = json.loads(line)
            require(set(record) == {"sha256", "bytes", "paths", "text"}, "Unexpected content record")
            require(isinstance(record["text"], str), "Content is not text")
            raw = record["text"].encode("utf-8")
            require(len(raw) <= 8 * 1024 * 1024 and len(raw) == record["bytes"] and digest(raw) == record["sha256"], "Content bytes differ")
            require(isinstance(record["paths"], list) and 1 <= len(record["paths"]) <= 413, "Unexpected path count")
            unique_count += 1
            for path in record["paths"]:
                require(isinstance(path, str) and path and "\\" not in path and "\0" not in path, "Invalid original path")
                relative = PurePosixPath(path)
                require(not relative.is_absolute() and relative.as_posix() == path and all(p not in {".", ".."} for p in relative.parts), "Noncanonical original path")
                require(path.casefold() not in aliases, "Duplicate or aliased original path")
                aliases.add(path.casefold())
                require(index["members"].get(path) == {"bytes": len(raw), "sha256": digest(raw)}, "Original index row differs")
                contents[path] = raw
    require(set(contents) == set(index["members"]) and len(contents) == 413, "Incomplete original inventory")
    require(sum(map(len, contents.values())) == 5309903 and unique_count == index["unique_utf8_contents"], "Original lengths or unique-content count differ")
    if args.zip is not None:
        raw_zip = args.zip.read_bytes()
        require(len(raw_zip) == ARTIFACT_BYTES and digest(raw_zip) == ARTIFACT_SHA256, "Original ZIP identity differs")
        with zipfile.ZipFile(args.zip) as archive:
            infos = archive.infolist()
            require(len(infos) == 413 and {i.filename for i in infos} == set(contents), "ZIP member inventory differs")
            for info in infos:
                require(not info.is_dir() and info.file_size == len(contents[info.filename]), "ZIP member shape differs")
                require(archive.read(info) == contents[info.filename], "ZIP original differs from reconstructed bytes")
    print(json.dumps({"status": "PASS", "members": len(contents), "expanded_bytes": 5309903,
                      "unique_contents": unique_count, "containers": len(container_names),
                      "index_sha256": digest(index_bytes), "matches_original_zip": args.zip is not None,
                      "product_or_model_executed": False}, sort_keys=True))


if __name__ == "__main__":
    main()
