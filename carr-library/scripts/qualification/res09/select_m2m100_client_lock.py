"""Select the fixed Linux client closure using the application's strict lock parser.

This qualification helper never changes the Windows delivery lock.  Eleven
selected requirements retain every existing hash.  The same quickjs-ng version
uses its official Linux x86-64 abi3 wheel instead of the Windows-only wheel.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import runpy
import sys
import tomllib

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BASE = {
    "pypdf": "7.1.1", "pypdfium2": "5.13.0", "python-docx": "1.2.0",
    "platformdirs": "4.10.0", "filelock": "3.29.0", "pillow": "13.0.0",
    "defusedxml": "0.7.1", "bibtexparser": "2.1.0", "pylatexenc": "2.11",
    "quickjs-ng": "0.18.0.2",
}
CLOSURE = {**BASE, "lxml": "6.1.3", "typing-extensions": "4.16.0"}
SOURCE_BLOBS = {
    "pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "packaging/windows-cp311.lock": "70203838a49053d37fb3f3edc79bcdf223a40f4b",
    "packaging/build_windows_bundle.py": "fc82c2c0a35e1e3b3d4c80de0c94e747cab2100b",
}
QUICKJS_WINDOWS_SHA256 = (
    "b8d7376657094402ea6c214c9017633fb015568d0242ed1cb41c19620388864d"
)
QUICKJS_LINUX_SHA256 = (
    "46f6d9e0340a00e091b07b34000ad88fcc647e39f65302b74bbfb3603e96f378"
)
QUICKJS_LINUX_FILENAME = (
    "quickjs_ng-0.18.0.2-cp310-abi3-manylinux2014_x86_64."
    "manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl"
)
QUICKJS_METADATA_URL = "https://pypi.org/project/quickjs-ng/0.18.0.2/"


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def application_inputs(application_root):
    root = Path(application_root).resolve(strict=True)
    inputs = {}
    for relative, expected in SOURCE_BLOBS.items():
        path = root / relative
        if path.is_symlink() or not path.is_file():
            raise ValueError("application input is not an ordinary file: " + relative)
        raw = path.read_bytes()
        if git_blob(raw) != expected:
            raise ValueError("application input differs from its reviewed blob: " + relative)
        inputs[relative] = raw
    # Reuse the actual existing named-pin/hash/continuation parser.  No new
    # requirements parser and no application source path is installed or added.
    builder = runpy.run_path(str(root / "packaging/build_windows_bundle.py"))
    read_lock = builder["read_lock"]
    pins = read_lock(root / "packaging/windows-cp311.lock")
    config = tomllib.loads(inputs["pyproject.toml"].decode("utf-8"))
    return root, config["project"]["dependencies"], pins, read_lock


def select_client_pins(requirements, pins):
    roots = {}
    for text in requirements:
        requirement = Requirement(text)
        specs = list(requirement.specifier)
        if (requirement.url or requirement.extras or requirement.marker
                or len(specs) != 1 or specs[0].operator != "=="
                or "*" in specs[0].version):
            raise ValueError("application roots must retain exact named pins")
        name = canonicalize_name(requirement.name)
        if name in roots:
            raise ValueError("duplicate application root")
        roots[name] = specs[0].version
    if roots != BASE:
        raise ValueError("changed explicit application dependency roots")
    if not set(CLOSURE).issubset(pins):
        raise ValueError("the reviewed lock lacks the exact base closure")
    selected = {}
    for name, version in CLOSURE.items():
        actual_version, hashes = pins[name]
        if actual_version != version or not hashes:
            raise ValueError("changed client dependency pin: " + name)
        selected[name] = (version, set(hashes))
    if selected["quickjs-ng"][1] != {QUICKJS_WINDOWS_SHA256}:
        raise ValueError("unexpected original quickjs-ng artifact identity")
    selected["quickjs-ng"] = (BASE["quickjs-ng"], {QUICKJS_LINUX_SHA256})
    return selected


def serialize_pins(pins):
    return "".join(
        name + "==" + version + " "
        + " ".join("--hash=sha256:" + digest for digest in sorted(hashes)) + "\n"
        for name, (version, hashes) in sorted(pins.items())
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "linux" or sys.version_info[:2] != (3, 12) or platform.machine() != "x86_64":
        raise SystemExit("the reviewed client target is Linux x86-64 / CPython 3.12")
    if args.output.exists() or args.receipt.exists() or args.output.absolute() == args.receipt.absolute():
        raise SystemExit("client lock and receipt must be distinct new files")
    root, requirements, pins, read_lock = application_inputs(args.application_root)
    selected = select_client_pins(requirements, pins)
    serialized = serialize_pins(selected)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(serialized)
    if read_lock(args.output) != selected:
        raise AssertionError("serialized client requirements lost a pin or hash")
    receipt = {
        "status": "PASS",
        "scope": "fixed client lock selection only; no install or model execution",
        "application_root": str(root),
        "application_source_blobs": SOURCE_BLOBS,
        "source_requirement_count": len(pins),
        "selected_requirement_count": len(selected),
        "selected_versions": dict(CLOSURE),
        "source_hashes_unchanged_for": sorted(set(selected) - {"quickjs-ng"}),
        "quickjs_same_version_target_artifact": {
            "filename": QUICKJS_LINUX_FILENAME, "sha256": QUICKJS_LINUX_SHA256,
            "official_metadata_url": QUICKJS_METADATA_URL,
            "original_windows_sha256": QUICKJS_WINDOWS_SHA256,
        },
        "client_lock_sha256": hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
    }
    with args.receipt.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
