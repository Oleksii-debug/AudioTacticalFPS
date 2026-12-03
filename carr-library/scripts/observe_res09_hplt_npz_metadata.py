"""Observe only fixed public NPZ metadata; never load arrays or execute models."""
from __future__ import annotations

import ast
import base64
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "carr-library/packaging/hplt-qualification/source-lock.json"
LOCK_SHA256 = "71b213cb7a479a4e125df8f096e49b4b5c1a39f23c87524eb9346ae7698e2ccf"
SOURCE_TREE = "0b27803b2fce1f5b19f05d207a040ceb7c72d724"
EXPECTED = {
    "en-uk.npz": (307935566, "175586ed42c3f52ab8a62d2c334ead615cde02ab3332c544fdb32a651f5f3c08"),
    "uk-en.npz": (307935566, "da505c6a4d31db8f73598962f4cb9942f8b55657811912c70523b028e1f5c28b"),
}
DEADLINE = time.monotonic() + 240
MAX_HEADER = 8192
MAX_CONFIG = 65536
MAX_REPORT = 8 * 1024**2


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(primary, later, label):
    if primary is None:
        return later
    if later is not primary:
        primary.add_note(label + ": " + type(later).__name__ + ": " + str(later))
    return primary


def check():
    require(time.monotonic() < DEADLINE, "Metadata observation exceeded its finite deadline.")


def git(*args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    raw = subprocess.check_output(
        ["git", "--no-replace-objects", "-c", "core.fsmonitor=false", "-C", str(ROOT), *args],
        timeout=20, env=env)
    require(len(raw) <= 1024**2, "Git identity exceeded its observation bound.")
    return raw.decode("utf-8").strip()


def identity():
    commit = os.environ["GITHUB_SHA"]
    require(len(commit) == 40 and all(c in "0123456789abcdef" for c in commit)
            and git("rev-parse", "HEAD") == commit, "Wrong exact observer source.")
    require(git("rev-parse", "HEAD:carr-library/src") == SOURCE_TREE,
            "Observer lineage changed the application source.")
    paths = ("src", "bootstrap", "packaging", "scripts", "tests", "pyproject.toml")
    require(not git("status", "--porcelain=v1", "--untracked-files=all",
                    "--ignored=matching", "--", *("carr-library/" + p for p in paths)),
            "Executable observer source changed or contains extra files.")
    for name in ("universal-research-library", "carr-library"):
        require(not list(importlib.metadata.distributions(name=name)),
                "The application distribution must remain absent.")
    return dict(commit=commit, tree=git("rev-parse", "HEAD^{tree}"),
                source_tree=SOURCE_TREE, clean=True, application_installed=False)


def allowed_url(value):
    parsed = urllib.parse.urlsplit(value)
    host = (parsed.hostname or "").lower()
    require(parsed.scheme == "https" and parsed.port in (None, 443)
            and not parsed.username and not parsed.password
            and (host == "huggingface.co" or host.endswith(".huggingface.co")
                 or host.endswith(".hf.co")),
            "Fixed public asset redirected outside its publisher/CDN HTTPS hosts.")
    return value


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        allowed_url(newurl)
        return super().redirect_request(request, response, code, message, headers, newurl)


def acquire(path, row):
    expected_bytes, expected_sha = EXPECTED[path.name]
    require(row["bytes"] == expected_bytes and row["sha256"] == expected_sha,
            "Fixed public checkpoint identity changed.")
    allowed_url(row["url"])
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), PublicRedirect)
    request = urllib.request.Request(row["url"], headers={"User-Agent": "Resonance-source-metadata/1"})
    total, hashed = 0, hashlib.sha256()
    with opener.open(request, timeout=30) as response, path.open("xb") as output:
        require(response.status == 200, "A complete original public asset is required.")
        allowed_url(response.geturl())
        while True:
            check()
            block = response.read(min(1024**2, expected_bytes - total + 1))
            if not block:
                break
            total += len(block)
            require(total <= expected_bytes, "Original checkpoint exceeds its exact byte bound.")
            output.write(block)
            hashed.update(block)
        output.flush()
        os.fsync(output.fileno())
    require(total == expected_bytes and hashed.hexdigest() == expected_sha,
            "Original checkpoint differs from its exact fixed length or SHA-256.")
    return dict(bytes=total, sha256=hashed.hexdigest(), complete_original_verified=True,
                url=row["url"])


