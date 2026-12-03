"""Reconstruct the exact Windows-qualified core on its owner's computer.

This standard-library entrypoint runs only after Install.cmd has verified the
pinned bootstrap Python and this script. It admits the small source-only kit,
fetches explicit hash/size-locked inputs, reuses the existing OCR preparer, and
verifies the entire original core before invoking its unchanged Install.cmd.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid

MAX_METADATA = 8 * 1024 * 1024
MAX_KIT_FILE = 64 * 1024 * 1024
MAX_KIT_TOTAL = 128 * 1024 * 1024
MAX_DOWNLOAD = 400 * 1024 * 1024
MAX_DOWNLOAD_TOTAL = 2 * 1024 * 1024 * 1024
MAX_KIT_FILES = 4096
DOWNLOAD_SECONDS = 300
TOTAL_SECONDS = 2700
SOCKET_SECONDS = 15
DOWNLOAD_HOSTS = frozenset(("files.pythonhosted.org", "repo.msys2.org", "raw.githubusercontent.com"))
DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9]|LPT[1-9])", re.I)


def relative(name):
    if (type(name) is not str or not name or len(name) > 1024
            or any(c in name for c in '\\:<>"|?*')
            or any(unicodedata.category(c) in ("Cc", "Cs") for c in name)):
        raise ValueError("Invalid online setup path.")
    path = PurePosixPath(name)
    if (path.is_absolute() or path.as_posix() != name or len(path.parts) > 64
            or any(part in (".", "..") or len(part) > 240 or part.endswith((" ", "."))
                   or DEVICE.fullmatch(part.split(".", 1)[0]) for part in path.parts)):
        raise ValueError("Invalid online setup path.")
    return path


def directory(path):
    path = Path(path)
    if (not path.is_absolute() or ".." in path.parts
            or (os.name == "nt" and path.drive.startswith("\\\\"))):
        raise ValueError("Use an absolute local directory.")
    for item in (path, *path.parents):
        info = item.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("Online setup directories must not be links or redirected folders.")
    return path


def regular(path):
    directory(path.parent)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Online setup needs ordinary unlinked files.")
    return info


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)


@contextmanager
def _reader(path, maximum):
    before = regular(path)
    if not 0 <= before.st_size <= maximum:
        raise ValueError("Online input exceeds its byte limit.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if _identity(os.fstat(stream.fileno())) != _identity(before):
            raise ValueError("Online input changed before reading.")
        yield stream, before.st_size
        if (_identity(os.fstat(stream.fileno())) != _identity(before)
                or _identity(regular(path)) != _identity(before)):
            raise ValueError("Online input changed while reading.")


def checked(path, expected=None, *, maximum=MAX_KIT_FILE, destination=None):
    value, total = hashlib.sha256(), 0
    with _reader(path, maximum) as (source, size):
        while total < size:
            block = source.read(min(65536, size - total))
            if not block:
                raise ValueError("Online input became shorter.")
            total += len(block)
            value.update(block)
            if destination is not None:
                destination.write(block)
        if source.read(1):
            raise ValueError("Online input became larger.")
    result = dict(size=total, sha256=value.hexdigest())
    if expected is not None and result != expected:
        raise ValueError("Online input differs from its exact checksum: " + path.name)
    return result


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate online setup metadata key.")
        result[key] = value
    return result


def read_json(path):
    with _reader(path, MAX_METADATA) as (stream, size):
        raw = stream.read(size + 1)
    if len(raw) != size:
        raise ValueError("Online setup metadata changed.")
    return raw, json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _checksum(record, maximum=MAX_DOWNLOAD):
    if (type(record) is not dict or type(record.get("size")) is not int
            or not 0 < record["size"] <= maximum or type(record.get("sha256")) is not str
            or not re.fullmatch("[0-9a-f]{64}", record["sha256"])):
        raise ValueError("Invalid locked online input size or checksum.")
    return {key: record[key] for key in ("size", "sha256")}


def _paths(files):
    prefixes = {}
    for name in files:
        path = relative(name)
        for index in range(1, len(path.parts) + 1):
            prefix = "/".join(path.parts[:index])
            folded = unicodedata.normalize("NFC", prefix).casefold()
            item = (prefix, index == len(path.parts))
            if prefixes.setdefault(folded, item) != item:
                raise ValueError("Aliased online kit paths.")


def tree_files(root):
    found = set()
    for current, dirs, names in os.walk(root, followlinks=False):
        for name in dirs:
            directory(Path(current) / name)
        for name in names:
            path = Path(current) / name
            regular(path)
            found.add(path.relative_to(root).as_posix())
            if len(found) > MAX_KIT_FILES:
                raise ValueError("Online setup kit contains too many files.")
    return found


def verify_kit(root):
    root = directory(Path(root).absolute())
    _, value = read_json(root / "online-kit.json")
    files = value.get("files") if type(value) is dict else None
    if (type(value) is not dict or type(value.get("schema")) is not int or value["schema"] != 1
            or value.get("target") != "Windows x64 / CPython 3.11"
            or type(value.get("source_commit")) is not str
            or not re.fullmatch("[0-9a-f]{40}", value["source_commit"])
            or type(value.get("manifest_sha256")) is not str
            or not re.fullmatch("[0-9a-f]{64}", value["manifest_sha256"])
            or type(files) is not dict or not 1 <= len(files) <= MAX_KIT_FILES
            or "online-kit.json" in files):
        raise ValueError("Unsupported online setup kit.")
    _paths(files)
    required = {"Install.cmd", "online_setup.py", "payload/bundle-manifest.json",
                "payload/install_windows.py", "support/prepare_windows_ocr.py",
                "support/windows-ocr.lock.json"}
    if not required.issubset(files) or tree_files(root) != {*files, "online-kit.json"}:
        raise ValueError("Online setup kit is incomplete or contains unlisted files.")
    total = 0
    for name, record in files.items():
        expected = _checksum(record, MAX_KIT_FILE)
        total += expected["size"]
        if total > MAX_KIT_TOTAL:
            raise ValueError("Online setup kit exceeds its transfer limit.")
        checked(root / name, expected)
    if files["payload/bundle-manifest.json"]["sha256"] != value["manifest_sha256"]:
        raise ValueError("Online kit does not bind the exact core manifest.")
    return value


def module(name, path, record):
    expected = _checksum(record, MAX_METADATA)
    with _reader(path, MAX_METADATA) as (stream, size):
        raw = stream.read(size + 1)
    if dict(size=len(raw), sha256=hashlib.sha256(raw).hexdigest()) != expected:
        raise ValueError("Setup module differs from its verified source snapshot.")
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), "exec"), result.__dict__)
    return result


def remote_url(value):
    if type(value) is not str:
        raise ValueError("An online input URL must be a fixed HTTPS string.")
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("Online input left its approved public HTTPS hosts.")
    return value


class Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        remote_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def opener():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirects(),
                                      urllib.request.HTTPSHandler(context=context))


def download(record, target, *, deadline=None, cancelled=lambda: False):
    """Bound each read, total bytes and wall time; never replace any destination."""
    expected = _checksum(record)
    remote_url(record["url"])
    directory(target.parent)
    if os.path.lexists(target):
        checked(target, expected, maximum=MAX_DOWNLOAD)
        return target
    end = min(time.monotonic() + DOWNLOAD_SECONDS,
              deadline if deadline is not None else float("inf"))
    for attempt in range(2):
        descriptor, name = tempfile.mkstemp(prefix=".download-", dir=target.parent)
        temporary = Path(name)
        try:
            request = urllib.request.Request(record["url"], headers={
                "User-Agent": "Resonance-online-owner-setup/1", "Accept-Encoding": "identity"})
            with os.fdopen(descriptor, "wb") as stream:
                if cancelled():
                    raise KeyboardInterrupt
                if time.monotonic() >= end:
                    raise TimeoutError("Online setup exceeded its download time limit.")
                with opener().open(request, timeout=SOCKET_SECONDS) as response:
                    remote_url(response.geturl())
                    if getattr(response, "status", 200) != 200:
                        raise ValueError("The fixed online input did not return HTTP 200.")
                    read = getattr(response, "read1", None)
                    if not callable(read):
                        raise ValueError("The download has no bounded single-buffer reader.")
                    total, value = 0, hashlib.sha256()
                    while True:
                        if cancelled():
                            raise KeyboardInterrupt
                        if time.monotonic() >= end:
                            raise TimeoutError("Online setup exceeded its download time limit.")
                        block = read(min(65536, expected["size"] + 1 - total))
                        if not block:
                            break
                        total += len(block)
                        if total > expected["size"]:
                            raise ValueError("Online download exceeds its exact locked size.")
                        stream.write(block)
                        value.update(block)
                    if dict(size=total, sha256=value.hexdigest()) != expected:
                        raise ValueError("Online download differs from its exact locked bytes.")
                stream.flush()
                os.fsync(stream.fileno())
            checked(temporary, expected, maximum=MAX_DOWNLOAD)
            if os.name == "nt":
                os.rename(temporary, target)
            else:
                os.link(temporary, target)
                temporary.unlink()
            return target
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt or cancelled() or time.monotonic() >= end:
                raise
            print("Connection interrupted; retrying this exact file once.", flush=True)
        finally:
            temporary.unlink(missing_ok=True)
    raise RuntimeError("The bounded online download did not complete.")


def _profile(kit, verifier, payload):
    raw = verifier._read_metadata(payload, payload / "bundle-manifest.json",
                                  verifier.MAX_MANIFEST, expected=kit["manifest_sha256"])
    manifest = verifier._manifest(payload, raw)
    if (manifest.get("source_commit") != kit["source_commit"]
            or any(manifest.get(flag) is not True
                   for flag in ("bundled_python", "bundled_ocr", "bundled_launcher"))
            or any(manifest.get(flag, False) is not False
                   for flag in ("bundled_native_runtime", "bundled_audio_runtime", "bundled_model"))
            or any(name.split("/", 1)[0].casefold() in ("native-runtime", "audio-runtime", "models")
                   for name in manifest["files"])):
        raise ValueError("The online kit requires the complete transferable core profile.")
    supplied = {name[len("payload/"):] for name in kit["files"] if name.startswith("payload/")
                and name != "payload/bundle-manifest.json"}
    if any(name not in manifest["files"] or kit["files"]["payload/" + name]["sha256"]
           != manifest["files"][name] for name in supplied):
        raise ValueError("Kit payload differs from the original core manifest.")
    wheels = kit.get("wheels")
    if type(wheels) is not list or len(wheels) != 55:
        raise ValueError("The exact 55-dependency profile is required.")
    names = []
    for record in wheels:
        _checksum(record)
        name = str(relative(record["filename"]))
        remote_url(record["url"])
        if (len(PurePosixPath(name).parts) != 2 or not name.startswith("wheelhouse/")
                or not name.endswith(".whl") or name in supplied
                or manifest["files"].get(name) != record["sha256"]
                or urllib.parse.unquote(urllib.parse.urlsplit(record["url"]).path.rsplit("/", 1)[-1])
                   != PurePosixPath(name).name):
            raise ValueError("An online wheel differs from the exact selected Windows wheel.")
        names.append(name)
    expected = {name for name in manifest["files"] if name.startswith("wheelhouse/")} - supplied
    if len(set(names)) != 55 or set(names) != expected:
        raise ValueError("The online wheel selection is incomplete or duplicated.")
    python = kit.get("python")
    _checksum(python)
    provenance = verifier._decode_metadata(verifier._read_metadata(
        payload, payload / "python-provenance.json", MAX_METADATA,
        expected=manifest["files"]["python-provenance.json"]))["download"]
    if any(python[key] != provenance[key] for key in ("url", "sha256")):
        raise ValueError("The bootstrap Python differs from the reviewed core provenance.")
    return raw, manifest, supplied


def copy_file(source, destination, sha, *, maximum=MAX_DOWNLOAD):
    destination.parent.mkdir(parents=True, exist_ok=True)
    directory(destination.parent)
    with destination.open("xb") as stream:
        result = checked(source, maximum=maximum, destination=stream)
        stream.flush()
        os.fsync(stream.fileno())
    if result["sha256"] != sha:
        raise ValueError("Reconstructed core file differs from Windows: " + destination.name)


def _new_output(path, native, forbidden):
    path = Path(path).absolute()
    if any(path.is_relative_to(p) or p.is_relative_to(path) for p in forbidden):
        raise ValueError("Use a new output outside the setup kit and temporary workspace.")
    native._mkdir(path.parent)
    if os.path.lexists(path):
        raise FileExistsError("Online setup never overwrites an existing core or installation.")
    return path


@contextmanager
def _environment(values):
    previous = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def reconstruct(args):
    if sys.platform != "win32" or sys.version_info[:2] != (3, 11):
        raise ValueError("Online installation needs its pinned Windows CPython 3.11.")
    if not args.download:
        raise ValueError("Explicit local download consent is required.")
    kit_root, work, python_root = (directory(Path(p).absolute())
                                    for p in (args.kit, args.work, args.python_root))
    if (work.is_relative_to(kit_root) or kit_root.is_relative_to(work)
            or not python_root.is_relative_to(work)):
        raise ValueError("The bootstrap workspace must be separate from the source kit.")
    kit = verify_kit(kit_root)
    payload = kit_root / "payload"
    verifier = module("resonance_online_verifier", payload / "install_windows.py",
                      kit["files"]["payload/install_windows.py"])
    raw, manifest, supplied = _profile(kit, verifier, payload)
    native = module("resonance_online_native", payload / "tools/native-setup/setup_local_native.py",
                    kit["files"]["payload/tools/native-setup/setup_local_native.py"])
    if args.core_output is None and args.output is None and args.report is None:
        existing = native._installed(payload, raw, manifest, verifier)
        if existing is not None:
            if not native._completion(existing, verifier):
                raise ValueError("The recorded installation is incomplete; its files were retained.")
            print("This exact Resonance version is already installed: " + str(existing), flush=True)
            print("Open Resonance from the Start menu.", flush=True)
            return dict(schema=1, status="ALREADY_INSTALLED", source_commit=kit["source_commit"],
                        manifest_sha256=kit["manifest_sha256"], installed_root=str(existing))
    local = os.environ.get("LOCALAPPDATA")
    if not local or not Path(local).is_absolute():
        raise ValueError("Windows did not provide an absolute LOCALAPPDATA path.")
    default = Path(local) / "Resonance" / "Sources" / (kit["source_commit"][:12] + "-" + uuid.uuid4().hex)
    output = _new_output(args.core_output or default, native, (kit_root, work))
    if args.output is not None:
        _new_output(args.output, native, (kit_root, work, output))
    report = Path(args.report).absolute() if args.report else output.parent / (output.name + "-setup.json")
    native._mkdir(report.parent)
    if any(report.is_relative_to(p) for p in (kit_root, work, output)) or os.path.lexists(report):
        raise ValueError("Use a new setup report outside the source kit and core.")
    online_report = report.with_name(report.name + ".online.json")
    if os.path.lexists(online_report):
        raise FileExistsError("The online setup report already exists.")
    deadline = time.monotonic() + TOTAL_SECONDS
    cache, decoder_root = work / "inputs", work / "decoder"
    cache.mkdir()
    decoder_root.mkdir()
    support = work / "support"
    for name in ("prepare_windows_ocr.py", "windows-ocr.lock.json"):
        copy_file(kit_root / "support" / name, support / name,
                  kit["files"]["support/" + name]["sha256"], maximum=MAX_METADATA)
    _, ocr_lock = read_json(support / "windows-ocr.lock.json")
    artifacts = list(ocr_lock["artifacts"].values())
    if (sum(_checksum(record)["size"] for record in [*kit["wheels"], *artifacts, native.DECODER])
            > MAX_DOWNLOAD_TOTAL):
        raise ValueError("Online inputs exceed their total byte limit.")
    for number, record in enumerate([*kit["wheels"], *artifacts], 1):
        name = str(relative(record["filename"]))
        target = cache / name
        target.parent.mkdir(parents=True, exist_ok=True)
        print("Downloading verified file " + str(number) + ": " + PurePosixPath(name).name, flush=True)
        download(record, target, deadline=deadline)
    decoder_wheel = download(native.DECODER, cache / native.DECODER["name"], deadline=deadline)
    applications = [name for name in supplied if name.startswith("wheelhouse/universal_research_library-")
                    and name.endswith(".whl")]
    if len(applications) != 1:
        raise ValueError("The online kit needs exactly one first-party application wheel.")
    application = native._application(payload, manifest, work, verifier)
    with native._application_path(application):
        decoder_imports = native._extract_decoder(decoder_wheel, decoder_root, verifier)
        code = ("import runpy,sys;sys.path.insert(0,sys.argv[1]);"
                "sys.argv=sys.argv[2:];runpy.run_path(sys.argv[0],run_name='__main__')")
        native._run_owned([sys.executable, "-I", "-B", "-S", "-X", "utf8", "-c", code,
                           decoder_root, support / "prepare_windows_ocr.py",
                           "--lock", support / "windows-ocr.lock.json", "--cache", cache,
                           "--output", work / "ocr", "--source-archive", work / "ocr-corresponding-source.tar"],
                          cwd=work, log=work / "ocr-preparation.log", timeout=1800)
        with tempfile.TemporaryDirectory(prefix=".resonance-core-", dir=output.parent) as temporary:
            stage = Path(temporary) / "core"
            stage.mkdir()
            for name, sha in manifest["files"].items():
                if name in supplied:
                    source = payload / name
                elif name.startswith("runtime/"):
                    source = python_root / name[len("runtime/"):]
                elif name.startswith("wheelhouse/"):
                    source = cache / name
                elif name.startswith("ocr/") or name == "ocr-corresponding-source.tar":
                    source = work / name
                else:
                    raise ValueError("No exact reconstruction source for: " + name)
                copy_file(source, stage / name, sha)
            (stage / "bundle-manifest.json").write_bytes(raw)
            verifier.verify(stage, manifest_bytes=raw)
            from carr_library.file_publication import publish_directory_no_replace
            publish_directory_no_replace(stage, output)
        verifier.verify(output, manifest_bytes=raw)
        # Arguments are passed via environment data; no user path is interpolated
        # into shell source. cmd expands each quoted variable only once.
        values = {"RESONANCE_CORE_INSTALL": str(output / "Install.cmd"),
                  "RESONANCE_CORE_REPORT": str(report)}
        command = '""%RESONANCE_CORE_INSTALL%" --download --report "%RESONANCE_CORE_REPORT%"'
        if args.output is not None:
            values["RESONANCE_CORE_OUTPUT"] = str(Path(args.output).absolute())
            command += ' --output "%RESONANCE_CORE_OUTPUT%"'
        command += '"'
        system = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
        values["RESONANCE_CORE_CMD"] = str(system)
        # cmd.exe uses its own quoting grammar, not the C-runtime argv grammar
        # used by JobProcess. An owned stdlib child passes the fixed command
        # string directly to CreateProcess; every descendant stays in that job.
        wrapper = ("import os,subprocess,sys;"
                   "raise SystemExit(subprocess.call(sys.argv[1],"
                   "executable=os.environ['RESONANCE_CORE_CMD'],"
                   "stdin=subprocess.DEVNULL,stdout=sys.stdout,stderr=sys.stderr))")
        with _environment(values):
            native._run_owned([sys.executable, "-I", "-B", "-S", "-X", "utf8", "-c",
                               wrapper, "cmd.exe /d /s /c " + command], cwd=output,
                              log=work / "installation.log", timeout=1800)
    verifier.verify(output, manifest_bytes=raw)
    _, installed = read_json(report)
    if (installed.get("status") != "PASS" or installed.get("source_commit") != kit["source_commit"]
            or installed.get("base_manifest_sha256") != kit["manifest_sha256"]):
        raise ValueError("The native installer did not confirm the reconstructed core.")
    result = dict(schema=1, status="PASS", source_commit=kit["source_commit"],
                  manifest_sha256=kit["manifest_sha256"], core_root=str(output),
                  installed_root=installed["installed_root"], dependency_count=55,
                  exact_core_reconstruction="PASS", setup_decoder_pe=decoder_imports,
                  native_setup_report=str(report), kit_unchanged="PASS")
    verify_kit(kit_root)
    native._write_json(online_report, result)
    print("Resonance is installed. Use the Resonance shortcut in the Start menu.", flush=True)
    print(json.dumps(result, ensure_ascii=False))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("kit", "work", "python-root"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("core-output", "output", "report"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args(argv)
    sys.dont_write_bytecode = True
    try:
        reconstruct(args)
        return 0
    except KeyboardInterrupt:
        print("Online installation cancelled. Existing files were preserved.", file=sys.stderr)
        return 130
    except subprocess.CalledProcessError as error:
        print("Online installation did not complete: a setup process exited with code "
              + str(error.returncode) + ". Existing files were preserved.", file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError) as error:
        print("Online installation did not complete: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
