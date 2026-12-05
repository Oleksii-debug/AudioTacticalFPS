"""Build and exercise the actual public current-core Inno lifecycle.

Only public4fbf source and its existing base18/PBS/launcher/Inno authorities
enter this job. The same complete native smoke, with observer-only stage markers,
owns real install, repair, uninstall, launcher/lease checks and synthetic user data.
This is PUBLIC_CORE_ONLY, not the private21 delivery or full18 native proof.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
from hashlib import sha1, sha256
import importlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import sys
from time import get_clock_info, monotonic_ns
import types
from uuid import uuid4

PRODUCT = "4fbf6ead8c7d9d531e9a4fb5b91c88fef5732525"
PRODUCT_TREE = "a35cc0a0b54092396bd28f4dd2815b5a8451c625"
BRANCH = "verification/current-public-core-inno-observer-trace-20261205"
SCOPE = "PUBLIC_CURRENT_CORE_INNO_LIFECYCLE_ONLY_NOT_PRIVATE21_OR_FULL18"
PROBE_SCOPE = "SAME_COMPLETE_NATIVE_PROBE_WITH_OBSERVER_ONLY_INSTRUMENTATION"
TRACE_PROBE_PATH = "carr-library/scripts/windows_standard_installer_smoke_trace.py"
TRACE_PROBE = dict(bytes=21942,
    git_blob="4075580b6d13a41c371a73a41c1ec75c2febe51d",
    sha256="32dd3922c2e2a7a9cbd1f6939ff31c9a9613a8ea9e8bbb8a48fb75631d42e151")
TOTAL_SECONDS = 4500
RETENTION_SECONDS = 120
PREPARATION_SECONDS = 1800
MAX_FILE = 16 * 1024**2
MAX_TEXT = 32 * 1024**2
CHUNK = 6144
MAX_FRAME = 16384
SOURCE_COUNT = 3626
SOURCE_BYTES = 61884496
INPUTS = {
    "scripts/ci_check.py": {
        "git_blob": "67fe07711fbac9685945ef806ec3abab2b3bad39",
        "bytes": 30847
    },
    "src/carr_library/audio/capture_process.py": {
        "git_blob": "08e8d3dcb4bcbaabbd29edae96ba1940fdc1c0b3",
        "bytes": 20954
    },
    "src/carr_library/audio/capture_types.py": {
        "git_blob": "a94b63e644f800b80b0cb507d52377c8416052bb",
        "bytes": 3069
    },
    "src/carr_library/audio/cleanup.py": {
        "git_blob": "6fff2a942e87792341d556002a0837ceaeba3f8d",
        "bytes": 4605
    },
    "src/carr_library/audio/windows_job.py": {
        "git_blob": "64953a31f6949c9f85ff5a2c6426f6126715e473",
        "bytes": 22256
    },
    "packaging/setup_local_native.py": {
        "git_blob": "3de555288b2b1f4e64d492fc12c8e43b9726035f",
        "bytes": 36217
    },
    "packaging/build_windows_bundle.py": {
        "git_blob": "f2fc3c26becc988e26aa70889597f3f6ba851796",
        "bytes": 53852
    },
    "packaging/install_windows.py": {
        "git_blob": "cf4c47db526c68b820ea7630cb9ecaa3b55db9f8",
        "bytes": 25222
    },
    "packaging/source_wheel.py": {
        "git_blob": "8e74ae23a7f299824dcee67c326580738be98651",
        "bytes": 14980
    },
    "packaging/windows-cp311.lock": {
        "git_blob": "70203838a49053d37fb3f3edc79bcdf223a40f4b",
        "bytes": 34447
    },
    "packaging/windows-sbom.cdx.json": {
        "git_blob": "03aa5cd9b98e8c0e45c885d33d59bb6e7e6447bd",
        "bytes": 15899
    },
    "packaging/windows-sync-test-cp311.lock": {
        "git_blob": "e3f6eda5976e867abe7267c04e0b867b1fd16f7a",
        "bytes": 961
    },
    "packaging/windows-python.json": {
        "git_blob": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
        "bytes": 822
    },
    "packaging/native-launcher/build_launcher.py": {
        "git_blob": "beb1c95f9ec999be261bda1c38593a4f849525d0",
        "bytes": 5511
    },
    "packaging/native-launcher/toolchain.lock.json": {
        "git_blob": "75e7cc434ef2a50ab3f08fd1d0ab1a5b9eaedf91",
        "bytes": 591
    },
    "packaging/native-launcher/probe_pe.py": {
        "git_blob": "ca389c5a6289b7ad0e6e76c0f3330d6099402a8e",
        "bytes": 8619
    },
    "packaging/windows_installer/build_setup.py": {
        "git_blob": "bbeae9df9bbb052be08ff0ad97655d480980ee54",
        "bytes": 9331
    },
    "packaging/windows_installer/setup.iss.in": {
        "git_blob": "c83baa773fc457ba5c6f8bf6d9d53b1e84a143cf",
        "bytes": 14571
    },
    "packaging/windows_installer/prepare_inno.ps1": {
        "git_blob": "8222437089386c87599299d45bf4ea2ce84f2db9",
        "bytes": 1905
    },
    "packaging/windows_installer/toolchain.lock.json": {
        "git_blob": "5092ad9c032b5b497f00b841295263a997534f9c",
        "bytes": 478
    },
    "packaging/windows_installer/maintenance.py": {
        "git_blob": "3bd7ea6138102ef68d6bfb03779b1c7b2ed9cd90",
        "bytes": 39844
    },
    "scripts/windows_standard_installer_smoke.py": {
        "git_blob": "f7ad5d260eb4c30809cbcb536094c13cc7b4c023",
        "bytes": 20747
    }
}
COMMANDS = {
    "control-before": 30,
    "product-before": 30,
    "product-status-before": 30,
    "control-status-before": 30,
    "product-tree": 30,
    "tools": 600,
    "dependencies": 900,
    "application": 300,
    "zig": 600,
    "launcher": 660,
    "inno": 600,
    "bundle": 600,
    "prerequisite": 180,
    "compile": 960,
    "lifecycle": 1620,
    "product-status-after": 30,
    "control-status-after": 30,
    "product-after": 30,
    "control-after": 30
}
PROBE_NAMES = ("busy-repair-process.log", "busy-repair.log", "busy-uninstall-process.log", "busy-uninstall.log", "create-library.log", "foreign-shortcut-process.log", "foreign-shortcut.log", "inspect-shortcuts.ps1", "install-process.log", "install.log", "installed-native-check.log", "installed-native-self-test.log", "modified-uninstall-process.log", "modified-uninstall.log", "native-prelaunch-refused.log", "repair-process.log", "repair.log", "repaired-native-check.log", "result.json", "shortcuts-process.log", "shortcuts.json", "uninstall-process.log", "uninstall-residual.json", "uninstall.log",)
BUNDLE_TEXT = ("bundle-manifest.json", "application-source.json", "install.lock",
               "runtime-sbom.cdx.json", "python-provenance.json", "native-launcher-build.json")
ORIGINALS = tuple(label + "/" + stream + ".log"
    for label in COMMANDS for stream in ("stdout", "stderr")) + tuple(
        "lifecycle/" + name for name in PROBE_NAMES) + tuple("bundle/" + name for name in BUNDLE_TEXT) + (
        "before.json", "after.json", "result.json", "controller.json",
        "setup-build.json", "toolchain-receipt.json", "launcher-build.json")
OPTIONAL_ORIGINALS = frozenset(("lifecycle/uninstall-residual.json",))

def require(value, message):
    if not value:
        raise ValueError(message)


def keep(first, later, label):
    if first is None:
        return later
    if first is not later:
        try:
            first.add_note(label + ": " + type(later).__name__)
        except BaseException:
            pass
    return first


def error_record(error):
    if error is None:
        return None
    try:
        message = str(error)[:2048]
    except BaseException:
        message = "Original exception text unavailable."
    return dict(type=type(error).__name__, message=message)


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def fingerprint(raw):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest(), git_blob=blob(raw))


def packed(value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")
    require(len(raw) <= MAX_FILE, "The diagnostic JSON exceeds its fixed bound.")
    return raw


def unique(pairs):
    value = {}
    for key, row in pairs:
        require(key not in value, "Duplicate diagnostic JSON key.")
        value[key] = row
    return value


def decode(raw):
    return json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


def clock_domain():
    value = get_clock_info("monotonic")
    require(value.monotonic and not value.adjustable, "A shared monotonic clock is required.")
    return dict(implementation=value.implementation, resolution=value.resolution,
                monotonic=value.monotonic, adjustable=value.adjustable)


class Window:
    def __init__(self, start=None, deadline=None):
        now = monotonic_ns()
        self.start = now if start is None else start
        self.deadline = self.start + TOTAL_SECONDS * 10**9 if deadline is None else deadline
        require(type(self.start) is int and type(self.deadline) is int
                and self.deadline - self.start == TOTAL_SECONDS * 10**9
                and self.start <= now < self.deadline, "The original4500-second window is required.")

    def check(self):
        if monotonic_ns() >= self.deadline:
            raise TimeoutError("The original4500-second core lifecycle window expired.")

    def remaining(self, reserve=0):
        self.check()
        value = (self.deadline - monotonic_ns()) / 10**9 - reserve
        require(value > 0, "No original time remains for this fixed phase.")
        return value

    def receipt(self):
        return dict(start_ns=self.start, deadline_ns=self.deadline,
                    maximum_seconds=TOTAL_SECONDS, observed_ns=monotonic_ns())


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns)


def cross_stamp(info):
    # CPython3.11 Windows path stat adds suffix execute bits; fd stat does not.
    # Same-API lifetime comparisons below retain every original mode bit.
    value = list(stamp(info))
    value[2] &= ~0o111
    return tuple(value)


def ordinary(path, *, directory=False):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path,
            "Use an existing canonical absolute path.")
    for part in (path, *path.parents):
        value = part.lstat()
        require(not stat.S_ISLNK(value.st_mode)
                and not getattr(value, "st_file_attributes", 0) & 0x400,
                "Links and reparse points are not admitted.")
    value = path.lstat()
    require(stat.S_ISDIR(value.st_mode) if directory else stat.S_ISREG(value.st_mode),
            "The admitted path changed its ordinary type.")
    return value


def read(path, window, maximum=MAX_FILE):
    window.check()
    before = ordinary(path)
    require(0 <= before.st_size <= maximum, "The complete original exceeds its bound.")
    stream, first, raw = None, None, None
    try:
        stream = Path(path).open("rb")
        opened = os.fstat(stream.fileno())
        require(stat.S_ISREG(opened.st_mode) and cross_stamp(opened) == cross_stamp(before),
                "Original changed during open.")
        chunks, total = [], 0
        while True:
            window.check()
            part = stream.read(min(65536, maximum + 1 - total))
            window.check()
            if not part:
                break
            chunks.append(part)
            total += len(part)
            require(total <= maximum, "The original grew past its bound.")
        raw = b"".join(chunks)
        require(len(raw) == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(opened),
                "The descriptor changed during the complete read.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Original reader close")
        try:
            require(stamp(ordinary(path)) == stamp(before), "The original changed after reader close.")
            window.check()
        except BaseException as error:
            first = keep(first, error, "Original after-close identity and deadline")
    if first is not None:
        raise first
    return raw


def write_new(path, raw, window):
    require(type(raw) is bytes and len(raw) <= MAX_FILE, "Only bounded original bytes are written.")
    window.check()
    ordinary(Path(path).parent, directory=True)
    stream, first = None, None
    try:
        stream = Path(path).open("xb")
        require(stream.write(raw) == len(raw), "The exact original write was short.")
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Original writer close")
        try:
            window.check()
        except BaseException as error:
            first = keep(first, error, "Original writer deadline")
    if first is not None:
        raise first
    require(read(path, window) == raw, "The closed original readback differs.")


def save(path, value, window):
    write_new(path, packed(value), window)


def source_snapshot(product, window):
    rows = {}
    for relative, pin in INPUTS.items():
        raw = read(product / relative, window, pin["bytes"])
        require(len(raw) == pin["bytes"] and blob(raw) == pin["git_blob"],
                "A fixed product source changed: " + relative)
        rows[relative] = fingerprint(raw)
    return rows


def trace_probe_identity(control, window):
    raw = read(control / TRACE_PROBE_PATH, window, TRACE_PROBE["bytes"])
    require(fingerprint(raw) == TRACE_PROBE,
            "The complete control-owned observer probe differs from its exact source.")
    return dict(scope=PROBE_SCOPE, path=TRACE_PROBE_PATH,
        baseline=dict(path="scripts/windows_standard_installer_smoke.py",
                      **INPUTS["scripts/windows_standard_installer_smoke.py"]),
        **fingerprint(raw))


@contextmanager
def module(path, expected, window):
    raw = read(path, window, 128 * 1024)
    require(blob(raw) == expected, "The exact admitted source module changed.")
    name = "_public_core_inno_" + uuid4().hex
    require(name not in sys.modules, "The fresh source namespace is occupied.")
    value = types.ModuleType(name)
    value.__file__, value.__package__ = str(path), ""
    sys.modules[name] = value
    first = None
    try:
        exec(compile(raw, str(path), "exec", dont_inherit=True), value.__dict__)
        yield value
    except BaseException as error:
        first = error
    finally:
        try:
            require(sys.modules.get(name) is value, "The source namespace was replaced.")
            del sys.modules[name]
        except BaseException as error:
            first = keep(first, error, "Source namespace close")
        try:
            require(read(path, window, 128 * 1024) == raw, "The source changed after use.")
            window.check()
        except BaseException as error:
            first = keep(first, error, "Source after-close admission")
    if first is not None:
        raise first


@contextmanager
def ci_scope(product, window):
    directory = (product / "src/carr_library/audio").resolve(strict=True)
    leaves = ("capture_process", "capture_types", "cleanup", "windows_job")
    entries = list(directory.iterdir())
    require(len(entries) <= 1024, "The private owner source directory exceeds its fixed bound.")
    for entry in entries:
        key = entry.name.casefold()
        require(key != "__pycache__" and not any(
                key == leaf or (key.startswith(leaf + ".") and key != leaf + ".py")
                for leaf in leaves),
                "An alternate owner package, extension or bytecode source is not admitted.")
    name = "_carr_required_process_" + sha256(os.fsencode(directory)).hexdigest()[:20]
    require(not any(key == name or key.startswith(name + ".") for key in sys.modules),
            "The actual CI owner's namespace is already occupied.")
    held, first = {}, None
    with module(product / "scripts/ci_check.py", INPUTS["scripts/ci_check.py"]["git_blob"], window) as ci:
        try:
            require(ci.SUITE_TIMEOUT_SECONDS == 600 and ci.PROCESS_LOG_LIMIT_BYTES == 16 * 1024**2,
                    "The original CI owner and its limits changed.")
            ci._process_owner()
            for leaf in ("capture_process", "capture_types", "cleanup", "windows_job"):
                value = importlib.import_module(name + "." + leaf)
                require(Path(value.__file__).resolve(strict=True) == directory / (leaf + ".py"),
                        "The CI owner imported a foreign source.")
            held = {key: value for key, value in sys.modules.items()
                    if key == name or key.startswith(name + ".")}
            require(set(held) == {name, *(name + "." + leaf for leaf in
                    ("capture_process", "capture_types", "cleanup", "windows_job"))},
                    "The CI owner namespace contains an undeclared module.")
            source_snapshot(product, window)
            yield ci
        except BaseException as error:
            first = error
        finally:
            if held:
                try:
                    current = {key: value for key, value in sys.modules.items()
                               if key == name or key.startswith(name + ".")}
                    require(current == held, "The actual CI owner namespace changed.")
                except BaseException as error:
                    first = keep(first, error, "CI owner final namespace")
                for key, value in reversed(tuple(held.items())):
                    try:
                        require(sys.modules.get(key) is value, "A foreign namespace must remain untouched.")
                        del sys.modules[key]
                    except BaseException as error:
                        first = keep(first, error, "CI owner namespace close")
            try:
                source_snapshot(product, window)
                window.check()
            except BaseException as error:
                first = keep(first, error, "CI owner source and original window")
        if first is not None:
            raise first


@contextmanager
def relay_files(directory):
    """Retain the exact existing owner's post-settlement relay, without wrapping its APIs."""
    streams, saved, first = [], [], None
    try:
        sys.stdout.flush()
        sys.stderr.flush()
        for descriptor, name in ((1, "stdout.log"), (2, "stderr.log")):
            stream = (directory / name).open("xb")
            streams.append(stream)
            saved.append((descriptor, os.dup(descriptor)))
            os.dup2(stream.fileno(), descriptor)
        yield
    except BaseException as error:
        first = error
    finally:
        for target, previous in reversed(saved):
            try:
                os.dup2(previous, target)
            except BaseException as error:
                first = keep(first, error, "Original relay descriptor restoration")
            try:
                os.close(previous)
            except BaseException as error:
                first = keep(first, error, "Original relay descriptor close")
        for stream in reversed(streams):
            try:
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException as error:
                first = keep(first, error, "Original relay flush")
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Original relay file close")
    if first is not None:
        raise first


