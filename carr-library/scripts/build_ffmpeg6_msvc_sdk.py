#!/usr/bin/env python3
"""Build a distinct, source-bound FFmpeg 6.0 MSVC SDK for PyAV 11.

This source builder neither downloads anything nor installs a model. It is not
the existing vendor-SDK qualification profile. A successful local inventory is
not a signature, a redistribution decision, or a MusicGen inference result.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import stat
import struct
import sys
import tarfile
import time

HERE = Path(__file__).resolve().parent
LOCK_PATH = HERE / "ffmpeg6-msvc-source.json"
MANIFEST = "ffmpeg6-msvc-sdk.json"
SCHEMA = "carr-ffmpeg6-msvc-sdk/1"
SOURCE_SHA256 = "57be87c22d9b49c112b6d24bc67d42508660e6b718b3db89c44e47e289137082"
SOURCE_COMMIT = "ea3d24bbe3c58b171e55fe2151fc7ffaca3ab3d2"
LIBRARIES = {"avformat": 60, "avcodec": 60, "avdevice": 60,
             "avutil": 58, "avfilter": 9, "swscale": 7, "swresample": 4}
DLLS = frozenset(f"{name}-{major}.dll" for name, major in LIBRARIES.items())
NOTICES = ("LICENSE.md", "COPYING.LGPLv2.1", "COPYING.LGPLv3",
           "COPYING.GPLv2", "COPYING.GPLv3")
MAX_FILES, MAX_BYTES = 25000, 2 * 1024**3
MAX_JSON = 4 * 1024**2
LICENSE = "LGPL version 2.1 or later"
QUALIFICATION = {"native_c_api": "PASS", "pyav": "NOT_RUN", "musicgen": "NOT_RUN",
                 "redistribution_review": "NOT_ESTABLISHED", "signature": "NONE"}
SYSTEM_DLLS = frozenset(("kernel32.dll", "advapi32.dll", "bcrypt.dll",
    "ole32.dll", "user32.dll", "ntdll.dll", "secur32.dll", "shell32.dll"))
# Everything else is disabled before these small built-in PCM/FLAC/WAV and
# resampling capabilities are selected. Product rendering still uses its own
# separately selected FFmpeg CLI; this SDK contains no command-line program.
CONFIGURE_FLAGS = (
    "--toolchain=msvc", "--arch=x86_64", "--target-os=win64",
    "--enable-shared", "--disable-static", "--disable-programs",
    "--disable-doc", "--disable-debug", "--disable-stripping",
    "--disable-autodetect", "--disable-gpl", "--disable-version3",
    "--disable-nonfree", "--disable-network", "--disable-asm",
    "--disable-x86asm", "--disable-inline-asm", "--disable-iconv",
    "--disable-zlib", "--disable-bzlib", "--disable-lzma",
    "--disable-schannel", "--disable-pthreads", "--disable-postproc",
    "--disable-everything", "--enable-avformat", "--enable-avcodec",
    "--enable-avdevice", "--enable-avutil", "--enable-avfilter",
    "--enable-swscale", "--enable-swresample", "--extra-cflags=-MT",
    "--enable-protocol=file,pipe", "--enable-demuxer=wav,flac",
    "--enable-muxer=wav,flac", "--enable-parser=flac",
    "--enable-decoder=pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,pcm_f64le,pcm_u8,flac",
    "--enable-encoder=pcm_s16le,pcm_s32le,pcm_f32le,flac",
    "--enable-filter=abuffer,abuffersink,aresample,aformat,anull,buffer,buffersink,scale,format,null",
)


def plain(path, *, directory=None):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts or str(path).startswith(("\\\\", "//")):
        raise ValueError("Use an absolute ordinary local path without traversal.")
    for name in path.parts[1:]:
        component(name)
    for item in (path, *path.parents):
        if not os.path.lexists(item):
            continue
        info = item.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("SDK paths cannot contain links or reparse points.")
        if item != path and not stat.S_ISDIR(info.st_mode):
            raise ValueError("An SDK path ancestor is not a directory.")
        if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
            raise ValueError("SDK files cannot have multiple hard links.")
    if path.exists() and directory is not None:
        if not (path.is_dir() if directory else path.is_file()):
            raise ValueError("An ordinary SDK file or directory is required.")
    return path


def component(value):
    devices = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
        f"{p}{n}" for p in ("COM", "LPT") for n in "123456789¹²³"}
    if (not value or value in (".", "..") or value.rstrip(" .") != value
            or any(ord(c) < 32 or c in '<>:"/\\|?*' for c in value)
            or value.split(".", 1)[0].rstrip(" ").upper() in devices):
        raise ValueError("An SDK member has an unsafe Windows filename.")
    value.encode("utf-8")
    return value


def relative(value):
    if not isinstance(value, str) or "\\" in value:
        raise ValueError("SDK inventory paths must use canonical relative names.")
    p = PurePosixPath(value)
    if p.is_absolute() or p.as_posix() != value or not p.parts:
        raise ValueError("SDK inventory path is not canonical.")
    for name in p.parts:
        component(name)
    return p


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate SDK JSON key.")
        result[key] = value
    return result


def read_json(path):
    data = read_bytes(path, MAX_JSON)
    return json.loads(data.decode("utf-8"), object_pairs_hook=_pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def read_bytes(path, maximum):
    path = plain(path, directory=False)
    before = path.stat()
    if before.st_size > maximum:
        raise ValueError("SDK file exceeds its finite size allowance.")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        data = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    identity = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    if (len(data) > maximum or identity(before) != identity(opened)
            or identity(opened) != identity(after) or identity(after) != identity(path.stat())):
        raise ValueError("SDK input changed during its read.")
    return data


def digest(path):
    path = plain(path, directory=False)
    before = path.stat()
    if before.st_size > MAX_BYTES:
        raise ValueError("SDK file is too large.")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        value = hashlib.file_digest(stream, "sha256").hexdigest()
        after = os.fstat(stream.fileno())
    key = lambda x: (x.st_dev, x.st_ino, x.st_size, x.st_mtime_ns, x.st_ctime_ns)
    if key(before) != key(opened) or key(opened) != key(after) or key(after) != key(path.stat()):
        raise ValueError("SDK payload changed during hashing.")
    return value


def write_json(path, value):
    data = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    with Path(path).open("xb") as stream:
        stream.write(data)


def source_lock():
    lock = read_json(LOCK_PATH)
    if (lock.get("schema") != "carr-ffmpeg6-msvc-source/1"
            or lock.get("sha256") != SOURCE_SHA256
            or lock.get("git_commit") != SOURCE_COMMIT
            or lock.get("size") != 10234012 or lock.get("archive_prefix") != "ffmpeg-6.0"):
        raise ValueError("The reviewed n6.0 source lock changed.")
    return lock


def archive_members(archive):
    """Admit the complete ordinary tar tree before creating output directories."""
    records, explicit, kinds, total = [], set(), {}, 0
    for item in archive:
        if len(records) >= 10000 or not (item.isfile() or item.isdir()):
            raise ValueError("Source archive contains a link/special member or too many entries.")
        p = relative(item.name.rstrip("/") if item.isdir() else item.name)
        if p.parts[0] != "ffmpeg-6.0":
            raise ValueError("Wrong FFmpeg source archive prefix.")
        folded = p.as_posix().casefold()
        if folded in explicit:
            raise ValueError("Source archive has duplicate/case-alias members.")
        explicit.add(folded)
        kind = "file" if item.isfile() else "directory"
        if folded in kinds and kinds[folded] != kind:
            raise ValueError("Source archive aliases a directory with a file.")
        for parent in p.parents:
            if parent == PurePosixPath("."):
                continue
            key = parent.as_posix().casefold()
            if kinds.get(key, "directory") != "directory":
                raise ValueError("Source archive nests a file below a file.")
            kinds[key] = "directory"
        kinds[folded] = kind
        total += item.size
        if item.size < 0 or total > 100 * 1024**2:
            raise ValueError("FFmpeg source expansion allowance exceeded.")
        records.append(item)
    return records, total


def inspect_source(path, *, extract_to=None):
    lock = source_lock()
    if path.stat().st_size != lock["size"] or digest(path) != lock["sha256"]:
        raise ValueError("FFmpeg source archive size or SHA256 differs from the fixed release.")
    if extract_to is not None:
        plain(extract_to)
        if os.path.lexists(extract_to):
            raise FileExistsError(extract_to)
    # Hold the exact bytes while validating/extracting; only this 10 MB pinned
    # archive is admitted, independent of tar-provided size declarations.
    import io
    payload = read_bytes(path, lock["size"])
    if hashlib.sha256(payload).hexdigest() != lock["sha256"]:
        raise ValueError("FFmpeg source changed between admission and extraction.")
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:xz") as archive:
        members, total = archive_members(archive)
        if (len(members) != lock["archive_entries"] or total != lock["expanded_bytes"]
                or sum(m.isfile() for m in members) != lock["archive_files"]):
            raise ValueError("FFmpeg source inventory differs from the reviewed release.")
        for name, row in lock["pinned_files"].items():
            data = archive.extractfile("ffmpeg-6.0/" + name).read(row["bytes"] + 1)
            if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
                raise ValueError("Pinned FFmpeg source/notice differs.")
        configure = archive.extractfile("ffmpeg-6.0/configure").read().decode("utf-8")
        if extract_to is not None:
            extract_to.mkdir(mode=0o700)
            for item in members:
                parts = PurePosixPath(item.name.rstrip("/")).parts[1:]
                if not parts:
                    continue
                target = extract_to.joinpath(*parts)
                if item.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.extractfile(item) as src, target.open("xb") as dst:
                        shutil.copyfileobj(src, dst, length=1024 * 1024)
                    target.chmod(item.mode & 0o777)
    return configure


def external_names(configure):
    lists = dict(re.findall(r'^([A-Z0-9_]+_LIST)="([^"]*)"', configure, re.MULTILINE))
    def expand(name, active=()):
        if name in active or name not in lists:
            raise ValueError("Unrecognized pinned external-library declaration.")
        result = set()
        for value in lists[name].split():
            if value.startswith("$"):
                result.update(expand(value[1:], (*active, name)))
            elif re.fullmatch(r"[a-z0-9_]+", value):
                result.add(value)
            else:
                raise ValueError("Unexpected FFmpeg library declaration.")
        return result
    result = set()
    for name in ("EXTERNAL_AUTODETECT_LIBRARY_LIST", "EXTERNAL_LIBRARY_LIST",
                 "HWACCEL_LIBRARY_LIST", "HWACCEL_AUTODETECT_LIBRARY_LIST"):
        result.update(expand(name))
    return result


def validate_configuration(config_h, config_mak, configure):
    # n6.0 emits some identical external-library defines twice (libsmbclient).
    # Preserve those valid originals while refusing conflicting declarations.
    values = {}
    for key, value in re.findall(r'^#define ([A-Z0-9_]+) ([01])$', config_h, re.MULTILINE):
        if key in values and values[key] != value:
            raise ValueError("Conflicting FFmpeg configuration definitions.")
        values[key] = value
    # Pinned n6.0 clears ARCH_LIST when --disable-asm selects the plain-C paths.
    # These optimization macros do not attest pointer width. The fixed x64
    # compiler and every generated DLL's PE32+/0x8664 header establish the target.
    required = {"CONFIG_" + x.upper(): "1" for x in LIBRARIES}
    required.update(CONFIG_SHARED="1", CONFIG_STATIC="0", CONFIG_GPL="0",
        CONFIG_NONFREE="0", CONFIG_VERSION3="0", CONFIG_NETWORK="0",
        CONFIG_POSTPROC="0", CONFIG_FFMPEG="0", CONFIG_FFPROBE="0",
        CONFIG_FFPLAY="0", CONFIG_DOC="0", CONFIG_AUTODETECT="0",
        HAVE_X86ASM="0", HAVE_INLINE_ASM="0",
        ARCH_X86="0", ARCH_X86_32="0", ARCH_X86_64="0")
    for key, value in required.items():
        if values.get(key) != value:
            raise ValueError("FFmpeg configuration violates the fixed core SDK: " + key)
    for name in external_names(configure):
        if values.get("CONFIG_" + name.upper()) != "0":
            raise ValueError("FFmpeg external/hardware library is not explicitly disabled: " + name)
    if re.findall(r"^CC=(.*)$", config_mak, re.MULTILINE) != ["cl.exe"]:
        raise ValueError("The SDK was not configured for the MSVC compiler.")
    return {key: values[key] for key in sorted(required)}


def dependent_dlls(text):
    """Parse the complete dumpbin /DEPENDENTS section, failing on unknown rows."""
    marker = "Image has the following dependencies:"
    if text.count(marker) != 1:
        raise ValueError("No unique English dumpbin dependency inventory.")
    section = text.split(marker, 1)[1]
    if "Summary" not in section:
        raise ValueError("Truncated dumpbin dependency inventory.")
    lines = [line.strip().lower() for line in section.split("Summary", 1)[0].splitlines() if line.strip()]
    if not lines or any(not re.fullmatch(r"[a-z0-9_.-]+\.dll", line) for line in lines):
        raise ValueError("Unexpected dumpbin dependency row.")
    if len(lines) != len(set(lines)) or set(lines) - DLLS - SYSTEM_DLLS:
        raise ValueError("SDK imports an unreviewed DLL (including dynamic CRT/MinGW runtimes).")
    return sorted(lines)


def pe_x64(path):
    data = read_bytes(path, 128 * 1024**2)
    if len(data) < 64 or data[:2] != b"MZ":
        raise ValueError("A native library is not a PE file.")
    offset = struct.unpack_from("<I", data, 60)[0]
    if (offset + 26 > len(data) or data[offset:offset + 4] != b"PE\0\0"
            or struct.unpack_from("<H", data, offset + 4)[0] != 0x8664
            or not struct.unpack_from("<H", data, offset + 22)[0] & 0x2000
            or struct.unpack_from("<H", data, offset + 24)[0] != 0x20B):
        raise ValueError("SDK libraries must be native x64 PE32+ DLLs.")


def inventory(root):
    plain(root, directory=True)
    result, folded, count, total = {}, set(), 0, 0
    pending = [root]
    while pending:
        for item in sorted(pending.pop().iterdir()):
            plain(item)
            name = item.relative_to(root).as_posix()
            relative(name)
            key = name.casefold()
            if key in folded:
                raise ValueError("SDK payload contains a Windows path alias.")
            folded.add(key)
            count += 1
            if count > MAX_FILES:
                raise ValueError("SDK inventory has too many entries.")
            if item.is_dir():
                pending.append(item)
            elif item.is_file():
                if name == MANIFEST:
                    continue
                size = item.stat().st_size
                total += size
                if total > MAX_BYTES:
                    raise ValueError("SDK payload exceeds its disk allowance.")
                result[name] = {"bytes": size, "sha256": digest(item)}
            else:
                raise ValueError("SDK payload contains a special entry.")
    return dict(sorted(result.items()))


def verify_sdk(path, *, expected_manifest_sha256=None):
    """Read-only consumer admission; returns (ordinary SDK path, exact manifest).

    Callers may bind a previously reviewed receipt hash. This does not establish
    the trust of an unknown builder or attest a future use of mutable files.
    """
    root = plain(Path(path), directory=True)
    manifest_path = root / MANIFEST
    if expected_manifest_sha256 is not None and digest(manifest_path) != expected_manifest_sha256:
        raise ValueError("SDK manifest differs from the selected build receipt.")
    report = read_json(manifest_path)
    keys = {"schema", "source", "builder", "configure", "libraries", "inventory", "qualification"}
    if not isinstance(report, dict) or set(report) != keys or report["schema"] != SCHEMA:
        raise ValueError("Unknown SDK manifest shape.")
    lock = source_lock()
    if report["source"] != {key: lock[key] for key in ("version", "url", "size", "sha256", "git_commit")}:
        raise ValueError("SDK source binding differs from the reviewed n6.0 archive.")
    if report["configure"]["flags"] != list(CONFIGURE_FLAGS):
        raise ValueError("SDK configure flags changed.")
    if report["qualification"] != QUALIFICATION:
        raise ValueError("SDK receipt overstates its native-library-only scope.")
    prefix = report["configure"]["prefix"]
    if not isinstance(prefix, str) or not prefix.startswith("/") or "\0" in prefix:
        raise ValueError("SDK recorded configure prefix is invalid.")
    actual = inventory(root)
    if report["inventory"] != actual:
        raise ValueError("SDK complete inventory has missing, changed or unlisted files.")
    if {p.name for p in (root / "bin").iterdir()} != DLLS:
        raise ValueError("SDK bin directory must contain exactly seven reviewed DLLs.")
    if {p.name for p in (root / "lib").iterdir()} != {n + ".lib" for n in LIBRARIES}:
        raise ValueError("SDK import-library directory differs from the seven-library contract.")
    configure = inspect_source(root / "source" / "ffmpeg-6.0.tar.xz")
    config = read_bytes(root / "provenance/config.h", MAX_JSON).decode("utf-8")
    mak = read_bytes(root / "provenance/config.mak", MAX_JSON).decode("utf-8")
    validate_configuration(config, mak, configure)
    for name in NOTICES:
        if actual.get("notices/" + name) != {k: lock["pinned_files"][name][k] for k in ("bytes", "sha256")}:
            raise ValueError("Original FFmpeg notice bytes are missing or changed.")
    copied_lock = read_json(root / "provenance/source-lock.json")
    if copied_lock != lock:
        raise ValueError("SDK source-lock copy changed.")
    builder = report["builder"]
    if (set(builder) != {"source_commit", "source_tree", "script_sha256", "tools", "cpu_count", "commands"}
            or not re.fullmatch(r"[0-9a-f]{40}", builder["source_commit"])
            or not re.fullmatch(r"[0-9a-f]{40}", builder["source_tree"])
            or builder["script_sha256"] != digest(HERE / "build_ffmpeg6_msvc_sdk.py")
            or type(builder["cpu_count"]) is not int or not 1 <= builder["cpu_count"] <= 2
            or not builder["tools"] or not builder["commands"]):
        raise ValueError("SDK builder identity or bounded compilation provenance changed.")
    if set(report["libraries"]) != set(LIBRARIES):
        raise ValueError("SDK native library observations are incomplete.")
    expected_configuration = ["--prefix=" + prefix, *CONFIGURE_FLAGS]
    for name, major in LIBRARIES.items():
        row = report["libraries"][name]
        dll = root / "bin" / f"{name}-{major}.dll"
        pe_x64(dll)
        if (set(row) != {"version", "license", "configuration", "dependencies", "sha256"}
                or type(row["version"]) is not int or row["version"] >> 16 != major
                or row["license"] != LICENSE
                or shlex.split(row["configuration"]) != expected_configuration
                or row["sha256"] != actual[dll.relative_to(root).as_posix()]["sha256"]):
            raise ValueError("SDK native C-API/version/license/configuration binding changed.")
        raw = read_bytes(root / "provenance" / f"{name}-dependencies.txt", MAX_JSON).decode("utf-8")
        if dependent_dlls(raw) != row["dependencies"]:
            raise ValueError("SDK native dependency observation changed.")
        if not any(p.startswith(f"include/lib{name}/") for p in actual):
            raise ValueError("SDK public headers are missing.")
    return root, report


def native_observations(root):
    """Run only inside the short-lived owned Windows verifier process."""
    if sys.platform != "win32":
        raise RuntimeError("Native SDK inspection requires Windows.")
    root = plain(root, directory=True)
    rows = {}
    with os.add_dll_directory(str(root / "bin")):
        for name, major in LIBRARIES.items():
            dll = root / "bin" / f"{name}-{major}.dll"
            pe_x64(dll)
            library = ctypes.CDLL(str(dll), winmode=0x900)
            version = getattr(library, name + "_version")
            version.argtypes, version.restype = [], ctypes.c_uint
            row = {"version": version()}
            for field in ("license", "configuration"):
                function = getattr(library, name + "_" + field)
                function.argtypes, function.restype = [], ctypes.c_char_p
                row[field] = function().decode("utf-8", errors="strict")
            rows[name] = row
    return rows


@contextmanager
def bounded_affinity():
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
    kernel.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    process, system = ctypes.c_size_t(), ctypes.c_size_t()
    handle = kernel.GetCurrentProcess()
    if not kernel.GetProcessAffinityMask(handle, ctypes.byref(process), ctypes.byref(system)):
        raise ctypes.WinError(ctypes.get_last_error())
    selected = [1 << bit for bit in range(ctypes.sizeof(ctypes.c_size_t) * 8) if process.value & (1 << bit)][:2]
    if not selected or not kernel.SetProcessAffinityMask(handle, sum(selected)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield len(selected)
    finally:
        if not kernel.SetProcessAffinityMask(handle, process.value):
            raise ctypes.WinError(ctypes.get_last_error())


def toolchain(msys2):
    msys2 = plain(msys2, directory=True)
    vc = plain(Path(os.environ.get("VCToolsInstallDir", "")), directory=True)
    compiler = vc / "bin/Hostx64/x64"
    tools = {n: compiler / (n + ".exe") for n in ("cl", "link", "lib", "dumpbin")}
    tools.update({n: msys2 / "usr/bin" / (n + ".exe") for n in ("bash", "make", "cygpath")})
    for name, path in tools.items():
        if not plain(path, directory=False).is_file():
            raise ValueError("Required existing MSVC/MSYS2 tool is missing: " + name)
    if os.environ.get("VSCMD_ARG_TGT_ARCH", "").lower() != "x64":
        raise ValueError("Enter the existing x64 MSVC developer environment first.")
    env = dict(os.environ)
    for name in tuple(env):
        if name.upper() in {"CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS", "CL", "_CL_", "LINK", "_LINK_",
                "MAKEFLAGS", "MFLAGS", "BASH_ENV", "ENV", "CDPATH", "PYTHONPATH", "PYTHONHOME",
                "PKG_CONFIG_PATH", "PKG_CONFIG_LIBDIR", "PKG_CONFIG_SYSROOT_DIR", "FFREPORT"}:
            del env[name]
    env.update(PATH=os.pathsep.join((str(compiler), str(msys2 / "usr/bin"), env.get("PATH", ""))),
        VSLANG="1033", LC_ALL="C", LANG="C", MSYSTEM="MSYS", CHERE_INVOKING="1",
        OMP_NUM_THREADS="2", OMP_THREAD_LIMIT="2", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    return tools, env


def build(args):
    if sys.platform != "win32" or struct.calcsize("P") != 8:
        raise RuntimeError("This source builder requires native Windows x64; no cross-build is inferred.")
    if not re.fullmatch(r"[0-9a-f]{40}", args.source_commit):
        raise ValueError("Supply the exact first-party Git commit.")
    source = plain(HERE.parent.parent, directory=True)
    work, output = plain(args.work), plain(args.output)
    for selected in (work, output):
        if os.path.lexists(selected) or not plain(selected.parent, directory=True).is_dir():
            raise ValueError("Use fresh SDK/build directories with existing ordinary parents.")
        if selected.is_relative_to(source) or source.is_relative_to(selected):
            raise ValueError("Keep the SDK and its build files outside the source checkout.")
    if work.is_relative_to(output) or output.is_relative_to(work) or work.drive.casefold() != output.drive.casefold():
        raise ValueError("SDK and build directories must be disjoint and on the same local volume.")
    archive = plain(args.source_archive, directory=False)
    configure = inspect_source(archive)
    tools, environment = toolchain(args.msys2_root)
    # This is explicitly a source builder; production/installed gates never
    # inherit this bootstrap. All children use the existing owned process tree.
    sys.path.insert(0, str(source / "carr-library/src"))
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    work.mkdir(mode=0o700)
    logs = work / "logs"
    logs.mkdir()
    commands = []
    deadline = time.monotonic() + 1800
    def run(argv, label, *, cwd=work, accepted=(0,), maximum=600):
        remaining = min(maximum, deadline - time.monotonic())
        if remaining < 0.05:
            raise TimeoutError("FFmpeg SDK total 30-minute build allowance expired.")
        result = run_process([str(x) for x in argv], cwd=str(cwd), env=environment,
            budget=AudioBudget(timeout=remaining, max_log_bytes=16 * 1024**2,
                max_output_bytes=MAX_BYTES, reserve_disk_bytes=128 * 1024**2,
                max_staging_files=MAX_FILES), watch=(work,), owned_tree=True, allow_failure=True)
        (logs / (label + ".stdout.txt")).write_bytes(result.stdout)
        (logs / (label + ".stderr.txt")).write_bytes(result.stderr)
        commands.append({"argv": [str(x) for x in argv], "cwd": str(cwd),
                         "returncode": result.returncode, "seconds": result.elapsed})
        if result.returncode not in accepted:
            raise RuntimeError(f"SDK build step {label} exited {result.returncode}; owned logs retained.")
        return result.stdout.decode("utf-8", errors="replace") + result.stderr.decode("utf-8", errors="replace")
    git = shutil.which("git.exe", path=environment["PATH"])
    if not git:
        raise ValueError("An existing Git executable is required for exact source identity.")
    head = run((git, "rev-parse", "HEAD"), "source-head", cwd=source).strip()
    if head != args.source_commit or run((git, "status", "--porcelain", "--untracked-files=no"), "source-clean", cwd=source).strip():
        raise ValueError("The source builder must run from the exact clean committed checkout.")
    tree = run((git, "rev-parse", "HEAD^{tree}"), "source-tree", cwd=source).strip()
    extracted, build_dir, stage = work / "source", work / "build", work / "sdk"
    inspect_source(archive, extract_to=extracted)
    build_dir.mkdir()
    stage.mkdir()
    tools_report = {name: {"path": str(path), "sha256": digest(path)} for name, path in tools.items()}
    tools_report["environment"] = {key: os.environ.get(key) for key in (
        "VCToolsVersion", "VisualStudioVersion", "WindowsSDKVersion", "VSCMD_ARG_TGT_ARCH")}
    with bounded_affinity() as cpus:
        compiler_version = run((tools["cl"], "/Bv"), "compiler-version", accepted=(0, 2))
        if "Compiler Version" not in compiler_version or "for x64" not in compiler_version:
            raise ValueError("The actual compiler did not report the x64 MSVC identity.")
        tools_report["cl"]["version"] = compiler_version
        for name in ("bash", "make", "cygpath"):
            tools_report[name]["version"] = run((tools[name], "--version"), name + "-version")
        to_unix = lambda path, label: run((tools["cygpath"], "-u", str(path)), label).strip()
        prefix = to_unix(stage, "sdk-prefix")
        source_script = to_unix(extracted / "configure", "configure-path")
        run((tools["bash"], "--noprofile", "--norc", source_script,
             "--prefix=" + prefix, *CONFIGURE_FLAGS), "configure", cwd=build_dir)
        config_h = read_bytes(build_dir / "config.h", MAX_JSON).decode("utf-8")
        config_mak = read_bytes(build_dir / "ffbuild/config.mak", MAX_JSON).decode("utf-8")
        # Preserve original bounded configuration bytes even when admission fails.
        for filename, text in (("config.h", config_h), ("config.mak", config_mak)):
            (logs / ("configure-" + filename + ".txt")).write_bytes(text.encode("utf-8"))
        validate_configuration(config_h, config_mak, configure)
        run((tools["make"], f"-j{cpus}"), "compile", cwd=build_dir, maximum=1200)
        run((tools["make"], "install"), "install", cwd=build_dir)
        lib = stage / "lib"
        lib.mkdir(exist_ok=True)
        for name in LIBRARIES:
            original = stage / "bin" / (name + ".lib")
            plain(original, directory=False)
            original.rename(lib / original.name)
        # pkg-config text is not part of PyAV's fixed Windows SDK interface.
        # Preserve it under provenance, rather than placing extra files in lib.
        provenance = stage / "provenance"
        provenance.mkdir()
        if (lib / "pkgconfig").exists():
            (lib / "pkgconfig").rename(provenance / "pkgconfig")
        exports = provenance / "exports"
        exports.mkdir()
        for name, major in LIBRARIES.items():
            original = lib / f"{name}-{major}.def"
            plain(original, directory=False)
            original.rename(exports / original.name)
        native_raw = run((sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                          "--inspect-native", str(stage)), "native-api")
        native = json.loads(native_raw, object_pairs_hook=_pairs)
        for name, major in LIBRARIES.items():
            dll = stage / "bin" / f"{name}-{major}.dll"
            raw = run((tools["dumpbin"], "/NOLOGO", "/DEPENDENTS", str(dll)), name + "-dependencies")
            (provenance / f"{name}-dependencies.txt").write_text(raw, encoding="utf-8", newline="\n")
            native[name].update(dependencies=dependent_dlls(raw), sha256=digest(dll))
    if (run((git, "rev-parse", "HEAD"), "source-head-after", cwd=source).strip() != head
            or run((git, "status", "--porcelain", "--untracked-files=no"), "source-clean-after", cwd=source).strip()):
        raise ValueError("The exact first-party source checkout changed during the build.")
    for name, path in tools.items():
        if digest(path) != tools_report[name]["sha256"]:
            raise ValueError("A selected native build tool changed during compilation.")
    for filename, text in (("config.h", config_h), ("config.mak", config_mak)):
        (provenance / filename).write_text(text, encoding="utf-8", newline="\n")
    shutil.copyfile(build_dir / "ffbuild/config.log", provenance / "configure.log")
    shutil.copyfile(LOCK_PATH, provenance / "source-lock.json")
    shutil.copytree(logs, provenance / "logs")
    (stage / "source").mkdir()
    shutil.copyfile(archive, stage / "source/ffmpeg-6.0.tar.xz")
    (stage / "notices").mkdir()
    for name in NOTICES:
        shutil.copyfile(extracted / name, stage / "notices" / name)
    lock = source_lock()
    report = {"schema": SCHEMA,
        "source": {key: lock[key] for key in ("version", "url", "size", "sha256", "git_commit")},
        "builder": {"source_commit": head, "source_tree": tree,
            "script_sha256": digest(Path(__file__).resolve()), "tools": tools_report,
            "cpu_count": cpus, "commands": commands},
        "configure": {"flags": list(CONFIGURE_FLAGS), "prefix": prefix},
        "libraries": native, "inventory": inventory(stage),
        "qualification": dict(QUALIFICATION)}
    write_json(stage / MANIFEST, report)
    verify_sdk(stage)
    if os.path.lexists(output):
        raise FileExistsError(output)
    stage.rename(output)  # Windows rename refuses an existing destination.
    verify_sdk(output)
    return {"status": "PASS", "sdk": str(output), "manifest_sha256": digest(output / MANIFEST),
            "source_commit": head, "source_sha256": SOURCE_SHA256, "libraries": sorted(LIBRARIES),
            "pyav": "NOT_RUN", "musicgen": "NOT_RUN", "redistribution_review": "NOT_ESTABLISHED"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-archive", type=Path)
    parser.add_argument("--source-commit")
    parser.add_argument("--msys2-root", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify-sdk", type=Path)
    parser.add_argument("--inspect-native", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.inspect_native is not None:
        result = native_observations(args.inspect_native)
    elif args.verify_sdk is not None:
        root, report = verify_sdk(args.verify_sdk)
        result = {"status": "PASS", "sdk": str(root), "manifest_sha256": digest(root / MANIFEST),
                  "source_commit": report["builder"]["source_commit"]}
    else:
        if any(getattr(args, name) is None for name in ("source_archive", "source_commit", "msys2_root", "work", "output")):
            parser.error("Build requires explicit source archive/commit, MSYS2 root and two fresh output paths.")
        result = build(args)
    print(json.dumps(result, sort_keys=True, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
