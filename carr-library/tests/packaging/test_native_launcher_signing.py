"""Signed launcher admission with inert bytes and explicit native-verifier seams.

These tests never create a key or claim Authenticode/Windows acceptance. Actual
publisher verification and the installed lifecycle remain native release gates.
"""
from contextlib import contextmanager
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
from types import SimpleNamespace

import pytest

from tests.packaging.test_native_launcher_bundle import builder, native_build, ROOT
from tests.packaging.test_res14_pe_admission import image, put, OPT, PE, SEC, probe


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def certificate_image(payload=b"PUBLIC INERT PKCS7 FIXTURE!"):
    data = image()
    offset = len(data)
    data += struct.pack("<IHH", 8 + len(payload), 0x0200, 0x0002) + payload
    data += b"\0" * (-len(data) % 8)
    put(data, "II", OPT + 144, offset, len(data) - offset)
    return bytes(data)


def signature(raw):
    return dict(status="Valid", signature_type="Authenticode",
        certificate_sha1="1" * 40, certificate_sha256="2" * 64,
        publisher_subject="CN=PUBLIC INERT LAUNCHER TEST",
        timestamp_certificate_sha1="3" * 40, timestamp_certificate_sha256="4" * 64,
        timestamp_subject="CN=PUBLIC INERT TIMESTAMP TEST", sha256=sha(raw), bytes=len(raw))


def test_certificate_structure_is_opt_in_and_never_claims_native_authenticity():
    raw = certificate_image()
    with pytest.raises(ValueError, match="unsigned"):
        probe.inspect_pe_bytes(raw, "ResearchLibrary.exe")
    result = probe.inspect_pe_bytes(raw, "ResearchLibrary.exe", allow_certificate_table=True)
    assert result["certificate_table_present"] is True
    assert result["authenticode_signed"] is False
    assert result["windows_execution_verified"] is False and result["nvda_verified"] is False
    assert result["bytes"] == len(raw) and result["sha256"] == sha(raw)


@pytest.mark.parametrize("change", [
    "missing-offset", "missing-size", "unaligned-offset", "unaligned-size",
    "overlap-section", "past-end", "trailing-data", "short-entry", "long-entry",
    "legacy-revision", "other-type", "nonzero-padding", "multiple-entries", "oversized-table",
])
def test_signed_structure_rejects_malformed_certificate_envelopes(change):
    data = bytearray(certificate_image())
    offset, size = struct.unpack_from("<II", data, OPT + 144)
    if change == "missing-offset":
        put(data, "I", OPT + 144, 0)
    elif change == "missing-size":
        put(data, "I", OPT + 148, 0)
    elif change == "unaligned-offset":
        put(data, "I", OPT + 144, offset + 1)
    elif change == "unaligned-size":
        put(data, "I", OPT + 148, size - 1)
    elif change == "overlap-section":
        put(data, "I", OPT + 144, offset - 8)
    elif change == "past-end":
        put(data, "I", OPT + 148, size + 8)
    elif change == "trailing-data":
        data += b"OVERLAY!"
    elif change == "short-entry":
        put(data, "I", offset, 8)
    elif change == "long-entry":
        put(data, "I", offset, size + 1)
    elif change == "legacy-revision":
        put(data, "H", offset + 4, 0x0100)
    elif change == "other-type":
        put(data, "H", offset + 6, 1)
    elif change == "nonzero-padding":
        data[-1] = 1
    elif change == "multiple-entries":
        data += struct.pack("<IHH", 16, 0x0200, 0x0002) + b"INERT123"
        put(data, "I", OPT + 148, size + 16)
    else:
        size = probe.MAX_CERTIFICATE_TABLE + 8
        data = data[:offset] + struct.pack("<IHH", size, 0x0200, 0x0002) + b"\0" * (size - 8)
        put(data, "II", OPT + 144, offset, size)
    with pytest.raises(ValueError):
        probe.inspect_pe_bytes(bytes(data), "ResearchLibrary.exe", allow_certificate_table=True)


