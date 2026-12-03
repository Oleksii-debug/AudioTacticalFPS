"""Explicit owner-local MusicGen setup using original Windows binary wheels.

Invoked by the installed application's component setup command. This installs
the official Transformers backend in a separate, ordinary physical Python
prefix. It never compiles packages, changes the installed core, or substitutes
another generation engine. Runtime/model license consent precedes acquisition.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import email.parser
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from uuid import uuid4
import zipfile

from carr_library.audio import musicgen_transformers as backend
from carr_library.audio.model_manifest import LocalModelManifest, local_path
from carr_library.installation_lease import installed_entrypoint
from carr_library import native_runtime as NATIVE
from carr_library.audio.jobs import file_identity, verified_reader, checked_directory, _finish_owned_stage
from carr_library.audio.model_manifest import _digest_snapshot

HERE = Path(__file__).absolute().parent
SUPPORT = HERE if HERE.name == 'musicgen-setup' else HERE / 'musicgen-setup'
SCHEMA = 'res05-musicgen-transformers-windows/1'
MAX_METADATA = 2 * 1024**2
MAX_PACKAGE_BYTES = 1024**3
MAX_INPUT_BYTES = 8 * 1024**3
INDEX_HOSTS = frozenset(('files.pythonhosted.org', 'download.pytorch.org',
                         'download-r2.pytorch.org'))
MODEL_HOSTS = frozenset(('huggingface.co', 'cdn-lfs.huggingface.co',
                         'cdn-lfs-us-1.hf.co', 'cdn-lfs-eu-1.hf.co',
                         'cas-bridge.xethub.hf.co', 'us.aws.cdn.hf.co'))
VENDOR_HOSTS = frozenset(('github.com', 'objects.githubusercontent.com',
                          'release-assets.githubusercontent.com'))
VERSIONS = {
    "Jinja2": "3.1.6",
    "MarkupSafe": "2.1.5",
    "PyYAML": "6.0.4",
    "certifi": "2022.12.7",
    "charset-normalizer": "2.1.1",
    "filelock": "4.2.4",
    "fsspec": "2026.9.0",
    "huggingface-hub": "0.19.4",
    "idna": "3.4",
    "mpmath": "1.3.0",
    "networkx": "3.6.1",
    "numpy": "1.26.4",
    "packaging": "26.4",
    "pip": "24.3.1",
    "protobuf": "4.25.3",
    "regex": "2026.12.2",
    "requests": "2.28.1",
    "safetensors": "0.4.3",
    "sentencepiece": "0.1.99",
    "setuptools": "68.2.2",
    "sympy": "1.12",
    "tokenizers": "0.13.3",
    "torch": "2.1.0+cpu",
    "tqdm": "4.70.1",
    "transformers": "4.33.3",
    "typing_extensions": "4.16.0",
    "urllib3": "1.26.13",
    "wheel": "0.43.0",
    "colorama": "0.4.6"
}

def normalized(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def plain(path, directory=False):
    path = Path(path)
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Links and reparse points are not admitted.")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Expected an ordinary directory.")
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Expected an ordinary unlinked file.")
    return info


def digest(path):
    before = plain(path)
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size) != (before.st_dev, before.st_ino, before.st_size):
            raise ValueError("Source changed before hashing.")
        for block in iter(lambda: stream.read(1024**2), b""):
            value.update(block)
        after = os.fstat(stream.fileno())
    final = plain(path)
    for item in (after, final):
        if (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns) != (
                before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns):
            raise ValueError("Source changed while hashing.")
    return value.hexdigest()


def bounded_json(path):
    info = plain(path)
    if info.st_size > MAX_METADATA:
        raise ValueError("Metadata is too large.")
    def unique(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError('Duplicate setup metadata field.')
            value[key] = item
        return value
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)


def checked_url(url, allowed):
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in allowed or
            parsed.username or parsed.password or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("Acquisition escaped its explicit HTTPS source hosts.")
    return url


class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed):
        self.allowed = allowed

    def redirect_request(self, request, fp, code, msg, headers, newurl):
        checked_url(newurl, self.allowed)
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def opener(allowed):
    # create_default_context may honor ambient SSLKEYLOGFILE. This manually
    # configured verification context has no ambient key-log file side effect.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), CheckedRedirect(allowed),
        urllib.request.HTTPSHandler(context=context))


def acquire(url, target, *, expected_sha, exact_bytes=None, maximum=MAX_PACKAGE_BYTES,
            allowed=INDEX_HOSTS, headers=None):
    checked_url(url, allowed)
    target = Path(target)
    if target.exists() or target.is_symlink():
        raise FileExistsError("Acquisition never overwrites an existing input.")
    parent = checked_directory(target.parent).lstat()
    parent_identity = (parent.st_dev, parent.st_ino)
    owner = None
    count = 0
    started = time.monotonic()
    value = hashlib.sha256()
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with opener(allowed).open(request, timeout=90) as incoming, target.open("xb") as outgoing:
            opened = os.fstat(outgoing.fileno())
            owner = (opened.st_dev, opened.st_ino)
            checked_url(incoming.geturl(), allowed)
            while block := incoming.read(1024**2):
                count += len(block)
                if time.monotonic() - started > 3600:
                    raise TimeoutError('Acquisition exceeded its one-hour budget.')
                if count > maximum or exact_bytes is not None and count > exact_bytes:
                    raise ValueError("Acquisition exceeded its bounded size.")
                value.update(block)
                outgoing.write(block)
        actual = value.hexdigest()
        current_parent = checked_directory(target.parent).lstat()
        current = plain(target)
        if ((current_parent.st_dev, current_parent.st_ino) != parent_identity
                or (current.st_dev, current.st_ino) != owner or current.st_size != count):
            raise ValueError("Acquisition output ownership changed.")
        if exact_bytes is not None and count != exact_bytes:
            raise ValueError("The exact upstream asset size changed.")
        if expected_sha is not None and actual != expected_sha:
            raise ValueError("The upstream bytes do not match their admitted hash.")
        return {"bytes": count, "sha256": actual}
    except BaseException as primary:
        _finish_owned_stage(target, owner, parent_identity, primary)
        raise


def wheel_records(directory, expected):
    records = {}
    for wheel in sorted(Path(directory).iterdir()):
        plain(wheel)
        if wheel.suffix != ".whl":
            raise ValueError("A wheelhouse contains a non-wheel file.")
        with zipfile.ZipFile(wheel) as archive:
            names = archive.namelist()
            if len(set(names)) != len(names):
                raise ValueError("Duplicate wheel member.")
            matches = [n for n in names if n.count("/") == 1 and n.endswith(".dist-info/METADATA")]
            if len(matches) != 1 or archive.getinfo(matches[0]).file_size > 1024**2:
                raise ValueError("Invalid wheel metadata.")
            metadata = email.parser.BytesParser().parsebytes(archive.read(matches[0]))
        name, version = metadata["Name"], metadata["Version"]
        key = normalized(name)
        if key not in expected or expected[key] != version or key in records:
            raise ValueError("Built wheel identity is outside the pinned dependency closure.")
        records[key] = {"name": name, "version": version, "filename": wheel.name,
                        "bytes": wheel.stat().st_size, "sha256": digest(wheel)}
    if set(records) != set(expected):
        raise ValueError("The final Windows wheel closure is incomplete.")
    return [records[k] for k in sorted(records)]


def admitted_installed_versions(records, expected):
    observed = {}
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("name"), str):
            raise ValueError("Invalid installed distribution metadata.")
        name, version = normalized(record["name"]), record.get("version")
        if name in observed or name not in expected or expected[name] != version:
            raise ValueError("The actual installed runtime escaped its exact dependency closure.")
        observed[name] = version
    if set(observed) != set(expected):
        raise ValueError("The actual installed runtime is missing a pinned distribution.")
    return observed


def write_hash_lock(path, directory, records):
    lines = []
    for record in records:
        asset = Path(directory) / record["filename"]
        if digest(asset) != record["sha256"]:
            raise ValueError("An admitted dependency changed before lock publication.")
        lines.append(asset.resolve().as_uri() + " --hash=sha256:" + record["sha256"])
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def child_environment(work):
    env = dict(os.environ)
    for key in tuple(env):
        if key.startswith(("PYTHON", "PIP_")) or key in (
                "SSLKEYLOGFILE", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                "http_proxy", "https_proxy", "all_proxy"):
            env.pop(key, None)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               TEMP=str(work), TMP=str(work), PIP_CONFIG_FILE=os.devnull)
    return env



def inputs(path=None, *, qualification=False):
    """The owner path accepts only the exact approved binary-wheel lock."""
    path = SUPPORT / 'source-lock.json' if path is None else Path(path)
    lock = bounded_json(path)
    if (lock.get('schema') != SCHEMA or lock.get('python') != '3.11.18'
            or lock.get('architecture') != 'AMD64'
            or lock.get('backend') != {
                'name': 'transformers', 'version': backend.RUNTIME_VERSION,
                'source_revision': backend.SOURCE_REVISION,
                'modeling_sha256': backend.MODELING_SHA256}
            or lock.get('model') != {
                'id': backend.MODEL_ID, 'revision': backend.MODEL_REVISION,
                'license': 'CC-BY-NC-4.0'}):
        raise ValueError('The reviewed MusicGen source/model/runtime identity changed.')
    notices = {
        'TRANSFORMERS_LICENSE.txt': '77fd4710def9ec3c0f6225800e0235f15a425abd4a8b03559127fcd782612049',
        'MUSICGEN_MODEL_CARD.md': 'fd82bcd1695c15550d5a047b911980038fc776f3bf417450c4596c6486d0cd2d',
    }
    if lock.get('notices') != notices:
        raise ValueError('The original runtime/model notice identities changed.')
    for name, expected in notices.items():
        if digest(path.parent / name) != expected:
            raise ValueError('An original runtime/model notice changed.')
    if lock.get('versions') != VERSIONS:
        raise ValueError('The exact Transformers dependency closure changed.')
    if lock.get('windows_qualified') is not True and not qualification:
        raise ValueError('This MusicGen runtime has not completed its Windows qualification.')
    expected = {normalized(k): v for k, v in VERSIONS.items()}
    records, filenames = {}, set()
    wheels = lock.get('wheels')
    if not isinstance(wheels, list) or len(wheels) != len(expected):
        raise ValueError('A complete immutable Windows wheel lock is required.')
    for row in wheels:
        if not isinstance(row, dict) or set(row) != {'name', 'version', 'filename', 'url', 'bytes', 'sha256'}:
            raise ValueError('Invalid locked wheel fields.')
        key = normalized(row['name']) if isinstance(row['name'], str) else ''
        filename = row['filename']
        if (key not in expected or row['version'] != expected[key] or key in records
                or not isinstance(filename, str) or not re.fullmatch(r'[A-Za-z0-9_.+-]+\.whl', filename)
                or filename.casefold() in filenames
                or type(row['bytes']) is not int or not 0 < row['bytes'] <= MAX_PACKAGE_BYTES
                or not isinstance(row['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', row['sha256'])):
            raise ValueError('Unpinned, duplicate or non-wheel dependency.')
        if not isinstance(row['url'], str):
            raise ValueError('The wheel acquisition URL must be text.')
        checked_url(row['url'], INDEX_HOSTS)
        if urllib.parse.unquote(urllib.parse.urlsplit(row['url']).path.rsplit('/', 1)[-1]) != filename:
            raise ValueError('The original wheel URL does not name the locked file.')
        records[key] = row
        filenames.add(filename.casefold())
    if set(records) != set(expected):
        raise ValueError('The exact Windows wheel closure is incomplete.')
    return lock


def _run(command, *, environment, timeout):
    # There are no package builds or shell commands. pip installs only the
    # admitted original wheels. subprocess.run terminates its direct child on
    # interruption; the binary-only pip path never invokes build subprocesses.
    return subprocess.run([str(x) for x in command], env=environment, check=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)


def _copy_prefix(source, target):
    """Copy the selected interpreter's own stdlib; never inherit its packages."""
    source = local_path(source)
    plain(source, directory=True)
    for directory, dirs, files in os.walk(source, followlinks=False):
        directory = Path(directory)
        if directory == source:
            dirs[:] = [p for p in dirs if p != 'Scripts']
        if directory == source / 'Lib':
            dirs[:] = [p for p in dirs if p != 'site-packages']
        for name in (*dirs, *files):
            plain(directory / name, directory=(name in dirs))
    def ignore(directory, names):
        if Path(directory) == source:
            return ['Scripts']
        return ['site-packages'] if Path(directory) == source / 'Lib' else []
    shutil.copytree(source, target, symlinks=False, ignore=ignore)
    (target / 'Lib' / 'site-packages').mkdir(exist_ok=True)
    plain(target / 'python.exe')


