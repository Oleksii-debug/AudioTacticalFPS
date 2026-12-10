"""Read the two exact original RES-14 archives; never build, install or run payloads.

Derived from read_installed_bulk_original.py blob 7b2560d13baf9426a87ab23320baee0a809108a1.
Transport remains byte-pinned and runs only its read-only Client in preflight mode.
Six data-only source inventory/RECORD helpers below are unchanged from source_wheel.py
blob 8e74ae23a7f299824dcee67c326580738be98651. Wheel payloads are compared to Git
blob identities from the exact application checkout; application code is not imported.
"""
from __future__ import annotations

import argparse
import base64
import configparser
import csv
from email.parser import BytesParser
import fnmatch
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
import unicodedata
import zipfile
import zlib

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
REPOSITORY_ID = 1341777614
BRANCH = "resonance/res14-owner-original-reader-2985-8780"
PROJECT = "carr-library"
APPLICATION = "2985a76d2a7495c550cc59941cdc5fc7d5539cd6"
APPLICATION_TREE = "822e9fce0023fdd1226003e25c6e01a350c73cc9"
CONTROLLER = "6610a824b7d027b2415f38c6898e272ac62e2383"
CONTROLLER_TREE = "e53ea6cf3395c2003388a472950c29547fa34025"
WHEEL = "universal_research_library-0.2.0.dev3-py3-none-any.whl"
WHEEL_SHA256 = "eab5c13a20653940d079ef1a15c1be3c9569e96c7bcab002a6087641f5a95d24"
TRANSPORT_GIT = "6a3bc5d92584aa570b5b7145bfb89cff64755885"
TRANSPORT_SHA256 = "fa8618d2f51a00cf7b4fb1fd5da7248806ec5c9e6cf543660700f76d4c5aff98"
TRANSPORT_BYTES = 28797
ARTIFACTS = (
    dict(role="native", source=APPLICATION, tree=APPLICATION_TREE,
         run=48436051758, job=148775011743, attempt=1, job_name="installed-ocr-package",
         workflow=".github/workflows/res14-owner-local-package.yml",
         branch="resonance/res14-owner-local-current-8780-20261209",
         id=16351680098, name="res14-owner-local-package-evidence-" + APPLICATION,
         bytes=3891275,
         sha256="8b7a8bd62d7827b103f45f159587d689e9ccd9fe0df911d0bd8131605cad2b3c"),
    dict(role="owner", source=CONTROLLER, tree=CONTROLLER_TREE,
         run=48436399145, job=148776249519, attempt=1,
         job_name="Actual owner CMD / separately qualified application",
         workflow=".github/workflows/res14-owner-bootstrap.yml",
         branch="resonance/res14-owner-bootstrap-qualified-current-8780-20261209",
         id=16349644817,
         name="resonance-owner-setup-" + CONTROLLER + "-app-" + APPLICATION,
         bytes=3541260,
         sha256="f87e9f4d6a81bf7b29fc0de985c6c6ee653a797a5ed41accd8103a101adb4998"),
)
PROOFS = ("core-bundle-manifest.json", "local-bundle-manifest.json",
          "native-runtime-manifest.json", "windows-qualification.json",
          "core-installation-binding.json")
OWNER_SOURCE_FILES = ("setup_owner.py", "SetupResonance.cmd.in", "OWNER_SETUP.txt",
                      "owner-bootstrap-tools.json")
OWNER_FILES = frozenset((*OWNER_SOURCE_FILES, *PROOFS, WHEEL,
                        "owner-bootstrap.json", "SetupResonance.cmd"))
NATIVE_RECEIPTS = (
    "application-source.json", "qualification.json", "core-installation-binding.json",
    "offline-install.json", "native-ocr-controls.json", "installed-piper-identity.json",
    "installed-piper-result.json", "installed-piper-blocked-programs.json",
    "installed-desktop.json", "installed-nvda-release.json",
    "installed-nvda-blocked-programs.json", "installed-nvda/result.json")
NATIVE_REQUIRED = frozenset((*NATIVE_RECEIPTS, *PROOFS, WHEEL, "bundle-manifest.json",
    "native-runtime/native-manifest.json", "ocr/ocr-manifest.json",
    "notices/wheels/SOURCES.json", *(
        "installed-nvda/" + lang + "/" + name for lang in ("en", "uk")
        for name in ("result.json", "app-identity.json", "start.json", "nvda.log"))))
WINDOWS_GATES = ("offline_install", "production_native_checks", "shipped_launchers",
                "installed_desktop", "installed_contracts", "native_ocr_controls",
                "installed_payload_integrity")
OWNER_GATES = ("owner_cmd", "installed_launchers", "installed_desktop",
    "persistent_native_audio", "unchanged_handoff", "ukrainian_voice_registration",
    "three_speaker_synthesis", "windows_bootstrap_source", "declined_cmd_consent",
    "start_menu_shortcut", "exact_piper_crt", "outer_semantic_launcher",
    "installed_semantic_suite")
PIPER_PHASES = ("register_and_discover", "unsupported_mixed_text_rejected",
    "save_and_reopen_exact_scene", "real_three_speaker_bilingual_render",
    "completed_render_reuse", "selective_real_speech_rerender", "backup_restore_and_cache_reuse")
STANDARD_METADATA = {"METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt"}
MAX_MEMBERS = 2048
MAX_EXPANDED = 128 * 1024 * 1024
MAX_MEMBER = 64 * 1024 * 1024
MAX_LOG_BYTES = 500 * 1024
MAX_SELECTED = 2 * 1024 * 1024
DEADLINE = 0.0


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_time():
    require(time.monotonic() < DEADLINE, "Original archive review deadline exceeded")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON object key")
        result[key] = value
    return result


def decode(raw):
    require(len(raw) <= MAX_SELECTED, "Selected JSON exceeds its bound")
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(
                          ValueError("Non-finite JSON value")))


def object_at(files, name):
    require(name in files, "Required original absent: " + name)
    value = decode(files[name])
    require(type(value) is dict, "Original JSON object required: " + name)
    return value


