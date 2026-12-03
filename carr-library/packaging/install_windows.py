"""Install the reviewed wheel bundle offline in a new local environment."""
from __future__ import annotations

import sys

# Direct script launches must also leave the hash-verified runtime unchanged.
# Supplied launchers use -B from interpreter startup, before even this file runs.
if __name__ == "__main__":
    sys.dont_write_bytecode = True

import hashlib
import json
import os
from contextlib import contextmanager
from os import close as _close_fd, fdopen as _fdopen, fstat as _fstat, open as _open_fd
import math
import re
import unicodedata
from pathlib import Path, PurePosixPath
import platform
import stat
import subprocess
import tempfile
import venv



SPELLCHECK_WHEEL = "spylls-0.1.7+carr.1-py2.py3-none-any.whl"
SPELLCHECK_SHA256 = "10b65cc18b2166c2fe4ae2aba1ee0839e7a0a4a0f5aa2a76d13ec653f9c71b66"


# Match the installed native-check inventory limits. The bootstrap has no
# application dependencies yet, so the file admission uses stdlib primitives.
MAX_MANIFEST = 8 * 1024 * 1024
MAX_INSTALL_LOCK = 1024 * 1024
MAX_FILES = 50000
MAX_PATHS = 2 * MAX_FILES
MAX_DEPTH = 64
_OPEN_FLAGS = (os.O_RDONLY | getattr(os, "O_BINARY", 0)
               | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
_OPTIONAL_FLAGS = ("bundled_python", "bundled_model", "bundled_ocr",
                   "bundled_native_runtime", "bundled_launcher", "bundled_audio_runtime")
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])", re.I)


def _unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate installation manifest key")
        value[key] = item
    return value


def _finite_number(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("nonfinite installation metadata number")
    return value


def _decode_metadata(raw):
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                           parse_constant=_finite_number, parse_float=_finite_number)
    except RecursionError:
        raise ValueError("installation metadata nesting exceeds its limit") from None
    # Use an iterative walk; the interpreter recursion setting is not the policy.
    pending = [(value, 1)]
    while pending:
        item, depth = pending.pop()
        if isinstance(item, (dict, list)):
            if depth > MAX_DEPTH:
                raise ValueError("installation metadata nesting exceeds its limit")
            children = item.values() if isinstance(item, dict) else item
            pending.extend((child, depth + 1) for child in children if isinstance(child, (dict, list)))
    return value


def _relative_path(name):
    if (type(name) is not str or not name or len(name) > 1024
            or any(c in name for c in '\\:<>"|?*')
            or any(unicodedata.category(c) in ("Cc", "Cs") for c in name)):
        raise ValueError("invalid manifest path")
    # Windows path limits are measured in UTF-16 code units, not Python code points.
    if len(name.encode("utf-16-le")) // 2 > 1024:
        raise ValueError("invalid manifest path")
    path = PurePosixPath(name)
    if (path.is_absolute() or path.as_posix() != name or not path.parts or len(path.parts) > MAX_DEPTH
            or any(part in (".", "..") or len(part.encode("utf-16-le")) // 2 > 240 or part.endswith((" ", "."))
                   or _DEVICE.fullmatch(part.split(".", 1)[0].rstrip(" ")) for part in path.parts)):
        raise ValueError("invalid manifest path")
    return path


def _path_key(name):
    # Match the delivery ZIP collision policy, including canonical Unicode aliases.
    return unicodedata.normalize("NFC", name).casefold()


def _inventory_paths(files):
    # Detect aliases at every prefix, not merely complete file names. Windows
    # may collapse different case spellings into one directory or file.
    seen = {}
    for name, digest in files.items():
        path = _relative_path(name)
        if (name.casefold() == "bundle-manifest.json" or type(digest) is not str
                or not re.fullmatch("[0-9a-f]{64}", digest)):
            raise ValueError("invalid manifest path or checksum")
        for index in range(1, len(path.parts) + 1):
            prefix = "/".join(path.parts[:index])
            entry = (prefix, index == len(path.parts))
            folded = _path_key(prefix)
            if folded not in seen and len(seen) >= MAX_PATHS:
                raise ValueError("installation inventory exceeds its path budget")
            if seen.setdefault(folded, entry) != entry:
                raise ValueError("ambiguous manifest path or file/directory collision")
    return files


