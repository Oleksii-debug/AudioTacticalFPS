"""Build a Windows offline wheel bundle using a pre-resolved hash lock.

No dependency resolver, wheel extractor, downloader or installer is reimplemented.
The build uses packaging for wheel/requirement validation; installation uses pip.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
from collections.abc import Mapping
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import tarfile
import sys
from zipfile import ZipFile
from email.parser import BytesParser
from io import BytesIO
from urllib.parse import quote, unquote, urlsplit

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import InvalidVersion, Version


TARGET = "Windows x64 / CPython 3.11"
HERE = Path(__file__).resolve().parent
TAGS = set(cpython_tags((3, 11), abis=["cp311"], platforms=["win_amd64"]))
TAGS.update(compatible_tags((3, 11), interpreter="cp311", platforms=["win_amd64"]))


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def regular(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or path.is_symlink()
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"expected a regular file: {path.name}")
    return path


def read_lock(path):
    """Accept named exact pins and SHA256 only, without executable pip options."""
    maximum = 1024 * 1024
    with regular(path).open("rb") as stream:
        raw_lock = stream.read(maximum + 1)
    if len(raw_lock) > maximum:
        raise ValueError("dependency lock exceeds its byte bound")
    text = raw_lock.decode("utf-8")
    logical = []
    pending = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.endswith("\\"):
            pending += line[:-1] + " "
        else:
            logical.append(pending + line)
            pending = ""
    if pending:
        raise ValueError("incomplete requirements line")
    pins = {}
    for line in logical:
        chunks = line.split()
        req = Requirement(chunks[0])
        specs = list(req.specifier)
        if (req.url or req.extras or req.marker or len(specs) != 1
                or specs[0].operator != "==" or "*" in specs[0].version):
            raise ValueError("a named exact requirement without markers is required")
        name = canonicalize_name(req.name)
        hashes = set()
        for chunk in chunks[1:]:
            match = re.fullmatch(r"--hash=sha256:([0-9a-f]{64})", chunk)
            if not match:
                raise ValueError("unexpected lock option")
            hashes.add(match[1])
        if not hashes or name in pins:
            raise ValueError("missing hashes or duplicate requirement")
        pins[name] = (specs[0].version, hashes)
    if not pins:
        raise ValueError("empty dependency lock")
    return pins


def _archive_path_keys(name):
    """Conservative aliases under Windows and common ZIP path normalization."""
    parts = name.replace("\\", "/").split("/")
    keys = set()
    # ZIP extraction may drop parent segments, while ordinary path resolution
    # may resolve them. Detect either interpretation, not one assumed extractor.
    for resolve_parent in (False, True):
        normalized = []
        for part in parts:
            if not normalized and re.fullmatch(r"[A-Za-z]:", part):
                continue
            part = part.split(":", 1)[0].rstrip(" ")
            if part == "..":
                if resolve_parent and normalized:
                    normalized.pop()
                continue
            part = part.rstrip(" .")
            if part:
                normalized.append(part.casefold())
        keys.add(tuple(normalized))
    return keys


def reject_archive_aliases(archive, names, *, label):
    """Reject aliases and file/directory conflicts involving a selected member."""
    keys = set()
    for name in names:
        variants = _archive_path_keys(name)
        if len(variants) != 1 or variants & keys:
            raise ValueError(f"ambiguous {label} archive member")
        keys.update(variants)
    # Only lengths of selected paths can match a proper ancestor. Avoid
    # quadratic tuple slicing for unrelated deeply nested ZIP entries.
    key_lengths = sorted({len(key) for key in keys if key})
    seen = set()
    for info in archive.infolist():
        variants = _archive_path_keys(info.filename)
        matches = variants & keys
        if matches:
            if len(matches) != 1 or matches & seen or info.is_dir():
                raise ValueError(f"ambiguous {label} archive member")
            seen.update(matches)
        ordinary_directory = info.is_dir() and (info.create_system != 3
            or stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFDIR))
        for key in variants:
            if any(key[:length] in keys for length in key_lengths if length < len(key)):
                raise ValueError(f"ambiguous {label} archive member")
            # Directory spelling alone is not sufficient for a parent member.
            if not ordinary_directory and any(len(member) > len(key) and member[:len(key)] == key
                                              for member in keys):
                raise ValueError(f"ambiguous {label} archive member")


def wheel_metadata(path, *, raw=None, max_members=None, allowed_compression=None):
    name, version, _build, tags = parse_wheel_filename(path.name)
    if not tags.intersection(TAGS):
        raise ValueError(f"wheel does not target {TARGET}: {path.name}")
    expected = "-".join(path.name.split("-")[:2]) + ".dist-info/METADATA"
    with ZipFile(BytesIO(raw) if raw is not None else path) as archive:
        # The audit's preflight count is untrusted. Enforce the parsed count
        # before metadata enumeration, alias normalization or decompression.
        if max_members is not None and len(archive.infolist()) > max_members:
            raise ValueError("wheel license scan exceeds archive-member budget")
        # The wheel's distribution identity lives directly below its root.
        # Vendored packages may retain nested metadata as ordinary payload.
        metadata = [n for n in archive.namelist()
                    if n.count("/") == 1 and n.endswith(".dist-info/METADATA")]
        if metadata != [expected] or archive.getinfo(expected).file_size > 4 * 1024 * 1024:
            raise ValueError("invalid wheel metadata")
        reject_archive_aliases(archive, [expected], label="wheel metadata")
        info = archive.getinfo(expected)
        if (info.orig_filename != expected or info.is_dir()
                or info.external_attr & 0x10
                or (info.create_system == 3 and stat.S_IFMT(info.external_attr >> 16)
                    not in (0, stat.S_IFREG))):
            raise ValueError("expected ordinary wheel metadata")
        # ZipFile.read delegates to ZipExtFile.read(-1). Cap the read before
        # parsing; audit callers also restrict codecs whose decompression API
        # does not honor the requested output length in CPython 3.11.
        if allowed_compression is not None and info.compress_type not in allowed_compression:
            raise ValueError("unsupported wheel metadata compression for bounded audit")
        with archive.open(info) as stream:
            raw_metadata = stream.read(info.file_size + 1)
        if len(raw_metadata) != info.file_size:
            raise ValueError("wheel metadata length differs from its ZIP record")
        parsed = BytesParser().parsebytes(raw_metadata)
    if parsed.defects or any(len(parsed.get_all(field, [])) > 1 for field in (
            "Name", "Version", "Metadata-Version", "Requires-Python", "License",
            "License-Expression")):
        raise ValueError("ambiguous wheel metadata headers")
    if (not isinstance(parsed["Name"], str) or not isinstance(parsed["Version"], str)
            or canonicalize_name(parsed["Name"]) != name or parsed["Version"] != str(version)):
        raise ValueError("wheel name and metadata differ")
    return name, version, parsed


def verify_application_source(wheel, source_commit):
    """Bind a release source claim to the wheel's actual committed payload."""
    spec = importlib.util.spec_from_file_location(
        "carr_source_wheel_verifier", HERE / "source_wheel.py")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    return verifier.verify_application_wheel(wheel, HERE.parent.parent, source_commit)


