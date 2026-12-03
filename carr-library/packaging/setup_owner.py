"""Owner-run installation through the existing exact Windows builders.

The handoff contains the qualified first-party wheel and source only. All other
payloads are obtained on this computer under one explicit installation plan.
This module is stdlib-only until the admitted first-party process owner is loaded.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import ssl
import stat
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from zipfile import ZipFile

REPOSITORY = "https://github.com/Oleksii-debug/AudioTacticalFPS.git"
MAX_MANIFEST = 2 * 1024 * 1024
MAX_WHEEL = 64 * 1024 * 1024
MAX_LOG = 4 * 1024 * 1024
DOWNLOAD_SECONDS = 300
HOSTS = frozenset(("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"))
PROOFS = ("core-bundle-manifest.json", "local-bundle-manifest.json",
          "native-runtime-manifest.json", "windows-qualification.json",
          "core-installation-binding.json")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _ordinary(path, *, directory=False):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError("Choose ordinary local files and folders.")
    return info


def _absolute(value):
    path = Path(value).absolute()
    if ".." in path.parts or path.drive.startswith("\\\\"):
        raise ValueError("Choose a local path without parent traversal.")
    return path


def _parents(path):
    for current in reversed((path, *path.parents)):
        _ordinary(current, directory=True)


def _read(path, maximum, expected=None):
    path = _absolute(path)
    _parents(path.parent)
    before = _ordinary(path)
    if not 0 <= before.st_size <= maximum:
        raise ValueError("An installation input exceeds its byte limit.")
    def identity(info):
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if identity(os.fstat(stream.fileno())) != identity(before):
            raise ValueError("An installation input changed before reading.")
        raw = stream.read(before.st_size + 1)
        if (len(raw) != before.st_size or identity(os.fstat(stream.fileno())) != identity(before)
                or identity(_ordinary(path)) != identity(before)):
            raise ValueError("An installation input changed while reading.")
    if expected is not None and _sha(raw) != expected:
        raise ValueError("Installation input checksum differs: " + path.name)
    return raw


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate owner installation field.")
        result[key] = value
    return result


def _json(raw):
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except RecursionError:
        raise ValueError("Installation metadata nesting exceeds its limit.") from None
    if type(value) is not dict:
        raise ValueError("Installation metadata must be an object.")
    return value


def _name(value):
    if (not isinstance(value, str) or not value or Path(value).name != value
            or value in {".", ".."} or any(c in value for c in "/\\:") or value.rstrip(" .") != value
            or PureWindowsPath(value).is_reserved()):
        raise ValueError("Invalid first-party package member.")
    return value


def _admit(package):
    package = _absolute(package)
    _parents(package)
    raw = _read(package / "owner-bootstrap.json", MAX_MANIFEST)
    data = _json(raw)
    if (type(data.get("schema")) is not int or data["schema"] != 1
            or data.get("kind") != "qualified-core-owner-bootstrap"
            or data.get("repository") != REPOSITORY
            or not re.fullmatch("[0-9a-f]{40}", str(data.get("source_commit", "")))
            or not re.fullmatch("[0-9a-f]{40}", str(data.get("source_tree", "")))
            or not re.fullmatch("[0-9a-f]{40}", str(data.get("bootstrap_source_commit", "")))
            or type(data.get("files")) is not dict):
        raise ValueError("Invalid exact owner installation identity.")
    required = {"setup_owner.py", "SetupResonance.cmd.in", "OWNER_SETUP.txt", "owner-bootstrap-tools.json", *PROOFS}
    wheel_name = _name(data.get("application_wheel"))
    if (not wheel_name.startswith("universal_research_library-")
            or not wheel_name.endswith("-py3-none-any.whl")
            or set(data["files"]) != required | {wheel_name}):
        raise ValueError("The owner package must contain one complete first-party inventory.")
    captured = {}
    for name, record in data["files"].items():
        _name(name)
        if (type(record) is not dict or set(record) != {"bytes", "sha256"}
                or type(record["bytes"]) is not int or not 0 <= record["bytes"] <= MAX_WHEEL
                or not re.fullmatch("[0-9a-f]{64}", str(record["sha256"]))):
            raise ValueError("Invalid first-party input identity.")
        body = _read(package / name, record["bytes"], record["sha256"])
        if len(body) != record["bytes"]:
            raise ValueError("First-party input size differs.")
        captured[name] = body
    if _read(Path(__file__), MAX_WHEEL) != captured["setup_owner.py"]:
        raise ValueError("Use the setup script belonging to this owner package.")
    expected = set(data["files"]) | {"owner-bootstrap.json", "SetupResonance.cmd"}
    if {p.name for p in package.iterdir()} != expected:
        raise ValueError("Extract the owner setup into its own complete folder.")
    template = captured["SetupResonance.cmd.in"]
    if template.count(b"__RECIPE_SHA256__") != 1:
        raise ValueError("Invalid reviewed owner launcher template.")
    if _read(package / "SetupResonance.cmd", 32768) != template.replace(b"__RECIPE_SHA256__", _sha(raw).encode("ascii")):
        raise ValueError("The launcher is not bound to this exact owner recipe.")
    tools = _json(captured["owner-bootstrap-tools.json"])
    if (tools.get("schema") != 1 or tools.get("repository") != REPOSITORY
            or data.get("tools_sha256") != _sha(captured["owner-bootstrap-tools.json"])):
        raise ValueError("The owner toolchain identity differs.")
    python = data.get("python")
    if (type(python) is not dict or set(python) != {"url", "sha256", "bytes"}
            or type(python["bytes"]) is not int or not 0 < python["bytes"] <= 512 * 1024 * 1024
            or not re.fullmatch("[0-9a-f]{64}", str(python["sha256"]))):
        raise ValueError("Invalid pinned Python identity.")
    _url(python["url"])
    for key in ("core_manifest_sha256", "local_manifest_sha256"):
        if not re.fullmatch("[0-9a-f]{64}", str(data.get(key, ""))):
            raise ValueError("The exact qualified Windows manifests are required.")
    if (_sha(captured[PROOFS[0]]) != data["core_manifest_sha256"]
            or _sha(captured[PROOFS[1]]) != data["local_manifest_sha256"]):
        raise ValueError("The qualified Windows manifests differ from the owner recipe.")
    return package, data, tools, captured


def _url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("Only the reviewed HTTPS tool hosts are allowed.")
    return value


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        _url(new_url)
        return super().redirect_request(request, fp, code, message, headers, new_url)


def _download(record, target):
    if (type(record.get("bytes")) is not int or not 0 < record["bytes"] <= 128 * 1024 * 1024
            or not re.fullmatch("[0-9a-f]{64}", str(record.get("sha256", "")))):
        raise ValueError("Invalid pinned tool download.")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirect(),
                                        urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(_url(record["url"]), headers={"User-Agent": "Resonance-Explicit-Owner-Setup/1"})
    started, count, digest = time.monotonic(), 0, hashlib.sha256()
    with opener.open(request, timeout=15) as response, target.open("xb") as output:
        _url(response.geturl())
        if response.status != 200:
            raise ValueError("The tool server did not return the exact archive.")
        while True:
            if time.monotonic() - started >= DOWNLOAD_SECONDS:
                raise TimeoutError("The tool download exceeded its time limit.")
            block = response.read1(min(65536, record["bytes"] - count + 1))
            if not block:
                break
            count += len(block)
            if count > record["bytes"]:
                raise ValueError("The tool download exceeds its pinned size.")
            digest.update(block)
            output.write(block)
    if count != record["bytes"] or digest.hexdigest() != record["sha256"]:
        raise ValueError("The downloaded tool differs from its pinned size or checksum.")


def _extract_git(archive, target):
    target.mkdir()
    with ZipFile(archive) as source:
        entries = source.infolist()
        if len(entries) > 20000 or sum(item.file_size for item in entries) > 512 * 1024 * 1024:
            raise ValueError("The portable Git archive exceeds its extraction limit.")
        aliases = set()
        for item in entries:
            value = item.filename.rstrip("/")
            parts = value.split("/")
            # ZipInfo also normalizes names while reading the central directory.
            if (item.orig_filename != item.filename
                    or not value or "\\" in value or PurePosixPath(value).is_absolute()
                    or any(p in {"", ".", ".."} or p.rstrip(" .") != p
                           or PureWindowsPath(p).is_reserved() or ":" in p for p in parts)
                    or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)
                    or item.flag_bits & 1 or value.casefold() in aliases):
                raise ValueError("Invalid portable Git archive member.")
            aliases.add(value.casefold())
        source.extractall(target)
    executable = target / "cmd/git.exe"
    _ordinary(executable)
    return executable


@contextmanager
def _application(wheel):
    if any(n == "carr_library" or n.startswith("carr_library.") for n in sys.modules):
        raise ValueError("Owner setup requires a fresh bootstrap process.")
    previous = list(sys.path)
    sys.path.insert(0, str(wheel))
    try:
        owner = importlib.import_module("carr_library.audio.capture_process")
        if not str(owner.__file__).startswith(str(wheel) + os.sep):
            raise ValueError("The process owner did not load from the admitted first-party wheel.")
        yield owner
    finally:
        for name in tuple(sys.modules):
            if name == "carr_library" or name.startswith("carr_library."):
                del sys.modules[name]
        sys.path[:] = previous


def _run(owner, arguments, work, environment, name, *, cwd=None, timeout=600):
    log = work / (name + ".txt")
    with log.open("x+b") as output:
        child = owner.start_owned_process([str(a) for a in arguments], cwd=cwd or work,
                                         env=environment, stdout=output, stderr=output)
        deadline = time.monotonic() + timeout
        try:
            while child.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Installation step exceeded its limit: " + name)
                if os.fstat(output.fileno()).st_size > MAX_LOG:
                    raise ValueError("Installation diagnostics exceed their byte limit.")
                try:
                    child.wait(timeout=.1)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            owner.stop_owned_process(child)
        output.seek(0)
        raw = output.read(MAX_LOG + 1)
        if len(raw) > MAX_LOG:
            raise ValueError("Installation diagnostics exceed their byte limit.")
        if child.returncode:
            raise RuntimeError(name + " failed: " + raw[-8192:].decode("utf-8", "replace"))
    return raw


def _environment(work, python, git):
    denied = ("PYTHON", "PIP_", "GIT_", "SSH_", "HF_", "CARR_", "RES10_")
    environment = {k: v for k, v in os.environ.items()
                   if not k.upper().startswith(denied)
                   and k.upper() not in {"SSLKEYLOGFILE", "FFREPORT", "HTTP_PROXY", "HTTPS_PROXY",
                                         "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
                                         "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"}}
    system = Path(os.environ["SystemRoot"])
    environment.update(
        PATH=os.pathsep.join(map(str, (git.parent, python.parent, system / "System32", system))),
        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
        GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="https", GIT_OPTIONAL_LOCKS="0",
        PIP_CONFIG_FILE=os.devnull, PIP_INDEX_URL="https://pypi.org/simple",
        PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1", PIP_NO_CACHE_DIR="1",
        PIP_DEFAULT_TIMEOUT="15", PIP_RETRIES="1", PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1", PYTHONNOUSERSITE="1", HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        ORT_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1")
    return environment


def _fresh_output(package, work, output):
    output = _absolute(output)
    if any(output.is_relative_to(p) or p.is_relative_to(output) for p in (package, work)):
        raise ValueError("The new application folder must be outside setup inputs and temporary tools.")
    if os.path.lexists(output) or os.path.lexists(output.with_name(output.name + "-setup.json")):
        raise FileExistsError("The selected application folder already exists. Choose a new folder.")
    parent = output.parent
    while not os.path.lexists(parent):
        parent = parent.parent
    _parents(parent)
    if min(shutil.disk_usage(parent).free, shutil.disk_usage(work).free) < 4 * 1024 ** 3:
        raise OSError("At least 4 GiB free space is required for the exact local installation.")
    return output


def _prepare_voice_crt(bundle, manifest):
    """Complete the owner-local standalone Piper DLL closure from admitted bytes.

    The original model manifest is retained verbatim. A separate complete local
    manifest binds the three adjacent DLLs, their notices and source provenance.
    The sealed application bundle is only read and never augmented here.
    """
    from carr_library import native_runtime as native
    from carr_library.audio.model_manifest import LocalModelManifest
    bundle, manifest = _absolute(bundle), _absolute(manifest)
    if (manifest.name != "manifest.json" or manifest.parent.is_relative_to(bundle)
            or bundle.is_relative_to(manifest.parent)):
        raise ValueError("The prepared voice must be separate from the sealed application.")
    original = LocalModelManifest.load(manifest, engine="piper")
    original.verify(require_complete=True, require_unlinked=True)
    if original.settings.get("executable") != "piper.exe":
        raise ValueError("The owner voice requires the reviewed Windows standalone Piper.")
    original_raw = _read(manifest, MAX_MANIFEST, original.manifest_sha256)
    outer_raw = _read(bundle / "bundle-manifest.json", MAX_MANIFEST)
    outer = _json(outer_raw)
    # This existing admission checks both nested manifests, source locks,
    # notices, exact host Python DLLs and the installed interpreter prefix.
    handle = native.activate_bundled_runtime(bundle)
    try:
        if outer.get("bundled_native_runtime") is not True:
            raise ValueError("The installed native supplement is required for standalone Piper.")
        records = {}
        def capture(name):
            expected = outer["files"].get(name)
            if not isinstance(expected, str):
                raise ValueError("A required Piper dependency is absent from the sealed application.")
            raw = _read(bundle / name, native.MAX_BYTES, expected)
            records[name] = dict(bytes=len(raw), sha256=_sha(raw))
            return raw
        additions = {"owner-runtime/native/" + name: capture("native-runtime/" + name)
                     for name in sorted(native.FILES | {native.MANIFEST}) if not name.startswith("bin/")}
        additions["owner-runtime/python/LICENSE.txt"] = capture("runtime/LICENSE.txt")
        source = _json(additions["owner-runtime/native/provenance/source-lock.json"])
        if _sha(additions["owner-runtime/native/provenance/source-lock.json"]) != native.SOURCE_LOCK_SHA256:
            raise ValueError("The pinned native source lock changed.")
        selected = {"msvcp140.dll": ("native-runtime/bin/msvcp140.dll", native.DLLS["msvcp140.dll"][1])}
        selected.update({name: ("runtime/" + name, digest) for name, digest in native.HOST_DLLS.items()})
        if set(selected) != {"msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"}:
            raise ValueError("The reviewed standalone Piper DLL closure changed.")
        for name, (source_name, expected) in selected.items():
            raw = capture(source_name)
            if _sha(raw) != expected:
                raise ValueError("A standalone Piper DLL differs from its approved source: " + name)
            additions[name] = raw
        provenance = dict(schema=1, purpose="owner-local-standalone-piper-crt",
                          original_manifest_sha256=original.manifest_sha256,
                          application_manifest_sha256=_sha(outer_raw),
                          python_archive_sha256=source["host_python"]["archive_sha256"],
                          native_source_lock_sha256=native.SOURCE_LOCK_SHA256,
                          source_files=records, adjacent_dlls=sorted(selected),
                          native_execution="NOT_RUN", third_party_handoff="NONE")
        additions["owner-runtime/provenance.json"] = (json.dumps(provenance, indent=2, sort_keys=True) + "\n").encode()
        root = manifest.parent
        local_manifest = root / "owner-manifest.json"
        if (os.path.lexists(local_manifest) or os.path.lexists(root / "owner-runtime")
                or any(os.path.lexists(root / name) for name in selected)):
            raise FileExistsError("The fresh voice installation already contains local runtime additions.")
        # Revalidate the exact source snapshots before publishing any addition.
        original.verify(require_complete=True, require_unlinked=True)
        _read(bundle / "bundle-manifest.json", MAX_MANIFEST, _sha(outer_raw))
        for name, record in records.items():
            _read(bundle / name, record["bytes"], record["sha256"])
        for name, raw in additions.items():
            destination = root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            _parents(destination.parent)
            with destination.open("xb") as stream:
                stream.write(raw)
            _read(destination, len(raw), _sha(raw))
        value = _json(original_raw)
        value["files"] = dict(original.files)
        value["files"][manifest.name] = original.manifest_sha256
        value["files"].update({name: _sha(raw) for name, raw in additions.items()})
        raw = (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
        with local_manifest.open("xb") as stream:
            stream.write(raw)
        complete = LocalModelManifest.load(local_manifest, engine="piper", expected_sha256=_sha(raw))
        complete.verify(require_complete=True, require_unlinked=True)
        _read(manifest, MAX_MANIFEST, original.manifest_sha256)
        _read(bundle / "bundle-manifest.json", MAX_MANIFEST, _sha(outer_raw))
        return dict(status="PREPARED", manifest=str(local_manifest), manifest_sha256=complete.manifest_sha256,
                    original_manifest_sha256=original.manifest_sha256, adjacent_dlls=sorted(selected),
                    provenance_sha256=_sha(additions["owner-runtime/provenance.json"]), native_execution="NOT_RUN")
    finally:
        if handle is not None:
            handle.close()


def _register_prepared_voice(library, manifest):
    """Use the existing profile store without replacing a prior user choice.

    This runs only in the installed interpreter. Registration verifies assets;
    it never executes an old profile or turns an existing disabled profile on.
    """
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.runtime_settings import EngineProfileStore
    reviewed = LocalModelManifest.load(manifest, engine="piper")
    reviewed.verify(require_complete=True)
    registry = EngineProfileStore(library)
    before = registry.snapshot()
    same = next((p for p in before.profiles if p.engine == "piper"
                 and p.manifest_sha256 == reviewed.manifest_sha256), None)
    if same is not None:
        try:
            registry.inspect(same.manifest_path, expected_sha256=same.manifest_sha256, engine="piper")
            status = "PRESERVED_EXISTING" if same.enabled else "PRESERVED_DISABLED"
        except (OSError, ValueError, RuntimeError):
            status = "EXISTING_PROFILE_NEEDS_REVIEW"
        if registry.snapshot() != before:
            raise ValueError("An existing voice profile changed during owner setup.")
        profile = same
    else:
        names = {p.name.casefold() for p in before.profiles}
        label = "Ukrainian Piper"
        suffix = 1
        while label.casefold() in names:
            suffix += 1
            label = "Ukrainian Piper " + str(suffix)
        profile = registry.register(manifest, name=label,
                                    expected_sha256=reviewed.manifest_sha256)
        after = {p.id: p for p in registry.snapshot().profiles}
        if any(after.get(p.id) != p for p in before.profiles):
            raise ValueError("A prior voice profile was not preserved.")
        status = "REGISTERED"
    return dict(status=status, library=str(registry.library_root), profile_id=profile.id,
                manifest_path=profile.manifest_path, manifest_sha256=profile.manifest_sha256,
                prepared_manifest=str(reviewed.path), prior_profiles=len(before.profiles))


def _voice_for_owner(manifest, work):
    """Select the same saved/default data folder as the ordinary desktop."""
    from platformdirs import user_data_path
    from carr_library import preferences
    from carr_library.audio.jobs import checked_directory
    from carr_library.data_paths import guard_data_directory
    try:
        selected = preferences.selected_directory()
        if selected is not None and not (selected / "library.sqlite").is_file():
            selected = None
    except (OSError, ValueError):
        selected = None
    default = user_data_path("Universal Research Library", appauthor=False, roaming=False)
    library = guard_data_directory(selected or default)
    work = _absolute(work)
    if library.is_relative_to(work) or work.is_relative_to(library):
        raise ValueError("The persistent library must be separate from temporary setup files.")
    checked_directory(library, create=True)
    return _register_prepared_voice(library, manifest)


def _model_launcher(bundle, model_root):
    """Transfer to the unchanged sealed CMD with its existing model arguments."""
    if bundle.parent != model_root.parent:
        raise ValueError("The program and its local model must be siblings.")
    def leaf(path):
        name = _name(path.name)
        if any(c in '<>"|?*' or ord(c) < 32 or ord(c) == 127 for c in name):
            raise ValueError("Invalid local launcher path.")
        return name.replace("%", "%%")
    program, model = leaf(bundle), leaf(model_root)
    # No CALL: that would parse '%' introduced by a filename a second time.
    text = ('@echo off\r\nsetlocal DisableDelayedExpansion\r\nchcp 65001 >nul\r\n'
            f'"%~dp0{program}\\ResearchLibrary.cmd" --model-dir "%~dp0{model}\\minilm" '
            f'--model-manifest "%~dp0{model}\\model-manifest.json" %*\r\n')
    return text.encode("utf-8")


def prepare(package, work, output, *, language="uk", with_audio=True):
    package, recipe, tools, captured = _admit(package)
    work = _absolute(work)
    _parents(work)
    if (sys.platform != "win32" or sys.version_info[:2] != (3, 11) or struct.calcsize("P") != 8
            or not Path(sys.executable).samefile(work / "python/python.exe")):
        raise ValueError("Open SetupResonance.cmd on Windows x64.")
    _read(work / "python.tar.gz", recipe["python"]["bytes"], recipe["python"]["sha256"])
    output = _fresh_output(package, work, output)
    voice_output = output.with_name(output.name + "-ukrainian-voice")
    if with_audio and os.path.lexists(voice_output):
        raise FileExistsError("The new Ukrainian voice folder already exists. Choose a new application folder.")
    model_output = output.with_name(output.name + "-minilm")
    launcher = output.with_name(output.name + "-start.cmd")
    if os.path.lexists(model_output) or os.path.lexists(launcher):
        raise FileExistsError("The new model or launcher path already exists. Choose a new application folder.")
    launcher_bytes = _model_launcher(output, model_output)
    say = lambda uk, en: print(uk if language == "uk" else en, flush=True)
    say("2/9. Готуємо тимчасовий інструмент перевірки джерел.", "2/9. Preparing temporary source verification tools.")
    git_archive = work / "mingit.zip"
    _download(tools["git"], git_archive)
    git = _extract_git(git_archive, work / "git")
    python = Path(sys.executable)
    environment = _environment(work, python, git)
    source = work / "source"
    hooks = work / "empty-hooks"
    hooks.mkdir()
    git_args = [git, "-c", "core.hooksPath=" + str(hooks), "-c", "core.autocrlf=false",
                "-c", "core.longpaths=true", "-c", "credential.helper=", "-c", "http.followRedirects=false"]
    with _application(package / recipe["application_wheel"]) as owner:
        _run(owner, [*git_args, "init", "--template=" + str(hooks), source], work, environment, "git-init")
        _run(owner, [*git_args, "-C", source, "remote", "add", "origin", REPOSITORY], work, environment, "git-origin")
        _run(owner, [*git_args, "-C", source, "sparse-checkout", "set", "carr-library"], work, environment, "git-sparse")
        _run(owner, [*git_args, "-C", source, "fetch", "--depth=1", "--filter=blob:none", "origin",
                     recipe["source_commit"]], work, environment, "git-fetch", timeout=600)
        _run(owner, [*git_args, "-C", source, "checkout", "--detach", recipe["source_commit"]],
             work, environment, "git-checkout", timeout=600)
        actual = _run(owner, [*git_args, "-C", source, "rev-parse", "HEAD"], work, environment, "git-head").decode().strip()
        tree = _run(owner, [*git_args, "-C", source, "rev-parse", "HEAD^{tree}"], work, environment, "git-tree").decode().strip()
        if actual != recipe["source_commit"] or tree != recipe["source_tree"]:
            raise ValueError("The obtained source does not match the qualified Windows identity.")
        project = source / "carr-library"
        committed_python = _json(_read(project / "packaging/windows-python.json", MAX_MANIFEST))["download"]
        if any(committed_python[k] != recipe["python"][k] for k in ("url", "sha256")):
            raise ValueError("The Python runtime differs from the exact source lock.")
        setup = _json(_read(project / "packaging/setup-dependencies.json", MAX_MANIFEST))
        if setup["wheel"]["sha256"] != tools["zstandard"]["sha256"]:
            raise ValueError("The setup decompressor differs from the existing native helper.")
        semantic = _read(project / "packaging/windows-semantic-cp311.lock", MAX_MANIFEST).decode("utf-8")
        block = re.search(r"(?m)^packaging==[^\n]+(?:\n[ \t]+[^\n]+)*", semantic)
        if block is None or " ".join(block.group().replace("\\", "").split()) != tools["packaging"]["requirement"]:
            raise ValueError("Temporary packaging differs from the full dependency lock.")
        build_lock = work / "build-tools.lock"
        build_lock.write_text(tools["packaging"]["requirement"] + "\n"
                              + "zstandard==0.25.0 --hash=sha256:" + tools["zstandard"]["sha256"] + "\n",
                              encoding="ascii")
        environment["PYTHONPATH"] = str(project / "src")
        # The receipt is revalidated by the same binder; no locally invented PASS.
        relation = "import importlib.util,pathlib,sys; p=pathlib.Path('packaging'); s=importlib.util.spec_from_file_location('owner_core',p/'res10_core_delivery.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); v=m._module('install_windows'); e=pathlib.Path(sys.argv[1]); m._relationship(v,*[(e/n).read_bytes() for n in m.PROOFS[:4]],sys.argv[2])"
        _run(owner, [python, "-B", "-c", relation, package, actual],
             work, environment, "qualification-binding", cwd=project)
        say("3/9. Завантажуємо точні компоненти підготовки.", "3/9. Downloading exact preparation dependencies.")
        wheels, target = work / "build-wheels", work / "build-python"
        _run(owner, [python, "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated", "download", "--no-deps",
                     "--only-binary=:all:", "--require-hashes", "--dest", wheels, "-r", build_lock],
             work, environment, "build-tools-download", timeout=300)
        _run(owner, [python, "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated", "install", "--no-index",
                     "--no-deps", "--no-compile", "--no-cache-dir", "--only-binary=:all:",
                     "--require-hashes", "--find-links", wheels, "--target", target, "-r", build_lock],
             work, environment, "build-tools-install", timeout=300)
        environment["PYTHONPATH"] = os.pathsep.join(map(str, (project / "src", target)))
        assembled = work / "assembled"
        cache = assembled / "cache"
        cache.mkdir(parents=True)
        shutil.copyfile(work / "python.tar.gz", cache / "windows-python.tar.gz")
        say("4/9. Готуємо програму та OCR за перевіреним інвентарем.", "4/9. Preparing the exact application and OCR inventory.")
        _run(owner, [python, "-B", project / "packaging/res10_private_package.py", "assemble",
                     "--work", assembled, "--source-commit", actual, "--transfer-core",
                     "--wheel", package / recipe["application_wheel"]],
             work, environment, "core-assembly", cwd=project, timeout=2700)
        core = assembled / "bundle"
        _read(core / "bundle-manifest.json", MAX_MANIFEST, recipe["core_manifest_sha256"])
        say("5/9. Готуємо локальні Windows-бібліотеки.", "5/9. Preparing local Windows libraries.")
        _run(owner, [core / "runtime/python.exe", "-I", "-B", "-X", "utf8",
                     core / "tools/native-setup/setup_local_native.py", "--download",
                     "--output", output, "--ui-language", language],
             work, environment, "local-native", timeout=1200)
        _read(output / "bundle-manifest.json", MAX_MANIFEST, recipe["local_manifest_sha256"])
        say("6/9. Встановлюємо та перевіряємо програму.", "6/9. Installing and checking the application.")
        installed = output / ".venv/Scripts/python.exe"
        _run(owner, [output / "runtime/python.exe", "-I", "-B", "-X", "utf8", output / "install_windows.py"],
             work, environment, "offline-install", cwd=output, timeout=1200)
        _run(owner, [installed, "-I", "-B", "-X", "utf8", "-m", "pip", "check"], work, environment, "installed-pip", cwd=output)
        _run(owner, [installed, "-I", "-B", "-X", "utf8", "-m", "carr_library.native_checks", "--bundle-root", output],
             work, environment, "installed-native", cwd=output)
        _run(owner, [installed, "-I", "-B", "-X", "utf8", "-m", "carr_library", "--self-test"],
             work, environment, "installed-self-test", cwd=output)
        if with_audio:
            say("7/9. Готуємо локальний FFmpeg для студії й плеєра.", "7/9. Preparing local FFmpeg for the studio and player.")
            _run(owner, [installed, "-I", "-B", "-X", "utf8", output / "tools/audio-setup/setup_local_audio.py",
                         "--download", "--activate"], work, environment, "local-audio", cwd=output, timeout=1200)
            say("8/9. Готуємо три українські голоси Piper.", "8/9. Preparing three Ukrainian Piper voices.")
            _parents(output.parent)
            _run(owner, [installed, "-I", "-B", "-X", "utf8", project / "scripts/prepare_piper_studio_runtime.py",
                         "--destination", voice_output], work, environment, "local-ukrainian-voice", cwd=output, timeout=600)
            registration_source = work / "voice-registration.py"
            with registration_source.open("xb") as stream:
                stream.write(captured["setup_owner.py"])
            register_voice = "import json,runpy,sys; helper=runpy.run_path(sys.argv[1]); crt=helper['_prepare_voice_crt'](sys.argv[4],sys.argv[2]); result=helper['_voice_for_owner'](crt['manifest'],sys.argv[3]); result['local_crt']=crt; print(json.dumps(result,ensure_ascii=True))"
            voice_raw = _run(owner, [installed, "-I", "-B", "-X", "utf8", "-c", register_voice,
                                    registration_source, voice_output / "manifest.json", work, output],
                             work, environment, "voice-registration", cwd=output)
            voice = _json(voice_raw)
            if voice["status"] in {"PRESERVED_DISABLED", "EXISTING_PROFILE_NEEDS_REVIEW"}:
                say("Попередній профіль голосу збережено. Перегляньте його в налаштуваннях рушіїв програми.",
                    "The previous voice profile was preserved. Review it in the application's engine settings.")
        else:
            voice = {"status": "NOT_REQUESTED"}
            say("8/9. Аудіопідготовку не вибрано.", "8/9. Audio preparation was not selected.")
        select_language = "import sys; from carr_library import preferences; preferences.remember_interface_language(sys.argv[1]); print(preferences.selected_interface_language())"
        selected = _run(owner, [installed, "-I", "-B", "-X", "utf8", "-c", select_language, language],
                        work, environment, "interface-language", cwd=output)
        if selected.decode("ascii").strip() != language:
            raise ValueError("The installed application did not retain the selected interface language.")
        say("9/9. Готуємо локальну модель змістового пошуку MiniLM.",
            "9/9. Preparing the local MiniLM semantic search model.")
        # Reuse the exact acquisition/seal recipe from carr-windows.yml. Only
        # this isolated child enables downloads; normal application processes
        # keep their existing offline policy and never read an account token.
        acquire_model = '''import importlib.util,json,pathlib,shutil,sys
from huggingface_hub import hf_hub_download
helper_path,target,manifest,cache,license_path=map(pathlib.Path,sys.argv[1:])
spec=importlib.util.spec_from_file_location('owner_model_build',helper_path)
helper=importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
target.mkdir(parents=True,exist_ok=False)
for name in sorted(helper.FILES):
    source=hf_hub_download(helper.REPO,name,revision=helper.REVISION,cache_dir=cache,token=False)
    shutil.copyfile(source,target/name)
proof=helper.seal(target)
helper._publish_manifest(manifest,proof)
shutil.copyfile(license_path,target.parent/'MODEL_LICENSE.txt')
print(json.dumps(dict(status='PREPARED',revision=helper.REVISION,files=len(proof['hashes']))))
'''
        model_environment = dict(environment, HF_HUB_OFFLINE="0", HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
                                 HF_HOME=str(work / "model-hub"), HF_HUB_DOWNLOAD_TIMEOUT="15")
        model_directory, model_manifest = model_output / "minilm", model_output / "model-manifest.json"
        _run(owner, [installed, "-I", "-B", "-X", "utf8", "-c", acquire_model,
                     project / "packaging/model_bundle.py", model_directory, model_manifest,
                     work / "model-hub/cache", project / "packaging/MODEL_LICENSE.txt"],
             work, model_environment, "local-semantic-model", cwd=output, timeout=600)
        verify_model = '''import json,pathlib,sys
from carr_library.native_runtime import activate_bundled_runtime
native=activate_bundled_runtime()
from carr_library.semantic import APPROVED_MANIFEST,OfflineSemanticRanker,verify_model_bundle
verify_model_bundle(sys.argv[1],sys.argv[2])
ranker=OfflineSemanticRanker(sys.argv[1],sys.argv[2])
docs=('Railway transport connected industrial cities.','Залізниця з’єднувала промислові міста.',
      'Botanists studied flowers in a garden.','У саду ботаніки досліджували квіти.')
keys=tuple(('setup',str(i),'revision','page') for i in range(4))
ranked=ranker('How did trains link manufacturing towns?',tuple(zip(keys,docs)))
if set(ranked[:2])!=set(keys[:2]):
    raise ValueError('The local semantic model did not pass its cross-language installation check.')
result=dict(status='PASS',revision=APPROVED_MANIFEST['revision'],files=9,inference='PASS')
with pathlib.Path(sys.argv[3]).open('xb') as stream:
    stream.write((json.dumps(result)+'\\n').encode('utf-8'))
print(json.dumps(result))
'''
        semantic_receipt = work / "semantic-ready.json"
        _run(owner, [installed, "-I", "-B", "-X", "utf8", "-c", verify_model,
                     model_directory, model_manifest, semantic_receipt],
             work, environment, "offline-semantic-inference", cwd=output, timeout=180)
        semantic = _json(_read(semantic_receipt, 64000))
        semantic.update(directory=str(model_directory), manifest=str(model_manifest),
                        manifest_sha256=_sha(_read(model_manifest, 64000)))
        integrity = "import importlib.util,pathlib,sys; p=pathlib.Path('packaging/install_windows.py'); s=importlib.util.spec_from_file_location('owner_verifier',p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.verify(pathlib.Path(sys.argv[1]))"
        _run(owner, [python, "-B", "-c", integrity, output],
             work, environment, "final-integrity", cwd=project)
    if _ordinary(output / ".venv/.installation-complete").st_size != 0:
        raise ValueError("The completed installation marker is missing.")
    _read(output / "bundle-manifest.json", MAX_MANIFEST, recipe["local_manifest_sha256"])
    with launcher.open("xb") as stream:
        stream.write(launcher_bytes)
    result = dict(schema=1, status="INSTALLED", source_commit=actual, source_tree=tree,
                  core_manifest_sha256=recipe["core_manifest_sha256"],
                  installed_manifest_sha256=recipe["local_manifest_sha256"],
                  output=str(output), launcher=str(launcher), launcher_sha256=_sha(launcher_bytes),
                  ui_language=language,
                  ukrainian_voice=voice,
                  semantic=semantic,
                  audio_preparation="PREPARED_AND_SELECTED" if with_audio else "NOT_REQUESTED",
                  nvda="NOT_RUN", signed_release="NOT_CLAIMED")
    raw = (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    receipt = output.with_name(output.name + "-setup.json")
    with receipt.open("xb") as stream:
        stream.write(raw)
    with (work / "result.json").open("xb") as stream:
        stream.write(raw)
    say("Готово. Запуск програми:", "Ready. Application launcher:")
    print(result["launcher"], flush=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=Path(__file__).absolute().parent)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--ui-language", choices=("uk", "en"), default="uk")
    parser.add_argument("--download", action="store_true", help="Explicit consent to the complete local installation plan.")
    parser.add_argument("--without-audio", action="store_true", help="Prepare the OCR/library profile only.")
    args = parser.parse_args(argv)
    try:
        if not args.download:
            print("Open SetupResonance.cmd. No download or installation was started.")
            return 0
        if args.work is None:
            raise ValueError("Use the exact isolated Python selected by SetupResonance.cmd.")
        output = args.output or os.environ.get("RESONANCE_OWNER_OUTPUT")
        if output is None:
            base = os.environ.get("LOCALAPPDATA")
            if not base:
                raise ValueError("LOCALAPPDATA is unavailable; select a new output folder.")
            output = Path(base) / "Programs/Resonance" / ("Resonance-" + time.strftime("%Y%m%d-%H%M%S"))
        prepare(args.package, args.work, output, language=args.ui_language, with_audio=not args.without_audio)
        return 0
    except KeyboardInterrupt:
        print("Installation interrupted. Existing inputs and any prepared application folder were retained.", file=sys.stderr)
        return 130
    except Exception as error:
        print("Installation did not complete: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
