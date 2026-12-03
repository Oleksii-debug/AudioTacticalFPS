"""Observe original b6000 Unicode argv and a contained ASCII-relative model path.

All executables, DLLs and notices retain their original bytes. The only model
inputs are two tiny GGUF metadata fixtures with zero tensors; successful file
opening must end at the deliberately absent qwen2.context_length. This is not
model inference, product admission or a qualified companion manifest.
"""
from __future__ import annotations

import argparse
import ctypes
from hashlib import sha1, sha256
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import urllib.request
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED

SOURCE = "b392396d5be6f8630dcdc48e9d64e647a2555349"
TREE = "b3ba405d82ee4923831ad6d5961c03159392b4b2"
UPSTREAM = "4762ad7316dcdec20016ab5985fb46a27902204d"
EXE_SHA = "9691cccc62823a54330bae6564d3ad6a8df20d8cfe0361f49f8a56921ae77699"
EXE_BYTES = 5690880
MAX_FILE, MAX_TOTAL = 64 * 1024**2, 128 * 1024**2
MAX_NATIVE_ARCHIVE = 64 * 1024**2
SOURCE_PINS = {
    "packaging/qwen-owner-inputs.json": "581cb5f9c7ef759eb5d397500c96a5b36b9f25d7",
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "scripts/qwen_companion.py": "89e26b288c200c99c31c6493bd9553f74c0132aa",
    "scripts/windows_companion_process.py": "b5ebe9e69ac0374a6708114f57648bf0804c38e0",
    "src/carr_library/native_runtime.py": "ae95261fc5d49c6df6deb3e5ca8575ee9de8beaa",
    "packaging/qwen-notices/llama.cpp-LICENSE.txt": "acb96ce78e0486e9dc7602cdcdd2f491c34f335a",
    "packaging/runtime-notices/LICENSE.cpython.txt": "2308494de96a4a483e9aa7e9e1eb8dddb03f099d",
    "src/carr_library/audio/capture_process.py": "5f51c4c5ae0d1f6a067ce2ba5c690df4cafcaa27",
    "src/carr_library/audio/jobs.py": "52f4a56062539ca01a5bafb91c595b47164bddce"
}
HOST_DLLS = {
    "vcruntime140.dll": "d5e4d9a3e835fa679450145d6a7d94e36573a509317111904d9b3712c30d9066",
    "vcruntime140_1.dll": "1f2d41c4aa5db0bc33ebf7b66d72943a817d7ce6cbe880502a9403823633093f",
}
CPP_DLLS = {
    "msvcp140.dll": (652136, "59d325227321d52b9a523ea401ce6787a5d59f78229a0ff3a6f124e5d3445685"),
    "msvcp140_1.dll": (35696, "1c6522f4d005539109aa040f063659704bfda94a224142f50942573cfbcf7ec9"),
    "msvcp140_codecvt_ids.dll": (31080, "695dbb4921cc1536429d238488cbee73581357a2fa05bb5c87b0f6ae48efcaca"),
}
MODEL_NAMES = (
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
    "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf",
)
META_MARKER = "additional 1 GGUFs metadata loaded."
EXPECTED_REFUSAL = "key not found in model: qwen2.context_length"


def require(value, message):
    if not value:
        raise RuntimeError(message)


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def digest(path):
    with Path(path).open("rb") as stream:
        value = sha256()
        for block in iter(lambda: stream.read(1024**2), b""):
            value.update(block)
    return value.hexdigest()


def write(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("ascii")
    require(len(raw) <= 1024**2, "Bounded observation required.")
    with Path(path).open("xb") as stream:
        stream.write(raw)
    print(json.dumps(value, ensure_ascii=True, sort_keys=True), flush=True)


def inventory(root):
    result = {}
    for current, directories, files in os.walk(root, followlinks=False):
        require(len(result) <= 128, "The native inventory must remain bounded.")
        for name in directories + files:
            path = Path(current) / name
            info = path.lstat()
            require(not stat.S_ISLNK(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0) & 0x400,
                    "Linked native input is not admitted.")
            if path.is_file():
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                        and 0 <= info.st_size <= MAX_FILE, "Ordinary bounded native file required.")
                result[path.relative_to(root).as_posix()] = dict(bytes=info.st_size, sha256=digest(path))
    require(sum(row["bytes"] for row in result.values()) <= MAX_TOTAL, "Native input is oversized.")
    return result


