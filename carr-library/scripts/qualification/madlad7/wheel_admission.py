"""Acquire only the fixed official Marian pair and audit its two wheel closures.

No model, tokenizer, native package, checkpoint loader or conversion is imported.
The only later nonstdlib import is the already fully audited pure packaging wheel,
used for exact dependency/version/target-tag interpretation after every ZIP passes.
"""
from __future__ import annotations

import argparse
import base64
import csv
from email.parser import BytesParser
from email.policy import compat32
import hashlib
import http.client
import importlib
import importlib.metadata as distributions
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import stat
import sys
import sysconfig
import time
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener
import zipfile

METADATA_SHA256 = "74d8c75ea818301a5260ef7ecb4a46ebcdf0144f58c7fb68e4e1f654d61fe166"
CONTRACT_SHA256 = "2b1761c99bad1a1a6e50820af23270432dcdf8cac17fe635f90d751da9aa8317"
LOCKS = {
    "conversion": ("bab0919a311a2f164257ca5fdeecd61ce4fe2d7794b5334151f105a8a3056e4b", 30, 267358567),
    "runtime": ("646ccf2fbd6c941bb7fe49d59bf64752cb26f0130e97cbf3dcd5e5ead36e1641", 25, 64147425),
}
MODELS = {
    "en-uk": ("Helsinki-NLP/opus-mt-en-uk", "634fdc4b28bf0c8a1d4359cbbcfb29190a09dc0e",
              "1fc8dc07ff5880253c0a51946f28ee4977efb84fa4e4586258994845b7384780"),
    "uk-en": ("Helsinki-NLP/opus-mt-uk-en", "1b9a2a0d1aa2a329d8476d2be5c7b0b27d5397b0",
              "db67251736c28c6c703ce2ad11fbf2134f0d95b7ef053352d9e9df0f1b7ec633"),
}
INPUT_FILES = {"pytorch_model.bin", "README.md", "config.json", "generation_config.json",
               "source.spm", "target.spm", "vocab.json", "tokenizer_config.json"}
HOSTS = frozenset(("huggingface.co", "us.aws.cdn.hf.co", "cas-bridge.xethub.hf.co",
    "cdn-lfs.huggingface.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co",
    "files.pythonhosted.org", "download.pytorch.org", "download-r2.pytorch.org"))
RESERVE = 1024**3

def require(value, message):
    if not value:
        raise RuntimeError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key.")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


def regular(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not path.is_symlink() and info.st_nlink == 1, "Expected one ordinary file.")
    return info


def same_stat(a, b):
    return (a.st_dev, a.st_ino, a.st_size, a.st_mtime_ns) == (b.st_dev, b.st_ino, b.st_size, b.st_mtime_ns)


def digest(path):
    before = regular(path)
    result, count = hashlib.sha256(), 0
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require(same_stat(before, opened), "File changed before hashing.")
        while block := stream.read(1024**2):
            result.update(block)
            count += len(block)
        require(same_stat(opened, os.fstat(stream.fileno())) and same_stat(opened, regular(path)),
                "File changed while hashing.")
    require(count == before.st_size, "File size changed while hashing.")
    return result.hexdigest()


def write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def filename(value):
    require(type(value) is str and re.fullmatch(r"[A-Za-z0-9_.+%-]+", value)
            and value not in (".", ".."), "Unsafe fixed input filename.")
    return value


