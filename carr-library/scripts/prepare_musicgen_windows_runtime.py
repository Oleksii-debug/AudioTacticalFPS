#!/usr/bin/env python3
"""Build an ephemeral Windows MusicGen dependency candidate, never the app.

The existing MusicGen worker, model pins and full-inventory checks are reused.
The first Windows run records exact source archives, built wheels, native files
and their hashes. Its observed lock is evidence for review, not an owner release
authorization. No model, runtime, generated audio or native payload is uploaded.
"""
from __future__ import annotations

import email.parser
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tarfile
import urllib.parse
import urllib.request
import zipfile

SCHEMA = "res05-windows-musicgen-build-candidate/1"
MAX_METADATA = 2 * 1024**2
MAX_PACKAGE_BYTES = 1024**3
MAX_VENDOR_BYTES = 512 * 1024**2
MAX_VENDOR_ENTRIES = 8192
PYAV_SOURCE_SHA256 = "48223f000a252070f8e700ff634bb7fb3aa1b7bc7e450373029fbdd6f369ac31"
AUDIOCRAFT_REVISION = "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d"
BOOTSTRAP = ("pip", "setuptools", "wheel", "Cython", "numpy")
EXPECTED_CPU = {"torch": "2.1.0+cpu", "torchaudio": "2.1.0+cpu",
                "torchvision": "0.16.0+cpu", "av": "11.0.0"}
INDEX_HOSTS = frozenset(("files.pythonhosted.org", "download.pytorch.org",
                         "download-r2.pytorch.org"))
VENDOR_HOSTS = frozenset(("api.github.com", "github.com", "objects.githubusercontent.com",
                         "release-assets.githubusercontent.com"))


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
    return json.loads(Path(path).read_text(encoding="utf-8"))


def source_spec(path):
    spec = bounded_json(path)
    if spec.get("schema") != SCHEMA or spec.get("status") != "UNQUALIFIED_WINDOWS_CANDIDATE":
        raise ValueError("Unrecognized qualification specification.")
    if spec.get("python") != "3.11.9" or spec.get("architecture") != "AMD64":
        raise ValueError("Wrong qualification ABI.")
    if spec.get("audiocraft", {}).get("revision") != AUDIOCRAFT_REVISION:
        raise ValueError("The approved AudioCraft source changed.")
    if spec.get("pyav", {}).get("source_sha256") != PYAV_SOURCE_SHA256:
        raise ValueError("The approved PyAV source changed.")
    versions = spec.get("versions")
    if not isinstance(versions, dict) or not 100 <= len(versions) <= 180:
        raise ValueError("Expected the complete version inventory, not a partial requirements list.")
    if any(not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or
           not re.fullmatch(r"[A-Za-z0-9.+_-]+", version)
           for name, version in versions.items()):
        raise ValueError("Invalid package identity.")
    canonical = {normalized(k): v for k, v in versions.items()}
    if len(canonical) != len(versions) or any(canonical.get(k) != v for k, v in EXPECTED_CPU.items()):
        raise ValueError("Wrong or ambiguous reviewed framework versions.")
    return spec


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
    count = 0
    value = hashlib.sha256()
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with opener(allowed).open(request, timeout=90) as incoming, target.open("xb") as outgoing:
            checked_url(incoming.geturl(), allowed)
            while block := incoming.read(1024**2):
                count += len(block)
                if count > maximum or exact_bytes is not None and count > exact_bytes:
                    raise ValueError("Acquisition exceeded its bounded size.")
                value.update(block)
                outgoing.write(block)
        actual = value.hexdigest()
        if exact_bytes is not None and count != exact_bytes:
            raise ValueError("The exact upstream asset size changed.")
        if expected_sha is not None and actual != expected_sha:
            raise ValueError("The upstream bytes do not match their admitted hash.")
        return {"bytes": count, "sha256": actual}
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def vendor_members(archive):
    members = []
    for count, member in enumerate(archive, 1):
        if count > MAX_VENDOR_ENTRIES:
            raise ValueError("The development archive entry budget was exceeded.")
        members.append(member)
    if not members:
        raise ValueError("The development archive is empty.")
    seen = set()
    total = 0
    accepted = []
    for member in members:
        name = member.name
        while name.startswith("./"):
            name = name[2:]
        if name in ("", ".") and member.isdir():
            continue
        path = PurePosixPath(name)
        if (path.is_absolute() or "\\" in name or ":" in name or
                any(ord(char) < 32 or ord(char) == 127 for char in name) or
                any(part in ("", ".", "..") for part in name.rstrip("/").split("/")) or
                any(part.endswith((" ", ".")) for part in path.parts) or
                any(re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part)
                    for part in path.parts)):
            raise ValueError("Unsafe Windows archive member path.")
        key = path.as_posix().casefold()
        if key in seen or not (member.isfile() or member.isdir()):
            raise ValueError("Duplicate, linked or special development archive member.")
        seen.add(key)
        if member.isfile():
            total += member.size
            if member.size < 0 or total > MAX_VENDOR_BYTES:
                raise ValueError("Development archive payload budget exceeded.")
        accepted.append((member, path))
    return accepted


