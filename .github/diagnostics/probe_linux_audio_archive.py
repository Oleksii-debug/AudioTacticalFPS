"""Inspect headers of the fixed Linux FFmpeg archive without extracting or executing members."""
from __future__ import annotations

import argparse
from hashlib import sha1
import importlib.util
import json
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile
import time

HELPER = "carr-library/scripts/prepare_test_audio_linux.py"
HELPER_SHA = "f51d0ff0b5c20cad7ae0afcdfb4c57ba4f455c60"
MAX_MEMBERS = 1024
MAX_MEMBER_BYTES = 256 * 1024**2
MAX_DECLARED_BYTES = 1024**3
MAX_OUTPUT_BYTES = 2 * 1024**2


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-head", required=True)
    args = parser.parse_args()
    if len(args.expected_head) != 40 or any(c not in "0123456789abcdef" for c in args.expected_head):
        raise ValueError("Use the exact event commit.")
    root = Path(__file__).resolve().parents[2]
    if git(root, "rev-parse", "HEAD").decode("ascii").strip() != args.expected_head:
        raise AssertionError("The checked-out head differs from the event.")
    helper, own = root / HELPER, Path(__file__).resolve()
    own_relative = own.relative_to(root).as_posix()
    expected = {HELPER: HELPER_SHA, own_relative:
        git(root, "rev-parse", args.expected_head + ":" + own_relative).decode("ascii").strip()}
    for relative, digest in expected.items():
        if blob((root / relative).read_bytes()) != digest:
            raise AssertionError("A diagnostic source differs from the exact commit.")
    spec = importlib.util.spec_from_file_location("fixed_audio_prerequisite", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    deadline = time.monotonic() + 300
    entries, names, total = [], set(), 0
    try:
        with tempfile.TemporaryDirectory(prefix="carr-audio-archive-inventory-") as temporary:
            archive = Path(temporary) / "pinned.tar.xz"
            module.download(archive, deadline)
            with tarfile.open(archive, mode="r|xz") as source:
                for member in source:
                    module.check(deadline)
                    name = PurePosixPath(member.name)
                    if (len(names) >= MAX_MEMBERS or len(member.name.encode("utf-8")) > 1024
                            or member.name in names or name.is_absolute() or ".." in name.parts
                            or name.as_posix() != member.name.rstrip("/")
                            or member.size < 0 or member.size > MAX_MEMBER_BYTES):
                        raise ValueError("The diagnostic member inventory exceeds its fixed bounds.")
                    names.add(member.name)
                    total += member.size
                    if total > MAX_DECLARED_BYTES:
                        raise ValueError("The diagnostic exceeds its 1 GiB declared-header bound.")
                    entries.append(dict(name=member.name, bytes=member.size,
                        regular=member.isfile(), directory=member.isdir()))
            report = dict(schema="carr-pinned-audio-archive-inventory/1",
                status="INVENTORY_COMPLETE", head=args.expected_head,
                helper_blob=HELPER_SHA, archive_bytes=module.ARCHIVE_BYTES,
                archive_sha256=module.ARCHIVE_SHA256, asset_id=module.ASSET_ID,
                archive_members=len(entries), declared_member_bytes=total,
                former_bound_bytes=module.MAX_UNPACKED_BYTES,
                exceeds_former_bound=total > module.MAX_UNPACKED_BYTES,
                members=entries, extraction="NOT_PERFORMED", native_execution="NOT_PERFORMED")
            encoded = json.dumps(report, sort_keys=True).encode("utf-8")
            if len(encoded) > MAX_OUTPUT_BYTES:
                raise ValueError("The diagnostic report exceeds its fixed bound.")
            print("CARR_AUDIO_ARCHIVE_INVENTORY " + encoded.decode("utf-8"))
    finally:
        if git(root, "rev-parse", "HEAD").decode("ascii").strip() != args.expected_head:
            raise AssertionError("The diagnostic head changed.")
        for relative, digest in expected.items():
            if blob((root / relative).read_bytes()) != digest:
                raise AssertionError("Diagnostic source identity changed.")


if __name__ == "__main__":
    main()
