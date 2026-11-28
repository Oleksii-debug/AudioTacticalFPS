"""Prepare the exact original DejaVu Sans OCR fixture on a clean test runner.

This downloads a test-only upstream font; it does not install a system font or
add a runtime application dependency. The upstream official download page pins
the complete archive size and SHA256:
https://dejavu-fonts.github.io/Download.html
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
from pathlib import Path, PurePosixPath
import urllib.request
import zipfile

URL = ("https://github.com/dejavu-fonts/dejavu-fonts/releases/download/"
       "version_2_37/dejavu-sans-ttf-2.37.zip")
ARCHIVE_BYTES = 417746
ARCHIVE_SHA256 = "5c6e497a2f36552cb5ffb112c413a6af39c0f3c47653662b90b4fa6499822fd7"
FONT_LIMIT = 2 * 1024 * 1024


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    options = parser.parse_args(argv)
    target = options.destination.absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError("Choose a new test-font destination.")
    if target.name != "DejaVuSans.ttf" or not target.parent.is_dir():
        raise ValueError("Choose DejaVuSans.ttf in an existing test directory.")
    with urllib.request.urlopen(URL, timeout=60) as response:
        archive_bytes = response.read(ARCHIVE_BYTES + 1)
    if (len(archive_bytes) != ARCHIVE_BYTES
            or sha256(archive_bytes).hexdigest() != ARCHIVE_SHA256):
        raise ValueError("The official DejaVu fixture archive failed its exact size/hash pin.")
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        entries = archive.infolist()
        if not 1 <= len(entries) <= 64:
            raise ValueError("Unexpected pinned test-font archive inventory.")
        fonts = [entry for entry in entries
                 if PurePosixPath(entry.filename).name == "DejaVuSans.ttf"]
        if (len(fonts) != 1 or fonts[0].is_dir() or fonts[0].flag_bits & 1
                or not 0 < fonts[0].file_size <= FONT_LIMIT):
            raise ValueError("The pinned archive must contain one bounded DejaVuSans.ttf.")
        with archive.open(fonts[0]) as stream:
            raw = stream.read(FONT_LIMIT + 1)
        if len(raw) != fonts[0].file_size or not raw.startswith(b"\x00\x01\x00\x00"):
            raise ValueError("The pinned TrueType member is invalid.")
    with target.open("xb") as output:
        output.write(raw)
    print(json.dumps(dict(schema="carr-ocr-test-font/1", status="PASS",
        archive_url=URL, archive_bytes=ARCHIVE_BYTES, archive_sha256=ARCHIVE_SHA256,
        path=str(target), bytes=len(raw), sha256=sha256(raw).hexdigest()),
        ensure_ascii=True, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