def extract_vendor(source, destination, *, require_layout=True):
    destination = Path(destination)
    destination.mkdir(exist_ok=False)
    with tarfile.open(source, "r:gz") as archive:
        members = vendor_members(archive)  # Preflight all members before writing.
        for member, relative in members:
            target = destination.joinpath(*relative.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as incoming, target.open("xb") as output:
                shutil.copyfileobj(incoming, output, length=1024**2)
            if plain(target).st_size != member.size:
                raise ValueError("Development archive extraction changed size.")
    if require_layout:
        for name in ("bin", "include", "lib"):
            plain(destination / name, directory=True)


def report_inputs(report, versions):
    if report.get("version") != "1" or not isinstance(report.get("install"), list):
        raise ValueError("Unsupported pip acquisition report.")
    expected = {normalized(k): v for k, v in versions.items()}
    records = {}
    for item in report["install"]:
        metadata = item.get("metadata", {})
        name, version = metadata.get("name", ""), metadata.get("version", "")
        key = normalized(name)
        download = item.get("download_info", {})
        url = checked_url(download.get("url", ""), INDEX_HOSTS)
        checksum = download.get("archive_info", {}).get("hashes", {}).get("sha256")
        if (key not in expected or expected[key] != version or key in records or
                not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum)):
            raise ValueError("Unpinned, duplicate or hashless dependency was resolved.")
        filename = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])
        if (not filename or not re.fullmatch(r"[A-Za-z0-9_.+-]+", filename) or
                not filename.endswith((".whl", ".tar.gz", ".zip"))):
            raise ValueError("Unsafe dependency archive filename.")
        if key == "av" and checksum != PYAV_SOURCE_SHA256:
            raise ValueError("Only the reviewed unchanged PyAV 11 source archive is admitted.")
        records[key] = {"name": name, "version": version, "filename": filename,
                        "url": url, "sha256": checksum}
    if set(records) != set(expected):
        raise ValueError("The full pinned dependency inventory was not resolved.")
    return [records[k] for k in sorted(records)]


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


NATIVE_STARTUP = '''"""Owned PyAV development DLL activation for this complete prefix only."""
import os
from pathlib import Path
import stat
import sys
try:
    root = Path(sys.executable).parent
    directory = root / "ffmpeg" / "bin"
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise RuntimeError("The owned MusicGen native directory is not ordinary.")
    NATIVE_HANDLES = [os.add_dll_directory(str(directory))]
    if NATIVE_HANDLES[0] is None:
        raise RuntimeError("The native loader did not retain a directory handle.")
except Exception as error:
    # site.py catches Exception in .pth files; SystemExit prevents continuing
    # with an ambient or incomplete native search path.
    raise SystemExit("Owned MusicGen native activation failed.") from error
'''


