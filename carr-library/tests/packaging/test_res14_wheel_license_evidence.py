"""Read-only evidence on tiny synthetic ZIP wheels, not product installation."""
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


@pytest.fixture
def fixture(tmp_path):
    wheels = tmp_path / "wheelhouse"
    wheels.mkdir()
    wheel = wheels / "example_fixture-1.0-py3-none-any.whl"
    prefix = "example_fixture-1.0.dist-info/"
    with ZipFile(wheel, "w") as archive:
        archive.writestr(prefix + "METADATA", "Metadata-Version: 2.4\nName: example-fixture\nVersion: 1.0\n"
                         "License-Expression: MIT\nLicense-File: LICENSE\nLicense-File: MISSING\n\n")
        archive.writestr(prefix + "licenses/LICENSE", b"Synthetic notice bytes")
    digest = sha256(wheel.read_bytes()).hexdigest()
    lock = tmp_path / "runtime.lock"
    lock.write_text("example-fixture==1.0 --hash=sha256:" + digest + "\n")
    sbom = tmp_path / "runtime.json"
    sbom.write_text(json.dumps(dict(bomFormat="CycloneDX", specVersion="1.5",
        components=[dict(name="example-fixture", version="1.0",
                         hashes=[dict(alg="SHA-256", content=digest)])])))
    return lock, sbom, wheels, wheel


def test_exact_identity_and_missing_declared_notice_retained(fixture):
    lock, sbom, wheels, wheel = fixture
    before = wheel.read_bytes()
    result = audit.audit(lock, sbom, wheels)
    row, = result["components"]
    assert row["sha256"] == sha256(before).hexdigest()
    assert row["license_expression"] == "MIT"
    assert row["declared_license_files"] == ["LICENSE", "MISSING"]
    assert row["missing_declared_files"] == ["MISSING"]
    assert row["notice_review_required"] is True
    assert row["license_members"][0]["sha256"] == sha256(b"Synthetic notice bytes").hexdigest()
    assert result["redistribution_clearance"] == "NOT_ESTABLISHED"
    assert wheel.read_bytes() == before


@pytest.mark.parametrize("damage", ["extra", "removed", "changed", "different-sbom"])
def test_wheel_and_sbom_identity_refusal(fixture, damage):
    lock, sbom, wheels, wheel = fixture
    if damage == "extra":
        (wheels / "unexpected.txt").write_text("extra")
    elif damage == "removed":
        wheel.unlink()
    elif damage == "changed":
        with ZipFile(wheel, "a") as archive:
            archive.writestr("extra", b"changed")
    else:
        data = json.loads(sbom.read_text())
        data["components"][0]["hashes"][0]["content"] = "0" * 64
        sbom.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        audit.audit(lock, sbom, wheels)


@pytest.mark.parametrize("name", ["../LICENSE", "/LICENSE", "nested/../LICENSE", "nested\\LICENSE"])
def test_declared_license_path_cannot_escape_archive(fixture, name):
    from email.parser import BytesParser
    _, _, _, wheel = fixture
    metadata = BytesParser().parsebytes(("License-File: " + name + "\n\n").encode())
    with pytest.raises(ValueError, match="unsafe declared"):
        audit._license_members(wheel, metadata)


@pytest.mark.parametrize("member", [
    "example_fixture/LICENSE",
    "example_fixture/ThirdPartyNotices.txt",
    "example_fixture/third_party_notices.md",
    "example_fixture/COPYING",
    "example_fixture/vendor/LICENSE-MIT.txt",
    "example_fixture/vendor/LICENSE_APACHE",
])
def test_packaged_notice_outside_dist_info_is_retained(fixture, member):
    from email.parser import BytesParser
    _, _, _, wheel = fixture
    with ZipFile(wheel, "a") as archive:
        archive.writestr(member, b"Bundled notice fixture")
        archive.writestr("example_fixture/license.py", b"# Not a notice")
    _, _, rows = audit._license_members(wheel, BytesParser().parsebytes(b"\n"))
    records = {row["path"]: row for row in rows}
    assert records[member]["sha256"] == sha256(b"Bundled notice fixture").hexdigest()
    assert "example_fixture/license.py" not in records