def records(path, expected_sha):
    require(expected_sha == METADATA_SHA256, "Use the exact admitted official metadata digest.")
    require(regular(path).st_size <= 1024**2 and digest(path) == expected_sha,
            "Official metadata receipt changed.")
    value = decode(path.read_bytes())
    require(digest(path) == expected_sha, "Metadata changed while decoding.")
    require(value["schema"] == "resonance-marian-official-pair-metadata/1"
            and value["status"] == "OFFICIAL_METADATA_ADMITTED_NO_RUNTIME"
            and set(value["models"]) == set(MODELS), "Metadata stage did not admit this pair.")
    contract = value["input_contract"]
    require(contract["schema"] == "resonance-marian-official-inputs/1"
            and contract["status"] == "PINNED" and set(contract["models"]) == set(MODELS),
            "Complete admitted input contract required.")
    encoded = (json.dumps(contract, sort_keys=True, indent=2) + "\n").encode("utf-8")
    require(hashlib.sha256(encoded).hexdigest() == CONTRACT_SHA256,
            "The exact eight-file pair contract changed.")
    assets = []
    for direction, (repository, revision, weight_sha) in MODELS.items():
        model = value["models"][direction]
        require((model["repository"], model["revision"], model["license"])
                == (repository, revision, "Apache-2.0"), "Wrong official pair identity.")
        rows = model["assets"]
        require(len(rows) == 10 and {row["path"] for row in rows}
                == INPUT_FILES | {".gitattributes", "tf_model.h5"}, "Incomplete official tree.")
        prefix = "https://huggingface.co/" + repository + "/resolve/" + revision + "/"
        for row in rows:
            name = filename(row["path"])
            require(type(row["bytes"]) is int and 0 < row["bytes"] <= 320 * 1024**2
                    and re.fullmatch("[0-9a-f]{64}", row["sha256"])
                    and re.fullmatch("[0-9a-f]{40}", row["git_blob"])
                    and row["url"] == prefix + name, "Changed official asset record.")
            if name not in INPUT_FILES:
                continue
            expected = contract["models"][direction]["files"][name]
            require(expected == {"bytes": row["bytes"], "kind": "sha256", "digest": row["sha256"]},
                    "Model contract differs from authoritative metadata.")
            if name == "pytorch_model.bin":
                require((row["bytes"], row["sha256"]) == (305081481, weight_sha)
                        and row["lfs"] is True, "Wrong exact checkpoint identity.")
            else:
                require(row["bytes"] <= 8 * 1024**2 and row["payload_read"] is True,
                        "Unreviewed tokenizer/card input.")
            assets.append(dict(row, direction=direction))
    require(len(assets) == 16, "Complete selected pair requires exactly sixteen files.")
    closures, locks = {}, {}
    for target, (expected_lock, count, size) in LOCKS.items():
        data = value[target + "_wheels"]
        rows = data["files"]
        require(data["count"] == len(rows) == len({row["name"] for row in rows}) == count
                and data["bytes"] == sum(row["bytes"] for row in rows) == size,
                "Wrong exact wheel closure.")
        selected = {row["name"]: row["version"] for row in rows}
        require(selected.get("transformers") == "4.57.6" and selected.get("ctranslate2") == "4.9.1"
                and selected.get("sentencepiece") == "0.2.3" and selected.get("numpy") == "1.26.4"
                and selected.get("sacremoses") == "0.1.1" and selected.get("packaging") == "26.4",
                "Wrong fixed conversion/tokenizer package identity.")
        require((target == "conversion" and selected.get("torch") == "2.9.1+cpu")
                or (target == "runtime" and "torch" not in selected), "Wrong checkpoint/runtime separation.")
        lock = ""
        for row in sorted(rows, key=lambda item: item["name"]):
            filename(row["filename"])
            require(row["filename"].endswith(".whl") and type(row["bytes"]) is int
                    and 0 < row["bytes"] < 300 * 1024**2
                    and re.fullmatch("[0-9a-f]{64}", row["sha256"]), "Invalid exact wheel pin.")
            url = urlsplit(allowed(row["url"]))
            require(not url.query and url.hostname in ("files.pythonhosted.org",
                    "download.pytorch.org", "download-r2.pytorch.org"), "Wrong initial wheel authority.")
            lock += row["name"] + "==" + row["version"] + " --hash=sha256:" + row["sha256"] + "\n"
        require(hashlib.sha256(lock.encode()).hexdigest() == data["lock_sha256"] == expected_lock,
                "Exact offline lock changed.")
        closures[target], locks[target] = rows, lock
    return value, assets, closures, locks


