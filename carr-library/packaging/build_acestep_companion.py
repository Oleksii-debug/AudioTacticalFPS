"""Prepare the reviewed CPU ACE-Step companion; never execute or redistribute it.

The two explicit phases let Windows admit the exact native imports before any
large model download. Every checkpoint is streamed directly into this newly
owned stage; completing it rechecks the captured runtime before publication.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import time
import urllib.parse
import urllib.request
from zipfile import ZIP_STORED, ZipFile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
INPUT_SHA256 = "c65d79a7591d2e216557c51c5604acad057af303f41f005e29f2d6d137caac15"
PRODUCT_SHA = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
MANIFEST = "runtime-manifest.json"
GIB = 1024**3
DISK_RESERVE = GIB
MIN_AVAILABLE_RAM = 12 * GIB
DOWNLOAD_SECONDS = 1800


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


COMMON = module("acestep_existing_companion_builder", HERE / "build_supplied_asr_companion.py")
NATIVE = module("acestep_existing_native_preparer", HERE / "prepare_native_runtime.py")
FFMPEG = module("acestep_existing_audio_preparer", HERE / "prepare_ffmpeg_runtime.py")

from carr_library.audio.jobs import publish_noreplace
from carr_library.audio.model_manifest import (
    LocalModelManifest, _complete_inventory, _digest_snapshot, _relative, local_path,
)


def inputs():
    raw = COMMON._snapshot(HERE / "acestep-cpu-inputs.json", 128 * 1024)
    if hashlib.sha256(raw).hexdigest() != INPUT_SHA256:
        raise ValueError("The reviewed ACE CPU input record changed.")
    value = json.loads(raw)
    if value["product_sha"] != PRODUCT_SHA or len(value["wheels"]) != 44 or len(value["model"]["files"]) != 18:
        raise ValueError("The fixed CPU runtime or checkpoint closure changed.")
    lock = COMMON._snapshot(HERE / "windows-acestep-cpu-cp311.lock", 64 * 1024)
    expected = "".join(row["name"] + "==" + row["version"] + " --hash=sha256:" + row["sha256"] + "\n"
                       for row in value["wheels"]).encode("ascii")
    if lock != expected:
        raise ValueError("The exact forty-four-wheel lock differs from the reviewed input record.")
    return value, raw, lock


def capacity(directory):
    if os.name != "nt" or ctypes.sizeof(ctypes.c_void_p) != 8:
        raise RuntimeError("Actual resource admission requires native Windows x64.")
    class Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                    *[(name, ctypes.c_ulonglong) for name in
                      ("total", "available", "page_total", "page_available",
                       "virtual_total", "virtual_available", "extended")]]
    memory = Memory()
    memory.length = ctypes.sizeof(memory)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(Memory)]
    kernel.GlobalMemoryStatusEx.restype = ctypes.c_int
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(memory)):
        raise ctypes.WinError(ctypes.get_last_error())
    disk = shutil.disk_usage(directory)
    return {"physical_ram_bytes": memory.total, "available_ram_bytes": memory.available,
            "commit_limit_bytes": memory.page_total, "available_commit_bytes": memory.page_available,
            "disk_total_bytes": disk.total, "disk_free_bytes": disk.free}


def admit_capacity(observed, required_disk):
    if observed["available_ram_bytes"] < MIN_AVAILABLE_RAM:
        raise MemoryError("The measured host has less than the reviewed 12 GiB available RAM minimum.")
    if observed["disk_free_bytes"] < required_disk:
        raise OSError("The measured host lacks room for the complete pinned input closure and disk reserve.")


def _https(url):
    parsed = urllib.parse.urlsplit(url)
    allowed = {"github.com", "codeload.github.com", "release-assets.githubusercontent.com",
               "objects.githubusercontent.com", "files.pythonhosted.org", "download.pytorch.org",
               "download-r2.pytorch.org", "conda.anaconda.org", "huggingface.co", "www.apache.org"}
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.fragment
            or not (host in allowed or host.endswith(".hf.co")
                    or host.endswith(".huggingface.co") or host.endswith(".xethub.hf.co"))):
        raise ValueError("Only an admitted public HTTPS input or its official asset redirect is supported.")
    return url


def download(record, destination):
    """Stream one fixed public input; no model-sized bytes object or cache copy."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    local_path(destination.parent)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    expected = record["sha256"]
    limit = record.get("bytes", record.get("maximum_bytes", 0))
    if (type(limit) is not int or not 0 < limit <= 8 * GIB
            or re.fullmatch("[0-9a-f]{64}", expected) is None):
        raise ValueError("A bounded original size and SHA256 are required.")
    request = urllib.request.Request(_https(record["url"]),
                                     headers={"User-Agent": "Resonance-ACE-public-qualification"})
    descriptor, name = tempfile.mkstemp(prefix=".ace-download-", dir=destination.parent)
    temporary = Path(name)
    owned = temporary.stat()
    count, digest, deadline = 0, hashlib.sha256(), time.monotonic() + DOWNLOAD_SECONDS
    try:
        with os.fdopen(descriptor, "wb") as outgoing, urllib.request.urlopen(request, timeout=60) as incoming:
            _https(incoming.geturl())
            while block := incoming.read(1024 * 1024):
                count += len(block)
                if count > limit or time.monotonic() > deadline:
                    raise ValueError("A pinned public input exceeded its byte or time allowance.")
                if shutil.disk_usage(destination.parent).free < len(block) + DISK_RESERVE:
                    raise OSError("The pinned download would consume its retained disk reserve.")
                digest.update(block)
                outgoing.write(block)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        if (digest.hexdigest() != expected
                or ("bytes" in record and count != record["bytes"])):
            raise ValueError("The public input differs from its reviewed original bytes.")
        publish_noreplace(temporary, destination)
    finally:
        if temporary.exists():
            current = temporary.lstat()
            if (current.st_dev, current.st_ino) == (owned.st_dev, owned.st_ino):
                temporary.unlink()
    return {"bytes": count, "sha256": expected}