def verify_native_launcher(directory, source_commit, *, receipt_name="build-evidence.json"):
    """Bind a private candidate's PE and build receipt to committed C sources.

    This verifies the source and build inventory, not Authenticode signatures or
    Windows/NVDA execution. Those remain separate native acceptance gates.
    """
    directory = Path(directory)
    if (directory.is_symlink() or not directory.is_dir()
            or not isinstance(source_commit, str)
            or not re.fullmatch(r"[0-9a-f]{40}", source_commit)):
        raise ValueError("native launcher requires a plain build folder and exact source commit")
    executable = regular(directory / "ResearchLibrary.exe")
    if receipt_name not in {"build-evidence.json", "native-launcher-build.json"}:
        raise ValueError("unsupported native launcher receipt name")
    evidence = regular(directory / receipt_name)
    if executable.stat().st_size > 2 * 1024 * 1024 or evidence.stat().st_size > 1024 * 1024:
        raise ValueError("native launcher build inputs exceed their bounds")
    with executable.open("rb") as stream:
        binary = stream.read(2 * 1024 * 1024 + 1)
    with evidence.open("rb") as stream:
        receipt = stream.read(1024 * 1024 + 1)
    if len(binary) > 2 * 1024 * 1024 or len(receipt) > 1024 * 1024:
        raise ValueError("native launcher build inputs changed or exceed their bounds")

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate native launcher receipt field")
            result[key] = value
        return result

    def invalid_constant(_value):
        raise ValueError("non-finite native launcher receipt value")

    try:
        report = json.loads(receipt.decode("utf-8-sig"), object_pairs_hook=unique_object,
                            parse_constant=invalid_constant)
    except (ValueError, RecursionError):
        raise ValueError("invalid or ambiguous native launcher build receipt") from None
    pending = [(report, 0)]
    while pending:
        value, depth = pending.pop()
        if depth > 64 or (type(value) is float and not float("-inf") < value < float("inf")):
            raise ValueError("invalid or excessively nested native launcher build receipt")
        if isinstance(value, dict):
            pending.extend((item, depth + 1) for item in value.values())
        elif isinstance(value, list):
            pending.extend((item, depth + 1) for item in value)
    if (not isinstance(report, dict) or type(report.get("schema")) is not int or report["schema"] != 1
            or report.get("release_status") != "unsigned-private-candidate"):
        raise ValueError("unsupported native launcher build receipt")
    identities = report.get("source_sha256")
    required = {"launcher.c", "launcher_core.h", "launcher.rc", "launcher.manifest"}
    allowed = required | {"windows_child_probe.c", "build_msvc.ps1", "probe_pe.py",
                          "build_launcher.py", "toolchain.lock.json"}
    if (not isinstance(identities, dict) or not required <= identities.keys()
            or not identities.keys() <= allowed):
        raise ValueError("incomplete or unexpected native launcher source inventory")
    # Source admission never authorizes fetching absent partial-clone blobs.
    environment = dict(os.environ, GIT_NO_LAZY_FETCH='1',
                       GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='')
    for name, expected in identities.items():
        try:
            source = subprocess.check_output([
                "git", "--no-replace-objects", "-C", str(HERE.parent.parent), "show",
                f"{source_commit}:carr-library/packaging/native-launcher/{name}"],
                stderr=subprocess.PIPE, timeout=30, env=environment)
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise ValueError("native launcher source commit cannot be verified locally") from None
        if hashlib.sha256(source).hexdigest() != expected:
            raise ValueError("native launcher source differs from the selected commit")
    spec = importlib.util.spec_from_file_location(
        "carr_launcher_pe", HERE / "native-launcher" / "probe_pe.py")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    pe = verifier.inspect_pe_bytes(binary, executable.name)
    expected = hashlib.sha256(binary).hexdigest()
    recorded_pe = report.get("pe")
    if (pe["sha256"] != expected or not isinstance(recorded_pe, dict)
            or recorded_pe.get("sha256") != expected
            or any(key not in pe or type(value) is not type(pe[key]) or value != pe[key]
                   for key, value in recorded_pe.items())):
        raise ValueError("native launcher differs from its build receipt")
    return binary, receipt



SPELLCHECK_NAME = "spylls-0.1.7+carr.1-py2.py3-none-any.whl"
SPELLCHECK_SHA256 = "10b65cc18b2166c2fe4ae2aba1ee0839e7a0a4a0f5aa2a76d13ec653f9c71b66"
SPELLCHECK_SIZE = 224323


def _component_bytes(path, maximum=65536):
    path = regular(Path(path))
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    if not 0 < len(raw) <= maximum:
        raise ValueError("optional spelling metadata exceeds its byte bound")
    return raw


def spellcheck_snapshot(wheel):
    """Admit one exact code-only component before any bundle is sealed."""
    wheel = regular(Path(wheel))
    raw = _component_bytes(wheel, SPELLCHECK_SIZE)
    if (wheel.name != SPELLCHECK_NAME or len(raw) != SPELLCHECK_SIZE
            or hashlib.sha256(raw).hexdigest() != SPELLCHECK_SHA256):
        raise ValueError("spelling requires the exact reviewed code-only wheel")
    name, version, metadata = wheel_metadata(wheel, raw=raw)
    if (name != "spylls" or str(version) != "0.1.7+carr.1"
            or metadata.get_all("Requires-Dist", []) or metadata["License"] != "MPL-2.0"):
        raise ValueError("the optional spelling wheel metadata changed")
    expected = {"spylls": ("0.1.7+carr.1", {SPELLCHECK_SHA256})}
    if read_lock(HERE / "spellcheck.lock") != expected:
        raise ValueError("the optional spelling component lock changed")
    manifest_raw = _component_bytes(HERE.parent / "src/carr_library/reader/spellcheck_backend.json")
    manifest = json.loads(manifest_raw)
    if (set(manifest) != {"wheel", "size", "sha256", "provenance"}
            or manifest["wheel"] != SPELLCHECK_NAME or manifest["size"] != SPELLCHECK_SIZE
            or manifest["sha256"] != SPELLCHECK_SHA256):
        raise ValueError("the optional spelling source manifest changed")
    prefix = "spylls-0.1.7+carr.1.dist-info/"
    with ZipFile(BytesIO(raw)) as archive:
        names = archive.namelist()
        if any(value.endswith((".aff", ".dic")) for value in names):
            raise ValueError("a language dictionary must not be included in the code-only component")
        provenance = json.loads(archive.read(prefix + "CARR_REPACK.json"))
        if provenance != manifest["provenance"] or provenance["license"] != "MPL-2.0":
            raise ValueError("spelling source provenance differs from the reviewed wheel")
        sources = provenance["unchanged_python_sha256"]
        if len(sources) != 21 or set(sources) != {value for value in names if value.endswith(".py")}:
            raise ValueError("the optional spelling source inventory changed")
        if any(hashlib.sha256(archive.read(path)).hexdigest() != expected for path, expected in sources.items()):
            raise ValueError("the optional spelling source checksum changed")
        notice = archive.read(prefix + "LICENSE")
    component_raw = _component_bytes(HERE / "spellcheck-sbom.json")
    component, dependency = _load_spellcheck_sbom(component_raw)
    return dict(wheel=wheel, version=version, metadata=metadata, manifest=manifest_raw,
                sbom=component_raw, component=component, dependency=dependency, notice=notice)