@pytest.mark.parametrize("member", ["../LICENSE", "/LICENSE", "pkg/../NOTICE", "pkg\\LICENSE"])
def test_unsafe_discovered_notice_member_is_refused(fixture, member):
    from email.parser import BytesParser
    _, _, _, wheel = fixture
    # ZipInfo constructed from a string normalizes native separators on Windows.
    # Write the hostile raw ZIP name, not a sanitized fixture.
    entry = ZipInfo(member)
    entry.filename = member
    with ZipFile(wheel, "a") as archive:
        archive.writestr(entry, b"untrusted path")
    with ZipFile(wheel) as archive:
        assert archive.infolist()[-1].orig_filename == member
    with pytest.raises(ValueError, match="unsafe license archive member"):
        audit._license_members(wheel, BytesParser().parsebytes(b"\n"))


@pytest.mark.parametrize("defect", [
    "valid", "legacy-unmarked", "wrong-expression", "missing-expression", "duplicate-expression",
    "invalid-expression", "noncanonical-expression", "missing-digest", "different-digest",
    "multiple-digests", "duplicate-marker", "unknown-source", "malformed-properties",
])
def test_explicit_wheel_license_declaration(defect):
    from email.parser import BytesParser
    digest = "a" * 64
    marker = {"name": "carr:license-source", "value": "wheel-metadata:License-Expression"}
    component = {"properties": [marker], "licenses": [{"expression": "MIT"}],
                 "hashes": [{"alg": "SHA-256", "content": digest}]}
    header = "License-Expression: MIT\n"
    if defect == "legacy-unmarked":
        component.pop("properties")
        component["licenses"] = [{"license": {"id": "BSD-3-Clause"}}]
    elif defect == "wrong-expression":
        component["licenses"] = [{"expression": "BSD-3-Clause"}]
    elif defect == "missing-expression":
        header = ""
    elif defect == "duplicate-expression":
        header += "License-Expression: MIT\n"
    elif defect == "invalid-expression":
        header = "License-Expression: not-a-license\n"
        component["licenses"] = [{"expression": "not-a-license"}]
    elif defect == "noncanonical-expression":
        header = "License-Expression: mit\n"
        component["licenses"] = [{"expression": "mit"}]
    elif defect == "missing-digest":
        component.pop("hashes")
    elif defect == "different-digest":
        component["hashes"][0]["content"] = "b" * 64
    elif defect == "multiple-digests":
        component["hashes"].append({"alg": "SHA-256", "content": "b" * 64})
    elif defect == "duplicate-marker":
        component["properties"].append(dict(marker))
    elif defect == "unknown-source":
        marker["value"] = "unreviewed"
    elif defect == "malformed-properties":
        component["properties"] = {"name": "carr:license-source"}
    metadata = BytesParser().parsebytes((header + "\n").encode())
    if defect in ("valid", "legacy-unmarked"):
        audit._validate_wheel_license_declaration(component, metadata, digest)
    else:
        with pytest.raises(ValueError):
            audit._validate_wheel_license_declaration(component, metadata, digest)


def test_declared_license_mismatch_is_rejected_by_real_audit(fixture):
    lock, sbom, wheels, _ = fixture
    data = json.loads(sbom.read_text())
    component = data["components"][0]
    component["properties"] = [{"name": "carr:license-source",
                                "value": "wheel-metadata:License-Expression"}]
    component["licenses"] = [{"expression": "BSD-3-Clause"}]
    sbom.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="license expression differs"):
        audit.audit(lock, sbom, wheels)
    component["licenses"] = [{"expression": "MIT"}]
    sbom.write_text(json.dumps(data))
    result = audit.audit(lock, sbom, wheels)
    assert result["components"][0]["notice_review_required"] is True
    assert result["redistribution_clearance"] == "NOT_ESTABLISHED"


@pytest.mark.parametrize("prefix, count", [("windows", 6), ("windows-semantic", 20)])
def test_reviewed_windows_wheel_license_declarations_are_bound_to_lock(prefix, count):
    from email.parser import BytesParser
    root = Path(__file__).resolve().parents[2] / "packaging"
    pins = audit.bundle.read_lock(root / f"{prefix}-cp311.lock")
    bom = audit.bundle.load_runtime_sbom((root / f"{prefix}-sbom.cdx.json").read_bytes())
    audit.bundle.validate_runtime_sbom(bom, pins)
    marked = [item for item in bom["components"] if any(
        p.get("name") == "carr:license-source" for p in item.get("properties", []))]
    assert len(marked) >= count
    for item in marked:
        digest, = [h["content"] for h in item["hashes"] if h["alg"] == "SHA-256"]
        version, permitted = pins[audit.bundle.canonicalize_name(item["name"])]
        assert item["version"] == version
        assert digest in permitted
        expression = item["licenses"][0]["expression"]
        metadata = BytesParser().parsebytes(f"License-Expression: {expression}\n\n".encode())
        audit._validate_wheel_license_declaration(item, metadata, digest)
