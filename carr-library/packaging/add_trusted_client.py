"""Seal the reviewed trusted-client profile in a new offline Windows bundle.

The existing generic builder must already have verified the exact core/trusted
wheel union and its SBOM. This adapter validates that sealed result, copies only
its declared files, and adds the current reviewed dependency evidence before
announcing the capability required by security.update_runtime. It downloads and
executes nothing, and does not establish production authority or release rights.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
INPUT_BLOBS = {
    "build_windows_bundle.py": "2c25df88854cc0645906349650976fab1304f0b8",
    "install_windows.py": "e3e7dacdf7cabb8041813525d3749a7572c114ea",
    "windows-cp311.lock": "65722ba0a6eae3a2beb8adabaca93817a9c0db26",
    "trusted-client.lock": "6c4b48ac09572dc259d62d0d801057ab47c04583",
    "trusted-client-dependencies.json": "64891aff3bdc46a7d92f26a7d620ec8c1ef8fbb7",
}
DECLARATION = "trusted-client-dependencies.json"


def read_owned(path, maximum):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400
            or not 0 <= info.st_size <= maximum):
        raise ValueError("Expected a bounded ordinary unlinked profile input.")
    raw = path.read_bytes()
    after = path.lstat()
    fields = lambda row: (row.st_dev, row.st_ino, row.st_mode, row.st_nlink,
                          row.st_size, row.st_mtime_ns, row.st_ctime_ns)
    if fields(info) != fields(after) or len(raw) != info.st_size:
        raise ValueError("A trusted profile input changed during reading.")
    return raw


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def profile_inputs():
    originals = {}
    for name, expected in INPUT_BLOBS.items():
        raw = read_owned(HERE / name, 2 * 1024**2)
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        if actual != expected:
            raise ValueError("The reviewed trusted profile input differs: " + name)
        originals[name] = raw
    builder = runpy.run_path(str(HERE / "build_windows_bundle.py"))
    installer = runpy.run_path(str(HERE / "install_windows.py"))
    return originals, builder, installer


def attach_trusted_client(bundle, output):
    bundle, output = (Path(value).absolute() for value in (bundle, output))
    if os.path.lexists(output):
        raise FileExistsError("Use a new output folder.")
    if output.is_relative_to(bundle) or bundle.is_relative_to(output):
        raise ValueError("The output must be outside the source bundle.")
    originals, builder, installer = profile_inputs()
    raw = read_owned(bundle / "bundle-manifest.json", 16 * 1024**2)
    installer["verify"](bundle, manifest_bytes=raw)
    manifest = json.loads(raw)
    files = manifest["files"]
    if (manifest.get("bundled_trusted_client", False) is not False
            or DECLARATION in files or os.path.lexists(bundle / DECLARATION)):
        raise ValueError("The source bundle already contains a trusted profile.")
    if (manifest.get("bundled_python") is not True
            or manifest.get("bundled_launcher") is not True
            or not {"runtime/python.exe", "install.lock", "runtime-sbom.cdx.json",
                    "application-source.json"}.issubset(files)
            or not 1 <= len(files) <= 100000):
        raise ValueError("The profile requires a source-bound complete Python and launcher bundle.")
    if any(not re.fullmatch(r"[0-9a-f]{40}", manifest.get(name, ""))
           for name in ("source_commit", "source_tree")):
        raise ValueError("The source commit and tree must be bound.")
    total = sum((bundle / name).stat().st_size for name in files)
    if total > 32 * 1024**3:
        raise ValueError("The trusted bundle exceeds the current host byte allowance.")

    read_lock = builder["read_lock"]
    core = read_lock(HERE / "windows-cp311.lock")
    trusted = read_lock(HERE / "trusted-client.lock")
    merged = dict(core)
    for name, (version, hashes) in trusted.items():
        if name in merged:
            previous, prior_hashes = merged[name]
            if previous != version or not prior_hashes.intersection(hashes):
                raise ValueError("The reviewed trusted dependency overlaps conflict.")
            hashes = prior_hashes.intersection(hashes)
        merged[name] = (version, hashes)
    if (len(core) != 18 or len(trusted) != 6 or len(set(core).intersection(trusted)) != 3
            or len(merged) != 21):
        raise ValueError("The exact current core18/trusted6 union is required.")

    installed = read_lock(bundle / "install.lock")
    selected, application = {}, None
    for relative in sorted(name for name in files if name.startswith("wheelhouse/")):
        path = bundle / relative
        name, version, metadata = builder["wheel_metadata"](path)
        if name in selected:
            raise ValueError("Duplicate bundle dependency.")
        observed = files[relative]
        if name == "universal-research-library":
            if application is not None:
                raise ValueError("Expected one application wheel.")
            application = (relative, str(version), observed)
        elif (name not in merged or str(version) != merged[name][0]
              or observed not in merged[name][1]):
            raise ValueError("A wheel is outside the exact reviewed profile: " + name)
        selected[name] = (str(version), {observed})
    if (application is None or set(selected) != set(merged) | {"universal-research-library"}
            or installed != selected):
        raise ValueError("The sealed install lock and complete wheel union differ.")

    evidence = json.loads(read_owned(bundle / "application-source.json", 2 * 1024**2))
    if (evidence.get("source_commit") != manifest["source_commit"]
            or evidence.get("source_tree") != manifest["source_tree"]
            or evidence.get("wheel_sha256") != application[2]):
        raise ValueError("The original application source receipt differs.")
    bom = json.loads(read_owned(bundle / "runtime-sbom.cdx.json", 8 * 1024**2))
    components = bom.get("components", [])
    pairs = [(builder["canonicalize_name"](row["name"]), row["version"]) for row in components]
    refs = [row.get("bom-ref") for row in components]
    if (bom.get("bomFormat") != "CycloneDX" or bom.get("specVersion") != "1.5"
            or len(components) != 21 or len(set(pairs)) != 21
            or set(pairs) != {(name, row[0]) for name, row in merged.items()}
            or any(type(value) is not str or not value for value in refs)
            or len(set(refs)) != 21):
        raise ValueError("The exact current twenty-one-component SBOM is required.")
    graph = bom.get("dependencies", [])
    if (type(graph) is not list or len(graph) != 21
            or {row.get("ref") for row in graph} != set(refs)
            or any(type(row.get("dependsOn")) is not list
                   or not set(row["dependsOn"]).issubset(refs) for row in graph)):
        raise ValueError("The trusted SBOM dependency graph is incomplete.")

    review_raw = originals[DECLARATION]
    review = json.loads(review_raw)
    reviews = review.get("dependencies", [])
    if (review.get("schema") != "carr.trusted-client-dependency-review.v1"
            or review.get("target") != "Windows x86-64 CPython 3.11"
            or len(reviews) != 6 or {row["name"] for row in reviews} != set(trusted)):
        raise ValueError("The reviewed trusted dependency inventory differs.")
    for row in reviews:
        relative = "wheelhouse/" + row["filename"]
        if (row["version"] != trusted[row["name"]][0]
                or files.get(relative) != row["sha256"]
                or row["sha256"] not in trusted[row["name"]][1]):
            raise ValueError("A trusted wheel differs from its exact Windows review.")
        with ZipFile(bundle / relative) as archive:
            names = archive.namelist()
            for member, expected, size in row["license_files"]:
                if (names.count(member) != 1 or type(size) is not int or not 0 < size <= 1024**2
                        or archive.getinfo(member).file_size != size):
                    raise ValueError("A reviewed dependency notice is missing or oversized.")
                if hashlib.sha256(archive.read(member)).hexdigest() != expected:
                    raise ValueError("A reviewed dependency notice changed.")

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="carr-trusted-bundle-", dir=output.parent) as scratch:
        stage = Path(scratch) / "bundle"
        stage.mkdir()
        for name, expected in files.items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(bundle / name, target)
            if digest(target) != expected:
                raise ValueError("The source bundle changed while being copied.")
        (stage / DECLARATION).write_bytes(review_raw)
        sealed = dict(manifest, bundled_trusted_client=True,
                      files=dict(files, **{DECLARATION: hashlib.sha256(review_raw).hexdigest()}))
        sealed_raw = (json.dumps(sealed, indent=2, sort_keys=True) + "\n").encode("utf-8")
        (stage / "bundle-manifest.json").write_bytes(sealed_raw)
        installer["verify"](stage, manifest_bytes=sealed_raw)
        if read_owned(bundle / "bundle-manifest.json", 16 * 1024**2) != raw:
            raise ValueError("The source manifest changed during trusted profile assembly.")
        installer["verify"](bundle, manifest_bytes=raw)
        for name, before in originals.items():
            if read_owned(HERE / name, 2 * 1024**2) != before:
                raise ValueError("A reviewed profile input changed during assembly.")
        output.mkdir(exist_ok=False)
        for item in stage.iterdir():
            shutil.move(str(item), output / item.name)
    return {"status": "PASS", "output": str(output),
            "manifest_sha256": hashlib.sha256(sealed_raw).hexdigest(),
            "source_commit": manifest["source_commit"], "source_tree": manifest["source_tree"],
            "dependencies": 21, "trusted_dependencies": 6,
            "application_source_unchanged": True, "native_execution": "NOT_RUN"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(attach_trusted_client(args.bundle, args.output), sort_keys=True))


if __name__ == "__main__":
    main()
