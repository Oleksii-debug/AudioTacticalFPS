"""Create and install bounded private MADLAD archive parts without manual joining.

The Windows product helper invokes this installer with its existing Python.
The archive is read across held parts; no second multi-gigabyte joined ZIP is
written. A new complete verified companion is published without replacement.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from contextlib import ExitStack
import hashlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import stat
import sys
import tempfile
from zipfile import ZIP_STORED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
if (HERE.parent / "src/carr_library").is_dir():
    sys.path.insert(0, str(HERE.parent / "src"))
from carr_library.audio.jobs import file_identity, verified_reader
from carr_library.audio.model_manifest import (
    _digest_snapshot, _read_json_snapshot, _relative, local_path,
)
from carr_library.file_publication import publish_directory_no_replace

PART_LIMIT = 1_000_000_000
MAX_ARCHIVE = 10 * 1024**3
MAX_MANIFEST = 16 * 1024**2
PART_MANIFEST = "madlad-parts.json"
ARCHIVE_NAME = "Resonance-MADLAD.zip"


def controller():
    for path in (HERE / "madlad_companion.py", HERE.parent / "scripts/madlad_companion.py"):
        if path.exists():
            local_path(path)
            return runpy.run_path(str(path)), path
    raise FileNotFoundError("The reviewed companion controller is missing from this product helper.")


def _write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


class SplitWriter(io.RawIOBase):
    def __init__(self, root, limit=PART_LIMIT):
        super().__init__()
        if type(limit) is not int or not 1 <= limit <= PART_LIMIT:
            raise ValueError("The archive part limit is invalid.")
        self.root, self.limit, self.position = Path(root), limit, 0
        self.parts, self.stream = [], None
        self.whole = hashlib.sha256()

    def writable(self):
        return True

    def seekable(self):
        return False

    def tell(self):
        return self.position

    def write(self, data):
        if self.closed:
            raise ValueError("The archive writer is closed.")
        data = memoryview(data)
        if self.position + len(data) > MAX_ARCHIVE:
            raise ValueError("The companion archive exceeds its byte allowance.")
        count = len(data)
        while data:
            if self.stream is None or self.current["bytes"] == self.limit:
                self._finish_part()
                if len(self.parts) >= 16:
                    raise ValueError("The companion archive exceeds its part count.")
                name = ARCHIVE_NAME + "." + str(len(self.parts) + 1).zfill(3)
                self.stream = (self.root / name).open("xb")
                self.current = {"index": len(self.parts) + 1, "name": name, "bytes": 0}
                self.digest = hashlib.sha256()
            block = data[:self.limit - self.current["bytes"]]
            self.stream.write(block)
            self.digest.update(block)
            self.whole.update(block)
            self.current["bytes"] += len(block)
            self.position += len(block)
            data = data[len(block):]
        return count

    def _finish_part(self):
        if self.stream is not None:
            self.stream.flush()
            os.fsync(self.stream.fileno())
            self.stream.close()
            self.current["sha256"] = self.digest.hexdigest()
            self.parts.append(self.current)
            self.stream = None

    def close(self):
        if not self.closed:
            self._finish_part()
        super().close()


class JoinedReader(io.RawIOBase):
    """Seek over already held, hash-verified parts for Python's ZIP reader."""
    def __init__(self, streams, sizes):
        self.streams = tuple(streams)
        self.offsets = [0]
        for size in sizes:
            self.offsets.append(self.offsets[-1] + size)
        self.position = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        value = offset if whence == io.SEEK_SET else (
            self.position + offset if whence == io.SEEK_CUR else (
                self.offsets[-1] + offset if whence == io.SEEK_END else -1))
        if type(value) is not int or not 0 <= value <= self.offsets[-1]:
            raise ValueError("Archive seek exceeds the held part inventory.")
        self.position = value
        return value

    def read(self, size=-1):
        remaining = self.offsets[-1] - self.position
        size = remaining if size < 0 else min(size, remaining)
        if size > 32 * 1024**2:
            raise ValueError("Archive read exceeds its memory allowance.")
        chunks = []
        while size:
            index = bisect_right(self.offsets, self.position) - 1
            stream = self.streams[index]
            stream.seek(self.position - self.offsets[index])
            expected = min(size, self.offsets[index + 1] - self.position)
            block = stream.read(expected)
            if len(block) != expected:
                raise ValueError("A held archive part was truncated.")
            chunks.append(block)
            self.position += expected
            size -= expected
        return b"".join(chunks)