def file_identity(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns,
            value.st_ctime_ns, value.st_nlink)


def hash_reader(stream, expected_bytes):
    stream.seek(0)
    total, hashed = 0, hashlib.sha256()
    while True:
        check()
        block = stream.read(min(1024**2, expected_bytes - total + 1))
        if not block:
            break
        total += len(block)
        require(total <= expected_bytes, "Retained checkpoint grew beyond its exact bound.")
        hashed.update(block)
    require(total == expected_bytes, "Retained checkpoint was truncated.")
    return hashed.hexdigest()


def exact(stream, count):
    value = stream.read(count)
    require(len(value) == count, "Truncated NPY header.")
    return value


def header(stream, file_size):
    preamble = exact(stream, 8)
    require(preamble[:6] == b"\x93NUMPY" and preamble[6:] in
            (b"\x01\x00", b"\x02\x00", b"\x03\x00"), "Unsupported NPY framing.")
    width = 2 if preamble[6:] == b"\x01\x00" else 4
    length_raw = exact(stream, width)
    size = int.from_bytes(length_raw, "little")
    require(1 <= size <= MAX_HEADER, "NPY metadata exceeds its byte bound.")
    raw = exact(stream, size)
    value = ast.literal_eval(raw.decode("utf-8" if preamble[6:] == b"\x03\x00" else "latin-1"))
    require(type(value) is dict and set(value) == {"descr", "shape", "fortran_order"}
            and type(value["descr"]) is str and len(value["descr"]) <= 256
            and type(value["fortran_order"]) is bool
            and type(value["shape"]) is tuple and len(value["shape"]) <= 8
            and all(type(dim) is int and 0 <= dim <= 1_000_000 for dim in value["shape"]),
            "NPY metadata is outside the bounded observation shape.")
    offset = 8 + width + size
    require(offset <= file_size, "NPY header exceeds the original member length.")
    framed = preamble + length_raw + raw
    return dict(descr=value["descr"], shape=list(value["shape"]),
                fortran_order=value["fortran_order"], npy_version=list(preamble[6:]),
                member_bytes=file_size, header_bytes=offset,
                header_sha256=hashlib.sha256(framed).hexdigest(),
                header_base64=base64.b64encode(framed).decode("ascii"),
                payload_bytes=file_size - offset,
                array_load="NOT_RUN", dtype_admission="NOT_PERFORMED")


