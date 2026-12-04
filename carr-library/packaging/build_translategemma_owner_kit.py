"""Build the small, separately owned community TranslateGemma Q6 Windows CPU kit.

The builder handles pinned source, ZIP and PE data only. It copies the exact
CORE CRT supplement with original notices, verifies native import symbols,
and renders the reviewed Setup. No model weight download, DLL load, inference
or application-provider mutation occurs here. Actual owner Setup performs the
one immutable large download later.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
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
import types
import zipfile

APP = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
ENGINE = "translategemma-llama-cpu"
PROTOCOL = "translategemma-12b-translation/1"
MODEL = "translategemma-12b-q6_k-41d7c8a-translation-v1"
ENDPOINT = "http://127.0.0.1:18091"
INSPECTION_SHA = "826df32eee6641c43f0687939b021e334bb5676ddcabd7ec437d0d5bc179d02a"
MAX_JSON = 16 * 1024**2
MAX_EXPANDED = 256 * 1024**2
MAX_FILES = 1024
MAX_PATHS = 4096
MAX_ARCHIVE = 256 * 1024**2
KIT_MANIFEST = "translategemma12-kit.json"
RUNTIME_ARCHIVE = "translategemma12-runtime.zip"
PREFIX = "scripts/qualification/translategemma12/"
SUPPORT = "packaging/translategemma12-setup/"
RECIPE = {"temperature": 0.0, "top_p": 1.0, "top_k": 1,
          "repetition_penalty": 1.0, "max_output_tokens": 2048,
          "context_tokens": 4096, "seed": 42}
# Exact OS providers observed in official b12774 native PE tables fd57a036.
# CORE providers are checked separately below; no prefix or host-path fallback.
WINDOWS_SYSTEM_DLLS = frozenset({
    "advapi32.dll",
    "api-ms-win-core-synch-l1-2-0.dll",
    "api-ms-win-crt-convert-l1-1-0.dll",
    "api-ms-win-crt-environment-l1-1-0.dll",
    "api-ms-win-crt-filesystem-l1-1-0.dll",
    "api-ms-win-crt-heap-l1-1-0.dll",
    "api-ms-win-crt-locale-l1-1-0.dll",
    "api-ms-win-crt-math-l1-1-0.dll",
    "api-ms-win-crt-runtime-l1-1-0.dll",
    "api-ms-win-crt-stdio-l1-1-0.dll",
    "api-ms-win-crt-string-l1-1-0.dll",
    "api-ms-win-crt-time-l1-1-0.dll",
    "api-ms-win-crt-utility-l1-1-0.dll",
    "bcrypt.dll",
    "bcryptprimitives.dll",
    "crypt32.dll",
    "iphlpapi.dll",
    "kernel32.dll",
    "ntdll.dll",
    "psapi.dll",
    "ws2_32.dll",
})
SOURCE_PINS = {
    "packaging/translategemma12-setup/setup_translategemma_translation.py.in": "09f7ad479f5f5c04cff0730728163c0d227f5ae5",
    "packaging/translategemma12-setup/START_UK_EN.txt": "d76f7910cfd5aba77e6ecb72418ef7a6ea87c8b2",
    "packaging/translategemma12-setup/translategemma12-owner.ps1": "26dda79652dd95325396289de1f51403261fdffe",
    "packaging/translategemma12-setup/SetupTranslateGemma12.cmd": "2dc224c0d768c85169e12b09f71c40660bc45242",
    "packaging/translategemma12-setup/StartTranslateGemma12.cmd": "834db515aab075a21f0022e24afbe073e9b8bd4d",
    "packaging/translategemma12-setup/MODEL-LICENSE.html": "8d8aa62e90c340e27561acf415707eb332f742e1",
    "packaging/translategemma12-setup/MODEL-CARD.md": "e156567c5a14d00e98d3af3962c41b9b05724351",
    "packaging/translategemma12-setup/RUNTIME-LICENSE.txt": "e7dca554bcb802f98408383a864404e3aa4eacca",
    "scripts/qualification/translategemma12/worker.py": "04fe44cdd1c1afa1e1f0de813081d4f5c42ee0c4",
    "scripts/qualification/translategemma12/translategemma_core.py": "9cd474dde7f89966701d96edd17f5bb91fe44500",
    "scripts/qualification/translategemma12/translategemma_inputs.py": "fe49fdf1d499c4ff0ea91747ccf92bd52dd89f65",
    "scripts/qualification/translategemma12/inspect_native_pe.py": "636856a2fa0ad878d1ca540f536d7f972336cf71",
    "scripts/qualification/translategemma12/input-inspection.json": "aeddb5ab826d36fc2e8e074415503f3bf47c4a0d",
    "scripts/qualification/translategemma12/model-metadata-observation.json": "ad82355f5e66fcea0fec39334239cade183f43b0",
    "scripts/qualification/translategemma12/native-input-observation.json": "054775319d6b90e21b245c9f6003f3cddfd76a06"
}
APPLICATION_PINS = {
    "src/carr_library/native_runtime.py": "ae95261fc5d49c6df6deb3e5ca8575ee9de8beaa",
    "src/carr_library/native_file_metadata.py": "148a20112a70b0543d14782061c83a9426246a18",
    "packaging/runtime-notices/LICENSE.bzip2.txt": "cf96e1cb95cfcee7d762ba176bc5a953060e7003",
    "packaging/runtime-notices/LICENSE.cpython.txt": "2308494de96a4a483e9aa7e9e1eb8dddb03f099d",
    "packaging/runtime-notices/LICENSE.libffi.txt": "ad3c09a2dc506f8cdd6ef35cc11daa276c8d662c",
    "packaging/runtime-notices/LICENSE.liblzma.txt": "71bace856d56870590508924bea22e7c361ebb6b",
    "packaging/runtime-notices/LICENSE.libuuid.txt": "77dfae44b7606110a5535148c924f140c9e21086",
    "packaging/runtime-notices/LICENSE.openssl-3.txt": "3e705150955c622ca1e9d2c71a9c3dfe2c830fcb",
    "packaging/runtime-notices/LICENSE.sqlite.txt": "f43ea61f9d596168ad892459091c8377dc4e2892",
    "packaging/runtime-notices/LICENSE.tcl.txt": "393489a07af7eccf240029f62ce513e6fdc1e96e",
    "packaging/runtime-notices/LICENSE.tix.txt": "e9d1a6164d3d76c4c16637a8ecb50e13ca6745b6",
    "packaging/runtime-notices/SOURCES.json": "145181f42f418ebb70624de52407ac85401e0756"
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
    require(re.fullmatch("[0-9a-f]{40}", APP) is not None
            and re.fullmatch("[0-9a-f]{40}", TREE) is not None,
            "The exact consuming application source is not bound.")
    source, application = args.qualification_source, args.application_checkout
    plain(source, directory=True)
    plain(application, directory=True)
    require(source.name == "carr-library", "Use the qualification carr-library directory.")
    require(git(source.parent, "rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "Qualification source identity changed.")
    require(git(application, "rev-parse", "HEAD").decode().strip() == APP
            and git(application, "rev-parse", "HEAD^{tree}").decode().strip() == TREE,
            "Use the exact consuming application source.")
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
    require(here == (source / "packaging/build_translategemma_owner_kit.py").resolve(strict=True)
            and read(here) == git(source.parent, "show",
                args.qualification_commit + ":carr-library/packaging/build_translategemma_owner_kit.py"),
            "The actual packager differs from its committed source.")
    return result


def pinned_module(path, pin, name):
    raw = read(path)
    require(hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == pin,
            "A source-only packaging helper changed.")
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


@contextmanager
def crt_verifier(args):
    """Reuse the two exact committed data-verification modules without activation."""
    package = "_translategemma12_packaging_crt_sources"
    names = [package, package + ".native_file_metadata", package + ".native_runtime"]
    require(not any(name in sys.modules for name in names), "A packaging helper namespace is occupied.")
    shell = types.ModuleType(package)
    shell.__path__ = []
    sys.modules[package] = shell
    try:
        for leaf in ("native_file_metadata", "native_runtime"):
            name = package + "." + leaf
            relative_name = "src/carr_library/" + leaf + ".py"
            path = args.application_checkout / "carr-library" / relative_name
            raw = read(path)
            pin = APPLICATION_PINS[relative_name]
            require(hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == pin,
                    "The fixed CORE data-verification source changed.")
            module = types.ModuleType(name)
            module.__file__, module.__package__ = str(path), package
            sys.modules[name] = module
            setattr(shell, leaf, module)
            exec(compile(raw, str(path), "exec"), module.__dict__)
        yield sys.modules[names[-1]]
    finally:
        for name in reversed(names):
            sys.modules.pop(name, None)


def original_inputs(args, helper):
    raw = read(args.qualification_source / (PREFIX + "input-inspection.json"))
    require(hashlib.sha256(raw).hexdigest() == INSPECTION_SHA,
            "The exact original-observation composition changed.")
    report = decode(raw)
    require(report["schema"] == "resonance-translategemma12-input-provenance/1"
            and report["status"] == "PINNED_ORIGINAL_DATA_COMPOSITION"
            and report["model"] == helper.MODEL and report["native"] == helper.NATIVE
            and report["engine"] == ENGINE and report["protocol"] == PROTOCOL
            and report["revision"] == MODEL
            and report["full_model_sha256_verified"] is False
            and report["model_execution"] == "NOT_RUN" and report["native_execution"] == "NOT_RUN"
            and report["combined_new_inspection_execution"] == "NOT_RUN"
            and report["linguistic_quality"] == "NOT_REVIEWED",
            "The original data-only admission scope changed.")
    originals = {}
    for key, name in (("model_metadata", "model-metadata-observation.json"),
                      ("native_archive_observation", "native-input-observation.json")):
        origin = report["origins"][key]
        require(origin["path"] == name and origin["blob"] == SOURCE_PINS[PREFIX + name],
                "The original observation source identity changed.")
        path = args.qualification_source / (PREFIX + name)
        expected_row = {field: origin[field] for field in ("bytes", "sha256")}
        check_row(path, expected_row, empty=False)
        original_raw = read(path)
        require({"bytes": len(original_raw), "sha256": hashlib.sha256(original_raw).hexdigest()}
                == expected_row, "The complete original observation changed while reading.")
        originals[key] = decode(original_raw)
    metadata, old_native = originals["model_metadata"], originals["native_archive_observation"]
    require(metadata["schema"] == "resonance-translategemma-pinned-metadata/1"
            and metadata["status"] == "PASS_PUBLIC_METADATA_ONLY"
            and {key: metadata["model"][key] for key in helper.MODEL} == helper.MODEL
            and metadata["model"]["full_sha256_verified"] is False
            and metadata["model_execution"] == "NOT_RUN"
            and metadata["native_execution"] == "NOT_RUN"
            and metadata["full_weights_download"] == "NOT_RUN"
            and metadata["official_published_gguf"] is False
            and report["model_header"] == metadata["metadata"]
            and report["model_header"]["metadata_bytes"] == helper.METADATA_BYTES
            and report["model_header"]["metadata_sha256"] == helper.METADATA_SHA256
            and report["model_header"]["template"]["sha256"] == helper.TEMPLATE_SHA256,
            "The current community model metadata authority changed.")
    require(old_native["schema"] == "resonance-gemma4-input-inspection/1"
            and old_native["status"] == "PASS_METADATA_ONLY"
            and old_native["native"] == helper.NATIVE
            and report["native_inventory"] == old_native["native_inventory"],
            "The original complete native-only observation changed.")
    expected = {"bytes": helper.NATIVE["archive_bytes"],
                "sha256": helper.NATIVE["archive_sha256"]}
    check_row(args.native_archive, expected, empty=False)
    with args.native_archive.open("rb") as stream:
        native = helper.inspect_native(stream)
    require(native == report["native_inventory"] and native["file_count"] == 52
            and native["all_crc_checked"] is True and native["all_member_bytes_rechecked"] is True,
            "The entire official native ZIP differs from its original measurement.")
    require(row(args.native_archive) == expected, "The original native archive changed.")
    return report


def extract_native(archive_path, expected, output):
    require(not os.path.lexists(output), "Native extraction must use a new directory.")
    plain(output.parent, directory=True)
    before = row(archive_path)
    with zipfile.ZipFile(archive_path) as archive:
        check_archive(archive, expected)
        output.mkdir()
        for item in archive.infolist():
            path = output / relative(item.filename)
            path.parent.mkdir(parents=True, exist_ok=True)
            wanted = identity(expected[item.filename], empty=False)
            value, count = hashlib.sha256(), 0
            with archive.open(item) as incoming, path.open("xb") as target:
                while block := incoming.read(1024**2):
                    count += len(block)
                    require(count <= wanted["bytes"], "Native member exceeded its exact size.")
                    value.update(block)
                    target.write(block)
                target.flush()
                os.fsync(target.fileno())
            require(count == wanted["bytes"] and value.hexdigest() == wanted["sha256"],
                    "Native extraction changed the original bytes.")
    require(row(archive_path) == before
            and inventory(output) == {name: identity(value) for name, value in expected.items()},
            "Native archive or extracted files changed.")
    return before


def core_crt(args):
    """Return only verified CORE CRT bytes and their complete original notices."""
    root = args.core
    plain(root, directory=True)
    raw = read(root / "bundle-manifest.json")
    bundle = decode(raw)
    require(type(bundle) is dict and type(bundle.get("schema")) is int and bundle["schema"] == 1
            and bundle.get("target") == "Windows x64 / CPython 3.11"
            and bundle.get("bundled_python") is True
            and bundle.get("bundled_native_runtime") is True and type(bundle.get("files")) is dict,
            "The current CORE must contain its complete pinned native supplement.")
    with crt_verifier(args) as helper:
        supplement, outer_sha = helper._bundle_admission(root)
        require(supplement == root / "native-runtime"
                and outer_sha == hashlib.sha256(raw).hexdigest(),
                "The exact native supplement is missing or belongs to another CORE.")
        report = helper.verify_native_runtime(supplement)
        sources = {}
        for name in sorted(helper.DLLS):
            source = supplement / "bin" / name
            wanted = {"bytes": helper.DLLS[name][0], "sha256": helper.DLLS[name][1]}
            check_row(source, wanted, empty=False)
            sources["native/" + name] = {"source": source, **wanted}
        for name, expected in sorted(helper.HOST_DLLS.items()):
            source = root / "runtime" / name
            wanted = row(source)
            require(0 < wanted["bytes"] <= 4 * 1024**2 and wanted["sha256"] == expected
                    and bundle["files"].get("runtime/" + name) == expected,
                    "A selected original CPython CRT differs from its pinned CORE inventory.")
            helper._pe_x64_bytes(read(source, 4 * 1024**2))
            sources["native/" + name] = {"source": source, **wanted}
        require({PurePosixPath(name).name for name in sources} ==
                {"msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll"},
                "The exact four selected CORE CRT identities changed.")
        # Keep the whole original supplement, including all Microsoft notices,
        # manifests and fixed-source provenance. The duplicate DLL bytes in
        # notices are never added to a DLL search path.
        for name in sorted(helper.FILES | {helper.MANIFEST}):
            source = supplement / name
            sources["notices/core-crt/" + relative(name)] = {"source": source, **row(source)}
        require(helper._bundle_admission(root) == (supplement, outer_sha),
                "CORE supplement admission changed during packaging.")
    require(read(root / "bundle-manifest.json") == raw, "CORE inventory changed during packaging.")
    return sources, {"bundle_manifest_sha256": hashlib.sha256(raw).hexdigest(),
                     "supplement": report,
                     "files": {name: identity(value, empty=False) for name, value in sources.items()}}


def native_closure(runtime, parser, *, observation=None):
    """Check real imported names/ordinals against each shipped DLL export table."""
    require(observation is None or (type(observation) is dict and not observation),
            "Native dependency observation must be a fresh mapping.")
    observation = {} if observation is None else observation
    images, by_name = {}, {}
    observation.update({"schema": "resonance-translategemma12-native-dependency-inspection/1",
        "status": "INCOMPLETE", "images": images, "image_files": by_name,
        "all_image_tables_complete": False, "requirements": {},
        "allowed_system_dlls": sorted(WINDOWS_SYSTEM_DLLS),
        "unshipped_dlls": [], "unadmitted_dlls": [],
        "active_image": None, "active_requirement": None,
        "host_visual_studio": "NOT_USED", "native_execution": "NOT_RUN"})
    for path in sorted((runtime / "native").iterdir()):
        if path.suffix.casefold() not in (".dll", ".exe"):
            continue
        name = path.name.casefold()
        require(name not in by_name, "A native basename is ambiguous.")
        observation["active_image"] = name
        raw = read(path, 128 * 1024**2)
        images[name] = parser.PE(raw).report()
        by_name[name] = row(path)
    require("llama-server.exe" in images and len(images) <= 128, "The native image inventory is incomplete.")
    requirements = parser.requirement_map(images)
    unshipped = sorted(set(requirements) - set(images))
    observation.update({"all_image_tables_complete": True, "requirements": requirements,
        "unshipped_dlls": unshipped,
        "unadmitted_dlls": sorted(set(unshipped) - WINDOWS_SYSTEM_DLLS),
        "active_image": None})
    exports = {}
    for name, image in images.items():
        observation["active_image"] = name
        named, ordinal = {}, {}
        for value in image["exports"]:
            require(value["ordinal"] not in ordinal, "An exported ordinal is ambiguous.")
            ordinal[value["ordinal"]] = value
            for symbol in value["names"]:
                require(symbol not in named, "An exported name is ambiguous.")
                named[symbol] = value
        exports[name] = (named, ordinal)
    observation["active_image"] = None
    system = set()
    checked = set()

    def resolve(dll, symbol, ordinal=False, ancestry=()):
        dll = dll.casefold()
        observation["active_requirement"] = {"dll": dll, "symbol": symbol,
            "ordinal": ordinal, "forwarder_depth": len(ancestry)}
        require(len(ancestry) < 32, "Native forwarder depth exceeded its bound.")
        key = (dll, symbol, ordinal)
        require(key not in ancestry, "A native export forwarder cycle is not admitted.")
        if dll not in images:
            require(dll in WINDOWS_SYSTEM_DLLS, "A required native DLL is not shipped or admitted as Windows system.")
            system.add(dll)
            return
        mapping = exports[dll][1 if ordinal else 0]
        require(symbol in mapping, "A shipped DLL lacks a required exported name or ordinal.")
        value = mapping[symbol]
        if value["forwarder"] is not None:
            forwarder = value["forwarder"]
            require(type(forwarder) is str and "." in forwarder, "An export forwarder is invalid.")
            target, member = forwarder.rsplit(".", 1)
            target = target.casefold()
            if not target.endswith(".dll"):
                target += ".dll"
            if member.startswith("#"):
                require(re.fullmatch(r"#[0-9]{1,10}", member) is not None,
                        "An ordinal forwarder is invalid.")
                resolve(target, int(member[1:]), True, ancestry + (key,))
            else:
                resolve(target, member, False, ancestry + (key,))
        checked.add((dll, str(symbol), ordinal))

    for dll, wanted in requirements.items():
        for symbol in wanted["names"]:
            resolve(dll, symbol)
        for number in wanted["ordinals"]:
            resolve(dll, number, True)
    observation.update({"status": "PASS_SHIPPED_SYMBOLS", "active_requirement": None,
        "checked_shipped_symbols": len(checked), "windows_system_dlls": sorted(system)})
    return {"schema": "resonance-translategemma12-native-dependency-closure/1",
            "status": "PASS_SHIPPED_SYMBOLS",
            "images": images, "image_files": by_name, "requirements": requirements,
            "checked_shipped_symbols": len(checked), "windows_system_dlls": sorted(system),
            "system_symbol_resolution": "OS_CONTRACT; actual installed native run remains required",
            "host_visual_studio": "NOT_USED", "native_execution": "NOT_RUN"}

def retained_native_closure(runtime, parser, report_path):
    """Retain bounded PE tables and the exact active refusal before any model acquisition."""
    plain(report_path.parent, directory=True)
    require(not os.path.lexists(report_path), "Native dependency inspection must be new.")
    observation = {}
    try:
        return native_closure(runtime, parser, observation=observation)
    except BaseException as error:
        observation["status"] = "FAIL"
        observation["error_type"] = type(error).__name__
        raise
    finally:
        raw = encoded(observation)
        require(0 < len(raw) <= MAX_JSON, "Native dependency inspection exceeds its bound.")
        write(report_path, raw)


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
    require(re.fullmatch("[0-9a-f]{64}", lock_sha) is not None, "Invalid measured source-lock identity.")
    slot = "__TRANSLATEGEMMA12_SOURCE_LOCK_SHA256__"
    require(template.count(slot) == 1, "The measured source-lock slot is missing or repeated.")
    source = template.replace(slot, lock_sha)
    require("__TRANSLATEGEMMA12_" not in source, "A setup source slot remains unbound.")
    compile(source, "setup_translategemma_translation.py", "exec")
    return source.encode("utf-8")


def verify_kit(root):
    raw = read(root / KIT_MANIFEST)
    value = decode(raw)
    require(value["schema"] == "resonance-translategemma12-owner-kit/1"
            and value["engine"] == ENGINE and value["model_label"] == MODEL
            and value["protocol"] == PROTOCOL and value["endpoint"] == ENDPOINT
            and value["model_payload_included"] is False
            and value["owner_setup_downloads_fixed_model"] is True,
            "The exact small owner-kit identity differs.")
    expected = {relative(name): identity(item) for name, item in value["files"].items()}
    require(len(expected) == 12 and KIT_MANIFEST not in expected
            and all(not name.casefold().endswith((".gguf", ".safetensors", ".whl")) for name in expected),
            "The small owner-kit member set or weight boundary changed.")
    expected[KIT_MANIFEST] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    require(inventory(root) == expected, "The complete small owner-kit bytes changed.")
    return value, expected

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
    for name in ("qualification_source", "application_checkout", "native_archive", "core"):
        value = Path(getattr(args, name)).absolute()
        plain(value, directory=name != "native_archive")
        setattr(args, name, value.resolve(strict=True))
    require(sys.platform == "win32", "Package the exact Windows CORE supplement on Windows.")
    before_source = source_files(args)
    helper = pinned_module(args.qualification_source / (PREFIX + "translategemma_inputs.py"),
                           SOURCE_PINS[PREFIX + "translategemma_inputs.py"], "_translategemma12_packaging_inputs")
    parser = pinned_module(args.qualification_source / (PREFIX + "inspect_native_pe.py"),
                           SOURCE_PINS[PREFIX + "inspect_native_pe.py"], "_translategemma12_packaging_pe")
    original = original_inputs(args, helper)
    crt_sources, crt_before = core_crt(args)
    plain(args.output.parent, directory=True)
    require(not os.path.lexists(args.output), "Owner output must be new.")
    estimate = original["native_inventory"]["expanded_bytes"] + sum(
        item["bytes"] for item in crt_sources.values()) + 4 * 1024**2
    needed = 6 * estimate + 512 * 1024**2
    free = shutil.disk_usage(args.output.parent).free
    require(0 < estimate <= MAX_EXPANDED and free >= needed,
            "Measured Windows packaging space is insufficient before extraction.")
    args.output.mkdir()
    runtime = args.output / "runtime"
    runtime.mkdir()
    extract_native(args.native_archive, original["native_inventory"]["files"], runtime / "native")
    for name, selected in crt_sources.items():
        target = runtime / relative(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        copy_exact(selected["source"], target, selected)
    for name in ("worker.py", "translategemma_core.py"):
        source = args.qualification_source / (PREFIX + name)
        copy_exact(source, runtime / name, row(source))
    for name in ("MODEL-LICENSE.html", "MODEL-CARD.md", "RUNTIME-LICENSE.txt"):
        source = args.qualification_source / (SUPPORT + name)
        target = runtime / "notices" / name
        target.parent.mkdir(exist_ok=True)
        copy_exact(source, target, row(source))
    for name in sorted(APPLICATION_PINS):
        if name.startswith("packaging/runtime-notices/"):
            source = args.application_checkout / "carr-library" / name
            target = runtime / "notices/cpython" / PurePosixPath(name).name
            target.parent.mkdir(parents=True, exist_ok=True)
            copy_exact(source, target, row(source))
    inspection = args.qualification_source / (PREFIX + "input-inspection.json")
    copy_exact(inspection, runtime / "notices/input-inspection.json", row(inspection))
    dependency = retained_native_closure(runtime, parser,
        args.receipt.parent / "native-dependency-inspection.json")
    write(runtime / "notices/native-dependency-closure.json", encoded(dependency))
    runtime_files = inventory(runtime)
    require("manifest.json" not in runtime_files
            and all(name in {"worker.py", "translategemma_core.py"} or name.startswith(("native/", "notices/"))
                    for name in runtime_files)
            and not any(name.lower().endswith((".gguf", ".safetensors", ".whl")) for name in runtime_files),
            "The small runtime contains a foreign root, manifest or model payload.")
    archive_path = args.output / RUNTIME_ARCHIVE
    archive_row = make_archive(runtime, runtime_files, archive_path)
    kit = args.output / "kit"
    support = kit / "tools/translategemma12-setup"
    support.mkdir(parents=True)
    components = {"schema": "resonance-translategemma12-runtime-components/1",
        "native": helper.NATIVE, "native_original_files": original["native_inventory"],
        "core_crt": crt_before, "dependency_closure": dependency,
        "notices": {name: item for name, item in runtime_files.items() if name.startswith("notices/")},
        "model_payload": "NOT_INCLUDED; actual owner Setup downloads the one pinned mradermacher community GGUF",
        "native_execution_and_linguistic_quality": "NOT_RUN"}
    write(support / "RUNTIME_COMPONENTS.json", encoded(components))
    notice_sources = {name: args.qualification_source / (SUPPORT + name)
                      for name in ("MODEL-LICENSE.html", "MODEL-CARD.md", "RUNTIME-LICENSE.txt")}
    notice_sources["RUNTIME_COMPONENTS.json"] = support / "RUNTIME_COMPONENTS.json"
    notice_rows = {name: row(path) for name, path in notice_sources.items()}
    input_source = args.qualification_source / (PREFIX + "translategemma_inputs.py")
    lock = {"schema": "resonance-translategemma12-owner-source/1", "engine": ENGINE,
        "protocol": PROTOCOL, "revision": MODEL, "model": helper.MODEL, "native": helper.NATIVE,
        "recipe": RECIPE, "input_helper": row(input_source),
        "runtime": {"archive": archive_row, "files": runtime_files, "python": "3.11.18"},
        "notices": notice_rows, "gguf_header": original["model_header"],
        "provenance": {"application_commit": APP, "application_tree": TREE,
            "qualification_commit": args.qualification_commit, "source_files": before_source,
            "input_observation_provenance": row(inspection), "original_native_archive": row(args.native_archive),
            "original_model_repository": helper.MODEL["repository"],
            "original_model_revision": helper.MODEL["revision"],
            "model_provenance": original["provenance"],
            "input_observation_origins": original["origins"],
            "native_dependency_closure": row(runtime / "notices/native-dependency-closure.json"),
            "core_crt": crt_before,
            "installed_native_acceptance": "PENDING", "linguistic_quality": "NOT_REVIEWED"}}
    lock_raw = encoded(lock)
    lock_sha = hashlib.sha256(lock_raw).hexdigest()
    write(support / "source-lock.json", lock_raw)
    template = read(args.qualification_source / (SUPPORT + "setup_translategemma_translation.py.in")).decode("utf-8")
    setup_raw = render_setup(template, lock_sha)
    write(support / "setup_translategemma_translation.py", setup_raw)
    copy_exact(input_source, support / "translategemma_inputs.py", row(input_source))
    copy_exact(archive_path, support / RUNTIME_ARCHIVE, archive_row)
    for name in ("translategemma12-owner.ps1", "SetupTranslateGemma12.cmd", "StartTranslateGemma12.cmd"):
        source = args.qualification_source / SUPPORT / name
        copy_exact(source, kit / name, row(source))
    guide = args.qualification_source / (SUPPORT + "START_UK_EN.txt")
    copy_exact(guide, kit / "START_UK_EN.txt", row(guide))
    for name, source in notice_sources.items():
        if source != support / name:
            copy_exact(source, support / name, notice_rows[name])
    files = inventory(kit)
    require(len(files) == 12, "The small owner kit must contain exactly twelve inputs.")
    write(kit / KIT_MANIFEST, encoded({
        "schema": "resonance-translategemma12-owner-kit/1", "engine": ENGINE, "model_label": MODEL,
        "model": helper.MODEL, "native": helper.NATIVE, "protocol": PROTOCOL, "endpoint": ENDPOINT,
        "application_commit": APP, "application_tree": TREE, "source_lock_sha256": lock_sha,
        "files": files, "model_payload_included": False, "owner_setup_downloads_fixed_model": True,
        "model_download_bytes": helper.MODEL["bytes"], "native64": "PENDING",
        "linguistic_quality": "NOT_REVIEWED", "private_owner_use": True}))
    _, expected = verify_kit(kit)
    final_archive = args.output / "Resonance-TranslateGemma12-Translation-Kit.zip"
    final_row = make_archive(kit, expected, final_archive)
    extracted = args.output / "extracted-kit"
    require(extract_kit(final_archive, expected, extracted) == final_row,
            "The complete delivered ZIP changed during extraction.")
    _, crt_after = core_crt(args)
    require(source_files(args) == before_source and original_inputs(args, helper) == original
            and crt_after == crt_before and inventory(runtime) == runtime_files
            and verify_kit(kit)[1] == expected and verify_kit(extracted)[1] == expected,
            "Source, original native inputs, CORE CRT or complete owner kit changed.")
    return {"status": "KIT_READY_FOR_INSTALLED_QUALIFICATION",
        "application": {"commit": APP, "tree": TREE}, "qualification_commit": args.qualification_commit,
        "source_before": before_source, "source_after": before_source,
        "input_observation_provenance": row(inspection), "core_crt": crt_before,
        "native_dependency_closure": dependency,
        "archive": {"path": str(final_archive), **final_row, "members": expected,
                    "member_count": len(expected), "all_member_bytes_rechecked": True},
        "extracted": {"root": str(extracted), "files": expected, "all_member_bytes_rechecked": True},
        "runtime": {"archive": archive_row, "files": runtime_files,
                    "expanded_bytes": sum(item["bytes"] for item in runtime_files.values())},
        "capacity": {"actual_free_bytes": free, "required_free_bytes": needed},
        "source_lock_sha256": lock_sha, "setup_sha256": hashlib.sha256(setup_raw).hexdigest(),
        "model_payload_included": False, "original_inputs_unchanged": True,
        "native_setup_start_and_quality": "NOT_RUN"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qualification-source", "application-checkout", "native-archive", "core", "output", "receipt"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    args.output, args.receipt = args.output.absolute(), args.receipt.absolute()
    require(not os.path.lexists(args.receipt), "Packaging receipt must be new.")
    result = {"schema": "resonance-translategemma12-owner-kit-build/1", "status": "FAIL"}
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