def admitted_source(product):
    require(subprocess.check_output(["git", "-C", str(product), "rev-parse", "HEAD"],
                text=True).strip() == SOURCE
            and subprocess.check_output(["git", "-C", str(product), "rev-parse", "HEAD^{tree}"],
                text=True).strip() == TREE, "Use the fixed complete first-party source tree.")
    require(not subprocess.check_output(["git", "-C", str(product), "status", "--porcelain",
                "--untracked-files=no"], text=True).strip(), "The fixed source changed.")
    sources = {}
    for name, expected in SOURCE_PINS.items():
        path = product / name
        raw = path.read_bytes()
        require(len(raw) <= 2 * 1024**2 and blob(raw) == expected,
                "A reviewed first-party input source changed: " + name)
        sources[name] = raw
    sys.path[:0] = [str(product / "src"), str(product)]
    path = product / "scripts/qwen_companion.py"
    controller = {"__file__": str(path), "__name__": "fixed_original_qwen_owner"}
    exec(compile(sources["scripts/qwen_companion.py"], str(path), "exec"), controller)
    lock = json.loads(sources["packaging/qwen-owner-inputs.json"])
    python = json.loads(sources["packaging/windows-python.json"])
    require(lock["runtime"]["revision"] == "b6000"
            and lock["runtime"]["files"]["llama-server.exe"] == {"bytes": EXE_BYTES, "sha256": EXE_SHA}
            and len(lock["runtime"]["files"]) == 36
            and set(lock["model"]["files"]) == set(MODEL_NAMES)
            and controller["MODEL_FIRST"] == MODEL_NAMES[0]
            and python["download"]["sha256"] == lock["python_archive_sha256"],
            "The original runtime, model filenames or Python provenance changed.")
    return lock, python, controller, sources


def download(url, destination, checksum, maximum, exact=None):
    require(url.startswith("https://") and not destination.exists(), "Use a new exact HTTPS input.")
    with urllib.request.urlopen(url, timeout=30) as incoming, destination.open("xb") as output:
        count, check = 0, sha256()
        for block in iter(lambda: incoming.read(65536), b""):
            count += len(block)
            require(count <= maximum, "An original archive exceeds its fixed byte bound.")
            check.update(block)
            output.write(block)
    require(check.hexdigest() == checksum and (exact is None or count == exact),
            "An original archive differs from its independent exact pin.")
    return {"bytes": count, "sha256": checksum}


def server_archive(archive_path, destination, lock):
    pin = lock["runtime"]
    require(archive_path.stat().st_size == pin["bytes"] and digest(archive_path) == pin["sha256"],
            "The original server archive changed before extraction.")
    destination.mkdir()
    with ZipFile(archive_path) as archive:
        rows = archive.infolist()
        require(len(rows) == 36 and {row.filename for row in rows} == set(pin["files"])
                and len({row.filename.casefold() for row in rows}) == 36,
                "The original server archive inventory changed.")
        for row in rows:
            name = row.orig_filename
            require(name == row.filename and PurePosixPath(name).name == name
                    and "/" not in name and "\\" not in name and ":" not in name
                    and not row.is_dir() and not row.flag_bits & 1
                    and row.compress_type in (ZIP_STORED, ZIP_DEFLATED)
                    and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG),
                    "Only the original flat ordinary server files are admitted.")
            expected = pin["files"][name]
            require(row.file_size == expected["bytes"] <= MAX_FILE, "An original native member is oversized.")
            raw = archive.read(row)
            require(len(raw) == expected["bytes"] and sha256(raw).hexdigest() == expected["sha256"],
                    "An original server executable, DLL or notice changed.")
            with (destination / name).open("xb") as output:
                output.write(raw)