def allowed(url):
    item = urlsplit(url)
    require(item.scheme == "https" and item.hostname in HOSTS and not item.username
            and not item.password and not item.fragment and item.port in (None, 443),
            "Input acquisition left its fixed HTTPS authorities.")
    return url


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch(row, path, deadline):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect())
    url = allowed(row["url"])
    for _ in range(6):
        require(time.monotonic() < deadline, "Input acquisition deadline.")
        request = Request(url, headers={"Accept-Encoding": "identity", "User-Agent": "Resonance-Marian-inputs/1"})
        try:
            response = opener.open(request, timeout=min(30, max(1, deadline - time.monotonic())))
        except HTTPError as error:
            if error.code not in (301, 302, 303, 307, 308):
                error.close()
                raise RuntimeError("Fixed input request failed with HTTP status " + str(error.code) + ".") from None
            location = error.headers.get("Location", "")
            error.close()
            require(location, "Missing fixed-input redirect.")
            url = allowed(urljoin(url, location))
            continue
        total, value = 0, hashlib.sha256()
        with response, path.open("xb") as stream:
            require(response.status == 200 and response.headers.get("Content-Encoding", "identity") == "identity",
                    "Input response is not complete unencoded bytes.")
            while True:
                require(time.monotonic() < deadline, "Input acquisition deadline.")
                require(shutil.disk_usage(path.parent).free >= RESERVE, "Input acquisition reached its disk reserve.")
                block = response.read1(min(1024**2, row["bytes"] - total + 1))
                if not block:
                    break
                total += len(block)
                require(total <= row["bytes"], "Input exceeds its pinned size.")
                stream.write(block)
                value.update(block)
            stream.flush()
            os.fsync(stream.fileno())
        require(total == row["bytes"] and value.hexdigest() == row["sha256"]
                and digest(path) == row["sha256"], "Acquired input differs from its authoritative hash.")
        return {"file": path.name, "bytes": total, "sha256": value.hexdigest(), "final_host": urlsplit(url).hostname}
    raise RuntimeError("Too many fixed input redirects.")


def fetch(row, path, deadline):
    try:
        return _fetch(row, path, deadline)
    except (OSError, ValueError, http.client.HTTPException) as error:
        # Redirect queries can contain short-lived bearer signatures. Preserve
        # the exception class and fixed input identity, never a transport URL.
        raise RuntimeError("Fixed input transport failed (" + type(error).__name__ + ").") from None


def acquire(args, assets, closures):
    require(not args.output.exists() and not args.output.is_symlink(), "Input output must be new.")
    require(args.output.parent.resolve(strict=True) == args.output.parent, "Use a canonical input parent.")
    args.output.mkdir()
    selected = assets if args.phase == "models" else closures[args.phase]
    needed = sum(row["bytes"] for row in selected) + RESERVE
    if args.phase == "models":
        needed += 2 * 1024**3
        for direction in MODELS:
            (args.output / direction).mkdir()
    require(shutil.disk_usage(args.output).free >= needed, "Insufficient measured input/output space.")
    deadline, result = time.monotonic() + 1200, []
    for row in selected:
        name = filename(row["path"] if args.phase == "models" else row["filename"])
        relative = row["direction"] + "/" + name if args.phase == "models" else name
        args.active_input = relative
        measured = fetch(row, args.output / relative, deadline)
        result.append(dict(measured, relative=relative))
    require({p.relative_to(args.output).as_posix() for p in args.output.rglob("*") if p.is_file()}
            == {row["relative"] for row in result}, "Unexpected acquired input file.")
    return {"status": "PINNED_INPUTS_ACQUIRED", "phase": args.phase, "files": result,
            "model_import": "NOT_RUN", "conversion": "NOT_RUN"}


def verify_model(root, assets):
    require(root.is_dir() and not root.is_symlink() and root.resolve(strict=True) == root,
            "Unsafe official pair directory.")
    require({p.name for p in root.iterdir()} == set(MODELS), "Changed pair directory inventory.")
    result = []
    for direction in MODELS:
        folder = root / direction
        require(folder.is_dir() and not folder.is_symlink()
                and folder.resolve(strict=True) == folder
                and {p.name for p in folder.iterdir()} == INPUT_FILES, "Changed exact model directory.")
    for row in assets:
        path = root / row["direction"] / row["path"]
        require(regular(path).st_size == row["bytes"] and digest(path) == row["sha256"],
                "An official model input changed.")
        result.append({"path": row["direction"] + "/" + row["path"],
                       "bytes": row["bytes"], "sha256": row["sha256"]})
    return result


def member_name(value):
    relative = PurePosixPath(value)
    require(type(value) is str and not relative.is_absolute()
            and relative.parts and all(part not in ("", ".", "..") for part in relative.parts)
            and relative.as_posix() == value.rstrip("/") and "\\" not in value and ":" not in value
            and not any(ord(character) < 32 for character in value), "Unsafe wheel member path.")
    return relative


