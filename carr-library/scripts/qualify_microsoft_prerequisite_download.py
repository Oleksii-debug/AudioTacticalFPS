"""Observe the fixed official prerequisite download without executing its bytes.

The exact product helper performs the HTTP transaction. The exact product CI
owner creates and settles the separate child. This diagnostic never installs a
prerequisite, imports the application, accepts a license, or runs an EXE.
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
BRANCH = "verification/microsoft-prerequisite-file-identity-20261205"
SCOPE = "FIXED_MICROSOFT_DOWNLOAD_HASH_DELETE_ONLY"
TOTAL_SECONDS = 600
RETENTION_SECONDS = 60
MAX_BINARY = 64 * 1024**2
MAX_FILE = 64 * 1024
MAX_TEXT = 1024**2
CHUNK = 6144
MAX_FRAME = 16384
EXPECTED_SHA256 = "9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9"
URL = ("https://download.visualstudio.microsoft.com/download/pr/"
       "78d061c5-9ef3-42ab-98ed-3309d1095dc4/"
       "9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe")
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
    }
}
COMMANDS = ("control-before", "product-before", "download", "product-after", "control-after")
ORIGINALS = tuple(label + "/" + stream + ".log"
    for label in COMMANDS for stream in ("stdout", "stderr")) + (
        "before.json", "request.json", "worker.json", "after.json", "result.json")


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
                and self.start <= now < self.deadline, "The original600-second window is required.")

    def check(self):
        if monotonic_ns() >= self.deadline:
            raise TimeoutError("The original600-second diagnostic window expired.")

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
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Original changed during open.")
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
        require(len(raw) == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(before),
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
    require(type(raw) is bytes and len(raw) <= MAX_FILE, "Only bounded original text is written.")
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


@contextmanager
def module(path, expected, window):
    raw = read(path, window, 128 * 1024)
    require(blob(raw) == expected, "The exact admitted source module changed.")
    name = "_microsoft_download_observer_" + uuid4().hex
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


def environment(work):
    allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP",
               "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "SYSTEMDRIVE",
               "LANG", "LC_ALL", "HOME", "USERPROFILE"}
    value = {key: item for key, item in os.environ.items() if key.upper() in allowed}
    value.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONUNBUFFERED="1",
                 PYTHONNOUSERSITE="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                 GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
                 TEMP=str(work), TMP=str(work))
    return value


def run_owned(ci, label, command, cwd, public, env, window, records, *, reserve):
    require(label in COMMANDS and label not in records, "Only the fixed owned commands may run once.")
    directory = public / label
    directory.mkdir()
    row = dict(command=command, cwd=str(cwd), returncode=None, owner_returned=False,
               started_ns=monotonic_ns(), error=None)
    records[label] = row
    first = None
    try:
        with relay_files(directory):
            row["returncode"] = ci._run_test_process(command, env=env, cwd=cwd,
                timeout=min(15, window.remaining(reserve)) if label != "download"
                else window.remaining(reserve))
            row["owner_returned"] = True
            require(row["returncode"] == 0, "The fixed owned command returned a failure: " + label)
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


def git_snapshot(ci, label, root, public, env, window, records):
    git = shutil.which("git", path=env.get("PATH"))
    require(git is not None, "The existing Git executable is required.")
    executable = Path(git).resolve(strict=True)
    ordinary(executable)
    raw = run_owned(ci, label, [str(executable), "--no-replace-objects",
        "-c", "core.fsmonitor=false", "-C", str(root), "rev-parse", "HEAD", "HEAD^{tree}"],
        root, public, env, window, records, reserve=RETENTION_SECONDS if label.endswith("before") else 0)
    values = raw.decode("ascii", errors="strict").splitlines()
    require(len(values) == 2 and all(re.fullmatch("[0-9a-f]{40}", value) for value in values),
            "The exact Git identity response changed.")
    return dict(commit=values[0], tree=values[1])


def binary_identity(path, window, observations):
    before = ordinary(path)
    path_before = stamp(before)
    observations.update(fields=["dev", "ino", "mode", "size", "mtime_ns"],
        path_before=list(path_before), descriptor_before=None, descriptor_after=None, path_after=None)
    require(0 < before.st_size <= MAX_BINARY, "The fixed binary exceeds its admitted bound.")
    stream, first, digest, total = None, None, sha256(), 0
    try:
        stream = Path(path).open("rb")
        descriptor_before = stamp(os.fstat(stream.fileno()))
        observations["descriptor_before"] = list(descriptor_before)
        # CPython Windows path stat synthesizes 0111 for .exe; fstat does not.
        # Mask only those bits across APIs; each same-API lifetime stays exact.
        require(stat.S_ISREG(descriptor_before[2])
                and (descriptor_before[:2] + (descriptor_before[2] & ~0o111,) + descriptor_before[3:])
                == (path_before[:2] + (path_before[2] & ~0o111,) + path_before[3:]),
                "Binary changed during open.")
        while True:
            window.check()
            block = stream.read(min(1024**2, MAX_BINARY + 1 - total))
            window.check()
            if not block:
                break
            total += len(block)
            require(total <= MAX_BINARY, "The binary grew past the fixed64MiB bound.")
            digest.update(block)
        descriptor_after = stamp(os.fstat(stream.fileno()))
        observations["descriptor_after"] = list(descriptor_after)
        require(total == before.st_size and descriptor_after == descriptor_before,
                "The complete binary descriptor changed.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Binary reader close")
        try:
            path_after = stamp(ordinary(path))
            observations["path_after"] = list(path_after)
            require(path_after == path_before, "Binary changed after reader close.")
            window.check()
        except BaseException as error:
            first = keep(first, error, "Binary after-close identity")
    if first is not None:
        raise first
    require(digest.hexdigest() == EXPECTED_SHA256, "The actual official binary hash differs.")
    return dict(bytes=total, sha256=digest.hexdigest(), file_identity=list(stamp(before)))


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


def request_original(path):
    """Bounded bootstrap read before the parent clock fields can be decoded."""
    before = ordinary(path)
    require(0 < before.st_size <= MAX_FILE, "The exact parent request exceeds its bound.")
    stream, first, raw = None, None, None
    try:
        stream = path.open("rb")
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Request changed during open.")
        raw = stream.read(MAX_FILE + 1)
        require(len(raw) == before.st_size
                and stamp(os.fstat(stream.fileno())) == stamp(before),
                "The complete original request changed during read.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Parent request reader close")
        try:
            require(stamp(ordinary(path)) == stamp(before), "Request changed after reader close.")
        except BaseException as error:
            first = keep(first, error, "Parent request final identity")
    if first is not None:
        raise first
    return raw


def worker(request_path):
    request_path = Path(request_path).absolute()
    # Admission uses the supplied original clock immediately, never a fresh600 seconds.
    raw = request_original(request_path)
    request = decode(raw)
    require(request["schema"] == "resonance-fixed-native-download-request/1"
            and request["scope"] == SCOPE and request["product"] == PRODUCT
            and request["product_tree"] == PRODUCT_TREE and request["clock"] == clock_domain(),
            "The original fixed download request changed.")
    window = Window(request["window"]["start_ns"], request["window"]["deadline_ns"])
    require(read(request_path, window) == raw, "The exact request changed after close.")
    require_runtime()
    root = request_path.parent.parent
    ordinary(root, directory=True)
    require(request_path == root / "text-originals/request.json"
            and request["binary_directory"] == str(root / "binary-download")
            and request["receipt"] == str(root / "text-originals/worker.json"),
            "The fixed task-owned paths changed.")
    product = Path(request["product_root"])
    ordinary(product, directory=True)
    require(fingerprint(read(Path(__file__).resolve(strict=True), window, 128 * 1024))
            == request["entry"], "The exact worker source changed.")
    before = source_snapshot(product, window)
    require(before == request["sources"], "The child product source set changed.")
    result, first, binary_observations = None, None, {}
    try:
        with module(product / "packaging/setup_local_native.py",
                    INPUTS["packaging/setup_local_native.py"]["git_blob"], window) as helper:
            require(helper.URL == URL and helper.SHA256 == EXPECTED_SHA256
                    and helper.MAX_DOWNLOAD == MAX_BINARY and helper.DOWNLOAD_SECONDS == TOTAL_SECONDS,
                    "The genuine fixed download recipe changed.")
            target = helper._download(Path(request["binary_directory"]))
            window.check()
            require(target == root / "binary-download/VC_redist.x64.exe", "Unexpected download target.")
            result = binary_identity(target, window, binary_observations)
    except BaseException as error:
        first = error
    try:
        require(source_snapshot(product, window) == before
                and read(request_path, window) == raw, "Worker inputs changed after source close.")
        window.check()
    except BaseException as error:
        first = keep(first, error, "Worker final original admission")
    receipt = dict(schema="resonance-fixed-native-download-worker/1",
        status="DOWNLOAD_HASHED_PENDING_PARENT" if first is None else "FAIL",
        scope=SCOPE, request=fingerprint(raw), target=result, error=error_record(first),
        binary_stat_observations=binary_observations,
        sources=before, window=window.receipt(), actual_helper="packaging/setup_local_native.py:_download",
        executable_invocation="NOT_RUN", prerequisite_install="NOT_RUN",
        application_install="NOT_RUN", prerequisite_signature_or_dll_load="NOT_RUN",
        response_headers="NOT_EXPOSED_BY_UNCHANGED_HELPER")
    try:
        save(Path(request["receipt"]), receipt, window)
    except BaseException as error:
        first = keep(first, error, "Worker closed receipt")
    if first is not None:
        raise first
    window.check()


def frame(kind, value):
    raw = kind.encode("ascii") + b" " + packed(value)
    require(len(raw) <= MAX_FRAME, "The fixed diagnostic frame exceeds its bound.")
    require(sys.stdout.buffer.write(raw) == len(raw), "The diagnostic frame write was short.")
    sys.stdout.buffer.flush()


def emit_originals(public, window):
    total, rows, safe = 0, [], True
    for number, name in enumerate(ORIGINALS):
        path = public / name
        raw = None
        if not os.path.lexists(path):
            row = dict(number=number, path=name, status="ABSENT")
        else:
            try:
                raw = read(path, window)
                text = raw.decode("utf-8", errors="strict")
                require("\0" not in text, "A binary body cannot enter the text artifact.")
                require(total + len(raw) <= MAX_TEXT, "The complete text originals exceed1MiB.")
                total += len(raw)
                count = (len(raw) + CHUNK - 1) // CHUNK
                row = dict(number=number, path=name, status="PRESENT", chunks=count, **fingerprint(raw))
            except BaseException as error:
                safe = False
                raw = None
                row = dict(number=number, path=name, status="REJECTED", error=type(error).__name__)
        frame("NATIVE_DOWNLOAD_ORIGINAL", row)
        rows.append(row)
        if raw is not None:
            for index in range(row["chunks"]):
                window.check()
                block = raw[index * CHUNK:(index + 1) * CHUNK]
                frame("NATIVE_DOWNLOAD_CHUNK", dict(number=number, path=name, index=index,
                    offset=index * CHUNK, base64=base64.b64encode(block).decode("ascii")))
    frame("NATIVE_DOWNLOAD_ORIGINALS_END", dict(scope=SCOPE, rows=rows, bytes=total))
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


def qualify(product, output):
    window = Window()
    runtime = require_runtime()
    require(os.environ.get("GITHUB_REPOSITORY") == "Oleksii-debug/AudioTacticalFPS"
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_REF") == "refs/heads/" + BRANCH
            and re.fullmatch("[0-9a-f]{40}", os.environ.get("GITHUB_SHA", ""))
            and re.fullmatch("[1-9][0-9]*", os.environ.get("GITHUB_RUN_ID", ""))
            and re.fullmatch("[1-9][0-9]*", os.environ.get("GITHUB_RUN_ATTEMPT", "")),
            "Use only the fixed actual diagnostic push entrance.")
    product = Path(product).resolve(strict=True)
    control = Path(__file__).resolve(strict=True).parents[2]
    ordinary(product, directory=True)
    ordinary(control, directory=True)
    runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    output = Path(output).absolute()
    require(output.parent == runner and not os.path.lexists(output)
            and not output.is_relative_to(product) and not output.is_relative_to(control),
            "The diagnostic output must be fresh and outside both checkouts.")
    output.mkdir()
    public, work = output / "text-originals", output / "binary-download"
    public.mkdir()
    work.mkdir()
    ordinary(work, directory=True)
    require(shutil.disk_usage(work).free >= 3 * MAX_BINARY,
            "The existing disk must cover the fixed stage, result and reserve.")
    env = environment(work)
    before = after = actual = None
    binary_observations = {}
    first, records, deleted = None, {}, False
    entry_raw = read(Path(__file__).resolve(strict=True), window, 128 * 1024)
    try:
        sources = source_snapshot(product, window)
        with ci_scope(product, window) as ci:
            before = dict(product=git_snapshot(ci, "product-before", product.parent, public, env, window, records),
                control=git_snapshot(ci, "control-before", control, public, env, window, records),
                sources=sources, entry=fingerprint(entry_raw))
            require(before["product"] == dict(commit=PRODUCT, tree=PRODUCT_TREE)
                    and before["control"]["commit"] == os.environ["GITHUB_SHA"],
                    "The actual product/control Git identities changed.")
            save(public / "before.json", before, window)
            request = dict(schema="resonance-fixed-native-download-request/1", scope=SCOPE,
                product=PRODUCT, product_tree=PRODUCT_TREE, product_root=str(product),
                binary_directory=str(work), receipt=str(public / "worker.json"),
                clock=clock_domain(), window=window.receipt(), sources=sources, entry=fingerprint(entry_raw))
            request_raw = packed(request)
            write_new(public / "request.json", request_raw, window)
            try:
                run_owned(ci, "download", [sys.executable, "-I", "-B", "-X", "utf8",
                    str(Path(__file__).resolve(strict=True)), "--worker", str(public / "request.json")],
                    product, public, env, window, records, reserve=RETENTION_SECONDS)
                result = decode(read(public / "worker.json", window))
                require(result["status"] == "DOWNLOAD_HASHED_PENDING_PARENT"
                        and result["scope"] == SCOPE and result["request"] == fingerprint(request_raw)
                        and result["sources"] == sources, "The exact closed worker receipt is incomplete.")
                actual = binary_identity(work / "VC_redist.x64.exe", window, binary_observations)
                require(actual == result["target"], "The worker and parent binary originals differ.")
                window.check()
                target = work / "VC_redist.x64.exe"
                require(list(stamp(ordinary(target))) == actual["file_identity"],
                        "Only the same admitted ordinary binary may be deleted.")
                target.unlink()
                require(not os.path.lexists(target), "The owned binary deletion did not complete.")
                window.check()
                deleted = True
            except BaseException as error:
                first = error
            finally:
                # An escaping owner call is not an observed family-settlement receipt.
                if records.get("download", {}).get("owner_returned") is True:
                    try:
                        after = dict(product=git_snapshot(ci, "product-after", product.parent, public, env, window, records),
                            control=git_snapshot(ci, "control-after", control, public, env, window, records),
                            sources=source_snapshot(product, window),
                            entry=fingerprint(read(Path(__file__).resolve(strict=True), window, 128 * 1024)))
                        save(public / "after.json", after, window)
                        require(after == before, "The complete before/after source identities differ.")
                    except BaseException as error:
                        first = keep(first, error, "Final source identity")
            if first is not None:
                raise first
    except BaseException as error:
        first = keep(first, error, "Owned fixed download")
    require_done = bool(deleted and actual is not None and before is not None and before == after)
    if first is None and not require_done:
        first = ValueError("The actual closed download/hash/delete obligations did not complete.")
    result = dict(schema="resonance-fixed-native-download/1", scope=SCOPE,
        status="DOWNLOAD_CLOSED_DELETED_PENDING_RETENTION" if first is None else "FAIL",
        product=dict(commit=PRODUCT, tree=PRODUCT_TREE), control=os.environ["GITHUB_SHA"],
        run_id=os.environ["GITHUB_RUN_ID"], run_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
        runtime=runtime, before=before, after=after, commands=records, actual=actual,
        binary_stat_observations=binary_observations,
        owned_binary_deleted=deleted, original_window=window.receipt(), error=error_record(first),
        fixed_url=URL, expected_sha256=EXPECTED_SHA256, maximum_binary_bytes=MAX_BINARY,
        application_install="NOT_RUN", prerequisite_install="NOT_RUN", prerequisite_signature_or_dll_load="NOT_RUN",
        model_execution="NOT_RUN", response_headers="NOT_EXPOSED_BY_UNCHANGED_HELPER")
    try:
        save(public / "result.json", result, window)
    except BaseException as error:
        first = keep(first, error, "Final diagnostic result")
    try:
        rows, safe = emit_originals(public, window)
        if safe:
            artifact_flag(window)
        require(all(row["status"] == "PRESENT" for row in rows), "A required original is absent or rejected.")
    except BaseException as error:
        first = keep(first, error, "Bounded original retention")
    if first is not None:
        try:
            frame("NATIVE_DOWNLOAD_TERMINAL", dict(scope=SCOPE, status="FAIL", error=error_record(first),
                control=os.environ["GITHUB_SHA"], run_id=os.environ["GITHUB_RUN_ID"],
                run_attempt=os.environ["GITHUB_RUN_ATTEMPT"]))
        except BaseException as error:
            first = keep(first, error, "Failure diagnostic terminal")
        raise first
    window.check()
    frame("NATIVE_DOWNLOAD_TERMINAL", dict(scope=SCOPE, status="PASS",
        product=PRODUCT, product_tree=PRODUCT_TREE, control=os.environ["GITHUB_SHA"],
        run_id=os.environ["GITHUB_RUN_ID"], run_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
        result=fingerprint(read(public / "result.json", window)),
        owned_binary_deleted=True, prerequisite_install="NOT_RUN",
        original_window=window.receipt()))
    window.check()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", type=Path)
    args = parser.parse_args()
    if args.worker is not None:
        require(args.product is None and args.output is None, "Worker accepts only its exact parent request.")
        worker(args.worker)
    else:
        require(args.product is not None and args.output is not None, "Product and fresh output are required.")
        qualify(args.product, args.output)


if __name__ == "__main__":
    main()