@pytest.mark.parametrize("change", ["architecture", "subsystem", "dep", "import", "manifest", "section"])
def test_certificate_presence_does_not_relax_original_pe_admission(change):
    data = bytearray(certificate_image())
    if change == "architecture":
        put(data, "H", PE + 4, 0x14c)
    elif change == "subsystem":
        put(data, "H", OPT + 68, 3)
    elif change == "dep":
        put(data, "H", OPT + 70, 0x60)
    elif change == "import":
        data[0x280:0x28d] = b"evilrt32.dll\0"
    elif change == "manifest":
        position = data.index(b'asInvoker')
        data[position:position + len(b'asInvoker')] = b"badInvoke"
    else:
        put(data, "I", SEC + 16, len(data))
    with pytest.raises(ValueError):
        probe.inspect_pe_bytes(bytes(data), "ResearchLibrary.exe", allow_certificate_table=True)


@pytest.fixture
def signed_build(native_build, tmp_path, monkeypatch):
    root, commit, original, unsigned = native_build
    support = builder.native_launcher_signing_support()
    tool = tmp_path / "public fixture signtool.exe"
    tool.write_bytes(b"NONEXECUTABLE PUBLIC SIGNTOOL FIXTURE")
    profile = dict(schema=1, signtool=str(tool), signtool_sha256=sha(tool.read_bytes()),
        certificate_sha1="1" * 40, certificate_store="CurrentUser",
        timestamp_url="https://timestamp.example.invalid/rfc3161")
    profile_path = tmp_path / "explicit publisher.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    binary = certificate_image()
    report = dict(original, schema=2, release_status="authenticode-verified-candidate",
        target="Windows x64 / MSVC", toolchain={"fixture": "never compiled or executed"},
        unsigned_pe=probe.inspect_pe_bytes(unsigned, "ResearchLibrary.exe"),
        pe=probe.inspect_pe_bytes(binary, "ResearchLibrary.exe", allow_certificate_table=True),
        authenticode=dict(schema=1, profile=support.public_profile(profile), launcher=signature(binary)))
    (root / "ResearchLibrary.exe").write_bytes(binary)
    (root / "build-evidence.json").write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.setattr(builder, "native_launcher_signing_support", lambda: support)
    return SimpleNamespace(root=root, commit=commit, report=report, binary=binary,
        unsigned=unsigned, profile=profile, profile_path=profile_path, support=support)


def accept_native_fixture(monkeypatch, value, events):
    @contextmanager
    def verified(path, profile):
        assert path == value.root / "ResearchLibrary.exe" and profile == value.profile
        events.append("held")
        try:
            yield signature(path.read_bytes())
        finally:
            events.append("released")
    monkeypatch.setattr(value.support, "verified_signature", verified)


def test_signed_receipt_alone_never_grants_publisher_authority(signed_build):
    value = signed_build
    with pytest.raises(ValueError, match="explicit publisher profile"):
        builder.verify_native_launcher(value.root, value.commit)


def test_positive_receipt_cannot_replace_fresh_native_verification(monkeypatch, signed_build):
    value = signed_build
    @contextmanager
    def rejected(*args, **kwargs):
        raise ValueError("explicit native signature refusal")
        yield
    monkeypatch.setattr(value.support, "verified_signature", rejected)
    with pytest.raises(ValueError, match="native signature refusal"):
        builder.verify_native_launcher(value.root, value.commit,
                                       launcher_signing_profile=value.profile_path)


def test_fresh_signature_binds_exact_snapshots_and_releases_owned_scope(monkeypatch, signed_build):
    value, events = signed_build, []
    accept_native_fixture(monkeypatch, value, events)
    result = builder.verify_native_launcher(value.root, value.commit,
                                           launcher_signing_profile=value.profile_path)
    assert result == (value.binary, (value.root / "build-evidence.json").read_bytes())
    assert events == ["held", "released"]
    assert str(value.profile_path).encode() not in result[1]


