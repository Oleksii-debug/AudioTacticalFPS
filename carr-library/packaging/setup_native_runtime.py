"""Install the fixed desktop runtime on the owner's Windows computer.

The transferable core contains no supplemental Microsoft DLLs. Explicit setup
downloads the two reviewed bootstrap inputs directly, keeps their notices, and
reuses prepare_native_runtime, add_native_runtime and install_windows. Without
--download or interactive confirmation this command is read-only.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import importlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import ssl
import stat
import struct
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from zipfile import ZipFile
import zipimport


HERE = Path(__file__).absolute().parent
SOURCE_LOCK_SHA256 = "3785f3f70973df00b4bde67191e67d094fbb0d58b9f2065dcc919a6e1df1a3ad"
BOOTSTRAP = {
    "name": "zstandard-0.25.0-cp311-cp311-win_amd64.whl",
    "url": "https://files.pythonhosted.org/packages/43/a3/c6155f5c1cce691cb80dfd38627046e50af3ee9ddc5d0b45b9b063bfb8c9/zstandard-0.25.0-cp311-cp311-win_amd64.whl",
    "size": 506183,
    "sha256": "daab68faadb847063d0c56f361a289c4f268706b598afbf9ad113cbe5c38b6b2",
}
DOWNLOAD_HOSTS = frozenset(("conda.anaconda.org", "files.pythonhosted.org"))
DOWNLOAD_SECONDS = 120


def load(name, path):
    spec = importlib.util.spec_from_file_location("carr_local_native_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def installation_root():
    if HERE.name == "native-setup" and HERE.parent.name == "tools":
        return HERE.parent.parent
    raise ValueError("Run Install.cmd from the extracted Windows package.")


def _require_windows():
    if sys.platform != "win32" or struct.calcsize("P") != 8 or sys.version_info[:2] != (3, 11):
        raise ValueError("Use the bundled Windows x64 CPython 3.11 runtime.")


def _absolute(path):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Use an absolute local path without parent traversal.")
    return path


def _directory(path):
    for selected in (path, *path.parents):
        info = selected.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("Setup requires ordinary local directories.")


def _read(path, limit):
    path = _absolute(path)
    _directory(path.parent)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Setup input must be an ordinary bounded file.")
    stamp = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns,
                           value.st_ctime_ns, value.st_nlink)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if stamp(os.fstat(stream.fileno())) != stamp(info):
            raise ValueError("Setup input changed before reading.")
        raw = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    if (len(raw) != info.st_size or len(raw) > limit or stamp(after) != stamp(info)
            or stamp(path.lstat()) != stamp(info)):
        raise ValueError("Setup input changed while reading.")
    return raw


def inputs(root):
    """Admit the whole sealed core before importing its application or helpers."""
    root = _absolute(root)
    _directory(root)
    verifier = load("installer", root / "install_windows.py")
    raw = verifier._read_metadata(root, root / "bundle-manifest.json", verifier.MAX_MANIFEST)
    manifest = verifier._manifest(root, raw)
    verifier.verify(root, manifest_bytes=raw)
    if not manifest.get("bundled_python"):
        raise ValueError("Local native setup requires the complete bundled Python package.")
    if manifest.get("bundled_native_runtime"):
        raise ValueError("This package already contains its native runtime. Run Install.cmd directly.")
    wheels = [name for name in manifest["files"]
              if name.startswith("wheelhouse/universal_research_library-") and name.endswith(".whl")]
    if len(wheels) != 1:
        raise ValueError("The sealed package must contain exactly one application wheel.")
    required = {"setup_native_runtime.py", "prepare_native_runtime.py", "add_native_runtime.py", "install_windows.py",
                "native-runtime/source-lock.json", "native-runtime/pe-compatibility.json", "native-runtime/README.txt"}
    if not {"tools/native-setup/" + name for name in required} <= manifest["files"].keys():
        raise ValueError("The sealed native setup helper inventory is incomplete.")
    for name in required:
        if _read(HERE / name, 1024 * 1024) != verifier._read_metadata(
                root, root / "tools/native-setup" / name, 1024 * 1024,
                expected=manifest["files"]["tools/native-setup/" + name]):
            raise ValueError("Native setup must use the sealed helper files.")
    lock_raw = _read(HERE / "native-runtime/source-lock.json", 64 * 1024)
    if hashlib.sha256(lock_raw).hexdigest() != SOURCE_LOCK_SHA256:
        raise ValueError("The native source lock differs from the reviewed package.")
    lock = verifier._decode_metadata(lock_raw)
    package = dict(lock["package"], name=Path(urllib.parse.urlsplit(lock["package"]["url"]).path).name)
    return verifier, manifest, raw, root / wheels[0], package


def _remote_url(url):
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("Native setup download left its reviewed HTTPS hosts.")
    return url


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _remote_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _opener():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                      urllib.request.HTTPSHandler(context=context))


def _verified_archive(path, record):
    raw = _read(_absolute(path), record["size"])
    if len(raw) != record["size"] or hashlib.sha256(raw).hexdigest() != record["sha256"]:
        raise ValueError("Native setup archive differs from its pinned size or checksum: " + record["name"])
    return raw


def _archive(record, destination, selected=None):
    if selected is not None:
        raw = _verified_archive(selected, record)
    else:
        started = time.monotonic()
        request = urllib.request.Request(_remote_url(record["url"]),
            headers={"User-Agent": "Resonance-explicit-native-setup/1", "Accept-Encoding": "identity"})
        with _opener().open(request, timeout=15) as response:
            if response.status != 200:
                raise ValueError("Native setup download did not return a complete archive.")
            _remote_url(response.geturl())
            chunks, total = [], 0
            while True:
                if time.monotonic() - started > DOWNLOAD_SECONDS:
                    raise TimeoutError("Native setup download exceeded its time budget.")
                block = response.read(min(65536, record["size"] + 1 - total))
                if not block:
                    break
                total += len(block)
                if total > record["size"]:
                    raise ValueError("Native setup download exceeds its pinned size.")
                chunks.append(block)
            raw = b"".join(chunks)
        if len(raw) != record["size"] or hashlib.sha256(raw).hexdigest() != record["sha256"]:
            raise ValueError("Native setup download differs from its pinned size or checksum.")
    with destination.open("xb") as stream:
        stream.write(raw)
    return destination


def _extract_bootstrap(raw, output, verifier):
    """Extract admitted bytes of the small bootstrap wheel, with its notices."""
    output.mkdir()
    with ZipFile(BytesIO(raw)) as archive:
        members = archive.infolist()
        if not 1 <= len(members) <= 256 or sum(item.file_size for item in members) > 8 * 1024 * 1024:
            raise ValueError("The bootstrap wheel exceeds its extraction budget.")
        names = {item.filename: "0" * 64 for item in members}
        if len(names) != len(members):
            raise ValueError("The bootstrap wheel has duplicate members.")
        verifier._inventory_paths(names)
        for item in members:
            relative = verifier._relative_path(item.filename)
            mode = stat.S_IFMT(item.external_attr >> 16)
            if item.is_dir() or mode not in (0, stat.S_IFREG):
                raise ValueError("The bootstrap wheel has a non-file member.")
            target = output.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(archive.read(item))


@contextmanager
def _bootstrap(application, directory):
    original = list(sys.path)
    try:
        sys.path[:0] = [str(application), str(directory)]
        # Legacy source preparers add HERE.parent / "src". Import the regular
        # application package now, before they can put an unlisted tools/src
        # ahead of this wheel. Its authenticated package path also binds later
        # relative imports to the same admitted archive.
        package = importlib.import_module("carr_library")
        loader = package.__loader__
        normal = lambda value: os.path.normcase(os.path.abspath(value))
        expected_package = application / "carr_library"
        if (not isinstance(loader, zipimport.zipimporter)
                or normal(loader.archive) != normal(application)
                or normal(package.__file__) != normal(expected_package / "__init__.py")
                or [normal(path) for path in package.__path__] != [normal(expected_package)]):
            raise ValueError("Native setup did not import the exact sealed application wheel.")
        yield
    finally:
        sys.path[:] = original


def _run_owned(arguments, root):
    from carr_library.audio.capture_process import run_process, wait_for_cleanup
    from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(("PYTHON", "PIP_"))}
    environment.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1")
    try:
        result = run_process(arguments, cwd=root, env=environment,
                             budget=AudioBudget(timeout=1800, max_log_bytes=16 * 1024 * 1024),
                             owned_tree=True, allow_failure=True)
    except AudioCleanupPending as error:
        wait_for_cleanup(error)
        raise
    for stream, raw in ((sys.stdout, result.stdout), (sys.stderr, result.stderr)):
        if raw:
            print(raw.decode("utf-8", errors="replace"), file=stream, end="", flush=True)
    return result


def _run_installer(root):
    result = _run_owned([str(root / "runtime/python.exe"), "-I", "-B", "-X", "utf8",
                         str(root / "install_windows.py")], root)
    if result.returncode:
        raise RuntimeError("The local installer did not complete. Its new folder is retained for inspection.")
    if not (root / ".venv/.installation-complete").is_file():
        raise RuntimeError("The local installer did not publish its completion marker.")


def _worker(root, output, work, install):
    """The owned child releases its loaded bootstrap DLL before parent cleanup."""
    _require_windows()
    verifier, _manifest, original, application, record = inputs(root)
    archive = work / record["name"]
    _verified_archive(archive, record)
    wheel_raw = _verified_archive(work / BOOTSTRAP["name"], BOOTSTRAP)
    libraries = work / "bootstrap"
    _extract_bootstrap(wheel_raw, libraries, verifier)
    with _bootstrap(application, libraries):
        native = load("prepare", HERE / "prepare_native_runtime.py")
        attach = load("attach", HERE / "add_native_runtime.py")
        runtime = work / "native-runtime"
        native.prepare(archive, runtime)
        result = attach.attach_runtime(root, runtime, output)
        if install:
            _run_installer(output)
    result["status"] = "INSTALLED" if install else "PREPARED_LOCAL_BUNDLE"
    result["source_manifest_sha256"] = hashlib.sha256(original).hexdigest()
    result["transfer_authorized"] = False
    with (work / "result.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, indent=2)


def prepare(root, output, *, package=None, bootstrap_wheel=None, install=False):
    _require_windows()
    root = _absolute(root)
    verifier, manifest, original, application, record = inputs(root)
    output = _absolute(output)
    if os.path.lexists(output) or output.is_relative_to(root) or root.is_relative_to(output):
        raise ValueError("Choose a new application folder outside the extracted source package.")
    parent = output.parent
    while not os.path.lexists(parent):
        parent = parent.parent
    _directory(parent)
    needed = sum((root / name).stat().st_size for name in manifest["files"]) + 1024 * 1024 * 1024
    if shutil.disk_usage(parent).free < needed:
        raise OSError("Not enough space for the new program copy and its installed environment.")
    output.parent.mkdir(parents=True, exist_ok=True)
    _directory(output.parent)
    with tempfile.TemporaryDirectory(prefix="resonance-native-", dir=output.parent) as temporary:
        work = Path(temporary)
        _archive(record, work / record["name"], package)
        _archive(BOOTSTRAP, work / BOOTSTRAP["name"], bootstrap_wheel)
        verifier.verify(root, manifest_bytes=original)
        arguments = [str(root / "runtime/python.exe"), "-I", "-B", "-X", "utf8",
                     str(HERE / "setup_native_runtime.py"), "--worker", str(root),
                     str(output), str(work), "install" if install else "prepare"]
        with _bootstrap(application, work):
            completed = _run_owned(arguments, root)
        if completed.returncode:
            raise RuntimeError("The setup worker failed. Any new program folder is retained for inspection.")
        result = verifier._decode_metadata(_read(work / "result.json", 1024 * 1024))
        if (result.get("status") != ("INSTALLED" if install else "PREPARED_LOCAL_BUNDLE")
                or result.get("source_manifest_sha256") != hashlib.sha256(original).hexdigest()
                or result.get("output") != str(output) or result.get("transfer_authorized") is not False):
            raise ValueError("The setup worker returned a different installation identity.")
        target = verifier._read_metadata(output, output / "bundle-manifest.json", verifier.MAX_MANIFEST)
        if hashlib.sha256(target).hexdigest() != result.get("manifest_sha256"):
            raise ValueError("The local bundle differs from its setup receipt.")
        verifier.verify(output, manifest_bytes=target)
        verifier.verify(root, manifest_bytes=original)
    return result


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == "--worker":
        if len(arguments) != 5 or arguments[4] not in ("install", "prepare"):
            raise ValueError("Invalid internal setup arguments.")
        _worker(*(_absolute(value) for value in arguments[1:4]), arguments[4] == "install")
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New local program folder.")
    parser.add_argument("--package", type=Path, help="Previously downloaded exact native archive.")
    parser.add_argument("--bootstrap-wheel", type=Path, help="Previously downloaded exact zstandard bootstrap wheel.")
    parser.add_argument("--install", action="store_true", help="Run the existing offline installer after preparation.")
    parser.add_argument("--launch", action="store_true", help="Open the installed application after successful verification.")
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument("--interactive", action="store_true")
    consent.add_argument("--download", action="store_true", help="Explicit unattended preparation of the fixed inputs.")
    args = parser.parse_args(arguments)
    if args.launch and not args.install:
        parser.error("--launch requires --install.")
    try:
        root = installation_root()
        _verifier, manifest, _raw, _application, record = inputs(root)
        if args.output is None:
            base = os.environ.get("LOCALAPPDATA")
            if not base:
                raise ValueError("Choose the new program directory with --output.")
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            output = _absolute(Path(base) / "Programs" / ("Resonance-" + stamp))
        else:
            output = _absolute(args.output)
        print("Резонанс: встановлення програми / Resonance installation")
        print("Нова папка програми / New application folder: " + str(output))
        selected_inputs = ((record, args.package), (BOOTSTRAP, args.bootstrap_wheel))
        if args.interactive:
            pending = sum(item["size"] for item, selected in selected_inputs if selected is None)
            print("Компоненти: Microsoft C++ Runtime і тимчасовий розпаковувач.")
            print("Components: Microsoft C++ Runtime and a temporary unpacker.")
            print("Завантаження / Download: " + str(pending) + " bytes.")
            if pending:
                print("Джерела / Sources: conda.anaconda.org, files.pythonhosted.org.")
        else:
            for item, selected in selected_inputs:
                print(("Local input: " + str(selected)) if selected else ("Download: " + item["url"]))
                print("Size: " + str(item["size"]) + " bytes; SHA-256: " + item["sha256"])
        print("Допоміжні компоненти будуть підготовлені на цьому комп'ютері разом з оригінальними ліцензіями.")
        print("The fixed components are prepared locally with their original licenses.")
        print("Бібліотеки й документи залишаться на своїх місцях. / Research data stays in its current location.")
        if not args.download:
            if not args.interactive:
                print("Plan only. Use --interactive to confirm or --download for explicit unattended setup.")
                return 0
            if input("Введіть ТАК або YES для встановлення / Type YES to continue: ").strip().upper() not in {"YES", "ТАК"}:
                print("Скасовано. / Cancelled before downloading or creating the program folder.")
                return 0
        print("Підготовка та перевірка програми. Зачекайте. / Preparing and checking the application. Please wait.", flush=True)
        result = prepare(root, output, package=args.package, bootstrap_wheel=args.bootstrap_wheel,
                         install=args.install)
        if not args.interactive:
            print(json.dumps(result, indent=2))
        launcher = output / ("ResearchLibrary.exe" if manifest.get("bundled_launcher") else "ResearchLibrary.cmd")
        print("Встановлення завершено. / Installation complete." if args.install else "Підготовку завершено. / Preparation complete.")
        print("Відкрийте / Open " + str(launcher))
        if args.launch:
            print("Відкриваємо програму. / Opening the application.", flush=True)
            try:
                os.startfile(str(launcher))
            except OSError as error:
                print("Програму встановлено, але автоматичний запуск не вдався. Відкрийте наведений вище шлях.")
                print("The installation is complete; automatic launch failed: " + str(error))
        return 0
    except EOFError:
        print("Cancelled before confirmation.")
        return 0
    except KeyboardInterrupt:
        print("\nSetup interrupted. Any new program folder is retained; research data is unchanged.")
        return 130
    except Exception as error:
        print("Local runtime setup failed: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