def python_dlls(archive_path, destination, checksum):
    require(digest(archive_path) == checksum, "The original Python archive changed.")
    found, count, total = set(), 0, 0
    with tarfile.open(archive_path, "r:gz") as archive:
        for row in archive:
            count += 1
            total += row.size
            require(count <= 50000 and 0 <= total <= 512 * 1024**2,
                    "The pinned Python archive exceeds its existing allowance.")
            relative = PurePosixPath(row.name)
            if relative.as_posix() not in {"python/" + name for name in HOST_DLLS}:
                continue
            name = relative.name
            require(name not in found and row.isfile() and 0 < row.size <= 4 * 1024**2,
                    "An original CPython C++ dependency is not an independent file.")
            with archive.extractfile(row) as incoming:
                raw = incoming.read(row.size + 1)
            require(len(raw) == row.size and sha256(raw).hexdigest() == HOST_DLLS[name],
                    "An original CPython C++ dependency differs.")
            with (destination / name).open("xb") as output:
                output.write(raw)
            found.add(name)
    require(found == set(HOST_DLLS), "The original CPython C++ dependency pair is incomplete.")


def cpp_dlls(archive_path, destination, lock):
    import zstandard
    pin, extra = lock["native_package"], lock["native_extra"]
    require(archive_path.stat().st_size == pin["bytes"] and digest(archive_path) == pin["sha256"]
            and extra["destination"] == "msvcp140_codecvt_ids.dll"
            and (extra["bytes"], extra["sha256"]) == CPP_DLLS[extra["destination"]],
            "The exact original Microsoft source package changed.")
    found, count, total = set(), 0, 0
    with ZipFile(archive_path) as archive:
        for item in archive.infolist():
            if not item.filename.endswith(".tar.zst"):
                continue
            with archive.open(item) as compressed, zstandard.ZstdDecompressor().stream_reader(compressed) as stream:
                with tarfile.open(fileobj=stream, mode="r|") as source:
                    for row in source:
                        count += 1
                        total += row.size
                        require(count <= 10000 and 0 <= total <= MAX_NATIVE_ARCHIVE,
                                "The native source archive exceeds its original allowance.")
                        relative = PurePosixPath(row.name)
                        if relative.as_posix() not in {"Library/bin/" + name for name in CPP_DLLS}:
                            continue
                        name = relative.name
                        expected_size, expected_sha = CPP_DLLS[name]
                        require(name not in found and row.isfile() and row.size == expected_size,
                                "An original Microsoft dependency is ambiguous.")
                        with source.extractfile(row) as incoming:
                            raw = incoming.read(expected_size + 1)
                        require(len(raw) == expected_size and sha256(raw).hexdigest() == expected_sha,
                                "An original Microsoft dependency differs.")
                        with (destination / name).open("xb") as output:
                            output.write(raw)
                        found.add(name)
    require(found == set(CPP_DLLS), "The three original Microsoft dependencies are incomplete.")


def inert_split(index):
    """Exact GGUF v3 typed metadata, zero tensors, and deliberately no hparams."""
    def string(value):
        raw = value.encode("utf-8")
        return struct.pack("<Q", len(raw)) + raw
    entries = (
        ("general.architecture", 8, string("qwen2")),
        ("split.no", 2, struct.pack("<H", index)),
        ("split.count", 2, struct.pack("<H", 2)),
        ("split.tensors.count", 5, struct.pack("<i", 0)),
    )
    raw = b"GGUF" + struct.pack("<IQQ", 3, 0, len(entries))
    for name, kind, value in entries:
        raw += string(name) + struct.pack("<I", kind) + value
    return raw + b"\0" * (-len(raw) % 32)


