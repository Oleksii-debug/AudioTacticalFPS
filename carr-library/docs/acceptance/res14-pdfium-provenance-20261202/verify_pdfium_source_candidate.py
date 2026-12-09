"""Compare retained notices with a candidate PDFium source tree, not build provenance."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re

SOURCE = "e9fc01804a0c5224ea780ad782abb8cfede628ef"
WHEEL = "47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb"
PREFIX = "pypdfium2-5.13.0.dist-info/licenses/data/windows_x64/BUILD_LICENSES/"
# Source Git blob, upstream collector operation, retained notice Git blob.
ROWS = {
    "pdfium.txt": ("LICENSE", "161ca160d6fa51df6e3e594aeb2b1097b55e3866", "pdfium", "4fc4ca949cd514dcd91894eb2edf7ee21bc0ce2f"),
    "agg23.txt": ("third_party/agg23/agg_array.h", "ed22c40e9f39781c61bd21f01063b828b3cec8f5", "agg", "3040a2b5347e2a37545ed281bed18d5a289dec42"),
    "freetype.txt": ("third_party/freetype/FTL.TXT", "bbaba33f47d92ee4ed527582d96aeebf54cdcbb0", "copy", "bbaba33f47d92ee4ed527582d96aeebf54cdcbb0"),
    "lcms.txt": ("third_party/lcms/include/lcms2.h", "ca3a87a4aa07ffac88b40a639deff8428f04e9a9", "lcms", "a657cd949386d63fa79b04803b0f0c2ca566393f"),
    "libopenjpeg.txt": ("third_party/libopenjpeg/openjpeg.c", "b8a4bfb0d9149a2f6eda358c47e63d9cfb4425b9", "openjpeg", "89df544ff5597e1a5e560f33ca0653d54884b2dc"),
    "libtiff.txt": ("third_party/libtiff/t4.h", "f933d4a336c9abb829264ee5293b83dc589c3f3f", "tiff", "dc255dec69163021fec18c9d44a9946aa257d8b4"),
}
RETAINED_SHA256 = "b5b9d3c8dcb8b187b30d9e909d5630d64cf57e800cbd5f14b3cca73b52f15828"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def blob(data):
    # Git object identity only; not a substitute for signed release integrity.
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def read_bounded(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(0 < len(data) <= limit, "invalid evidence size")
    return data


def strict_json(raw):
    def pairs(items):
        output = {}
        for key, value in items:
            require(key not in output, "duplicate JSON key")
            output[key] = value
        return output
    def constant(value):
        raise ValueError("non-finite JSON constant")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def retained(raw):
    require(hashlib.sha256(raw).hexdigest() == RETAINED_SHA256, "retained evidence identity mismatch")
    data = strict_json(raw)
    require(data["wheel_sha256"] == WHEEL, "wheel identity mismatch")
    notices = {}
    for row in data["notices"]:
        path = row["path"]
        require(path not in notices, "duplicate notice path")
        body = base64.b64decode(row["base64"], validate=True)
        require(type(row["bytes"]) is int and len(body) == row["bytes"], "notice size mismatch")
        require(hashlib.sha256(body).hexdigest() == row["sha256"], "notice hash mismatch")
        notices[path] = body
    return {name: notices[PREFIX + name] for name in ROWS}


def project(data, method):
    if method == "copy":
        return data
    lines = data.splitlines(keepends=True)
    if method == "pdfium":
        return re.sub(rb"(?m)^//[ \t]?", b"", data)
    if method == "agg":
        output = []
        for line in lines:
            if line.startswith(b"#ifndef"):
                break
            if line != b"\n":
                output.append(line)
        return b"".join(output)
    if method == "lcms":
        output = []
        for line in lines:
            if line == b"\n":
                break
            output.append(line)
        return b"".join(output)
    if method == "openjpeg":
        output = []
        for line in lines:
            output.append(line)
            if b"*/" in line:
                break
        return b"".join(output)
    if method == "tiff":
        return b"".join(re.sub(rb"^.{0,3}", b"", line) for line in lines[1:22])
    raise ValueError("unknown projection")


def audit(raw, source_root=None):
    notices = retained(raw)
    result = {}
    for name, (path, source_blob, method, notice_blob) in ROWS.items():
        body = notices[name]
        require(blob(body) == notice_blob, "retained notice blob mismatch: " + name)
        status = "NOT_RUN"
        if source_root is not None:
            source = read_bounded(source_root / path, 1024 * 1024)
            require(blob(source) == source_blob, "candidate source blob mismatch: " + path)
            require(project(source, method) == body, "candidate notice bytes mismatch: " + name)
            status = "MATCH"
        result[name] = {"source_blob": source_blob, "notice_blob": notice_blob,
                        "retained_notice": "MATCH", "local_source_projection": status}
    return {"candidate_source": SOURCE, "notices": result,
            "historical_build_source": "NOT_ESTABLISHED", "native_dependency_graph": "NOT_ESTABLISHED",
            "redistribution_clearance": "NOT_ESTABLISHED"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notices", type=Path)
    parser.add_argument("--source-root", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(read_bounded(args.notices, 4 * 1024 * 1024), args.source_root), indent=2))


if __name__ == "__main__":
    main()