def external_output(value):
    output = local_path(value, must_exist=False)
    prefix = Path(sys.prefix).resolve()
    application = prefix.parent if prefix.name.casefold() == '.venv' else prefix
    for owned in (application, Path(sys.base_prefix).resolve()):
        if output.is_relative_to(owned) or owned.is_relative_to(output):
            raise ValueError('The component must remain outside the installed application.')
    return output


def _copy(source, destination, expected, *, maximum=MAX_INPUT_BYTES):
    """Copy a single admitted snapshot, without following a substituted input."""
    source = local_path(source)
    before = source.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > maximum:
        raise ValueError("Companion inputs must be bounded independent regular files.")
    digest, count = hashlib.sha256(), 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    with verified_reader(source, expected_identity=file_identity(before)) as incoming, destination.open("xb") as outgoing:
        for block in iter(lambda: incoming.read(1024 * 1024), b""):
            count += len(block)
            if count > maximum:
                raise ValueError("Companion input exceeds its byte allowance.")
            digest.update(block)
            outgoing.write(block)
    if count != before.st_size or digest.hexdigest() != expected:
        raise ValueError("Companion input differs from its reviewed SHA256: " + source.name)
    if source.stat().st_nlink != 1:
        raise ValueError("A companion input acquired a hard link during staging.")
    return count