def pack(companion, output, *, part_limit=PART_LIMIT):
    api, _source = controller()
    companion, output = local_path(companion), local_path(output, must_exist=False)
    if output.exists() or not output.parent.is_dir() or output.is_relative_to(companion):
        raise ValueError("Use a new external delivery directory.")
    receipt = api["verify"](companion)
    manifest, checksum = _read_json_snapshot(companion / api["MANIFEST"], max_bytes=MAX_MANIFEST)
    if checksum != receipt["manifest_sha256"]:
        raise ValueError("The admitted companion manifest changed.")
    files = {**manifest["files"], api["MANIFEST"]: checksum}
    with tempfile.TemporaryDirectory(prefix="res09-parts-", dir=output.parent) as temporary:
        stage = Path(temporary) / "parts"
        stage.mkdir()
        writer = SplitWriter(stage, part_limit)
        with writer:
            with ZipFile(writer, "w", compression=ZIP_STORED, allowZip64=True) as archive:
                for name, expected in sorted(files.items()):
                    source = companion / _relative(name)
                    before = source.stat()
                    item = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    item.compress_type, item.create_system = ZIP_STORED, 3
                    item.external_attr = (stat.S_IFREG | 0o600) << 16
                    item.file_size = before.st_size
                    actual, count = hashlib.sha256(), 0
                    with verified_reader(source, expected_identity=file_identity(before)) as incoming:
                        with archive.open(item, "w", force_zip64=True) as outgoing:
                            for block in iter(lambda: incoming.read(1024**2), b""):
                                outgoing.write(block)
                                actual.update(block)
                                count += len(block)
                    if count != before.st_size or actual.hexdigest() != expected or source.stat().st_nlink != 1:
                        raise ValueError("A companion input changed while packaging.")
        if api["verify"](companion, expected_sha256=checksum) != receipt:
            raise ValueError("The complete companion changed while packaging.")
        record = {
            "schema": "resonance-madlad-parts/1", "source_commit": api["PRODUCT_SHA"],
            "archive_name": ARCHIVE_NAME, "archive_bytes": writer.position,
            "archive_sha256": writer.whole.hexdigest(), "part_count": len(writer.parts),
            "parts": writer.parts, "companion_manifest_sha256": checksum,
        }
        _write_json(stage / PART_MANIFEST, record)
        publish_directory_no_replace(stage, output)
    return record


def _part_record(path, api):
    raw, checksum = _read_json_snapshot(path, max_bytes=65536)
    fields = {"schema", "source_commit", "archive_name", "archive_bytes", "archive_sha256",
              "part_count", "parts", "companion_manifest_sha256"}
    if (type(raw) is not dict or set(raw) != fields or raw["schema"] != "resonance-madlad-parts/1"
            or raw["source_commit"] != api["PRODUCT_SHA"] or raw["archive_name"] != ARCHIVE_NAME
            or type(raw["part_count"]) is not int or not 1 <= raw["part_count"] <= 16
            or type(raw["parts"]) is not list or len(raw["parts"]) != raw["part_count"]
            or type(raw["archive_bytes"]) is not int or not 0 < raw["archive_bytes"] <= MAX_ARCHIVE):
        raise ValueError("The private delivery part record is invalid.")
    for field in ("archive_sha256", "companion_manifest_sha256"):
        if type(raw[field]) is not str or re.fullmatch(r"[0-9a-f]{64}", raw[field]) is None:
            raise ValueError("The delivery requires exact archive and companion hashes.")
    total = 0
    for index, row in enumerate(raw["parts"], 1):
        if (type(row) is not dict or set(row) != {"index", "name", "bytes", "sha256"}
                or type(row["index"]) is not int or row["index"] != index
                or row["name"] != ARCHIVE_NAME + "." + str(index).zfill(3)
                or type(row["bytes"]) is not int or not 0 < row["bytes"] <= PART_LIMIT
                or type(row["sha256"]) is not str
                or re.fullmatch(r"[0-9a-f]{64}", row["sha256"]) is None):
            raise ValueError("Archive part count, order, name or hash differs.")
        total += row["bytes"]
    if total != raw["archive_bytes"]:
        raise ValueError("Archive part sizes do not cover the complete ZIP.")
    return raw, checksum


