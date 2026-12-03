"""Observe the exact public Pack46 INF as inert data; never execute or install it."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import ssl
import stat
import sys
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener, HTTPSHandler
from zipfile import ZipFile

URL = "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip"
ARCHIVE_BYTES = 1324680
ARCHIVE_SHA256 = "bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90"
MEMBER = "vbMmeCable64_win10.inf"
MEMBER_BYTES = 11361
MEMBER_SHA256 = "cecf9181b6c85842d707330efc594824a749a1d9e01db46eba0e60e72f0a66ee"
PIN_SOURCE = "dbadb901063d00fcb7b908da52288357ce688356"
MAX_ENTRIES, MAX_EXPANDED, MAX_REPORT = 64, 16 * 1024**2, 65536


def require(condition, message):
    if not condition:
        raise ValueError(message)


def close_owned(owner, primary):
    try:
        owner.close()
    except BaseException as error:
        if primary is None:
            raise
        primary.add_note("Owned data-reader close also failed: " + repr(error))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        error = HTTPError(request.full_url, code, "Redirects are not admitted for this fixed public archive.",
                          headers, None)
        close_owned(fp, error)
        raise error


def download():
    deadline = time.monotonic() + 90.0
    opener = build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
    request = Request(URL, headers={"User-Agent": "Resonance-fixed-INF-observer/1",
                                    "Accept-Encoding": "identity"})
    try:
        response = opener.open(request, timeout=10)
    except HTTPError as error:
        close_owned(error, error)
        raise
    primary = None
    try:
        require(response.status == 200 and response.geturl() == URL, "The fixed HTTPS response changed.")
        length = response.headers.get("Content-Length")
        require(length is None or length == str(ARCHIVE_BYTES), "The archive Content-Length changed.")
        require(response.headers.get("Content-Encoding", "identity").lower() == "identity",
                "Content encoding must not transform the pinned bytes.")
        blocks, total = [], 0
        while True:
            require(time.monotonic() < deadline, "The bounded public download exceeded its deadline.")
            chunk = response.read(min(65536, ARCHIVE_BYTES + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            require(total <= ARCHIVE_BYTES, "The archive exceeds its exact byte pin.")
            blocks.append(chunk)
        data = b"".join(blocks)
        require(len(data) == ARCHIVE_BYTES and sha256(data).hexdigest() == ARCHIVE_SHA256,
                "The complete public archive differs from its exact pin.")
        return data
    except BaseException as error:
        primary = error
        raise
    finally:
        close_owned(response, primary)


def observe(data):
    require(len(data) == ARCHIVE_BYTES and sha256(data).hexdigest() == ARCHIVE_SHA256,
            "Only the authenticated complete in-memory archive can be inspected.")
    archive, primary = ZipFile(io.BytesIO(data)), None
    try:
        entries = archive.infolist()
        require(0 < len(entries) <= MAX_ENTRIES, "The archive member count exceeds its bound.")
        require(sum(item.file_size for item in entries) <= MAX_EXPANDED, "The declared expansion exceeds its bound.")
        seen, inventory = set(), []
        for item in entries:
            name = item.filename
            require(item.orig_filename == name and "\\" not in name and "\0" not in name
                    and not name.startswith("/") and all(part not in ("", ".", "..") for part in name.rstrip("/").split("/"))
                    and not PurePosixPath(name).is_absolute(), "An archive name changed or is not ordinary.")
            require(name.casefold() not in seen, "The archive contains ambiguous duplicate member names.")
            seen.add(name.casefold())
            mode = item.external_attr >> 16
            require(not stat.S_ISLNK(mode) and not item.flag_bits & 1, "Encrypted or link members are not admitted.")
            inventory.append(dict(name=name, bytes=item.file_size, compressed_bytes=item.compress_size,
                                  crc32="%08x" % item.CRC, directory=item.is_dir()))
        matches = [item for item in entries if item.filename == MEMBER]
        require(len(matches) == 1 and not matches[0].is_dir() and matches[0].file_size == MEMBER_BYTES,
                "The exact pinned INF member is missing or changed.")
        stream, inner_primary = archive.open(matches[0], "r"), None
        try:
            raw = stream.read(MEMBER_BYTES + 1)
            require(len(raw) == MEMBER_BYTES and stream.read(1) == b"", "The INF member length changed.")
        except BaseException as error:
            inner_primary = error
            raise
        finally:
            close_owned(stream, inner_primary)
        require(sha256(raw).hexdigest() == MEMBER_SHA256, "The exact INF member hash changed.")
        if raw.startswith(b"\xff\xfe"):
            encoding, text = "utf-16-le-bom", raw[2:].decode("utf-16-le", "strict")
        elif raw.startswith(b"\xef\xbb\xbf"):
            encoding, text = "utf-8-bom", raw[3:].decode("utf-8", "strict")
        else:
            encoding, text = "utf-8", raw.decode("utf-8", "strict")
        require("\0" not in text, "The decoded INF contains unexpected NUL characters.")
        return raw, dict(archive=dict(url=URL, bytes=len(data), sha256=ARCHIVE_SHA256,
                                     authentication="WHOLE_ARCHIVE_SHA256"),
                         member=dict(name=MEMBER, bytes=len(raw), sha256=MEMBER_SHA256,
                                     encoding=encoding, crc="VERIFIED_BY_ZIP_EOF", text=text),
                         inventory=inventory, other_member_crc="NOT_PERFORMED")
    except BaseException as error:
        primary = error
        raise
    finally:
        close_owned(archive, primary)


def write_new(path, data):
    stream, primary = path.open("xb"), None
    try:
        require(stream.write(data) == len(data), "An inert evidence write was incomplete.")
        stream.flush()
    except BaseException as error:
        primary = error
        raise
    finally:
        close_owned(stream, primary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    report = dict(schema=1, status="FAIL", kind="fixed-public-vbcable-inf-observation",
                  observed_at_utc=datetime.now(timezone.utc).isoformat(),
                  pin_source=PIN_SOURCE, collector_commit=os.environ.get("GITHUB_SHA"),
                  collector_script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  python=sys.version, signature_verification="NOT_RUN", driver_install="NOT_RUN",
                  endpoint_selection="NOT_RUN", native_execution="NOT_RUN",
                  application_build_install="NOT_RUN")
    code, created = 1, False
    try:
        args.output.mkdir(parents=False, exist_ok=False)
        created = True
        data = download()
        raw, observation = observe(data)
        report.update(observation)
        write_new(args.output / "VBCABLE_Driver_Pack46.zip", data)
        write_new(args.output / MEMBER, raw)
        report["status"], code = "OBSERVED", 0
    except BaseException as error:
        report.update(error=type(error).__name__ + ": " + str(error),
                      error_notes=list(getattr(error, "__notes__", ())))
    encoded = (json.dumps(report, ensure_ascii=True, indent=2) + "\n").encode("ascii")
    require(len(encoded) <= MAX_REPORT, "The bounded INF observation report is too large.")
    if created:
        try:
            write_new(args.output / "observation.json", encoded)
        except BaseException as error:
            report.update(status="FAIL", output_error=type(error).__name__ + ": " + str(error))
            code = 1
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