def environment(work, product):
    allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE",
               "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "PROCESSOR_IDENTIFIER",
               "OS", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH",
               "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "USERNAME", "USERDOMAIN"}
    value = {key: item for key, item in os.environ.items() if key.upper() in allowed}
    value.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONUNBUFFERED="1",
                 PYTHONNOUSERSITE="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                 GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
                 PIP_CONFIG_FILE=os.devnull, PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1",
                 PIP_NO_CACHE_DIR="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                 HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1",
                 TEMP=str(work), TMP=str(work), PUBLIC_CORE_WORK=str(work),
                 PUBLIC_CORE_PRODUCT=str(product))
    return value


def run_owned(ci, label, command, cwd, public, env, window, records):
    require(label in COMMANDS and label not in records, "A fixed command may run only once.")
    directory = public / label
    directory.mkdir()
    command = [str(item) for item in command]
    row = dict(command=command, cwd=str(cwd), returncode=None, owner_returned=False,
               started_ns=monotonic_ns(), error=None)
    records[label] = row
    first = None
    reserve = 0 if label.endswith("-after") else RETENTION_SECONDS
    try:
        seconds = min(COMMANDS[label], window.remaining(reserve))
        if label in ("tools", "dependencies", "application", "zig", "launcher", "inno", "bundle", "prerequisite"):
            seconds = min(seconds, (window.start + PREPARATION_SECONDS * 10**9 - monotonic_ns()) / 10**9)
        require(seconds > 0, "The fixed preparation or overall time is exhausted.")
        row["maximum_seconds"] = seconds
        print("PUBLIC_CORE_PHASE " + label, flush=True)
        with relay_files(directory):
            row["returncode"] = ci._run_test_process(command, env=env, cwd=cwd, timeout=seconds)
            row["owner_returned"] = True
            require(row["returncode"] == 0, "The fixed owned command failed: " + label)
    except BaseException as error:
        first = error
    finally:
        row["completed_ns"] = monotonic_ns()
        try:
            window.check()
        except BaseException as error:
            first = keep(first, error, "Owned command after-close deadline")
        row["error"] = error_record(first)
    if first is not None:
        raise first
    return read(directory / "stdout.log", window)