def _plain(path, *, directory=False):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError("linked bundle paths or nonordinary files are not supported")
    return info


def _file_info(root, path):
    # Parents must be stable local directories; check the selected bundle root
    # and every intervening component before opening a leaf.
    _plain(root, directory=True)
    for parent in reversed(path.relative_to(root).parents):
        if parent.parts:
            _plain(root / parent, directory=True)
    return _plain(path)


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            getattr(info, "st_birthtime_ns", info.st_ctime_ns), info.st_nlink,
            getattr(info, "st_file_attributes", 0))


@contextmanager
def _snapshot_reader(root, path, before):
    descriptor = _open_fd(path, _OPEN_FLAGS)
    try:
        stream = _fdopen(descriptor, "rb")
    except BaseException:
        _close_fd(descriptor)
        raise
    expected = _identity(before)
    with stream:
        if _identity(_fstat(stream.fileno())) != expected:
            raise ValueError("bundle file changed before verification")
        yield stream
        if (_identity(_fstat(stream.fileno())) != expected
                or _identity(_file_info(root, path)) != expected):
            raise ValueError("bundle file changed during verification")


def _read_metadata(root, path, maximum, *, expected=None):
    before = _file_info(root, path)
    if not 0 < before.st_size <= maximum:
        raise ValueError("installation metadata exceeds its size budget or is empty")
    with _snapshot_reader(root, path, before) as stream:
        raw = stream.read(before.st_size + 1)
    if len(raw) != before.st_size:
        raise ValueError("installation metadata changed while reading")
    if expected is not None and hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("installation metadata checksum changed")
    return raw


def _manifest(root, raw=None):
    if raw is None:
        raw = _read_metadata(root, root / "bundle-manifest.json", MAX_MANIFEST)
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_MANIFEST:
        raise ValueError("invalid or oversized bundle manifest snapshot")
    manifest = _decode_metadata(raw)
    if (type(manifest) is not dict or type(manifest.get("schema")) is not int
            or manifest["schema"] != 1 or type(manifest.get("files")) is not dict
            or not 1 <= len(manifest["files"]) <= MAX_FILES
            or any(name in manifest and type(manifest[name]) is not bool for name in _OPTIONAL_FLAGS)):
        raise ValueError("invalid bundle manifest or optional component flags")
    if "target" in manifest and manifest["target"] != "Windows x64 / CPython 3.11":
        raise ValueError("invalid installation target")
    for name in ("source_commit", "source_tree"):
        if name in manifest and (type(manifest[name]) is not str
                                 or not re.fullmatch("[0-9a-f]{40}", manifest[name])):
            raise ValueError("invalid installation source identity")
    _inventory_paths(manifest["files"])
    return manifest


def _file_digest(root, path):
    before = _file_info(root, path)
    digest = hashlib.sha256()
    # A growing file may never keep the verifier reading indefinitely.
    with _snapshot_reader(root, path, before) as stream:
        remaining = before.st_size
        while remaining:
            chunk = stream.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise ValueError("bundle file shortened during verification")
            remaining -= len(chunk)
            digest.update(chunk)
        if stream.read(1):
            raise ValueError("bundle file grew during verification")
    return digest.hexdigest()


def _tree_files(root, tree):
    _plain(tree, directory=True)
    seen, files = set(), set()
    def failed(error):
        raise error
    for directory, dirs, names in os.walk(tree, followlinks=False, onerror=failed):
        for name, is_dir in [(name, True) for name in dirs] + [(name, False) for name in names]:
            path = Path(directory) / name
            relative = path.relative_to(root).as_posix()
            _relative_path(relative)
            if len(seen) >= MAX_FILES or _path_key(relative) in seen:
                raise ValueError("ambiguous or oversized runtime inventory")
            seen.add(_path_key(relative))
            _plain(path, directory=is_dir)
            if not is_dir:
                files.add(relative)
    return files


