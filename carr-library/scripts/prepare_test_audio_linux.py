"""Prepare one fixed upstream Linux FFmpeg test runtime, never an app bundle.

The official release archive is size/hash pinned before selective binary reads.
Only ffmpeg and ffprobe are copied to a new selected directory. The real
-/filter_complex file option and a bounded PCM/ffprobe roundtrip are required.
This is a Linux CI prerequisite; Windows bundle/provenance policy is unchanged.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import platform
import stat
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import wave

URL = "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-11-28-13-45/ffmpeg-n9.1-6-gb2efecda3d-linux64-gpl-9.1.tar.xz"
ARCHIVE_BYTES = 64470932
ARCHIVE_SHA256 = "7d20703621dce99b9cf62c5594c0dac6dd7d9d026b82f56ff44182333d633ed0"
VERSION_TOKEN = "n9.1-6-gb2efecda3d"
RELEASE = "autobuild-2026-11-28-13-45"
ASSET_ID = 804723015
MIB = 1024**2
MAX_MEMBERS = 1024
MAX_MEMBER_BYTES = 256*MIB
# Complete 73-member inventory of this exact pinned archive: 559,089,710 bytes.
MAX_UNPACKED_BYTES = 559_089_710


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def check(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError("Pinned Linux test-audio preparation exceeded 180 seconds.")


def directory(path):
    path = Path(path).absolute()
    if ".." in path.parts:
        raise ValueError("Select an unambiguous local test-runtime parent.")
    for current in (path, *path.parents):
        info = current.lstat()
        if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise ValueError("Test-runtime parents must be real local directories.")
    return path.resolve(strict=True)


def identity(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Prepared test-runtime bytes must be single-link regular files.")
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(MIB), b""):
            digest.update(block)
    after = path.lstat()
    if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
        raise ValueError("Prepared test-runtime identity changed while hashing.")
    return dict(bytes=info.st_size, sha256=digest.hexdigest())


def download(path, deadline):
    opener = urllib.request.build_opener(NoRedirect())
    selected = URL
    response = None
    for _ in range(4):
        check(deadline)
        parts = urllib.parse.urlsplit(selected)
        if (parts.scheme != "https" or parts.username or parts.password or parts.fragment
                or parts.port not in (None, 443) or parts.hostname not in {
                    "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}):
            raise ValueError("The fixed archive redirected outside its public HTTPS release hosts.")
        try:
            response = opener.open(urllib.request.Request(selected, headers={
                "User-Agent": "carr-fixed-linux-test-audio/1", "Accept-Encoding": "identity"}),
                timeout=min(20, max(.1, deadline-time.monotonic())))
            break
        except urllib.error.HTTPError as exc:
            try:
                if exc.code not in (301, 302, 303, 307, 308):
                    raise ValueError("The pinned public archive request failed.") from None
                location = exc.headers.get("Location")
                if not location:
                    raise ValueError("The pinned archive redirect omitted its location.")
                selected = urllib.parse.urljoin(selected, location)
            finally:
                exc.close()
        except (OSError, ValueError):
            raise ValueError("The pinned public archive request failed.") from None
    if response is None:
        raise ValueError("The pinned archive exceeded its redirect bound.")
    digest, total = sha256(), 0
    with response, path.open("xb") as output:
        length = response.headers.get("Content-Length")
        if length is not None and (not length.isdecimal() or int(length) != ARCHIVE_BYTES):
            raise ValueError("The pinned archive declared a different byte count.")
        while True:
            check(deadline)
            block = response.read(min(MIB, ARCHIVE_BYTES+1-total))
            if not block:
                break
            total += len(block)
            if total > ARCHIVE_BYTES:
                raise ValueError("The pinned archive exceeds its exact byte count.")
            digest.update(block)
            output.write(block)
        output.flush()
        os.fsync(output.fileno())
    if total != ARCHIVE_BYTES or digest.hexdigest() != ARCHIVE_SHA256:
        raise ValueError("The fixed upstream archive size or SHA256 differs from the reviewed release.")


def binaries(archive, stage, deadline):
    names, selected, total = set(), {}, 0
    with tarfile.open(archive, mode="r|xz") as source:
        for member in source:
            check(deadline)
            name = PurePosixPath(member.name)
            if (len(names) >= MAX_MEMBERS or member.name in names or name.is_absolute()
                    or ".." in name.parts or name.as_posix() != member.name.rstrip("/")
                    or member.size < 0 or member.size > MAX_MEMBER_BYTES):
                raise ValueError("The pinned archive has an unsupported member inventory.")
            names.add(member.name)
            total += member.size
            if total > MAX_UNPACKED_BYTES:
                raise ValueError("The pinned archive exceeds its unpacked-byte bound.")
            # No archive path is ever extracted. Unselected metadata is inert.
            if len(name.parts) != 3 or name.parts[-2] != "bin" or name.name not in ("ffmpeg", "ffprobe"):
                continue
            if not member.isfile() or name.name in selected:
                raise ValueError("A selected native executable is duplicated or aliased.")
            output = stage / name.name
            stream = source.extractfile(member)
            if stream is None:
                raise ValueError("A selected executable has no regular bytes.")
            copied = 0
            with stream, output.open("xb") as target:
                while True:
                    check(deadline)
                    block = stream.read(MIB)
                    if not block:
                        break
                    copied += len(block)
                    if copied > member.size:
                        raise ValueError("A selected executable exceeds its declared size.")
                    target.write(block)
                target.flush()
                os.fsync(target.fileno())
            if copied != member.size:
                raise ValueError("A selected executable was truncated.")
            with output.open("rb") as actual:
                if actual.read(4) != b"\x7fELF":
                    raise ValueError("The pinned Linux executable is not ELF.")
            output.chmod(0o700)
            selected[name.name] = identity(output)
    if set(selected) != {"ffmpeg", "ffprobe"}:
        raise ValueError("The archive lacks exactly one selected executable pair.")
    return selected, len(names), total


def run(args, deadline):
    check(deadline)
    completed = subprocess.run([str(x) for x in args], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        timeout=min(30, max(.1, deadline-time.monotonic())))
    if len(completed.stdout)+len(completed.stderr) > MIB:
        raise ValueError("Native test-runtime probe output exceeded its bound.")
    if completed.returncode:
        raise ValueError("The actual pinned native prerequisite probe failed: "
                         + completed.stderr[:4000].decode("utf-8", "replace"))
    return completed.stdout


def prepare(destination):
    if platform.system() != "Linux" or platform.machine().lower() not in ("x86_64", "amd64"):
        raise ValueError("This fixed test prerequisite is for Linux x86-64 only.")
    deadline = time.monotonic()+180
    selected = Path(destination).absolute()
    if ".." in selected.parts or selected.name in ("", ".", ".."):
        raise ValueError("Select a fresh unambiguous test-runtime directory.")
    parent = directory(selected.parent)
    selected = parent / selected.name
    if selected.exists() or selected.is_symlink():
        raise FileExistsError("The test prerequisite never adopts or replaces a runtime.")
    with tempfile.TemporaryDirectory(prefix=".carr-linux-audio-", dir=parent) as temporary:
        stage = Path(temporary)
        archive = stage / "reviewed.tar.xz"
        download(archive, deadline)
        files, members, unpacked = binaries(archive, stage, deadline)
        versions = {}
        for name in ("ffmpeg", "ffprobe"):
            text = run([stage / name, "-version"], deadline).decode("utf-8", "strict")
            if VERSION_TOKEN not in text.splitlines()[0]:
                raise ValueError("The actual executable version differs from the pinned archive.")
            versions[name] = text.splitlines()[0]
        graph = stage / "actual-filter.txt"
        graph.write_text("[0:a]anull[out]\n", encoding="utf-8", newline="\n")
        output = stage / "actual.wav"
        run([stage / "ffmpeg", "-nostdin", "-hide_banner", "-v", "error",
             "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono",
             "-/filter_complex", graph, "-map", "[out]", "-t", "0.05",
             "-c:a", "pcm_s16le", "-f", "wav", output], deadline)
        with wave.open(str(output), "rb") as pcm:
            if (pcm.getnchannels(), pcm.getsampwidth(), pcm.getframerate(), pcm.getnframes()) != (1, 2, 8000, 400):
                raise ValueError("The actual file-option probe did not produce the expected bounded PCM.")
        measured = json.loads(run([stage / "ffprobe", "-v", "error", "-show_streams",
                                  "-of", "json", output], deadline))
        streams = measured.get("streams")
        if (not isinstance(streams, list) or len(streams) != 1
                or streams[0].get("codec_name") != "pcm_s16le"
                or streams[0].get("sample_rate") != "8000" or streams[0].get("channels") != 1):
            raise ValueError("The actual companion probe did not verify the generated PCM.")
        if {name: identity(stage / name) for name in files} != files:
            raise ValueError("Native test-runtime bytes changed during their actual probes.")
        # Exclusive directory creation and exclusive hard links never overwrite.
        # The stage is removed before final single-link identities are reported.
        selected.mkdir(mode=0o700)
        for name in files:
            os.link(stage / name, selected / name)
    if {name: identity(selected / name) for name in files} != files:
        raise ValueError("Published test-runtime bytes differ from the actual probed files.")
    return dict(schema=1, status="PASS", scope="LINUX_TEST_PREREQUISITE_ONLY",
        release=RELEASE, asset_id=ASSET_ID, archive_url=URL, archive_bytes=ARCHIVE_BYTES,
        archive_sha256=ARCHIVE_SHA256, directory=str(selected), files=files,
        archive_members=members, unpacked_declared_bytes=unpacked, versions=versions,
        file_filter_option="PASS", actual_pcm_frames=400, actual_ffprobe="PASS",
        windows_bundle="UNCHANGED", physical_output="NOT_RUN")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.destination), sort_keys=True))


if __name__ == "__main__":
    main()
