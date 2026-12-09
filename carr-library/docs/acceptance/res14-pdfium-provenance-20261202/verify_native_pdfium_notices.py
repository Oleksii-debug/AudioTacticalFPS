"""Compare a pinned native PDFium archive with the previously audited Windows wheel.

This is provenance evidence only, not a license expression or distribution clearance.
Never extract or execute any member of the archive.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import argparse
import json
import tarfile
from zipfile import ZipFile
import stat

ARCHIVE_SHA256 = "55329d5cb5de8a379a2fc563106492d7f385a1f795d18970922c71f708f9fbb4"
WHEEL_SHA256 = "47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb"
# CI artifact 15575155224, exact JSON bytes from the two independent profiles.
EVIDENCE_SHA256 = frozenset({
    "8ef0758f78f4085860c4766339e2666a9b998c21a2c6e8d5bd8b680a9c1f363d",
    "a91eaa8eac8834ec45db9374eb62fbd0326e24d647509b60014708ddabe593bc",
})
MAX_EVIDENCE = 4 * 1024 * 1024
MAX_ARCHIVE = 8 * 1024 * 1024
MAX_MEMBER = 128 * 1024
MAX_MEMBERS = 1024
MAX_DLL = 64 * 1024 * 1024


def digest(raw):
    return sha256(raw).hexdigest()


def compare_native(raw, expected_sha, expected):
    if len(raw) > MAX_ARCHIVE or digest(raw) != expected_sha:
        raise ValueError("native archive identity differs")
    sources = {("LICENSE" if name == "pdfium-binaries.txt" else "licenses/" + name): name
               for name in expected}
    found = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        for index, member in enumerate(archive):
            if index >= MAX_MEMBERS:
                raise ValueError("too many native archive members")
            path = member.name.removeprefix("./")
            if path not in sources:
                continue
            name = sources[path]
            if name in found or not member.isfile() or not 0 < member.size <= MAX_MEMBER:
                raise ValueError("invalid or duplicate native notice: " + path)
            with archive.extractfile(member) as stream:
                value = stream.read(MAX_MEMBER + 1)
            if len(value) != member.size:
                raise ValueError("incomplete native notice: " + path)
            variants = [("exact", value)]
            if b"\r" not in value:
                variants.append(("LF-to-CRLF", value.replace(b"\n", b"\r\n")))
            if name == "freetype.txt":
                try:
                    encoded = value.decode("utf-8").encode("iso-8859-1")
                except UnicodeError:
                    pass
                else:
                    variants.append(("UTF8-to-Latin1", encoded))
                    if b"\r" not in encoded:
                        variants.append(("UTF8-to-Latin1-and-CRLF", encoded.replace(b"\n", b"\r\n")))
            match = next((mode for mode, candidate in variants if digest(candidate) == expected[name]), None)
            found[name] = {"source": path, "source_sha256": digest(value),
                           "wheel_notice_sha256": expected[name], "match": match}
    return {name: found.get(name, {"match": None, "wheel_notice_sha256": expected[name]})
            for name in sorted(expected)}


def compare_native_binary(archive_raw, wheel_raw, archive_sha=ARCHIVE_SHA256, wheel_sha=WHEEL_SHA256):
    if len(archive_raw) > MAX_ARCHIVE or digest(archive_raw) != archive_sha:
        raise ValueError("native archive identity differs")
    if len(wheel_raw) > MAX_ARCHIVE or digest(wheel_raw) != wheel_sha:
        raise ValueError("wheel identity differs")
    native = None
    with tarfile.open(fileobj=BytesIO(archive_raw), mode="r:gz") as archive:
        for index, member in enumerate(archive):
            if index >= MAX_MEMBERS:
                raise ValueError("too many native archive members")
            path = member.name.removeprefix("./")
            if path not in ("bin/pdfium.dll", "lib/pdfium.dll"):
                continue
            if native is not None or not member.isfile() or not 0 < member.size <= MAX_DLL:
                raise ValueError("invalid or duplicate native PDFium DLL")
            with archive.extractfile(member) as stream:
                raw = stream.read(MAX_DLL + 1)
            if len(raw) != member.size:
                raise ValueError("incomplete native PDFium DLL")
            native = {"path": path, "bytes": len(raw), "sha256": digest(raw)}
    with ZipFile(BytesIO(wheel_raw)) as wheel:
        entries = wheel.infolist()
        if len(entries) > MAX_MEMBERS:
            raise ValueError("too many wheel members")
        dll_path = "pypdfium2_raw/pdfium.dll"
        members = [member for member in entries
                   if _windows_member_key(member.filename) == dll_path]
        if (len(members) != 1 or members[0].filename != dll_path
                or members[0].orig_filename != dll_path):
            raise ValueError("missing or duplicate wheel PDFium DLL")
        member = members[0]
        kind = stat.S_IFMT(member.external_attr >> 16)
        if (member.is_dir() or member.external_attr & 0x10
                or kind not in (0, stat.S_IFREG) or not 0 < member.file_size <= MAX_DLL):
            raise ValueError("invalid wheel PDFium DLL")
        with wheel.open(member) as stream:
            raw = stream.read(MAX_DLL + 1)
        if len(raw) != member.file_size:
            raise ValueError("incomplete wheel PDFium DLL")
        packaged = {"path": member.filename, "bytes": len(raw), "sha256": digest(raw)}
    if native is None:
        raise ValueError("missing native PDFium DLL")
    return {"native": native, "wheel": packaged,
            "exact": (native["bytes"], native["sha256"]) == (packaged["bytes"], packaged["sha256"])}


def read_wheel_inventory(raw):
    if len(raw) > MAX_EVIDENCE or digest(raw) not in EVIDENCE_SHA256:
        raise ValueError("wheel evidence bytes differ from reviewed artifact")
    evidence = json.loads(raw)
    rows = [row for row in evidence["components"] if row["name"] == "pypdfium2"]
    if len(rows) != 1 or rows[0]["version"] != "5.13.0" or rows[0]["sha256"] != WHEEL_SHA256:
        raise ValueError("wheel evidence identity differs")
    records = rows[0]["license_members"]
    if len(records) != 19 or len({row["path"] for row in records}) != 19:
        raise ValueError("unexpected complete wheel notice inventory")
    return {row["path"]: (row["bytes"], row["sha256"]) for row in records}


def _windows_member_key(path):
    return "/".join(part.rstrip(" .").casefold() for part in path.replace("\\", "/").split("/")
                    if part not in ("", "."))


def compare_wheel_notices(wheel_raw, expected, wheel_sha=WHEEL_SHA256):
    """Replay every admitted notice against actual selected wheel bytes."""
    if len(wheel_raw) > MAX_ARCHIVE or digest(wheel_raw) != wheel_sha:
        raise ValueError("wheel identity differs")
    if not expected or len(expected) > MAX_MEMBERS:
        raise ValueError("invalid wheel notice inventory")
    keys = {_windows_member_key(path): path for path in expected}
    if len(keys) != len(expected):
        raise ValueError("ambiguous expected wheel notice inventory")
    notice_roots = {key.split("/licenses/", 1)[0] + "/licenses/"
                    for key in keys if ".dist-info/licenses/" in key}
    found = {}
    with ZipFile(BytesIO(wheel_raw)) as wheel:
        entries = wheel.infolist()
        if len(entries) > MAX_MEMBERS:
            raise ValueError("too many wheel members")
        for member in entries:
            key = _windows_member_key(member.filename)
            path = keys.get(key)
            if path is None:
                if any(key.startswith(root) for root in notice_roots) and not member.is_dir():
                    raise ValueError("unexpected wheel notice: " + member.filename)
                continue
            kind = stat.S_IFMT(member.external_attr >> 16)
            if (path in found or member.filename != path or member.orig_filename != path
                    or member.is_dir() or member.external_attr & 0x10
                    or kind not in (0, stat.S_IFREG)
                    or not 0 < member.file_size <= MAX_MEMBER):
                raise ValueError("invalid or duplicate wheel notice: " + path)
            size, expected_sha = expected[path]
            with wheel.open(member) as stream:
                raw = stream.read(MAX_MEMBER + 1)
            if len(raw) != member.file_size:
                raise ValueError("incomplete wheel notice: " + path)
            found[path] = {"bytes": len(raw), "sha256": digest(raw),
                           "exact": (len(raw), digest(raw)) == (size, expected_sha)}
    if set(found) != set(expected):
        raise ValueError("missing wheel notice")
    return dict(sorted(found.items()))


def read_expected(raw):
    inventory = read_wheel_inventory(raw)
    prefix = "pypdfium2-5.13.0.dist-info/licenses/data/windows_x64/BUILD_LICENSES/"
    expected = {path.removeprefix(prefix): value[1] for path, value in inventory.items()
                if path.startswith(prefix)}
    if len(expected) != 16 or any("/" in name for name in expected):
        raise ValueError("unexpected wheel native notice inventory")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("wheel_evidence", type=Path)
    parser.add_argument("--wheel", type=Path)
    args = parser.parse_args()
    with args.wheel_evidence.open("rb") as stream:
        evidence_raw = stream.read(MAX_EVIDENCE + 1)
    expected = read_expected(evidence_raw)
    with args.archive.open("rb") as stream:
        raw = stream.read(MAX_ARCHIVE + 1)
    results = compare_native(raw, ARCHIVE_SHA256, expected)
    report = {"archive_sha256": ARCHIVE_SHA256, "wheel_sha256": WHEEL_SHA256,
              "redistribution_clearance": "NOT_ESTABLISHED", "results": results}
    if args.wheel is not None:
        with args.wheel.open("rb") as stream:
            wheel_raw = stream.read(MAX_ARCHIVE + 1)
        report["native_binary"] = compare_native_binary(raw, wheel_raw)
        report["wheel_notices"] = compare_wheel_notices(wheel_raw, read_wheel_inventory(evidence_raw))
    print(json.dumps(report, indent=2))
    return 0 if (all(row["match"] for row in results.values())
                 and report.get("native_binary", {"exact": True})["exact"]
                 and all(row["exact"] for row in report.get("wheel_notices", {}).values())) else 1


if __name__ == "__main__":
    raise SystemExit(main())