def _load_spellcheck_sbom(component_raw):
    component_bom = load_runtime_sbom(component_raw, label="optional spelling SBOM")
    validate_runtime_sbom(component_bom, {"spylls": ("0.1.7+carr.1", {SPELLCHECK_SHA256})})
    components, dependencies = component_bom.get("components"), component_bom.get("dependencies")
    if (component_bom.get("bomFormat") != "CycloneDX" or component_bom.get("specVersion") != "1.5"
            or type(components) is not list or len(components) != 1
            or type(dependencies) is not list or len(dependencies) != 1):
        raise ValueError("the optional spelling SBOM is invalid")
    component, dependency = components[0], dependencies[0]
    if (component.get("name") != "spylls" or component.get("version") != "0.1.7+carr.1"
            or component.get("licenses") != [{"license": {"id": "MPL-2.0"}}]
            or component.get("hashes") != [{"alg": "SHA-256", "content": SPELLCHECK_SHA256}]
            or component.get("bom-ref") != "pypi:spylls@0.1.7+carr.1"
            or dependency != {"ref": component["bom-ref"], "dependsOn": []}):
        raise ValueError("the optional spelling SBOM differs from its exact code pin")
    return component, dependency


def spellcheck_sbom_bytes(bom, spelling, pins):
    """Extend a validated base inventory without editing its source objects."""
    reference = spelling["component"]["bom-ref"]
    components, dependencies = bom["components"], bom.get("dependencies", [])
    refs = [item["bom-ref"] for item in components if "bom-ref" in item]
    if (type(dependencies) is not list or reference in refs
            or any(canonicalize_name(item["name"]) == "spylls" for item in components)
            or any(type(row) is not dict or row.get("ref") == reference for row in dependencies)):
        raise ValueError("the runtime SBOM already has an ambiguous spelling reference")
    result = dict(bom, components=components + [spelling["component"]],
                  dependencies=dependencies + [spelling["dependency"]])
    validate_runtime_sbom(result, dict(pins, spylls=("0.1.7+carr.1", {SPELLCHECK_SHA256})))
    return (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("utf-8")


def validate_runtime_sbom(bom, pins):
    """Check the inventory and any supplied digest/graph evidence before sealing."""
    # CycloneDX 1.5 hash vocabulary and the exact hexadecimal digest widths.
    # Non-SHA-256 rows are syntax-checked, not additional trust authorities.
    hash_lengths = {"MD5": 32, "SHA-1": 40, "SHA-256": 64, "SHA-384": 96,
                    "SHA-512": 128, "SHA3-256": 64, "SHA3-384": 96, "SHA3-512": 128,
                    "BLAKE2b-256": 64, "BLAKE2b-384": 96, "BLAKE2b-512": 128,
                    "BLAKE3": 64}
    expected = {(name, version) for name, (version, _hashes) in pins.items()}
    if (not isinstance(bom, dict) or bom.get("bomFormat") != "CycloneDX"
            or bom.get("specVersion") != "1.5" or type(bom.get("components")) is not list):
        raise ValueError("runtime SBOM does not match the dependency lock")
    components = bom["components"]
    actual, refs = set(), set()
    for item in components:
        if (type(item) is not dict or type(item.get("name")) is not str
                or type(item.get("version")) is not str):
            raise ValueError("runtime SBOM does not match the dependency lock")
        if "components" in item and (type(item["components"]) is not list or item["components"]):
            raise ValueError("runtime SBOM nested component inventory is not supported")
        name = canonicalize_name(item["name"])
        identity = (name, item["version"])
        if identity in actual:
            raise ValueError("duplicate runtime SBOM component or reference")
        actual.add(identity)
        if identity not in expected:
            raise ValueError("runtime SBOM does not match the dependency lock")
        # The selected Python wheel identity must also match any supplied PURL.
        # The supported flat inventory uses canonical PyPI URLs without qualifiers.
        encoded_version = quote(item["version"], safe="")
        if "purl" in item and item["purl"] != f"pkg:pypi/{name}@{encoded_version}":
            raise ValueError("runtime SBOM package URL does not match the dependency lock")
        if "bom-ref" in item:
            ref = item["bom-ref"]
            if type(ref) is not str or not ref.strip() or ref in refs:
                raise ValueError("duplicate or invalid runtime SBOM component reference")
            refs.add(ref)
        if "hashes" in item:
            hashes = item["hashes"]
            if type(hashes) is not list:
                raise ValueError("invalid runtime SBOM hashes")
            for row in hashes:
                if (type(row) is not dict or set(row) != {"alg", "content"}
                        or type(row.get("alg")) is not str or type(row.get("content")) is not str
                        or row["alg"] not in hash_lengths
                        or len(row["content"]) != hash_lengths[row["alg"]]
                        or not re.fullmatch(r"[0-9a-fA-F]+", row["content"])):
                    raise ValueError("invalid runtime SBOM hashes")
                if row["alg"] == "SHA-256" and row["content"].lower() not in pins[name][1]:
                    raise ValueError("runtime SBOM hash is not admitted by the dependency lock")
    if actual != expected:
        raise ValueError("runtime SBOM does not match the dependency lock")
    metadata = bom.get("metadata", {})
    if type(metadata) is not dict or type(metadata.get("component", {})) is not dict:
        raise ValueError("invalid runtime SBOM root metadata")
    root_component = metadata.get("component", {})
    if "components" in root_component and (type(root_component["components"]) is not list
                                            or root_component["components"]):
        raise ValueError("runtime SBOM nested component inventory is not supported")
    root = root_component.get("bom-ref")
    if "bom-ref" in metadata.get("component", {}):
        if type(root) is not str or not root.strip() or root in refs:
            raise ValueError("invalid runtime SBOM root reference")
    graph = bom.get("dependencies", [])
    if type(graph) is not list:
        raise ValueError("invalid runtime SBOM dependency graph")
    if graph and len(refs) != len(components):
        raise ValueError("runtime SBOM graph requires component references")
    origins = refs | ({root} if root is not None else set())
    seen = set()
    for row in graph:
        if type(row) is not dict or type(row.get("ref")) is not str:
            raise ValueError("invalid runtime SBOM dependency graph")
        origin = row["ref"]
        targets = row.get("dependsOn", [])
        if (origin not in origins or origin in seen or type(targets) is not list
                or any(type(target) is not str or target not in refs for target in targets)
                or len(targets) != len(set(targets))):
            raise ValueError("invalid runtime SBOM dependency graph")
        seen.add(origin)


def validate_selected_sbom(bom, selected, inventory):
    """Reject supplied SHA-256 evidence that excludes the actual selected wheel.

    An upstream resolver inventory may omit hashes; the exact selected digest
    is then supplied by install.lock and the sealed bundle manifest. Do not
    invent missing license or hash evidence or rewrite the reviewed source SBOM.
    """
    for component in bom["components"]:
        name = canonicalize_name(component["name"])
        path, version, _metadata = selected[name]
        if str(version) != component["version"]:
            raise ValueError("runtime SBOM version differs from the selected wheel")
        digests = {row["content"].lower() for row in component.get("hashes", [])
                   if row["alg"] == "SHA-256"}
        if digests and inventory[path.name] not in digests:
            raise ValueError("runtime SBOM SHA-256 evidence excludes the selected wheel")


def load_runtime_sbom(raw, *, label="runtime SBOM"):
    """Reject ambiguous JSON before any consumer can choose different values."""
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate {label} JSON key")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError(f"non-finite {label} JSON number")

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            invalid_constant(value)
        return number

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                      parse_constant=invalid_constant, parse_float=finite_float)


