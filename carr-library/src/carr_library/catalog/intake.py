"""Read-only, bounded catalog intake candidate; never extracts archives or executes data."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import os
import stat

from ..native_file_metadata import identity_timestamp_ns, stream_change_time
from ._filetype.archive import Exe, Pdf, Rtf, Zip
from .office_archive import _reserved, validate_office

MAX_BYTES = 64 * 1024 * 1024


class IntakeError(ValueError):
    pass


@dataclass(frozen=True)
class AssetSnapshot:
    digest: str
    mime: str
    size: int
    data: bytes

    def manifest(self):
        """No original path, filename, content or inferred author."""
        return {"sha256": self.digest, "mime": self.mime, "size": self.size}


def classify(data, suffix):
    """Header screening only, not structural parsing or malware scanning."""
    if not data:
        raise IntakeError("empty asset")
    head = data[:262]
    if Exe().match(head) or head.startswith(b"\x7fELF"):
        raise IntakeError("executable not accepted by this adapter")
    from ..extract.document_formats import FORMAT_BY_SUFFIX, classify_extended
    if suffix.lower() in FORMAT_BY_SUFFIX:
        try:
            return classify_extended(data, suffix.lower())
        except ValueError as exc:
            raise IntakeError(str(exc)) from exc
    if Zip().match(head):
        try:
            return validate_office(data, suffix.lower())
        except ValueError as exc:
            raise IntakeError(str(exc)) from exc
    if Pdf().match(head):
        mime = "application/pdf"
        if not head.removeprefix(b"\xef\xbb\xbf").startswith(b"%PDF-"):
            raise IntakeError("invalid PDF header")
    elif Rtf().match(head):
        mime = "application/rtf"
    else:
        try:
            decoded = data.decode("utf-8-sig")
        except UnicodeError as exc:
            raise IntakeError("unsupported binary or text encoding") from exc
        if any(ord(c) < 32 and c not in "\t\r\n\f" for c in decoded):
            raise IntakeError("binary control character in text")
        mime = "text/plain"
    expected = {".pdf": "application/pdf", ".rtf": "application/rtf", ".txt": "text/plain"}
    if expected.get(suffix.lower()) != mime:
        raise IntakeError("unsupported or mismatched file extension")
    return mime


def _stamp(info):
    return (info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode), info.st_nlink,
            info.st_size, info.st_mtime_ns, identity_timestamp_ns(info),
            bool(getattr(info, "st_file_attributes", 0) & 0x400))


def snapshot(root, relative, *, max_bytes=MAX_BYTES):
    """Read a selected relative file under a trusted local root; return immutable bytes.

    Reject symlinks/reparse points and changed files. Concurrent hostile directory
    replacement is outside this candidate's threat model; use a trusted staging root.
    Callers must parse the returned bytes, not reopen the original path.
    """
    if type(max_bytes) is not int or not 0 < max_bytes <= MAX_BYTES:
        raise IntakeError("invalid size limit")
    raw = os.fspath(relative)
    if not isinstance(raw, str) or "\\" in raw or ":" in raw or "\x00" in raw:
        raise IntakeError("unsafe relative path")
    parts = raw.split("/")
    # Reuse the portable archive policy before filesystem access. Older
    # Python pathlib only checks reserved device names, not punctuation.
    if any(p in ("", ".", "..") or p.rstrip(" .") != p
           or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in p) or _reserved(p) for p in parts):
        raise IntakeError("unsafe relative path")
    root = Path(root).resolve(strict=True)
    path = root
    for part in parts:
        path = path / part
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise IntakeError("link or reparse point")
    if not path.resolve(strict=True).is_relative_to(root) or not stat.S_ISREG(info.st_mode):
        raise IntakeError("not a regular file within root")
    if info.st_size > max_bytes:
        raise IntakeError("asset too large")
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if _stamp(info) != _stamp(before):
            raise IntakeError("file replaced or changed before read")
        change_time = stream_change_time(stream)
        data = stream.read(before.st_size + 1)
        after = os.fstat(stream.fileno())
        if (len(data) != before.st_size or _stamp(before) != _stamp(after)
                or stream_change_time(stream) != change_time):
            raise IntakeError("asset too large or changed during read")
        try:
            current = path.lstat()
        except OSError as exc:
            raise IntakeError("source path disappeared during read") from exc
        if _stamp(current) != _stamp(after):
            raise IntakeError("source path changed during read")
    mime = classify(data, path.suffix)
    return AssetSnapshot(sha256(data).hexdigest(), mime, len(data), data)
