"""Measure the exact already pinned 27 M2M wheels; no install or model use."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import importlib.util
import json
import os
import stat
import tempfile
import time
import zipfile

INPUT_HELPER_GIT = "ad4390eed376bf2c810b1861414c50900f4aa0ba"
LOCK_SHA = "962b8a2135d2a31c0d9047efede46365a5f009e213eda993d7c0903df86f69fc"
LOCK_BYTES = 266054507


def require(value, message):
    if not value:
        raise ValueError(message)


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    here = Path(__file__).resolve(strict=True).parent
    path = here / "prepare_m2m100.py"
    raw = path.read_bytes()
    require(git_blob(raw) == INPUT_HELPER_GIT, "Original input auditor source changed")
    specification = importlib.util.spec_from_file_location("_pinned_m2m_input_data", path)
    original = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(original)
    lock = here / "conversion-input-wheels.lock"
    metadata = here / "conversion-input-metadata.json"
    require(hashlib.sha256(lock.read_bytes()).hexdigest() == LOCK_SHA, "Original lock changed")
    rows = original.records(lock, metadata)
    require(len(rows) == 27 and sum(row["bytes"] for row in rows) == LOCK_BYTES,
            "Wrong complete27 input graph")
    args.output.mkdir(parents=True, exist_ok=False)
    result = {"schema": 1, "status": "RUNNING",
              "input_auditor_git_blob": INPUT_HELPER_GIT, "lock_sha256": LOCK_SHA,
              "lock_bytes": LOCK_BYTES, "distributions": 27, "wheels": [],
              "original_constants": {"archive_members": original.WHEEL_MEMBERS,
                                     "expanded_bytes": original.WHEEL_EXPANDED},
              "installation": "NOT_RUN", "conversion": "NOT_RUN", "inference": "NOT_RUN"}
    try:
        deadline = time.monotonic() + 600
        with tempfile.TemporaryDirectory(prefix="resonance-m2m-wheel-inventory-") as temporary:
            directory = Path(temporary)
            for row in sorted(rows, key=lambda item: item["name"]):
                selected = dict(row, authority="sha256", digest=row["sha256"])
                downloaded = original.fetch(selected, directory / row["filename"], deadline)
                wheel = Path(downloaded["local"])
                require(wheel.stat().st_size == row["bytes"]
                        and original.digest(wheel) == row["sha256"], "Downloaded input changed")
                with zipfile.ZipFile(wheel) as archive:
                    entries = archive.infolist()
                    require(len(entries) <= 40000 and sum(info.file_size for info in entries) <= 2 * 1024**3,
                            "Wheel exceeded the fixed inventory budget")
                    require(len(entries) == len({info.filename for info in entries}),
                            "Duplicate wheel member")
                    files = directories = expanded = 0
                    for info in entries:
                        require(time.monotonic() < deadline, "Wheel inventory deadline")
                        relative = PurePosixPath(info.filename)
                        require(not relative.is_absolute()
                                and all(part not in ("", ".", "..") for part in relative.parts)
                                and "\\" not in info.filename and not info.flag_bits & 1
                                and stat.S_IFMT(info.external_attr >> 16) in
                                    (0, stat.S_IFREG, stat.S_IFDIR), "Unsafe wheel member")
                        expanded += info.file_size
                        if info.is_dir():
                            require(info.file_size == 0, "Nonempty directory entry")
                            directories += 1
                        else:
                            files += 1
                            count = 0
                            with archive.open(info) as member:
                                while block := member.read(1024 * 1024):
                                    require(time.monotonic() < deadline, "Wheel content deadline")
                                    count += len(block)
                                    require(count <= info.file_size, "Wheel member exceeded size")
                            require(count == info.file_size, "Truncated wheel member")
                require(original.digest(wheel) == row["sha256"], "Input changed during ZIP inspection")
                result["wheels"].append({"name": row["name"], "version": row["version"],
                    "filename": row["filename"], "bytes": row["bytes"], "sha256": row["sha256"],
                    "archive_members": len(entries), "regular_file_members": files,
                    "directory_members": directories, "expanded_bytes": expanded,
                    "every_member_crc_checked": True})
                wheel.unlink()
        result["totals"] = {key: sum(row[key] for row in result["wheels"])
                            for key in ("archive_members", "regular_file_members",
                                        "directory_members", "expanded_bytes", "bytes")}
        require(result["totals"]["bytes"] == LOCK_BYTES, "Incomplete downloaded graph")
        result["status"] = "EXACT_PINNED_WHEEL_INVENTORY_MEASURED"
    except BaseException as error:
        result.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        raise
    finally:
        encoded = (json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        with (args.output / "wheel-inventory.json").open("xb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        print("EXACT_WHEEL_INVENTORY_BEGIN", flush=True)
        print(encoded.decode("utf-8"), end="", flush=True)
        print("EXACT_WHEEL_INVENTORY_END", flush=True)


if __name__ == "__main__":
    main()