MAX_WHEEL_NOTICE_BYTES = 4 * 1024 * 1024
MAX_WHEEL_NOTICE_TOTAL = 32 * 1024 * 1024
MAX_WHEEL_NOTICE_RECORDS = 128


def notice_text_candidate(text):
    """Conservative text screening, not an assessment of license terms."""
    if any((ord(char) < 32 or 127 <= ord(char) <= 159)
           and char not in "\t\n\r\f" for char in text):
        return False
    # Flag directional overrides/legacy embeddings and explicit corruption
    # markers for review; ordinary RTL marks, isolates and joiners remain valid.
    if any(0x202a <= ord(char) <= 0x202e or ord(char) == 0xfffd
           or 0xfdd0 <= ord(char) <= 0xfdef or ord(char) & 0xffff in (0xfffe, 0xffff)
           or 0xd800 <= ord(char) <= 0xdfff for char in text):
        return False
    return any(char.isalpha() for char in text)


def _notice_source_is_pinned(source, commit):
    if (not isinstance(source, str) or not 0 < len(source) <= 2048
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 or c == "\\" for c in source)):
        return False
    try:
        url = urlsplit(source)
        if (url.scheme != "https" or not url.hostname
                or url.username is not None or url.password is not None
                or url.port not in (None, 443) or url.query or url.fragment
                or not url.path.startswith("/")):
            return False
        segments = url.path[1:].split("/")
        if commit not in segments[:-1]:
            return False
        for segment in segments:
            # Keep the literal revision from being removed or reinterpreted
            # by path normalization or decoding. This is a lexical check only.
            if not segment or re.search(r"%(?![0-9A-Fa-f]{2})", segment):
                return False
            decoded = unquote(segment, errors="strict")
            if (decoded in (".", "..")
                    or any(c in "/\\%?#" or ord(c) < 32 or 127 <= ord(c) <= 159
                           for c in decoded)):
                return False
        return True
    except ValueError:
        return False


def _canonical_notice_version(value):
    if type(value) is not str or not 0 < len(value) <= 128:
        return False
    try:
        return str(Version(value)) == value
    except InvalidVersion:
        return False


def copy_wheel_notices(notices_root, selected_versions, staged):
    """Seal notices and return the admitted records and exact staged file hashes."""
    if (not isinstance(selected_versions, Mapping)
            or any(not _canonical_notice_version(version) for version in selected_versions.values())):
        raise ValueError("invalid selected wheel notice version")
    with regular(notices_root / "SOURCES.json").open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("wheel notice inventory exceeds its byte bound")
    notices = load_runtime_sbom(raw, label="wheel notice inventory")
    if type(notices) is not list or len(notices) > MAX_WHEEL_NOTICE_RECORDS:
        raise ValueError("invalid wheel notice inventory")
    included, filenames, known, matched = [], set(), set(), set()
    for record in notices:
        if (type(record) is not dict
                or set(record) != {"component", "version", "file", "sha256", "commit", "source"}
                or any(type(value) is not str for value in record.values())
                or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", record["component"])
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}-LICENSE\.txt", record["file"])
                or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])
                or record["file"].lower() in filenames):
            raise ValueError("invalid or duplicate wheel notice identity")
        if not _canonical_notice_version(record["version"]):
            raise ValueError("invalid wheel notice version")
        if (not re.fullmatch(r"[0-9a-f]{40}", record["commit"])
                or not _notice_source_is_pinned(record["source"], record["commit"])):
            raise ValueError("invalid wheel notice provenance")
        filenames.add(record["file"].lower())
        component = record["component"]
        if component in selected_versions:
            known.add(component)
            if record["version"] == selected_versions[component]:
                included.append(record)
                matched.add(component)
    if known != matched:
        raise ValueError("supplemental notice does not match selected wheel version")
    # Admit all selected source bytes before creating any staged notice file.
    snapshots, total = [], 0
    for record in included:
        with regular(notices_root / record["file"]).open("rb") as stream:
            body = stream.read(MAX_WHEEL_NOTICE_BYTES + 1)
        total += len(body)
        if len(body) > MAX_WHEEL_NOTICE_BYTES or total > MAX_WHEEL_NOTICE_TOTAL:
            raise ValueError("wheel notice exceeds its byte bound")
        if hashlib.sha256(body).hexdigest() != record["sha256"]:
            raise ValueError("wheel notice differs from its reviewed source checksum")
        try:
            text = body.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("wheel notice is not an ordinary UTF-8 text document") from exc
        if not notice_text_candidate(text):
            raise ValueError("wheel notice is blank or not an ordinary text document")
        snapshots.append((record, body))
    approved = {}
    if snapshots:
        notices_destination = staged / "notices" / "wheels"
        notices_destination.mkdir(parents=True, exist_ok=True)
        for record, body in snapshots:
            target = notices_destination / record["file"]
            with target.open("xb") as stream:
                if stream.write(body) != len(body):
                    raise OSError("short wheel notice write")
        for record, _body in snapshots:
            if sha256(regular(notices_destination / record["file"])) != record["sha256"]:
                raise ValueError("wheel notice differs from its reviewed source checksum")
        # Retain the previous platform-specific newline representation, but
        # bind the staged manifest to the exact approved records, not just
        # a later inventory hash of whatever bytes happened to be written.
        manifest = notices_destination / "SOURCES.json"
        expected = (json.dumps(included, indent=2) + "\n").replace("\n", os.linesep).encode("utf-8")
        with manifest.open("xb") as stream:
            if stream.write(expected) != len(expected):
                raise OSError("short wheel notice inventory write")
        with regular(manifest).open("rb") as stream:
            if stream.read(len(expected) + 1) != expected:
                raise OSError("wheel notice inventory differs from approved records")
        approved = {f"notices/wheels/{record['file']}": record["sha256"]
                    for record in included}
        approved["notices/wheels/SOURCES.json"] = hashlib.sha256(expected).hexdigest()
    return included, approved