# This is the exact normalized output of build_windows_bundle.py, not a
# general pip requirements parser. Never let a bundle select arbitrary options,
# nested requirements, direct URLs, markers, extras or additional hashes.
_INSTALL_ROW = re.compile(rb"([a-z0-9]+(?:-[a-z0-9]+)*)==([0-9][0-9a-z.!+]*) --hash=sha256:([0-9a-f]{64})")


_SYSTEM_RUNTIME_DLLS = {
    b"wxpython": ("MSVCP140.dll",),
    b"onnxruntime": ("MSVCP140.dll", "MSVCP140_1.dll"),
}
_VC_REDIST_X64 = "https://aka.ms/vc14/vc_redist.x64.exe"


def _system_runtime_errors(names):
    """Probe actual system DLL loading without searching PATH or the bundle."""
    import ctypes
    from ctypes import wintypes

    system32_only = 0x00000800  # LOAD_LIBRARY_SEARCH_SYSTEM32
    kernel = ctypes.WinDLL("kernel32.dll", winmode=system32_only, use_last_error=True)
    directory = kernel.GetSystemDirectoryW
    directory.argtypes = (ctypes.POINTER(ctypes.c_wchar), wintypes.UINT)
    directory.restype = wintypes.UINT
    buffer = ctypes.create_unicode_buffer(32768)
    size = directory(buffer, len(buffer))
    if not 0 < size < len(buffer) or not Path(buffer.value).is_absolute():
        raise RuntimeError(
            "Windows не змогла визначити системну папку. Встановлення не почалося.\n"
            "Windows could not locate its system runtime directory. Installation has not started.")
    system = Path(buffer.value)
    load = kernel.LoadLibraryExW
    load.argtypes = (wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD)
    load.restype = wintypes.HMODULE
    release = kernel.FreeLibrary
    release.argtypes = (wintypes.HMODULE,)
    release.restype = wintypes.BOOL
    failures = []
    for name in names:
        # An absolute OS-derived path also avoids reusing a same-named DLL
        # loaded from an unrelated directory. Its dependencies use System32.
        handle = load(str(system / name), None, system32_only)
        if not handle:
            failures.append(f"{name} (Windows error {ctypes.get_last_error()})")
        elif not release(handle):
            raise RuntimeError("Windows could not finish its system runtime check.")
    return failures


def _check_system_native_runtime(manifest, install_plan, *, retry_command="Install.cmd"):
    """Catch a missing VC++ prerequisite before creating an incomplete venv."""
    if manifest.get("bundled_native_runtime", False):
        # verify() has already admitted this declared inventory. Its pinned
        # activation and real extension imports still run in native_checks.
        return
    packages = {match.group(1) for row in install_plan.splitlines()
                if (match := _INSTALL_ROW.fullmatch(row))}
    names = sorted({name for package in packages
                    for name in _SYSTEM_RUNTIME_DLLS.get(package, ())})
    if not names:
        return
    failures = _system_runtime_errors(names)
    if failures:
        raise RuntimeError(
            "Потрібен Microsoft Visual C++ v14 Redistributable (x64). "
            "Системні бібліотеки недоступні: " + ", ".join(failures) + ".\n"
            "Установіть або відновіть останню версію з офіційного сайту Microsoft: "
            + _VC_REDIST_X64 + "\n"
            "Потім знову запустіть " + retry_command + " у цій самій папці. "
            "Середовище програми ще не створено; дослідницькі дані не змінено.\n"
            "Microsoft Visual C++ v14 Redistributable (x64) is required. "
            "Install or repair the latest version from the Microsoft link above, "
            "then run " + retry_command + " again in the same folder. "
            "The application environment has not been created; research data is unchanged.")