@pytest.mark.parametrize("change", [
    "signature-hash", "signature-size", "certificate", "missing-timestamp",
    "extra-evidence", "profile", "unsigned-provenance", "partial-pe", "source", "schema",
])
def test_inconsistent_signed_receipt_cannot_admit_a_launcher(monkeypatch, signed_build, change):
    value, events = signed_build, []
    report = copy.deepcopy(value.report)
    if change == "signature-hash":
        report["authenticode"]["launcher"]["sha256"] = "9" * 64
    elif change == "signature-size":
        report["authenticode"]["launcher"]["bytes"] += 1
    elif change == "certificate":
        report["authenticode"]["launcher"]["certificate_sha1"] = "9" * 40
    elif change == "missing-timestamp":
        del report["authenticode"]["launcher"]["timestamp_certificate_sha1"]
    elif change == "extra-evidence":
        report["authenticode"]["private_key"] = "never accepted"
    elif change == "profile":
        report["authenticode"]["profile"]["certificate_sha1"] = "9" * 40
    elif change == "unsigned-provenance":
        report["unsigned_pe"]["certificate_table_present"] = True
    elif change == "partial-pe":
        report["pe"] = {"sha256": report["pe"]["sha256"]}
    elif change == "source":
        report["source_sha256"]["launcher.c"] = "9" * 64
    else:
        report["schema"] = True
    (value.root / "build-evidence.json").write_text(json.dumps(report), encoding="utf-8")
    accept_native_fixture(monkeypatch, value, events)
    with pytest.raises(ValueError):
        builder.verify_native_launcher(value.root, value.commit,
                                       launcher_signing_profile=value.profile_path)
    assert events in ([], ["held", "released"])


def test_signed_snapshot_cannot_borrow_verification_of_replacement_bytes(monkeypatch, signed_build):
    value = signed_build
    changed = bytearray(value.binary)
    changed[-8] ^= 1
    @contextmanager
    def replaced(path, profile):
        path.write_bytes(changed)
        try:
            yield signature(bytes(changed))
        finally:
            path.write_bytes(value.binary)
    monkeypatch.setattr(value.support, "verified_signature", replaced)
    with pytest.raises(ValueError, match="fresh signature evidence"):
        builder.verify_native_launcher(value.root, value.commit,
                                       launcher_signing_profile=value.profile_path)
    assert (value.root / "ResearchLibrary.exe").read_bytes() == value.binary


def test_profile_cannot_silently_accept_unsigned_launcher(native_build, tmp_path):
    root, commit, _report, _binary = native_build
    with pytest.raises(ValueError, match="publisher selection"):
        builder.verify_native_launcher(root, commit, launcher_signing_profile=tmp_path / "profile.json")


def test_profile_without_native_build_refuses_before_bundle_output(tmp_path):
    output = tmp_path / "must not exist"
    with pytest.raises(ValueError, match="requires the explicitly selected native build"):
        builder.build_bundle(tmp_path / "absent.whl", tmp_path / "absent-wheels",
            tmp_path / "absent.lock", output, launcher_signing_profile=tmp_path / "profile.json")
    assert not output.exists()