def owning_metadata(path, name, version):
    """Only the owning distribution's top-level metadata controls its wheel."""
    parts = PurePosixPath(path).parts
    if (len(parts) != 2 or parts[1] not in ("METADATA", "WHEEL", "RECORD")
            or not parts[0].endswith(".dist-info")):
        return None
    distribution, separator, actual_version = parts[0][:-len(".dist-info")].rpartition("-")
    canonical = re.sub(r"[-_.]+", "-", distribution).lower()
    require(separator and canonical == name and actual_version == version,
            "Original wheel has foreign top-level distribution metadata.")
    return parts[1]


def audit_archive(path, row, totals):
    require(regular(path).st_size == row["bytes"] and digest(path) == row["sha256"],
            "Original wheel bytes changed.")
    files, selected = {}, {}
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        require(len(names) == len(set(names)) and len(names) == len({name.casefold() for name in names}),
                "Duplicate or case-colliding wheel members.")
        for entry in entries:
            member_name(entry.filename)
            mode = stat.S_IFMT(entry.external_attr >> 16)
            require(mode in (0, stat.S_IFREG, stat.S_IFDIR) and not entry.flag_bits & 1
                    and entry.file_size >= 0, "Unsafe wheel member type.")
            totals["members"] += 1
            totals["expanded"] += entry.file_size
            require(totals["members"] <= 50000 and totals["expanded"] <= 3 * 1024**3
                    and entry.file_size <= 1024**3, "Wheel geometry exceeds its fixed allowance.")
            if entry.is_dir():
                require(entry.file_size == 0, "Directory member carries payload.")
                continue
            observed, count = hashlib.sha256(), 0
            capture = owning_metadata(entry.filename, row["name"], row["version"]) is not None
            require(not capture or entry.file_size <= 2 * 1024**2, "Wheel metadata exceeds allowance.")
            chunks = [] if capture else None
            with archive.open(entry) as stream:
                while block := stream.read(1024**2):
                    observed.update(block)
                    count += len(block)
                    if chunks is not None:
                        chunks.append(block)
            require(count == entry.file_size, "Incomplete original wheel member.")
            files[entry.filename] = {"bytes": count, "sha256": observed.hexdigest()}
            if capture:
                selected[entry.filename] = b"".join(chunks)
    require(digest(path) == row["sha256"], "Wheel changed during complete CRC/hash read.")
    by_suffix = {}
    for suffix in ("METADATA", "WHEEL", "RECORD"):
        matching = [name for name in selected if PurePosixPath(name).name == suffix]
        require(len(matching) == 1, "Complete distribution metadata is missing or ambiguous.")
        by_suffix[suffix] = matching[0]
    require(len({name.rsplit("/", 1)[0] for name in by_suffix.values()}) == 1,
            "Distribution metadata directories disagree.")
    recorded = {}
    for fields in csv.reader(io.StringIO(selected[by_suffix["RECORD"]].decode("utf-8"), newline="")):
        require(len(fields) == 3, "Malformed wheel RECORD row.")
        name, expected_hash, expected_bytes = fields
        member_name(name)
        require(name not in recorded and name in files, "Duplicate or absent recorded file.")
        if name == by_suffix["RECORD"]:
            require(expected_hash == expected_bytes == "", "RECORD must not invent its own digest.")
        else:
            encoded = base64.urlsafe_b64encode(bytes.fromhex(files[name]["sha256"])).decode().rstrip("=")
            require(expected_hash == "sha256=" + encoded and expected_bytes == str(files[name]["bytes"]),
                    "Wheel RECORD does not match the complete original bytes.")
        recorded[name] = True
    require(set(recorded) == set(files), "Unrecorded or extra wheel payload.")
    metadata = BytesParser(policy=compat32).parsebytes(selected[by_suffix["METADATA"]])
    wheel = BytesParser(policy=compat32).parsebytes(selected[by_suffix["WHEEL"]])
    canonical = lambda name: re.sub(r"[-_.]+", "-", name).lower()
    require(canonical(metadata.get("Name", "")) == row["name"]
            and metadata.get("Version") == row["version"], "Wheel package identity differs.")
    require(len(metadata.get_all("Name", [])) == len(metadata.get_all("Version", [])) == 1,
            "Ambiguous wheel package identity.")
    return {"filename": row["filename"], "name": row["name"], "version": row["version"],
            "sha256": row["sha256"], "files": files,
            "requires_dist": metadata.get_all("Requires-Dist", []),
            "requires_python": metadata.get("Requires-Python"),
            "wheel_tags": wheel.get_all("Tag", []),
            "wheel_version": wheel.get("Wheel-Version"),
            "root_is_purelib": wheel.get("Root-Is-Purelib")}