def _offline_install_plan(root, files, *, verify_wheels=False):
    raw = _read_metadata(root, root / "install.lock", MAX_INSTALL_LOCK,
                         expected=files["install.lock"])
    if not raw.endswith(b"\n"):
        raise ValueError("installation lock is not the generated exact pin format")
    names, hashes = set(), set()
    for row in raw[:-1].split(b"\n"):
        match = _INSTALL_ROW.fullmatch(row)
        if not match:
            raise ValueError("installation lock contains an unapproved requirement or option")
        name, _, digest = match.groups()
        if name in names or digest in hashes:
            raise ValueError("installation lock contains a duplicate name or wheel digest")
        names.add(name)
        hashes.add(digest)
    wheels = {name: digest for name, digest in files.items() if name.startswith("wheelhouse/")}
    if (b"universal-research-library" not in names or len(wheels) != len(hashes)
            or {digest.encode("ascii") for digest in wheels.values()} != hashes
            or _tree_files(root, root / "wheelhouse") != set(wheels)
            or any(path.is_dir() for path in (root / "wheelhouse").iterdir())):
        raise ValueError("installation lock and wheel inventory differ")
    # Only the sealed wheel files are sources. Do not let pip browse a directory
    # that could gain an HTML index, and do not accept UNC/file-server URLs.
    links = []
    for name in sorted(wheels):
        relative = PurePosixPath(name)
        if len(relative.parts) != 2 or relative.suffix != ".whl":
            raise ValueError("installation wheel inventory contains a non-wheel source")
        path = root.joinpath(*relative.parts)
        _file_info(root, path)
        if verify_wheels and _file_digest(root, path) != wheels[name]:
            raise ValueError("installation wheel changed before pip admission")
        uri = path.as_uri()
        if not uri.startswith("file:///"):
            raise ValueError("installation wheel sources must be on a local path")
        links.append(("--find-links " + uri + "\n").encode("ascii"))
    plan = b"".join(links) + raw
    if len(plan) > MAX_MANIFEST:
        raise ValueError("generated installation plan exceeds its size budget")
    return plan


def _verify_spelling(root, files):
    declaration = "spelling-component.json"
    wheels = sorted(name for name in files if name.casefold().startswith("wheelhouse/spylls-"))
    selected = declaration in files
    if not selected:
        if wheels or os.path.lexists(root / declaration):
            raise ValueError("unannounced optional spelling component")
        return
    expected = "wheelhouse/" + SPELLCHECK_WHEEL
    if wheels != [expected] or files[expected] != SPELLCHECK_SHA256:
        raise ValueError("optional spelling requires the exact code-only wheel")
    raw = _read_metadata(root, root / declaration, 65536, expected=files[declaration])
    value = _decode_metadata(raw)
    if (type(value) is not dict or set(value) != {"wheel", "size", "sha256", "provenance"}
            or value["wheel"] != SPELLCHECK_WHEEL or value["size"] != 224323
            or type(value["size"]) is not int or value["sha256"] != SPELLCHECK_SHA256
            or type(value["provenance"]) is not dict
            or value["provenance"].get("version") != "0.1.7+carr.1"
            or value["provenance"].get("license") != "MPL-2.0"
            or (root / expected).stat().st_size != value["size"]
            or "notices/spelling/LICENSE" not in files
            or "notices/spelling/spellcheck-sbom.json" not in files
            or "runtime-sbom.cdx.json" not in files):
        raise ValueError("optional spelling component declaration is invalid")
    line = "spylls==0.1.7+carr.1 --hash=sha256:" + SPELLCHECK_SHA256
    lock = _read_metadata(root, root / "install.lock", 1024 * 1024, expected=files["install.lock"])
    selected_lines = [row.strip() for row in lock.decode("utf-8").splitlines()
                      if row.strip().casefold().startswith("spylls")]
    if selected_lines != [line]:
        raise ValueError("optional spelling differs from the sealed install lock")