def prepare(work, product):
    lock, python, _controller, sources = admitted_source(product)
    work.mkdir()
    archives = {}
    runtime_archive, python_archive, native_archive = (
        work / "original-server.zip", work / "original-python.tar.gz", work / "original-native.conda")
    pin = lock["runtime"]
    archives[runtime_archive.name] = download(pin["url"], runtime_archive, pin["sha256"], pin["bytes"], pin["bytes"])
    archives[python_archive.name] = download(python["download"]["url"], python_archive,
        lock["python_archive_sha256"], 512 * 1024**2)
    pin = lock["native_package"]
    archives[native_archive.name] = download(pin["url"], native_archive, pin["sha256"], pin["bytes"], pin["bytes"])
    original = work / "ascii-root"
    original.mkdir()
    server_archive(runtime_archive, original / "server", lock)
    python_dlls(python_archive, original / "server", lock["python_archive_sha256"])
    cpp_dlls(native_archive, original / "server", lock)
    model = original / "model"
    model.mkdir()
    for index, name in enumerate(MODEL_NAMES):
        (model / name).write_bytes(inert_split(index))
    names = inventory(original)
    require(len(names) == 43 and names["server/llama-server.exe"] == {"bytes": EXE_BYTES, "sha256": EXE_SHA},
            "Exactly 41 original native files and two inert metadata shards are required.")
    unicode_root = work / "Перенесений Qwen — Ω"
    require(str(original).isascii() and not str(unicode_root).isascii(),
            "The baseline must be genuinely ASCII and the comparison genuinely Unicode.")
    shutil.copytree(original, unicode_root)
    require(inventory(unicode_root) == names, "The Unicode copy differs from the original native inputs.")
    notices = work / "notices"
    notices.mkdir()
    for source, name in (("packaging/qwen-notices/llama.cpp-LICENSE.txt", "llama.cpp-LICENSE.txt"),
                         ("packaging/runtime-notices/LICENSE.cpython.txt", "LICENSE.cpython.txt")):
        (notices / name).write_bytes(sources[source])
    value = {"schema": "resonance-qwen-unicode-path-preparation/1", "status": "PREPARED",
        "source_commit": SOURCE, "source_tree": TREE, "upstream_commit": UPSTREAM,
        "original_failed_run": 47154527142, "original_failed_job": 144424778904,
        "original_failed_gui_sha256": "538260a59ea7c14fbda56c1c845009c987bbea08349a0711a08ed011a4b34e92",
        "original_root": str(original), "unicode_root": str(unicode_root),
        "executables": [str(original / "server/llama-server.exe"), str(unicode_root / "server/llama-server.exe")],
        "original_files": names, "archives": archives,
        "native_execution": "NOT_RUN", "neural_weights": "NOT_ACQUIRED",
        "neural_inference": "NOT_RUN", "product_admission": "NOT_ADMITTED",
        "original_manifest_admission": "UNCHANGED", "native_binary_modification": "NONE"}
    write(work / "preparation.json", value)