def dependency_closure(rows, audits, target, wheels_root):
    # No native/model package is imported. The exact pure packaging wheel is
    # admitted only after every original wheel member and RECORD has passed.
    selected = next(row for row in rows if row["name"] == "packaging")
    package = wheels_root / selected["filename"]
    require(not any(name == "packaging" or name.startswith("packaging.") for name in sys.modules),
            "A preloaded parser could shadow the reviewed packaging wheel.")
    require(digest(package) == selected["sha256"], "Reviewed packaging wheel changed.")
    previous = list(sys.path)
    try:
        sys.path.insert(0, str(package))
        from packaging.markers import default_environment
        from packaging.requirements import Requirement
        from packaging.specifiers import SpecifierSet
        from packaging.tags import compatible_tags, cpython_tags, parse_tag, sys_tags
        from packaging.utils import canonicalize_name, parse_wheel_filename
        from packaging.version import Version
        for name, module in tuple(sys.modules.items()):
            if name == "packaging" or name.startswith("packaging."):
                origin = str(getattr(module, "__file__", ""))
                require(origin.startswith(str(package) + os.sep), "Dependency parser escaped its reviewed wheel.")
        environment = default_environment()
        if target == "runtime":
            environment.update(implementation_name="cpython", implementation_version="3.11.18",
                os_name="nt", platform_machine="AMD64", platform_python_implementation="CPython",
                platform_system="Windows", python_full_version="3.11.18",
                python_version="3.11", sys_platform="win32")
            compatible = set(cpython_tags((3, 11), abis=["cp311"], platforms=["win_amd64"]))
            compatible.update(compatible_tags((3, 11), interpreter="cp311", platforms=["win_amd64"]))
        else:
            require(target == "conversion" and sys.platform == "linux"
                    and sys.version_info[:3] == (3, 12, 16), "Exact converter target required.")
            compatible = set(sys_tags())
        environment["extra"] = ""
        expected = {row["name"]: row["version"] for row in rows}
        requirements = []
        for audit in audits:
            wheel_name, wheel_version, _, filename_tags = parse_wheel_filename(audit["filename"])
            require(canonicalize_name(wheel_name) == audit["name"]
                    and str(wheel_version) == audit["version"]
                    and filename_tags & compatible, "Wheel filename is incompatible with its exact target.")
            declared_tags = set()
            for value in audit["wheel_tags"]:
                declared_tags.update(parse_tag(value))
            require(audit["wheel_version"] == "1.0" and declared_tags == filename_tags
                    and declared_tags & compatible, "WHEEL tags differ from its fixed target/filename.")
            if audit["requires_python"]:
                require(Version(environment["python_full_version"]) in SpecifierSet(audit["requires_python"]),
                        "A wheel requires another Python runtime.")
            for text in audit["requires_dist"]:
                requirement = Requirement(text)
                if requirement.marker and not requirement.marker.evaluate(environment):
                    continue
                name = canonicalize_name(requirement.name)
                require(requirement.url is None and not requirement.extras,
                        "Unreviewed direct or extra dependency.")
                require(name in expected and Version(expected[name]) in requirement.specifier,
                        "Pinned wheel closure misses an active dependency.")
                requirements.append({"distribution": audit["name"], "requirement": text,
                                     "selected": name, "version": expected[name]})
        require(digest(package) == selected["sha256"], "Dependency parser changed while used.")
        return {"target": target, "python": environment["python_full_version"],
                "active_requirements": requirements, "status": "EXACT_CLOSURE_PASS",
                "parser_wheel": selected["filename"], "parser_sha256": selected["sha256"]}
    finally:
        sys.path[:] = previous
        for name in tuple(sys.modules):
            if name == "packaging" or name.startswith("packaging."):
                del sys.modules[name]