def _verify_native_setup(root, files):
    """Admit the optional source-only bootstrap as one complete sealed tool.

    Legacy bundles without it remain installable. A partial tool must never
    look like a usable preparation route on a clean Windows installation.
    """
    directory = "tools/native-setup/"
    support = {
        "setup_local_native.py", "prepare_native_runtime.py", "add_native_runtime.py",
        "install_windows.py", "setup-dependencies.json", "native-runtime/source-lock.json",
        "native-runtime/pe-compatibility.json", "native-runtime/README.txt",
    }
    required = {"SetupLocalNative.cmd", "LOCAL_NATIVE_SETUP.txt"} | {
        directory + name for name in support
    }
    folded_required = {name.casefold() for name in required}
    selected = any(name.casefold() in folded_required or name.casefold().startswith(directory)
                   for name in files)
    if not selected:
        if (os.path.lexists(root / "SetupLocalNative.cmd")
                or os.path.lexists(root / "LOCAL_NATIVE_SETUP.txt")
                or os.path.lexists(root / "tools" / "native-setup")):
            raise ValueError("unannounced local native setup files")
        return
    if not required.issubset(files):
        raise ValueError("incomplete local native setup inventory")
    declared = {name for name in files if name.casefold().startswith(directory)}
    expected = {directory + name for name in support}
    if declared != expected or _tree_files(root, root / "tools" / "native-setup") != expected:
        raise ValueError("unexpected local native setup file")
    if files[directory + "install_windows.py"] != files["install_windows.py"]:
        raise ValueError("local native setup requires the same sealed installer")


