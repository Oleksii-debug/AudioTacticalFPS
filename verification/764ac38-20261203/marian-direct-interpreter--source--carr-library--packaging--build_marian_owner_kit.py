"""Assemble the complete separately owned Marian EN/UK translation kit.

Data-only packaging: original fixed wheels are extracted by the admitted
stdlib auditor; no application/model imports, downloads, inference or provider
registration occur. Both converted directions and all original notices remain
sealed in the single owner kit, which is fully re-extracted before acceptance.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import time
import zipfile

APP = "9bb3a812678d4b58001db98bd7d06fcdfa0ae983"
TREE = "6e1784170dfb0e4fb5fe466c847e44d818ec24fa"
ENGINE = "opus-marian-pair-local"
PROTOCOL = "opus-marian-pair-ct2/1"
MODEL = "opus-marian-pair-en-uk-634fdc4-uk-en-1b9a2a0-v1"
ENDPOINT = "http://127.0.0.1:18091"
METADATA_SHA = "74d8c75ea818301a5260ef7ecb4a46ebcdf0144f58c7fb68e4e1f654d61fe166"
CONTRACT_SHA = "2b1761c99bad1a1a6e50820af23270432dcdf8cac17fe635f90d751da9aa8317"
APACHE_SHA = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
MAX_JSON = 16 * 1024**2
MAX_EXPANDED = 2 * 1024**3
MAX_FILES = 40000
MAX_PATHS = 65536
MAX_ARCHIVE = 1900000000
KIT_MANIFEST = "marian-kit.json"
RUNTIME_ARCHIVE = "marian-pair-runtime.zip"
PREFIX = "scripts/qualification/marian_pair/"
SUPPORT = "packaging/marian-pair-setup/"
SOURCE_PINS = {
    SUPPORT + "setup_marian_translation.py.in": "204d2bd700e2306cc138411762dda7987fc8f0cd",
    SUPPORT + "MARIAN_OWNER_SETUP.txt": "48eb8337b8b74d290826ecc2ed9bfb36054eaf71",
    "packaging/marian-owner.ps1": "9b540143242b24def90c456ccc7c6b7a2ebc757d",
    "packaging/SetupMarianTranslation.cmd": "653c359a9dc623454bbeda00125a78fd176ec434",
    "packaging/StartMarianTranslation.cmd": "8e4135c7ddd3adf761fea59bde8a041488c9f6f6",
    PREFIX + "marian_pair_worker.py": "4bf77526df8796b557d4099da1ed5656a57ea871",
    PREFIX + "marian_pair_core.py": "3d10587b9feaa13724e6adb8b817332221fd36f2",
    PREFIX + "prepare_marian_inputs.py": "ac847a4319d2a62d86cfa328c3ef0ff1c9e25245",
    PREFIX + "marian-input-metadata.json": "6e642b8e1e379442f018ab28a9182f338eec9521",
    PREFIX + "marian-official-inputs.json": "cca48cf4f96c8715887cdfcde8b6ce4884db4a6c",
    PREFIX + "APACHE-2.0.txt": "d645695673349e3947e8e5ae42332d0ac3164cd7",
}
APPLICATION_PINS = {
    "src/carr_library/native_runtime.py": "ae95261fc5d49c6df6deb3e5ca8575ee9de8beaa",
    "src/carr_library/native_file_metadata.py": "148a20112a70b0543d14782061c83a9426246a18",
}
MODEL_PAIR = {
    "en-uk": {"repository": "Helsinki-NLP/opus-mt-en-uk",
              "revision": "634fdc4b28bf0c8a1d4359cbbcfb29190a09dc0e",
              "source_weight_sha256": "1fc8dc07ff5880253c0a51946f28ee4977efb84fa4e4586258994845b7384780",
              "license": "Apache-2.0", "beam_size": 4},
    "uk-en": {"repository": "Helsinki-NLP/opus-mt-uk-en",
              "revision": "1b9a2a0d1aa2a329d8476d2be5c7b0b27d5397b0",
              "source_weight_sha256": "db67251736c28c6c703ce2ad11fbf2134f0d95b7ef053352d9e9df0f1b7ec633",
              "license": "Apache-2.0", "beam_size": 6},
}

def require(value, message):
    if not value:
        raise RuntimeError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key.")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def plain(value, *, directory=False):
    path = Path(value).absolute()
    require(".." not in path.parts, "Parent traversal is forbidden.")
    for item in reversed((path, *path.parents)):
        info = item.lstat()
        expected = stat.S_ISDIR if item != path or directory else stat.S_ISREG
        require(expected(info.st_mode) and not item.is_symlink()
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Packaging paths must be ordinary files and directories.")
        if item == path and not directory:
            require(info.st_nlink == 1, "Hard-linked inputs are not admitted.")
    return info


def stable(left, right):
    return (left.st_dev, left.st_ino, left.st_size, left.st_mtime_ns) == (
        right.st_dev, right.st_ino, right.st_size, right.st_mtime_ns)


def digest(path):
    before = plain(path)
    value, count = hashlib.sha256(), 0
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require(stable(before, opened), "Input changed before reading.")
        while block := stream.read(1024**2):
            value.update(block)
            count += len(block)
        require(stable(opened, os.fstat(stream.fileno())) and stable(opened, plain(path)),
                "Input changed during reading.")
    require(count == before.st_size, "Input byte count changed.")
    return value.hexdigest()


def read(path, maximum=MAX_JSON):
    before = plain(path)
    require(0 < before.st_size <= maximum, "Metadata exceeds its bound.")
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
        require(stable(before, os.fstat(stream.fileno())) and stable(before, plain(path)),
                "Metadata changed during reading.")
    require(len(raw) == before.st_size, "Metadata byte count changed.")
    return raw


def write(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def row(path):
    return {"bytes": plain(path).st_size, "sha256": digest(path)}


def relative(value):
    require(type(value) is str and 0 < len(value) <= 240
            and "\\" not in value and not any(c in value for c in ':*?"<>|\0')
            and all(ord(c) >= 32 for c in value), "Unsafe package member.")
    parts = value.split("/")
    require(all(part not in ("", ".", "..") and part.rstrip(" .") == part for part in parts),
            "Unsafe package member.")
    for part in parts:
        stem = part.split(".", 1)[0].casefold()
        require(stem not in {"con", "prn", "aux", "nul"}
                and re.fullmatch(r"(?:com|lpt)[1-9]", stem) is None,
                "Reserved Windows package member.")
    require(not PurePosixPath(value).is_absolute(), "Absolute package member.")
    return value


def identity(expected, *, empty=True):
    require(type(expected) is dict and type(expected.get("bytes")) is int
            and (0 if empty else 1) <= expected["bytes"] <= MAX_EXPANDED
            and type(expected.get("sha256")) is str
            and re.fullmatch("[0-9a-f]{64}", expected["sha256"]) is not None,
            "Invalid exact file identity.")
    return {"bytes": expected["bytes"], "sha256": expected["sha256"]}


def check_row(path, expected, *, empty=True):
    expected = identity(expected, empty=empty)
    require(plain(path).st_size == expected["bytes"] and digest(path) == expected["sha256"],
            "File differs from its admitted bytes.")
    return expected


def copy_exact(source, destination, expected):
    expected = check_row(source, expected)
    before = plain(source)
    value, count = hashlib.sha256(), 0
    with source.open("rb") as incoming, destination.open("xb") as output:
        require(stable(before, os.fstat(incoming.fileno())), "Input changed before copy.")
        while block := incoming.read(1024**2):
            count += len(block)
            require(count <= expected["bytes"], "Copied file exceeds its size.")
            value.update(block)
            output.write(block)
        output.flush()
        os.fsync(output.fileno())
        require(stable(before, os.fstat(incoming.fileno())) and stable(before, plain(source)),
                "Input changed during copy.")
    require(count == expected["bytes"] and value.hexdigest() == expected["sha256"],
            "Copied file differs from the admitted bytes.")
    check_row(destination, expected)


def inventory(root):
    plain(root, directory=True)
    result, seen, paths, total = {}, set(), 0, 0
    for parent, directories, files in os.walk(root, followlinks=False):
        paths += len(directories) + len(files)
        require(paths <= MAX_PATHS, "Directory inventory exceeds its allowance.")
        for name in directories:
            plain(Path(parent) / name, directory=True)
        for name in files:
            path = Path(parent) / name
            key = relative(path.relative_to(root).as_posix())
            require(key.casefold() not in seen, "Case-colliding package files.")
            seen.add(key.casefold())
            result[key] = row(path)
            total += result[key]["bytes"]
            require(len(result) <= MAX_FILES and total <= MAX_EXPANDED,
                    "Complete package exceeds its allowance.")
    return result


def git(root, *args):
    executable = shutil.which("git")
    require(executable is not None and Path(executable).is_absolute(), "Use absolute Git.")
    value = subprocess.check_output([str(Path(executable).resolve(strict=True)),
        "--no-replace-objects", "-C", str(root), *args], timeout=30)
    require(len(value) <= MAX_JSON, "Git source output exceeded its bound.")
    return value


def source_files(args):
    source, application = args.qualification_source, args.application_checkout
    plain(source, directory=True)
    plain(application, directory=True)
    require(source.name == "carr-library", "Use the qualification carr-library directory.")
    require(git(source.parent, "rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "Qualification source identity changed.")
    require(git(application, "rev-parse", "HEAD").decode().strip() == APP
            and git(application, "rev-parse", "HEAD^{tree}").decode().strip() == TREE,
            "Use the exact consuming application.")
    git(source.parent, "diff", "--exit-code", "HEAD", "--")
    git(application, "diff", "--exit-code", "HEAD", "--")
    result = {}
    selections = [("qualification", source, source.parent, args.qualification_commit, SOURCE_PINS),
                  ("application", application / "carr-library", application, APP, APPLICATION_PINS)]
    for label, root, repository, commit, pins in selections:
        for name, pin in pins.items():
            path = root / name
            raw = read(path)
            require(raw == git(repository, "show", commit + ":carr-library/" + name)
                    and hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == pin,
                    "Exact committed source differs: " + name)
            result[label + "/" + name] = {"blob": pin, **row(path)}
    here = Path(__file__).resolve(strict=True)
    require(here == (source / "packaging/build_marian_owner_kit.py").resolve(strict=True)
            and read(here) == git(source.parent, "show",
                                  args.qualification_commit + ":carr-library/packaging/build_marian_owner_kit.py"),
            "The actual packager differs from its committed source.")
    return result


def fixed_metadata(root):
    raw = read(root / "metadata/marian-input-metadata.json")
    require(hashlib.sha256(raw).hexdigest() == METADATA_SHA, "Official metadata changed.")
    value = decode(raw)
    contract_raw = read(root / "metadata/marian-official-inputs.json")
    require(hashlib.sha256(contract_raw).hexdigest() == CONTRACT_SHA,
            "Official model contract changed.")
    contract = decode(contract_raw)
    apache = root / "metadata/APACHE-2.0.txt"
    require(row(apache) == {"bytes": 11358, "sha256": APACHE_SHA},
            "Original canonical Apache bytes changed.")
    wheels = value["runtime_wheels"]
    require(wheels["count"] == len(wheels["files"]) == 25
            and wheels["bytes"] == 64147425 and wheels["python"] == "CPython3.11 Windows amd64",
            "The exact no-Torch Windows wheel closure changed.")
    versions = {item["name"]: item["version"] for item in wheels["files"]}
    require(len(versions) == 25 and "torch" not in versions, "Invalid inference package inventory.")
    expected = {item["filename"]: identity(item, empty=False) for item in wheels["files"]}
    require(len(expected) == 25 and inventory(root / "runtime-wheels") == expected,
            "Original Windows wheel bytes or complete inventory differ.")
    return value, contract, versions, expected


def verified_direction(root, direction, contract):
    fixed = MODEL_PAIR[direction]
    expected_inputs = contract["models"][direction]["files"]
    path = root / "evidence" / ("conversion-" + direction + ".json")
    record = decode(read(path))
    require(record["status"] == record["conversion"] == "PASS"
            and record["direction"] == direction
            and record["upstream_repository"] == fixed["repository"]
            and record["upstream_revision"] == fixed["revision"]
            and record["quantization"] == "int8"
            and record["inference"] == "NOT_RUN" and record["quality"] == "NOT_EVALUATED"
            and record["generation_equivalence"] == "NOT_CLAIMED",
            "The complete measured safe conversion is required.")
    require(record["metadata_contract"]["sha256"] == CONTRACT_SHA
            and record["apache_license"]["sha256"] == APACHE_SHA
            and record["apache_license"]["bytes"] == 11358
            and record["inputs_before"] == record["inputs_after"]
            and set(record["inputs_before"]) == set(expected_inputs),
            "Conversion input or notice provenance changed.")
    for name, expected in expected_inputs.items():
        actual = record["inputs_before"][name]
        require(expected["kind"] == "sha256" and actual["bytes"] == expected["bytes"]
                and actual["sha256"] == expected["digest"], "Official original input binding differs.")
    loading = record["loading"]
    require(len(loading) == 2 and loading[0]["kind"] == "model"
            and loading[0]["class"] == "MarianMTModel"
            and loading[0]["weights_only"] is True and loading[0]["local_files_only"] is True
            and loading[0]["trust_remote_code"] is False and loading[0]["use_safetensors"] is False
            and loading[0]["dtype"] == "float32"
            and loading[1]["kind"] == "tokenizer" and loading[1]["class"] == "MarianTokenizer"
            and loading[1]["local_files_only"] is True and loading[1]["trust_remote_code"] is False
            and loading[1]["use_fast"] is False,
            "Stock safe local loading recipe changed.")
    model = root / "models" / direction
    actual = inventory(model)
    recorded = {relative(name): identity(value, empty=False)
                for name, value in record["delivered_files"].items()}
    require(actual == recorded and len(actual) <= 32
            and sum(value["bytes"] for value in actual.values()) < 512 * 1024**2,
            "Complete measured direction output changed.")
    require({name.split("/", 1)[0] for name in actual} == {"ct2", "tokenizer", "notices", "provenance.json"}
            and all(PurePosixPath(name).name not in {"pytorch_model.bin", "tf_model.h5"} for name in actual),
            "Unexpected framework weights or direction layout.")
    tokenizer_files = set(expected_inputs) - {"pytorch_model.bin"}
    require({name[10:] for name in actual if name.startswith("tokenizer/")} == tokenizer_files,
            "Complete original tokenizer/card set is missing.")
    for name in tokenizer_files:
        expected = expected_inputs[name]
        require(actual["tokenizer/" + name] == {"bytes": expected["bytes"], "sha256": expected["digest"]},
                "An original tokenizer/card member changed.")
    converted = {name[4:]: value for name, value in actual.items() if name.startswith("ct2/")}
    require(converted == {name: identity(value, empty=False)
                          for name, value in record["converted_files"].items()}
            and {"model.bin", "config.json"} <= set(converted),
            "Converted CT2 inventory differs.")
    require(actual["notices/APACHE-2.0.txt"] == {"bytes": 11358, "sha256": APACHE_SHA}
            and actual["notices/MODEL-CARD.md"] == actual["tokenizer/README.md"],
            "Original notices changed.")
    provenance = decode(read(model / "provenance.json"))
    require(provenance["schema"] == "resonance-marian-converted-direction/1"
            and provenance["direction"] == direction and provenance["repository"] == fixed["repository"]
            and provenance["revision"] == fixed["revision"]
            and provenance["source_weight_sha256"] == fixed["source_weight_sha256"]
            and provenance["original_inputs"] == record["inputs_before"]
            and provenance["converted_files"] == record["converted_files"]
            and provenance["metadata_contract"] == record["metadata_contract"]
            and provenance["apache_license"] == record["apache_license"],
            "Direction provenance differs from its original conversion receipt.")
    return {"files": actual, "receipt": row(path), "source_weight_sha256": fixed["source_weight_sha256"]}


def admitted_conversion(root, expected_sha):
    root = Path(root).absolute()
    plain(root, directory=True)
    require(type(expected_sha) is str and re.fullmatch("[0-9a-f]{64}", expected_sha),
            "Exact private conversion qualification identity required.")
    raw = read(root / "conversion-qualification.json")
    require(hashlib.sha256(raw).hexdigest() == expected_sha
            and decode(raw)["status"] == "PASS", "Original private conversion qualification changed.")
    metadata, contract, versions, wheels = fixed_metadata(root)
    directions = {name: verified_direction(root, name, contract) for name in MODEL_PAIR}
    return {"provenance_sha256": expected_sha, "provenance": row(root / "conversion-qualification.json"),
            "metadata_sha256": METADATA_SHA, "contract_sha256": CONTRACT_SHA,
            "directions": directions, "runtime_versions": versions, "runtime_wheels": wheels}


def site_action(args, action, site, receipt):
    helper = args.qualification_source / (PREFIX + "prepare_marian_inputs.py")
    command = [str(Path(sys.executable).resolve(strict=True)), "-I", "-B", str(helper), action,
        "--metadata", str(args.converted_inputs / "metadata/marian-input-metadata.json"),
        "--metadata-sha256", METADATA_SHA, "--phase", "runtime",
        "--wheels", str(args.converted_inputs / "runtime-wheels"),
        "--output", str(site), "--receipt", str(receipt)]
    log = receipt.with_suffix(".log")
    with log.open("xb") as output:
        completed = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=output,
            stderr=subprocess.STDOUT, timeout=600, check=False)
    require(plain(log).st_size <= 16 * 1024**2 and completed.returncode == 0,
            "The source-bound complete Windows target audit failed.")
    result = decode(read(receipt))
    require(result["schema"] == "resonance-marian-target-site/1" and result["status"] == "PASS"
            and type(result["files"]) is dict and inventory(site) == result["files"],
            "The audited target site differs from its complete byte inventory.")
    return result


def check_archive(archive, expected):
    entries = archive.infolist()
    require(len(entries) == len(expected) <= MAX_FILES
            and {item.filename for item in entries} == set(expected),
            "Complete archive member set changed.")
    require(sum(item.file_size for item in entries) == sum(value["bytes"] for value in expected.values())
            and sum(item.file_size for item in entries) <= MAX_EXPANDED,
            "Archive expanded byte allowance changed.")
    for item in entries:
        name = relative(item.filename)
        wanted = identity(expected[name])
        mode = item.external_attr >> 16
        require(not item.is_dir() and not item.flag_bits & 1
                and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and (not mode or stat.S_IFMT(mode) in (0, stat.S_IFREG))
                and item.file_size == wanted["bytes"], "Unsafe archive member.")
        count, checksum = 0, hashlib.sha256()
        with archive.open(item) as incoming:
            while block := incoming.read(1024**2):
                count += len(block)
                require(count <= wanted["bytes"], "Archive member exceeds its exact size.")
                checksum.update(block)
        require(count == wanted["bytes"] and checksum.hexdigest() == wanted["sha256"],
                "Archive member differs from admitted bytes.")


def make_archive(root, expected, archive_path):
    require(inventory(root) == expected, "Archive inputs changed.")
    with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name in sorted(expected):
            archive.write(root / name, name)
    require(0 < plain(archive_path).st_size <= MAX_ARCHIVE, "Private archive size allowance exceeded.")
    with zipfile.ZipFile(archive_path) as archive:
        check_archive(archive, expected)
    require(inventory(root) == expected, "Archive input bytes changed.")
    return row(archive_path)


def render_setup(template, lock_sha):
    require(re.fullmatch("[0-9a-f]{64}", lock_sha) is not None,
            "Invalid measured source-lock identity.")
    slot = "__MARIAN_SOURCE_LOCK_SHA256__"
    require(template.count(slot) == 1, "The measured source-lock slot is missing or repeated.")
    source = template.replace(slot, lock_sha)
    require("__MARIAN_" not in source, "A setup slot is unbound.")
    compile(source, "setup_marian_translation.py", "exec")
    return source.encode("utf-8")


def verify_kit(root):
    raw = read(root / KIT_MANIFEST)
    record = decode(raw)
    require(record["schema"] == "resonance-marian-owner-kit/1"
            and record["engine"] == ENGINE and record["model"] == MODEL
            and record["protocol"] == PROTOCOL and record["endpoint"] == ENDPOINT
            and record["complete_model_runtime_included"] is True,
            "The complete owner-kit identity differs.")
    expected = dict(record["files"])
    expected[KIT_MANIFEST] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    require(inventory(root) == expected, "Complete owner-kit bytes changed.")
    return record, expected


def extract_kit(archive_path, expected, output):
    plain(output.parent, directory=True)
    require(not os.path.lexists(output), "The extracted kit must use a new directory.")
    before = row(archive_path)
    with zipfile.ZipFile(archive_path) as archive:
        check_archive(archive, expected)
        output.mkdir()
        for item in archive.infolist():
            target = output / relative(item.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            count, checksum = 0, hashlib.sha256()
            with archive.open(item) as incoming, target.open("xb") as destination:
                while block := incoming.read(1024**2):
                    count += len(block)
                    require(count <= expected[item.filename]["bytes"], "Extracted member exceeded its exact size.")
                    checksum.update(block)
                    destination.write(block)
                destination.flush()
                os.fsync(destination.fileno())
            require(count == expected[item.filename]["bytes"]
                    and checksum.hexdigest() == expected[item.filename]["sha256"], "Extracted kit member differs.")
    require(row(archive_path) == before and inventory(output) == expected,
            "Archive or extracted kit changed.")
    verify_kit(output)
    return before


def build(args):
    for name in ("qualification_source", "application_checkout", "converted_inputs"):
        setattr(args, name, Path(getattr(args, name)).resolve(strict=True))
    require(sys.platform == "win32", "Build the admitted Windows target on Windows.")
    before_source = source_files(args)
    admitted = admitted_conversion(args.converted_inputs, args.conversion_provenance_sha256)
    metadata, contract, versions, wheel_files = fixed_metadata(args.converted_inputs)
    plain(args.output.parent, directory=True)
    require(not os.path.lexists(args.output), "Owner output must be new.")
    model_bytes = sum(row["bytes"] for direction in admitted["directions"].values()
                      for row in direction["files"].values())
    wheel_expanded = 0
    for name in wheel_files:
        with zipfile.ZipFile(args.converted_inputs / "runtime-wheels" / name) as archive:
            wheel_expanded += sum(item.file_size for item in archive.infolist())
    estimate = model_bytes + wheel_expanded + sum(row["bytes"] for row in wheel_files.values()) + 16 * 1024**2
    needed = 5 * estimate + 1024**3
    free = shutil.disk_usage(args.output.parent).free
    require(0 < estimate <= MAX_EXPANDED and free >= needed,
            "Measured Windows packaging space is insufficient before site assembly.")
    args.output.mkdir()
    native = args.output / "runtime"
    native.mkdir()
    site = native / "site"
    site_receipt = args.output / "site-install.json"
    site_before = site_action(args, "install-target", site, site_receipt)
    require(site_before["versions"] == versions and len(site_before["selected_wheels"]) == 25,
            "Target site package versions differ from the exact Windows closure.")
    for name, expected in wheel_files.items():
        target = native / "wheels" / name
        target.parent.mkdir(exist_ok=True)
        copy_exact(args.converted_inputs / "runtime-wheels" / name, target, expected)
    for direction, record in admitted["directions"].items():
        for name, expected in record["files"].items():
            target = native / "models" / direction / relative(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            copy_exact(args.converted_inputs / "models" / direction / name, target, expected)
    helpers = {
        "worker.py": args.qualification_source / (PREFIX + "marian_pair_worker.py"),
        "marian_pair_core.py": args.qualification_source / (PREFIX + "marian_pair_core.py"),
        "native_runtime.py": args.application_checkout / "carr-library/src/carr_library/native_runtime.py",
        "native_file_metadata.py": args.application_checkout / "carr-library/src/carr_library/native_file_metadata.py",
    }
    for name, source in helpers.items():
        copy_exact(source, native / name, row(source))
    notices = native / "notices"
    notices.mkdir()
    copy_exact(args.converted_inputs / "metadata/APACHE-2.0.txt",
               notices / "APACHE-2.0.txt", {"bytes": 11358, "sha256": APACHE_SHA})
    components = {"schema": "resonance-marian-runtime-components/1",
                  "versions": versions, "wheel_inputs": metadata["runtime_wheels"]["files"],
                  "original_notices": "All original dist-info and dependency notices remain byte-identical in site/ and wheels/."}
    write(notices / "RUNTIME_COMPONENTS.json", encoded(components))
    site_after = site_action(args, "audit-target", site, args.output / "site-after.json")
    require(site_after["files"] == site_before["files"] and site_after["versions"] == versions
            and site_after["selected_wheels"] == site_before["selected_wheels"],
            "Separate target site or original wheel set changed.")
    runtime_files = inventory(native)
    require("manifest.json" not in runtime_files
            and all(PurePosixPath(name).name not in {"pytorch_model.bin", "tf_model.h5"} for name in runtime_files),
            "The delivered runtime contains a foreign manifest or training-framework weights.")
    archive_path = args.output / RUNTIME_ARCHIVE
    archive_row = make_archive(native, runtime_files, archive_path)
    kit = args.output / "kit"
    support = kit / "tools/marian-pair-setup"
    support.mkdir(parents=True)
    notice_sources = {
        "APACHE-2.0.txt": args.converted_inputs / "metadata/APACHE-2.0.txt",
        "MODEL_CARD_EN_UK.md": args.converted_inputs / "models/en-uk/notices/MODEL-CARD.md",
        "MODEL_CARD_UK_EN.md": args.converted_inputs / "models/uk-en/notices/MODEL-CARD.md",
        "RUNTIME_COMPONENTS.json": notices / "RUNTIME_COMPONENTS.json",
    }
    notice_rows = {name: row(source) for name, source in notice_sources.items()}
    lock = {"schema": "resonance-marian-pair-owner-source/1",
        "engine": ENGINE, "protocol": PROTOCOL, "revision": MODEL, "model_pair": MODEL_PAIR,
        "runtime": {"archive": archive_row, "files": runtime_files, "python": "3.11.18", "versions": versions},
        "notices": notice_rows,
        "provenance": {"conversion_provenance_sha256": args.conversion_provenance_sha256,
            "official_metadata_sha256": METADATA_SHA, "official_contract_sha256": CONTRACT_SHA,
            "conversion_inputs": admitted, "qualification_commit": args.qualification_commit,
            "installed_native_acceptance": "PENDING", "linguistic_quality": "NOT_REVIEWED"}}
    lock_raw = encoded(lock)
    lock_sha = hashlib.sha256(lock_raw).hexdigest()
    write(support / "source-lock.json", lock_raw)
    setup_raw = render_setup(read(args.qualification_source / (SUPPORT + "setup_marian_translation.py.in")).decode("utf-8"), lock_sha)
    write(support / "setup_marian_translation.py", setup_raw)
    for name in ("marian-owner.ps1", "SetupMarianTranslation.cmd", "StartMarianTranslation.cmd"):
        source = args.qualification_source / "packaging" / name
        copy_exact(source, kit / name, row(source))
    source = args.qualification_source / (SUPPORT + "MARIAN_OWNER_SETUP.txt")
    copy_exact(source, kit / "MARIAN_OWNER_SETUP.txt", row(source))
    for name, source in notice_sources.items():
        copy_exact(source, support / name, notice_rows[name])
    copy_exact(archive_path, support / RUNTIME_ARCHIVE, archive_row)
    copy_exact(args.converted_inputs / "conversion-qualification.json",
               kit / "MARIAN_CONVERSION.json", admitted["provenance"])
    files = inventory(kit)
    require(len(files) == 12, "Unexpected complete owner kit member count.")
    value = {"schema": "resonance-marian-owner-kit/1", "engine": ENGINE,
        "model": MODEL, "protocol": PROTOCOL, "endpoint": ENDPOINT, "model_pair": MODEL_PAIR,
        "application_commit": APP, "application_tree": TREE,
        "source_lock_sha256": lock_sha, "complete_model_runtime_included": True,
        "files": files, "linguistic_quality": "NOT_REVIEWED", "native64": "PENDING",
        "private_owner_use": True, "source_lock_schema": lock["schema"]}
    write(kit / KIT_MANIFEST, encoded(value))
    _, expected = verify_kit(kit)
    final_archive = args.output / "Resonance-Marian-Translation-Kit.zip"
    final_row = make_archive(kit, expected, final_archive)
    extracted = args.output / "extracted-kit"
    require(extract_kit(final_archive, expected, extracted) == final_row,
            "Delivered ZIP bytes changed during complete extraction.")
    require(source_files(args) == before_source
            and admitted_conversion(args.converted_inputs, args.conversion_provenance_sha256) == admitted
            and inventory(native) == runtime_files
            and verify_kit(kit)[1] == expected and verify_kit(extracted)[1] == expected,
            "Original source, inputs, runtime or complete kit changed.")
    return {"status": "KIT_READY_FOR_INSTALLED_QUALIFICATION",
        "application": {"commit": APP, "tree": TREE}, "qualification_commit": args.qualification_commit,
        "source_before": before_source, "source_after": before_source,
        "conversion_inputs": admitted, "conversion_provenance_sha256": args.conversion_provenance_sha256,
        "archive": {"path": str(final_archive), **final_row, "members": expected,
                    "member_count": len(expected), "all_member_bytes_rechecked": True},
        "extracted": {"root": str(extracted), "files": expected, "all_member_bytes_rechecked": True},
        "runtime": {"archive": archive_row, "files": runtime_files,
                    "expanded_bytes": sum(row["bytes"] for row in runtime_files.values())},
        "site_before": site_before, "site_after": site_after,
        "capacity": {"actual_free_bytes": free, "required_free_bytes": needed,
                     "actual_model_bytes": model_bytes, "actual_wheel_expanded_bytes": wheel_expanded},
        "source_lock_sha256": lock_sha, "setup_sha256": hashlib.sha256(setup_raw).hexdigest(),
        "complete_model_runtime_included": True, "original_inputs_unchanged": True,
        "native_setup_start_and_quality": "NOT_RUN"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qualification-source", "application-checkout", "converted-inputs", "output", "receipt"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("qualification-commit", "conversion-provenance-sha256"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    args.output, args.receipt = args.output.absolute(), args.receipt.absolute()
    require(not os.path.lexists(args.receipt), "Packaging receipt must be new.")
    result = {"schema": "resonance-marian-owner-kit-build/1", "status": "FAIL"}
    started = time.monotonic()
    try:
        result.update(build(args))
    except BaseException as error:
        result["status"] = "FAIL"
        result["error_type"] = type(error).__name__
        result["error"] = str(error) if type(error) is RuntimeError else "Finite owner-kit packaging failed."
        raise
    finally:
        result["elapsed_seconds"] = round(time.monotonic() - started, 3)
        write(args.receipt, encoded(result))


if __name__ == "__main__":
    main()