@pytest.fixture
def launcher_module(monkeypatch):
    monkeypatch.setitem(sys.modules, "probe_pe", probe)
    path = ROOT / "packaging/native-launcher/build_launcher.py"
    spec = importlib.util.spec_from_file_location("public_launcher_signing_tests", path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


@pytest.mark.parametrize("fail_verification", [False, True])
def test_build_receipt_uses_final_bytes_only_while_native_reader_is_held(
        monkeypatch, signed_build, launcher_module, fail_verification):
    value = signed_build
    executable, receipt = value.root / "ResearchLibrary.exe", value.root / "build-evidence.json"
    executable.write_bytes(value.unsigned)
    unsigned_report = {name: item for name, item in value.report.items()
                       if name not in {"unsigned_pe", "authenticode"}}
    unsigned_report.update(schema=1, release_status="unsigned-private-candidate",
                           pe=value.report["unsigned_pe"])
    receipt.write_text(json.dumps(unsigned_report), encoding="utf-8")
    original_receipt = receipt.read_bytes()
    events = []
    def sign(path, profile, *, expected_sha256):
        assert path == executable and profile == value.profile
        assert expected_sha256 == sha(value.unsigned) == sha(path.read_bytes())
        events.append("sign")
        path.write_bytes(value.binary)
        return signature(value.binary)
    @contextmanager
    def verify(path, profile):
        events.append("held")
        try:
            if fail_verification:
                raise ValueError("explicit final native verification failure")
            yield signature(path.read_bytes())
            emitted = json.loads(receipt.read_bytes())
            assert emitted["pe"]["sha256"] == sha(path.read_bytes())
            assert emitted["authenticode"]["launcher"] == signature(path.read_bytes())
        finally:
            events.append("released")
    monkeypatch.setattr(value.support, "sign_file", sign)
    monkeypatch.setattr(value.support, "verified_signature", verify)
    monkeypatch.setattr(launcher_module, "signing_support", lambda: value.support)
    if fail_verification:
        with pytest.raises(ValueError, match="final native verification"):
            launcher_module.publish_evidence(value.root, unsigned_report, value.profile_path)
        assert receipt.read_bytes() == original_receipt
    else:
        result = launcher_module.publish_evidence(value.root, unsigned_report, value.profile_path)
        assert result["unsigned_pe"] == unsigned_report["pe"]
        assert result["source_sha256"] == unsigned_report["source_sha256"]
        assert result["toolchain"] == unsigned_report["toolchain"]
        assert result["pe"]["bytes"] == len(value.binary)
        assert result["pe"]["certificate_table_present"] is True
        assert result["pe"]["authenticode_signed"] is False
        assert result["authenticode"]["profile"] == value.support.public_profile(value.profile)
    assert events == ["sign", "held", "released"]


def test_signature_transition_allows_only_checksum_and_certificate_metadata():
    unsigned, signed = bytes(image()), bytearray(certificate_image())
    put(signed, "I", OPT + 64, 0x12345678)
    result = probe.inspect_signed_transition(unsigned, bytes(signed), "ResearchLibrary.exe")
    assert result["sha256"] == sha(signed) and result["certificate_table_present"] is True
    assert result["authenticode_signed"] is False


@pytest.mark.parametrize("change", ["code", "extra-padding"])
def test_signature_transition_rejects_changed_original_image(change):
    unsigned, signed = bytes(image()), bytearray(certificate_image())
    if change == "code":
        signed[0x350] ^= 1
    else:
        offset, size = struct.unpack_from("<II", signed, OPT + 144)
        signed[offset:offset] = b"\0" * 8
        put(signed, "II", OPT + 144, offset + 8, size)
    # It is still a structurally valid image with a bounded certificate table.
    assert probe.inspect_pe_bytes(bytes(signed), "ResearchLibrary.exe",
                                  allow_certificate_table=True)["certificate_table_present"]
    with pytest.raises(ValueError, match="original launcher image"):
        probe.inspect_signed_transition(unsigned, bytes(signed), "ResearchLibrary.exe")


@pytest.mark.parametrize("change", ["unsigned-image", "linked-receipt"])
def test_valid_signature_cannot_publish_changed_code_or_redirected_receipt(
        monkeypatch, signed_build, launcher_module, change):
    value = signed_build
    executable, receipt = value.root / "ResearchLibrary.exe", value.root / "build-evidence.json"
    executable.write_bytes(value.unsigned)
    report = {name: item for name, item in value.report.items()
              if name not in {"unsigned_pe", "authenticode"}}
    report.update(schema=1, release_status="unsigned-private-candidate", pe=value.report["unsigned_pe"])
    receipt.write_text(json.dumps(report), encoding="utf-8")
    original_receipt = receipt.read_bytes()
    final = bytearray(value.binary)
    if change == "unsigned-image":
        final[0x350] ^= 1
    alias = value.root / "must not overwrite.json"
    def sign(path, profile, *, expected_sha256):
        assert expected_sha256 == sha(value.unsigned)
        path.write_bytes(final)
        return signature(bytes(final))
    @contextmanager
    def verified(path, profile):
        if change == "linked-receipt":
            os.link(receipt, alias)
        yield signature(path.read_bytes())
    monkeypatch.setattr(value.support, "sign_file", sign)
    monkeypatch.setattr(value.support, "verified_signature", verified)
    monkeypatch.setattr(launcher_module, "signing_support", lambda: value.support)
    with pytest.raises(ValueError):
        launcher_module.publish_evidence(value.root, report, value.profile_path)
    assert receipt.read_bytes() == original_receipt
    if change == "linked-receipt":
        assert alias.read_bytes() == original_receipt
    assert not list(value.root.glob("build-evidence.json.*.tmp"))