def run(work, product):
    _lock, _python, controller, _sources = admitted_source(product)
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    preparation = json.loads((work / "preparation.json").read_bytes())
    require(preparation["source_commit"] == SOURCE and preparation["source_tree"] == TREE,
            "Preparation source identity changed.")
    roots = {"ascii": work / "ascii-root", "unicode": work / "Перенесений Qwen — Ω"}
    for root in roots.values():
        require(inventory(root) == preparation["original_files"], "Prepared original files changed.")
    report = {"schema": "resonance-qwen-unicode-path-observation/1", "status": "FAIL",
        "source_commit": SOURCE, "source_tree": TREE, "upstream_commit": UPSTREAM,
        "original_executable_sha256": EXE_SHA, "native_binary_modification": "NONE",
        "original_failed_run": 47154527142, "original_failed_job": 144424778904,
        "cases": [], "neural_weights": "NOT_ACQUIRED", "neural_inference": "NOT_RUN",
        "product_admission": "NOT_ADMITTED", "complete_current_gui": "NOT_RUN",
        "full_semantic_matrix": "NOT_RUN", "effective_control_ansi_code_page": ctypes.windll.kernel32.GetACP()}
    primary = None
    try:
        for label, root_name, relative in (
                ("original-ascii-absolute", "ascii", False),
                ("original-unicode-absolute", "unicode", False),
                ("original-unicode-relative", "unicode", True)):
            root = roots[root_name]
            stage = work / label
            stage.mkdir()
            controller["refuse_occupied_port"](18089)
            command = controller["server_command"](root, 18089)
            require(command[command.index("--model") + 1] == str(root / "model" / MODEL_NAMES[0]),
                    "The original server command changed.")
            if relative:
                command[command.index("--model") + 1] = "model/" + MODEL_NAMES[0]
            cwd = root if relative else stage
            environment = controller["server_environment"](root)
            environment.update(TMP=str(stage), TEMP=str(stage), TMPDIR=str(stage), NO_COLOR="1")
            before = inventory(root)
            result = run_process(command, owned_tree=True, allow_failure=True,
                cwd=cwd, env=environment, watch=(root, stage),
                budget=AudioBudget(timeout=20, max_log_bytes=65536,
                                   max_output_bytes=128 * 1024**2, max_staging_files=128))
            controller["refuse_occupied_port"](18089)
            stderr = result.stderr.decode("utf-8", errors="backslashreplace")
            stdout = result.stdout.decode("utf-8", errors="backslashreplace")
            observed = {"case": label, "command": command, "cwd": str(cwd),
                "returncode": result.returncode, "stdout": stdout, "stderr": stderr,
                "stdout_sha256": sha256(result.stdout).hexdigest(),
                "stderr_sha256": sha256(result.stderr).hexdigest(), "elapsed_seconds": result.elapsed,
                "both_shard_metadata_loaded": META_MARKER in stderr,
                "deliberate_missing_hyperparameter": EXPECTED_REFUSAL in stderr,
                "gguf_open_failed": "failed to open GGUF file" in stderr,
                "native_family_cleanup": "PASS", "listener_released": True,
                "complete_native_and_fixture_inventory_unchanged": inventory(root) == before,
                "model_tensors": 0, "inference": "NOT_RUN"}
            report["cases"].append(observed)
            require(result.returncode != 0 and observed["complete_native_and_fixture_inventory_unchanged"],
                    "The inert fixture produced unexpected success or modified its sealed working directory.")
            if label == "original-unicode-absolute":
                require(observed["gguf_open_failed"] and not observed["both_shard_metadata_loaded"],
                        "The original native absolute Unicode argument did not reproduce the observed open failure.")
            else:
                require(observed["both_shard_metadata_loaded"]
                        and observed["deliberate_missing_hyperparameter"] and not observed["gguf_open_failed"],
                        "The original native process did not read both inert shards and stop at the deliberate missing hparam.")
        require(inventory(roots["ascii"]) == inventory(roots["unicode"]) == preparation["original_files"],
                "The exact original native file and fixture inventories must remain unchanged.")
        for name, row in preparation["archives"].items():
            path = work / name
            require(path.stat().st_size == row["bytes"] and digest(path) == row["sha256"],
                    "An original source archive changed during observation.")
        report.update(status="PASS", scope="INERT_SPLIT_MODEL_PATHS_ONLY",
            relative_ascii_candidate="OBSERVED", controller_change="NOT_IMPLEMENTED",
            qualified_companion_manifest="UNCHANGED_ORIGINAL_NOT_PROMOTED")
    except BaseException as error:
        primary = error
        report["error"] = type(error).__name__ + ": " + str(error)[:4096]
        raise
    finally:
        try:
            write(work / "native-observation.json", report)
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note("Writing bounded native observation also failed: " + str(error)[:2048])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "run"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--product", type=Path, required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and struct.calcsize("P") == 8 and sys.flags.isolated and sys.dont_write_bytecode,
            "Use the exact isolated x64 Windows control Python.")
    product = args.product.resolve(strict=True)
    work = args.work.absolute()
    if args.phase == "prepare":
        prepare(work, product)
    else:
        run(work.resolve(strict=True), product)


if __name__ == "__main__":
    main()