def _stage_native_runtime(source, runtime, provenance, expected):
    """Reuse the reviewed private supplement; leave CPython's DLLs untouched."""
    source = local_path(source)
    admitted = NATIVE.verify_native_runtime(source)
    if admitted != expected:
        raise ValueError("The private native supplement changed after admission.")
    inner, inner_hash = NATIVE._read_snapshot(source / NATIVE.MANIFEST)
    if inner_hash != admitted["manifest_sha256"]:
        raise ValueError("The private native manifest changed after admission.")
    for name, checksum in NATIVE.HOST_DLLS.items():
        actual, _size = _digest_snapshot(runtime / name, require_unlinked=True, max_bytes=NATIVE.MAX_BYTES)
        if actual != checksum:
            raise ValueError("The pinned bundled Python host DLL changed: " + name)
    existing = {path.name.casefold() for path in runtime.iterdir()}
    if any(name.casefold() in existing for name in NATIVE.DLLS):
        raise ValueError("An app-local native supplement DLL collides with existing runtime content.")
    # Keep the entire approved supplement, including original Microsoft notices,
    # its inner manifest, source lock and static compatibility record.
    inventory = {**inner["files"], NATIVE.MANIFEST: inner_hash}
    for name, checksum in sorted(inventory.items()):
        _copy(source / name, provenance / name, checksum, maximum=NATIVE.MAX_BYTES)
    if NATIVE.verify_native_runtime(provenance) != admitted:
        raise ValueError("The private native supplement changed while being copied.")
    # A parent process's AddDllDirectory does not apply to the ASR subprocess.
    # Place only the admitted MSVCP files beside its python.exe. Windows loader
    # behavior still requires actual target execution; no DLL is loaded here.
    for name, (_size, checksum) in sorted(NATIVE.DLLS.items()):
        _copy(provenance / "bin" / name, runtime / name, checksum, maximum=NATIVE.MAX_BYTES)
    for name, checksum in NATIVE.HOST_DLLS.items():
        if _digest_snapshot(runtime / name, require_unlinked=True, max_bytes=NATIVE.MAX_BYTES)[0] != checksum:
            raise ValueError("The bundled Python host DLL changed during native staging: " + name)
    return admitted