def git(ci, label, root, arguments, public, env, window, records):
    executable = shutil.which("git", path=env.get("PATH"))
    require(executable is not None, "The existing public Git client is required.")
    executable = Path(executable).resolve(strict=True)
    ordinary(executable)
    return run_owned(ci, label, [executable, "--no-replace-objects", "-c", "core.fsmonitor=false",
        "-c", "core.quotepath=false", "-C", root, *arguments], root, public, env, window, records)


def git_identity(ci, label, root, public, env, window, records):
    raw = git(ci, label, root, ["rev-parse", "HEAD", "HEAD^{tree}"], public, env, window, records)
    rows = raw.decode("ascii", errors="strict").splitlines()
    require(len(rows) == 2 and all(re.fullmatch("[0-9a-f]{40}", x) for x in rows),
            "The actual checkout identity is incomplete.")
    return dict(commit=rows[0], tree=rows[1])


def clean(ci, label, root, public, env, window, records):
    raw = git(ci, label, root, ["status", "--porcelain=v1", "--untracked-files=all",
                              "--ignored=matching"], public, env, window, records)
    require(raw == b"", "The actual source checkout contains changed or extra inputs.")


def tree_inputs(raw):
    rows = {}
    for line in raw.decode("utf-8", errors="strict").splitlines():
        head, name = line.split("\t", 1)
        mode, kind, identity = head.split(" ")
        require(kind == "blob" and mode in ("100644", "100755")
                and re.fullmatch("[0-9a-f]{40}", identity) and name not in rows
                and not name.startswith("/") and "\\" not in name and ":" not in name
                and all(p not in ("", ".", "..") for p in name.split("/")),
                "The complete public source tree contains an unadmitted entry.")
        rows[name] = dict(mode=mode, git_blob=identity)
    require(len(rows) == 3694, "The exact public product leaf inventory changed.")
    prefix = "carr-library/"
    selected = {name[len(prefix):]: row for name, row in rows.items() if name.startswith(prefix)}
    require(len(selected) == SOURCE_COUNT, "The actual public build/source closure changed.")
    return selected


