"""Synthetic wheel evidence: nonempty bytes are not necessarily text notices."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packaging"))
try:
    import audit_wheel_license_evidence as audit
finally:
    sys.path.pop(0)

PREFIX = "example_fixture-1.0.dist-info/"


def _audit_notice(tmp_path, body, declared):
    wheelhouse = tmp_path / "wheels"
    wheelhouse.mkdir()
    wheel = wheelhouse / "example_fixture-1.0-py3-none-any.whl"
    metadata = "Metadata-Version: 2.4\nName: example-fixture\nVersion: 1.0\nLicense-Expression: MIT\n"
    member = "example_fixture/NOTICE.txt"
    if declared:
        metadata += "License-File: LICENSE\n"
        member = PREFIX + "licenses/LICENSE"
    with ZipFile(wheel, "w") as archive:
        archive.writestr(PREFIX + "METADATA", metadata + "\n")
        archive.writestr(member, body)
    digest = sha256(wheel.read_bytes()).hexdigest()
    lock = tmp_path / "runtime.lock"
    lock.write_text("example-fixture==1.0 --hash=sha256:" + digest + "\n")
    sbom = tmp_path / "runtime.json"
    sbom.write_text(json.dumps({"bomFormat": "CycloneDX", "specVersion": "1.5", "components": [
        {"name": "example-fixture", "version": "1.0", "hashes": [{"alg": "SHA-256", "content": digest}]}]}))
    report = audit.audit(lock, sbom, wheelhouse)
    assert report["redistribution_clearance"] == "NOT_ESTABLISHED"
    row = report["components"][0]
    assert row["sha256"] == digest
    evidence = row["license_members"][0]
    assert evidence["path"] == member
    assert evidence["sha256"] == sha256(body).hexdigest()
    assert evidence["bytes"] == len(body)
    return row, evidence


@pytest.mark.parametrize("declared", [True, False])
@pytest.mark.parametrize("body", [
    b"", b" \t\r\n", b"\xef\xbb\xbf", b"\xef\xbb\xbf \n",
    "\u00a0\u2003\u3000".encode(), "\u200b\u200d\u2060".encode(),
    "\u0301\u0308".encode(), b"\x00", b"\x00MIT", b"MIT\x00",
    b"M\x01IT", b"MIT\x1b[31m", b"MIT\x7f", "MIT\u0085".encode(),
    b"\xff", b"\xc0\xaf", b"\xed\xa0\x80", b"\xf0\x9f",
    b"\x89PNG\r\n\x1a\n", b"PK\x03\x04", b"\xff\xfe\x00",
    " \n".encode("utf-16"), "\u200b".encode("utf-16"),
    " \n".encode("utf-32"), "\u200b".encode("utf-32"),
    "MIT".encode("utf-16-le"), "MIT".encode("utf-32-be"),
    b"12345", b"---...", "\ufeff\u00a0".encode(),
], ids=["empty", "ascii-space", "utf8-bom", "utf8-bom-space", "unicode-space", "format-only",
        "combining-only", "nul", "leading-nul", "trailing-nul", "control", "escape", "del", "c1",
        "invalid-byte", "overlong", "surrogate", "truncated-utf8", "png", "zip", "truncated-utf16",
        "utf16-space", "utf16-format", "utf32-space", "utf32-format", "utf16-no-bom", "utf32-no-bom",
        "number-only", "punctuation-only", "bom-nbsp"])
def test_nontext_or_blank_requires_review(tmp_path, declared, body):
    row, evidence = _audit_notice(tmp_path, body, declared)
    assert row["notice_review_required"] is True
    assert evidence["text_candidate"] is False


@pytest.mark.parametrize("declared", [True, False])
@pytest.mark.parametrize("body", [
    b"MIT", b"\n\tLicense\r\n\f", "Ліцензія".encode(), "许可证".encode(),
    "\u200fرخصة".encode(), "licence\u0301".encode(), "© Permission granted".encode(),
    "Дозвіл".encode("utf-8-sig"), b"\xff\xfe" + "Дозвіл".encode("utf-16-le"),
    b"\xfe\xff" + "許諾".encode("utf-16-be"),
    b"\xff\xfe\x00\x00" + "Дозвіл".encode("utf-32-le"),
    b"\x00\x00\xfe\xff" + "許諾".encode("utf-32-be"),
    b"<html>License</html>", b"{\\rtf1 License}",
], ids=["ascii", "line-controls", "ukrainian", "chinese", "rtl", "combining-text", "copyright",
        "utf8-bom", "utf16le", "utf16be", "utf32le", "utf32be", "html-text", "rtf-text"])
def test_text_candidate_preserves_bytes_but_not_clearance(tmp_path, declared, body):
    row, evidence = _audit_notice(tmp_path, body, declared)
    assert row["notice_review_required"] is False
    assert evidence["text_candidate"] is True