def audit_wheels(args, rows):
    require(sys.flags.isolated and sys.dont_write_bytecode, "Use isolated no-bytecode admission.")
    require(args.wheels.is_dir() and args.wheels.resolve(strict=True) == args.wheels
            and not args.wheels.is_symlink()
            and {path.name for path in args.wheels.iterdir()} == {row["filename"] for row in rows},
            "Complete exact wheel directory differs.")
    totals, result = {"members": 0, "expanded": 0}, []
    for row in sorted(rows, key=lambda item: item["name"]):
        args.active_input = filename(row["filename"])
        result.append(audit_archive(args.wheels / args.active_input, row, totals))
    closure = dependency_closure(rows, result, args.phase, args.wheels)
    for row in rows:
        require(digest(args.wheels / row["filename"]) == row["sha256"], "Wheel changed after closure audit.")
    return {"status": "COMPLETE_WHEEL_RECORD_AND_DEPENDENCY_PASS", "phase": args.phase,
            "wheel_count": len(rows), "original_archive_members": totals["members"],
            "original_expanded_bytes": totals["expanded"], "wheels": result,
            "dependency_closure": closure, "model_import": "NOT_RUN", "conversion": "NOT_RUN"}


def target_map(audits):
    result, folded = {}, set()
    for wheel in audits:
        for name, row in wheel["files"].items():
            relative = member_name(name)
            if ".data" in relative.parts[0] and relative.parts[0].endswith(".data"):
                require(len(relative.parts) >= 3 and relative.parts[1] in ("purelib", "platlib"),
                        "The fixed runtime has an unreviewed wheel data/scripts scheme.")
                target = PurePosixPath(*relative.parts[2:]).as_posix()
            else:
                target = relative.as_posix()
            member_name(target)
            require(target not in result and target.casefold() not in folded,
                    "Fixed runtime wheel files collide after installation.")
            folded.add(target.casefold())
            result[target] = {"wheel": wheel["filename"], "member": name, **row}
    for name in result:
        parts = PurePosixPath(name).parts
        require(not any(PurePosixPath(*parts[:index]).as_posix() in result
                        for index in range(1, len(parts))), "Runtime file shadows a directory.")
    return result


def ordinary_directory(path):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and not path.is_symlink()
            and not getattr(info, "st_file_attributes", 0) & 0x400,
            "Runtime target contains a linked or non-directory component.")
    require(path.resolve(strict=True) == path, "Runtime target directory is not canonical.")


def audit_target_tree(target, expected):
    ordinary_directory(target)
    files = {}
    for directory, names, leaves in os.walk(target, followlinks=False):
        parent = Path(directory)
        ordinary_directory(parent)
        for name in names:
            ordinary_directory(parent / name)
        for name in leaves:
            path = parent / name
            relative = path.relative_to(target).as_posix()
            require(relative in expected and relative not in files, "Runtime site contains an unexpected file.")
            row = expected[relative]
            require(regular(path).st_size == row["bytes"] and digest(path) == row["sha256"]
                    and not getattr(path.lstat(), "st_file_attributes", 0) & 0x400,
                    "Runtime target bytes differ from their original wheel.")
            files[relative] = dict(row)
    require(set(files) == set(expected), "Runtime target is missing original wheel members.")
    return files