def native_source(explicit=None):
    if explicit is not None:
        return local_path(explicit)
    root = NATIVE._discover()
    if root is None:
        raise ValueError('The installed core has no reviewed local native supplement.')
    source, _ = NATIVE._bundle_admission(root)
    if source is None:
        raise ValueError('This installation has no reviewed local native supplement. Run SetupLocalNative.cmd '
                         'from a fresh complete core package, then open its new Start-menu shortcut before setting up MusicGen.')
    NATIVE._check_host(root)
    NATIVE._check_loaded_host()
    return source



NATIVE_PROBE = "\nimport ctypes, hashlib, importlib.metadata, json, pathlib, re, sys\nfrom ctypes import wintypes\nPath = pathlib.Path\nWINDOWS_BASELINE_CRT = {'msvcrt.dll', 'ucrtbase.dll', 'msvcp_win.dll'}\ndef sha(path):\n    digest = hashlib.sha256()\n    with Path(path).open('rb') as stream:\n        total = 0\n        for block in iter(lambda: stream.read(1024 * 1024), b''):\n            total += len(block)\n            if total > 1024**3:\n                raise ValueError('Loaded module exceeds its hash budget')\n            digest.update(block)\n    return digest.hexdigest()\ndef audit(event, args):\n    if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',\n                 'socket.sendto', 'urllib.Request', 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:\n        raise PermissionError('MusicGen native import probe denies network and child execution')\nsys.addaudithook(audit)\nruntime = Path(sys.executable).absolute().parent\nrequest = json.loads(sys.stdin.buffer.read(4096))\nif Path(sys.prefix).absolute() != runtime or Path(sys.base_prefix).absolute() != runtime:\n    raise ValueError('MusicGen interpreter borrowed an external prefix')\nfor name, expected in request.items():\n    if sha(runtime / name) != expected:\n        raise ValueError('The reviewed app-local Microsoft runtime changed: ' + name)\ndef native_module_flags(name):\n    \"\"\"Distinguish OS CRT components from versioned VC/OpenMP prerequisites.\n\n    Microsoft documents msvcrt.dll as the legacy Windows CRT and the UCRT as an\n    OS component. Keep those observations; never copy or redistribute OS DLLs.\n    \"\"\"\n    normalized = name.casefold()\n    return {\n        \"windows_baseline_crt\": normalized in WINDOWS_BASELINE_CRT,\n        \"vc_or_openmp\": bool(re.match(\n            r\"^(msvcp\\d|msvcr\\d|vcruntime\\d|concrt\\d|vcomp\\d|libiomp|libomp|libgomp)\",\n            normalized)),\n    }\n\n\ndef loaded_modules(runtime):\n    \"\"\"Observe actual loaded Windows modules, including external VC prerequisites.\"\"\"\n    psapi = ctypes.WinDLL(\"psapi\", use_last_error=True)\n    kernel = ctypes.WinDLL(\"kernel32\", use_last_error=True)\n    kernel.GetCurrentProcess.argtypes = []\n    kernel.GetCurrentProcess.restype = wintypes.HANDLE\n    psapi.EnumProcessModulesEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE),\n                                          wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]\n    psapi.EnumProcessModulesEx.restype = wintypes.BOOL\n    psapi.GetModuleFileNameExW.argtypes = [wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]\n    psapi.GetModuleFileNameExW.restype = wintypes.DWORD\n    modules = (wintypes.HMODULE * 4096)()\n    needed = wintypes.DWORD()\n    handle = kernel.GetCurrentProcess()\n    if not psapi.EnumProcessModulesEx(handle, modules, ctypes.sizeof(modules), ctypes.byref(needed), 3):\n        raise ctypes.WinError(ctypes.get_last_error())\n    if needed.value > ctypes.sizeof(modules):\n        raise ValueError(\"Loaded native module inventory exceeds its allowance.\")\n    rows = []\n    for module in modules[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:\n        buffer = ctypes.create_unicode_buffer(32768)\n        length = psapi.GetModuleFileNameExW(handle, module, buffer, len(buffer))\n        if not length or length >= len(buffer):\n            raise ctypes.WinError(ctypes.get_last_error())\n        path = Path(buffer.value)\n        rows.append({\"name\": path.name, \"path\": str(path), \"sha256\": sha(path),\n                     \"in_bundled_runtime\": path.is_relative_to(runtime),\n                     **native_module_flags(path.name)})\n    return sorted(rows, key=lambda row: row[\"path\"].casefold())\n\n\ndef require_bundled_native_modules(report, runtime, *, phase):\n    \"\"\"Record all observed modules and reject borrowed VC/OpenMP prerequisites.\"\"\"\n    modules = loaded_modules(runtime)\n    external = [row for row in modules if row[\"vc_or_openmp\"] and not row[\"in_bundled_runtime\"]]\n    report.update(loaded_native_modules=modules, external_vc_or_openmp_modules=external,\n                  loaded_vc_or_openmp_all_bundled=not external)\n    report.setdefault(\"native_closure_observations\", []).append({\n        \"phase\": phase, \"loaded_native_modules\": modules,\n        \"external_vc_or_openmp_modules\": external,\n        \"loaded_vc_or_openmp_all_bundled\": not external,\n        \"policy\": \"versioned VC/OpenMP prerequisites must load from the acquired runtime; OS DLLs remain external\",\n    })\n    if external:\n        raise ValueError(\"A versioned VC/OpenMP prerequisite loaded outside the acquired runtime during \"\n                         + phase + \": \" + \", \".join(row[\"name\"] for row in external))\n\n\nimport numpy, torch, transformers\nif torch.__version__ != '2.1.0+cpu' or transformers.__version__ != '4.33.3' or numpy.__version__ != '1.26.4':\n    raise ValueError('The actual inference imports differ from the pinned runtime')\nif torch.version.cuda is not None:\n    raise ValueError('The owner runtime must use the reviewed CPU Torch wheel')\nreport = {}\nrequire_bundled_native_modules(report, runtime, phase='actual-torch-import')\nfor row in report['loaded_native_modules']:\n    if row['name'].casefold() in request and row['sha256'] != request[row['name'].casefold()]:\n        raise ValueError('An actually loaded Microsoft runtime has unreviewed bytes')\nprint(json.dumps({\n    'native_imports_status': 'PASS',\n    'loaded_vc_or_openmp_all_bundled': report['loaded_vc_or_openmp_all_bundled'],\n    'external_vc_or_openmp_modules': report['external_vc_or_openmp_modules'],\n    'observed_runtime_modules': [row for row in report['loaded_native_modules']\n                                 if row['in_bundled_runtime'] or row['vc_or_openmp']],\n    'torch': torch.__version__, 'transformers': transformers.__version__,\n    'numpy': numpy.__version__, 'cuda': torch.version.cuda,\n    'scope': 'Actual imports and loaded-module ownership; not inference or a complete host PE graph'\n}, sort_keys=True))\n"