def verify(root, *, manifest_bytes=None):
    # Packaging callers can bind verification to the exact snapshot they seal,
    # without reopening a manifest that another operation might replace.
    root = Path(root).absolute()
    manifest = _manifest(root, manifest_bytes)
    files = manifest["files"]
    expected = {"install.lock", "install_windows.py", "Install.cmd", "ResearchLibrary.cmd",
                "CheckInstallation.cmd", "README.txt"}
    if not expected.issubset(files) or not any(p.startswith("wheelhouse/") for p in files):
        raise ValueError("incomplete installation bundle")
    launcher_files = {"ResearchLibrary.exe", "native-launcher-build.json"}
    launcher = manifest.get("bundled_launcher", False)
    if type(launcher) is not bool:
        raise ValueError("invalid native launcher installation flag")
    if launcher:
        commit = manifest.get("source_commit")
        if (not manifest.get("bundled_python") or not launcher_files.issubset(files)
                or not isinstance(commit, str) or len(commit) != 40
                or any(character not in "0123456789abcdef" for character in commit)):
            raise ValueError("incomplete native launcher installation inventory")
    elif launcher_files.intersection(files) or any(os.path.lexists(root / name) for name in launcher_files):
        raise ValueError("unannounced native launcher files")
    fixed_names = launcher_files | {"wheelhouse", "runtime", "models", "ocr", "native-runtime", "audio-runtime"}
    if any(path.name.casefold() in {name.casefold() for name in fixed_names}
           and path.name not in fixed_names for path in root.iterdir()):
        raise ValueError("ambiguous native launcher or runtime paths")
    for name, digest in files.items():
        path = root.joinpath(*PurePosixPath(name).parts)
        actual = _file_digest(root, path)
        if actual != digest:
            raise ValueError(f"bundle checksum failed: {name}")
    _verify_native_setup(root, files)
    _verify_spelling(root, files)
    actual_wheels = _tree_files(root, root / "wheelhouse")
    if (any(p.is_dir() for p in (root / "wheelhouse").iterdir())
            or any(len(PurePosixPath(name).parts) != 2 for name in actual_wheels)):
        raise ValueError("unexpected or missing wheelhouse file")
    if actual_wheels != {p for p in files if p.startswith("wheelhouse/")}:
        raise ValueError("unexpected or missing wheelhouse file")
    if manifest.get("bundled_python"):
        runtime = root / "runtime"
        actual = _tree_files(root, runtime)
        if ("runtime/python.exe" not in actual
                or actual != {p for p in files if p.startswith("runtime/")}):
            raise ValueError("unexpected or missing Python runtime file")
    elif os.path.lexists(root / "runtime") or any(p.startswith("runtime/") for p in files):
        raise ValueError("unannounced Python runtime files")
    models = root / "models"
    expected_models = {p for p in files if p.startswith("models/")}
    if manifest.get("bundled_model"):
        required_models = {"models/minilm-manifest.json", "models/MODEL_LICENSE.txt",
                           "models/minilm/model_optimized.onnx"}
        if _tree_files(root, models) != expected_models or not required_models.issubset(expected_models):
            raise ValueError("unexpected or missing bundled model file")
    elif os.path.lexists(models) or expected_models:
        raise ValueError("unannounced bundled model files")
    if manifest.get("bundled_ocr"):
        ocr = root / "ocr"
        actual = _tree_files(root, ocr)
        if ("ocr/ocr-manifest.json" not in actual or "ocr/tesseract.exe" not in actual
                or "ocr/tessdata/eng.traineddata" not in actual
                or actual != {p for p in files if p.startswith("ocr/")}):
            raise ValueError("unexpected or missing OCR runtime file")
    elif os.path.lexists(root / "ocr") or any(p.startswith("ocr/") for p in files):
        raise ValueError("unannounced OCR runtime files")
    native = root / "native-runtime"
    included = manifest.get("bundled_native_runtime", False)
    expected_native = {p for p in files if p.startswith("native-runtime/")}
    if type(included) is not bool:
        raise ValueError("invalid native runtime installation flag")
    if included:
        if not manifest.get("bundled_python"):
            raise ValueError("native runtime requires bundled Python")
        actual = _tree_files(root, native)
        required_native = {"native-runtime/native-manifest.json",
                           "native-runtime/bin/msvcp140.dll", "native-runtime/bin/msvcp140_1.dll"}
        if not required_native.issubset(actual) or actual != expected_native:
            raise ValueError("unexpected or missing native runtime file")
    elif os.path.lexists(native) or expected_native:
        raise ValueError("unannounced native runtime files")
    audio = root / "audio-runtime"
    included = manifest.get("bundled_audio_runtime", False)
    expected_audio = {p for p in files if p.startswith("audio-runtime/")}
    if type(included) is not bool:
        raise ValueError("invalid audio runtime installation flag")
    if included:
        required_audio = {"audio-runtime/ffmpeg.exe", "audio-runtime/ffplay.exe", "audio-runtime/ffprobe.exe",
                          "audio-runtime/ffmpeg-runtime.json",
                          "audio-runtime/FFmpeg-LICENSE.txt", "audio-runtime/FFmpeg-README.txt"}
        actual = _tree_files(root, audio)
        if actual != expected_audio or not required_audio.issubset(actual):
            raise ValueError("unexpected or missing audio runtime file")
    elif os.path.lexists(audio) or expected_audio:
        raise ValueError("unannounced audio runtime files")