def target_site(args, rows, *, install):
    archive_report = audit_wheels(args, rows)
    expected = target_map(archive_report["wheels"])
    require(args.output.parent.resolve(strict=True) == args.output.parent, "Use a canonical runtime site parent.")
    if install:
        require(not args.output.exists() and not args.output.is_symlink(), "Runtime site must be new.")
        required = sum(row["bytes"] for row in expected.values()) + RESERVE
        require(shutil.disk_usage(args.output.parent).free >= required, "Runtime extraction disk reserve is insufficient.")
        args.output.mkdir()
        by_wheel = {}
        for name, row in expected.items():
            by_wheel.setdefault(row["wheel"], []).append((name, row))
        for filename_, members in sorted(by_wheel.items()):
            args.active_input = filename(filename_)
            with zipfile.ZipFile(args.wheels / filename_) as archive:
                for name, row in members:
                    target = args.output / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    ordinary_directory(target.parent)
                    value, count = hashlib.sha256(), 0
                    with archive.open(row["member"]) as incoming, target.open("xb") as outgoing:
                        while block := incoming.read(1024**2):
                            count += len(block)
                            require(count <= row["bytes"], "Runtime member grew during extraction.")
                            value.update(block)
                            outgoing.write(block)
                        outgoing.flush()
                        os.fsync(outgoing.fileno())
                    require(count == row["bytes"] and value.hexdigest() == row["sha256"],
                            "Runtime extraction differs from its original admitted member.")
    files = audit_target_tree(args.output, expected)
    for row in rows:
        require(digest(args.wheels / row["filename"]) == row["sha256"], "Original runtime wheel changed.")
    return {"schema": "resonance-marian-target-site/1", "status": "PASS",
            "audit_status": "EXACT_RUNTIME_SITE_PASS", "installation": "stdlib exact wheel extraction",
            "generated_console_entrypoints": "NONE_REQUIRED_OR_CREATED",
            "original_dist_info_and_record": "PRESERVED_BYTE_EXACT",
            "supported_data_schemes": ["purelib", "platlib"],
            "wheel_count": len(rows),
            "versions": {row["name"]: row["version"] for row in rows},
            "selected_wheels": [{key: row[key] for key in ("name", "version", "filename", "bytes", "sha256")}
                                for row in rows],
            "files": {name: {"bytes": row["bytes"], "sha256": row["sha256"]} for name, row in files.items()},
            "original_members": {name: {"wheel": row["wheel"], "member": row["member"]}
                                 for name, row in files.items()},
            "archive_audit": archive_report, "model_import": "NOT_RUN", "native_import": "NOT_RUN"}


