"""Legacy encodings require exact, explicitly reviewed wheel and document bytes."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packaging"))
try:
    import audit_wheel_license_evidence as audit
finally:
    sys.path.pop(0)

WHEEL = "fixture-1.0-py3-none-any.whl"
MEMBER = "fixture-1.0.dist-info/licenses/LICENSE"
RAW = "Copyright © 2026. Synthetic license text.".encode("iso-8859-1")


def fixture(tmp_path, raw=RAW, member=MEMBER, wheel_name=WHEEL, dos_directory=False):
    wheelhouse = tmp_path / "wheels"
    wheelhouse.mkdir()
    wheel = wheelhouse / wheel_name
    prefix = "-".join(wheel_name.split("-")[:2]) + ".dist-info/"
    name, version = wheel_name.split("-")[:2]
    with ZipFile(wheel, "w") as archive:
        archive.writestr(prefix + "METADATA", f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n\n")
        if dos_directory:
            info = ZipInfo(member)
            info.create_system = 0
            info.external_attr = 0x10
            archive.writestr(info, raw)
        else:
            archive.writestr(member, raw)
    digest = sha256(wheel.read_bytes()).hexdigest()
    lock = tmp_path / "runtime.lock"
    lock.write_text(f"{name}=={version} --hash=sha256:{digest}\n")
    sbom = tmp_path / "runtime.json"
    sbom.write_text(json.dumps({"bomFormat": "CycloneDX", "specVersion": "1.5", "components": [
        {"name": name, "version": version, "hashes": [{"alg": "SHA-256", "content": digest}]}]}))
    return (lock, sbom, wheelhouse), wheel


def review(wheel, raw=RAW):
    return {"encoding": "iso-8859-1", "wheel_sha256": sha256(wheel.read_bytes()).hexdigest(),
            "member_sha256": sha256(raw).hexdigest(),
            "source_utf8_sha256": sha256(raw.decode("iso-8859-1").encode()).hexdigest(),
            "source": "https://example.invalid/repo/blob/" + "a" * 40 + "/LICENSE",
            "source_commit": "a" * 40}


def admit(monkeypatch, key, item):
    monkeypatch.setattr(audit, "REVIEWED_NOTICE_ENCODINGS", {key: item}, raising=False)


@pytest.mark.parametrize("raw", [RAW, "Licénse text.".encode("iso-8859-1"),
                                 "Lïcense ©".encode("iso-8859-1")])
def test_exact_reviewed_legacy_bytes_are_text_without_clearance(tmp_path, monkeypatch, raw):
    args, wheel = fixture(tmp_path, raw=raw)
    item = review(wheel, raw)
    admit(monkeypatch, (WHEEL, MEMBER), item)
    result = audit.audit(*args)
    assert result["redistribution_clearance"] == "NOT_ESTABLISHED"
    row = result["components"][0]
    assert row["notice_review_required"] is False
    entry = row["license_members"][0]
    assert entry["text_candidate"] is True
    assert entry["reviewed_encoding"] == item
    assert entry["sha256"] == sha256(raw).hexdigest()
    assert entry["bytes"] == len(raw)


@pytest.mark.parametrize("mismatch", ["wheel_name", "member_path", "wheel_sha256", "member_sha256",
                                      "source_utf8_sha256", "encoding", "source_commit", "source"])
def test_review_cannot_transfer_to_a_different_identity(tmp_path, monkeypatch, mismatch):
    args, wheel = fixture(tmp_path)
    key = (WHEEL, MEMBER)
    item = review(wheel)
    if mismatch == "wheel_name":
        key = ("fixture-2.0-py3-none-any.whl", MEMBER)
    elif mismatch == "member_path":
        key = (WHEEL, MEMBER + "-other")
    elif mismatch == "encoding":
        item[mismatch] = "cp1252"
    elif mismatch == "source_commit":
        item[mismatch] = "b" * 40
    elif mismatch == "source":
        item[mismatch] = "https://example.invalid/latest/LICENSE"
    else:
        item[mismatch] = "0" * 64
    admit(monkeypatch, key, item)
    row = audit.audit(*args)["components"][0]
    assert row["notice_review_required"] is True
    entry = row["license_members"][0]
    assert entry["text_candidate"] is False
    assert "reviewed_encoding" not in entry


@pytest.mark.parametrize("raw", [b"\xa9\x00License", b"\xa9\x1bLicense", b"\xa9\x7fLicense",
                                  b"\xa9\x85License", b"\xa9", b"\xa9 123", b"\xa9\x01", b"\xff\x00"])
def test_exact_hashes_do_not_override_text_screening(tmp_path, monkeypatch, raw):
    args, wheel = fixture(tmp_path, raw=raw)
    admit(monkeypatch, (WHEEL, MEMBER), review(wheel, raw))
    row = audit.audit(*args)["components"][0]
    assert row["notice_review_required"] is True
    assert row["license_members"][0]["text_candidate"] is False


@pytest.mark.parametrize("raw", [RAW, b"\xff License", b"\xe9 License", b"License \xa9", b"License \x93"])
def test_unreviewed_legacy_bytes_remain_unqualified(tmp_path, monkeypatch, raw):
    args, _ = fixture(tmp_path, raw=raw)
    admit(monkeypatch, ("other.whl", MEMBER), {})
    row = audit.audit(*args)["components"][0]
    assert row["notice_review_required"] is True
    assert row["license_members"][0]["text_candidate"] is False


@pytest.mark.parametrize("member", [MEMBER, "fixture/NOTICE.txt", "fixture/LICENSE.md"])
def test_dos_directory_cannot_be_a_notice(tmp_path, member):
    args, _ = fixture(tmp_path, raw=b"Ordinary looking text", member=member, dos_directory=True)
    with pytest.raises(ValueError, match="ordinary license"):
        audit.audit(*args)


def test_utf8_notice_does_not_depend_on_legacy_review(tmp_path, monkeypatch):
    args, wheel = fixture(tmp_path, raw="© License".encode())
    admit(monkeypatch, (WHEEL, MEMBER), review(wheel))
    entry = audit.audit(*args)["components"][0]["license_members"][0]
    assert entry["text_candidate"] is True
    assert "reviewed_encoding" not in entry