def main():
    if os.name != "nt" or sys.version_info[:2] != (3, 11) or platform.architecture()[0] != "64bit":
        raise RuntimeError("Use Windows x64 with CPython 3.11 (py -3.11 install_windows.py).")
    root = Path(__file__).absolute().parent
    manifest_bytes = _read_metadata(root, root / "bundle-manifest.json", MAX_MANIFEST)
    verify(root, manifest_bytes=manifest_bytes)
    manifest = _manifest(root, manifest_bytes)
    files = manifest["files"]
    install_plan = _offline_install_plan(root, files)
    spelling_selected = "spelling-component.json" in files
    local = os.environ.get("LOCALAPPDATA")
    if not local or not Path(local).is_absolute():
        raise RuntimeError("Windows did not provide an absolute LOCALAPPDATA directory.")
    data = (Path(local) / "Universal Research Library").resolve()
    program = root.resolve()
    if data.is_relative_to(program) or program.is_relative_to(data):
        raise RuntimeError("Extract the program outside its research data directory.")
    destination = root / ".venv"
    if destination.exists() or destination.is_symlink():
        raise RuntimeError("This folder already has an environment. Extract a fresh package for a new installation.")
    _check_system_native_runtime(manifest, install_plan)
    print("Verifying complete. Creating the application environment.", flush=True)
    destination.mkdir(exist_ok=False)
    # Keep the hash-sealed base runtime unchanged. EnvBuilder's implicit pip
    # bootstrap does not carry the caller's -B flag into its child interpreter.
    # Launch the stdlib ensurepip entrypoint with a sanitized environment below.
    venv.EnvBuilder(with_pip=False, clear=False, symlinks=False).create(destination)
    executable = destination / "Scripts" / "python.exe"
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(("PYTHON", "PIP_"))}
    environment["PIP_NO_INDEX"] = "1"
    # --isolated alone still permits global and environment-local pip.ini files.
    environment["PIP_CONFIG_FILE"] = os.devnull
    if (root / "ocr" / "ocr-manifest.json").is_file():
        environment["CARR_OCR_DIR"] = str(root / "ocr")
    # Python 3.11 ensurepip forwards -I, but not -B, to its own pip subprocess.
    # Explicit -s/-P and these three controlled variables preserve no-user-site,
    # safe import paths and no-bytecode behavior across that nested process.
    bootstrap_environment = dict(environment, PYTHONNOUSERSITE="1", PYTHONSAFEPATH="1",
                                 PYTHONDONTWRITEBYTECODE="1")
    subprocess.run([str(executable), "-B", "-X", "utf8", "-s", "-P", "-m", "ensurepip", "--upgrade", "--default-pip"],
                   check=True, env=bootstrap_environment, cwd=destination)
    if _offline_install_plan(root, files, verify_wheels=True) != install_plan:
        raise ValueError("installation inputs changed after bootstrap")
    # The child receives a private copy of our derived plan, never the mutable
    # root lock. Every dependency was already resolved by the bundle builder;
    # --no-deps prevents metadata from initiating a new/direct-URL resolution.
    pip = [str(executable), "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated", "--disable-pip-version-check"]
    with tempfile.TemporaryDirectory(prefix="carr-install-", dir=destination) as scratch:
        plan_path = Path(scratch) / "install.lock"
        with plan_path.open("xb") as stream:
            stream.write(install_plan)
        _read_metadata(Path(scratch), plan_path, MAX_MANIFEST,
                       expected=hashlib.sha256(install_plan).hexdigest())
        subprocess.run(pip + ["install", "--no-index", "--only-binary=:all:", "--require-hashes",
                              "--no-cache-dir", "--no-deps", "-r", str(plan_path)],
                       check=True, env=environment, cwd=destination)
    subprocess.run(pip + ["check"], check=True, env=environment, cwd=destination)
    subprocess.run([str(executable), "-I", "-B", "-X", "utf8", "-m",
                    "carr_library.native_checks", "--bundle-root", str(root)],
                   check=True, env=environment, cwd=root)
    subprocess.run([str(executable), "-I", "-B", "-X", "utf8", "-m", "carr_library", "--self-test"],
                   check=True, env=environment, cwd=root)
    if spelling_selected:
        # Validate the installed code inventory before readiness. Never import
        # Spylls itself or load a language dictionary during installation.
        check_spelling = ("import json; from carr_library.reader.spellcheck import _backend; "
                          "b=_backend(lambda:False); "
                          "print(json.dumps({'spelling':b['version'],'source_files':len(b['files'])}))")
        subprocess.run([str(executable), "-I", "-B", "-X", "utf8", "-c", check_spelling],
                       check=True, env=environment, cwd=root)
    # An incomplete or interrupted install must never be treated as ready.
    # Exclusive creation is the final lifecycle step; never delete an old environment.
    (destination / ".installation-complete").touch(exist_ok=False)
    launcher = "ResearchLibrary.exe" if (root / "ResearchLibrary.exe").is_file() else "ResearchLibrary.cmd"
    print(f"Installation complete. Open {launcher}. Research data has not been changed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Installation could not finish: {error}", file=sys.stderr)
        raise SystemExit(1)
