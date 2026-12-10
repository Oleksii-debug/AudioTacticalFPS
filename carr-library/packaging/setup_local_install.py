"""Prepare and install a fresh owner-local Windows bundle using included Python.

The default is a read-only plan. --interactive requires YES; --download is
explicit consent. Original offline installation and transfer gates are reused.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import ssl
import stat
import struct
import subprocess
import sys
import tempfile
import time
import types
import urllib.parse
import urllib.request
from uuid import uuid4

HERE = Path(__file__).absolute().parent
PREFIX = "tools/install-setup/"
MAX_SOURCE = 2 * 1024 * 1024
MAX_LOCK = 64 * 1024
DOWNLOAD_SECONDS = 180
LOG_BYTES = 16 * 1024 * 1024
RESERVE_BYTES = 512 * 1024 * 1024
NATIVE_LOCK_SHA256 = "3785f3f70973df00b4bde67191e67d094fbb0d58b9f2065dcc919a6e1df1a3ad"
HELPER_WHEEL = {
    "name": "zstandard-0.25.0-cp311-cp311-win_amd64.whl",
    "url": "https://files.pythonhosted.org/packages/43/a3/c6155f5c1cce691cb80dfd38627046e50af3ee9ddc5d0b45b9b063bfb8c9/zstandard-0.25.0-cp311-cp311-win_amd64.whl",
    "bytes": 506183,
    "sha256": "daab68faadb847063d0c56f361a289c4f268706b598afbf9ad113cbe5c38b6b2",
}
DOWNLOAD_HOSTS = frozenset(("files.pythonhosted.org", "conda.anaconda.org"))
SEALED_HELPERS = (
    "SetupOnThisPC.cmd", PREFIX + "setup_local_install.py",
    PREFIX + "local-install-helper.lock.json", PREFIX + "prepare_native_runtime.py",
    PREFIX + "add_native_runtime.py", PREFIX + "install_windows.py",
    PREFIX + "native-runtime/source-lock.json", PREFIX + "native-runtime/pe-compatibility.json",
    PREFIX + "native-runtime/README.txt",
)
_RETAINED_PROCESSES = []


class _OptionalAudioSetupError(RuntimeError):
    """The application is still verified, but the optional audio step failed."""

    def __init__(self, error, *, launcher, audio_setup, receipt):
        super().__init__(str(error))
        self.launcher = launcher
        self.audio_setup = audio_setup
        self.receipt = receipt


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate setup metadata field.")
        result[key] = value
    return result


def _plain(path, *, directory=False):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError("Use ordinary local paths without links or reparse points.")
    return info


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            getattr(info, "st_birthtime_ns", info.st_ctime_ns), info.st_nlink)


def _path(value):
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Choose an absolute local path without parent traversal.")
    if os.name == "nt" and (len(path.drive) != 2 or path.drive[1:] != ":"
                            or any(":" in part for part in path.parts[1:])):
        raise ValueError("Use an ordinary local Windows drive, not a network or device path.")
    for parent in reversed((path, *path.parents)):
        if os.path.lexists(parent):
            _plain(parent, directory=True)
    return path


def _read(path, maximum):
    before = _plain(path)
    if not 0 < before.st_size <= maximum:
        raise ValueError("Setup metadata exceeds its byte budget.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if _identity(os.fstat(stream.fileno())) != _identity(before):
            raise ValueError("Setup input changed before reading.")
        raw = stream.read(before.st_size + 1)
        if (_identity(os.fstat(stream.fileno())) != _identity(before)
                or _identity(_plain(path)) != _identity(before) or len(raw) != before.st_size):
            raise ValueError("Setup input changed while reading.")
    return raw


def _load_installer(root, manifest):
    # Execute the admitted bytes, not a second mutable open through a loader.
    raw = _read(root / "install_windows.py", MAX_SOURCE)
    if hashlib.sha256(raw).hexdigest() != manifest.get("files", {}).get("install_windows.py"):
        raise ValueError("The offline installer differs from the sealed bundle.")
    loaded = types.ModuleType("carr_owner_local_installer")
    loaded.__file__ = str(root / "install_windows.py")
    exec(compile(raw, loaded.__file__, "exec"), loaded.__dict__)
    return loaded


def _inputs(root, manifest, installer):
    files = manifest["files"]
    raw = installer._read_metadata(root, root / (PREFIX + "local-install-helper.lock.json"),
                                   MAX_LOCK, expected=files[PREFIX + "local-install-helper.lock.json"])
    lock = json.loads(raw, object_pairs_hook=_unique)
    if (type(lock) is not dict or type(lock.get("schema")) is not int or lock["schema"] != 1
            or lock.get("target") != "Windows x64 / CPython 3.11"
            or lock.get("helper_wheel") != HELPER_WHEEL
            or lock.get("native_source_lock_sha256") != NATIVE_LOCK_SHA256):
        raise ValueError("The helper lock differs from the reviewed owner-local inputs.")
    native_raw = installer._read_metadata(root, root / (PREFIX + "native-runtime/source-lock.json"),
                                         MAX_LOCK, expected=NATIVE_LOCK_SHA256)
    native = json.loads(native_raw, object_pairs_hook=_unique)
    package = native["package"]
    return (dict(HELPER_WHEEL), {
        "name": PurePosixPath(urllib.parse.urlsplit(package["url"]).path).name,
        "url": package["url"], "bytes": package["size"], "sha256": package["sha256"],
    })


def _admit(root):
    root = _path(root)
    raw = _read(root / "bundle-manifest.json", 8 * 1024 * 1024)
    manifest = json.loads(raw, object_pairs_hook=_unique)
    if type(manifest) is not dict:
        raise ValueError("Invalid source bundle manifest.")
    installer = _load_installer(root, manifest)
    installer.verify(root, manifest_bytes=raw)
    files = manifest["files"]
    if not set(SEALED_HELPERS).issubset(files):
        raise ValueError("The source bundle does not seal the complete local setup helpers.")
    if files[PREFIX + "install_windows.py"] != files["install_windows.py"]:
        raise ValueError("The native attachment helper must reuse the unchanged offline installer.")
    if manifest.get("bundled_python") is not True:
        raise ValueError("This setup requires the complete bundle with its included Python.")
    if os.path.lexists(root / ".venv"):
        raise ValueError("Use the original uninstalled source bundle.")
    if (manifest.get("bundled_native_runtime") or manifest.get("bundled_audio_runtime")
            or any(name.split("/", 1)[0].casefold() in ("native-runtime", "audio-runtime", "audio")
                   for name in files)):
        raise ValueError("Use the transferable base without native or audio runtime payloads.")
    applications = [name for name in files if name.startswith("wheelhouse/universal_research_library-")
                    and name.endswith(".whl")]
    if len(applications) != 1 or "application-source.json" not in files:
        raise ValueError("A source-bound application wheel is required.")
    proof_raw = installer._read_metadata(root, root / "application-source.json", MAX_LOCK,
                                         expected=files["application-source.json"])
    proof = json.loads(proof_raw, object_pairs_hook=_unique)
    if (type(proof) is not dict
            or not all(isinstance(manifest.get(key), str) and len(manifest[key]) == 40
                       and proof.get(key) == manifest[key] for key in ("source_commit", "source_tree"))
            or proof.get("wheel_sha256") != files[applications[0]]
            or proof.get("project_name") != "universal-research-library"
            or not isinstance(proof.get("project_version"), str)
            or not proof["project_version"]
            or type(proof.get("payload_files")) is not int or proof["payload_files"] <= 0
            or type(proof.get("required_runtime_files")) is not int
            or not 0 < proof["required_runtime_files"] <= proof["payload_files"]):
        raise ValueError("The application wheel does not match the recorded source provenance.")
    inputs = _inputs(root, manifest, installer)
    return {"root": root, "raw": raw, "manifest": manifest, "installer": installer,
            "proof": proof, "wheel": applications[0], "inputs": inputs}


def _unchanged(plan):
    root, installer, files = plan["root"], plan["installer"], plan["manifest"]["files"]
    if installer._read_metadata(root, root / "bundle-manifest.json", installer.MAX_MANIFEST) != plan["raw"]:
        raise ValueError("The source bundle manifest changed after admission.")
    for name in (*SEALED_HELPERS, "install_windows.py", "application-source.json", plan["wheel"],
                 "runtime/python.exe"):
        if installer._file_digest(root, root / name) != files[name]:
            raise ValueError("A sealed setup input changed after admission: " + name)


def _output(value, source):
    output = _path(value)
    if os.path.lexists(output):
        raise FileExistsError("Choose a new output folder; existing data is never overwritten.")
    if output.is_relative_to(source) or source.is_relative_to(output):
        raise ValueError("The new output must stay outside the original source bundle.")
    return output.resolve(strict=False)


def _default_output():
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise ValueError("LOCALAPPDATA is unavailable. Choose a new folder with --output.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Path(base) / "Resonance" / "installations" / (stamp + "-" + uuid4().hex[:8])


def _require_host(plan):
    if sys.platform != "win32" or struct.calcsize("P") != 8 or sys.version_info[:2] != (3, 11):
        raise ValueError("Local installation requires the bundle's Windows x64 CPython 3.11.")
    if not os.path.samefile(sys.executable, plan["root"] / "runtime/python.exe"):
        raise ValueError("Start SetupOnThisPC.cmd with the Python included in the original bundle.")


def _remote_url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("The setup download left its reviewed HTTPS hosts.")
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 3

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _remote_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _opener():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                      urllib.request.HTTPSHandler(context=context))


def _publish_download(stage, destination):
    # Already loaded from the admitted first-party wheel before any download.
    from carr_library.file_publication import publish_file_no_replace
    publish_file_no_replace(stage, destination)


def _download(record, directory):
    _path(directory)
    destination = directory / record["name"]
    if (PurePosixPath(record["name"]).name != record["name"] or "\\" in record["name"]
            or type(record["bytes"]) is not int or not 0 < record["bytes"] <= 8 * 1024 * 1024):
        raise ValueError("Invalid fixed setup download.")
    if os.path.lexists(destination):
        raise FileExistsError("A setup download destination already exists.")
    request = urllib.request.Request(_remote_url(record["url"]),
        headers={"User-Agent": "Resonance-explicit-local-install/1", "Accept-Encoding": "identity"})
    descriptor, name = tempfile.mkstemp(prefix=".download-", suffix=".partial", dir=directory)
    stage, owned = Path(name), os.fstat(descriptor)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            checksum, count = hashlib.sha256(), 0
            deadline = time.monotonic() + DOWNLOAD_SECONDS
            with _opener().open(request, timeout=15) as response:
                _remote_url(response.geturl())
                if getattr(response, "status", 200) != 200:
                    raise ValueError("The setup server did not return a complete response.")
                while True:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("The setup download exceeded its time budget.")
                    block = response.read1(min(1024 * 1024, record["bytes"] - count + 1))
                    if not block:
                        break
                    count += len(block)
                    if count > record["bytes"]:
                        raise ValueError("The setup download exceeded its pinned byte count.")
                    if shutil.disk_usage(directory).free < RESERVE_BYTES + len(block):
                        raise OSError("The setup download stopped to retain the free disk reserve.")
                    checksum.update(block)
                    stream.write(block)
                if time.monotonic() >= deadline:
                    raise TimeoutError("The setup download exceeded its time budget.")
            if count != record["bytes"] or checksum.hexdigest() != record["sha256"]:
                raise ValueError("The setup download failed its exact size or SHA-256 check.")
            stream.flush()
            os.fsync(stream.fileno())
        if _identity(_plain(stage))[:2] != _identity(owned)[:2]:
            raise ValueError("The owned setup download stage was replaced.")
        # Reuse the application's atomic exclusive rename, including Windows
        # filesystems without hard-link support. A competing destination stays.
        _publish_download(stage, destination)
        if hashlib.sha256(_read(destination, record["bytes"])).hexdigest() != record["sha256"]:
            raise ValueError("The setup download changed during publication.")
        return destination
    finally:
        if os.path.lexists(stage):
            current = stage.lstat()
            if (current.st_dev, current.st_ino) == (owned.st_dev, owned.st_ino):
                stage.unlink()


def _clean_environment():
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("PYTHON", "PIP_", "CARR_"))
           and key.upper() not in ("SSLKEYLOGFILE", "VIRTUAL_ENV")}
    # ensurepip starts another interpreter without forwarding our -X utf8 flag.
    # Set our own UTF-8 policy after removing inherited Python overrides.
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1", PYTHONSAFEPATH="1",
               PIP_NO_INDEX="1", PIP_CONFIG_FILE=os.devnull, ORT_DISABLE_TELEMETRY="1",
               HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1",
               DO_NOT_TRACK="1")
    return env


def _copy_wheel(plan, destination):
    installer, root = plan["installer"], plan["root"]
    source = root / plan["wheel"]
    before = installer._file_info(root, source)
    with installer._snapshot_reader(root, source, before) as source_stream:
        with destination.open("xb") as target:
            remaining = before.st_size
            while remaining:
                chunk = source_stream.read(min(remaining, 1024 * 1024))
                if not chunk:
                    raise ValueError("The admitted application wheel shortened while copying.")
                remaining -= len(chunk)
                target.write(chunk)
            if source_stream.read(1):
                raise ValueError("The admitted application wheel grew while copying.")
            target.flush()
            os.fsync(target.fileno())
    if installer._file_digest(destination.parent, destination) != plan["proof"]["wheel_sha256"]:
        raise ValueError("The application wheel changed while preparing the helper environment.")


def _job_factory(wheel):
    # This first-party module is pure Python. Import from the admitted wheel
    # before creating any child; Windows job ownership covers even venv/pip.
    if any(name == "carr_library" or name.startswith("carr_library.") for name in sys.modules):
        raise ValueError("Start the setup in a fresh isolated bundled Python process.")
    sys.path.insert(0, str(wheel))
    module = importlib.import_module("carr_library.audio.windows_job")
    importlib.import_module("carr_library.audio.cleanup")
    return module.JobProcess


def _run(arguments, *, stage, work, factory, receipt, timeout=600):
    log = work / (stage + ".log")
    row = {"name": stage, "status": "RUNNING", "log": str(log)}
    receipt["steps"].append(row)
    labels = {
        "helper-venv": "Підготовка встановлення",
        "helper-pip": "Підготовка інструментів встановлення",
        "helper-wheel-install": "Перевірка допоміжних компонентів",
        "native-prepare": "Перевірка системних бібліотек",
        "native-attach": "Підготовка нового локального комплекту",
        "offline-install": "Встановлення Resonance офлайн",
        "local-audio": "Підготовка локального аудіо",
    }
    print("Resonance: " + labels.get(stage, stage) + "...", flush=True)
    process = None
    with log.open("xb") as stream:
        try:
            process = factory([str(value) for value in arguments], cwd=str(work),
                              env=_clean_environment(), stdout=stream, stderr=stream)
            _RETAINED_PROCESSES.append(process)
            deadline = time.monotonic() + timeout
            while True:
                if os.fstat(stream.fileno()).st_size > LOG_BYTES:
                    raise ValueError("The setup process exceeded its log byte budget.")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("The setup process exceeded its time budget.")
                try:
                    code = process.wait(timeout=min(1, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
            if os.fstat(stream.fileno()).st_size > LOG_BYTES:
                raise ValueError("The setup process exceeded its log byte budget.")
            row["exit_code"] = code
            if code:
                raise RuntimeError(stage + " failed; inspect " + str(log))
            row["status"] = "PASS"
        except BaseException:
            row["status"] = "FAIL"
            raise
        finally:
            if process is not None:
                # A failed close retains ownership and propagates failure.
                # No folder is deleted, no replacement install is attempted.
                try:
                    process.close()
                except BaseException:
                    row["status"] = "CLEANUP_PENDING"
                    receipt["process_cleanup"] = "UNCONFIRMED"
                    raise
                _RETAINED_PROCESSES.remove(process)


def _receipt(output, owned, report):
    current = _plain(output, directory=True)
    if (current.st_dev, current.st_ino) != (owned.st_dev, owned.st_ino):
        raise ValueError("The owned setup folder was replaced; no report was written there.")
    path = output / "local-install-receipt.json"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, ensure_ascii=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _verified_recovery_paths(plan, bundle, completed):
    """Recheck the live installation before offering its launch/retry paths.

    A saved receipt is not installation authority. Bind the bundle to the
    successful install's manifest and retain its completion/interpreter files.
    """
    installer = plan["installer"]
    raw = completed["manifest"]
    installer._read_metadata(bundle, bundle / "bundle-manifest.json", installer.MAX_MANIFEST,
                             expected=hashlib.sha256(raw).hexdigest())
    installer.verify(bundle, manifest_bytes=raw)
    for name, (identity, digest) in completed["witnesses"].items():
        path = bundle / name
        if (_identity(_plain(path)) != identity
                or installer._file_digest(bundle, path) != digest):
            raise ValueError("The completed installation changed during audio setup.")
    manifest = installer._manifest(bundle, raw)
    launcher = "ResearchLibrary.exe" if manifest.get("bundled_launcher") else "ResearchLibrary.cmd"
    if not {launcher, "SetupLocalAudio.cmd"}.issubset(manifest["files"]):
        raise ValueError("The installed launch or audio setup command is not sealed.")
    _unchanged(plan)
    return str(bundle / launcher), str(bundle / "SetupLocalAudio.cmd")


def _install(plan, output, *, with_audio=False):
    _require_host(plan)
    output = _output(output, plan["root"])
    _unchanged(plan)
    ancestor = output.parent
    while not ancestor.exists():
        ancestor = ancestor.parent
    files, installer, root = plan["manifest"]["files"], plan["installer"], plan["root"]
    # Allow for copied source payload, expanded installed wheels, and helpers.
    payload_bytes = sum(installer._file_info(root, root / name).st_size for name in files)
    wheel_bytes = sum(installer._file_info(root, root / name).st_size
                      for name in files if name.startswith("wheelhouse/"))
    if shutil.disk_usage(ancestor).free < payload_bytes + 4 * wheel_bytes + RESERVE_BYTES:
        raise OSError("Not enough free space for the separate bundle, installed wheels and disk reserve.")
    output.parent.mkdir(parents=True, exist_ok=True)
    _path(output.parent)
    output.mkdir(mode=0o700, exist_ok=False)
    owned = _plain(output, directory=True)
    bundle, work = output / "bundle", output / ".setup"
    report = {
        "schema": 1, "status": "FAIL", "installation": "NOT_RUN",
        "audio": "NOT_REQUESTED" if not with_audio else "NOT_RUN",
        "source_commit": plan["proof"]["source_commit"], "source_tree": plan["proof"]["source_tree"],
        "wheel_sha256": plan["proof"]["wheel_sha256"], "source_bundle": str(root),
        "source_manifest_sha256": hashlib.sha256(plan["raw"]).hexdigest(),
        "bundle": str(bundle), "installed_python": str(bundle / ".venv/Scripts/python.exe"),
        "inputs": list(plan["inputs"]), "steps": [], "process_cleanup": "CONFIRMED",
        "public_signing": "NOT_PROVIDED",
    }
    completed = None
    try:
        work.mkdir(mode=0o700)
        downloads = work / "downloads"
        downloads.mkdir()
        wheel = downloads / Path(plan["wheel"]).name
        _copy_wheel(plan, wheel)
        factory = _job_factory(wheel)
        acquired = [_download(record, downloads) for record in plan["inputs"]]
        _unchanged(plan)
        python = root / "runtime/python.exe"
        helper_env = work / "helper-environment"
        helper_python = helper_env / "Scripts/python.exe"
        _run([python, "-I", "-B", "-X", "utf8", "-m", "venv", "--without-pip", "--copies", helper_env],
             stage="helper-venv", work=work, factory=factory, receipt=report)
        _run([helper_python, "-B", "-X", "utf8", "-s", "-P", "-m", "ensurepip",
              "--upgrade", "--default-pip"],
             stage="helper-pip", work=work, factory=factory, receipt=report)
        helper_lock = work / "helper-install.lock"
        with helper_lock.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(wheel.as_uri() + " --hash=sha256:" + plan["proof"]["wheel_sha256"] + "\n")
            stream.write(acquired[0].as_uri() + " --hash=sha256:" + HELPER_WHEEL["sha256"] + "\n")
        _run([helper_python, "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated",
              "--disable-pip-version-check", "install", "--no-index", "--only-binary=:all:",
              "--require-hashes", "--no-cache-dir", "--no-deps", "-r", helper_lock],
             stage="helper-wheel-install", work=work, factory=factory, receipt=report)
        _unchanged(plan)
        prepared = work / "native-runtime"
        _run([helper_python, "-I", "-B", "-X", "utf8", root / (PREFIX + "prepare_native_runtime.py"),
              "--package", acquired[1], "--output", prepared],
             stage="native-prepare", work=work, factory=factory, receipt=report)
        _unchanged(plan)
        _run([helper_python, "-I", "-B", "-X", "utf8", root / (PREFIX + "add_native_runtime.py"),
              "--bundle", root, "--native-runtime", prepared, "--output", bundle],
             stage="native-attach", work=work, factory=factory, receipt=report)
        installer.verify(bundle)
        attached = installer._manifest(bundle)
        if (attached.get("bundled_native_runtime") is not True
                or any(attached.get(key) != plan["manifest"][key] for key in ("source_commit", "source_tree"))
                or any(attached["files"].get(name) != files[name]
                       for name in (plan["wheel"], "application-source.json", "install_windows.py"))):
            raise ValueError("Native attachment did not preserve the admitted source and wheel.")
        report["installation"] = "FAIL"
        _run([bundle / "runtime/python.exe", "-I", "-B", "-X", "utf8", bundle / "install_windows.py"],
             stage="offline-install", work=work, factory=factory, receipt=report, timeout=1800)
        _plain(bundle / ".venv/.installation-complete")
        _plain(bundle / ".venv/Scripts/python.exe")
        installer.verify(bundle)
        _unchanged(plan)
        report["installation"] = "PASS"
        installed_manifest = installer._read_metadata(
            bundle, bundle / "bundle-manifest.json", installer.MAX_MANIFEST)
        report["installed_manifest_sha256"] = hashlib.sha256(installed_manifest).hexdigest()
        report["launcher"] = str(bundle / ("ResearchLibrary.exe" if attached.get("bundled_launcher")
                                         else "ResearchLibrary.cmd"))
        if with_audio:
            completed = {
                "manifest": installed_manifest,
                "witnesses": {
                    name: (_identity(_plain(bundle / name)), installer._file_digest(bundle, bundle / name))
                    for name in (".venv/.installation-complete", ".venv/Scripts/python.exe")
                },
            }
            report["audio"] = "FAIL"
            audio = output / "audio"
            _run([bundle / ".venv/Scripts/python.exe", "-I", "-B", "-X", "utf8",
                  bundle / "tools/audio-setup/setup_local_audio.py", "--download", "--output", audio],
                 stage="local-audio", work=work, factory=factory, receipt=report, timeout=900)
            audio_module = importlib.import_module("carr_library.audio.runtime")
            audio_manifest = audio_module.verify_runtime(audio / "runtime")
            report["audio"] = "PASS"
            report["audio_runtime"] = str(audio / "runtime")
            report["ffmpeg"] = str(audio / "runtime/ffmpeg.exe")
            report["audio_archive_sha256"] = audio_manifest["archive_sha256"]
            report["audio_source_commit"] = audio_manifest["source_commit"]
        report["status"] = "PASS"
        return report
    except BaseException as error:
        report["error"] = type(error).__name__ + ": " + str(error)
        if isinstance(error, KeyboardInterrupt):
            report["status"] = "INTERRUPTED"
        if (isinstance(error, Exception) and completed is not None
                and report["installation"] == "PASS" and report["audio"] == "FAIL"
                and report["process_cleanup"] == "CONFIRMED"):
            try:
                launcher, audio_setup = _verified_recovery_paths(plan, bundle, completed)
            except Exception as recovery_error:
                report["launch_recovery"] = "UNCONFIRMED"
                report["launch_recovery_error"] = type(recovery_error).__name__ + ": " + str(recovery_error)
            else:
                report["launch_recovery"] = "VERIFIED"
                # The finally block must publish the original failed receipt
                # successfully before this outcome reaches the command line.
                raise _OptionalAudioSetupError(
                    error, launcher=launcher, audio_setup=audio_setup,
                    receipt=str(output / "local-install-receipt.json")) from error
        raise
    finally:
        _receipt(output, owned, report)


def _show_plan(plan, output, with_audio):
    print("Resonance: встановлення на цьому комп’ютері")
    print("Нова папка програми: " + str(output / "bundle"))
    print("Версія вихідного коду: " + plan["proof"]["source_commit"])
    for record in plan["inputs"]:
        print("Завантаження: " + record["url"])
        print("Байтів: " + str(record["bytes"]) + "; SHA-256: " + record["sha256"])
    if with_audio:
        audio_name = "tools/audio-setup/audio-runtime/source-lock.json"
        audio_raw = plan["installer"]._read_metadata(plan["root"], plan["root"] / audio_name,
            MAX_LOCK, expected=plan["manifest"]["files"][audio_name])
        archive = json.loads(audio_raw, object_pairs_hook=_unique)["archive"]
        print("Також завантажити FFmpeg FULL після встановлення: " + archive["url"])
        print("Байтів: " + str(archive["size_bytes"]) + "; SHA-256: " + archive["sha256"])
        print("Окрема папка аудіокомпонента: " + str(output / "audio"))
    print("Оригінальні умови використання зберігаються. Початковий комплект не змінюється.")
    print("Підготовлена програма з цими компонентами призначена для встановлення на цьому ПК.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New local work folder; installation is its bundle subfolder.")
    parser.add_argument("--with-audio", action="store_true", help="Also consent to existing owner-local FFmpeg FULL setup.")
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument("--interactive", action="store_true", help="Require YES before download or installation.")
    consent.add_argument("--download", action="store_true", help="Explicit consent to pinned downloads and installation.")
    args = parser.parse_args(argv)
    try:
        if HERE.name != "install-setup" or HERE.parent.name != "tools":
            raise ValueError("Run the sealed setup helper from the complete original Windows bundle.")
        plan = _admit(HERE.parent.parent)
        output = _output(args.output if args.output is not None else _default_output(), plan["root"])
        _show_plan(plan, output, args.with_audio)
        if not args.download:
            if not args.interactive:
                print("Plan only: no downloads, processes or folders are created.")
                return 0
            if input("Введіть YES, щоб завантажити перелічені файли та встановити програму: ").strip() != "YES":
                print("Cancelled before download or installation.")
                return 0
        report = _install(plan, output, with_audio=args.with_audio)
        print("Встановлення завершено. Відкрийте: " + report["launcher"])
        print("Звіт про встановлення: " + str(output / "local-install-receipt.json"))
        if report["audio"] == "PASS":
            print("Локальний аудіокомпонент підготовлено: " + report["audio_runtime"])
        return 0
    except EOFError:
        print("Cancelled: no confirmation was received.")
        return 0
    except KeyboardInterrupt:
        print("\nInterrupted. Keep the new folder and logs; retry with a different new folder.", file=sys.stderr)
        return 130
    except _OptionalAudioSetupError as error:
        print("Resonance встановлено / Resonance is installed.", file=sys.stderr)
        print("Запуск / Open: " + error.launcher, file=sys.stderr)
        print("Підготовка FFmpeg не завершилася / FFmpeg setup failed: " + str(error), file=sys.stderr)
        print("Повторіть лише підготовку аудіо / Retry only audio setup: " + error.audio_setup,
              file=sys.stderr)
        print("Звіт і журнали збережено / Receipt and logs retained: " + error.receipt, file=sys.stderr)
        return 1
    except Exception as error:
        print("Local installation failed: " + type(error).__name__ + ": " + str(error), file=sys.stderr)
        print("Keep any new folder and its receipt/logs. Choose a new folder for a retry.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