def verify_runtime_child(python, environment, *, cache_root):
    # Transformers 4.33.3 initializes hub/version.txt on its first import.
    # Warm that exact owned cache before the complete component is sealed.
    cache = local_path(cache_root) / 'hf-cache'
    cache.mkdir()
    hub = cache / 'hub'
    hub.mkdir()
    plain(cache, directory=True)
    plain(hub, directory=True)
    expected = dict(NATIVE.HOST_DLLS)
    expected.update({name: checksum for name, (_, checksum) in NATIVE.DLLS.items()})
    environment = dict(environment)
    environment.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                       HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1',
                       TOKENIZERS_PARALLELISM='false',
                       HF_HOME=str(cache), HUGGINGFACE_HUB_CACHE=str(hub),
                       HF_HUB_CACHE=str(hub), TRANSFORMERS_CACHE=str(hub),
                       PYTORCH_TRANSFORMERS_CACHE=str(hub),
                       PYTORCH_PRETRAINED_BERT_CACHE=str(hub),
                       TORCH_HOME=str(Path(cache_root) / 'torch-cache'))
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        result = subprocess.run([str(python), '-I', '-B', '-u', '-c', NATIVE_PROBE],
                                input=json.dumps(expected).encode('ascii'),
                                stdout=output, stderr=errors, env=environment, timeout=120)
        output.seek(0); raw = output.read(MAX_METADATA + 1)
        errors.seek(0); diagnostic = errors.read(MAX_METADATA + 1)
    if len(raw) > MAX_METADATA or len(diagnostic) > MAX_METADATA:
        raise ValueError('The actual native import probe exceeded its output budget.')
    if result.returncode:
        raise ValueError('Actual MusicGen native import failed: ' +
                         diagnostic[-4096:].decode('utf-8', errors='replace'))
    report = json.loads(raw)
    if (report.get('native_imports_status') != 'PASS'
            or report.get('loaded_vc_or_openmp_all_bundled') is not True
            or report.get('external_vc_or_openmp_modules') != []):
        raise ValueError('The actual MusicGen native closure did not qualify.')
    marker = hub / 'version.txt'
    if plain(marker).st_size != 1:
        raise ValueError('The actual Transformers cache initialization did not complete.')
    with verified_reader(marker) as stream:
        if stream.read(2) != b'1':
            raise ValueError('The actual Transformers cache initialization did not complete.')
    return report