def safe_name(name):
    require(type(name) is str and 0 < len(name) <= 1024,
            "Invalid archive member name")
    clean = name[:-1] if name.endswith("/") else name
    require(clean and "\0" not in name and "\\" not in name and ":" not in name
            and not name.startswith("/") and all(
                part not in ("", ".", "..") for part in clean.split("/")),
            "Ambiguous archive member name")
    for part in clean.split("/"):
        require(part.rstrip(" .") == part and not PureWindowsPath(part).is_reserved()
                and not any(ord(c) < 32 or 127 <= ord(c) < 160 or c in '<>"|?*' for c in part),
                "Archive member has a Windows alias")
    return unicodedata.normalize("NFC", clean).casefold()


def archive_bytes(raw, *, max_members=MAX_MEMBERS):
    """Read every member, CRC and digest into bounded memory; never extract."""
    files, inventory, aliases = {}, [], set()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as archive:
        members = archive.infolist()
        require(0 < len(members) <= max_members, "ZIP member count exceeds bound")
        require(sum(m.file_size for m in members) <= MAX_EXPANDED,
                "ZIP expanded byte count exceeds bound")
        for member in members:
            check_time()
            alias = safe_name(member.filename)
            require(member.orig_filename == member.filename and alias not in aliases,
                    "Duplicate or aliased ZIP member")
            aliases.add(alias)
            mode = stat.S_IFMT(member.external_attr >> 16)
            require(not member.flag_bits & 1 and mode in (
                (0, stat.S_IFDIR) if member.is_dir() else (0, stat.S_IFREG)),
                "Encrypted or non-regular ZIP member")
            require(0 <= member.file_size <= MAX_MEMBER
                    and (not member.is_dir() or member.file_size == 0),
                    "ZIP member exceeds its size bound")
            body, size, crc, digest = bytearray(), 0, 0, hashlib.sha256()
            with archive.open(member, "r") as stream:
                while True:
                    check_time()
                    block = stream.read(65536)
                    if not block:
                        break
                    size += len(block)
                    require(size <= member.file_size, "ZIP member grew beyond declared size")
                    crc = zlib.crc32(block, crc)
                    digest.update(block)
                    body.extend(block)
            require(size == member.file_size and (crc & 0xFFFFFFFF) == member.CRC,
                    "ZIP member size or CRC mismatch")
            if not member.is_dir():
                files[member.filename] = bytes(body)
            inventory.append(dict(path=member.filename, directory=member.is_dir(),
                bytes=size, compressed_bytes=member.compress_size,
                crc32="%08x" % member.CRC, sha256=digest.hexdigest(), crc_verified=True))
    return files, inventory