def install(parts_manifest, output, *, cancelled=lambda: False):
    def active():
        if cancelled():
            raise InterruptedError("Local translation installation cancelled.")
    active()
    api, source = controller()
    parts_manifest, output = local_path(parts_manifest), local_path(output, must_exist=False)
    if (output.exists() or not output.parent.is_dir()
            or output.is_relative_to(parts_manifest.parent) or parts_manifest.is_relative_to(output)):
        raise ValueError("Use a new installation folder separate from the delivery parts.")
    record, receipt_hash = _part_record(parts_manifest, api)
    with ExitStack() as held:
        streams, whole = [], hashlib.sha256()
        for row in record["parts"]:
            active()
            part = local_path(parts_manifest.parent / row["name"])
            before = part.stat()
            if before.st_nlink != 1 or before.st_size != row["bytes"]:
                raise ValueError("Archive parts must be independent exact-size files.")
            stream = held.enter_context(verified_reader(part, expected_identity=file_identity(before)))
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024**2), b""):
                active()
                digest.update(block)
                whole.update(block)
            if digest.hexdigest() != row["sha256"]:
                raise ValueError("An archive part differs from its admitted SHA256.")
            stream.seek(0)
            streams.append(stream)
        if whole.hexdigest() != record["archive_sha256"]:
            raise ValueError("The joined archive differs from its admitted SHA256.")
        reader = JoinedReader(streams, [row["bytes"] for row in record["parts"]])
        with ZipFile(reader) as archive:
            entries = archive.infolist()
            if not 1 <= len(entries) <= 40961 or sum(row.file_size for row in entries) > api["MAX_TOTAL"]:
                raise ValueError("The ZIP file inventory exceeds its allowance.")
            names = set()
            for row in entries:
                name = row.filename
                relative = _relative(name)
                if (row.orig_filename != name or name.casefold() in names or row.is_dir()
                        or row.compress_type != ZIP_STORED or row.flag_bits & 1
                        or stat.S_IFMT(row.external_attr >> 16) not in (0, stat.S_IFREG)):
                    raise ValueError("ZIP entries must be ordinary unaliased stored files.")
                names.add(name.casefold())
            for name in names:
                pieces = name.split("/")
                if any("/".join(pieces[:n]) in names for n in range(1, len(pieces))):
                    raise ValueError("The ZIP contains a file/directory alias.")
            if api["MANIFEST"] not in {row.filename for row in entries}:
                raise ValueError("The ZIP has no complete companion manifest.")
            if archive.getinfo(api["MANIFEST"]).file_size > MAX_MANIFEST:
                raise ValueError("The archived companion manifest is too large.")
            with tempfile.TemporaryDirectory(prefix="res09-install-", dir=output.parent) as temporary:
                stage = Path(temporary) / "companion"
                stage.mkdir()
                for row in entries:
                    active()
                    target = stage / _relative(row.filename)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    count = 0
                    with archive.open(row) as incoming, target.open("xb") as outgoing:
                        for block in iter(lambda: incoming.read(1024**2), b""):
                            active()
                            count += len(block)
                            if count > row.file_size:
                                raise ValueError("A ZIP entry expanded beyond its declared size.")
                            outgoing.write(block)
                    if count != row.file_size:
                        raise ValueError("A ZIP entry was truncated.")
                # The installed product's own reviewed controller is the code
                # authority. A replacement script inside an archive is refused.
                if (stage / "madlad_companion.py").read_bytes() != api["_ordinary_bytes"](source, 512 * 1024):
                    raise ValueError("The archive controller differs from this product helper.")
                result = api["verify"](stage, expected_sha256=record["companion_manifest_sha256"], cancelled=cancelled)
                if _digest_snapshot(parts_manifest, require_unlinked=True)[0] != receipt_hash:
                    raise ValueError("The delivery part record changed during installation.")
                # Closing the retained input scopes verifies their identities
                # before the new directory becomes visible.
                held.close()
                active()
                publish_directory_no_replace(stage, output)
    return {"status": "INSTALLED_FILES_VERIFIED", "output": str(output), **result,
            "windows_execution": "NOT_RUN", "professional_linguistic_acceptance": "FAIL"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pack", "install"))
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--interactive", action="store_true")
    args = parser.parse_args(argv)
    if args.interactive:
        if args.action != "install":
            raise ValueError("Interactive mode is for installing an admitted private package.")
        if args.input is None:
            args.input = Path(input("Шлях до madlad-parts.json: ").strip().strip('"'))
        if args.output is None:
            args.output = Path(input("Нова окрема папка перекладача: ").strip().strip('"'))
    if args.input is None or args.output is None:
        parser.error("--input and --output are required")
    result = pack(args.input, args.output) if args.action == "pack" else install(args.input, args.output)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if args.action == "install":
        print("Установлено перевірені файли. Запуск: " + str(args.output / "StartTranslation.cmd"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
