"""Audit notices at pinned candidate DEPS revisions, never execute DEPS or upstream code."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import verify_pdfium_source_candidate as v

DEPS_BLOB = "8e17191528579babc0d481b47df235ca7c3e8ae6"
ORIGIN = "https://chromium.googlesource.com/"
# Notice: (repository in candidate DEPS, revision, path, collector projection).
ROWS = {
    "abseil.txt": ("chromium/src/third_party/abseil-cpp.git", "d8e483edd8b44da1845874ee84b42489589bb90f", "LICENSE", "copy"),
    "fast_float.txt": ("external/github.com/fastfloat/fast_float.git", "34164f547b7df3f5d794ff67e9f885c36819ebfc", "LICENSE-MIT", "copy"),
    "icu.txt": ("chromium/deps/icu.git", "d578f2e8b7bd5938e21cfb6bf15c079e0aa5b738", "LICENSE", "copy"),
    "libjpeg_turbo.md": ("chromium/deps/libjpeg_turbo.git", "640f254ad0fa03f6b1f29f89b7dd9366f2f6e533", "LICENSE.md", "copy"),
    "libjpeg_turbo.ijg": ("chromium/deps/libjpeg_turbo.git", "640f254ad0fa03f6b1f29f89b7dd9366f2f6e533", "README.ijg", "copy"),
    "libpng.txt": ("chromium/src/third_party/libpng.git", "6d5341764ef4e38cbc07d35514a8aa73de50de8a", "LICENSE", "copy"),
    "llvm-libc.txt": ("external/github.com/llvm/llvm-project/libc.git", "6622df0b6261ceaccdbfe199040eb9d9e7166fe7", "LICENSE.TXT", "copy"),
    "simdutf.txt": ("chromium/src/third_party/simdutf", "f7356eed293f8208c40b3c1b344a50bd70971983", "LICENSE", "copy"),
    "zlib.txt": ("chromium/src/third_party/zlib.git", "8b3aa8a1cd7585c0c4c67351481227b046a662a0", "zlib.h", "zlib"),
}
LIMIT = 1024 * 1024
# Independently observed source blobs at the same immutable revisions.
SOURCE_BLOBS = {
    "fast_float.txt": "2fb2a37ad7fda521092c8b7b16911176c3f8a81b",
    "icu.txt": "5a2eda629500c36c75377c1d693d8b584fcf40e6",
}


def project(data, method):
    if method == "copy":
        return data
    v.require(method == "zlib", "unknown projection")
    # Match the collector's inclusive sed range; reject absent/incomplete range.
    lines = data.splitlines(keepends=True)
    start = [i for i, line in enumerate(lines) if line.startswith(b"/* zlib.h")]
    v.require(len(start) == 1, "missing or ambiguous zlib header")
    for i in range(start[0] + 1, len(lines)):
        if b"*/" in lines[i]:
            return b"".join(lines[start[0]:i + 1])
    raise ValueError("unterminated zlib header")


def match(source, notice):
    if source == notice:
        return "exact"
    if b"\r" not in source and source.replace(b"\n", b"\r\n") == notice:
        return "LF-to-CRLF"
    return "MISMATCH"


def audit(raw, deps, sources):
    v.require(v.blob(deps) == DEPS_BLOB, "candidate DEPS identity mismatch")
    v.retained(raw)  # validates pinned corpus, wheel identity and every notice hash
    notices = {row["path"]: base64.b64decode(row["base64"], validate=True)
               for row in v.strict_json(raw)["notices"]}
    v.require(set(sources) <= set(ROWS), "unknown source notice")
    result = {}
    for name, (repo, rev, path, method) in ROWS.items():
        notice = notices[v.PREFIX + name]
        row = {"repo": ORIGIN + repo, "revision": rev, "path": path,
               "notice_sha256": hashlib.sha256(notice).hexdigest(), "match": "NOT_RUN"}
        if name in sources:
            data = sources[name]
            v.require(0 < len(data) <= LIMIT, "invalid dependency source size")
            identity = v.blob(data)
            row.update(source_blob=identity, source_sha256=hashlib.sha256(data).hexdigest(),
                       match=match(project(data, method), notice))
            if name in SOURCE_BLOBS:
                row["expected_source_blob"] = SOURCE_BLOBS[name]
                if identity != SOURCE_BLOBS[name]:
                    row["match"] = "MISMATCH"
        result[name] = row
    return {"candidate_source": v.SOURCE, "deps_blob": DEPS_BLOB, "notices": result,
            "historical_build_source": "NOT_ESTABLISHED", "native_dependency_graph": "NOT_ESTABLISHED",
            "redistribution_clearance": "NOT_ESTABLISHED"}


def fetch(url, target, limit):
    subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                    "--proto", "=https", "--proto-redir", "=https", "--retry", "2",
                    "--max-time", "30", "--max-filesize", str(limit), "--output", str(target), url], check=True)
    return v.read_bounded(target, limit)


def download(root):
    deps = fetch("https://raw.githubusercontent.com/chromium/pdfium/" + v.SOURCE + "/DEPS", root / "DEPS", LIMIT)
    v.require(v.blob(deps) == DEPS_BLOB, "candidate DEPS identity mismatch")
    sources, failures = {}, {}
    for name, (repo, rev, path, _) in ROWS.items():
        try:
            # DEPS uses clone URLs; Gitiles uses the repository path without .git.
            encoded = fetch(ORIGIN + repo.removesuffix(".git") + "/+/" + rev + "/" + path + "?format=TEXT", root / name, 2 * LIMIT)
            sources[name] = base64.b64decode(b"".join(encoded.split()), validate=True)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            # Preserve other independently retrievable notices. Never report a
            # failed fetch as a match or include potentially private error text.
            failures[name] = type(error).__name__
    return deps, sources, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notices", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--download", action="store_true")
    mode.add_argument("--source-root", type=Path, help="DEPS and raw source bytes named by notice")
    args = parser.parse_args()
    raw = v.read_bounded(args.notices, 4 * LIMIT)
    failures = {}
    if args.download:
        with TemporaryDirectory() as folder:
            deps, sources, failures = download(Path(folder))
    else:
        deps = v.read_bounded(args.source_root / "DEPS", LIMIT)
        sources = {name: v.read_bounded(args.source_root / name, LIMIT)
                   for name in ROWS if (args.source_root / name).exists()}
    report = audit(raw, deps, sources)
    for name, error in failures.items():
        report["notices"][name]["fetch_error"] = error
    print(json.dumps(report, indent=2))
    return 0 if all(row["match"] in ("exact", "LF-to-CRLF") for row in report["notices"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
