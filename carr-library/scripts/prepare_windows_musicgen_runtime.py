#!/usr/bin/env python3
"""Build-only native Windows candidate for the existing MusicGen component.

The first vendor command only observes a public upstream asset. Its recorded
SHA-256 is an observed digest, not an independently published upstream digest.
No wheel, runtime, model or generated audio is released by this tool.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import urllib.request

GIB = 1024 ** 3
VENDOR_REPO = "PyAV-Org/pyav-ffmpeg"
VENDOR_TAG = "6.0.0-1"
VENDOR_TAG_OBJECT = "f0fb167569f2429566fc3089e78f0e3bba513e7e"
VENDOR_SOURCE = "24c41af9a91e8abd3d3551a221bb049e221a779b"
VENDOR_ASSET_ID = 133541911
VENDOR_NAME = "ffmpeg-win_amd64.tar.gz"
VENDOR_BYTES = 39510453
VENDOR_URL = "https://github.com/PyAV-Org/pyav-ffmpeg/releases/download/6.0.0-1/ffmpeg-win_amd64.tar.gz"
PYAV_SOURCE = "de5a3b365fe6e0f5dd7398f1c34a4bfb736d5f4b"
PYAV_SDIST_SHA256 = "48223f000a252070f8e700ff634bb7fb3aa1b7bc7e450373029fbdd6f369ac31"
PESQ_SDIST_SHA256 = "b724b28f73fb638522982bd68e8c3c0957e2f45210639a460233b17aa7fc890b"
PYTHON_LOCK_BLOB = "3945fc762a831fcf59c66a5f8afe88f7fef6c97a"
PYTHON_SHA256 = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
PYTHON_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261110/"
              "cpython-3.11.18%2B20261110-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")


def emit(value):
    print(json.dumps(value, sort_keys=True, allow_nan=False), flush=True)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Ambiguous JSON key.")
        result[key] = value
    return result


def read_json(path):
    raw = Path(path).read_bytes()
    if len(raw) > 1024 * 1024:
        raise ValueError("Receipt exceeds its byte budget.")
    return json.loads(raw, object_pairs_hook=unique)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def regular(path):
    path = Path(path).absolute()
    for ancestor in (path, *path.parents):
        try:
            value = ancestor.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(value.st_mode) or getattr(value, "st_file_attributes", 0) & 0x400:
            raise ValueError("Build inputs and destinations must not use links or reparse points.")
    if not path.is_file():
        raise ValueError("Expected a regular build input.")
    return path


def api_json(url):
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Resonance-MusicGen-qualified-build",
    })
    with urllib.request.urlopen(request, timeout=45) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Upstream metadata exceeds its byte budget.")
    return json.loads(raw, object_pairs_hook=unique)


def download(url, target, *, maximum, expected_size=None, expected_sha=None):
    """Credential-free public acquisition with exact or maximum byte bounds."""
    if target.exists() or target.is_symlink():
        raise ValueError("Acquisition refuses an existing destination.")
    partial = target.with_name(target.name + ".partial")
    if partial.exists() or partial.is_symlink():
        raise ValueError("An existing partial acquisition must be preserved.")
    observed = hashlib.sha256()
    count = 0
    try:
        with urllib.request.urlopen(url, timeout=60) as response, partial.open("xb") as output:
            if not response.geturl().startswith("https://"):
                raise ValueError("A public asset redirected away from HTTPS.")
            while block := response.read(1024 * 1024):
                count += len(block)
                if count > maximum:
                    raise ValueError("Public asset exceeds its acquisition byte budget.")
                observed.update(block)
                output.write(block)
        value = observed.hexdigest()
        if expected_size is not None and count != expected_size:
            raise ValueError("Public asset byte count differs from the pinned identity.")
        if expected_sha is not None and value != expected_sha:
            raise ValueError("Public asset checksum differs from the pinned identity.")
        os.replace(partial, target)
        return {"bytes": count, "sha256": value}
    finally:
        partial.unlink(missing_ok=True)


def vendor_metadata():
    base = "https://api.github.com/repos/" + VENDOR_REPO
    release = api_json(base + "/releases/tags/" + VENDOR_TAG)
    tag = api_json(base + "/git/ref/tags/" + VENDOR_TAG)
    if tag.get("object") != {"sha": VENDOR_TAG_OBJECT, "type": "tag",
                             "url": base + "/git/tags/" + VENDOR_TAG_OBJECT}:
        raise ValueError("The upstream vendor tag object changed.")
    target = api_json(base + "/git/tags/" + VENDOR_TAG_OBJECT)
    if target.get("object", {}).get("sha") != VENDOR_SOURCE or target.get("object", {}).get("type") != "commit":
        raise ValueError("The upstream vendor source commit changed.")
    if release.get("tag_name") != VENDOR_TAG or release.get("draft") is not False:
        raise ValueError("Unexpected upstream vendor release.")
    assets = [row for row in release.get("assets", []) if row.get("id") == VENDOR_ASSET_ID]
    if len(assets) != 1:
        raise ValueError("The exact upstream vendor asset ID is absent.")
    asset = assets[0]
    if (asset.get("name"), asset.get("size"), asset.get("browser_download_url")) != (
            VENDOR_NAME, VENDOR_BYTES, VENDOR_URL):
        raise ValueError("Upstream vendor asset metadata differs from the reviewed identity.")
    return {"asset_id": VENDOR_ASSET_ID, "bytes": VENDOR_BYTES, "name": VENDOR_NAME,
            "url": VENDOR_URL, "updated_at": asset.get("updated_at"),
            "upstream_digest": asset.get("digest"), "repository": VENDOR_REPO,
            "tag": VENDOR_TAG, "tag_object": VENDOR_TAG_OBJECT, "source_commit": VENDOR_SOURCE}


def observe_vendor(args):
    args.work.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(args.work).free < 256 * 1024 * 1024:
        raise OSError("Insufficient free space for a bounded vendor observation.")
    before = vendor_metadata()
    archive = args.work / VENDOR_NAME
    observed = download(VENDOR_URL, archive, maximum=VENDOR_BYTES, expected_size=VENDOR_BYTES)
    after = vendor_metadata()
    if before != after:
        raise ValueError("Upstream asset metadata changed during observation.")
    if before["upstream_digest"] is not None and before["upstream_digest"] != "sha256:" + observed["sha256"]:
        raise ValueError("Observed bytes disagree with a published upstream digest.")
    result = {"schema": "res05-pyav11-windows-vendor-observation/1",
              "status": "OBSERVED", "metadata": before, "observed": observed,
              "sha256_authority": ("upstream-and-observed" if before["upstream_digest"] else "observed-only"),
              "execution": "NOT_RUN", "extraction": "NOT_RUN", "shipping": "NOT_APPROVED"}
    write_json(args.evidence / "vendor-observation.json", result)
    emit(result)


def admitted_vendor(work, evidence):
    receipt = read_json(evidence / "vendor-observation.json")
    metadata, observed = receipt.get("metadata", {}), receipt.get("observed", {})
    expected = (VENDOR_REPO, VENDOR_TAG, VENDOR_TAG_OBJECT, VENDOR_SOURCE,
                VENDOR_ASSET_ID, VENDOR_NAME, VENDOR_BYTES, VENDOR_URL)
    actual = tuple(metadata.get(key) for key in ("repository", "tag", "tag_object", "source_commit",
                                               "asset_id", "name", "bytes", "url"))
    if (receipt.get("schema") != "res05-pyav11-windows-vendor-observation/1"
            or receipt.get("status") != "OBSERVED" or actual != expected
            or observed.get("bytes") != VENDOR_BYTES):
        raise ValueError("The initial observation does not bind the reviewed vendor asset.")
    archive = regular(work / VENDOR_NAME)
    if archive.stat().st_size != VENDOR_BYTES or digest(archive) != observed.get("sha256"):
        raise ValueError("The vendor archive changed after the download-only observation.")
    return archive, receipt


def extract_regular_tar(archive, destination, *, maximum_bytes, required_prefix=None):
    if destination.exists() or destination.is_symlink():
        raise ValueError("Archive extraction requires a new owned directory.")
    with tarfile.open(regular(archive), "r:gz") as stream:
        entries = stream.getmembers()
        if len(entries) > 50000 or sum(item.size for item in entries) > maximum_bytes:
            raise ValueError("Archive inventory exceeds its qualification budget.")
        seen = set()
        for item in entries:
            name = item.name.rstrip("/")
            parts = PurePosixPath(name).parts
            if (not parts or PurePosixPath(name).is_absolute() or ".." in parts
                    or "\\" in name or ":" in name or "\0" in name
                    or (required_prefix is not None and parts[0] != required_prefix)
                    or not (item.isfile() or item.isdir())):
                raise ValueError("Unexpected archive path or non-regular member.")
            normalized = name.casefold()
            if normalized in seen:
                raise ValueError("Duplicate case-insensitive archive member.")
            seen.add(normalized)
        destination.mkdir(parents=True)
        stream.extractall(destination, filter="data")


def run(command, *, log, timeout, env=None, cwd=None):
    """Preserve complete bounded build logs and the actual child exit code."""
    started = time.monotonic()
    log.parent.mkdir(parents=True, exist_ok=True)
    emit({"stage": log.stem, "status": "STARTED"})
    with log.open("xb") as output:
        process = subprocess.Popen([str(item) for item in command], stdout=output,
                                   stderr=subprocess.STDOUT, env=env, cwd=cwd)
        try:
            while process.poll() is None:
                if time.monotonic() - started > timeout:
                    raise TimeoutError("Build command exceeded its explicit timeout.")
                if output.tell() > 16 * 1024 * 1024:
                    raise ValueError("Build log exceeded its byte budget.")
                time.sleep(.2)
        finally:
            if process.poll() is None:
                if os.name == "nt":
                    taskkill = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
                    subprocess.run([str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)
    code = process.returncode
    emit({"stage": log.stem, "exit_code": code, "log_sha256": digest(log),
          "log_bytes": log.stat().st_size, "elapsed_seconds": round(time.monotonic() - started, 3)})
    if code:
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 32768))
            emit({"stage": log.stem, "failed_log_tail": stream.read(32768).decode("utf-8", "replace")})
        raise subprocess.CalledProcessError(code, command)


def git_checkout(repo, revision, destination, evidence, label):
    git = shutil.which("git")
    if not git:
        raise ValueError("A native Git build prerequisite is missing.")
    run([git, "init", destination], log=evidence / (label + "-init.log"), timeout=20)
    run([git, "-C", destination, "-c", "credential.helper=", "fetch", "--depth=1", repo, revision],
        log=evidence / (label + "-fetch.log"), timeout=180)
    run([git, "-C", destination, "checkout", "--detach", "FETCH_HEAD"],
        log=evidence / (label + "-checkout.log"), timeout=30)
    actual = subprocess.check_output([git, "-C", str(destination), "rev-parse", "HEAD"], text=True).strip()
    if actual != revision:
        raise ValueError("The acquired upstream checkout has the wrong immutable identity.")


def qualifier(source_root):
    path = source_root / "scripts" / "musicgen_qualification.py"
    spec = importlib.util.spec_from_file_location("musicgen_qualification", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_runtime(args):
    if sys.platform != "win32" or sys.version_info[:2] != (3, 11):
        raise ValueError("This build requires native Windows x64 CPython 3.11.")
    if __import__("struct").calcsize("P") != 8:
        raise ValueError("The reviewed component uses Windows x64.")
    if args.root.exists() or args.root.is_symlink():
        raise ValueError("Component assembly requires a new owned directory.")
    if shutil.disk_usage(args.work).free < 12 * GIB:
        raise OSError("Native MusicGen preparation needs at least 12 GiB free.")
    helper = qualifier(args.source_root)
    module, _ = helper.source_modules(args)
    vendor_archive, observation = admitted_vendor(args.work, args.evidence)
    lock_raw = regular(args.source_root / "packaging" / "windows-python.json").read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(lock_raw)).encode("ascii") + b"\0" + lock_raw).hexdigest()
    if blob != PYTHON_LOCK_BLOB:
        raise ValueError("The reviewed standalone Python lock changed.")
    python_lock = json.loads(lock_raw, object_pairs_hook=unique)
    if (python_lock["download"]["url"], python_lock["download"]["sha256"]) != (PYTHON_URL, PYTHON_SHA256):
        raise ValueError("Standalone Python identity differs from the reviewed component recipe.")
    python_archive = args.work / "python-3.11.18.tar.gz"
    python_observation = download(PYTHON_URL, python_archive, maximum=128 * 1024 * 1024,
                                  expected_sha=PYTHON_SHA256)
    python_extraction = args.work / "python-extracted"
    extract_regular_tar(python_archive, python_extraction, maximum_bytes=512 * 1024 * 1024,
                        required_prefix="python")
    args.root.mkdir(parents=True)
    shutil.move(str(python_extraction / "python"), args.root / "runtime")
    python_extraction.rmdir()
    python = regular(args.root / "runtime" / "python.exe")
    vendor = args.work / "pyav-ffmpeg-6.0"
    extract_regular_tar(vendor_archive, vendor, maximum_bytes=GIB)
    for name in ("include", "lib", "bin"):
        if not (vendor / name).is_dir():
            raise ValueError("The upstream Windows vendor archive layout changed.")
    constraints = args.root / "qualification-constraints.txt"
    constraints.write_text(helper.CONSTRAINTS, encoding="ascii")
    env = dict(os.environ)
    env.update(PYTHONDONTWRITEBYTECODE="1", SOURCE_DATE_EPOCH="315532800",
               PIP_NO_INPUT="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
    run([python, "-I", "-B", "-X", "utf8", "-m", "ensurepip", "--upgrade"],
        log=args.evidence / "component-ensurepip.log", timeout=120, env=env)
    pip = [python, "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated",
           "--disable-pip-version-check", "install", "--no-cache-dir", "--no-compile"]
    run(pip + ["--index-url", "https://pypi.org/simple", "--report", args.evidence / "pip-bootstrap.json",
               "pip==24.3.1", "setuptools==68.2.2", "wheel==0.43.0", "Cython==3.0.12",
               "numpy==1.26.4", "delvewheel==1.11.2"],
        log=args.evidence / "pip-bootstrap.log", timeout=240, env=env)
    run(pip + ["--index-url", "https://download.pytorch.org/whl/cpu",
               "--report", args.evidence / "pip-torch.json",
               "torch==2.1.0+cpu", "torchaudio==2.1.0+cpu", "torchvision==0.16.0+cpu"],
        log=args.evidence / "pip-torch.log", timeout=480, env=env)
    av_source = args.work / "pyav-source"
    git_checkout("https://github.com/PyAV-Org/PyAV.git", PYAV_SOURCE, av_source, args.evidence, "pyav")
    wheels, repaired = args.work / "built-wheels", args.work / "repaired-wheels"
    wheels.mkdir()
    repaired.mkdir()
    run([python, "-I", "-B", "-X", "utf8", "setup.py", "bdist_wheel",
         "--ffmpeg-dir=" + str(vendor), "--dist-dir=" + str(wheels)],
        log=args.evidence / "pyav-build.log", timeout=600, env=env, cwd=av_source)
    av_wheels = list(wheels.glob("av-11.0.0-cp311-cp311-win_amd64.whl"))
    if len(av_wheels) != 1:
        raise ValueError("Expected exactly one native upstream PyAV 11 CP311 wheel.")
    run([python, "-I", "-B", "-X", "utf8", "-m", "delvewheel", "repair",
         "--add-path", vendor / "bin", "--wheel-dir", repaired, av_wheels[0]],
        log=args.evidence / "pyav-repair.log", timeout=120, env=env)
    repaired_av = list(repaired.glob("av-11.0.0-cp311-cp311-win_amd64.whl"))
    if len(repaired_av) != 1:
        raise ValueError("The native PyAV repair did not yield exactly one expected wheel.")
    pesq_lock = args.work / "pesq-source.lock"
    pesq_lock.write_text("pesq==0.0.4 --hash=sha256:" + PESQ_SDIST_SHA256 + "\n", encoding="ascii")
    run([python, "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated", "--disable-pip-version-check",
         "wheel", "--index-url", "https://pypi.org/simple", "--no-cache-dir", "--no-deps",
         "--no-build-isolation", "--no-binary=pesq", "--require-hashes", "-r", pesq_lock, "-w", wheels],
        log=args.evidence / "pesq-build.log", timeout=180, env=env)
    pesq_wheels = list(wheels.glob("pesq-0.0.4-cp311-cp311-win_amd64.whl"))
    if len(pesq_wheels) != 1:
        raise ValueError("Expected exactly one native PESQ CP311 wheel.")
    run(pip + ["--no-index", "--no-deps", repaired_av[0], pesq_wheels[0]],
        log=args.evidence / "native-wheels-install.log", timeout=120, env=env)
    audiocraft = args.work / "audiocraft-source"
    git_checkout("https://github.com/facebookresearch/audiocraft.git", helper.AUDIOCRAFT_REVISION,
                 audiocraft, args.evidence, "audiocraft")
    run(pip + ["--index-url", "https://pypi.org/simple", "--no-build-isolation",
               "--report", args.evidence / "pip-audiocraft-dependencies.json",
               "-c", constraints, "-r", audiocraft / "requirements.txt"],
        log=args.evidence / "audiocraft-dependencies.log", timeout=600, env=env)
    run(pip + ["--no-deps", "--no-build-isolation", "--report", args.evidence / "pip-audiocraft.json", audiocraft],
        log=args.evidence / "audiocraft-install.log", timeout=120, env=env)
    run([python, "-I", "-B", "-X", "utf8", "-m", "pip", "check"],
        log=args.evidence / "component-pip-check.log", timeout=60, env=env)
    for path in (args.root / "runtime").rglob("*"):
        module.local_path(path)
    cleaned = helper.remove_redundant_bytecode(args.root / "runtime")
    inventory = helper.measure_inventory(args.root, module)
    wheel_records = [{"name": path.name, "bytes": path.stat().st_size, "sha256": digest(path),
                      "stage": "repaired" if path.parent == repaired else "built"}
                     for path in sorted((*wheels.glob("*.whl"), *repaired.glob("*.whl")))]
    proof = {"schema": "res05-native-windows-musicgen-component-build/1", "status": "BUILT_NOT_QUALIFIED",
             "python": {"lock_git_blob": blob, **python_observation},
             "pyav_source": PYAV_SOURCE, "pyav_sdist_reference_sha256": PYAV_SDIST_SHA256,
             "pyav_build_method": "unchanged upstream source, MSVC, upstream FFmpeg6 vendor, delvewheel",
             "pesq_sdist_sha256": PESQ_SDIST_SHA256, "audiocraft_source": helper.AUDIOCRAFT_REVISION,
             "vendor": observation, "wheels": wheel_records, "inventory": inventory,
             "bytecode_cleanup": cleaned, "application_core_modified": False,
             "inference": "NOT_RUN", "shipping": "NOT_APPROVED"}
    write_json(args.root / "windows-runtime-provenance.json", proof)
    write_json(args.evidence / "component-build.json", proof)
    emit(proof)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("observe-vendor", "build-runtime"))
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    for name in ("source_root", "work", "root", "evidence"):
        setattr(args, name, getattr(args, name).absolute())
    args.evidence.mkdir(parents=True, exist_ok=True)
    {"observe-vendor": observe_vendor, "build-runtime": build_runtime}[args.command](args)


if __name__ == "__main__":
    main()