def observe(path, authenticated):
    expected_bytes, expected_sha = EXPECTED[path.name]
    initial = path.lstat()
    require(stat.S_ISREG(initial.st_mode) and initial.st_nlink == 1
            and initial.st_size == expected_bytes, "Expected a fixed independent checkpoint file.")
    stream, primary, rows = None, None, []
    try:
        stream = path.open("rb")
        require(file_identity(os.fstat(stream.fileno())) == file_identity(initial),
                "Checkpoint identity changed before the retained reader.")
        require(hash_reader(stream, expected_bytes) == expected_sha,
                "Retained original bytes failed authentication before metadata parsing.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            entries = archive.infolist()
            require(2 <= len(entries) <= 512
                    and sum(item.file_size for item in entries) <= 512 * 1024**2,
                    "Checkpoint ZIP inventory exceeds its fixed observation bounds.")
            names = set()
            for item in entries:
                check()
                name = PurePosixPath(item.filename)
                require(item.orig_filename == item.filename and name.as_posix() == item.filename
                        and len(name.parts) == 1 and item.filename.endswith(".npy")
                        and not item.is_dir() and not item.flag_bits & 1
                        and "\\" not in item.filename and "\x00" not in item.filename
                        and "/" not in item.filename and ".." not in item.filename
                        and item.filename not in names
                        and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                        and 1 <= item.file_size <= 512 * 1024**2,
                        "Unexpected checkpoint member identity.")
                names.add(item.filename)
                with archive.open(item) as member:
                    row = header(member, item.file_size)
                    row.update(name=item.filename, asset=path.name,
                               asset_sha256=expected_sha,
                               tensor_crc_validation="NOT_PERFORMED; whole original archive SHA-256 verified")
                    if item.filename == "special:model.yml.npy":
                        require(1 <= row["payload_bytes"] <= MAX_CONFIG,
                                "Original embedded config exceeds its byte bound.")
                        raw = member.read(MAX_CONFIG + 1)
                        require(len(raw) == row["payload_bytes"], "Config payload length changed.")
                        text = raw.decode("utf-8")
                        nul = raw.find(b"\0")
                        row["config"] = dict(
                            bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                            raw_base64=base64.b64encode(raw).decode("ascii"),
                            raw_utf8=text, first_nul_offset=nul if nul >= 0 else None,
                            terminal_nul_count=len(raw) - len(raw.rstrip(b"\0")),
                            suffix_after_first_nul_all_zero=nul >= 0 and all(b == 0 for b in raw[nul:]),
                            multiple_of_256=len(raw) % 256 == 0,
                            crc_verified=True, yaml_parse="NOT_RUN")
                    rows.append(row)
            require("special:model.yml.npy" in names, "No original Marian config was present.")
        require(len(json.dumps(rows, ensure_ascii=True).encode("utf-8")) <= MAX_REPORT,
                "Metadata evidence exceeds its output allowance.")
    except BaseException as error:
        primary = error
    finally:
        if stream is not None:
            try:
                require(hash_reader(stream, expected_bytes) == expected_sha
                        and file_identity(os.fstat(stream.fileno())) == file_identity(initial)
                        and file_identity(path.lstat()) == file_identity(initial),
                        "Retained original checkpoint changed during metadata observation.")
            except BaseException as error:
                primary = retain(primary, error, "Post-observation authentication")
            try:
                stream.close()
            except BaseException as error:
                primary = retain(primary, error, "Retained original reader close")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return dict(asset=path.name, authenticated=authenticated,
                retained_before_after_sha256=expected_sha,
                original_identity=list(file_identity(initial)), members=rows)


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    require(len(raw) <= MAX_REPORT, "Metadata receipt exceeds its finite byte bound.")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use an isolated no-bytecode UTF-8 observer.")
    require(os.environ["GITHUB_REPOSITORY"] == "Oleksii-debug/AudioTacticalFPS",
            "Wrong repository.")
    before = identity()
    raw = LOCK.read_bytes()
    require(len(raw) <= 16384 and hashlib.sha256(raw).hexdigest() == LOCK_SHA256,
            "The exact public source lock changed.")
    lock = json.loads(raw)
    base = Path(os.environ["RUNNER_TEMP"])
    work = base / "res09-hplt-npz-metadata-inputs"
    output = base / "res09-hplt-npz-metadata"
    require(not os.path.lexists(work) and not os.path.lexists(output),
            "Observation directories must be new.")
    require(shutil.disk_usage(base).free >= sum(row[0] for row in EXPECTED.values()) + 256 * 1024**2,
            "Insufficient disk for the two fixed originals and reserve.")
    work.mkdir(mode=0o700)
    output.mkdir(mode=0o700)
    report = dict(schema="res09-hplt-original-npz-metadata/1", status="FAIL",
                  identity_before=before, source_lock_sha256=LOCK_SHA256,
                  python=sys.version, assets=[], model_license=lock["license"],
                  model_notice=lock["notice"], array_load="NOT_RUN", pickle="NOT_RUN",
                  numpy="NOT_IMPORTED", conversion="NOT_RUN", inference="NOT_RUN",
                  application_build_install="NOT_RUN", runtime_admission="NOT_PERFORMED")
    primary = None
    try:
        for name in EXPECTED:
            acquired = acquire(work / name, lock["assets"][name])
            observed = observe(work / name, acquired)
            report["assets"].append(observed)
            save(output / (name + ".metadata.json"), observed)
            for row in observed["members"]:
                print("HPLT_ORIGINAL_NPZ_MEMBER " + json.dumps(row, ensure_ascii=True,
                      allow_nan=False), flush=True)
        report["status"] = "OBSERVED_METADATA_ONLY"
    except BaseException as error:
        primary = error
    finally:
        try:
            report["identity_after"] = identity()
            require(report["identity_after"] == before, "Observer source changed during reading.")
        except BaseException as error:
            primary = retain(primary, error, "Final observer source identity")
        if primary is not None:
            report["status"] = "FAIL"
            report["error"] = dict(type=type(primary).__name__, message=str(primary),
                                  notes=list(getattr(primary, "__notes__", ())))
        try:
            save(output / "observation.json", report)
            print("HPLT_ORIGINAL_NPZ_OBSERVATION " + json.dumps(report, ensure_ascii=True,
                  allow_nan=False), flush=True)
        except BaseException as error:
            primary = retain(primary, error, "Final metadata evidence")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
