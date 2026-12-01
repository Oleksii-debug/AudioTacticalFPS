"""Read-only, exact selected-wheel license evidence; not distribution clearance.

Reuse the canonical Windows wheel/lock/SBOM admission functions. No extraction,
installation, execution or redistribution of downloaded wheel contents.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import tempfile
import stat
import os
from zipfile import ZipFile

import build_windows_bundle as bundle

MAX_LICENSE_BYTES = 4 * 1024 * 1024
MAX_LICENSE_FILES = 128
MAX_LICENSE_TOTAL = 32 * 1024 * 1024


def _safe_notice_path(name):
    """Admit an ordinary relative path representable by Windows file APIs."""
    if (not name or PurePosixPath(name).is_absolute()
            or any(ord(c) < 32 or ord(c) == 127 or c in '\\:<>"|?*' for c in name)):
        return False
    reserved = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    reserved.update(prefix + digit for prefix in ("COM", "LPT")
                    for digit in "123456789¹²³")
    return all(part not in ("", ".", "..") and not part.endswith((" ", "."))
               and part.split(".", 1)[0].rstrip(" ").upper() not in reserved
               for part in name.split("/"))


def _notice_path_key(name):
    # Conservative Windows collision key, not a claim about every NTFS locale.
    return tuple(part.rstrip(" .").casefold()
                 for part in name.replace("\\", "/").rstrip("/").split("/"))


def _reject_notice_aliases(archive, names):
    """Reject aliases and file/directory conflicts involving a selected notice."""
    keys = {_notice_path_key(name) for name in names}
    if len(keys) != len(names):
        raise ValueError("ambiguous license archive member")
    seen = set()
    for info in archive.infolist():
        key = _notice_path_key(info.filename)
        if key in keys:
            if key in seen or info.is_dir():
                raise ValueError("ambiguous license archive member")
            seen.add(key)
        if any(key[:length] in keys for length in range(1, len(key))):
            raise ValueError("ambiguous license archive member")
        # A regular archive member may not be a parent directory of a notice.
        if not info.is_dir() and any(len(notice) > len(key) and notice[:len(key)] == key
                                     for notice in keys):
            raise ValueError("ambiguous license archive member")


def _bounded_bytes(path, maximum):
    with bundle.regular(path).open("rb") as stream:
        raw = stream.read(maximum + 1)
    if not 0 < len(raw) <= maximum:
        raise ValueError("audit input exceeds byte budget or is empty")
    return raw


def _copy_wheel_snapshot(path, snapshot):
    """Bound the copy by its opened size; parse only hash-admitted private bytes."""
    with bundle.regular(path).open("rb") as source, snapshot.open("xb") as target:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("expected a regular wheel")
        remaining = info.st_size
        digest = sha256()
        while remaining:
            block = source.read(min(1024 * 1024, remaining))
            if not block:
                raise ValueError("wheel was truncated during the evidence audit")
            target.write(block)
            digest.update(block)
            remaining -= len(block)
        if source.read(1):
            raise ValueError("wheel grew during the evidence audit")
    return digest.hexdigest(), info.st_size


def _notice_text_candidate(raw):
    """Classify readable text conservatively; never infer legal clearance."""
    # UTF-32 signatures overlap the UTF-16 little-endian signature.
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        encoding = "utf-32"
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError:
        return False
    # Preserve hashes even for unknown encodings or opaque documents; they
    # require human review rather than being accepted as sufficient notices.
    if any((ord(char) < 32 or 127 <= ord(char) <= 159)
           and char not in "\t\n\r\f" for char in text):
        return False
    return any(char.isalpha() for char in text)


def _license_members(path, metadata):
    prefix = "-".join(path.name.split("-")[:2]) + ".dist-info/"
    declared = metadata.get_all("License-File", [])
    with ZipFile(path) as archive:
        by_name = {}
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = info.filename
            leaf = PurePosixPath(name.replace("\\", "/")).name.split(":", 1)[0].rstrip(" .").lower()
            # Some binary distributions keep licenses in their import package,
            # e.g. onnxruntime/LICENSE and ThirdPartyNotices.txt. Include actual
            # notice documents throughout the wheel, not executable modules.
            stem = PurePosixPath(leaf).stem if PurePosixPath(leaf).suffix in (
                ".txt", ".md", ".rst", ".html", ".htm", ".xml", ".rtf", ".json") else leaf
            forms = ("license", "licence", "licenses", "copying", "notice", "notices",
                     "copyright", "authors", "thirdpartynotices", "third_party_notices",
                     "third-party-notices")
            recognized = (stem in forms or any(stem.startswith(value + separator)
                          for value in forms for separator in ("-", "_")))
            if name.startswith(prefix + "licenses/") or recognized:
                if not _safe_notice_path(name) or info.orig_filename != name:
                    raise ValueError("unsafe license archive member")
                if name in by_name:
                    raise ValueError("ambiguous license archive member")
                by_name[name] = info
        missing = []
        for name in declared:
            if not _safe_notice_path(name):
                raise ValueError("unsafe declared license path")
            matches = [candidate for candidate in (prefix + "licenses/" + name, prefix + name)
                       if candidate in archive.namelist()]
            if len(matches) > 1:
                raise ValueError("ambiguous declared license path")
            if not matches:
                missing.append(name)
            else:
                candidate = matches[0]
                if archive.namelist().count(candidate) != 1:
                    raise ValueError("ambiguous declared license archive member")
                by_name[candidate] = archive.getinfo(candidate)
        if len(by_name) > MAX_LICENSE_FILES:
            raise ValueError("license inventory exceeds file-count budget")
        _reject_notice_aliases(archive, by_name)
        total = 0
        evidence = []
        for name, info in sorted(by_name.items()):
            if info.orig_filename != name:
                raise ValueError("unsafe license archive member")
            if info.is_dir() or info.file_size > MAX_LICENSE_BYTES:
                raise ValueError("license member exceeds byte budget or is a directory")
            if info.create_system == 3 and stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG):
                raise ValueError("expected an ordinary license document")
            total += info.file_size
            if total > MAX_LICENSE_TOTAL:
                raise ValueError("license inventory exceeds total byte budget")
            with archive.open(info) as stream:
                raw = stream.read(info.file_size + 1)
            if len(raw) != info.file_size:
                raise ValueError("license member length differs from its ZIP record")
            evidence.append({"path": name, "bytes": len(raw), "sha256": sha256(raw).hexdigest(),
                             "nonblank": bool(raw.strip()),
                             "text_candidate": _notice_text_candidate(raw)})
    return declared, missing, evidence


def audit(lock, sbom, wheelhouse, notices=None):
    lock, sbom, wheelhouse = map(Path, (lock, sbom, wheelhouse))
    lock_raw = _bounded_bytes(lock, 1024 * 1024)
    # Parse precisely the same bytes whose digest is reported; retain the shared parser.
    with tempfile.TemporaryDirectory(prefix="carr-lock-audit-") as directory:
        snapshot = Path(directory) / "runtime.lock"
        snapshot.write_bytes(lock_raw)
        pins = bundle.read_lock(snapshot)
    raw = _bounded_bytes(sbom, 4 * 1024 * 1024)
    bom = bundle.load_runtime_sbom(raw)
    bundle.validate_runtime_sbom(bom, pins)
    selected, inventory, license_details = {}, {}, {}
    for path in sorted(wheelhouse.iterdir()):
        bundle.regular(path)
        if path.suffix != ".whl":
            raise ValueError("unexpected wheelhouse entry")
        name, version, _build, _tags = bundle.parse_wheel_filename(path.name)
        with tempfile.TemporaryDirectory(prefix="carr-wheel-audit-") as directory:
            snapshot = Path(directory) / path.name
            digest, size = _copy_wheel_snapshot(path, snapshot)
            if name in selected or name not in pins or str(version) != pins[name][0] or digest not in pins[name][1]:
                raise ValueError("wheelhouse identity differs from dependency lock")
            actual_name, actual_version, metadata = bundle.wheel_metadata(snapshot)
            if actual_name != name or actual_version != version:
                raise ValueError('wheel metadata differs from admitted identity')
            license_details[name] = (size, *_license_members(snapshot, metadata))
        selected[name] = (path, version, metadata)
        inventory[path.name] = digest
    if set(selected) != set(pins):
        raise ValueError("wheelhouse inventory is incomplete")
    bundle.validate_selected_sbom(bom, selected, inventory)
    extra_notices = {}
    if notices is not None:
        with tempfile.TemporaryDirectory(prefix="carr-notice-audit-") as directory:
            stage = Path(directory)
            bundle.copy_wheel_notices(Path(notices), selected, stage)
            source = stage / "notices" / "wheels" / "SOURCES.json"
            if source.exists():
                for entry in json.loads(source.read_text(encoding="utf-8")):
                    extra_notices.setdefault(entry["component"], []).append(entry)
    sbom_components = {bundle.canonicalize_name(item['name']): item for item in bom['components']}
    records = []
    for name, (path, version, metadata) in sorted(selected.items()):
        size, declared, missing, files = license_details[name]
        old_license = metadata.get("License")
        legacy = None if old_license is None else str(old_license)
        row = dict(name=name, version=str(version), wheel=path.name, bytes=size,
                   sha256=inventory[path.name], license_expression=metadata.get("License-Expression"),
                   legacy_license=legacy[:4096] if legacy is not None else None,
                   legacy_license_sha256=sha256(legacy.encode("utf-8")).hexdigest() if legacy is not None else None,
                   license_classifiers=[c for c in metadata.get_all("Classifier", []) if c.startswith("License ::")],
                   declared_license_files=declared, missing_declared_files=missing,
                   license_members=files, reviewed_supplemental_notices=extra_notices.get(name, []),
                   source_sbom_licenses=sbom_components[name].get('licenses', []))
        row["notice_review_required"] = bool(missing or any(not item["text_candidate"] for item in files)
                                             or not (files or extra_notices.get(name)))
        records.append(row)
    for path, _version, _metadata in selected.values():
        if bundle.sha256(bundle.regular(path)) != inventory[path.name]:
            raise ValueError("wheel bytes changed during the evidence audit")
    if (_bounded_bytes(lock, 1024 * 1024) != lock_raw
            or _bounded_bytes(sbom, 4 * 1024 * 1024) != raw
            or {path.name for path in wheelhouse.iterdir()} != set(inventory)):
        raise ValueError("audit inputs changed during the evidence audit")
    return dict(schema=1, target=bundle.TARGET, lock=lock.name, lock_sha256=sha256(lock_raw).hexdigest(),
                source_sbom=sbom.name, source_sbom_sha256=sha256(raw).hexdigest(),
                redistribution_clearance="NOT_ESTABLISHED", components=records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--sbom", required=True, type=Path)
    parser.add_argument("--wheelhouse", required=True, type=Path)
    parser.add_argument("--notices", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    evidence = audit(args.lock, args.sbom, args.wheelhouse, args.notices)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(evidence, stream, indent=2, ensure_ascii=False, sort_keys=True)
        stream.write("\n")
    print("Selected wheel evidence:", len(evidence["components"]),
          "notice review required:", sum(row["notice_review_required"] for row in evidence["components"]))


if __name__ == "__main__":
    main()