def publish_bundle(stage, output):
    """Reuse the source-tree exclusive rename without importing app startup."""
    source = Path(__file__).resolve().parents[1] / "src/carr_library/file_publication.py"
    spec = importlib.util.spec_from_file_location("carr_bundle_publication", source)
    publication = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publication)
    publication.publish_directory_no_replace(stage, output)


def admitted_staged_inventory(staged, inventory, install_bytes, *, sbom_bytes=None,
                              omit_manifest=False, notice_inventory=None):
    """Seal regular staged files and retain the original wheel/lock/notice authority."""
    files = {}
    for path in sorted(staged.rglob("*")):
        info = path.lstat()
        if (path.is_symlink()
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("unexpected link in staged bundle")
        if stat.S_ISDIR(info.st_mode):
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("unexpected non-private file in staged bundle")
        relative = path.relative_to(staged).as_posix()
        if omit_manifest and relative == "bundle-manifest.json":
            continue
        files[relative] = sha256(path)
    expected_wheels = {f"wheelhouse/{name}": digest for name, digest in inventory.items()}
    if ({path.name for path in (staged / "wheelhouse").iterdir()} != set(inventory)
            or {name: digest for name, digest in files.items() if name.startswith("wheelhouse/")}
            != expected_wheels):
        raise ValueError("staged wheel inventory differs from admission")
    if files.get("install.lock") != hashlib.sha256(install_bytes).hexdigest():
        raise ValueError("staged install lock differs from admission")
    expected_sbom = None if sbom_bytes is None else hashlib.sha256(sbom_bytes).hexdigest()
    if files.get("runtime-sbom.cdx.json") != expected_sbom:
        raise ValueError("staged runtime SBOM differs from admission")
    if notice_inventory is not None:
        # Match Windows-equivalent paths, but compare the original names.
        # An alternate spelling must not introduce an unapproved notice.
        actual_notices = {
            name: digest for name, digest in files.items()
            if any(key[:2] == ("notices", "wheels") for key in _archive_path_keys(name))
        }
        if actual_notices != notice_inventory:
            raise ValueError("staged wheel notice inventory differs from admission")
    return files


def build_bundle(wheel, wheelhouse, lock, output, python_archive=None,
                 model_dir=None, model_manifest=None, sbom=None, source_commit=None, ocr_dir=None,
                 ocr_source_archive=None, audio_dir=None, launcher_dir=None, *, spellcheck_wheel=None):
    wheel, wheelhouse, lock, output = map(Path, (wheel, wheelhouse, lock, output))
    if output.exists() or output.is_symlink():
        raise ValueError("output must be a new directory")
    if source_commit is not None and not re.fullmatch(r"[0-9a-f]{40}", source_commit):
        raise ValueError("source commit must be a full lowercase Git SHA")
    launcher_snapshot = None
    if launcher_dir is not None:
        if python_archive is None:
            raise ValueError("native launcher requires the complete bundled Python runtime")
        launcher_snapshot = verify_native_launcher(launcher_dir, source_commit)
    if wheelhouse.is_symlink() or not wheelhouse.is_dir():
        raise ValueError("expected a dedicated wheel directory")
    pins = read_lock(lock)
    if 'spylls' in pins:
        raise ValueError('Select the separate reviewed spelling component; keep the base lock unchanged.')
    spelling = spellcheck_snapshot(spellcheck_wheel) if spellcheck_wheel is not None else None
    if spelling is not None and sbom is None:
        raise ValueError('Optional spelling requires the matching base runtime SBOM.')
    sbom_bytes = None
    if sbom is not None:
        sbom = regular(Path(sbom))
        # Seal the very bytes whose dependency inventory was validated.
        # Do not re-open a mutable input later in the build.
        with sbom.open("rb") as stream:
            sbom_bytes = stream.read(4 * 1024**2 + 1)
        if len(sbom_bytes) > 4 * 1024**2:
            raise ValueError("runtime SBOM exceeds its byte bound")
        bom = load_runtime_sbom(sbom_bytes)
        validate_runtime_sbom(bom, pins)
        if spelling is not None:
            sbom_bytes = spellcheck_sbom_bytes(bom, spelling, pins)
    selected = {}
    inventory = {}
    for path in sorted(wheelhouse.iterdir()):
        regular(path)
        if path.suffix != ".whl":
            raise ValueError("wheelhouse must contain wheels only")
        name, version, _build, _tags = parse_wheel_filename(path.name)
        digest = sha256(path)
        if name not in pins or str(version) != pins[name][0] or digest not in pins[name][1]:
            raise ValueError(f"wheel not admitted by dependency lock: {path.name}")
        if name in selected:
            raise ValueError("more than one wheel for a dependency")
        selected[name] = (path, version, None)
        inventory[path.name] = digest
    if set(selected) != set(pins):
        raise ValueError("incomplete wheelhouse")
    if spelling is not None:
        selected["spylls"] = (spelling["wheel"], spelling["version"], spelling["metadata"])
        inventory[SPELLCHECK_NAME] = SPELLCHECK_SHA256
    if sbom_bytes is not None:
        validate_selected_sbom(load_runtime_sbom(sbom_bytes), selected, inventory)
    regular(wheel)
    name, version, _build, _tags = parse_wheel_filename(wheel.name)
    if name != "universal-research-library" or name in selected:
        raise ValueError("expected the application wheel")
    source_evidence = (verify_application_source(wheel, source_commit)
                       if source_commit is not None else None)
    selected[name] = (wheel, version, None)
    # Retain the digest of the exact bytes inspected by the source verifier.
    # A concurrent build can replace this fixed-name wheel before copying it;
    # the existing copy-time comparison must reject that replacement.
    inventory[wheel.name] = (source_evidence["wheel_sha256"]
                            if source_evidence is not None else sha256(wheel))
    if python_archive is not None:
        python_archive = regular(Path(python_archive))
        with regular(HERE / "windows-python.json").open("rb") as stream:
            runtime_bytes = stream.read(1024 * 1024 + 1)
        if len(runtime_bytes) > 1024 * 1024:
            raise ValueError("Python runtime provenance exceeds its build budget")
        runtime = json.loads(runtime_bytes.decode("utf-8"))
        if sha256(python_archive) != runtime["download"]["sha256"]:
            raise ValueError("Python runtime archive checksum mismatch")
    if (model_dir is None) != (model_manifest is None):
        raise ValueError("supply both model directory and model manifest")
    if model_dir is not None:
        if "fastembed" not in selected:
            raise ValueError("model bundle requires the semantic dependency lock")
        # Use the same pinned verifier as the application, without importing the
        # optional FastEmbed engine or downloading model data during packaging.
        source_root = str(HERE.parent / "src")
        if source_root not in sys.path:
            sys.path.insert(0, source_root)
        from carr_library.semantic import verify_model_bundle
        model_dir, model_manifest = Path(model_dir), regular(Path(model_manifest))
        verify_model_bundle(model_dir, model_manifest)
    if ocr_dir is not None:
        source_root = str(HERE.parent / "src")
        if source_root not in sys.path:
            sys.path.insert(0, source_root)
        from carr_library.extract.ocr_runtime import verify_ocr_bundle
        ocr_dir = Path(ocr_dir)
        verify_ocr_bundle(ocr_dir)
        ocr_manifest = json.loads((ocr_dir / "ocr-manifest.json").read_text(encoding="utf-8"))
        if ocr_manifest.get("target") != "win_amd64":
            raise ValueError("OCR runtime does not target Windows x64")
        source_identity = ocr_manifest.get("provenance", {}).get("corresponding_source")
        if source_identity is not None:
            if ocr_source_archive is None:
                raise ValueError("OCR runtime requires its corresponding-source archive")
            ocr_source_archive = regular(Path(ocr_source_archive))
            if (not isinstance(source_identity, dict)
                    or source_identity.get("size") != ocr_source_archive.stat().st_size
                    or source_identity.get("sha256") != sha256(ocr_source_archive)):
                raise ValueError("OCR corresponding-source archive checksum mismatch")
        elif ocr_source_archive is not None:
            raise ValueError("OCR source archive is not declared in its runtime provenance")
    elif ocr_source_archive is not None:
        raise ValueError("OCR source archive requires the OCR runtime")

    if audio_dir is not None:
        source_root = str(HERE.parent / "src")
        if source_root not in sys.path:
            sys.path.insert(0, source_root)
        from carr_library.audio.runtime import ARCHIVE_MEMBERS, verify_runtime
        audio_dir = Path(audio_dir)
        verify_runtime(audio_dir)
        # Preserve these exact bytes; the copied snapshot is independently
        # verified again before the final bundle inventory is sealed.
        audio_manifest_bytes = regular(audio_dir / "ffmpeg-runtime.json").read_bytes()
        if len(audio_manifest_bytes) > 1024 * 1024:
            raise ValueError("audio runtime manifest exceeds its build budget")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="carr-bundle-", dir=output.parent) as scratch:
        staged = Path(scratch) / "bundle"
        staged.mkdir()
        staged_wheels = staged / "wheelhouse"
        staged_wheels.mkdir()
        install = []
        staged_selected = {}
        for name, (source, version, _metadata) in sorted(selected.items()):
            destination = staged_wheels / source.name
            shutil.copyfile(regular(source), destination)
            if sha256(destination) != inventory[source.name]:
                raise ValueError("wheel changed during bundle assembly")
            staged_name, staged_version, metadata = wheel_metadata(destination)
            if (staged_name, staged_version) != (name, version):
                raise ValueError("staged wheel identity differs from admission")
            staged_selected[name] = (destination, version, metadata)
            if name == "universal-research-library":
                with ZipFile(destination) as archive:
                    if "carr_library/__main__.py" not in archive.namelist():
                        raise ValueError("application wheel has no production entrypoint")
            install.append(f"{name}=={version} --hash=sha256:{inventory[source.name]}")
        # Validate active Windows requirements from every wheel. Pip performs the
        # actual offline resolution again at install time; this is a build preflight.
        environment = default_environment()
        environment.update(os_name="nt", sys_platform="win32", platform_system="Windows",
                           platform_machine="AMD64", python_version="3.11",
                           python_full_version="3.11.0", implementation_name="cpython",
                           platform_python_implementation="CPython", extra="")
        for _path, _version, metadata in staged_selected.values():
            for raw in metadata.get_all("Requires-Dist", []):
                req = Requirement(raw)
                if req.marker and not req.marker.evaluate(environment):
                    continue
                dependency = staged_selected.get(canonicalize_name(req.name))
                if req.url or dependency is None or dependency[1] not in req.specifier:
                    raise ValueError(f"unsatisfied Windows dependency: {req}")

        install_bytes = ("\n".join(install) + "\n").encode("utf-8")
        (staged / "install.lock").write_bytes(install_bytes)
        if python_archive is not None:
            unpacked = staged / "_python"
            runtime_input = staged / "_python-input.tar.gz"
            shutil.copyfile(regular(python_archive), runtime_input)
            if sha256(runtime_input) != runtime["download"]["sha256"]:
                raise ValueError("Python runtime archive changed during bundle assembly")
            with tarfile.open(runtime_input, "r:gz") as archive:
                members = archive.getmembers()
                if len(members) > 50000 or sum(m.size for m in members) > 512 * 1024 * 1024:
                    raise ValueError("Python runtime archive exceeds the build limit")
                for member in members:
                    parts = Path(member.name).parts
                    if (not parts or parts[0] != "python" or ".." in parts
                            or not (member.isfile() or member.isdir())):
                        raise ValueError("unexpected Python runtime archive member")
                archive.extractall(unpacked, filter="data")
            shutil.move(str(unpacked / "python"), staged / "runtime")
            unpacked.rmdir()
            runtime_input.unlink()
            (staged / "python-provenance.json").write_bytes(runtime_bytes)
            shutil.copytree(HERE / "runtime-notices", staged / "notices" / "python")
        if launcher_snapshot is not None:
            (staged / "ResearchLibrary.exe").write_bytes(launcher_snapshot[0])
            (staged / "native-launcher-build.json").write_bytes(launcher_snapshot[1])
        if model_dir is not None:
            destination = staged / "models" / "minilm"
            destination.mkdir(parents=True)
            for source in model_dir.iterdir():
                shutil.copyfile(source, destination / source.name)
            manifest_path = destination.parent / "minilm-manifest.json"
            shutil.copyfile(model_manifest, manifest_path)
            verify_model_bundle(destination, manifest_path)
            shutil.copyfile(HERE / "MODEL_LICENSE.txt", destination.parent / "MODEL_LICENSE.txt")
        _, notice_inventory = copy_wheel_notices(
            HERE / "wheel-notices",
            {name: str(version) for name, (_, version, _) in selected.items()}, staged)
        if ocr_dir is not None:
            # The runtime verifier validates every payload file and rejects
            # links and unlisted additions. Copy only its admitted inventory.
            destination = staged / "ocr"
            destination.mkdir()
            for name in (*ocr_manifest["files"], "ocr-manifest.json"):
                target = destination / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(regular(ocr_dir / name), target)
            verify_ocr_bundle(destination)
            if ocr_source_archive is not None:
                source_destination = staged / "ocr-corresponding-source.tar"
                shutil.copyfile(ocr_source_archive, source_destination)
                if sha256(source_destination) != source_identity["sha256"]:
                    raise ValueError("OCR source archive changed during bundle assembly")
        if audio_dir is not None:
            destination = staged / "audio-runtime"
            destination.mkdir()
            for name in ARCHIVE_MEMBERS:
                (destination / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(regular(audio_dir / name), destination / name)
            (destination / "ffmpeg-runtime.json").write_bytes(audio_manifest_bytes)
            verify_runtime(destination)
        for name in ("install_windows.py", "Install.cmd", "ResearchLibrary.cmd", "CheckInstallation.cmd",
                     "SetupLocalAudio.cmd", "SetupOnThisPC.cmd", "Setup.cmd", "SetupUkrainianVoices.cmd",
                     "SetupLocalModel.cmd", "StartLocalModel.cmd",
                     "SetupLocalResearchModel.cmd", "StartLocalResearchModel.cmd",
                     "SetupLocalTranslator.cmd", "StartLocalTranslator.cmd", "SetupCpuVoice.cmd",
                     "SetupRetrievalResource.cmd"):
            shutil.copyfile(regular(HERE / name), staged / name)
        # This adds only the explicit local setup source flow. Runtime archives
        # and audio payloads remain outside transferable core bundles.
        audio_setup = staged / "tools" / "audio-setup"
        (audio_setup / "audio-runtime").mkdir(parents=True)
        for name in ("setup_local_audio.py", "prepare_ffmpeg_runtime.py"):
            shutil.copyfile(regular(HERE / name), audio_setup / name)
        shutil.copyfile(regular(HERE / "audio-runtime" / "source-lock.json"),
                        audio_setup / "audio-runtime" / "source-lock.json")
        shutil.copyfile(regular(HERE.parent / "docs" / "LOCAL_AUDIO_SETUP.md"),
                        staged / "LOCAL_AUDIO_SETUP.txt")
        # The prerequisite helper contains only first-party source. Microsoft's
        # installer is acquired on the end user's machine after confirmation.
        native_setup = staged / "tools" / "native-setup"
        native_setup.mkdir(parents=True)
        shutil.copyfile(regular(HERE / "setup_local_native.py"),
                        native_setup / "setup_local_native.py")
        shutil.copyfile(regular(HERE.parent / "docs" / "LOCAL_NATIVE_SETUP.md"),
                        staged / "LOCAL_NATIVE_SETUP.txt")
        # Optional speech setup uses the installed controller, then prepares a
        # new external runtime. Only reviewed source helpers/notices ship here;
        # no model weights, downloaded wheels or automatic registrations.
        speech_setup = staged / "tools" / "piper-setup"
        (speech_setup / "native-runtime").mkdir(parents=True)
        for name in ("setup_local_piper.py", "prepare_native_runtime.py"):
            shutil.copyfile(regular(HERE / name), speech_setup / name)
        for name in ("source-lock.json", "pe-compatibility.json", "README.txt"):
            shutil.copyfile(regular(HERE / "native-runtime" / name),
                            speech_setup / "native-runtime" / name)
        speech_notices = speech_setup / "runtime-notices"
        speech_notices.mkdir()
        for source_notice in sorted((HERE / "runtime-notices").iterdir()):
            shutil.copyfile(regular(source_notice), speech_notices / source_notice.name)
        shutil.copyfile(regular(HERE.parent / "docs" / "UKRAINIAN_VOICES_SETUP.txt"),
                        staged / "UKRAINIAN_VOICES_SETUP.txt")
        shutil.copyfile(regular(HERE.parent / "docs" / "SAPI4_COMPATIBILITY_UK.md"),
                        staged / "SAPI4_COMPATIBILITY_UK.txt")
        # Only the explicit model controller and original notices ship here.
        # Qwen weights/runtime download into a new external folder after consent.
        model_setup = staged / "tools" / "qwen-setup"
        model_setup.mkdir(parents=True)
        shutil.copyfile(regular(HERE / "setup_local_model.py"), model_setup / "setup_local_model.py")
        for name in ("source-lock.json", "LLAMA_LICENSE.txt", "LLVM_LICENSE.txt",
                     "QWEN_LICENSE.txt", "QWEN_MODEL_CARD.md"):
            shutil.copyfile(regular(HERE / "qwen-setup" / name), model_setup / name)
        for name in ("LOCAL_MODEL_SETUP_UK.txt", "LOCAL_MODEL_SETUP_EN.txt"):
            shutil.copyfile(regular(HERE.parent / "docs" / name), staged / name)
        # Preserve the existing producer's fixed source-relative layout. Only
        # source, pins and notices ship; its owned worker acquires exact resources
        # into two explicitly chosen external folders under the existing bounds.
        retrieval_setup = staged / "tools" / "p8-setup"
        for relative in (
                "packaging/prepare_p8_windows.py", "packaging/p8-setup/source-lock.json",
                "src/carr_library/p8_resource_transform.py",
                "src/carr_library/audio/windows_job.py",
                "src/carr_library/semantic_p8_registry.py",
                "src/carr_library/file_publication.py",
                "scripts/prepare_p8_qwen3_scoring_head.py",
                "packaging/wheel-notices/flatbuffers-LICENSE.txt",
                "src/carr_library/__init__.py", "src/carr_library/offline_policy.py",
                "src/carr_library/audio/__init__.py", "src/carr_library/audio/cleanup.py",
                "src/carr_library/audio/capture_types.py", "src/carr_library/installation_lease.py"):
            target = retrieval_setup / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(regular(HERE.parent / relative), target)
        shutil.copyfile(regular(HERE.parent / "docs" / "LOCAL_RETRIEVAL_RESOURCE_SETUP_UK_EN.txt"),
                        staged / "LOCAL_RETRIEVAL_RESOURCE_SETUP_UK_EN.txt")
        # Ship the fixed research controller and original support metadata.
        # Model weights and native runtime stay in the explicitly prepared external folder.
        research_setup = staged / "tools" / "research-model-setup"
        research_setup.mkdir(parents=True)
        shutil.copyfile(regular(HERE / "setup_local_research_model.py"),
                        research_setup / "setup_local_research_model.py")
        for name in ("source-lock.json", "LLAMA_LICENSE.txt", "LLVM_LICENSE.txt",
                     "QWEN3_LICENSE.txt", "QWEN3_MODEL_CARD.md", "QUANT_MODEL_CARD.md"):
            shutil.copyfile(regular(HERE / "research-model-setup" / name), research_setup / name)
        # Explicit Hy-MT3 controller only; original model/runtime are acquired
        # into a new external directory after the user's separate consent.
        translator_setup = staged / "tools" / "hymt3-setup"
        (translator_setup / "context-v1").mkdir(parents=True)
        shutil.copyfile(regular(HERE / "setup_local_translation.py"),
                        translator_setup / "setup_local_translation.py")
        for name in ("source-lock.json", "resonance_hymt3_protocol.py",
                     "resonance_hymt3_bridge.py", "NOTICES.txt"):
            shutil.copyfile(regular(HERE / "hymt3-setup" / name), translator_setup / name)
        for name in ("resonance_hymt3_protocol.py", "resonance_hymt3_bridge.py"):
            shutil.copyfile(regular(HERE / "hymt3-setup" / "context-v1" / name),
                            translator_setup / "context-v1" / name)
        for name in ("LOCAL_TRANSLATOR_SETUP_UK.txt", "LOCAL_TRANSLATOR_SETUP_EN.txt"):
            shutil.copyfile(regular(HERE.parent / "docs" / name), staged / name)
        # The CPU runtime is a separate fixed local package. Only its verifier,
        # immutable inventory and first-use guide ship in the transferable core.
        cpu_voice_setup = staged / "tools" / "omnivoice-cpu-setup"
        cpu_voice_setup.mkdir(parents=True)
        shutil.copyfile(regular(HERE / "setup_omnivoice_cpu.py"),
                        cpu_voice_setup / "setup_omnivoice_cpu.py")
        for name in ("omnivoice-cpu-runtime.json", "README_UK.txt"):
            shutil.copyfile(regular(HERE / "omnivoice-cpu-setup" / name), cpu_voice_setup / name)
        # Only first-party setup source and reviewed pins travel here. The owner
        # acquires the helper wheel and C++ supplement directly on this PC.
        install_setup = staged / "tools" / "install-setup"
        (install_setup / "native-runtime").mkdir(parents=True)
        for name in ("setup_local_install.py", "local-install-helper.lock.json",
                     "prepare_native_runtime.py", "add_native_runtime.py", "install_windows.py"):
            shutil.copyfile(regular(HERE / name), install_setup / name)
        for name in ("source-lock.json", "pe-compatibility.json", "README.txt"):
            shutil.copyfile(regular(HERE / "native-runtime" / name),
                            install_setup / "native-runtime" / name)
        shutil.copyfile(regular(HERE.parent / "docs" / "LOCAL_INSTALL_SETUP_UK.md"),
                        staged / "LOCAL_INSTALL_SETUP_UK.txt")
        # Ship the existing first-party transcription preparation sources only.
        # The supplied private worker, interpreter and models stay owner-local.
        transcription_setup = staged / "tools" / "transcription-setup"
        transcription_setup.mkdir(parents=True)
        for name in ("prepare_supplied_asr.py", "supplied_asr_v43_bridge.py"):
            shutil.copyfile(regular(HERE.parent / "scripts" / name),
                            transcription_setup / name)
        shutil.copyfile(HERE.parent / "docs" / "RUNNING.md", staged / "README.txt")
        shutil.copyfile(HERE.parent / "docs" / "START_UK.txt", staged / "START_UK.txt")
        shutil.copyfile(HERE.parent / "docs" / "START_V3_UK.txt", staged / "START_V3_UK.txt")
        shutil.copyfile(regular(HERE.parent / "docs" / "START_MUSICGEN_UK.md"),
                        staged / "START_MUSICGEN_UK.txt")
        if spelling is not None:
            (staged / "spelling-component.json").write_bytes(spelling["manifest"])
            spelling_notice = staged / "notices" / "spelling"
            spelling_notice.mkdir(parents=True)
            (spelling_notice / "LICENSE").write_bytes(spelling["notice"])
            (spelling_notice / "spellcheck-sbom.json").write_bytes(spelling["sbom"])
        if sbom is not None:
            (staged / "runtime-sbom.cdx.json").write_bytes(sbom_bytes)
        if source_evidence is not None:
            # Retain the verifier's exact commit/tree/wheel binding inside the
            # sealed payload. Use deterministic LF bytes on either build host.
            (staged / "application-source.json").write_bytes(
                (json.dumps(source_evidence, indent=2, sort_keys=True) + "\n").encode("utf-8"))
        files = admitted_staged_inventory(staged, inventory, install_bytes, sbom_bytes=sbom_bytes,
                                          notice_inventory=notice_inventory)
        manifest = {"schema": 1, "target": TARGET, "bundled_python": python_archive is not None,
                    "bundled_launcher": launcher_snapshot is not None,
                    "bundled_model": model_dir is not None,
                    "bundled_ocr": ocr_dir is not None,
                    "bundled_audio_runtime": audio_dir is not None,
                    "files": files}
        if source_commit is not None:
            manifest["source_commit"] = source_commit
            manifest["source_tree"] = source_evidence["source_tree"]
        manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
        manifest_path = staged / "bundle-manifest.json"
        manifest_path.write_bytes(manifest_bytes)
        manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
        if admitted_staged_inventory(staged, inventory, install_bytes, sbom_bytes=sbom_bytes,
                                     omit_manifest=True, notice_inventory=notice_inventory) != files:
            raise ValueError("staged bundle changed after manifest preparation")
        if sha256(regular(manifest_path)) != manifest_sha256:
            raise ValueError("staged manifest differs from prepared bytes")
        # Commit the whole verified directory at once, never replace an existing target.
        publish_bundle(staged, output)
    return {"target": TARGET, "wheels": len(selected), "output": str(output),
            "manifest_sha256": manifest_sha256}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--wheelhouse", required=True, type=Path)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--python-archive", type=Path,
                        help="Optional pinned Windows CPython archive from windows-python.json")
    parser.add_argument("--model-dir", type=Path, help="Optional approved MiniLM model directory")
    parser.add_argument("--model-manifest", type=Path, help="Approved MiniLM manifest")
    parser.add_argument("--sbom", type=Path, help="uv-generated runtime CycloneDX 1.5 inventory")
    parser.add_argument("--source-commit",
                        help="Full local Git commit; verify the application wheel against its committed package files")
    parser.add_argument("--ocr-dir", type=Path,
                        help="Verified portable Windows Tesseract runtime and language models")
    parser.add_argument("--ocr-source-archive", type=Path,
                        help="Corresponding-source archive pinned by the OCR runtime manifest")
    parser.add_argument("--audio-dir", type=Path,
                        help="Optional hash-verified private Windows FFmpeg runtime with notices")
    parser.add_argument("--launcher-dir", type=Path,
                        help="Private source-bound native build with ResearchLibrary.exe and build-evidence.json")
    parser.add_argument("--spellcheck-wheel", type=Path,
                        help="Optional exact code-only Spylls wheel; base lock and wheelhouse remain unchanged")
    args = parser.parse_args()
    print(json.dumps(build_bundle(args.wheel, args.wheelhouse, args.lock, args.output,
                                  args.python_archive, args.model_dir, args.model_manifest,
                                  args.sbom, args.source_commit, args.ocr_dir, args.ocr_source_archive,
                                  args.audio_dir, args.launcher_dir, spellcheck_wheel=args.spellcheck_wheel)))


if __name__ == "__main__":
    main()