def git(repository, *arguments):
    check_time()
    environment = dict(os.environ, GIT_NO_LAZY_FETCH="1",
                       GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
    result = subprocess.run(["git", "--no-replace-objects", "-C", str(repository), *arguments],
                            capture_output=True, check=True, timeout=20, env=environment)
    require(len(result.stdout) <= 16 * 1024 * 1024, "Git data exceeds bound")
    check_time()
    return result.stdout


def source_inventory(repository):
    require(git(repository, "rev-parse", "HEAD").decode().strip() == APPLICATION,
            "Application checkout is not the selected immutable commit")
    require(git(repository, "rev-parse", "HEAD^{tree}").decode().strip() == APPLICATION_TREE,
            "Application checkout tree differs")
    entries = {}
    for row in git(repository, "ls-tree", "-rz", "--full-tree", APPLICATION,
                   "--", PROJECT).split(b"\0"):
        if not row:
            continue
        header, path = row.split(b"\t", 1)
        mode, kind, identity = header.decode("ascii").split()
        entries[path.decode("utf-8")] = (mode, kind, identity)
    return entries


def source_bytes(repository, entries, path):
    row = entries.get(path)
    require(row is not None and row[0] in ("100644", "100755") and row[1] == "blob",
            "Required regular source file absent: " + path)
    raw = git(repository, "cat-file", "blob", row[2])
    require(git_blob(raw) == row[2], "Source Git blob differs")
    return raw



def _relative(value):
    if (not isinstance(value, str) or not value or '\\' in value
            or value.startswith('/') or ':' in value
            or PurePosixPath(value).as_posix() != value
            or any(part in ('', '.', '..') for part in value.split('/'))):
        raise ValueError('Noncanonical source or wheel path.')
    return value



def _wheel_path(name):
    _relative(name)
    for part in name.split('/'):
        if (part.rstrip(' .') != part or PureWindowsPath(part).is_reserved()
                or any(char in '<>:"\\|?*' or ord(char) < 32 or 127 <= ord(char) < 160
                       for char in part)):
            raise ValueError('Wheel path has a Windows alias or reserved character.')
    if '__pycache__' in name.split('/') or name.lower().endswith(('.pyc', '.pyo')):
        raise ValueError('Wheel must not contain bytecode.')
    return unicodedata.normalize('NFC', name).casefold()



def _pattern(path, pattern):
    # Use standard fnmatch for each path component. Do not treat '*' as a
    # recursive glob or silently implement setuptools package discovery.
    _relative(pattern)
    if '**' in pattern.split('/'):
        raise ValueError('Recursive package-data patterns need an explicit inventory.')
    parts, patterns = path.split('/'), pattern.split('/')
    return len(parts) == len(patterns) and all(
        fnmatch.fnmatchcase(part, rule) for part, rule in zip(parts, patterns))



def _inventory(project, entries):
    setuptools = project.get('tool', {}).get('setuptools', {})
    packages = setuptools.get('packages')
    if (not isinstance(packages, list) or not packages or len(set(packages)) != len(packages)
            or any(not isinstance(package, str) or not all(
                part.isidentifier() for part in package.split('.')) for package in packages)):
        raise ValueError('An explicit setuptools package list is required.')
    if setuptools.get('py-modules') or setuptools.get('exclude-package-data'):
        raise ValueError('Unsupported source inventory recipe; use explicit packages and package-data.')
    directories = setuptools.get('package-dir', {})
    data = setuptools.get('package-data', {})
    if not isinstance(directories, dict) or not isinstance(data, dict):
        raise ValueError('Invalid setuptools package mapping.')
    admitted, required = {}, set()
    for package in packages:
        parents = [key for key in directories
                   if key == '' or key == package or package.startswith(key + '.')]
        key = max(parents, key=len) if parents else ''
        base = directories.get(key, '')
        if base:
            _relative(base)
        tail = package[len(key):].lstrip('.').replace('.', '/')
        directory = '/'.join(part for part in (base, tail) if part)
        _relative(directory)
        prefix = PROJECT + '/' + directory + '/'
        patterns = data.get('*', []) + data.get(package, [])
        if not isinstance(patterns, list) or any(not isinstance(pattern, str) for pattern in patterns):
            raise ValueError('Invalid setuptools package-data declaration.')
        for source in entries:
            if not source.startswith(prefix):
                continue
            relative = source[len(prefix):]
            runtime = '/' not in relative and relative.endswith(('.py', '.sql'))
            is_data = any(_pattern(relative, pattern) for pattern in patterns)
            if not runtime and not is_data:
                continue
            if relative.endswith(('.pyc', '.pyo')) or '__pycache__' in relative.split('/'):
                continue
            # Python modules are admitted only through their own declared
            # package, never via a broad package-data glob.
            if relative.endswith('.py') and not runtime:
                continue
            destination = package.replace('.', '/') + '/' + relative
            if destination in admitted and admitted[destination] != source:
                raise ValueError('Ambiguous setuptools package destination.')
            admitted[destination] = source
            if runtime or relative.endswith('.sql'):
                required.add(destination)
    if not required:
        raise ValueError('Committed packages contain no required runtime source files.')
    return admitted, required



def _record(files, record):
    rows = {}
    try:
        for row in csv.reader(io.StringIO(files[record].decode('utf-8')), strict=True):
            if len(row) != 3 or row[0] in rows:
                raise ValueError('Invalid or duplicate wheel RECORD row.')
            _wheel_path(row[0])
            rows[row[0]] = row[1:]
    except (UnicodeError, csv.Error) as exc:
        raise ValueError('Invalid wheel RECORD.') from exc
    if set(rows) != set(files):
        raise ValueError('Wheel RECORD must list every file exactly once.')
    if rows[record] != ['', '']:
        raise ValueError('Wheel RECORD must leave its own hash and size empty.')
    for name, (digest, size) in rows.items():
        if name == record:
            continue
        algorithm, separator, encoded = digest.partition('=')
        if separator != '=' or algorithm not in ('sha256', 'sha384', 'sha512'):
            raise ValueError('Wheel RECORD needs a strong content digest.')
        actual = base64.urlsafe_b64encode(hashlib.new(algorithm, files[name]).digest()).decode().rstrip('=')
        if encoded != actual or size != str(len(files[name])):
            raise ValueError('Wheel RECORD hash or size mismatch: ' + name)



def _entry_points(files, metadata_prefix, project):
    expected = dict(project.get('entry-points', {}))
    for key, group in [('scripts', 'console_scripts'), ('gui-scripts', 'gui_scripts')]:
        if project.get(key):
            expected[group] = project[key]
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    try:
        raw = files.get(metadata_prefix + 'entry_points.txt', b'')
        parser.read_string(raw.decode('utf-8'))
    except (UnicodeError, configparser.Error) as exc:
        raise ValueError('Invalid wheel entry points.') from exc
    actual = {section: dict(parser.items(section)) for section in parser.sections()}
    if parser.defaults() or actual != expected:
        raise ValueError('Wheel entry points differ from committed pyproject.toml.')



def verify_wheel(raw, repository, entries):
    """Data-only equivalent of the selected static wheel recipe; no imports/build."""
    require(sha(raw) == WHEEL_SHA256 and len(raw) == 3170928,
            "Selected application wheel bytes differ from the primary qualification")
    project = tomllib.loads(source_bytes(repository, entries,
        PROJECT + "/pyproject.toml").decode("utf-8"))
    metadata = project.get("project", {})
    require(metadata.get("name") == "universal-research-library"
            and metadata.get("version") == "0.2.0.dev3",
            "Selected static project identity differs")
    files, inventory = archive_bytes(raw, max_members=10000)
    prefix = "universal_research_library-0.2.0.dev3.dist-info/"
    require(all(prefix + n in files for n in ("METADATA", "WHEEL", "RECORD")),
            "Application wheel metadata incomplete")
    _record(files, prefix + "RECORD")
    parsed = BytesParser().parsebytes(files[prefix + "METADATA"])
    require(parsed.get_all("Name") == ["universal-research-library"]
            and parsed.get_all("Version") == ["0.2.0.dev3"],
            "Application wheel METADATA identity differs")
    _entry_points(files, prefix, metadata)
    admitted, required = _inventory(project, entries)
    require(required <= files.keys() and admitted.keys() <= files.keys(),
            "Wheel omits committed runtime or package data")
    licenses = set()
    for pattern in metadata.get("license-files", []):
        matches = {p[len(PROJECT) + 1:] for p in entries
                   if _pattern(p[len(PROJECT) + 1:], pattern)}
        require(matches, "Committed license pattern has no files")
        licenses.update(matches)
    require({prefix + "licenses/" + p for p in licenses} <= files.keys(),
            "Wheel omits declared source licenses")
    payload_count = 0
    for name, body in files.items():
        check_time()
        _wheel_path(name)
        if name in admitted:
            source = admitted[name]
            payload_count += 1
        elif name.startswith(prefix):
            relative = name[len(prefix):]
            if relative in STANDARD_METADATA:
                continue
            require(relative.startswith("licenses/")
                    and relative[len("licenses/"):] in licenses,
                    "Undeclared wheel metadata payload")
            source = PROJECT + "/" + relative[len("licenses/"):]
        else:
            raise RuntimeError("Undeclared application wheel payload")
        expected = entries.get(source)
        require(expected is not None and expected[0] in ("100644", "100755")
                and expected[1] == "blob" and git_blob(body) == expected[2],
                "Wheel payload differs from selected committed source: " + name)
    proof = dict(source_commit=APPLICATION, source_tree=APPLICATION_TREE,
        wheel_sha256=sha(raw), project_name=metadata["name"],
        project_version=metadata["version"], payload_files=payload_count,
        required_runtime_files=len(required))
    return files, proof, dict(members=len(inventory), expanded_bytes=sum(
        r["bytes"] for r in inventory), all_member_crc_verified=True,
        exact_record_inventory=True, committed_runtime_and_licenses=True)


def digest_map(value):
    require(type(value) is dict and value, "Nonempty manifest file map required")
    for name, digest in value.items():
        safe_name(name)
        require(not name.endswith("/") and re.fullmatch("[0-9a-f]{64}", str(digest)),
                "Invalid manifest file identity")
    return value


def module_maps(value, wheel_files):
    """Verify every reported source module map against the actual wheel bytes."""
    count = 0
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "source_sha256":
                require(type(item) is dict and item, "Empty installed module identity map")
                for name, digest in item.items():
                    require(re.fullmatch(r"(?:carr_library|bootstrap)(?:\.[A-Za-z_]\w*)*", name)
                            and re.fullmatch("[0-9a-f]{64}", str(digest)),
                            "Invalid installed module identity")
                    stem = name.replace(".", "/")
                    matches = [p for p in (stem + ".py", stem + "/__init__.py")
                               if p in wheel_files]
                    require(len(matches) == 1 and sha(wheel_files[matches[0]]) == digest,
                            "Installed module differs from the exact first-party wheel: " + name)
                    count += 1
            else:
                count += module_maps(item, wheel_files)
    elif isinstance(value, list):
        for item in value:
            count += module_maps(item, wheel_files)
    return count


def verify_relationship(files, repository, entries):
    core = object_at(files, PROOFS[0])
    local = object_at(files, PROOFS[1])
    native = object_at(files, PROOFS[2])
    receipt = object_at(files, PROOFS[3])
    binding = object_at(files, PROOFS[4])
    core_files, local_files = digest_map(core.get("files")), digest_map(local.get("files"))
    for record in (core, local):
        require(record.get("source_commit") == APPLICATION
                and record.get("source_tree") == APPLICATION_TREE,
                "Manifest application source/tree differs")
        for key, expected in (("bundled_python", True), ("bundled_ocr", True),
                             ("bundled_model", False), ("bundled_audio_runtime", False),
                             ("bundled_launcher", False)):
            require(record.get(key) is expected, "Owner-local base profile changed")
    require(core.get("bundled_native_runtime", False) is False
            and local.get("bundled_native_runtime") is True,
            "Core/native supplement boundary changed")
    require(not any(n.split("/", 1)[0].casefold() in
                    {"native-runtime", "audio-runtime", "audio"} for n in core_files),
            "Core already contains a native/audio supplement")
    ignored = {"files", "bundled_native_runtime"}
    require({k:v for k,v in core.items() if k not in ignored}
            == {k:v for k,v in local.items() if k not in ignored},
            "Local preparation changed the core profile")
    lock_raw = source_bytes(repository, entries,
        PROJECT + "/packaging/native-runtime/source-lock.json")
    lock = decode(lock_raw)
    selected = lock["selected_original_files"]
    expected_native = {v["destination"]: v["sha256"] for v in selected.values()}
    expected_native.update({
        "provenance/source-lock.json": sha(lock_raw),
        "provenance/pe-compatibility.json": sha(source_bytes(repository, entries,
            PROJECT + "/packaging/native-runtime/pe-compatibility.json")),
        "README.txt": sha(source_bytes(repository, entries,
            PROJECT + "/packaging/native-runtime/README.txt"))})
    require(native == dict(schema=1, target="Windows x64",
        use_scope="private-local-installation", source_lock_sha256=sha(lock_raw),
        files=expected_native), "Native manifest differs from selected original source")
    additions = {"native-runtime/" + n: digest for n, digest in expected_native.items()}
    additions["native-runtime/native-manifest.json"] = sha(files[PROOFS[2]])
    require(local_files == {**core_files, **additions},
            "Local manifest is not the exact core/native union")
    require(receipt.get("schema") == 2 and type(receipt.get("schema")) is int
            and receipt.get("status") == "PASS" and receipt.get("platform") == "win32"
            and receipt.get("profile") == "owner-local-bootstrap-base"
            and receipt.get("transferred_runtime_payloads") is False
            and receipt.get("source_commit") == APPLICATION
            and type(receipt.get("full_dependency_count")) is int
            and receipt["full_dependency_count"] == 55
            and all(receipt.get(g) == "PASS" for g in WINDOWS_GATES)
            and receipt.get("manifest_sha256") == sha(files[PROOFS[1]]),
            "Original Windows qualification does not admit this exact local base")
    expected = dict(schema=2, kind="owner-local-base-to-installation",
        status="PASS", source_commit=APPLICATION, platform="win32",
        core_manifest_sha256=sha(files[PROOFS[0]]),
        local_manifest_sha256=sha(files[PROOFS[1]]),
        windows_qualification_sha256=sha(files[PROOFS[3]]),
        native_manifest_sha256=sha(files[PROOFS[2]]),
        core_payload_files=len(core_files), native_additions=len(additions),
        transferred_native_runtime=False, transferred_runtime_payloads=False,
        installed_scope="locally acquired and augmented bundle",
        transferred_scope="first-party wheel, setup source and receipts only",
        nvda="NOT_CLAIMED", signed_release="NOT_CLAIMED")
    require(binding == expected and type(binding.get("schema")) is int
            and type(binding.get("core_payload_files")) is int
            and type(binding.get("native_additions")) is int
            and binding.get("transferred_native_runtime") is False
            and binding.get("transferred_runtime_payloads") is False,
            "Raw binder digest links or scope differ")
    wheel_rows = [n for n in core_files if n.startswith("wheelhouse/")
                  and n.endswith("/" + WHEEL)]
    require(wheel_rows == ["wheelhouse/" + WHEEL]
            and core_files[wheel_rows[0]] == WHEEL_SHA256,
            "Core manifest does not contain the exact application wheel")
    require(expected["core_manifest_sha256"] ==
        "847f4c71bf1c07028eb0bbec0919146d24fde151599ec1909a9e40bdd15d2e46"
        and expected["local_manifest_sha256"] ==
        "f994c93742a24fda8e0df171eaafb1e19cd817203440d62c12b3ca29ff8cdc74"
        and expected["native_manifest_sha256"] ==
        "94155f10497eafa75172839297fc7c76f140ea0aebebdcf10a5bf5218dcb1948",
        "Raw manifests differ from the original current primary log")
    return expected


def verify_native(files, repository, entries):
    require(NATIVE_REQUIRED <= files.keys(), "A mandatory original native receipt is absent")
    require({p for p in files if p.endswith(".whl")} == {WHEEL},
            "Native evidence must contain only the one exact first-party wheel")
    require(all(p == WHEEL or Path(p).suffix.lower() in
                {".json", ".jsonl", ".txt", ".log"} for p in files),
            "Native evidence includes an unexpected binary payload")
    wheel_files, wheel_proof, wheel_inventory = verify_wheel(files[WHEEL], repository, entries)
    source = object_at(files, "application-source.json")
    require(all(source.get(k) == v for k,v in wheel_proof.items()),
            "Application-source proof does not match the actual wheel and selected Git source")
    relationship = verify_relationship(files, repository, entries)
    require(files["bundle-manifest.json"] == files["local-bundle-manifest.json"]
            and files["native-runtime/native-manifest.json"] == files["native-runtime-manifest.json"]
            and files["qualification.json"] == files["windows-qualification.json"],
            "Duplicate original manifest/qualification bytes differ")
    local = object_at(files, "local-bundle-manifest.json")
    for path in ("ocr/ocr-manifest.json", "notices/wheels/SOURCES.json"):
        require(local["files"].get(path) == sha(files[path]),
                "Retained manifest-linked metadata differs: " + path)
    offline = object_at(files, "offline-install.json")
    require(offline.get("status") == "PASS" and offline.get("installation") == "PASS"
            and offline.get("process_cleanup") == "CONFIRMED"
            and offline.get("source_commit") == APPLICATION
            and offline.get("source_tree") == APPLICATION_TREE
            and offline.get("wheel_sha256") == WHEEL_SHA256
            and offline.get("source_manifest_sha256") == relationship["core_manifest_sha256"]
            and offline.get("installed_manifest_sha256") == relationship["local_manifest_sha256"],
            "Original offline installation identity differs")
    desktop = object_at(files, "installed-desktop.json")
    require(desktop.get("status") == "PASS" and desktop.get("source_commit") == APPLICATION
            and desktop.get("manifest_sha256") == relationship["local_manifest_sha256"],
            "Installed desktop receipt differs")
    modules = module_maps(desktop, wheel_files)
    require(modules > 0, "Installed desktop module identity evidence absent")
    require(object_at(files, "native-ocr-controls.json").get("result") == "PASS",
            "Original native OCR receipt is not PASS")
    identity = object_at(files, "installed-piper-identity.json")
    piper = object_at(files, "installed-piper-result.json")
    require(identity.get("status") == piper.get("status") == "PASS"
            and identity.get("source_commit") == piper.get("source_commit") == APPLICATION
            and identity.get("manifest_sha256") == relationship["local_manifest_sha256"]
            and identity.get("result_sha256") == sha(files["installed-piper-result.json"])
            and identity.get("actual_studio_phases") == list(PIPER_PHASES)
            and identity.get("actual_synthesis_calls") == 5
            and type(identity.get("exact_python_files")) is int and identity["exact_python_files"] > 0,
            "Piper identity/result link differs")
    require(tuple(r.get("name") for r in piper.get("phases", [])) == PIPER_PHASES
            and all(r.get("status") == "PASS" for r in piper["phases"])
            and len(piper.get("actual_synthesis_calls", [])) == 5,
            "Original Piper phases/synthesis evidence incomplete")
    for path in ("installed-piper-blocked-programs.json", "installed-nvda-blocked-programs.json"):
        programs = decode(files[path])
        require(type(programs) is list and len(programs) == 7
                and all(type(p) is str and p for p in programs),
                "Original firewall executable inventory incomplete")
    nvda = object_at(files, "installed-nvda/result.json")
    pin = decode(source_bytes(repository, entries, PROJECT + "/scripts/nvda-runtime.json"))
    release = object_at(files, "installed-nvda-release.json")
    require(all(release.get(k) == pin[k] for k in ("version", "url", "sha256", "bytes"))
            and release.get("authenticode") == "Valid"
            and release.get("source_commit") == pin["portable_copy"]["upstream_commit"],
            "Original NVDA release identity differs from selected source pin")
    require(nvda.get("status") == "PASS" and nvda.get("source_commit") == APPLICATION
            and nvda.get("selected_synthesizer") == "oneCore"
            and nvda.get("nvda_pin") == pin
            and nvda.get("nvda_exe_sha256") == pin["portable_copy"]["executable_sha256"]
            and nvda.get("auditory_quality") == "NOT_RUN",
            "Original combined NVDA identity/scope differs")
    originals = []
    for language in ("en", "uk"):
        prefix = "installed-nvda/" + language + "/"
        child = object_at(files, prefix + "result.json")
        app = object_at(files, prefix + "app-identity.json")
        start = object_at(files, prefix + "start.json")
        require(child.get("language") == language and child.get("status") == "PASS"
                and child.get("source_commit") == APPLICATION
                and all(child.get(k) == "PASS" for k in (
                    "actual_nvda_queued_speech", "native_keyboard", "ordinary_shutdown",
                    "nvda_ordinary_exit", "app_owned_job_identity"))
                and len(child.get("speech_checks", [])) == 5
                and app.get("source_commit") == APPLICATION
                and app.get("app_pid") == start.get("app_pid") == child.get("app_pid")
                and start.get("nvda_pid") == child.get("nvda_pid"),
                "Original language/owned NVDA receipts differ")
        modules += module_maps(child, wheel_files)
        originals.append(child)
    require(nvda.get("languages") == originals,
            "Combined NVDA rows differ from the two original language receipts")
    return dict(relationship=relationship, wheel=wheel_proof,
                wheel_inventory=wheel_inventory, verified_module_map_rows=modules,
                piper_phases=7, actual_synthesis_calls=5, nvda_languages=["en", "uk"],
                queued_speech_and_native_keyboard="ORIGINAL_PASS",
                auditory_quality="NOT_RUN", physical_listening="NOT_RUN")


def verify_owner(files, native, entries):
    expected = {"owner-package/" + n for n in OWNER_FILES}
    expected.add("bootstrap-results/bootstrap-qualification.json")
    require(set(files) == expected, "Final owner ZIP does not have exactly the admitted inventory")
    package = {p[len("owner-package/"):]: raw for p,raw in files.items()
               if p.startswith("owner-package/")}
    recipe_raw = package["owner-bootstrap.json"]
    recipe = object_at(package, "owner-bootstrap.json")
    require(type(recipe.get("schema")) is int and recipe["schema"] == 2
            and recipe.get("kind") == "qualified-owner-local-bootstrap"
            and recipe.get("repository") == "https://github.com/" + REPOSITORY + ".git"
            and recipe.get("source_commit") == APPLICATION
            and recipe.get("source_tree") == APPLICATION_TREE
            and recipe.get("bootstrap_source_commit") == CONTROLLER
            and recipe.get("application_wheel") == WHEEL
            and set(recipe.get("files", {})) == OWNER_FILES - {"owner-bootstrap.json", "SetupResonance.cmd"},
            "Static owner recipe source/inventory differs")
    actual = {name:dict(bytes=len(raw), sha256=sha(raw)) for name,raw in package.items()}
    for name, record in recipe["files"].items():
        require(type(record) is dict and set(record) == {"bytes", "sha256"}
                and type(record["bytes"]) is int and record == actual[name],
                "Owner recipe input bytes differ: " + name)
    require(sha(recipe_raw) == "db61fc4fe578f6c69c82aa4dab05e9cdfad5713cf1a76e81631b4e01f20f869f",
            "Owner recipe differs from current primary qualification")
    for name in OWNER_SOURCE_FILES:
        row = entries.get(PROJECT + "/packaging/" + name)
        require(row is not None and row[0] in ("100644", "100755")
                and row[1] == "blob" and git_blob(package[name]) == row[2],
                "Owner first-party setup source differs from selected application")
    for name in (*PROOFS, WHEEL):
        require(package[name] == native[name], "Owner/native original differs: " + name)
    template = package["SetupResonance.cmd.in"]
    require(template.count(b"__RECIPE_SHA256__") == 1
            and package["SetupResonance.cmd"] == template.replace(
                b"__RECIPE_SHA256__", sha(recipe_raw).encode("ascii")),
            "Final CMD is not exactly generated from the selected template and recipe")
    tools = object_at(package, "owner-bootstrap-tools.json")
    require(tools.get("schema") == 1 and tools.get("repository") == "https://github.com/" + REPOSITORY + ".git"
            and recipe.get("tools_sha256") == sha(package["owner-bootstrap-tools.json"]),
            "Owner toolchain identity differs")
    python = recipe.get("python")
    require(type(python) is dict and set(python) == {"url", "sha256", "bytes"}
            and python.get("bytes") == 25470122
            and python.get("sha256") == "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
            and python.get("url") == "https://github.com/astral-sh/python-build-standalone/releases/download/20261110/cpython-3.11.18%2B20261110-x86_64-pc-windows-msvc-install_only_stripped.tar.gz",
            "Owner Python acquisition pin differs")
    for key,name in (("core_manifest_sha256", PROOFS[0]), ("local_manifest_sha256", PROOFS[1])):
        require(recipe.get(key) == sha(package[name]), "Owner recipe manifest binding differs")
    qualification = object_at(files, "bootstrap-results/bootstrap-qualification.json")
    require(type(qualification.get("schema")) is int and qualification["schema"] == 1
            and qualification.get("status") == "PASS"
            and qualification.get("bootstrap_source_commit") == CONTROLLER
            and qualification.get("application_source_commit") == APPLICATION
            and type(qualification.get("qualification_run")) is int
            and qualification["qualification_run"] == ARTIFACTS[0]["run"]
            and qualification.get("recipe_sha256") == sha(recipe_raw)
            and qualification.get("core_manifest_sha256") == recipe["core_manifest_sha256"]
            and qualification.get("local_manifest_sha256") == recipe["local_manifest_sha256"]
            and qualification.get("handoff_files") == actual
            and all(qualification.get(g) == "PASS" for g in OWNER_GATES)
            and qualification.get("prior_voice_profile") == "PRESERVED_UNCHANGED"
            and qualification.get("third_party_handoff") == "NONE"
            and qualification.get("physical_listening") == "NOT_RUN"
            and qualification.get("signed_release") == "NOT_CLAIMED",
            "Final handoff qualification bindings or original scopes differ")
    return dict(files=12, recipe_sha256=sha(recipe_raw),
                first_party_source_bytes="EXACT_SELECTED_GIT",
                native_proof_bytes="EXACT_ORIGINAL", handoff_qualification="ORIGINAL_PASS",
                third_party_handoff="NONE", physical_listening="NOT_RUN",
                signed_release="NOT_CLAIMED")




def provenance(client, item):
    prefix = "/repos/" + REPOSITORY
    commit = client.api(prefix + "/git/commits/" + item["source"])
    run = client.api(prefix + "/actions/runs/" + str(item["run"]))
    job = client.api(prefix + "/actions/jobs/" + str(item["job"]))
    artifact = client.api(prefix + "/actions/artifacts/" + str(item["id"]))
    workflow = client.api(prefix + "/contents/" + item["workflow"] + "?ref=" + item["source"])
    check_time()
    require(commit.get("sha") == item["source"]
            and commit.get("tree", {}).get("sha") == item["tree"],
            "Original source/tree identity differs")
    for key, value in (("id", item["run"]), ("run_attempt", item["attempt"]),
                       ("head_sha", item["source"]), ("head_branch", item["branch"]),
                       ("event", "push"), ("path", item["workflow"]),
                       ("status", "completed"), ("conclusion", "success")):
        require(run.get(key) == value, "Original successful run differs: " + key)
    for key in ("repository", "head_repository"):
        require(run.get(key, {}).get("id") == REPOSITORY_ID
                and run[key].get("full_name") == REPOSITORY
                and run[key].get("private") is False, "Original repository binding differs")
    workflow_blob = {
        "native": "0f6050c981765fdcba1bfa9bc3532e636c51adad",
        "owner": "108bf72d367bafffb45a7218faaa992c17a43d3c",
    }[item["role"]]
    require(workflow.get("sha") == workflow_blob, "Original workflow source differs")
    for key, value in (("id", item["job"]), ("run_id", item["run"]),
                       ("run_attempt", item["attempt"]), ("head_sha", item["source"]),
                       ("name", item["job_name"]), ("status", "completed"),
                       ("conclusion", "success")):
        require(job.get(key) == value, "Original successful job differs: " + key)
    require(job.get("steps") and all(step.get("status") == "completed"
            and step.get("conclusion") in ("success", "skipped") for step in job["steps"]),
            "Original job has an incomplete or failed step")
    for key, value in (("id", item["id"]), ("name", item["name"]),
                       ("size_in_bytes", item["bytes"]),
                       ("digest", "sha256:" + item["sha256"]), ("expired", False)):
        require(artifact.get(key) == value, "Original artifact metadata differs: " + key)
    producer = artifact.get("workflow_run", {})
    require(producer.get("id") == item["run"] and producer.get("head_sha") == item["source"]
            and producer.get("head_branch") == item["branch"]
            and producer.get("repository_id") == REPOSITORY_ID
            and producer.get("head_repository_id") == REPOSITORY_ID,
            "Original artifact producer differs")
    return dict(
        source_commit=commit["sha"], source_tree=commit["tree"]["sha"],
        run={k:run.get(k) for k in ("id", "run_attempt", "head_sha", "head_branch", "event",
                                  "path", "status", "conclusion", "updated_at")},
        job={k:job.get(k) for k in ("id", "run_id", "run_attempt", "head_sha", "name",
                                  "status", "conclusion", "completed_at")},
        artifact={k:artifact.get(k) for k in ("id", "name", "size_in_bytes", "digest",
                            "expired", "expires_at", "created_at", "workflow_run")},
        workflow_blob=workflow_blob)


def json_line(label, value):
    return label + " " + json.dumps(value, ensure_ascii=True, sort_keys=True,
                                    separators=(",", ":"))


def receipt_lines(role, path, raw, *, offset=0, full=None):
    full = raw if full is None else full
    encoded = base64.b64encode(raw).decode("ascii")
    chunks = (len(encoded) + 4095) // 4096
    metadata = dict(role=role, path=path, status="PRESENT", bytes=len(raw), sha256=sha(raw),
                    full_bytes=len(full), full_sha256=sha(full), offset=offset,
                    end=offset + len(raw), complete=(offset == 0 and raw == full),
                    encoding="base64", chunk_characters=4096, chunks=chunks)
    lines = [json_line("ORIGINAL_SELECTED_BEGIN", metadata)]
    for index, start in enumerate(range(0, len(encoded), 4096), 1):
        lines.append("ORIGINAL_SELECTED_BASE64 %s %s %04d/%04d %s" %
                     (role, path, index, chunks, encoded[start:start + 4096]))
    lines.append(json_line("ORIGINAL_SELECTED_END", metadata))
    return lines, dict(metadata, base64=encoded)


def nvda_log_review(raw):
    lines, offset, spans = raw.splitlines(keepends=True), 0, []
    expression = re.compile(rb"(?i)(error|traceback|exception|onecore|audio.{0,50}(device|fail))")
    hits = []
    for index, line in enumerate(lines):
        spans.append((offset, offset + len(line)))
        offset += len(line)
        if expression.search(line):
            hits.append(index)
    ranges = []
    for index in hits:
        start = spans[max(0, index - 2)][0]
        end = spans[min(len(spans) - 1, index + 8)][1]
        if ranges and start <= ranges[-1][1]:
            ranges[-1] = (ranges[-1][0], max(end, ranges[-1][1]))
        else:
            ranges.append((start, end))
    return dict(bytes=len(raw), sha256=sha(raw), lines=len(lines),
                error_lines=sum(bool(re.search(rb"(?i)\berror\b", line)) for line in lines),
                traceback_lines=sum(b"Traceback" in line for line in lines),
                relevant_lines=len(hits), total_relevant_ranges=len(ranges),
                relevant_ranges=[list(r) for r in ranges[:32]],
                relevant_ranges_truncated=(len(ranges) > 32),
                auditory_quality="NOT_RUN", physical_listening="NOT_RUN"), ranges


def bounded_original_output(archives, manifests):
    lines, selected, log_summary = [], [], {}
    for role in ("native", "owner"):
        for row in manifests[role]:
            lines.append(json_line("ORIGINAL_ZIP_MEMBER", dict(role=role, **row)))
    targets = [("native", name) for name in NATIVE_RECEIPTS]
    targets += [("owner", "owner-package/owner-bootstrap.json"),
                ("owner", "bootstrap-results/bootstrap-qualification.json")]
    for role, path in targets:
        require(path in archives[role], "Required original output absent: " + path)
        part, receipt = receipt_lines(role, path, archives[role][path])
        lines.extend(part)
        selected.append(receipt)
    # Reserve 32 KiB for the source/transport/final report; all other output is
    # planned before printing. Required JSON receipts are never silently dropped.
    budget = MAX_LOG_BYTES - 32768
    count = lambda rows: sum(len(row.encode("ascii")) + 1 for row in rows)
    require(count(lines) <= budget - 65536, "Required original receipts exceed stdout bound")
    log_rows = []
    for language in ("en", "uk"):
        path = "installed-nvda/" + language + "/nvda.log"
        require(path in archives["native"], "Required original NVDA log absent")
        raw = archives["native"][path]
        review, ranges = nvda_log_review(raw)
        log_summary[path] = review
        part, receipt = receipt_lines("native", path, raw)
        log_rows.append((path, raw, ranges, part, receipt))
    complete_lines = lines + [line for row in log_rows for line in row[3]]
    if count(complete_lines) <= budget:
        lines = complete_lines
        selected.extend(row[4] for row in log_rows)
        for review in log_summary.values():
            review["stdout"] = "FULL_ORIGINAL"
    else:
        for path, raw, ranges, _, _ in log_rows:
            # Exact bounded slices retain original byte offsets and both the
            # slice digest and the full original digest; no generated excerpt
            # can be mistaken for the complete log.
            allowance, emitted = 16384, []
            for start, end in ranges:
                if allowance <= 0:
                    break
                end = min(end, start + allowance)
                body = raw[start:end]
                part, receipt = receipt_lines("native", path, body, offset=start, full=raw)
                lines.extend(part)
                selected.append(receipt)
                emitted.append([start, end])
                allowance -= len(body)
            if not ranges:
                body = raw[:16384]
                part, receipt = receipt_lines("native", path, body, full=raw)
                lines.extend(part)
                selected.append(receipt)
                emitted.append([0, len(body)])
            log_summary[path].update(stdout="BOUNDED_ORIGINAL_SLICES",
                emitted_ranges=emitted, complete=False, slices_may_omit_relevant_lines=True)
    require(count(lines) <= budget, "Original receipt stdout exceeded planned bound")
    lines.append(json_line("ORIGINAL_NVDA_LOG_SCOPE", log_summary))
    require(count(lines) <= budget, "Original NVDA scope exceeded stdout bound")
    return lines, selected, log_summary, count(lines)


def main(argv=None):
    global DEADLINE
    started = time.monotonic()
    DEADLINE = started + 230.0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    output = args.output.absolute()
    runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(output.parent.resolve(strict=True) == runner_temp,
            "Diagnostic output must be a fresh child of runner temporary storage")
    output.mkdir(exist_ok=False)
    report = dict(schema="resonance.original-owner-artifacts/1", status="FAIL",
        scope="READ_ONLY_ORIGINAL_BYTE_AND_PROVENANCE_ADMISSION",
        reader_source_commit=os.environ.get("GITHUB_SHA"),
        reader_python=sys.version, reader_platform=sys.platform,
        reader_run_id=os.environ.get("GITHUB_RUN_ID"),
        reader_attempt=os.environ.get("GITHUB_RUN_ATTEMPT"),
        original_application=APPLICATION, original_application_tree=APPLICATION_TREE,
        original_controller=CONTROLLER, original_controller_tree=CONTROLLER_TREE,
        transport_git=TRANSPORT_GIT, transport_sha256=TRANSPORT_SHA256,
        archive_payload_executed=False, archive_members_extracted=False,
        application="NOT_INSTALLED", build="NOT_RUN", models="NOT_RUN",
        native_windows_tests_this_job="NOT_RUN", release_mutation_admitted=False,
        status_registry_mutated=False, physical_listening="NOT_RUN",
        signed_release="NOT_CLAIMED", deadline_seconds=230, stdout_limit_bytes=MAX_LOG_BYTES)
    printed = 0

    def retain(name, value):
        (output / name).write_text(json.dumps(value, ensure_ascii=True, sort_keys=True,
            indent=2) + "\n", encoding="ascii")

    def emit(line):
        nonlocal printed
        cost = len(line.encode("ascii")) + 1
        require(printed + cost <= MAX_LOG_BYTES, "Total stdout bound exceeded")
        print(line, flush=True)
        printed += cost

    try:
        require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
                and os.environ.get("GITHUB_EVENT_NAME") == "push"
                and os.environ.get("GITHUB_REF") == "refs/heads/" + BRANCH
                and re.fullmatch("[0-9a-f]{40}", report["reader_source_commit"] or ""),
                "Reader event/source scope differs")
        require(git(root, "rev-parse", "HEAD").decode().strip() == report["reader_source_commit"],
                "Reader checkout differs from the immutable event")
        report["reader_tree"] = git(root, "rev-parse", "HEAD^{tree}").decode().strip()
        reader_raw = Path(__file__).read_bytes()
        require(git_blob(reader_raw) == git(root, "rev-parse",
                "HEAD:carr-library/scripts/read_owner_original_artifacts.py").decode().strip(),
                "Reader working bytes differ from event Git object")
        report["reader_git_blob"] = git_blob(reader_raw)
        report["reader_sha256"] = sha(reader_raw)
        transport_path = root / "carr-library/scripts/retain_owner_release.py"
        transport_raw = transport_path.read_bytes()
        require(len(transport_raw) == TRANSPORT_BYTES and git_blob(transport_raw) == TRANSPORT_GIT
                and sha(transport_raw) == TRANSPORT_SHA256, "Reviewed transport bytes changed")
        spec = importlib.util.spec_from_file_location("res14_original_transport", transport_path)
        transport = importlib.util.module_from_spec(spec)
        exec(compile(transport_raw, str(transport_path), "exec"), transport.__dict__)
        token = os.environ.get("GITHUB_TOKEN", "")
        require(token and "\r" not in token and "\n" not in token, "Read-only token absent")
        client = transport.Client(token, "preflight", report)
        client.deadline = DEADLINE
        require(client.mutations_admitted is False, "Transport mutations must remain disabled")
        entries = source_inventory(args.application)
        archives, manifests = {}, {}
        report["provenance"], report["downloads"] = {}, {}
        with tempfile.TemporaryDirectory(prefix="res14-original-zips-", dir=runner_temp) as temporary:
            temporary = Path(temporary)
            for item in ARTIFACTS:
                role = item["role"]
                report["provenance"][role] = provenance(client, item)
                local = dict(id=item["id"], name="original-" + role + ".zip",
                             bytes=item["bytes"], sha256=item["sha256"])
                report["downloads"][role] = client.download(local, temporary)
                raw = (temporary / local["name"]).read_bytes()
                require(len(raw) == item["bytes"] and sha(raw) == item["sha256"],
                        "Downloaded original ZIP bytes changed")
                archives[role], manifests[role] = archive_bytes(raw)
            retain("provenance.json", report["provenance"])
            retain("member-manifests.json", manifests)
            lines, selected, log_summary, planned_bytes = bounded_original_output(archives, manifests)
            retain("selected-originals.json", selected)
            report["nvda_log_scope"] = log_summary
            report["planned_receipt_stdout_bytes"] = planned_bytes
            for line in lines:
                check_time()
                emit(line)
            report["native_admission"] = verify_native(archives["native"], args.application, entries)
            report["owner_admission"] = verify_owner(archives["owner"], archives["native"], entries)
            report["archives"] = {role:dict(file_members=len(archives[role]),
                total_members=len(manifests[role]),
                expanded_bytes=sum(row["bytes"] for row in manifests[role]),
                all_member_sizes_crc_sha256_verified=True,
                unique_safe_relative_inventory=True) for role in archives}
        require(transport_path.read_bytes() == transport_raw
                and Path(__file__).read_bytes() == reader_raw
                and client.mutations_admitted is False,
                "Reader/transport bytes or mutation state changed")
        require(git(root, "rev-parse", "HEAD").decode().strip() == report["reader_source_commit"],
                "Reader source changed during admission")
        source_inventory(args.application)
        check_time()
        report["status"] = "ORIGINAL_ARCHIVES_ADMITTED"
    except Exception as error:
        message = str(error)[:2048]
        token = os.environ.get("GITHUB_TOKEN", "")
        if token:
            message = message.replace(token, "[redacted]")
        message = re.sub(r"https?://\S+", "[URL omitted]", message)
        report["error"] = dict(type=type(error).__name__, message=message)
    finally:
        report["elapsed_seconds"] = time.monotonic() - started
        report["stdout_before_final_bytes"] = printed
        retain("readback.json", report)
        emit(json_line("ORIGINAL_ARCHIVES_READBACK", report))
    return 0 if report["status"] == "ORIGINAL_ARCHIVES_ADMITTED" else 1


if __name__ == "__main__":
    sys.exit(main())