def prepare_runtime(root, lock, *, work, native_runtime=None):
    if sys.platform != 'win32' or sys.version_info[:3] != (3, 11, 18) or sys.maxsize <= 2**32:
        raise ValueError('The reviewed MusicGen runtime requires Windows x64 CPython 3.11.18.')
    root, work = Path(root), Path(work)
    root = external_output(root)
    work = local_path(work)
    plain(work, directory=True)
    if root.exists() or root.is_symlink():
        raise FileExistsError('Choose a new external MusicGen folder; existing files are never replaced.')
    if shutil.disk_usage(root.parent).free < 8 * 1024**3:
        raise OSError('MusicGen setup requires at least 8 GiB of free disk space.')
    root.mkdir()
    runtime = root / 'runtime'
    source = native_source(native_runtime)
    native_expected = NATIVE.verify_native_runtime(source)
    _copy_prefix(Path(sys.base_prefix), runtime)
    native_report = _stage_native_runtime(source, runtime, root / 'native-provenance', native_expected)
    python = runtime / 'python.exe'
    environment = child_environment(work)
    expected_prefix = str(runtime.resolve())
    _run([python, '-I', '-B', '-c',
          'import pathlib,sys; assert pathlib.Path(sys.prefix).resolve()==pathlib.Path(sys.argv[1]); '
          'assert pathlib.Path(sys.base_prefix).resolve()==pathlib.Path(sys.argv[1])',
          expected_prefix], environment=environment, timeout=30)
    _run([python, '-I', '-B', '-m', 'ensurepip', '--default-pip'],
         environment=environment, timeout=120)
    downloads = work / 'wheels'
    downloads.mkdir()
    for row in lock['wheels']:
        print('Package / Пакет: ' + row['name'] + ' ' + row['version'], flush=True)
        acquire(row['url'], downloads / row['filename'], expected_sha=row['sha256'],
                exact_bytes=row['bytes'])
    records = wheel_records(downloads, {normalized(k): v for k, v in VERSIONS.items()})
    expected_rows = {row['filename']: row for row in lock['wheels']}
    if any(row['sha256'] != expected_rows[row['filename']]['sha256']
           or row['bytes'] != expected_rows[row['filename']]['bytes'] for row in records):
        raise ValueError('Downloaded wheels differ from the immutable upstream lock.')
    wheel_lock = work / 'requirements.txt'
    write_hash_lock(wheel_lock, downloads, records)
    pip = [python, '-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check']
    _run(pip + ['install', '--no-index', '--no-deps', '--only-binary=:all:', '--no-compile',
                '--no-cache-dir', '--require-hashes', '--force-reinstall', '-r', wheel_lock],
         environment=environment, timeout=600)
    _run(pip + ['check'], environment=environment, timeout=120)
    code = ('import importlib.metadata,json; '
            'print(json.dumps([{"name":d.metadata["Name"],"version":d.version} '
            'for d in importlib.metadata.distributions()]))')
    result = subprocess.run([str(python), '-I', '-B', '-c', code], env=environment,
                            capture_output=True, check=True, timeout=60)
    if len(result.stdout) > MAX_METADATA:
        raise ValueError('Installed distribution inventory exceeded its bound.')
    installed = admitted_installed_versions(json.loads(result.stdout),
                                            {normalized(k): v for k, v in VERSIONS.items()})
    return {'schema': 'res05-transformers-runtime/1', 'wheels': records,
            'installed_versions': installed, 'python': '3.11.18', 'architecture': 'AMD64',
            'compiled_packages': [], 'unresolved_dependencies': [], 'backend': lock['backend'],
            'native_supplement': native_report,
            'native_imports': verify_runtime_child(python, environment, cache_root=root)}