def _inventory(root):
    names = _complete_inventory(root, root / MANIFEST, cancelled=lambda: False)
    return {name: _digest_snapshot(root / name, require_unlinked=True)[0] for name in sorted(names)}


def _check_inventory(root, files):
    if _inventory(root) != files:
        raise ValueError("The captured complete runtime changed between preparation phases.")


def _stage_openmp(package, stage, pin):
    """Copy only the independently pinned OpenMP DLL and its original notices.

    This is an ACE-only addition. The shared nine-file VC14 supplement and
    the native loaded-module origin guard remain unchanged.
    """
    raw = COMMON._snapshot(package, pin["bytes"])
    if len(raw) != pin["bytes"] or hashlib.sha256(raw).hexdigest() != pin["sha256"]:
        raise ValueError("The original OpenMP archive differs from its independently reviewed bytes.")
    stage = local_path(stage)
    filename = _relative(pin["filename"])
    if len(filename.parts) != 1 or not pin["filename"].endswith(".conda"):
        raise ValueError("The pinned OpenMP container filename is not ordinary.")
    stem = pin["filename"][:-6]
    expected_entries = {"metadata.json", "info-" + stem + ".tar.zst", "pkg-" + stem + ".tar.zst"}
    selected = pin["selected_original_files"]
    duplicate = pin["duplicate_original_dll"]
    wanted = dict(selected)
    if duplicate["path"] in wanted:
        raise ValueError("The independent original OpenMP duplicate is ambiguous.")
    wanted[duplicate["path"]] = duplicate
    contents, seen, file_bytes = {}, set(), 0
    with ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) != 3 or {item.filename for item in entries} != expected_entries:
            raise ValueError("The original OpenMP container has a different format-v2 inventory.")
        for item in entries:
            if (item.filename != item.orig_filename or item.is_dir()
                    or item.compress_type != ZIP_STORED or item.flag_bits & 1
                    or not 0 <= item.file_size <= pin["bytes"]
                    or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)):
                raise ValueError("The OpenMP container contains a nonordinary entry.")
        metadata = archive.read("metadata.json")
        if len(metadata) > 16384 or json.loads(metadata).get("conda_pkg_format_version") != 2:
            raise ValueError("The original OpenMP container version changed.")
        for component in ("info", "pkg"):
            compressed = archive.read(component + "-" + stem + ".tar.zst")
            with NATIVE.zstandard.ZstdDecompressor().stream_reader(BytesIO(compressed)) as stream:
                expanded = stream.read(4 * 1024**2 + 1)
            if len(expanded) > 4 * 1024**2:
                raise ValueError("The OpenMP tar expansion exceeds its bound.")
            with NATIVE.tarfile.open(fileobj=BytesIO(expanded), mode="r:") as tar:
                for count, member in enumerate(tar, 1):
                    original_name = member.name.rstrip("/") if member.isdir() else member.name
                    name = _relative(original_name).as_posix()
                    if (count > 512 or name != original_name or member.linkname
                            or not (member.isdir() or member.isfile())):
                        raise ValueError("The OpenMP tar contains an unadmitted path or member.")
                    if member.isdir():
                        continue
                    if (name.casefold() in seen or not 0 <= member.size <= 2 * 1024**2
                            or (component == "info") != name.startswith("info/")):
                        raise ValueError("The original OpenMP file inventory contains aliases or invalid sizes.")
                    seen.add(name.casefold())
                    file_bytes += member.size
                    if len(seen) > 256 or file_bytes > 4 * 1024**2:
                        raise ValueError("The original OpenMP inventory exceeds its bound.")
                    if name in wanted:
                        item = wanted[name]
                        with tar.extractfile(member) as stream:
                            data = stream.read(item["bytes"] + 1)
                        if (member.size != item["bytes"] or len(data) != item["bytes"]
                                or hashlib.sha256(data).hexdigest() != item["sha256"]):
                            raise ValueError("An original OpenMP file differs from its independent pin.")
                        contents[name] = data
    if (len(seen) != pin["original_file_count"] or file_bytes != pin["original_file_bytes"]
            or set(contents) != set(wanted)
            or any("/".join(name.split("/")[:n]) in seen
                   for name in seen for n in range(1, len(name.split("/"))))):
        raise ValueError("The original OpenMP archive is incomplete or contains a file/directory alias.")
    if contents["Library/bin/vcomp140.dll"] != contents[duplicate["path"]]:
        raise ValueError("The original OpenMP DLL copies differ.")
    index = json.loads(contents["info/index.json"])
    if any(index.get(key) != pin[key] for key in ("version", "build", "build_number", "subdir", "license")) or index.get("name") != pin["package"]:
        raise ValueError("The original OpenMP package identity changed.")
    targets = {name: stage / _relative(item["destination"]) for name, item in selected.items()}
    if len({str(path).casefold() for path in targets.values()}) != len(targets):
        raise ValueError("The selected OpenMP destination inventory contains aliases.")
    receipt = stage / "provenance/vcomp14/source.json"
    for target in (*targets.values(), receipt):
        if target.exists() or target.is_symlink():
            raise FileExistsError("The OpenMP addon cannot replace an existing runtime or notice.")
    for name, target in targets.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        local_path(target.parent)
        with target.open("xb") as stream:
            stream.write(contents[name])
    report = {"schema": "resonance-acestep-openmp-source/1", "status": "PREPARED",
              "archive_sha256": pin["sha256"], "archive_bytes": len(raw),
              "source_evidence": pin["source_evidence"], "package": pin["package"],
              "version": pin["version"], "build": pin["build"], "license": pin["license"],
              "selected_original_files": selected, "original_dll_copies_equal": True,
              "native_loading": "NOT_RUN", "distribution": "NOT_CLEARED"}
    receipt.parent.mkdir(parents=True, exist_ok=True)
    with receipt.open("xb") as stream:
        stream.write((json.dumps(report, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    _verify_openmp(stage, pin, report)
    return report


def _verify_openmp(stage, pin, report):
    for item in pin["selected_original_files"].values():
        if _digest_snapshot(stage / _relative(item["destination"]), require_unlinked=True)[0] != item["sha256"]:
            raise ValueError("A staged original OpenMP file changed.")
    expected = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if COMMON._snapshot(stage / "provenance/vcomp14/source.json", 64 * 1024) != expected:
        raise ValueError("The captured OpenMP provenance changed during preparation.")


def _stage_source(archive_path, site, provenance, pin):
    raw = COMMON._snapshot(archive_path, pin["bytes"])
    if len(raw) != pin["bytes"] or hashlib.sha256(raw).hexdigest() != pin["sha256"]:
        raise ValueError("The exact reviewed ACE source archive changed.")
    prefix = "ACE-Step-1.5-" + pin["revision"]
    with ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        if (len(entries) > 5000 or sum(item.file_size for item in entries) > 32 * 1024**2
                or len({item.filename.casefold() for item in entries}) != len(entries)
                or sum(not item.is_dir() for item in entries) != pin["files"]):
            raise ValueError("The reviewed source archive inventory changed.")
        count = 0
        for item in entries:
            relative = _relative(item.filename.rstrip("/"))
            mode = stat.S_IFMT(item.external_attr >> 16)
            if (relative.parts[0] != prefix or item.orig_filename != item.filename
                    or item.flag_bits & 1
                    or (item.create_system == 3 and mode not in (0, stat.S_IFREG, stat.S_IFDIR))):
                raise ValueError("The source archive contains an unadmitted path.")
            if item.is_dir() or len(relative.parts) == 1:
                continue
            name = "/".join(relative.parts[1:])
            if name.startswith("acestep/"):
                target = site / name
            elif name in ("LICENSE", "README.md", "uv.lock", "pyproject.toml"):
                target = provenance / ("upstream-" + name)
            else:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(archive.read(item))
            count += 1
    return count


def _model_destination(stage, record):
    relative = _relative(record["path"])
    if record["path"] == "README.md":
        return stage / "notices/ACE-model-README.md"
    if record["path"] in ("acestep-v15-turbo/configuration_acestep_v15.py",
                          "acestep-v15-turbo/modeling_acestep_v15_turbo.py"):
        return stage / "provenance/original-model-code" / relative
    return stage / "checkpoints" / relative


def prepare_runtime(work, *, accept_reviewed_inputs):
    if accept_reviewed_inputs is not True:
        raise ValueError("Explicitly accept the pinned public licenses and executable inputs.")
    work = local_path(work, must_exist=False)
    if work.exists() or work.is_relative_to(PROJECT.parent) or not work.parent.is_dir():
        raise ValueError("Choose a new external owned work directory with an existing parent.")
    pin, raw, lock = inputs()
    observed = capacity(work.parent)
    print(json.dumps({"stage": "before_acquisition", **observed}, sort_keys=True), flush=True)
    required = sum(row["bytes"] for row in pin["model"]["files"]) + 4 * GIB
    admit_capacity(observed, required)
    work.mkdir()
    stage, cache = work / "companion", work / "downloads"
    provenance = stage / "provenance"
    provenance.mkdir(parents=True)
    cache.mkdir()
    (provenance / "acestep-cpu-inputs.json").write_bytes(raw)
    (provenance / "windows-acestep-cpu-cp311.lock").write_bytes(lock)
    python = cache / "python.tar.gz"
    download(pin["python"], python)
    original_python = json.loads(COMMON._snapshot(COMMON.PYTHON_PIN, 65536))
    if original_python["download"]["sha256"] != pin["python"]["sha256"]:
        raise ValueError("The existing standalone Python pin changed.")
    runtime = COMMON._extract_python(python, work / "python-unpacked")
    wheels = cache / "wheels"
    wheels.mkdir()
    for row in pin["wheels"]:
        download(row, wheels / row["filename"])
    selected, inventory = COMMON._stage_wheels(
        wheels, provenance / "windows-acestep-cpu-cp311.lock", work / "verified-wheels",
        required_pins={row["name"]: row["version"] for row in pin["wheels"]}, shared_profile=None)
    COMMON._install_wheels(selected, runtime,
        required_packages=("torch", "torchaudio", "transformers", "diffusers", "safetensors"))
    native_package = cache / "native.conda"
    download(pin["native"], native_package)
    if COMMON.NATIVE.SOURCE_LOCK_SHA256 != pin["native"]["source_lock_sha256"]:
        raise ValueError("The existing original native supplement pin changed.")
    native = work / "native"
    NATIVE.prepare(native_package, native)
    native_receipt = COMMON.NATIVE.verify_native_runtime(native)
    COMMON._stage_native_runtime(native, runtime, provenance / "native-runtime", native_receipt)
    runtime.rename(stage / "runtime")
    openmp_package = cache / pin["openmp"]["filename"]
    download(pin["openmp"], openmp_package)
    openmp_receipt = _stage_openmp(openmp_package, stage, pin["openmp"])
    source = cache / "upstream.zip"
    download(pin["source"], source)
    source_count = _stage_source(source, stage / "runtime/Lib/site-packages", provenance, pin["source"])
    # Preserve the original model code separately. The source's existing sync
    # contract requires these exact reviewed upstream files before sealing.
    for name, record in pin["checkpoint_code"].items():
        COMMON._copy(stage / "runtime/Lib/site-packages" / record["source"],
                     stage / "checkpoints/acestep-v15-turbo" / name,
                     record["sha256"], maximum=record["bytes"])
    for source in sorted((HERE / "runtime-notices").iterdir()):
        COMMON._copy(source, stage / "notices/python" / source.name,
                     hashlib.sha256(COMMON._snapshot(source, 4 * 1024**2)).hexdigest(),
                     maximum=4 * 1024**2)
    for row in pin["notices"]:
        download(row, stage / row["path"])
    audio = json.loads(COMMON._snapshot(HERE / "audio-runtime/source-lock.json", 65536))
    record = audio["archive"]
    audio_archive = cache / "ffmpeg.zip"
    download({"url": record["url"], "bytes": record["size_bytes"], "sha256": record["sha256"]}, audio_archive)
    FFMPEG.prepare(audio_archive, work / "audio-runtime", verify_native=False)
    # Delete only the temporary wheel copies created by this preparation.
    shutil.rmtree(work / "verified-wheels")
    shutil.rmtree(wheels)
    _verify_openmp(stage, pin["openmp"], openmp_receipt)
    receipt = {"schema": "resonance-acestep-runtime-preparation/1", "status": "PREPARED_RUNTIME",
               "product_sha": PRODUCT_SHA, "input_sha256": INPUT_SHA256,
               "files": _inventory(stage), "wheels": inventory, "source_files": source_count,
               "resources": observed, "native_supplement": native_receipt,
               "openmp_supplement": openmp_receipt,
               "windows_imports": "NOT_RUN", "model_inference": "NOT_RUN", "distribution": "NOT_CLEARED"}
    COMMON._json(work / "prepared-runtime.json", receipt)
    return {"status": "PREPARED_RUNTIME", "product_sha": PRODUCT_SHA,
            "preparation_sha256": _digest_snapshot(work / "prepared-runtime.json", require_unlinked=True)[0],
            "files": len(receipt["files"]), "model_inference": "NOT_RUN"}


def complete(work, output, *, preparation_sha256, accept_reviewed_inputs):
    if accept_reviewed_inputs is not True:
        raise ValueError("Explicitly accept the pinned local model and code before acquisition.")
    work, output = local_path(work), local_path(output, must_exist=False)
    if output.exists() or output.is_relative_to(work) or output.is_relative_to(PROJECT.parent) or not output.parent.is_dir():
        raise ValueError("Choose a new external final companion folder, separate from preparation.")
    pin, raw, _lock = inputs()
    captured = COMMON._snapshot(work / "prepared-runtime.json", 16 * 1024**2)
    if hashlib.sha256(captured).hexdigest() != preparation_sha256:
        raise ValueError("The originally captured runtime receipt changed.")
    prepared = json.loads(captured)
    if (prepared["schema"] != "resonance-acestep-runtime-preparation/1"
            or prepared["product_sha"] != PRODUCT_SHA or prepared["input_sha256"] != INPUT_SHA256
            or prepared["status"] != "PREPARED_RUNTIME"):
        raise ValueError("The local stage belongs to a different preparation.")
    stage = local_path(work / "companion")
    _check_inventory(stage, prepared["files"])
    if COMMON._snapshot(stage / "provenance/acestep-cpu-inputs.json", 128 * 1024) != raw:
        raise ValueError("The retained original input record changed.")
    observed = capacity(work)
    print(json.dumps({"stage": "before_model_acquisition", **observed}, sort_keys=True), flush=True)
    admit_capacity(observed, sum(row["bytes"] for row in pin["model"]["files"]) + DISK_RESERVE)
    expected_files = dict(prepared["files"])
    for row in pin["model"]["files"]:
        destination = _model_destination(stage, row)
        name = destination.relative_to(stage).as_posix()
        if name in expected_files:
            raise ValueError("A model input cannot replace a previously admitted runtime file.")
        download(row, destination)
        expected_files[name] = row["sha256"]
    guide = (
        "ACE-Step: локальний CPU-комплект для Резонансу\n\n"
        "Зберігайте цю папку повністю. У налаштуваннях локальних рушіїв виберіть\n"
        "runtime-manifest.json, перевірте показані дані й збережіть реєстрацію.\n"
        "Виберіть збережений профіль і використайте показане посилання\n"
        "model_manifest=... у структурованому музичному сценарії. Для обробки\n"
        "звуку потрібен окремо перевірений локальний FFmpeg. Модель генерує щонайменше\n"
        "10 секунд за один запит; швидкість і обсяг пам'яті залежать від комп'ютера.\n"
        "Підготовка файлів не є доказом фактичного синтезу або слухової якості.\n"
        "Ліцензії, оригінальні джерела й модельні картки збережено в notices і provenance.\n"
    ).encode("utf-8")
    with (stage / "START_ACE_UK.txt").open("xb") as stream:
        stream.write(guide)
    expected_files["START_ACE_UK.txt"] = hashlib.sha256(guide).hexdigest()
    # Long downloads must not grant new authority to changed runtime bytes or
    # extra files. Carry the captured original hashes into the final seal.
    _check_inventory(stage, expected_files)
    manifest = {
        "schema_version": 1, "engine": "ace-step", "model_id": pin["model"]["repository"] + "/acestep-v15-turbo",
        "revision": pin["model"]["revision"], "license": "MIT",
        "license_accepted": True, "trusted_weights": True, "personal_noncommercial": False,
        "settings": {"source_revision": pin["source"]["revision"],
                     "output_rights_notice": "ACE-Step model MIT; Qwen3 embedding Apache-2.0. Original notices retained; generated output still requires review.",
                     "python": "runtime/python.exe", "package_dir": "runtime/Lib/site-packages",
                     "device": "cpu", "model_name": "acestep-v15-turbo", "chunk_seconds": 10,
                     "threads": 2, "inference_steps": 8, "timeout_seconds": 2400},
        "files": expected_files}
    COMMON._json(stage / MANIFEST, manifest)
    admitted = LocalModelManifest.load(stage / MANIFEST, engine="ace-step")
    verified = admitted.verify(require_complete=True, require_unlinked=True)
    from carr_library.audio.music import _music_profile
    _music_profile(admitted, "ace-step")
    COMMON.BUNDLE.publish_bundle(stage, output)
    return {"status": "PREPARED", "product_sha": PRODUCT_SHA, **verified,
            "resources_before_model": observed, "windows_inference": "NOT_RUN",
            "listening": "NOT_RUN", "distribution": "NOT_CLEARED"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("runtime", "complete"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--preparation-sha256")
    parser.add_argument("--accept-reviewed-inputs", action="store_true")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.phase == "runtime":
            result = prepare_runtime(args.work, accept_reviewed_inputs=args.accept_reviewed_inputs)
        else:
            if args.output is None or not args.preparation_sha256:
                parser.error("complete requires --output and --preparation-sha256")
            result = complete(args.work, args.output, preparation_sha256=args.preparation_sha256,
                              accept_reviewed_inputs=args.accept_reviewed_inputs)
    except Exception as error:
        result = {"status": "FAIL", "phase": args.phase, "product_sha": PRODUCT_SHA,
                  "type": type(error).__name__, "error": str(error)[:2048],
                  "model_inference": "NOT_RUN"}
        if args.work.parent.is_dir():
            try:
                result["resources"] = capacity(args.work.parent)
            except Exception:
                pass
        COMMON._json(args.report, result)
        print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)
        raise
    COMMON._json(args.report, result)
    print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
