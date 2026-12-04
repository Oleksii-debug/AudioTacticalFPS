"""Build the separately owned MADLAD7 v2 Windows CPU kit from exact local data.

The complete four original wheels are CRC/RECORD/dependency audited and copied
with original readable notices. Five pinned stdlib/runtime source files,
metadata and the reviewed persistent Setup are sealed into one small ZIP.
No model download, target-site installation, DLL load, import of CT2/NumPy/
SentencePiece, inference or application-provider mutation occurs here.
Delivered Setup downloads the five immutable model files once; Start retains
that persistent admitted payload rather than copying its model.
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
import types
import zipfile

APP = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
APPLICATION = {"commit": APP, "tree": TREE, "wheel_bytes": 2737463,
    "wheel_sha256": "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46"}
ENGINE = "madlad7-ct2-cpu-v2"
PROTOCOL = "madlad7b-ct2-translation/2"
MODEL = "madlad7b-mt-bt-int8_float32-3a41f00-translation-v1"
PROFILE_ID = "madlad7-local-v2"
PROFILE_NAME = "Local MADLAD7 translation v2"
ENDPOINT = "http://127.0.0.1:18093"
PORT = 18093
CORE_SHA256 = "ced48052532214f63c62468261cd9dd0ebd64b62038fecb74ead1feb094fb508"
RECIPE_SHA256 = "9b87f6a61af2d572090c4f58a5035e72f5c4b054aef8afbd7e39d8a216352efb"
MAX_JSON = 16 * 1024**2
MAX_EXPANDED = 256 * 1024**2
MAX_FILES = 1024
MAX_PATHS = 4096
MAX_ARCHIVE = 256 * 1024**2
KIT_MANIFEST = "madlad7-v2-kit.json"
KIT_ARCHIVE = "Resonance-MADLAD7-V2-Owner-Kit.zip"
OWNER_GUIDE = "MADLAD7_V2_OWNER_SETUP.txt"
PREFIX = "scripts/qualification/madlad7_v2/"
SUPPORT = "packaging/madlad7-v2-setup/"
DELIVERED_SUPPORT = "tools/madlad7-v2-setup/"
SOURCE_SCHEMA = "resonance-madlad7-v2-owner-source/2"
REPOSITORY = 'Nextcloud-AI/madlad400-7b-mt-bt-ct2-int8_float32'
REVISION = '3a41f00d28a9018ca7106a47c5bb789f1b237718'
METADATA = {'bytes': 20572,
    'sha256': 'bb805950200114d3c03d3ad2d9bd08c176ba60e1b52298becfbb92eafd33b25a'}
MODEL_FILES = {
    "README.md": {
        "bytes": 10733,
        "sha256": "18c6b0586b759b10129e93bed4e4f7f8099aa983082d4b5875d5063b5c3aef62"
    },
    "config.json": {
        "bytes": 224,
        "sha256": "90fb54962455a4e0a0bc7235c0f063d7e46d9c1a1ae003af8059809abd6aeece"
    },
    "model.bin": {
        "bytes": 8312279065,
        "sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5"
    },
    "shared_vocabulary.json": {
        "bytes": 5477099,
        "sha256": "c327551ce3ca6efc7b437e11a267f79979893332dda8a1d146e2c950815193f8"
    },
    "spiece.model": {
        "bytes": 4427844,
        "sha256": "ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c"
    }
}
WHEELS = [
    {
        "name": "pyyaml",
        "version": "6.0.4",
        "filename": "pyyaml-6.0.4-cp311-cp311-win_amd64.whl",
        "bytes": 161819,
        "sha256": "0db75f402e99c25239003a499c214a61947b4ef5312af34711d4c63e5c179318",
        "url": "https://files.pythonhosted.org/packages/7f/c6/ffe94f3159f3543b1ea1702519e1e0a74a67f3a255c286c1f00d51780b82/pyyaml-6.0.4-cp311-cp311-win_amd64.whl"
    },
    {
        "name": "ctranslate2",
        "version": "4.9.1",
        "filename": "ctranslate2-4.9.1-cp311-cp311-win_amd64.whl",
        "bytes": 23103840,
        "sha256": "29b882c2b3e30e1a93b06b551263d8e469770ae9d6b1d02d9d5c2a998b304873",
        "url": "https://files.pythonhosted.org/packages/56/0b/ff6c26d55f0a2d7ded8be4b9d183952d7568be94240a3227df00c9fed453/ctranslate2-4.9.1-cp311-cp311-win_amd64.whl"
    },
    {
        "name": "numpy",
        "version": "2.4.6",
        "filename": "numpy-2.4.6-cp311-cp311-win_amd64.whl",
        "bytes": 12608406,
        "sha256": "1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147",
        "url": "https://files.pythonhosted.org/packages/c5/31/7fc6239c12bce7e931463251cca4426c465e1876ba3cc785402ef4dd8f4e/numpy-2.4.6-cp311-cp311-win_amd64.whl"
    },
    {
        "name": "sentencepiece",
        "version": "0.2.3",
        "filename": "sentencepiece-0.2.3-cp311-cp311-win_amd64.whl",
        "bytes": 1653925,
        "sha256": "a01e76cf49a0c1abc527c4e5fd6d3a87a3139a1d3ad2d5761567179a70805cce",
        "url": "https://files.pythonhosted.org/packages/c1/ed/8c25ed68a0e9380813f880b0bc3d986f232191e0989d035253c8deb8cfbf/sentencepiece-0.2.3-cp311-cp311-win_amd64.whl"
    }
]
VERSIONS = {row["name"]: row["version"] for row in WHEELS}
RUNTIME = {"ctranslate2": "4.9.1", "sentencepiece": "0.2.3",
           "device": "cpu", "compute_type": "int8_float32",
           "intra_threads": 2, "inter_threads": 1}
MODEL_INPUT = {'repository': REPOSITORY, 'revision': REVISION, 'files': MODEL_FILES}
RECIPE = {
    'id': 'madlad7b-bt-sentence-beam4-dual-score-v2',
    'segmentation': 'sentence-first-existing-generic-boundaries-v2',
    'segment_characters': 200, 'segment_input_tokens': 256,
    'reverse_input_tokens': 1024, 'beam_size': 4, 'num_hypotheses': 4,
    'max_input_length': 0, 'return_end_token': True, 'return_scores': True,
    'max_decoding_length': 'min(768,max(64,3*segment_input_tokens))',
    'forward_weight': 0.5, 'reverse_weight': 0.5,
    'normalization': 'mean native per-token log-probabilities including one EOS',
    'tie_break': 'first original native candidate index', 'scoring_batch_size': 1,
    'aggregate_selected_output_tokens': 4096, 'sampling': False, 'output_repair': False,
}
RUNTIME_SOURCES = {
    "worker.py": PREFIX + "madlad7_v2_owner_worker.py",
    "madlad7_v2_core.py": PREFIX + "madlad7_v2_core.py",
    "madlad7_v2_backend.py": PREFIX + "madlad7_v2_backend.py",
    "madlad7_owner_runtime.py": PREFIX + "madlad7_owner_runtime.py",
    "wheel_admission.py": PREFIX + "wheel_admission.py",
}
SOURCE_NOTICES = (
    "MODEL-CARD.md", "MODEL-LICENSE.txt", "CTRANSLATE2-LICENSE.txt",
    "SENTENCEPIECE-LICENSE.txt", "SENTENCEPIECE-DARTS-LICENSE.txt",
    "SENTENCEPIECE-LIBSAIS-LICENSE.txt",
)
LAUNCHERS = ("madlad7-v2-owner.ps1", "SetupMadlad7V2.cmd", "StartMadlad7V2.cmd")
WHEEL_NOTICE_COUNT = 21
NOTICE_COUNT = len(SOURCE_NOTICES) + WHEEL_NOTICE_COUNT + 1
# Four commands/guide, source lock, metadata, rendered Setup, five runtime
# sources, four whole wheel archives and all 28 flat original/generated notices.
KIT_INPUT_COUNT = len(LAUNCHERS) + 1 + 3 + len(RUNTIME_SOURCES) + len(WHEELS) + NOTICE_COUNT

SOURCE_PINS = {
    "packaging/madlad7-v2-setup/setup_madlad7_translation.py.in": "19e126b2f22bb54ed7917ae993213ffc5e316c3e",
    "packaging/madlad7-v2-setup/MADLAD7_V2_OWNER_SETUP.txt": "39758ef0dc2b0f8991f8347627a9add281e98a64",
    "packaging/madlad7-v2-setup/madlad7-v2-owner.ps1": "5c3c0212928297de9bc11828ad8516da2da113a8",
    "packaging/madlad7-v2-setup/SetupMadlad7V2.cmd": "439c0b06fe0c53dcc279e88f6a08d7252371fa84",
    "packaging/madlad7-v2-setup/StartMadlad7V2.cmd": "5e46358f981eab6dd15a10aec580c1e66de61fcd",
    "packaging/madlad7-v2-setup/MODEL-CARD.md": "9026a1887ab01cd37b6f59a415b51774fd909c94",
    "packaging/madlad7-v2-setup/MODEL-LICENSE.txt": "d645695673349e3947e8e5ae42332d0ac3164cd7",
    "packaging/madlad7-v2-setup/CTRANSLATE2-LICENSE.txt": "aaa6a320e1facba1a794fdfe084ded21ee350c9b",
    "packaging/madlad7-v2-setup/SENTENCEPIECE-LICENSE.txt": "d645695673349e3947e8e5ae42332d0ac3164cd7",
    "packaging/madlad7-v2-setup/SENTENCEPIECE-DARTS-LICENSE.txt": "28203b3b2d937ad240a79425d6ffe15001d2a298",
    "packaging/madlad7-v2-setup/SENTENCEPIECE-LIBSAIS-LICENSE.txt": "efb04af9daa8b1a7c8ad0afe1024f322e0825a9c",
    "scripts/qualification/madlad7_v2/madlad7_v2_owner_worker.py": "49c55ac30ecb49b1d3cae4215251fea8613ad24b",
    "scripts/qualification/madlad7_v2/madlad7_v2_core.py": "981f25b24890e91667d4529238a0a0dfc14e5276",
    "scripts/qualification/madlad7_v2/madlad7_v2_backend.py": "49558d4678f3c14fbea9b944dd8f43453fed1e19",
    "scripts/qualification/madlad7_v2/madlad7_owner_runtime.py": "7a0c68559d8e95500475b44d8f812d83e041c2ac",
    "scripts/qualification/madlad7_v2/wheel_admission.py": "ac847a4319d2a62d86cfa328c3ef0ff1c9e25245",
    "scripts/qualification/madlad7_v2/runtime-inputs.json": "f3e3c2d96c4c6c13d5795e34ec3a83dbbdc55835",
    "scripts/qualification/madlad7_v2/original-wheel-notices.json": "2ef32ad94a52d684e2736b2cde6dafd949520234",
    "scripts/qualification/madlad7_v2/runtime-notice-origins.json": "8f6af4f83b6d760e9ecc0de7160657fca7109dc4"
}
APPLICATION_PINS = {
    "packaging/install_windows.py": "d1d9314fd78cec4ece69398949018e8b79977ca9",
    "src/carr_library/installation_lease.py": "0114cc74398d3846d64babf8eb8cf3996b46e99d",
    "src/carr_library/assistant/translation_state.py": "488c9c23209933b86d266e0548064cbf8171cb5e",
    "src/carr_library/audio/capture_process.py": "f55ee680c0d1e0924f030c60e1532dcd14670da6",
    "src/carr_library/audio/jobs.py": "caf17087c45921044c027f4c232c02c8b8845299",
    "src/carr_library/audio/model_manifest.py": "8b4a3a7f9a3645a37730f9c6a285718e825045cd",
    "src/carr_library/file_publication.py": "9bdc1b301d6c1d71126a9db1db6730e97e7a4dc8",
    "src/carr_library/providers.py": "ab2cc125e3d75efc2b857ae85a367c15f443d416",
    "src/carr_library/native_runtime.py": "ae95261fc5d49c6df6deb3e5ca8575ee9de8beaa",
    "src/carr_library/native_file_metadata.py": "148a20112a70b0543d14782061c83a9426246a18"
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
    require(here == (source / "packaging/build_madlad7_v2_owner_kit.py").resolve(strict=True)
            and read(here) == git(source.parent, "show",
                args.qualification_commit + ":carr-library/packaging/build_madlad7_v2_owner_kit.py"),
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


def original_inputs(args, helper, core):
    owner = {"engine": ENGINE, "protocol": PROTOCOL, "profile_id": PROFILE_ID,
        "profile_name": PROFILE_NAME, "model_alias": MODEL, "port": PORT,
        "core_sha256": CORE_SHA256, "recipe_sha256": RECIPE_SHA256}
    require(helper.owner_identity() == owner
            and helper.APPLICATION_COMMIT == APP and helper.APPLICATION_TREE == TREE
            and helper.APPLICATION_WHEEL_BYTES == APPLICATION["wheel_bytes"]
            and helper.APPLICATION_WHEEL_SHA256 == APPLICATION["wheel_sha256"]
            and helper.MODEL_FILES == MODEL_FILES and helper.WHEELS == WHEELS
            and helper.RUNTIME == RUNTIME and helper.REPOSITORY == REPOSITORY
            and helper.REVISION == REVISION
            and helper.METADATA_BYTES == METADATA["bytes"]
            and helper.METADATA_SHA256 == METADATA["sha256"],
            "The exact installed-runtime helper identity differs.")
    canonical = json.dumps(core.RECIPE, ensure_ascii=True, sort_keys=True,
                           separators=(",", ":"), allow_nan=False).encode("ascii")
    require(core.RECIPE == RECIPE and core.ENGINE == ENGINE and core.PROTOCOL == PROTOCOL
            and core.MODEL_ALIAS == MODEL and core.PROFILE_ID == PROFILE_ID
            and core.PROFILE_NAME == PROFILE_NAME
            and hashlib.sha256(canonical).hexdigest() == RECIPE_SHA256,
            "The exact v2 inference recipe differs.")
    metadata_path = args.qualification_source / (PREFIX + "runtime-inputs.json")
    check_row(metadata_path, METADATA, empty=False)
    metadata = decode(read(metadata_path))
    require(metadata["schema"] == "resonance-madlad7-metadata/1"
            and metadata["status"] == "IMMUTABLE_METADATA_ADMITTED_NO_MODEL_EXECUTION"
            and metadata["repository"] == REPOSITORY and metadata["revision"] == REVISION
            and metadata["input_contract"]["files"] == MODEL_FILES
            and metadata["input_contract"]["license"] == "Apache-2.0"
            and metadata["model_tensor_bytes_downloaded"] == 0
            and metadata["model_import"] == metadata["tokenizer_import"] == metadata["inference"] == "NOT_RUN",
            "The complete original metadata observation differs.")
    card_path = args.qualification_source / (SUPPORT + "MODEL-CARD.md")
    require(read(card_path) == metadata["original_model_card_utf8"].encode("utf-8"),
            "The complete original conversion card changed.")
    check_row(card_path, MODEL_FILES["README.md"], empty=False)
    notices_path = args.qualification_source / (PREFIX + "original-wheel-notices.json")
    notices = decode(read(notices_path))
    require(notices["schema"] == "resonance-madlad7-original-wheel-notice-member-inventory/1"
            and notices["status"] == "DATA_EXTRACTION_FROM_RETAINED_ACTUAL_AUDIT"
            and len(notices["wheels"]) == len(WHEELS) == 4,
            "The complete measured wheel-notice inventory is required.")
    origins_path = args.qualification_source / (PREFIX + "runtime-notice-origins.json")
    origins = decode(read(origins_path))
    require(origins["schema"] == "resonance-madlad7-owner-notice-provenance/1"
            and origins["status"] == "EXACT_PUBLIC_TEXT_SOURCES_RETAINED"
            and origins["model"]["repository"] == metadata["upstream"]["repository"]
            and origins["model"]["revision"] == metadata["upstream"]["revision"]
            and origins["model"]["conversion_repository"] == REPOSITORY
            and origins["model"]["conversion_revision"] == REVISION
            and identity(origins["model"]["model_card"], empty=False) == row(card_path)
            and identity(origins["wheel_notice_inventory"], empty=False) == row(notices_path),
            "The original source-notice provenance differs.")
    for item in origins["official_sources"]:
        require(item["delivered"] in SOURCE_NOTICES
                and item["blob"] == SOURCE_PINS[SUPPORT + item["delivered"]],
                "An official notice is not source pinned.")
        check_row(args.qualification_source / (SUPPORT + item["delivered"]), item, empty=False)
    require(len(origins["official_sources"]) == 4
            and len({item["delivered"] for item in origins["official_sources"]}) == 4,
            "Complete original CT2 and SentencePiece notices are required.")
    return {"model_metadata": metadata, "model": MODEL_INPUT,
        "metadata": row(metadata_path), "notice_inventory": notices,
        "notice_inventory_source": row(notices_path), "notice_origins": origins,
        "notice_origins_source": row(origins_path)}


def audit_inputs(wheels, helper, original):
    plain(wheels, directory=True)
    expected_archives = {item["filename"]: identity(item, empty=False) for item in WHEELS}
    require({item.name for item in wheels.iterdir()} == set(expected_archives),
            "The four original wheel archives must be the complete input directory.")
    for name, item in expected_archives.items():
        check_row(wheels / name, item, empty=False)
    _, target, audit = helper.audited_wheels(wheels, "3.11.18")
    require(audit["status"] == "PASS" and audit["dependency_closure"]["status"] == "PASS"
            and audit["dependency_closure"]["python_version"] == "3.11.18"
            and audit["dependency_closure"]["optional_or_host_dependencies_used"] is False,
            "The complete original wheel dependency audit did not pass.")
    observed = {item["filename"]: item for item in audit["wheels"]}
    declared = original["notice_inventory"]["wheels"]
    require(len(observed) == len(declared) == 4
            and {item["filename"] for item in declared} == set(expected_archives),
            "The original wheel and notice inventories disagree.")
    total = 0
    for item in declared:
        actual = observed[item["filename"]]
        require(all(item[key] == actual[key] for key in ("name", "version", "sha256")),
                "The original notice wheel identity differs.")
        named = {name for name in actual["files"]
                 if re.search(r"(?:license|copying|notice)", PurePosixPath(name).name, re.I)}
        require(named == set(item["notice_named_members"]),
                "A complete wheel notice member was omitted or added.")
        total += len(named)
        for name, value in item["notice_named_members"].items():
            require(actual["files"].get(name) == identity(value, empty=False),
                    "The original wheel notice bytes differ.")
        for name, value in item["owning_dist_info_members"].items():
            require(actual["files"].get(name) == identity(value, empty=False),
                    "The original owning distribution metadata differs.")
    require(total == WHEEL_NOTICE_COUNT, "The complete original wheel notice count changed.")
    return expected_archives, audit, target


def copy_wheel_notices(wheels, original, support):
    result = {}
    for item in sorted(original["notice_inventory"]["wheels"], key=lambda value: value["name"]):
        archive_path = wheels / item["filename"]
        before = row(archive_path)
        with zipfile.ZipFile(archive_path) as archive:
            for number, (member, wanted) in enumerate(sorted(item["notice_named_members"].items()), 1):
                member = relative(member)
                wanted = identity(wanted, empty=False)
                require(wanted["bytes"] <= 2 * 1024**2, "An original notice exceeds its text bound.")
                info = archive.getinfo(member)
                require(info.orig_filename == info.filename == member
                        and info.file_size == wanted["bytes"], "A raw notice member name or size differs.")
                with archive.open(info) as stream:
                    raw = stream.read(wanted["bytes"] + 1)
                require(len(raw) == wanted["bytes"]
                        and hashlib.sha256(raw).hexdigest() == wanted["sha256"],
                        "The complete original notice bytes differ.")
                name = relative("WHEEL-" + item["name"] + "-" + str(number).zfill(2) + ".txt")
                require(name not in result, "Duplicate readable wheel notice name.")
                write(support / name, raw)
                check_row(support / name, wanted, empty=False)
                result[name] = {"wheel": item["filename"], "member": member, **wanted}
        require(row(archive_path) == before, "An original wheel changed during notice retention.")
    require(len(result) == WHEEL_NOTICE_COUNT, "The complete readable wheel notices were not retained.")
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
        require(item.orig_filename == item.filename and not item.is_dir() and not item.flag_bits & 1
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
    slot = "__MADLAD7_V2_SOURCE_LOCK_SHA256__"
    require(template.count(slot) == 1, "The measured source-lock slot is missing or repeated.")
    source = template.replace(slot, lock_sha)
    require("__MADLAD7_V2_" not in source, "A setup source slot remains unbound.")
    compile(source, "setup_madlad7_translation.py", "exec")
    return source.encode("utf-8")


def verify_kit(root):
    raw = read(root / KIT_MANIFEST)
    value = decode(raw)
    require(value["schema"] == "resonance-madlad7-v2-owner-kit/2"
            and value["engine"] == ENGINE and value["model_label"] == MODEL
            and value["protocol"] == PROTOCOL and value["endpoint"] == ENDPOINT
            and value["profile_id"] == PROFILE_ID and value["profile_name"] == PROFILE_NAME
            and value["application"] == APPLICATION
            and value["model"] == MODEL_INPUT and value["recipe_sha256"] == RECIPE_SHA256
            and value["core_sha256"] == CORE_SHA256
            and value["model_payload_included"] is False
            and value["owner_setup_downloads_fixed_model"] is True
            and value["model_download_bytes"] == sum(item["bytes"] for item in MODEL_FILES.values())
            and value["native_setup_start"] == "PENDING"
            and value["linguistic_quality"] == "NOT_REVIEWED",
            "The exact small owner-kit identity or unexecuted scope differs.")
    support = root / DELIVERED_SUPPORT
    lock_raw = read(support / "source-lock.json")
    lock_sha = hashlib.sha256(lock_raw).hexdigest()
    require(value["source_lock_sha256"] == lock_sha, "The complete source lock changed.")
    lock = decode(lock_raw)
    fixed = {"schema": SOURCE_SCHEMA, "engine": ENGINE, "protocol": PROTOCOL,
        "revision": MODEL, "profile_id": PROFILE_ID, "profile_name": PROFILE_NAME,
        "port": PORT, "model": MODEL_INPUT, "recipe": RECIPE,
        "recipe_sha256": RECIPE_SHA256, "core_sha256": CORE_SHA256,
        "wheels": WHEELS, "metadata": METADATA, "application": APPLICATION}
    require(type(lock) is dict and set(lock) == set(fixed) | {"runtime", "notices", "provenance"}
            and all(lock[key] == expected for key, expected in fixed.items()),
            "The owner source lock does not match the fixed installed route.")
    canonical = json.dumps(lock["recipe"], ensure_ascii=True, sort_keys=True,
                           separators=(",", ":"), allow_nan=False).encode("ascii")
    require(hashlib.sha256(canonical).hexdigest() == RECIPE_SHA256,
            "The canonical v2 recipe changed.")
    runtime = lock["runtime"]
    require(type(runtime) is dict and set(runtime) == {"python", "files"}
            and runtime["python"] == "3.11.18" and set(runtime["files"]) == set(RUNTIME_SOURCES),
            "The complete five-source installed runtime is required.")
    for name, source_path in RUNTIME_SOURCES.items():
        source = read(support / "runtime" / name)
        require(hashlib.sha1(b"blob " + str(len(source)).encode("ascii") + b"\0" + source).hexdigest()
                == SOURCE_PINS[source_path]
                and identity(runtime["files"][name], empty=False)
                == {"bytes": len(source), "sha256": hashlib.sha256(source).hexdigest()},
                "A delivered runtime source changed.")
    require(runtime["files"]["madlad7_v2_core.py"]["sha256"] == CORE_SHA256,
            "The delivered inference core differs.")
    check_row(support / "runtime-inputs.json", METADATA, empty=False)
    notices = lock["notices"]
    require(type(notices) is dict and len(notices) == NOTICE_COUNT <= 32
            and set(SOURCE_NOTICES) | {"RUNTIME_COMPONENTS.json"} <= set(notices)
            and len({name.casefold() for name in notices}) == len(notices),
            "The complete readable notice inventory differs.")
    for name, item in notices.items():
        require("/" not in relative(name), "Readable notices must stay flat.")
        check_row(support / name, item, empty=False)
    for name in SOURCE_NOTICES:
        source = read(support / name)
        require(hashlib.sha1(b"blob " + str(len(source)).encode("ascii") + b"\0" + source).hexdigest()
                == SOURCE_PINS[SUPPORT + name], "An original source notice changed.")
    components = decode(read(support / "RUNTIME_COMPONENTS.json"))
    require(components["schema"] == "resonance-madlad7-v2-runtime-components/2"
            and components["application"] == APPLICATION
            and components["model"] == MODEL_INPUT and components["wheels"] == WHEELS
            and components["model_payload_included"] is False
            and components["model_import"] == components["runtime_import"] == components["inference"] == "NOT_RUN"
            and components["wheel_audit"]["status"] == "PASS"
            and components["wheel_audit"]["dependency_closure"]["status"] == "PASS"
            and len(components["wheel_notices"]) == WHEEL_NOTICE_COUNT
            and set(notices) == set(SOURCE_NOTICES) | set(components["wheel_notices"]) | {"RUNTIME_COMPONENTS.json"}
            and all(identity(item, empty=False) == notices[name]
                    for name, item in components["wheel_notices"].items()),
            "The original wheel/notice provenance or data-only scope differs.")
    provenance = lock["provenance"]
    require(type(provenance) is dict and provenance["application_commit"] == APP
            and provenance["application_tree"] == TREE
            and re.fullmatch("[0-9a-f]{40}", provenance["qualification_commit"]) is not None
            and provenance["installed_native_acceptance"] == "PENDING"
            and provenance["linguistic_quality"] == "NOT_REVIEWED",
            "The exact source authority or pending acceptance scope differs.")
    pins = {"qualification/" + name: blob for name, blob in SOURCE_PINS.items()}
    pins.update({"application/" + name: blob for name, blob in APPLICATION_PINS.items()})
    require(set(provenance["source_files"]) == set(pins)
            and all(provenance["source_files"][name]["blob"] == blob for name, blob in pins.items()),
            "The complete source provenance inventory differs.")
    setup = read(support / "setup_madlad7_translation.py").decode("utf-8")
    assignment = "LOCK_SHA256 = '" + lock_sha + "'"
    require(setup.count(assignment) == 1, "The rendered source-lock assignment differs.")
    original_setup = setup.replace(assignment, "LOCK_SHA256 = '__MADLAD7_V2_SOURCE_LOCK_SHA256__'")
    require(hashlib.sha1(b"blob " + str(len(original_setup.encode("utf-8"))).encode("ascii")
                        + b"\0" + original_setup.encode("utf-8")).hexdigest()
            == SOURCE_PINS[SUPPORT + "setup_madlad7_translation.py.in"],
            "The rendered Setup differs outside its one measured source-lock slot.")
    compile(setup, "setup_madlad7_translation.py", "exec")
    for name in (*LAUNCHERS, OWNER_GUIDE):
        source = read(root / name)
        require(hashlib.sha1(b"blob " + str(len(source)).encode("ascii") + b"\0" + source).hexdigest()
                == SOURCE_PINS[SUPPORT + name], "A launcher or owner guide changed.")
    expected = {name: row(root / name) for name in (*LAUNCHERS, OWNER_GUIDE)}
    expected[DELIVERED_SUPPORT + "source-lock.json"] = row(support / "source-lock.json")
    expected[DELIVERED_SUPPORT + "runtime-inputs.json"] = METADATA
    expected[DELIVERED_SUPPORT + "setup_madlad7_translation.py"] = row(support / "setup_madlad7_translation.py")
    expected.update({DELIVERED_SUPPORT + "runtime/" + name: identity(item, empty=False)
                     for name, item in runtime["files"].items()})
    expected.update({DELIVERED_SUPPORT + "wheels/" + item["filename"]: identity(item, empty=False)
                     for item in WHEELS})
    expected.update({DELIVERED_SUPPORT + name: identity(item, empty=False)
                     for name, item in notices.items()})
    require(len(expected) == KIT_INPUT_COUNT and value["files"] == expected
            and KIT_MANIFEST not in expected, "The exact small kit member set changed.")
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
    for name in ("qualification_source", "application_checkout", "wheel_sources"):
        value = Path(getattr(args, name)).absolute()
        plain(value, directory=True)
        setattr(args, name, value.resolve(strict=True))
    args.output = Path(args.output).absolute()
    require(sys.platform == "win32", "Package the fixed Windows owner kit on Windows.")
    before_source = source_files(args)
    helper = pinned_module(args.qualification_source / (PREFIX + "madlad7_owner_runtime.py"),
        SOURCE_PINS[PREFIX + "madlad7_owner_runtime.py"], "_madlad7_v2_packaging_runtime")
    core = pinned_module(args.qualification_source / (PREFIX + "madlad7_v2_core.py"),
        SOURCE_PINS[PREFIX + "madlad7_v2_core.py"], "_madlad7_v2_packaging_policy")
    original = original_inputs(args, helper, core)
    wheel_rows, wheel_audit, target_site = audit_inputs(args.wheel_sources, helper, original)
    plain(args.output.parent, directory=True)
    require(not os.path.lexists(args.output), "Owner output must be new.")
    require(not args.output.is_relative_to(args.wheel_sources)
            and not args.wheel_sources.is_relative_to(args.output)
            and not args.output.is_relative_to(args.qualification_source)
            and not args.output.is_relative_to(args.application_checkout),
            "Owner output must be separate from source and original inputs.")
    estimate = sum(item["bytes"] for item in wheel_rows.values()) + sum(
        item["bytes"] for name, item in before_source.items() if name.startswith("qualification/")) + 2 * 1024**2
    needed = 6 * estimate + 512 * 1024**2
    free = shutil.disk_usage(args.output.parent).free
    require(0 < estimate <= MAX_EXPANDED and free >= needed,
            "Measured packaging space is insufficient before copying.")
    args.output.mkdir()
    kit = args.output / "kit"
    support = kit / DELIVERED_SUPPORT
    (support / "runtime").mkdir(parents=True)
    (support / "wheels").mkdir()
    for name, source_path in RUNTIME_SOURCES.items():
        source = args.qualification_source / source_path
        copy_exact(source, support / "runtime" / name, row(source))
    for name, item in wheel_rows.items():
        copy_exact(args.wheel_sources / name, support / "wheels" / name, item)
    runtime_files = inventory(support / "runtime")
    require(set(runtime_files) == set(RUNTIME_SOURCES), "The five-source runtime inventory changed.")
    metadata_path = args.qualification_source / (PREFIX + "runtime-inputs.json")
    copy_exact(metadata_path, support / "runtime-inputs.json", METADATA)
    for name in SOURCE_NOTICES:
        source = args.qualification_source / (SUPPORT + name)
        copy_exact(source, support / name, row(source))
    wheel_notices = copy_wheel_notices(args.wheel_sources, original, support)
    components = {"schema": "resonance-madlad7-v2-runtime-components/2",
        "application": APPLICATION, "model": MODEL_INPUT, "wheels": WHEELS,
        "wheel_audit": wheel_audit, "target_site": target_site,
        "target_site_file_count": len(target_site), "target_site_installation": "NOT_RUN",
        "wheel_notices": wheel_notices, "official_notice_origins": original["notice_origins"],
        "original_wheel_notice_inventory": original["notice_inventory"],
        "source_notices": {name: row(support / name) for name in SOURCE_NOTICES},
        "native_provider": "The installed-runtime helper admits exact held sealed-CORE and audited-site providers at Start.",
        "model_payload_included": False,
        "model_import": "NOT_RUN", "runtime_import": "NOT_RUN", "inference": "NOT_RUN"}
    write(support / "RUNTIME_COMPONENTS.json", encoded(components))
    notice_rows = {name: row(support / name)
                   for name in (*SOURCE_NOTICES, *wheel_notices, "RUNTIME_COMPONENTS.json")}
    require(len(notice_rows) == NOTICE_COUNT <= 32, "The complete readable notice set changed.")
    lock = {"schema": SOURCE_SCHEMA, "engine": ENGINE, "protocol": PROTOCOL,
        "revision": MODEL, "profile_id": PROFILE_ID, "profile_name": PROFILE_NAME, "port": PORT,
        "model": MODEL_INPUT, "recipe": RECIPE, "recipe_sha256": RECIPE_SHA256,
        "core_sha256": CORE_SHA256,
        "runtime": {"files": runtime_files, "python": "3.11.18"},
        "wheels": WHEELS, "metadata": METADATA, "notices": notice_rows, "application": APPLICATION,
        "provenance": {"application_commit": APP, "application_tree": TREE,
            "qualification_commit": args.qualification_commit, "source_files": before_source,
            "input_observation_provenance": original["metadata"],
            "original_model_repository": REPOSITORY, "original_model_revision": REVISION,
            "original_upstream": original["model_metadata"]["upstream"],
            "original_wheels": wheel_rows,
            "original_wheel_notice_inventory": original["notice_inventory_source"],
            "original_notice_sources": original["notice_origins_source"],
            "runtime_components": row(support / "RUNTIME_COMPONENTS.json"),
            "installed_native_acceptance": "PENDING", "linguistic_quality": "NOT_REVIEWED"}}
    lock_raw = encoded(lock)
    lock_sha = hashlib.sha256(lock_raw).hexdigest()
    write(support / "source-lock.json", lock_raw)
    template = read(args.qualification_source / (SUPPORT + "setup_madlad7_translation.py.in")).decode("utf-8")
    setup_raw = render_setup(template, lock_sha)
    write(support / "setup_madlad7_translation.py", setup_raw)
    for name in (*LAUNCHERS, OWNER_GUIDE):
        source = args.qualification_source / (SUPPORT + name)
        copy_exact(source, kit / name, row(source))
    files = inventory(kit)
    require(len(files) == KIT_INPUT_COUNT, "The small owner kit member count differs.")
    write(kit / KIT_MANIFEST, encoded({
        "schema": "resonance-madlad7-v2-owner-kit/2", "engine": ENGINE, "model_label": MODEL,
        "model": MODEL_INPUT, "protocol": PROTOCOL, "endpoint": ENDPOINT,
        "profile_id": PROFILE_ID, "profile_name": PROFILE_NAME, "application": APPLICATION,
        "recipe_sha256": RECIPE_SHA256, "core_sha256": CORE_SHA256,
        "source_lock_sha256": lock_sha, "files": files,
        "model_payload_included": False, "owner_setup_downloads_fixed_model": True,
        "model_download_bytes": sum(item["bytes"] for item in MODEL_FILES.values()),
        "native_setup_start": "PENDING", "linguistic_quality": "NOT_REVIEWED",
        "private_owner_use": True}))
    _, expected = verify_kit(kit)
    final_archive = args.output / KIT_ARCHIVE
    final_row = make_archive(kit, expected, final_archive)
    extracted = args.output / "extracted-kit"
    require(extract_kit(final_archive, expected, extracted) == final_row,
            "The complete delivered ZIP changed during extraction.")
    require(source_files(args) == before_source and original_inputs(args, helper, core) == original
            and inventory(args.wheel_sources) == wheel_rows
            and verify_kit(kit)[1] == expected and verify_kit(extracted)[1] == expected,
            "Source, original wheels or complete owner kit changed.")
    return {"status": "KIT_READY_FOR_INSTALLED_QUALIFICATION",
        "application": APPLICATION, "qualification_commit": args.qualification_commit,
        "source_before": before_source, "source_after": before_source,
        "input_observation_provenance": original["metadata"],
        "original_wheels": wheel_rows, "wheel_audit": wheel_audit,
        "runtime_components": row(support / "RUNTIME_COMPONENTS.json"),
        "archive": {"path": str(final_archive), **final_row, "members": expected,
                    "member_count": len(expected), "all_member_bytes_rechecked": True},
        "extracted": {"root": str(extracted), "files": expected, "all_member_bytes_rechecked": True},
        "runtime": {"files": runtime_files, "wheels": wheel_rows, "python": "3.11.18",
                    "target_site_files": len(target_site), "target_site_installation": "NOT_RUN",
                    "persistent_payload_layout": ["model", "wheels", "site", "manifest.json"]},
        "capacity": {"actual_free_bytes": free, "required_free_bytes": needed},
        "source_lock_sha256": lock_sha, "setup_sha256": hashlib.sha256(setup_raw).hexdigest(),
        "model_payload_included": False, "original_inputs_unchanged": True,
        "native_setup_start_and_quality": "NOT_RUN"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qualification-source", "application-checkout", "wheel-sources", "output", "receipt"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    args.output, args.receipt = args.output.absolute(), args.receipt.absolute()
    plain(args.receipt.parent, directory=True)
    require(not os.path.lexists(args.receipt) and not args.receipt.is_relative_to(args.output),
            "Packaging receipt must be new and outside the owner output.")
    result = {"schema": "resonance-madlad7-v2-owner-kit-build/2", "status": "FAIL"}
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