def actual_sources(product, selected, window):
    rows, total = {}, 0
    for name, item in selected.items():
        raw = read(product / name, window)
        require(blob(raw) == item["git_blob"], "A committed public input changed: " + name)
        total += len(raw)
        rows[name] = dict(mode=item["mode"], **fingerprint(raw))
    require(total == SOURCE_BYTES, "The complete public source byte total changed.")
    return rows


def wheel_source(product, selected, destination, window):
    destination.mkdir()
    names = list(selected)
    require(names, "The actual setuptools source recipe is absent.")
    for name in names:
        raw = read(product / name, window)
        require(blob(raw) == selected[name]["git_blob"], "Source changed before the build copy.")
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        write_new(target, raw, window)
    return destination


RUN_SCRIPT = """import pathlib, runpy, sys
product, script = map(pathlib.Path, sys.argv[1:3])
sys.argv = [str(script), *sys.argv[3:]]
sys.path[:0] = [str(script.parent), str(product / 'src'), str(product)]
runpy.run_path(str(script), run_name='__main__')
"""


def python_script(product, relative, *arguments):
    return [sys.executable, "-I", "-B", "-X", "utf8", "-c", RUN_SCRIPT,
            product, product / relative, *arguments]


ZIG_PREPARATION = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$root = $env:PUBLIC_CORE_PRODUCT
$work = $env:PUBLIC_CORE_WORK
$lock = Get-Content -LiteralPath (Join-Path $root 'packaging/native-launcher/toolchain.lock.json') -Raw | ConvertFrom-Json
$row = $lock.'x86_64-windows'
$archive = Join-Path $work 'zig.zip'
Invoke-WebRequest -Uri $row.url -OutFile $archive
if ((Get-Item -LiteralPath $archive).Length -ne $row.bytes -or (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $row.sha256) { throw 'Pinned public Zig archive changed.' }
Expand-Archive -LiteralPath $archive -DestinationPath (Join-Path $work 'zig-tools')
@{version=$lock.version;url=$row.url;bytes=$row.bytes;sha256=$row.sha256} | ConvertTo-Json -Compress
"""


def text_encoding(raw):
    if raw.startswith(b"\xff\xfe"):
        value, name = raw.decode("utf-16", errors="strict"), "utf-16-le-bom"
    elif raw.startswith(b"\xfe\xff"):
        value, name = raw.decode("utf-16", errors="strict"), "utf-16-be-bom"
    else:
        value, name = raw.decode("utf-8-sig", errors="strict"), "utf-8"
    require("\0" not in value, "A binary body cannot enter the fixed text evidence.")
    return name


def retain(source, target, window):
    if not os.path.lexists(source):
        return False
    raw = read(source, window)
    text_encoding(raw)
    target.parent.mkdir(parents=True, exist_ok=True)
    write_new(target, raw, window)
    return True


def inspect_result(public, window):
    manifest_raw = read(public / "bundle/bundle-manifest.json", window)
    manifest = decode(manifest_raw)
    require(manifest.get("source_commit") == PRODUCT and manifest.get("source_tree") == PRODUCT_TREE
            and manifest.get("bundled_python") is True and manifest.get("bundled_launcher") is True
            and all(manifest.get(key, False) is False for key in
                    ("bundled_model", "bundled_ocr", "bundled_audio_runtime", "bundled_native_runtime")),
            "The actual bundle is not the explicit public source-bound core profile.")
    source = decode(read(public / "bundle/application-source.json", window))
    require(source.get("source_commit") == PRODUCT and source.get("source_tree") == PRODUCT_TREE,
            "The complete source-wheel verification belongs to another product.")
    sbom = read(public / "bundle/runtime-sbom.cdx.json", window)
    require(blob(sbom) == INPUTS["packaging/windows-sbom.cdx.json"]["git_blob"],
            "The sealed public base18 SBOM changed.")
    record = decode(read(public / "setup-build.json", window))
    require(record.get("status") == "BUILT_NOT_INSTALLED" and record.get("source_commit") == PRODUCT
            and record.get("bundle_manifest_sha256") == sha256(manifest_raw).hexdigest()
            and record.get("release_status") == "unsigned-private-candidate",
            "The compiled EXE is not bound to this exact genuine core.")
    result = decode(read(public / "lifecycle/result.json", window))
    required = ("actual_inno_install", "actual_offline_runtime_bootstrap", "per_user_start_menu",
        "per_user_repair_uninstall_registration", "fresh_shortcut_collision_refused",
        "uninstaller_wrapper_removed", "native_launcher_prelaunch_lease", "live_job_preserved",
        "repair_retains_modified_and_foreign_files", "actual_repair", "actual_uninstall",
        "populated_library_bytes_preserved")
    require(result.get("status") == "PASS" and all(result.get(key) is True for key in required)
            and result.get("source_commit") == PRODUCT
            and result.get("setup_sha256") == record.get("setup_sha256")
            and result.get("bundle_manifest_sha256") == sha256(manifest_raw).hexdigest(),
            "The complete original native install/repair/uninstall probe did not pass.")
    require(result.get("authenticode_verified") is False and result.get("nvda_verified") is False
            and result.get("unprivileged_account_qualification") == "NOT_RUN"
            and result.get("native_network_trace") == "NOT_RUN",
            "The public core gate cannot claim unrelated acceptance.")
    lines = read(public / "prerequisite/stdout.log", window).decode("utf-8", errors="strict").splitlines()
    observations = [decode(line.encode("utf-8")) for line in lines if line.startswith("{")]
    require(len(observations) == 1 and observations[0].get("download") == "NOT_REQUESTED"
            and observations[0].get("application_installation") == "NOT_RUN"
            and observations[0].get("prerequisite", {}).get("status") == "PASS",
            "The actual existing-host check-only prerequisite observation is absent.")
    return dict(bundle=fingerprint(manifest_raw), source_wheel=source,
                compiled_setup=record, lifecycle=result, host_prerequisite=observations[0])


def frame(kind, value):
    raw = kind.encode("ascii") + b" " + packed(value)
    require(len(raw) <= MAX_FRAME, "The original frame exceeds its fixed bound.")
    require(sys.stdout.buffer.write(raw) == len(raw), "The original frame write was short.")
    sys.stdout.buffer.flush()


def emit_originals(public, window):
    total, rows, safe = 0, [], True
    for number, name in enumerate(ORIGINALS):
        path, raw = public / name, None
        if not os.path.lexists(path):
            row = dict(number=number, path=name, status="ABSENT")
        else:
            try:
                raw = read(path, window)
                encoding = text_encoding(raw)
                require(total + len(raw) <= MAX_TEXT, "The complete fixed text evidence exceeds32MiB.")
                total += len(raw)
                count = (len(raw) + CHUNK - 1) // CHUNK
                row = dict(number=number, path=name, status="PRESENT", encoding=encoding,
                           chunks=count, **fingerprint(raw))
            except BaseException as error:
                safe, raw = False, None
                row = dict(number=number, path=name, status="REJECTED", error=type(error).__name__)
        frame("PUBLIC_CORE_INNO_ORIGINAL", row)
        rows.append(row)
        if raw is not None:
            for index in range(row["chunks"]):
                window.check()
                block = raw[index * CHUNK:(index + 1) * CHUNK]
                frame("PUBLIC_CORE_INNO_CHUNK", dict(number=number, path=name, index=index,
                    offset=index * CHUNK, base64=base64.b64encode(block).decode("ascii")))
    frame("PUBLIC_CORE_INNO_ORIGINALS_END", dict(scope=SCOPE, originals=len(rows), bytes=total,
        inventory=fingerprint(packed(rows)), present=sum(x["status"] == "PRESENT" for x in rows),
        absent=sum(x["status"] == "ABSENT" for x in rows), rejected=sum(x["status"] == "REJECTED" for x in rows)))
    window.check()
    return rows, safe


def artifact_flag(window):
    path = Path(os.environ["GITHUB_OUTPUT"]).resolve(strict=True)
    ordinary(path)
    stream, first = None, None
    try:
        stream = path.open("a", encoding="utf-8", newline="\n")
        require(stream.write("text_artifact=true\n") == 19, "Artifact flag write was short.")
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Artifact flag close")
        try:
            window.check()
        except BaseException as error:
            first = keep(first, error, "Artifact flag original deadline")
    if first is not None:
        raise first


def require_runtime():
    require(sys.platform == "win32" and platform.python_implementation() == "CPython"
            and sys.version_info[:3] == (3, 11, 18) and sys.maxsize > 2**32
            and sys.flags.isolated == 1 and sys.flags.utf8_mode == 1 and sys.dont_write_bytecode
            and sys.prefix != sys.base_prefix, "Use the genuine isolated Windows3.11.18 venv copy.")
    ordinary(Path(sys.executable))
    return dict(executable=sys.executable, base_executable=sys._base_executable,
                prefix=sys.prefix, base_prefix=sys.base_prefix, version=sys.version,
                isolated=sys.flags.isolated, utf8_mode=sys.flags.utf8_mode,
                dont_write_bytecode=sys.dont_write_bytecode)


def qualify(product, output, python_archive):
    window = Window()
    runtime = require_runtime()
    require(os.environ.get("GITHUB_REPOSITORY") == "Oleksii-debug/AudioTacticalFPS"
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_REF") == "refs/heads/" + BRANCH
            and re.fullmatch("[0-9a-f]{40}", os.environ.get("GITHUB_SHA", ""))
            and re.fullmatch("[1-9][0-9]*", os.environ.get("GITHUB_RUN_ID", ""))
            and re.fullmatch("[1-9][0-9]*", os.environ.get("GITHUB_RUN_ATTEMPT", "")),
            "Use only the fixed actual public core push entrance.")
    product = Path(product).resolve(strict=True)
    control = Path(__file__).resolve(strict=True).parents[2]
    ordinary(product, directory=True)
    ordinary(control, directory=True)
    runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    output = Path(output).absolute()
    require(output.parent == runner and not os.path.lexists(output)
            and not output.is_relative_to(product) and not output.is_relative_to(control),
            "The work directory must be new and outside both source checkouts.")
    output.mkdir()
    public, work = output / "text-originals", output / "binary-work"
    public.mkdir()
    work.mkdir()
    require(shutil.disk_usage(work).free >= 8 * 1024**3,
            "The real compiler/core/lifecycle staging requires at least8GiB free.")
    python_archive = Path(python_archive).resolve(strict=True)
    require(python_archive == runner / "public-core-inno-controller/python.tar.gz",
            "Reuse only the original pinned public controller archive.")
    env = environment(work, product)
    before = after = actual = selected = None
    first, records = None, {}
    built, compiler, launcher = work / "core", work / "inno", work / "launcher"
    setup, probe = work / "setup", work / "lifecycle-originals"
    sources = entry_raw = probe_identity = None
    try:
        retain(python_archive.parent / "controller.json", public / "controller.json", window)
        archive_raw = read(python_archive, window, 128 * 1024**2)
        require(sha256(archive_raw).hexdigest() ==
                "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f",
                "The genuine public PBS archive changed after controller preparation.")
        archive_fingerprint = fingerprint(archive_raw)
        del archive_raw
        sources = source_snapshot(product, window)
        entry_raw = read(Path(__file__).resolve(strict=True), window, 256 * 1024)
        probe_identity = trace_probe_identity(control, window)
        with ci_scope(product, window) as ci:
            try:
                p = git_identity(ci, "product-before", product.parent, public, env, window, records)
                c = git_identity(ci, "control-before", control, public, env, window, records)
                require(p == dict(commit=PRODUCT, tree=PRODUCT_TREE)
                        and c["commit"] == os.environ["GITHUB_SHA"], "Actual public source/control identities differ.")
                clean(ci, "product-status-before", product.parent, public, env, window, records)
                clean(ci, "control-status-before", control, public, env, window, records)
                tree_raw = git(ci, "product-tree", product.parent, ["ls-tree", "-r", "--full-tree", "HEAD"],
                               public, env, window, records)
                selected = tree_inputs(tree_raw)
                before = dict(product=p, control=c, fixed_sources=sources, entry=fingerprint(entry_raw),
                               native_probe=probe_identity,
                              selected_sources=actual_sources(product, selected, window),
                              complete_tree_output=fingerprint(tree_raw), python_archive=archive_fingerprint)
                save(public / "before.json", before, window)
                copied = wheel_source(product, selected, work / "wheel-source", window)
                # Only the existing hash-pinned universal build/test tools enter the control venv.
                # No pytest suite or model test is selected or added by this lifecycle gate.
                run_owned(ci, "tools", [sys.executable, "-I", "-B", "-X", "utf8", "-m", "pip",
                    "--isolated", "--disable-pip-version-check", "--no-input", "install",
                    "--only-binary=:all:", "--no-deps", "--require-hashes", "--retries", "0", "--timeout", "25",
                    "--index-url", "https://pypi.org/simple", "-r", product / "packaging/windows-sync-test-cp311.lock"],
                    work, public, env, window, records)
                wheels, application = work / "wheelhouse", work / "application"
                wheels.mkdir()
                application.mkdir()
                run_owned(ci, "dependencies", [sys.executable, "-I", "-B", "-X", "utf8", "-m", "pip",
                    "--isolated", "--disable-pip-version-check", "--no-input", "download",
                    "--only-binary=:all:", "--no-deps", "--require-hashes", "--retries", "0", "--timeout", "25",
                    "--index-url", "https://pypi.org/simple", "-r", product / "packaging/windows-cp311.lock",
                    "--dest", wheels], work, public, env, window, records)
                run_owned(ci, "application", [sys.executable, "-I", "-B", "-X", "utf8", "-m", "pip",
                    "--isolated", "--disable-pip-version-check", "--no-input", "wheel", "--no-index",
                    "--no-deps", "--no-build-isolation", "--wheel-dir", application, copied],
                    work, public, env, window, records)
                app_wheels = list(application.iterdir())
                require(len(app_wheels) == 1 and app_wheels[0].suffix == ".whl",
                        "The genuine current source build must produce exactly one application wheel.")
                ordinary(app_wheels[0])
                pwsh = shutil.which("pwsh", path=env.get("PATH"))
                require(pwsh is not None, "The actual existing PowerShell7 host is required.")
                pwsh = Path(pwsh).resolve(strict=True)
                ordinary(pwsh)
                run_owned(ci, "zig", [pwsh, "-NoLogo", "-NoProfile", "-NonInteractive",
                    "-Command", ZIG_PREPARATION], work, public, env, window, records)
                zig = work / "zig-tools/zig-x86_64-windows-0.14.1/zig.exe"
                run_owned(ci, "launcher", python_script(product, "packaging/native-launcher/build_launcher.py",
                    "--zig", zig, "--toolchain-archive", work / "zig.zip", "--output-dir", launcher),
                    product, public, env, window, records)
                run_owned(ci, "inno", [pwsh, "-NoLogo", "-NoProfile", "-NonInteractive", "-File",
                    product / "packaging/windows_installer/prepare_inno.ps1", "-OutputDirectory", compiler],
                    product, public, env, window, records)
                run_owned(ci, "bundle", python_script(product, "packaging/build_windows_bundle.py",
                    "--wheel", app_wheels[0], "--wheelhouse", wheels,
                    "--lock", product / "packaging/windows-cp311.lock",
                    "--sbom", product / "packaging/windows-sbom.cdx.json", "--python-archive", python_archive,
                    "--launcher-dir", launcher, "--source-commit", PRODUCT, "--output", built),
                    product, public, env, window, records)
                manifest_raw = read(built / "bundle-manifest.json", window)
                manifest = decode(manifest_raw)
                require(manifest.get("source_commit") == PRODUCT and manifest.get("source_tree") == PRODUCT_TREE,
                        "The built core must remain bound to the exact public source.")
                total = sum(ordinary(built / name).st_size for name in manifest["files"])
                require(shutil.disk_usage(work).free >= 10 * total + 2 * 1024**3,
                        "The actual remaining disk cannot cover setup, installation, repair and recovery copies.")
                run_owned(ci, "prerequisite", [built / "runtime/python.exe", "-I", "-B", "-X", "utf8",
                    built / "tools/native-setup/setup_local_native.py", "--check-only", "--language", "uk", "--details"],
                    built, public, env, window, records)
                run_owned(ci, "compile", python_script(product, "packaging/windows_installer/build_setup.py",
                    "--bundle", built, "--bundle-manifest-sha256", sha256(manifest_raw).hexdigest(),
                    "--output", setup, "--iscc", compiler / "tools/ISCC.exe",
                    "--toolchain-receipt", compiler / "toolchain-receipt.json"),
                    product, public, env, window, records)
                # Same complete probe; only its shortcut observer emits additional ASCII stage markers.
                require(trace_probe_identity(control, window) == probe_identity,
                        "The complete observer probe changed before its owned invocation.")
                run_owned(ci, "lifecycle", python_script(product, control / TRACE_PROBE_PATH,
                    "--setup", setup / "compiled/ResonanceSetup.exe", "--build-evidence", setup / "setup-build.json",
                    "--work", work / "native-lifecycle", "--report", probe),
                    product, public, env, window, records)
            except BaseException as error:
                first = error
            finally:
                if all(row.get("owner_returned") is True for row in records.values()):
                    try:
                        clean(ci, "product-status-after", product.parent, public, env, window, records)
                        clean(ci, "control-status-after", control, public, env, window, records)
                        p = git_identity(ci, "product-after", product.parent, public, env, window, records)
                        c = git_identity(ci, "control-after", control, public, env, window, records)
                        if before is not None and selected is not None:
                            after = dict(product=p, control=c, fixed_sources=source_snapshot(product, window),
                                entry=fingerprint(read(Path(__file__).resolve(strict=True), window, 256 * 1024)),
                                native_probe=trace_probe_identity(control, window),
                                selected_sources=actual_sources(product, selected, window),
                                complete_tree_output=before["complete_tree_output"],
                                python_archive=fingerprint(read(python_archive, window, 128 * 1024**2)))
                            save(public / "after.json", after, window)
                            require(after == before, "The closed public source/build-input identities changed.")
                    except BaseException as error:
                        first = keep(first, error, "Final source and original archive admission")
            if first is not None:
                raise first
    except BaseException as error:
        first = keep(first, error, "Public current-core lifecycle")
    # These are the only admitted text outputs. No compiler, wheel, model, setup,
    # installed tree, SQLite body, recovery tree or arbitrary directory is published.
    copies = [(built / name, public / "bundle" / name) for name in BUNDLE_TEXT]
    copies += [(probe / name, public / "lifecycle" / name) for name in PROBE_NAMES]
    copies += [(setup / "setup-build.json", public / "setup-build.json"),
               (compiler / "toolchain-receipt.json", public / "toolchain-receipt.json"),
               (launcher / "build-evidence.json", public / "launcher-build.json")]
    owner_returns_observed = bool(records) and all(
        row.get("owner_returned") is True for row in records.values())
    for source, target in (copies if owner_returns_observed else ()):
        try:
            retain(source, target, window)
        except BaseException as error:
            first = keep(first, error, "Closed fixed text original retention: " + target.name)
    if first is None:
        try:
            require(before is not None and before == after and set(records) == set(COMMANDS)
                    and all(row["owner_returned"] and row["returncode"] == 0 for row in records.values()),
                    "Every fixed owner and complete before/after identity must be observed.")
            actual = inspect_result(public, window)
        except BaseException as error:
            first = keep(first, error, "Complete native lifecycle result")
    result = dict(schema="resonance-public-current-core-inno/1", scope=SCOPE,
        status="NATIVE_LIFECYCLE_COMPLETE_PENDING_RETENTION" if first is None else "FAIL",
        product=dict(commit=PRODUCT, tree=PRODUCT_TREE), control=os.environ["GITHUB_SHA"],
        run_id=os.environ["GITHUB_RUN_ID"], run_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
        runtime=runtime, before=before, after=after, commands=records, actual=actual,
        native_probe=probe_identity,
        child_generated_originals=("CLOSED_OWNER_RETURNS_OBSERVED" if owner_returns_observed
                                   else "NOT_READ_OWNER_RETURN_UNOBSERVED"),
        original_window=window.receipt(), error=error_record(first),
        profile=dict(dependency_lock=INPUTS["packaging/windows-cp311.lock"],
                     sbom=INPUTS["packaging/windows-sbom.cdx.json"], runtime_dependencies=18,
                     current_application_wheel=1, models=False, ocr=False, bundled_audio=False,
                     bundled_msvc_supplement=False, private_source_or_assets=False),
        prerequisite_branch="GENUINE_CHECK_ONLY_ON_OBSERVED_HOST",
        interactive_microsoft_consent_uac_restart="NOT_RUN",
        private21_delivery="NOT_RUN", full18_native="NOT_RUN", model_execution="NOT_RUN",
        binary_publication="NOT_RUN")
    try:
        save(public / "result.json", result, window)
    except BaseException as error:
        first = keep(first, error, "Final core lifecycle receipt")
    try:
        rows, safe = emit_originals(public, window)
        if safe:
            artifact_flag(window)
        require(safe and all(row["status"] == "PRESENT"
                    or (row["status"] == "ABSENT" and row["path"] in OPTIONAL_ORIGINALS) for row in rows),
                "A complete required original is absent or an original was rejected.")
    except BaseException as error:
        first = keep(first, error, "Complete fixed text retention")
    if first is not None:
        try:
            frame("PUBLIC_CORE_INNO_TERMINAL", dict(scope=SCOPE, status="FAIL", error=error_record(first),
                control=os.environ["GITHUB_SHA"], run_id=os.environ["GITHUB_RUN_ID"],
                run_attempt=os.environ["GITHUB_RUN_ATTEMPT"], original_window=window.receipt()))
        except BaseException as error:
            first = keep(first, error, "Failure terminal")
        raise first
    window.check()
    frame("PUBLIC_CORE_INNO_TERMINAL", dict(scope=SCOPE, status="PASS", product=PRODUCT,
        product_tree=PRODUCT_TREE, control=os.environ["GITHUB_SHA"], run_id=os.environ["GITHUB_RUN_ID"],
        run_attempt=os.environ["GITHUB_RUN_ATTEMPT"], result=fingerprint(read(public / "result.json", window)),
        original_window=window.receipt(), private21_delivery="NOT_RUN", full18_native="NOT_RUN"))
    window.check()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--python-archive", type=Path, required=True)
    args = parser.parse_args()
    qualify(args.product, args.output, args.python_archive)


if __name__ == "__main__":
    main()