def prepare_assets(root):
    root = local_path(root)
    plain(root / 'hf-cache', directory=True)
    plain(root / 'hf-cache' / 'hub', directory=True)
    model = root / 'model'
    model.mkdir()
    for name, size, checksum in backend.ASSETS:
        print('Model / Модель: ' + name, flush=True)
        acquire('https://huggingface.co/' + backend.MODEL_ID + '/resolve/' +
                backend.MODEL_REVISION + '/' + name + '?download=true',
                model / name, expected_sha=checksum, exact_bytes=size,
                maximum=3 * 1024**3, allowed=MODEL_HOSTS)
    return [{'name': name, 'bytes': size, 'sha256': digest(model / name)}
            for name, size, _ in backend.ASSETS]


def seal(root, lock, runtime_report):
    root = local_path(root)
    target = root / 'local-model.json'
    if target.exists():
        raise FileExistsError('The model manifest is already sealed.')
    (root / 'installation-lock.json').write_text(json.dumps(lock, sort_keys=True), encoding='utf-8')
    (root / 'runtime-receipt.json').write_text(json.dumps(runtime_report, sort_keys=True), encoding='utf-8')
    files = {}
    for number, path in enumerate(sorted(root.rglob('*')), 1):
        if number > 65536:
            raise ValueError('The component inventory exceeds its entry budget.')
        plain(path, directory=path.is_dir())
        if path.is_file():
            files[path.relative_to(root).as_posix()] = digest(path)
    if len(files) > 40960:
        raise ValueError('The component inventory exceeds its file budget.')
    payload = {'schema_version': 1, 'engine': 'musicgen', 'model_id': backend.MODEL_ID,
               'revision': backend.MODEL_REVISION, 'license': 'CC-BY-NC-4.0',
               'license_accepted': True, 'trusted_weights': True, 'personal_noncommercial': True,
               'files': files, 'settings': {
                   'backend': 'transformers', 'source_revision': backend.SOURCE_REVISION,
                   'runtime_version': backend.RUNTIME_VERSION, 'device': 'cpu',
                   'python': 'runtime/python.exe', 'timeout_seconds': 3600}}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=True).encode('ascii')
    if len(raw) > 16 * 1024**2:
        raise ValueError('The complete model manifest exceeds its byte budget.')
    with target.open('xb') as stream:
        stream.write(raw)
    manifest = LocalModelManifest.load(target, engine='musicgen')
    manifest.verify(require_complete=True, require_unlinked=True)
    return manifest