def audit_installed(args, wheels):
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:3] == (3, 12, 16)
            and sys.platform == "linux", "Use the exact isolated Linux conversion interpreter.")
    canonical = lambda name: re.sub(r"[-_.]+", "-", name).lower()
    expected = {row["name"]: row["version"] for row in wheels}
    actual = {}
    for item in distributions.distributions():
        name = canonical(item.metadata["Name"])
        require(name not in actual, "Duplicate installed distribution.")
        actual[name] = item.version
    require(actual == expected, "Installed distributions differ from the exact30 input closure.")
    prefix, site = Path(sys.prefix).resolve(strict=True), Path(sysconfig.get_path("purelib")).resolve(strict=True)
    require(site.is_relative_to(prefix), "Conversion package path escaped the private prefix.")
    require({p.name for p in args.wheels.iterdir()} == {row["filename"] for row in wheels}, "Changed wheel directory.")
    inventory, installed, seen, members, expanded, record_count = [], [], set(), 0, 0, 0
    for row in sorted(wheels, key=lambda item: item["name"]):
        args.active_input = filename(row["filename"])
        wheel = args.wheels / args.active_input
        require(regular(wheel).st_size == row["bytes"] and digest(wheel) == row["sha256"], "Changed original wheel.")
        with zipfile.ZipFile(wheel) as archive:
            entries = archive.infolist()
            names = [entry.filename for entry in entries]
            require(len(names) == len(set(names)), "Duplicate original wheel member.")
            local_rows, wheel_records = [], 0
            for entry in entries:
                relative = PurePosixPath(entry.filename)
                mode = stat.S_IFMT(entry.external_attr >> 16)
                require(not relative.is_absolute() and all(p not in ("", ".", "..") for p in relative.parts)
                        and "\\" not in entry.filename and ":" not in entry.filename
                        and mode in (0, stat.S_IFREG, stat.S_IFDIR) and not entry.flag_bits & 1,
                        "Unsafe original wheel member.")
                members += 1
                expanded += entry.file_size
                require(members < 50000 and expanded < 3 * 1024**3, "Unexpected converter wheel geometry.")
                if entry.is_dir():
                    continue
                value, count = hashlib.sha256(), 0
                with archive.open(entry) as stream:
                    while block := stream.read(1024**2):
                        value.update(block)
                        count += len(block)
                require(count == entry.file_size, "Incomplete original wheel member.")
                local_rows.append({"path": entry.filename, "bytes": count, "sha256": value.hexdigest()})
                if owning_metadata(entry.filename, row["name"], row["version"]) == "RECORD":
                    record_count += 1
                    wheel_records += 1
                    continue
                if ".data/" in entry.filename:
                    _, tail = entry.filename.split(".data/", 1)
                    scheme, slash, rest = tail.partition("/")
                    require(slash and scheme == "data", "Unreviewed fixed wheel data scheme.")
                    target = prefix / rest
                else:
                    target = site / entry.filename
                require(target.resolve(strict=True).is_relative_to(prefix) and target not in seen,
                        "Installed file escapes or overlaps its private prefix.")
                seen.add(target)
                require(regular(target).st_size == count and digest(target) == value.hexdigest(),
                        "Installed bytes differ from the original pinned wheel: " + entry.filename)
                installed.append({"distribution": row["name"], "path": str(target.relative_to(prefix)),
                                  "bytes": count, "sha256": value.hexdigest()})
        require(wheel_records == 1, "Original wheel must contain exactly its one top-level RECORD.")
        require(digest(wheel) == row["sha256"], "Original wheel changed during installed audit.")
        inventory.append({"filename": row["filename"], "sha256": row["sha256"], "members": local_rows})
    require(record_count == 30, "Incomplete original distribution RECORD coverage.")
    return {"status": "ALL_ORIGINAL_WHEEL_BYTES_MATCH", "versions": actual, "installed_prefix": str(prefix),
            "wheel_count": 30, "original_archive_members": members, "original_expanded_bytes": expanded,
            "original_record_members": record_count, "original_wheels": inventory, "installed_files": installed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("acquire", "audit-wheels", "audit-installed", "verify-models", "install-target", "audit-target"))
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--metadata-sha256", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--phase", choices=("conversion", "runtime", "models"), required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--wheels", type=Path)
    args = parser.parse_args()
    for name in ("metadata", "receipt", "output", "wheels"):
        value = getattr(args, name)
        if value is not None:
            setattr(args, name, value.absolute())
    require(not args.receipt.exists() and not args.receipt.is_symlink()
            and args.receipt.parent.resolve(strict=True) == args.receipt.parent, "Receipt must be new.")
    result = {"status": "FAIL", "mode": args.mode, "phase": args.phase,
              "metadata_sha256": args.metadata_sha256}
    try:
        result["stage"] = "metadata_admission"
        _, assets, closures, _ = records(args.metadata, args.metadata_sha256)
        result["stage"] = args.mode
        if args.mode == "acquire":
            require(args.output and not args.wheels, "Invalid acquisition arguments.")
            selected = assets if args.phase == "models" else closures[args.phase]
            result["disk_before"] = shutil.disk_usage(args.output.parent)._asdict()
            result["required_free_bytes"] = sum(row["bytes"] for row in selected) + RESERVE
            if args.phase == "models":
                result["required_free_bytes"] += 2 * 1024**3
            result.update(acquire(args, assets, closures))
            result["disk_after"] = shutil.disk_usage(args.output.parent)._asdict()
        elif args.mode == "verify-models":
            require(args.phase == "models" and args.output and not args.wheels, "Invalid model audit arguments.")
            result.update(status="EXACT_ORIGINAL_MODEL_INPUTS_PASS", files=verify_model(args.output, assets))
        elif args.mode in ("install-target", "audit-target"):
            require(args.phase == "runtime" and args.wheels and args.output, "Invalid runtime target arguments.")
            result.update(target_site(args, closures["runtime"], install=args.mode == "install-target"))
        else:
            require(args.phase in closures and args.wheels and not args.output, "Invalid wheel audit arguments.")
            if args.mode == "audit-wheels":
                result.update(audit_wheels(args, closures[args.phase]))
            else:
                require(args.phase == "conversion", "Only the original converter prefix is audited here.")
                result.update(audit_installed(args, closures["conversion"]))
    except BaseException as error:
        result["status"] = "FAIL"
        result["error_type"] = type(error).__name__
        result["error"] = str(error) if type(error) is RuntimeError else "Fixed input operation failed."
        raise
    finally:
        if hasattr(args, "active_input"):
            result["active_input"] = args.active_input
        write_json(args.receipt, result)


if __name__ == "__main__":
    main()