def prepare_runtime(args, qualification):
    if sys.platform != "win32" or sys.version_info[:3] != (3, 11, 9):
        raise ValueError("This qualification requires Windows CPython 3.11.9.")
    if sys.maxsize <= 2**32:
        raise ValueError("The reviewed dependency closure is Windows x64.")
    spec_path = Path(__file__).with_name("musicgen-windows-build-candidate.json")
    spec = source_spec(spec_path)
    manifest_module, _ = qualification.source_modules(args)
    args.root.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(args.root.parent).free < 12 * 1024**3:
        raise OSError("At least 12 GiB of free qualification space is required.")
    args.root.mkdir(exist_ok=False)
    work = args.root.parent / (args.root.name + "-build")
    work.mkdir(exist_ok=False)
    env = child_environment(work)
    runtime = args.root / "runtime"
    # A complete physical prefix satisfies the existing model inventory guard;
    # a venv that borrows an external stdlib does not.
    shutil.copytree(Path(sys.base_prefix), runtime, symlinks=False)
    python = runtime / "python.exe"
    plain(python)
    pip = [str(python), "-I", "-B", "-m", "pip", "--isolated",
           "--disable-pip-version-check"]
    requirements = work / "candidate-requirements.txt"
    requirements.write_text("\n".join(k + "==" + v for k, v in sorted(spec["versions"].items())) + "\n",
                            encoding="ascii")
    constraint = work / "constraints.txt"
    shutil.copyfile(requirements, constraint)
    bootstrap = [k + "==" + spec["versions"][k] for k in BOOTSTRAP]
    bootstrap_report = work / "bootstrap-pip-report.json"
    subprocess.run(pip + ["install", "--no-cache-dir", "--no-compile", "--no-deps",
                         "--index-url", "https://pypi.org/simple", "--report", str(bootstrap_report),
                         *bootstrap], env=env, check=True, timeout=300)
    # Public vendor identity is release-asset ID + exact bytes, not a mutable
    # "latest" URL. Its previously unpublished digest is explicitly OBSERVED
    # here; no owner delivery may use it until that digest is reviewed.
    vendor = spec["ffmpeg_development"]
    metadata_url = "https://api.github.com/repos/PyAV-Org/pyav-ffmpeg/releases/assets/" + str(vendor["asset_id"])
    metadata_file = work / "vendor-api.json"
    acquire(metadata_url, metadata_file, expected_sha=None, maximum=128 * 1024,
            allowed=VENDOR_HOSTS, headers={"Accept": "application/vnd.github+json",
                                         "User-Agent": "Resonance-MusicGen-qualification"})
    actual_vendor = bounded_json(metadata_file)
    if (actual_vendor.get("id") != vendor["asset_id"] or actual_vendor.get("name") != vendor["filename"] or
            actual_vendor.get("size") != vendor["bytes"] or actual_vendor.get("state") != "uploaded"):
        raise ValueError("The immutable upstream development asset metadata changed.")
    archive = work / vendor["filename"]
    vendor_observed = acquire(metadata_url, archive, expected_sha=vendor["reviewed_sha256"],
                              exact_bytes=vendor["bytes"], allowed=VENDOR_HOSTS,
                              headers={"Accept": "application/octet-stream",
                                       "User-Agent": "Resonance-MusicGen-qualification"})
    extract_vendor(archive, runtime / "ffmpeg")
    vendor_root = runtime / "ffmpeg"
    # PyAV is built separately below with its original --ffmpeg-dir argument.
    # Do not depend on ambient INCLUDE/LIB surviving MSVC auto-discovery.
    env["PATH"] = str(vendor_root / "bin") + os.pathsep + env["PATH"]
    resolution = work / "pip-resolution.json"
    subprocess.run(pip + ["install", "--dry-run", "--ignore-installed", "--no-deps",
                         "--no-build-isolation", "--no-cache-dir", "--report", str(resolution),
                         "--index-url", "https://pypi.org/simple",
                         "--extra-index-url", "https://download.pytorch.org/whl/cpu",
                         "-r", str(requirements)], env=env, check=True, timeout=900)
    inputs = report_inputs(bounded_json(resolution), spec["versions"])
    downloads = work / "inputs"
    downloads.mkdir()
    for record in inputs:
        observed = acquire(record["url"], downloads / record["filename"],
                           expected_sha=record["sha256"])
        record["bytes"] = observed["bytes"]
    input_lock = work / "input-lock.txt"
    write_hash_lock(input_lock, downloads, [record for record in inputs if normalized(record["name"]) != "av"])
    wheels = work / "wheels"
    wheels.mkdir()
    subprocess.run(pip + ["wheel", "--no-index", "--no-deps", "--no-build-isolation",
                         "--no-cache-dir", "--require-hashes", "--wheel-dir", str(wheels),
                         "-r", str(input_lock)], env=env, check=True, timeout=1200)
    av_record = next(record for record in inputs if normalized(record["name"]) == "av")
    av_archive = downloads / av_record["filename"]
    if digest(av_archive) != PYAV_SOURCE_SHA256:
        raise ValueError("The reviewed PyAV source changed before compilation.")
    av_source = work / "pyav-source"
    extract_vendor(av_archive, av_source, require_layout=False)
    av_root = av_source / "av-11.0.0"
    plain(av_root, directory=True)
    plain(av_root / "setup.py")
    # Exact v11 setup.py parses --ffmpeg-dir itself and places include/lib
    # directories in each Extension. Pinned setuptools68 then auto-discovers
    # Visual Studio with vswhere/vcvarsall without losing these explicit args.
    # No upstream source patch or dependency-version substitution is made.
    subprocess.run([str(python), "-I", "-B", "setup.py", "bdist_wheel",
                    "--dist-dir", str(wheels), "--ffmpeg-dir=" + str(vendor_root)],
                   cwd=av_root, env=env, check=True, timeout=600)
    upstream = work / "audiocraft"
    online_git = dict(env, GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="https")
    subprocess.run(["git", "init", str(upstream)], env=online_git, check=True, timeout=15)
    subprocess.run(["git", "-C", str(upstream), "-c", "credential.helper=", "fetch", "--depth=1",
                    "https://github.com/facebookresearch/audiocraft.git", AUDIOCRAFT_REVISION],
                   env=online_git, check=True, timeout=120)
    offline_git = dict(env, GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1")
    subprocess.run(["git", "-C", str(upstream), "checkout", "--detach", "FETCH_HEAD"],
                   env=offline_git, check=True, timeout=30)
    head = subprocess.check_output(["git", "-C", str(upstream), "rev-parse", "HEAD"],
                                   env=offline_git, text=True, timeout=5).strip()
    if head != AUDIOCRAFT_REVISION:
        raise ValueError("The exact reviewed AudioCraft revision was not acquired.")
    subprocess.run(pip + ["wheel", "--no-index", "--no-deps", "--no-build-isolation",
                         "--no-cache-dir", "--wheel-dir", str(wheels), str(upstream)],
                   env=env, check=True, timeout=300)
    expected = {normalized(k): v for k, v in spec["versions"].items()}
    expected["audiocraft"] = spec["audiocraft"]["version"]
    records = wheel_records(wheels, expected)
    wheel_lock = work / "wheel-lock.txt"
    write_hash_lock(wheel_lock, wheels, records)
    subprocess.run(pip + ["install", "--no-index", "--no-deps", "--no-compile", "--no-cache-dir",
                         "--require-hashes", "--force-reinstall", "-r", str(wheel_lock)],
                   env=env, check=True, timeout=600)
    subprocess.run(pip + ["check"], env=env, check=True, timeout=120)
    version_code = ("import importlib.metadata,json;"
                    "print(json.dumps([{'name':d.metadata['Name'],'version':d.version}"
                    " for d in importlib.metadata.distributions()]))")
    version_bytes = subprocess.check_output([str(python), "-I", "-B", "-c", version_code],
                                            env=env, timeout=60)
    if len(version_bytes) > MAX_METADATA:
        raise ValueError("Installed dependency metadata exceeded its limit.")
    installed = admitted_installed_versions(json.loads(version_bytes), expected)
    site = runtime / "Lib" / "site-packages"
    (site / "_res05_ffmpeg_dll.py").write_text(NATIVE_STARTUP, encoding="utf-8")
    (site / "_res05_ffmpeg_dll.pth").write_text("import _res05_ffmpeg_dll\n", encoding="ascii")
    shutil.copyfile(upstream / "LICENSE", args.root / "AudioCraft-LICENSE.txt")
    shutil.copyfile(spec_path, args.root / "windows-build-candidate.json")
    qualification.remove_redundant_bytecode(runtime)
    for path in runtime.rglob("*"):
        plain(path, directory=path.is_dir())
    native = {p.relative_to(runtime).as_posix(): digest(p)
              for p in sorted(runtime.rglob("*")) if p.is_file() and p.suffix.lower() in (".dll", ".pyd", ".exe")}
    receipt = {
        "schema": "res05-windows-musicgen-observed-build/1",
        "status": "BUILD_COMPLETE_INFERENCE_NOT_RUN", "owner_delivery_approved": False,
        "python": sys.version, "python_executable_sha256": digest(python),
        "audiocraft_revision": AUDIOCRAFT_REVISION,
        "audiocraft_license_sha256": digest(upstream / "LICENSE"),
        "specification_sha256": digest(spec_path), "inputs": inputs, "wheels": records,
        "installed_versions": installed,
        "native_files": native,
        "ffmpeg_development": {**vendor, "observed": vendor_observed,
                               "hash_review": "REQUIRED_BEFORE_OWNER_DELIVERY"},
        "native_transfer": "NONE; ephemeral local dependency qualification only",
    }
    receipt_path = args.root / "windows-runtime-build.json"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    qualification.emit({"stage": "windows_dependency_build", "status": receipt["status"],
                        "dependency_wheels": len(records), "native_files": len(native),
                        "receipt_sha256": digest(receipt_path),
                        "owner_delivery_approved": False,
                        **qualification.measure_inventory(args.root, manifest_module)})