def prepare(output, *, accept_personal_noncommercial, qualification=False, lock_path=None, native_runtime=None):
    if accept_personal_noncommercial is not True:
        raise ValueError('Explicit acceptance of the MusicGen noncommercial model terms is required.')
    lock = inputs(lock_path, qualification=qualification)
    output = external_output(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='res05-musicgen-setup-', dir=output.parent) as temporary:
        runtime_report = prepare_runtime(output, lock, work=Path(temporary), native_runtime=native_runtime)
        assets = prepare_assets(output)
        manifest = seal(output, lock, runtime_report)
    return manifest, {'runtime': runtime_report, 'model_assets': assets,
                      'manifest_sha256': manifest.manifest_sha256}


def register(manifest, library):
    from carr_library.runtime_settings import EngineProfileStore
    store = EngineProfileStore(local_path(library))
    profile = store.register(manifest.path,
                             name='MusicGen Small (Transformers) ' + manifest.manifest_sha256[:8],
                             expected_sha256=manifest.manifest_sha256, enabled=True)
    if store.admit(profile.id, engine='musicgen').manifest.manifest_sha256 != manifest.manifest_sha256:
        raise ValueError('The saved MusicGen registration changed during admission.')
    return profile


def default_output():
    base = os.environ.get('LOCALAPPDATA')
    if not base:
        raise ValueError('Windows did not provide the local application-data folder.')
    parent = local_path(Path(base) / 'Resonance' / 'components', must_exist=False)
    return parent / ('musicgen-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S') +
                     '-' + uuid4().hex[:8])


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--interactive', action='store_true')
    action.add_argument('--plan', action='store_true')
    action.add_argument('--download', action='store_true')
    parser.add_argument('--accept-personal-noncommercial', action='store_true')
    parser.add_argument('--library', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--pause', action='store_true')
    args = parser.parse_args(argv)
    try:
        lock = inputs()
        output = external_output(args.output or default_output())
        library = local_path(args.library) if args.library is not None else None
        if library is not None and (output.is_relative_to(library) or library.is_relative_to(output)):
            raise ValueError('Keep the MusicGen component separate from the library.')
        if not (args.interactive or args.download):
            print(json.dumps({'backend': lock['backend'], 'model': lock['model'],
                  'download_bytes': sum(row['bytes'] for row in lock['wheels']) +
                                    sum(size for _, size, _ in backend.ASSETS)}, sort_keys=True))
            return 0
        accepted = args.accept_personal_noncommercial
        if args.interactive:
            print('MusicGen Small / Transformers 4.33.3 / Windows CPU')
            print('Модель CC-BY-NC-4.0: лише особисте некомерційне використання.\n'
                  'Model CC-BY-NC-4.0: personal noncommercial use only.')
            print('Оригінальні ліцензії / Original licenses: ' + str(SUPPORT))
            print('Автоматичне встановлення готових пакетів; компілятор не потрібний.\n'
                  'Original binary packages install automatically; no compiler is required.')
            print('Папка компонента / Component folder: ' + str(output))
            print('Потрібно 8 GiB вільного місця / 8 GiB free disk space required.')
            if library is not None:
                print('Профіль буде ввімкнено в цій бібліотеці / Enable profile in this library: ' + str(library))
            accepted = input('Прийняти умови та встановити? / Accept terms and install? Enter YES: ').strip() == 'YES'
            if not accepted:
                print('Скасовано / Cancelled.')
                return 0
        manifest, report = prepare(output, accept_personal_noncommercial=accepted)
        profile = register(manifest, library) if library is not None else None
        print('Готово / Ready: ' + str(manifest.path))
        if profile is not None:
            print('Профіль / Profile: ' + profile.name)
            print('Аудіостудія → Виробництво → Згенерувати локальне аудіо → Музика → MusicGen → цей профіль.\n'
                  'Audio Studio → Production → Generate local audio → Music → MusicGen → this named profile.')
        else:
            print('Інструменти → Профілі локальних рушіїв: додайте цей маніфест у вибраній бібліотеці.\n'
                  'Tools → Local engine profiles: register this manifest in your chosen library.')
        return 0
    except EOFError:
        print('Скасовано / Cancelled.')
        return 0
    except (KeyboardInterrupt, InterruptedError):
        print('Зупинено / Stopped. Existing installations and registrations were preserved.', file=sys.stderr)
        return 130
    except Exception as error:
        print('Не виконано / Not completed: ' + type(error).__name__ + ': ' + str(error), file=sys.stderr)
        return 1
    finally:
        if args.pause:
            try:
                input('Натисніть Enter / Press Enter…')
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == '__main__':
    raise SystemExit(main())
