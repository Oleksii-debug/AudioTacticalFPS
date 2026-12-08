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
    if defect == "valid":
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
        source, = [p["value"] for p in item["properties"] if p["name"] == "carr:license-source"]
        if source == "reviewed-upstream:LICENSE":
            record = json.loads((root / "wheel-notices/SOURCES.json").read_text(encoding="utf-8"))
            notices = [row for row in record if row["component"] == item["name"] and row["version"] == version]
            audit._validate_wheel_license_declaration(item, BytesParser().parsebytes(b"\n"), digest, notices)
            continue
        if source == "reviewed-embedded:LICENSE":
            expected, = [case for case in _EMBEDDED_CASES if case[:3] == (item["name"], version, digest)]
            assert expression == expected[3]
            files = [{"path": path, "sha256": checksum, "text_candidate": True, "nonblank": True}
                     for path, checksum in expected[4]]
            audit._validate_wheel_license_declaration(
                item, _embedded_metadata(item["name"]), digest, [], files, [])
            continue
        field = {"wheel-metadata:License-Expression": "License-Expression",
                 "wheel-metadata:License": "License",
                 "wheel-metadata:License-reviewed-alias": "License"}[source]
        declaration = expression
        if source == "wheel-metadata:License-reviewed-alias":
            declaration, reviewed_expression = audit._REVIEWED_LEGACY_LICENSE_ALIASES[
                (item["name"], version, digest)]
            assert expression == reviewed_expression
        metadata = BytesParser().parsebytes(f"{field}: {declaration}\n\n".encode())
        audit._validate_wheel_license_declaration(item, metadata, digest)


@pytest.mark.parametrize("header, expression, digest_match, accepted", [
    ("License: MIT\n", "MIT", True, True),
    ("License: BSD-3-Clause\n", "BSD-3-Clause", True, True),
    ("License: MPL-2.0 AND MIT\n", "MPL-2.0 AND MIT", True, True),
    ("License: Apache-2.0\n", "Apache-2.0", True, True),
    ("License: mit\n", "mit", True, False),
    ("License: Apache 2.0\n", "Apache-2.0", True, False),
    ("License: MIT License\n", "MIT", True, False),
    ("License: MIT\nLicense: MIT\n", "MIT", True, False),
    ("License: MIT\nLicense-Expression: MIT\n", "MIT", True, False),
    ("License: MIT\nLicense-Expression: Apache-2.0\n", "MIT", True, False),
    ("License-Expression: MIT\n", "MIT", True, False),
    ("Classifier: License :: OSI Approved :: MIT License\n", "MIT", True, False),
    ("License: MIT\n", "BSD-3-Clause", True, False),
    ("License: MIT\n", "MIT", False, False),
    ("License: BSD-3-Clause, Apache-2.0, dependency licenses\n", "BSD-3-Clause", True, False),
])
def test_exact_legacy_license_field_is_not_classification_or_clearance(header, expression, digest_match, accepted):
    from email.parser import BytesParser
    digest = "a" * 64
    component = {"properties": [{"name": "carr:license-source", "value": "wheel-metadata:License"}],
                 "licenses": [{"expression": expression}],
                 "hashes": [{"alg": "SHA-256", "content": digest if digest_match else "b" * 64}]}
    metadata = BytesParser().parsebytes((header + "\n").encode())
    if accepted:
        audit._validate_wheel_license_declaration(component, metadata, digest)
    else:
        with pytest.raises(ValueError):
            audit._validate_wheel_license_declaration(component, metadata, digest)


def test_legacy_license_selected_wheel_audit_preserves_clearance_boundary(fixture):
    lock, sbom, wheels, wheel = fixture
    with ZipFile(wheel, "w") as archive:
        archive.writestr("example_fixture-1.0.dist-info/METADATA",
                         "Metadata-Version: 2.1\nName: example-fixture\nVersion: 1.0\nLicense: MIT\n\n")
        archive.writestr("example_fixture-1.0.dist-info/LICENSE", b"Synthetic notice bytes")
    digest = sha256(wheel.read_bytes()).hexdigest()
    lock.write_text("example-fixture==1.0 --hash=sha256:" + digest + "\n")
    data = json.loads(sbom.read_text())
    component = data["components"][0]
    component["hashes"] = [{"alg": "SHA-256", "content": digest}]
    component["properties"] = [{"name": "carr:license-source", "value": "wheel-metadata:License"}]
    component["licenses"] = [{"expression": "MIT"}]
    sbom.write_text(json.dumps(data))
    result = audit.audit(lock, sbom, wheels)
    row, = result["components"]
    assert row["legacy_license"] == "MIT"
    assert row["license_expression"] is None
    assert row["sha256"] == digest
    assert result["redistribution_clearance"] == "NOT_ESTABLISHED"
    component["licenses"] = [{"expression": "BSD-3-Clause"}]
    sbom.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="license expression differs"):
        audit.audit(lock, sbom, wheels)


@pytest.mark.parametrize("prefix, count", [("windows", 3), ("windows-semantic", 12)])
def test_legacy_wheel_declarations_are_explicit_and_counted(prefix, count):
    root = Path(__file__).resolve().parents[2] / "packaging"
    bom = audit.bundle.load_runtime_sbom((root / f"{prefix}-sbom.cdx.json").read_bytes())
    marked = [item for item in bom["components"] if
              {"name": "carr:license-source", "value": "wheel-metadata:License"} in item.get("properties", [])]
    assert len(marked) == count


# Independent expected values from the selected wheel audit, run 46818948946.
_REVIEWED_ALIAS_CASES = [
    ("flatbuffers", "25.12.19", "7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4", "Apache 2.0", "Apache-2.0"),
    ("onnxruntime", "1.32.0", "d7e0c45cc5f456ad7805e6dd256a7662736cda9c2fd17becae194eb3c2f6df72", "MIT License", "MIT"),
    ("protobuf", "7.36.2", "a300819d441e078a5608c0d3c709796bb548136058fda017ae51d425b44fd353", "3-Clause BSD License", "BSD-3-Clause"),
    ("shellingham", "1.5.4", "7ecfff8f2fd72616f7481040475a65b2bf8af90a56c89140852d1120324e8686", "ISC License", "ISC"),
    ("win32-setctime", "1.2.1", "a9edc685b35414bec69392c866ed82456ad125ac4a6a4b703ec1d8b462d4f477", "MIT license", "MIT"),
]


@pytest.mark.parametrize("name,version,digest,label,expression", _REVIEWED_ALIAS_CASES)
@pytest.mark.parametrize("mutation", [
    "none", "name", "version", "digest", "sbom-hash", "label", "expression",
    "legacy-duplicate", "modern-conflict", "classifier-only", "canonical-marker",
    "marker-duplicate",
])
def test_exact_reviewed_alias(name, version, digest, label, expression, mutation):
    from email.parser import BytesParser
    component = {"name": name, "version": version,
                 "properties": [{"name": "carr:license-source", "value": "wheel-metadata:License-reviewed-alias"}],
                 "licenses": [{"expression": expression}],
                 "hashes": [{"alg": "SHA-256", "content": digest}]}
    headers = "License: " + label + "\n"
    if mutation == "name":
        component["name"] = "unreviewed-package"
    elif mutation == "version":
        component["version"] = "999.0"
    elif mutation == "digest":
        digest = "0" * 64
        component["hashes"][0]["content"] = digest
    elif mutation == "sbom-hash":
        component["hashes"][0]["content"] = "0" * 64
    elif mutation == "label":
        headers = "License: " + label + " and other terms\n"
    elif mutation == "expression":
        component["licenses"] = [{"expression": "GPL-3.0-only"}]
    elif mutation == "legacy-duplicate":
        headers *= 2
    elif mutation == "modern-conflict":
        headers += "License-Expression: " + expression + "\n"
    elif mutation == "classifier-only":
        headers = "Classifier: License :: OSI Approved :: MIT License\n"
    elif mutation == "canonical-marker":
        component["properties"][0]["value"] = "wheel-metadata:License"
    elif mutation == "marker-duplicate":
        component["properties"] *= 2
    metadata = BytesParser().parsebytes((headers + "\n").encode())
    if mutation == "none":
        audit._validate_wheel_license_declaration(component, metadata, digest)
    else:
        with pytest.raises(ValueError):
            audit._validate_wheel_license_declaration(component, metadata, digest)


def test_reviewed_aliases_are_exactly_in_semantic_sbom():
    root = Path(__file__).resolve().parents[2] / "packaging"
    for prefix in ("windows", "windows-semantic"):
        pins = audit.bundle.read_lock(root / f"{prefix}-cp311.lock")
        bom = audit.bundle.load_runtime_sbom((root / f"{prefix}-sbom.cdx.json").read_bytes())
        audit.bundle.validate_runtime_sbom(bom, pins)
        actual = {}
        for component in bom["components"]:
            if {"name": "carr:license-source", "value": "wheel-metadata:License-reviewed-alias"} not in component.get("properties", []):
                continue
            digest, = [h["content"] for h in component["hashes"] if h["alg"] == "SHA-256"]
            actual[(component["name"], component["version"], digest)] = component["licenses"]
            assert digest in pins[component["name"]][1]
        expected = {} if prefix == "windows" else {
            (name, version, digest): [{"expression": expression}]
            for name, version, digest, _, expression in _REVIEWED_ALIAS_CASES
        }
        assert actual == expected


def test_reviewed_alias_real_audit_keeps_clearance_separate(fixture, monkeypatch):
    lock, sbom, wheels, wheel = fixture
    with ZipFile(wheel, "w") as archive:
        archive.writestr("example_fixture-1.0.dist-info/METADATA",
                         "Metadata-Version: 2.1\nName: example-fixture\nVersion: 1.0\nLicense: MIT License\n\n")
        archive.writestr("example_fixture-1.0.dist-info/LICENSE", b"Synthetic notice bytes")
    digest = sha256(wheel.read_bytes()).hexdigest()
    lock.write_text("example-fixture==1.0 --hash=sha256:" + digest + "\n")
    data = json.loads(sbom.read_text())
    component = data["components"][0]
    component["hashes"] = [{"alg": "SHA-256", "content": digest}]
    component["properties"] = [{"name": "carr:license-source", "value": "wheel-metadata:License-reviewed-alias"}]
    component["licenses"] = [{"expression": "MIT"}]
    sbom.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="unreviewed legacy"):
        audit.audit(lock, sbom, wheels)
    monkeypatch.setitem(audit._REVIEWED_LEGACY_LICENSE_ALIASES,
                        ("example-fixture", "1.0", digest), ("MIT License", "MIT"))
    result = audit.audit(lock, sbom, wheels)
    assert result["components"][0]["legacy_license"] == "MIT License"
    assert result["components"][0]["license_expression"] is None
    assert result["redistribution_clearance"] == "NOT_ESTABLISHED"


@pytest.mark.parametrize("name,version,digest,expression", [
    ("loguru","0.7.3","31a33c10c8e1e10422bfd431aeb5d351c7cf7fa671e3c4df004162264b28220c","MIT"),
    ("tokenizers","0.23.3","1f0823bb00c5fdc98e487354d54dd55a03848d61a1a0bf29a68c77f24f3b26c3","Apache-2.0"),
])
@pytest.mark.parametrize("mutation", ["valid", "name", "version", "digest", "sbom-hash",
    "expression", "missing", "duplicate", "commit", "source", "file", "notice-hash",
    "notice-version", "notice-component", "modern", "legacy", "duplicate-marker"])
def test_reviewed_upstream_license_requires_exact_notice(name, version, digest, expression, mutation):
    from email.parser import BytesParser
    root = Path(__file__).resolve().parents[2] / "packaging"
    records = json.loads((root / "wheel-notices/SOURCES.json").read_text(encoding="utf-8"))
    notices = [row for row in records if row["component"] == name]
    component = {"name": name, "version": version,
                 "properties": [{"name": "carr:license-source", "value": "reviewed-upstream:LICENSE"}],
                 "hashes": [{"alg": "SHA-256", "content": digest}],
                 "licenses": [{"expression": expression}]}
    header = ""
    if mutation == "name": component["name"] = "other"
    elif mutation == "version": component["version"] = "9.9"
    elif mutation == "digest":
        digest = "0" * 64
        component["hashes"][0]["content"] = digest
    elif mutation == "sbom-hash": component["hashes"][0]["content"] = "0" * 64
    elif mutation == "expression": component["licenses"] = [{"expression": "GPL-3.0-only"}]
    elif mutation == "missing": notices = []
    elif mutation == "duplicate": notices *= 2
    elif mutation in ("commit", "source", "file"): notices[0][mutation] = "changed"
    elif mutation == "notice-hash": notices[0]["sha256"] = "0" * 64
    elif mutation == "notice-version": notices[0]["version"] = "9.9"
    elif mutation == "notice-component": notices[0]["component"] = "other"
    elif mutation == "modern": header = "License-Expression: " + expression + "\n"
    elif mutation == "legacy": header = "License: " + expression + "\n"
    elif mutation == "duplicate-marker": component["properties"] *= 2
    metadata = BytesParser().parsebytes((header + "\n").encode())
    if mutation == "valid":
        audit._validate_wheel_license_declaration(component, metadata, digest, notices)
        from hashlib import sha256
        assert sha256((root / "wheel-notices" / notices[0]["file"]).read_bytes()).hexdigest() == notices[0]["sha256"]
    else:
        with pytest.raises(ValueError):
            audit._validate_wheel_license_declaration(component, metadata, digest, notices)


@pytest.mark.parametrize("mutation", ["valid", "omitted", "missing", "body", "provenance", "wheel"])
def test_full_audit_reviewed_upstream_source(fixture, monkeypatch, mutation):
    lock, sbom, wheels, wheel = fixture
    with ZipFile(wheel, "w") as archive:
        archive.writestr("example_fixture-1.0.dist-info/METADATA",
                         "Metadata-Version: 2.4\nName: example-fixture\nVersion: 1.0\n\n")
    digest = sha256(wheel.read_bytes()).hexdigest()
    lock.write_text("example-fixture==1.0 --hash=sha256:" + digest + "\n")
    data = json.loads(sbom.read_text())
    component = data["components"][0]
    component["hashes"] = [{"alg": "SHA-256", "content": digest}]
    component["properties"] = [{"name": "carr:license-source", "value": "reviewed-upstream:LICENSE"}]
    component["licenses"] = [{"expression": "MIT"}]
    sbom.write_text(json.dumps(data))
    notices = lock.parent / "notices"
    notices.mkdir()
    body = b"Synthetic license fixture"
    record = {"component": "example-fixture", "version": "1.0", "file": "fixture-LICENSE.txt",
              "sha256": sha256(body).hexdigest(), "commit": "a" * 40,
              "source": "https://example.invalid/repo/blob/" + "a" * 40 + "/LICENSE"}
    monkeypatch.setitem(audit._REVIEWED_UPSTREAM_LICENSES, ("example-fixture", "1.0", digest), ("MIT", dict(record)))
    (notices / record["file"]).write_bytes(body)
    if mutation == "omitted": notices = None
    elif mutation == "missing": (notices / record["file"]).unlink()
    elif mutation == "body": (notices / record["file"]).write_bytes(b"Changed license fixture")
    elif mutation == "provenance":
        record["commit"] = "b" * 40
        record["source"] = "https://example.invalid/repo/blob/" + "b" * 40 + "/LICENSE"
    elif mutation == "wheel":
        with ZipFile(wheel, "a") as archive:
            archive.writestr("extra.txt", b"changed")
    if notices is not None:
        (notices / "SOURCES.json").write_text(json.dumps([record]), encoding="utf-8")
    if mutation == "valid":
        report = audit.audit(lock, sbom, wheels, notices=notices)
        assert report["redistribution_clearance"] == "NOT_ESTABLISHED"
        row, = report["components"]
        assert row["source_sbom_licenses"] == [{"expression": "MIT"}]
        assert row["license_expression"] is None and row["legacy_license"] is None
        assert row["reviewed_supplemental_notices"] == [record]
        assert row["notice_review_required"] is False
    else:
        with pytest.raises((ValueError, FileNotFoundError)):
            audit.audit(lock, sbom, wheels, notices=notices)


# Independently recorded actual selected-wheel members, run 46818948946.
# Exact selected mmh3 wheel header; MIT notice retained verbatim.
_MMH3_LEGACY_HEADER = "MIT License\r\n        \r\n        Copyright (c) 2011-2026 Hajime Senuma\r\n        \r\n        Permission is hereby granted, free of charge, to any person obtaining a copy\r\n        of this software and associated documentation files (the \"Software\"), to deal\r\n        in the Software without restriction, including without limitation the rights\r\n        to use, copy, modify, merge, publish, distribute, sublicense, and/or sell\r\n        copies of the Software, and to permit persons to whom the Software is\r\n        furnished to do so, subject to the following conditions:\r\n        \r\n        The above copyright notice and this permission notice shall be included in all\r\n        copies or substantial portions of the Software.\r\n        \r\n        THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR\r\n        IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,\r\n        FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE\r\n        AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER\r\n        LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,\r\n        OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE\r\n        SOFTWARE."


def _embedded_metadata(name, header=None):
    from email.parser import BytesParser
    if header is None and name == "numpy":
        text = (Path(__file__).parent / "fixtures" / "numpy-2.3.5-license.txt").read_text(encoding="utf-8")
        header = "License: " + text.replace("\n", "\n         ") + "\n"
    if header is None:
        header = ("License: " + _MMH3_LEGACY_HEADER + "\r\n" if name == "mmh3"
                  else "License: PSFL\r\n" if name == "defusedxml"
                  else "License: wxWindows Library License (https://opensource.org/licenses/wxwindows.php)\r\n"
                  if name == "wxpython" else "")
    return BytesParser().parsebytes((header + "\r\n").encode("utf-8"))


_EMBEDDED_CASES = [
    ("numpy", "2.3.5", "a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c",
     "BSD-3-Clause AND MIT AND Zlib AND BSD-3-Clause-Open-MPI AND (GPL-3.0-or-later WITH GCC-exception-3.1) AND (NCSA OR BSD-3-Clause)", (
        ("numpy-2.3.5.dist-info/LICENSE.txt", "596b953e1dcbe829b32ae444387efa15003fc6abdeca8a2179f364a6364c286e"),
        ("numpy/_core/include/numpy/random/LICENSE.txt", "d544761558b510866c21f7e8a2d5716fca76e0b98117e3b6b86314db7244d150"),
        ("numpy/ma/LICENSE", "d78dbb208b80d92b4d333e41a4baae50d12444f46e53199fa7726a91de6e2da7"),
        ("numpy/random/LICENSE.md", "b4bc2f4fa1c95778f1ed3dd8f14706bece399475b978f9f34b5d3cd72521b48a"),
    )),
    ("wxpython", "4.2.4", "f48fe7b9f22c7733a06b5901559b5b7e4835fa852cbef0f620ffd0a0030aaf73",
     "LGPL-2.0-or-later WITH WxWindows-exception-3.1 AND BSD-2-Clause", (
        ("wx/lib/pubsub/LICENSE_BSD_Simple.txt", "42b972151ea0ca1fba614bec8a057abafba9aefca49130e1d86473aad33a2950"),
        ("wxpython-4.2.4.dist-info/licenses/LICENSE.txt", "0d5cca7fb8ee32d9313e3b1660a009846caaef4fe166e493c7ca4dfd95a0ab5c"),
    )),
    ("defusedxml", "0.7.1", "a352e7e428770286cc899e2542b6cdaedb2b4953ff269a210103ec58f6198a61", "PSF-2.0", (
        ("defusedxml-0.7.1.dist-info/LICENSE", "b80ce9da8c42a1f91079627fbbe2bf27210ae108a0ffe5f077d5b08e076c24c8"),
    )),
    ("quickjs-ng", "0.18.0.2", "b8d7376657094402ea6c214c9017633fb015568d0242ed1cb41c19620388864d", "MIT", (
        ("quickjs_ng-0.18.0.2.dist-info/licenses/LICENSE", "eac6e04a1feb150e577c140f4897b23be9e95384292482b4da74f493358c6f4d"),
    )),
    ("mmh3", "5.3.1", "dbb93d9ce4ce756952329aa4c583c54140f95dabe226f2b6937b17cb1ab4d817", "MIT", (
        ("mmh3-5.3.1.dist-info/licenses/LICENSE", "3bb6a905a54b7e1fbcaf21f60c35cbec5d19355e0ad428666e8e24017c2e52cd"),
    )),
    ("py-rust-stemmers", "0.1.8", "13b25ce65509ff7e37725bd38c62704f32ae0604ac0899f43c8cce41d5543212", "MIT", (
        ("py_rust_stemmers-0.1.8.dist-info/licenses/LICENSE", "9449057776c984e88e29ea1ee135caeba2347756d0c74480f7afc4f16f636f68"),
    )),
    ("colorama", "0.4.6", "4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6", "BSD-3-Clause", (
        ("colorama-0.4.6.dist-info/licenses/LICENSE.txt", "cac35c02686e5d04a5a7140bfb3b36e73aed496656e891102e428886d7930318"),
    )),
    ("markdown-it-py", "4.3.0", "7aa1511a46c39138de78d9eba92ce47e63124d8003fc98b3a351909e04239efa", "MIT", (
        ("markdown_it_py-4.3.0.dist-info/licenses/LICENSE", "4a2260d6e2cd0f5a151a1e86dbfe7d3ed552b1e2beabf9941c1ba5c49cbce484"),
        ("markdown_it_py-4.3.0.dist-info/licenses/LICENSE.markdown-it", "792c48c5a849a15fdf9e37e8bcf9e6d1dd13b32b46c642a748a0a46a9919d473"),
    )),
    ("mdurl", "0.1.2", "84008a41e51615a49fc9966191ff91509e3c40b939176e643fd50a5c2196b8f8", "MIT", (
        ("mdurl-0.1.2.dist-info/LICENSE", "7c605df6e28667a9603118e98274f64a49ce3eed0d26fccce9534a345e0ef955"),
    )),
]


@pytest.mark.parametrize("name,version,digest,expression,members", _EMBEDDED_CASES)
@pytest.mark.parametrize("mutation", ["valid", "name", "version", "digest", "sbom-hash",
    "expression", "absent", "missing-member", "duplicate", "extra", "path", "member-hash",
    "opaque", "blank", "missing-declared", "supplemental", "modern", "legacy", "duplicate-marker"])
def test_reviewed_embedded_license_exact_inventory(name, version, digest, expression, members, mutation):
    from email.parser import BytesParser
    component = {"name": name, "version": version,
                 "properties": [{"name": "carr:license-source", "value": "reviewed-embedded:LICENSE"}],
                 "hashes": [{"alg": "SHA-256", "content": digest}],
                 "licenses": [{"expression": expression}]}
    files = [{"path": path, "sha256": checksum, "text_candidate": True, "nonblank": True}
             for path, checksum in members]
    header, notices, missing = None, [], []
    if mutation == "name": component["name"] = "other"
    elif mutation == "version": component["version"] = "9.9"
    elif mutation == "digest":
        digest = "0" * 64
        component["hashes"][0]["content"] = digest
    elif mutation == "sbom-hash": component["hashes"][0]["content"] = "0" * 64
    elif mutation == "expression": component["licenses"] = [{"expression": "GPL-3.0-only"}]
    elif mutation == "absent": files = None
    elif mutation == "missing-member": files.pop()
    elif mutation == "duplicate": files.append(dict(files[0]))
    elif mutation == "extra": files.append(dict(files[0], path="extra/LICENSE"))
    elif mutation == "path": files[0]["path"] = "other/LICENSE"
    elif mutation == "member-hash": files[0]["sha256"] = "0" * 64
    elif mutation == "opaque": files[0]["text_candidate"] = False
    elif mutation == "blank": files[0]["nonblank"] = False
    elif mutation == "missing-declared": missing = ["MISSING"]
    elif mutation == "supplemental": notices = [{"file": "unexpected.txt"}]
    elif mutation == "modern": header = "License-Expression: " + expression + "\n"
    elif mutation == "legacy": header = "License: " + expression + "\n"
    elif mutation == "duplicate-marker": component["properties"] *= 2
    metadata = _embedded_metadata(name, header)
    if mutation == "valid":
        audit._validate_wheel_license_declaration(component, metadata, digest, notices, files, missing)
    else:
        with pytest.raises(ValueError):
            audit._validate_wheel_license_declaration(component, metadata, digest, notices, files, missing)


@pytest.mark.parametrize("mutation", ["valid", "missing-second", "changed", "undeclared-extra",
                                     "missing-declared", "modern", "wheel"])
def test_full_audit_reviewed_embedded_inventory(fixture, monkeypatch, mutation):
    lock, sbom, wheels, wheel = fixture
    prefix = "example_fixture-1.0.dist-info/"
    members = [(prefix + "licenses/LICENSE", b"Synthetic license fixture"),
               (prefix + "licenses/LICENSE.other", b"Second synthetic notice")]
    headers = "Metadata-Version: 2.4\nName: example-fixture\nVersion: 1.0\n"
    if mutation == "missing-declared": headers += "License-File: MISSING\n"
    if mutation == "modern": headers += "License-Expression: MIT\n"
    with ZipFile(wheel, "w") as archive:
        archive.writestr(prefix + "METADATA", headers + "\n")
        archive.writestr(members[0][0], b"Changed notice" if mutation == "changed" else members[0][1])
        if mutation != "missing-second":
            archive.writestr(*members[1])
        if mutation == "undeclared-extra":
            archive.writestr(prefix + "licenses/NOTICE", b"Additional notice")
    digest = sha256(wheel.read_bytes()).hexdigest()
    lock.write_text("example-fixture==1.0 --hash=sha256:" + digest + "\n")
    data = json.loads(sbom.read_text())
    component = data["components"][0]
    component["hashes"] = [{"alg": "SHA-256", "content": digest}]
    component["properties"] = [{"name": "carr:license-source", "value": "reviewed-embedded:LICENSE"}]
    component["licenses"] = [{"expression": "MIT"}]
    sbom.write_text(json.dumps(data))
    monkeypatch.setitem(audit._REVIEWED_EMBEDDED_LICENSES, ("example-fixture", "1.0", digest),
                        ("MIT", tuple((path, sha256(body).hexdigest()) for path, body in members)))
    if mutation == "wheel":
        with ZipFile(wheel, "a") as archive:
            archive.writestr("extra.txt", b"changed")
    if mutation == "valid":
        result = audit.audit(lock, sbom, wheels)
        assert result["redistribution_clearance"] == "NOT_ESTABLISHED"
        row, = result["components"]
        assert row["source_sbom_licenses"] == [{"expression": "MIT"}]
        assert row["notice_review_required"] is False
        assert len(row["license_members"]) == 2
    else:
        with pytest.raises(ValueError):
            audit.audit(lock, sbom, wheels)


def test_reviewed_embedded_declarations_match_semantic_lock_and_sbom():
    root = Path(__file__).resolve().parents[2] / "packaging"
    for prefix in ("windows", "windows-semantic"):
        pins = audit.bundle.read_lock(root / f"{prefix}-cp311.lock")
        bom = audit.bundle.load_runtime_sbom((root / f"{prefix}-sbom.cdx.json").read_bytes())
        audit.bundle.validate_runtime_sbom(bom, pins)
        actual = {}
        for component in bom["components"]:
            if {"name": "carr:license-source", "value": "reviewed-embedded:LICENSE"} not in component.get("properties", []):
                continue
            digest, = [h["content"] for h in component["hashes"] if h["alg"] == "SHA-256"]
            actual[(component["name"], component["version"], digest)] = component["licenses"]
            assert digest in pins[component["name"]][1]
        expected = {
            (name, version, digest): [{"expression": expression}]
            for name, version, digest, expression, _ in _EMBEDDED_CASES
            if prefix != "windows" or name in {"defusedxml", "quickjs-ng", "wxpython"}
        }
        assert actual == expected


@pytest.mark.parametrize("mutation", ["absent", "duplicate", "modern", "line-ending", "changed"])
def test_mmh3_legacy_header_cannot_be_substituted(mutation):
    name, version, digest, expression, members = next(case for case in _EMBEDDED_CASES if case[0] == "mmh3")
    component = {"name": name, "version": version,
                 "properties": [{"name": "carr:license-source", "value": "reviewed-embedded:LICENSE"}],
                 "hashes": [{"alg": "SHA-256", "content": digest}],
                 "licenses": [{"expression": expression}]}
    files = [{"path": path, "sha256": checksum, "text_candidate": True, "nonblank": True}
             for path, checksum in members]
    header = "License: " + _MMH3_LEGACY_HEADER + "\r\n"
    if mutation == "absent": header = ""
    elif mutation == "duplicate": header += "License: MIT\r\n"
    elif mutation == "modern": header += "License-Expression: MIT\r\n"
    elif mutation == "line-ending": header = header.replace("\r\n", "\n")
    elif mutation == "changed": header = header.replace("2011-2026", "2011-2025")
    with pytest.raises(ValueError):
        audit._validate_wheel_license_declaration(component, _embedded_metadata(name, header), digest, [], files, [])


@pytest.mark.parametrize("legacy", ["MIT", "Apache-2.0", "MIT License", "", "UNKNOWN"])
def test_modern_license_rejects_legacy_header(legacy):
    from email.parser import BytesParser
    digest = "a" * 64
    component = {"properties": [{"name": "carr:license-source",
                                "value": "wheel-metadata:License-Expression"}],
                 "licenses": [{"expression": "MIT"}],
                 "hashes": [{"alg": "SHA-256", "content": digest}]}
    metadata = BytesParser().parsebytes(
        ("License-Expression: MIT\nLicense: " + legacy + "\n\n").encode())
    with pytest.raises(ValueError, match="conflicts with legacy"):
        audit._validate_wheel_license_declaration(component, metadata, digest)


@pytest.mark.parametrize("store,source", [
    ("_REVIEWED_LEGACY_LICENSE_ALIASES", "wheel-metadata:License-reviewed-alias"),
    ("_REVIEWED_UPSTREAM_LICENSES", "reviewed-upstream:LICENSE"),
    ("_REVIEWED_EMBEDDED_LICENSES", "reviewed-embedded:LICENSE"),
])
@pytest.mark.parametrize("mode", ["missing", "substituted", "duplicate", "case-missing"])
def test_reviewed_license_source_cannot_be_downgraded(monkeypatch, store, source, mode):
    from email.parser import BytesParser
    digest = "a" * 64
    monkeypatch.setitem(getattr(audit, store), ("fixture", "1.0", digest), ("MIT", "fixture"))
    component = {"name": "fixture", "version": "1.0",
                 "hashes": [{"alg": "SHA-256", "content": digest}],
                 "licenses": [{"expression": "MIT"}],
                 "properties": [{"name": "carr:license-source", "value": source}]}
    if mode in ("missing", "case-missing"):
        component.pop("properties")
        if mode == "case-missing":
            component["name"] = "FIXTURE"
    elif mode == "substituted":
        component["properties"][0]["value"] = "wheel-metadata:License-Expression"
    else:
        component["properties"] *= 2
    metadata = BytesParser().parsebytes(b"License-Expression: MIT\n\n")
    with pytest.raises(ValueError):
        audit._validate_wheel_license_declaration(component, metadata, digest)


@pytest.mark.parametrize("headers", [
    "License-Expression: MIT\nLicense: MIT",
    "License-Expression: MIT\nLicense: GPL-3.0-only",
    "License-Expression: MIT\nLicense: ",
    "License-Expression: \nLicense: MIT",
    "License-Expression: MIT\nLicense-Expression: MIT",
    "License-Expression: MIT\nLicense-Expression: Apache-2.0",
    "License: MIT\nLicense: MIT",
    "License: \nLicense: MIT",
])
def test_unmarked_metadata_cannot_hide_ambiguous_license_headers(headers):
    from email.parser import BytesParser
    metadata = BytesParser().parsebytes((headers + "\n\n").encode())
    with pytest.raises(ValueError):
        audit._validate_wheel_license_declaration({}, metadata, "a" * 64)


@pytest.mark.parametrize("headers", ["", "License: MIT License", "License-Expression: MIT"])
def test_unmarked_unambiguous_metadata_remains_inventory_only(headers):
    from email.parser import BytesParser
    metadata = BytesParser().parsebytes((headers + "\n\n").encode())
    audit._validate_wheel_license_declaration({}, metadata, "a" * 64)


@pytest.mark.parametrize("paths", [
    ["LICENSE", "LICENSE"],
    ["LICENSE", "license"],
    ["a/NOTICE", "A/notice"],
    [f"MISSING-{i}" for i in range(129)],
])
def test_declared_license_inventory_rejects_duplicate_or_excessive_paths(fixture, paths):
    from email.parser import BytesParser
    _, _, _, wheel = fixture
    metadata = BytesParser().parsebytes(
        ("".join("License-File: " + name + "\n" for name in paths) + "\n").encode())
    with pytest.raises(ValueError, match="ambiguous declared license path|license declaration exceeds"):
        audit._license_members(wheel, metadata)


@pytest.mark.parametrize("paths", [
    [], ["LICENSE"], ["a/LICENSE", "b/LICENSE"],
    [f"MISSING-{i}" for i in range(128)],
])
def test_declared_license_inventory_accepts_distinct_paths_within_budget(fixture, paths):
    from email.parser import BytesParser
    _, _, _, wheel = fixture
    metadata = BytesParser().parsebytes(
        ("".join("License-File: " + name + "\n" for name in paths) + "\n").encode())
    declared, missing, _ = audit._license_members(wheel, metadata)
    assert declared == paths
    assert missing == [name for name in paths if name != "LICENSE"]


# Exact selected wheel records from historical Actions artifact 15575155224
# (core-wheel-evidence.json and semantic-wheel-evidence.json).
_HISTORICAL_METADATA_CASES = [
    ("comtypes", "1.5.0", "c648ed3b243b1eb3b7cb893a873d1b35104ca1c8922061f4b1efafeb255bacb5", "MIT", "License-Expression"),
    ("bibtexparser", "2.1.0", "3b4b1de50ce45ee9091ccca72e1efc8732ab3ef615b70bcecc537c17cd84753e", "MIT", "License-Expression"),
    ("cffi", "2.1.1", "42f6930c31dc7f50732c9ae793c2786c7b6b044195967bbdde40bb9be81c4cc0", "MIT-0", "License-Expression"),
    ("cryptography", "50.0.2", "7afa5a6602a9f29af1f3a2965f831bae7c9d5d597b7cbb716d41ab3b7d89879c", "Apache-2.0 OR BSD-3-Clause", "License-Expression"),
    ("pycparser", "3.12", "a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e", "BSD-3-Clause", "License-Expression"),
    ("pylatexenc", "2.11", "e78e7391d6c104f1ed150e21cfaa58016cdb50aa54406a2eecb793649ffdfdd0", "MIT", "License"),
    ("py3langid", "0.4.0", "c25bd038147951ba3a89efe9ec12cc7d2116cb6f311ff8af84ade398a8bc0616", "BSD-3-Clause", "License-Expression"),
]


@pytest.mark.parametrize("prefix,name,version,digest,expression,field", [
    (prefix, *case)
    for prefix in ("windows", "windows-semantic")
    for case in _HISTORICAL_METADATA_CASES
    if prefix != "windows" or case[0] != "py3langid"
])
def test_historical_metadata_declarations_are_explicit_and_version_bound(
        prefix, name, version, digest, expression, field):
    from email.parser import BytesParser
    root = Path(__file__).resolve().parents[2] / "packaging"
    pins = audit.bundle.read_lock(root / f"{prefix}-cp311.lock")
    bom = audit.bundle.load_runtime_sbom((root / f"{prefix}-sbom.cdx.json").read_bytes())
    audit.bundle.validate_runtime_sbom(bom, pins)
    component, = [item for item in bom["components"] if item["name"] == name]
    assert component["version"] == version
    assert pins[name][0] == version and digest in pins[name][1]
    assert component["hashes"] == [{"alg": "SHA-256", "content": digest}]
    assert component["licenses"] == [{"expression": expression}]
    assert [p for p in component["properties"] if p["name"] == "carr:license-source"] == [
        {"name": "carr:license-source", "value": "wheel-metadata:" + field}]
    metadata = BytesParser().parsebytes(f"{field}: {expression}\n\n".encode())
    audit._validate_wheel_license_declaration(component, metadata, digest)

@pytest.mark.parametrize("header", ["", "License: PSFL\r\nLicense: PSFL\r\n",
                                    "License: PSF-2.0\r\n",
                                    "License: PSFL\r\nLicense-Expression: PSF-2.0\r\n"])
def test_defusedxml_legacy_field_must_match_exact_reviewed_bytes(header):
    name, version, digest, expression, members = next(
        case for case in _EMBEDDED_CASES if case[0] == "defusedxml")
    component = {"name": name, "version": version,
                 "properties": [{"name": "carr:license-source", "value": "reviewed-embedded:LICENSE"}],
                 "hashes": [{"alg": "SHA-256", "content": digest}],
                 "licenses": [{"expression": expression}]}
    files = [{"path": path, "sha256": checksum, "text_candidate": True, "nonblank": True}
             for path, checksum in members]
    with pytest.raises(ValueError):
        audit._validate_wheel_license_declaration(
            component, _embedded_metadata(name, header), digest, [], files, [])


# Once all populated product SBOM declarations have explicit provenance, an
# unmarked populated claim is no longer an admissible inventory-only row.
@pytest.mark.parametrize("header", ["License-Expression: MIT", "License: MIT", ""])
@pytest.mark.parametrize("licenses", [
    [{"expression": "MIT"}], [{"expression": "GPL-3.0-only"}],
    [{"license": {"id": "BSD-3-Clause"}}], None, "", {},
])
@pytest.mark.parametrize("properties", [[], [{"name": "unrelated", "value": "x"}]])
def test_populated_unmarked_claim_refused(header, licenses, properties):
    from email.parser import BytesParser
    digest = "a" * 64
    row = {"name": "fixture", "version": "1.0",
           "hashes": [{"alg": "SHA-256", "content": digest}],
           "licenses": licenses, "properties": properties}
    metadata = BytesParser().parsebytes((header + "\n\n").encode())
    with pytest.raises(ValueError, match="explicit source"):
        audit._validate_wheel_license_declaration(row, metadata, digest)


@pytest.mark.parametrize("header", ["License-Expression: MIT", "License: MIT", ""])
@pytest.mark.parametrize("row", [{}, {"licenses": []},
                                {"properties": [{"name": "other", "value": "yes"}]}])
def test_unresolved_inventory_allowed(header, row):
    from email.parser import BytesParser
    metadata = BytesParser().parsebytes((header + "\n\n").encode())
    audit._validate_wheel_license_declaration(row, metadata, "a" * 64)


@pytest.mark.parametrize("field", ["License-Expression", "License"])
def test_qualified_metadata_cannot_be_downgraded(field):
    from email.parser import BytesParser
    digest = "a" * 64
    row = {"name": "fixture", "version": "1.0",
           "hashes": [{"alg": "SHA-256", "content": digest}],
           "licenses": [{"expression": "MIT"}],
           "properties": [{"name": "carr:license-source", "value": "wheel-metadata:" + field}]}
    metadata = BytesParser().parsebytes((field + ": MIT\n\n").encode())
    audit._validate_wheel_license_declaration(row, metadata, digest)
    row["properties"].clear()
    with pytest.raises(ValueError, match="explicit source"):
        audit._validate_wheel_license_declaration(row, metadata, digest)


@pytest.mark.parametrize("licenses", [[{"expression": "MIT"}], [{"expression": "BSD-3-Clause"}]])
def test_real_audit_cannot_hide_claim_by_removing_marker(fixture, licenses):
    lock, sbom, wheels, _ = fixture
    data = json.loads(sbom.read_text())
    row = data["components"][0]
    row["licenses"] = [{"expression": "MIT"}]
    row["properties"] = [{"name": "carr:license-source", "value": "wheel-metadata:License-Expression"}]
    sbom.write_text(json.dumps(data))
    audit.audit(lock, sbom, wheels)
    row["licenses"] = licenses
    row.pop("properties")
    sbom.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="explicit source"):
        audit.audit(lock, sbom, wheels)
    row.pop("licenses")
    sbom.write_text(json.dumps(data))
    result = audit.audit(lock, sbom, wheels)
    assert result["components"][0]["source_sbom_licenses"] == []
    assert result["redistribution_clearance"] == "NOT_ESTABLISHED"


# Reconstruct the exact mixed-line-ending wheel notice and the full folded
# legacy metadata header from independently retained upstream license text.
def test_numpy_235_exact_source_and_legacy_reconstruction():
    text = (Path(__file__).parent / "fixtures" / "numpy-2.3.5-license.txt").read_text(encoding="utf-8")
    delimiter = "\n----\n\n"
    main, bundled, windows = text.split(delimiter, 2)
    reconstructed = (main.replace("\n", "\r\n") + delimiter
                     + bundled.replace("\n", "\r\n") + delimiter + windows).encode("utf-8")
    assert len(reconstructed) == 46841
    assert sha256(reconstructed).hexdigest() == "596b953e1dcbe829b32ae444387efa15003fc6abdeca8a2179f364a6364c286e"
    metadata = _embedded_metadata("numpy")
    legacy, = metadata.get_all("License")
    assert len(legacy.encode("utf-8")) == 55325
    assert sha256(legacy.encode("utf-8")).hexdigest() == "9c6fafd6916bb00a57a06ce44af52ee0ab2b7c89a382156c1a2ee83d465e9cd9"


@pytest.mark.parametrize("mutation", ["absent", "duplicate", "changed", "truncated", "crlf"])
def test_numpy_235_full_legacy_field_is_required(mutation):
    name, version, digest, expression, members = next(case for case in _EMBEDDED_CASES if case[0] == "numpy")
    metadata = _embedded_metadata(name)
    legacy = metadata["License"]
    del metadata["License"]
    if mutation == "duplicate":
        metadata["License"] = legacy
        metadata["License"] = legacy
    elif mutation == "changed":
        metadata["License"] = legacy + "x"
    elif mutation == "truncated":
        metadata["License"] = legacy[:4096]
    elif mutation == "crlf":
        metadata["License"] = legacy.replace("\n", "\r\n")
    component = {"name": name, "version": version,
                 "properties": [{"name": "carr:license-source", "value": "reviewed-embedded:LICENSE"}],
                 "hashes": [{"alg": "SHA-256", "content": digest}],
                 "licenses": [{"expression": expression}]}
    files = [{"path": path, "sha256": checksum, "text_candidate": True, "nonblank": True}
             for path, checksum in members]
    with pytest.raises(ValueError, match="legacy declaration"):
        audit._validate_wheel_license_declaration(component, metadata, digest, [], files, [])


# PEP 639 permits arbitrary notice leaf names. The exact license root, not
# filename heuristics alone, controls admission of every such member.
_NOTICE_ROOT_PREFIX = "example_fixture-1.0.dist-info/"


@pytest.mark.parametrize("name", [
    _NOTICE_ROOT_PREFIX + "LICENSES/hidden.txt",
    _NOTICE_ROOT_PREFIX.upper() + "licenses/hidden.txt",
    _NOTICE_ROOT_PREFIX + "licenses./hidden.txt",
    _NOTICE_ROOT_PREFIX + "licenses /hidden.txt",
    _NOTICE_ROOT_PREFIX + "licenses\\hidden.txt",
    _NOTICE_ROOT_PREFIX + "licenses//hidden.txt",
    _NOTICE_ROOT_PREFIX + "./licenses/hidden.txt",
    "other/../" + _NOTICE_ROOT_PREFIX + "licenses/hidden.txt",
    "/" + _NOTICE_ROOT_PREFIX + "licenses/hidden.txt",
    "C:/" + _NOTICE_ROOT_PREFIX + "licenses/hidden.txt",
    _NOTICE_ROOT_PREFIX + "licenses:alias/hidden.txt",
    _NOTICE_ROOT_PREFIX + "LICENSES/",
    _NOTICE_ROOT_PREFIX + "licenses/subdir./",
    _NOTICE_ROOT_PREFIX + "licenses/CON/",
    _NOTICE_ROOT_PREFIX + "licenses",
])
def test_noncanonical_notice_root_refused(tmp_path, name):
    from email.parser import BytesParser
    wheel = tmp_path / "example_fixture-1.0-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        info = ZipInfo(name)
        info.filename = name
        archive.writestr(info, b"" if name.endswith("/") else b"notice")
    with pytest.raises(ValueError, match="unsafe license archive member"):
        audit._license_members(wheel, BytesParser().parsebytes(b"\n"))


@pytest.mark.parametrize("mode", [0o120000, 0o100000, 0o010000])
def test_nonordinary_notice_directory_refused(tmp_path, mode):
    from email.parser import BytesParser
    wheel = tmp_path / "example_fixture-1.0-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        info = ZipInfo(_NOTICE_ROOT_PREFIX + "licenses/subdir/")
        info.create_system = 3
        info.external_attr = (mode | 0o700) << 16
        archive.writestr(info, b"")
    with pytest.raises(ValueError, match="ordinary license directory"):
        audit._license_members(wheel, BytesParser().parsebytes(b"\n"))


@pytest.mark.parametrize("name", [
    _NOTICE_ROOT_PREFIX + "licenses/hidden.txt",
    _NOTICE_ROOT_PREFIX + "licenses/nested/third-party.dat",
])
def test_canonical_notice_root_admitted(tmp_path, name):
    from email.parser import BytesParser
    wheel = tmp_path / "example_fixture-1.0-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr(_NOTICE_ROOT_PREFIX + "licenses/", b"")
        archive.writestr(name, b"notice")
        archive.writestr("other/LICENSES/hidden.txt", b"unrelated")
    _, missing, rows = audit._license_members(wheel, BytesParser().parsebytes(b"\n"))
    assert missing == [] and [row["path"] for row in rows] == [name]


@pytest.mark.parametrize("source", ["wheel-metadata:License-Expression", "wheel-metadata:License",
    "wheel-metadata:License-reviewed-alias", "reviewed-upstream:LICENSE", "reviewed-embedded:LICENSE"])
@pytest.mark.parametrize("mutation", ["exact", "uppercase", "other-algorithm", "duplicate", "duplicate-case",
    "conflicting", "missing", "wrong"])
def test_qualified_source_has_one_selected_digest(monkeypatch, source, mutation):
    from email.parser import BytesParser
    digest = "a" * 64
    identity = ("fixture", "1.0", digest)
    component = {"name": identity[0], "version": identity[1], "licenses": [{"expression": "MIT"}],
        "properties": [{"name": "carr:license-source", "value": source}],
        "hashes": [{"alg": "SHA-256", "content": digest}]}
    header, notices, files = "", [], []
    if source == "wheel-metadata:License-Expression":
        header = "License-Expression: MIT\n"
    elif source == "wheel-metadata:License":
        header = "License: MIT\n"
    elif source == "wheel-metadata:License-reviewed-alias":
        header = "License: MIT License\n"
        monkeypatch.setitem(audit._REVIEWED_LEGACY_LICENSE_ALIASES, identity, ("MIT License", "MIT"))
    elif source == "reviewed-upstream:LICENSE":
        record = {"file": "fixture-LICENSE.txt"}
        notices = [record]
        monkeypatch.setitem(audit._REVIEWED_UPSTREAM_LICENSES, identity, ("MIT", record))
    elif source == "reviewed-embedded:LICENSE":
        files = [{"path": "fixture/LICENSE", "sha256": "c" * 64, "text_candidate": True, "nonblank": True}]
        monkeypatch.setitem(audit._REVIEWED_EMBEDDED_LICENSES, identity, ("MIT", (("fixture/LICENSE", "c" * 64),)))
    hashes = component["hashes"]
    if mutation == "uppercase":
        hashes[0]["content"] = digest.upper()
    elif mutation == "other-algorithm":
        hashes.append({"alg": "SHA-512", "content": "d" * 128})
    elif mutation in ("duplicate", "duplicate-case", "conflicting"):
        hashes.append({"alg": "SHA-256", "content": {"duplicate": digest, "duplicate-case": digest.upper(), "conflicting": "b" * 64}[mutation]})
    elif mutation == "missing":
        hashes.clear()
    elif mutation == "wrong":
        hashes[0]["content"] = "b" * 64
    metadata = BytesParser().parsebytes((header + "\n").encode())
    if mutation in ("exact", "uppercase", "other-algorithm"):
        audit._validate_wheel_license_declaration(component, metadata, digest, notices, files, [])
    else:
        with pytest.raises(ValueError, match="selected digest"):
            audit._validate_wheel_license_declaration(component, metadata, digest, notices, files, [])


@pytest.mark.parametrize("profile,version", [("windows", "2.4.6"), ("windows-semantic", "2.3.5")])
@pytest.mark.parametrize("mutation", ["valid", "missing", "foreign-version", "sha256", "commit",
                                      "source", "file", "duplicate", "wheel"])
def test_numpy_native_supplemental_notice_exact_profile(tmp_path, profile, version, mutation):
    from email.parser import BytesParser
    root = Path(__file__).resolve().parents[2] / "packaging"
    pins = audit.bundle.read_lock(root / (profile + "-cp311.lock"))
    bom = json.loads((root / (profile + "-sbom.cdx.json")).read_text(encoding="utf-8"))
    component, = [row for row in bom["components"] if row["name"] == "numpy"]
    digest, = [row["content"] for row in component["hashes"] if row["alg"] == "SHA-256"]
    assert pins["numpy"][0] == version and digest in pins["numpy"][1]
    stage = tmp_path / "stage"
    stage.mkdir()
    audit.bundle.copy_wheel_notices(root / "wheel-notices",
                                  {name: pin[0] for name, pin in pins.items()}, stage)
    target = stage / "notices/wheels"
    records = json.loads((target / "SOURCES.json").read_text(encoding="utf-8"))
    notices = [row for row in records if row["component"] == "numpy"]
    record, = notices
    assert record["version"] == version
    assert sha256((target / record["file"]).read_bytes()).hexdigest() == record["sha256"]
    assert b"1992-2023" in (target / record["file"]).read_bytes()
    assert b"2000-2023" in (target / record["file"]).read_bytes()
    assert b"2006-2023" in (target / record["file"]).read_bytes()
    all_notices = json.loads((root / "wheel-notices/SOURCES.json").read_text(encoding="utf-8"))
    other, = [row for row in all_notices if row["component"] == "numpy" and row["version"] != version]
    assert not (target / other["file"]).exists()
    if version == "2.3.5":
        metadata = _embedded_metadata("numpy")
        expected = next(case for case in _EMBEDDED_CASES if case[0] == "numpy")
        files = [dict(path=p, sha256=h, text_candidate=True, nonblank=True)
                 for p, h in expected[4]]
    else:
        expression = component["licenses"][0]["expression"]
        metadata = BytesParser().parsebytes(("License-Expression: " + expression + "\n\n").encode())
        files = []
    if mutation == "missing":
        notices = []
    elif mutation == "foreign-version":
        notices = [other]
    elif mutation in ("sha256", "commit", "source", "file"):
        notices = [dict(record, **{mutation: "changed"})]
    elif mutation == "duplicate":
        notices *= 2
    elif mutation == "wheel":
        digest = "0" * 64
    if mutation == "valid":
        audit._validate_wheel_license_declaration(component, metadata, digest, notices, files, [],
                                                   require_native_supplemental=True)
        # Declaration-only review is still allowed, without pretending that the
        # missing native supplement has been supplied.
        audit._validate_wheel_license_declaration(component, metadata, digest, [], files, [])
    else:
        with pytest.raises(ValueError, match="native supplemental notice"):
            audit._validate_wheel_license_declaration(component, metadata, digest, notices, files, [],
                                                       require_native_supplemental=True)


@pytest.mark.parametrize("name,valid", [
    ("A" * 255, True), ("A" * 256, False),
    ("\U0001f600" * 127 + "x", True), ("\U0001f600" * 128, False),
    ("dir/" + "A" * 255, True), ("dir/" + "A" * 256, False),
    ("normal/ліцензія.txt", True), ("dir/CON.txt", False),
    ("dir/\ud800.txt", False), ("dir/\u0085.txt", False),
    ("dir/a\x00.txt", False),
])
def test_notice_path_windows_utf16_components(name, valid):
    assert audit._safe_notice_path(name) is valid


@pytest.mark.parametrize("raw,expected", [
    (b"LICENSE", "LICENSE"),
    ("ліцензія.txt".encode(), "ліцензія.txt"),
    ("\U0001f600.txt".encode(), "\U0001f600.txt"),
    (b"\xff.txt", None),
    (b"=?utf-8?b?0LvRltGG0LXQvdC30ZbRjy50eHQ=?=", None),
    (b"A" * 256, None),
])
def test_notice_declaration_utf8_exact_zip_member(fixture, raw, expected):
    from email.parser import BytesParser
    _, _, _, wheel = fixture
    metadata = BytesParser().parsebytes(b"License-File: " + raw + b"\n\n")
    if expected is None:
        with pytest.raises(ValueError, match="unsafe declared"):
            audit._license_members(wheel, metadata)
        return
    member = "example_fixture-1.0.dist-info/licenses/" + expected
    if expected != "LICENSE":
        with ZipFile(wheel, "a") as archive:
            archive.writestr(member, b"Synthetic license fixture")
    declared, missing, records = audit._license_members(wheel, metadata)
    assert declared == [expected]
    assert missing == []
    assert member in {row["path"] for row in records}


def test_notice_unicode_casefold_duplicate(fixture):
    from email.parser import BytesParser
    _, _, _, wheel = fixture
    metadata = BytesParser().parsebytes(
        "License-File: ЛІЦЕНЗІЯ.txt\nLicense-File: ліцензія.txt\n\n".encode())
    with pytest.raises(ValueError, match="ambiguous declared"):
        audit._license_members(wheel, metadata)


@pytest.mark.parametrize("name", ["A" * 256, "\U0001f600" * 128, "nested/\u0085.txt"])
def test_notice_archive_unrepresentable_member_refused(fixture, name):
    from email.parser import BytesParser
    _, _, _, wheel = fixture
    with ZipFile(wheel, "a") as archive:
        archive.writestr("example_fixture-1.0.dist-info/licenses/" + name, b"Synthetic notice")
    with pytest.raises(ValueError, match="unsafe license archive member"):
        audit._license_members(wheel, BytesParser().parsebytes(b"\n"))


@pytest.fixture
def invoke(tmp_path, monkeypatch):
    output = tmp_path / "evidence.json"
    evidence = {"components": [{"name": "fixture", "notice_review_required": True}],
                "redistribution_clearance": "NOT_ESTABLISHED", "text": "Ліцензія"}
    monkeypatch.setattr(audit, "audit", lambda *args: evidence)
    monkeypatch.setattr(sys, "argv", ["audit", "--lock", "fixture.lock", "--sbom", "fixture.json",
                                      "--wheelhouse", "wheels", "--output", str(output)])
    return output, evidence


def test_success_preserves_utf8_and_complete_json(invoke):
    output, evidence = invoke
    audit.main()
    raw = output.read_bytes()
    assert json.loads(raw) == evidence
    assert "Ліцензія".encode() in raw
    assert raw.endswith(b"\n")
    assert list(output.parent.iterdir()) == [output]


@pytest.mark.parametrize("value,error", [(object(), TypeError), (float("nan"), ValueError),
    (float("inf"), ValueError), (float("-inf"), ValueError), ("\ud800", UnicodeEncodeError)])
def test_invalid_report_never_publishes_and_retry_works(invoke, value, error):
    output, evidence = invoke
    evidence["zz_invalid"] = value
    with pytest.raises(error):
        audit.main()
    assert not output.exists()
    assert not list(output.parent.iterdir())
    del evidence["zz_invalid"]
    audit.main()
    assert json.loads(output.read_bytes()) == evidence


def test_existing_report_preserved(invoke):
    output, _ = invoke
    output.write_bytes(b"previous receipt")
    with pytest.raises(FileExistsError):
        audit.main()
    assert output.read_bytes() == b"previous receipt"
    assert list(output.parent.iterdir()) == [output]


def test_fsync_failure_leaves_no_receipt(invoke, monkeypatch):
    output, evidence = invoke
    def fail(_):
        raise OSError("synthetic sync failure")
    with monkeypatch.context() as m:
        m.setattr(audit.os, "fsync", fail)
        with pytest.raises(OSError, match="synthetic sync failure"):
            audit.main()
    assert not list(output.parent.iterdir())
    audit.main()
    assert json.loads(output.read_bytes()) == evidence


def test_link_failure_leaves_no_receipt(invoke, monkeypatch):
    output, evidence = invoke
    def fail(*args):
        raise OSError("synthetic publication failure")
    with monkeypatch.context() as m:
        m.setattr(audit.os, "link", fail)
        with pytest.raises(OSError, match="synthetic publication failure"):
            audit.main()
    assert not list(output.parent.iterdir())
    audit.main()
    assert json.loads(output.read_bytes()) == evidence


def test_competing_writer_is_not_replaced(invoke, monkeypatch):
    output, _ = invoke
    real_link = audit.os.link
    def compete(source, destination):
        assert json.loads(Path(source).read_bytes())["redistribution_clearance"] == "NOT_ESTABLISHED"
        Path(destination).write_bytes(b"competing receipt")
        real_link(source, destination)
    monkeypatch.setattr(audit.os, "link", compete)
    with pytest.raises(FileExistsError):
        audit.main()
    assert output.read_bytes() == b"competing receipt"
    assert list(output.parent.iterdir()) == [output]


def test_audit_failure_never_publishes(invoke, monkeypatch):
    output, _ = invoke
    def fail(*args):
        raise ValueError("untrusted input")
    monkeypatch.setattr(audit, "audit", fail)
    with pytest.raises(ValueError, match="untrusted input"):
        audit.main()
    assert not list(output.parent.iterdir())


def test_existing_directory_preserved(invoke):
    output, _ = invoke
    output.mkdir()
    (output / "keep.txt").write_bytes(b"keep")
    with pytest.raises(OSError):
        audit.main()
    assert (output / "keep.txt").read_bytes() == b"keep"
    assert list(output.parent.iterdir()) == [output]


def _replace_fixture_license_metadata(fixture, headers):
    lock, sbom, wheels, wheel = fixture
    with ZipFile(wheel, "w") as archive:
        archive.writestr("example_fixture-1.0.dist-info/METADATA",
                         b"Metadata-Version: 2.4\nName: example-fixture\nVersion: 1.0\n"
                         + headers + b"\n\n")
        archive.writestr("example_fixture-1.0.dist-info/licenses/LICENSE", b"Synthetic notice bytes")
    digest = sha256(wheel.read_bytes()).hexdigest()
    lock.write_text("example-fixture==1.0 --hash=sha256:" + digest + "\n")
    data = json.loads(sbom.read_text())
    data["components"][0]["hashes"] = [{"alg": "SHA-256", "content": digest}]
    sbom.write_text(json.dumps(data))
    return lock, sbom, wheels


@pytest.mark.parametrize("value", ["MIT", "Ліцензія", "授權 🧾", "MIT\n  Дозвіл",
                                  "Л" * 4097, "=?utf-8?b?0LvRltGG0LXQvdC30ZbRjy50eHQ=?="],
                         ids=["ascii", "ukrainian", "cjk-emoji", "folded", "long", "literal-mime"])
def test_utf8_legacy_license_report_exact(fixture, tmp_path, value):
    paths = _replace_fixture_license_metadata(fixture, ("License: " + value).encode())
    result = audit.audit(*paths)
    row, = result["components"]
    assert row["legacy_license"] == value[:4096]
    assert row["legacy_license_sha256"] == sha256(value.encode()).hexdigest()
    assert row["source_sbom_licenses"] == []
    assert result["redistribution_clearance"] == "NOT_ESTABLISHED"
    output = tmp_path / "receipt.json"
    audit._publish_evidence(output, result)
    assert json.loads(output.read_bytes()) == result


@pytest.mark.parametrize("value", ["MIT", "МІТ"])
def test_utf8_unqualified_expression_remains_inventory_only(fixture, tmp_path, value):
    paths = _replace_fixture_license_metadata(fixture, ("License-Expression: " + value).encode())
    result = audit.audit(*paths)
    row, = result["components"]
    assert row["license_expression"] == value
    assert row["source_sbom_licenses"] == []
    assert result["redistribution_clearance"] == "NOT_ESTABLISHED"
    output = tmp_path / "receipt.json"
    audit._publish_evidence(output, result)
    assert json.loads(output.read_bytes()) == result


@pytest.mark.parametrize("value,expected", [
    ("License :: OSI Approved :: MIT License", ["License :: OSI Approved :: MIT License"]),
    ("License :: Автор", ["License :: Автор"]),
    ("Topic :: Музика", []),
])
def test_utf8_classifiers_report_exact(fixture, tmp_path, value, expected):
    paths = _replace_fixture_license_metadata(fixture, ("Classifier: " + value).encode())
    result = audit.audit(*paths)
    assert result["components"][0]["license_classifiers"] == expected
    output = tmp_path / "receipt.json"
    audit._publish_evidence(output, result)
    assert json.loads(output.read_bytes()) == result


@pytest.mark.parametrize("field", [b"License", b"License-Expression", b"Classifier"])
def test_invalid_utf8_license_metadata_refused(fixture, field):
    paths = _replace_fixture_license_metadata(fixture, field + b": \xff")
    with pytest.raises(ValueError, match="encoding"):
        audit.audit(*paths)


def test_absent_license_metadata_report(fixture):
    paths = _replace_fixture_license_metadata(fixture, b"")
    row, = audit.audit(*paths)["components"]
    assert row["license_expression"] is None
    assert row["legacy_license"] is None
    assert row["legacy_license_sha256"] is None
    assert row["license_classifiers"] == []


@pytest.mark.parametrize("damage", ["unknown", "version", "platform", "duplicate",
                                   "extra", "missing", "malformed"])
def test_invalid_wheel_inventory_never_copies(fixture, monkeypatch, damage):
    lock, sbom, wheels, wheel = fixture
    if damage == "unknown":
        (wheels / "zzz-1.0-py3-none-any.whl").write_bytes(b"unexpected")
    elif damage == "version":
        wheel.rename(wheels / "example_fixture-2.0-py3-none-any.whl")
    elif damage == "platform":
        wheel.rename(wheels / "example_fixture-1.0-cp311-cp311-manylinux_2_17_x86_64.whl")
    elif damage == "duplicate":
        (wheels / "example_fixture-1.0-1-py3-none-any.whl").write_bytes(wheel.read_bytes())
    elif damage == "extra":
        (wheels / "zzz.txt").write_text("extra")
    elif damage == "missing":
        # Keep the original admitted wheel valid. The second declared pin
        # is deliberately absent; preflight must not copy the existing wheel.
        digest = sha256(wheel.read_bytes()).hexdigest()
        lock.write_text("example-fixture==1.0 --hash=sha256:" + digest + "\n"
                        "second==1.0 --hash=sha256:" + "0" * 64 + "\n")
        data = json.loads(sbom.read_text())
        data["components"][0]["hashes"][0]["content"] = digest
        data["components"].append(dict(name="second", version="1.0",
                                       hashes=[dict(alg="SHA-256", content="0" * 64)]))
        sbom.write_text(json.dumps(data))
    else:
        (wheels / "zzz.whl").write_bytes(b"malformed")
    calls = []
    original = audit._copy_wheel_snapshot

    def spy(*args):
        calls.append(args[0])
        return original(*args)

    monkeypatch.setattr(audit, "_copy_wheel_snapshot", spy)
    with pytest.raises(ValueError):
        audit.audit(lock, sbom, wheels)
    assert calls == []


def test_short_wheel_snapshot_write_refused(fixture, monkeypatch, tmp_path):
    _, _, _, wheel = fixture
    snapshot = tmp_path / "snapshot.whl"
    original = Path.open

    class ShortWriter:
        def __enter__(self):
            self.stream = original(snapshot, "xb")
            return self

        def __exit__(self, *args):
            self.stream.close()

        def write(self, data):
            return self.stream.write(data[:-1])

    def patched(path, *args, **kwargs):
        if path == snapshot:
            return ShortWriter()
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", patched)
    with pytest.raises(OSError, match="short wheel snapshot write"):
        audit._copy_wheel_snapshot(wheel, snapshot)


def test_complete_wheel_snapshot_identity(fixture, tmp_path):
    _, _, _, wheel = fixture
    snapshot = tmp_path / "snapshot.whl"
    digest, size = audit._copy_wheel_snapshot(wheel, snapshot)
    assert snapshot.read_bytes() == wheel.read_bytes()
    assert digest == sha256(snapshot.read_bytes()).hexdigest()
    assert size == snapshot.stat().st_size


@pytest.mark.parametrize("damage", ["short", "same-length"])
def test_lock_snapshot_write_fault_refused_before_parse(fixture, monkeypatch, damage):
    lock, sbom, wheels, _ = fixture
    original = Path.write_bytes
    original_parse = audit.bundle.read_lock
    parsed = []

    def damaged_write(path, data):
        if path.name == "runtime.lock" and path != lock:
            if damage == "short":
                return original(path, data[:-1])
            return original(path, data[:-1] + b" ")
        return original(path, data)

    def spy(path):
        parsed.append(path)
        return original_parse(path)

    monkeypatch.setattr(Path, "write_bytes", damaged_write)
    monkeypatch.setattr(audit.bundle, "read_lock", spy)
    with pytest.raises(OSError, match="lock snapshot"):
        audit.audit(lock, sbom, wheels)
    assert parsed == []


@pytest.mark.parametrize("damage", ["same-length", "extra-byte"])
def test_wheel_snapshot_full_count_write_corruption_refused(fixture, monkeypatch, tmp_path, damage):
    _, _, _, wheel = fixture
    snapshot = tmp_path / "snapshot.whl"
    original = Path.open

    class CorruptWriter:
        def __enter__(self):
            self.stream = original(snapshot, "xb")
            return self

        def __exit__(self, *args):
            self.stream.close()

        def write(self, data):
            corrupted = (bytes([data[0] ^ 1]) + data[1:]
                         if damage == "same-length" else data + b"x")
            self.stream.write(corrupted)
            return len(data)

    def patched(path, *args, **kwargs):
        if path == snapshot and args == ("xb",):
            return CorruptWriter()
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", patched)
    with pytest.raises(OSError, match="wheel snapshot differs"):
        audit._copy_wheel_snapshot(wheel, snapshot)


@pytest.mark.parametrize("damage", ["same-length", "extra-byte", "short-full-count"])
def test_report_persisted_bytes_refused_before_publication(tmp_path, monkeypatch, damage):
    output = tmp_path / "evidence.json"
    evidence = {"components": [], "text": "Ліцензія", "redistribution_clearance": "NOT_ESTABLISHED"}
    original_open = Path.open
    original_link = audit.os.link
    published = []

    class CorruptWriter:
        def __init__(self, path):
            self.stream = original_open(path, "xb")
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.stream.close()
        def write(self, data):
            changed = {"same-length": b"x" + data[1:], "extra-byte": data + b"x",
                       "short-full-count": data[:-1]}[damage]
            self.stream.write(changed)
            return len(data)
        def flush(self):
            self.stream.flush()
        def fileno(self):
            return self.stream.fileno()

    def patched(path, *args, **kwargs):
        if path.name == "report.json" and args == ("xb",):
            return CorruptWriter(path)
        return original_open(path, *args, **kwargs)

    def link(*args, **kwargs):
        published.append(args)
        return original_link(*args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(Path, "open", patched)
        m.setattr(audit.os, "link", link)
        with pytest.raises(OSError, match="evidence report differs"):
            audit._publish_evidence(output, evidence)
        assert published == []
        assert list(tmp_path.iterdir()) == []
    audit._publish_evidence(output, evidence)
    assert json.loads(output.read_bytes()) == evidence
    assert list(tmp_path.iterdir()) == [output]


@pytest.mark.parametrize("damage", ["stable", "same-size", "missing", "short", "long"])
def test_exact_final_wheel_identity(tmp_path, damage):
    wheel = tmp_path / "fixture.whl"
    data = b"wheel fixture"
    wheel.write_bytes(data)
    if damage == "missing":
        wheel.unlink()
    elif damage != "stable":
        wheel.write_bytes({"same-size": b"x" + data[1:], "short": data[:-1],
                           "long": data + b"x"}[damage])
    if damage == "stable":
        audit._verify_selected_wheel(wheel, len(data), sha256(data).hexdigest())
    else:
        with pytest.raises(ValueError, match="changed during the evidence audit"):
            audit._verify_selected_wheel(wheel, len(data), sha256(data).hexdigest())


@pytest.mark.parametrize("damage", ["short", "long"])
def test_final_size_mismatch_refused_without_reading_payload(tmp_path, monkeypatch, damage):
    wheel = tmp_path / "fixture.whl"
    data = b"wheel fixture"
    wheel.write_bytes(data[:-1] if damage == "short" else data + b"x")
    original_open = Path.open

    class NoRead:
        def __enter__(self):
            self.stream = original_open(wheel, "rb")
            return self

        def __exit__(self, *args):
            self.stream.close()

        def fileno(self):
            return self.stream.fileno()

        def read(self, *args):
            raise AssertionError("size mismatch must fail before reading payload")

        def readable(self):
            return True

        def readinto(self, *args):
            raise AssertionError("size mismatch must fail before reading payload")

    def patched(path, *args, **kwargs):
        if path == wheel and args == ("rb",):
            return NoRead()
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", patched)
    with pytest.raises(ValueError, match="wheel bytes changed"):
        audit._verify_selected_wheel(wheel, len(data), sha256(data).hexdigest())


@pytest.mark.parametrize("damage", ["append", "truncate"])
def test_final_growth_or_truncation_after_fstat(tmp_path, monkeypatch, damage):
    wheel = tmp_path / "fixture.whl"
    data = b"a" * (1024 * 1024 + 19)
    wheel.write_bytes(data)
    original_open = Path.open
    requests = []

    class MutatingReader:
        def __enter__(self):
            self.stream = original_open(wheel, "rb")
            return self

        def __exit__(self, *args):
            self.stream.close()

        def fileno(self):
            return self.stream.fileno()

        def read(self, n=-1):
            requests.append(n)
            if len(requests) == 1:
                with original_open(wheel, "r+b") as out:
                    if damage == "append":
                        out.seek(0, 2)
                        out.write(b"extra")
                    else:
                        out.truncate(1)
            return self.stream.read(n)

        def readable(self):
            return True

        def readinto(self, buffer):
            block = self.read(len(buffer))
            buffer[:len(block)] = block
            return len(block)

    def patched(path, *args, **kwargs):
        if path == wheel and args == ("rb",):
            return MutatingReader()
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", patched)
    with pytest.raises(ValueError, match="wheel bytes changed"):
        audit._verify_selected_wheel(wheel, len(data), sha256(data).hexdigest())
    assert all(0 < n <= 1024 * 1024 for n in requests)
    if damage == "append":
        assert sum(requests) <= len(data) + 1
    else:
        assert len(requests) <= 3


def test_audit_binds_final_check_to_original_wheel_size_and_digest(fixture, monkeypatch):
    lock, sbom, wheels, wheel = fixture
    data = wheel.read_bytes()
    original = audit._verify_selected_wheel
    checks = []

    def spy(path, expected_size, expected_digest):
        checks.append((path, expected_size, expected_digest))
        return original(path, expected_size, expected_digest)

    monkeypatch.setattr(audit, "_verify_selected_wheel", spy)
    audit.audit(lock, sbom, wheels)
    assert checks == [(wheel, len(data), sha256(data).hexdigest())]


@pytest.mark.parametrize("length", [0, 1, 7, 8])
def test_res14_wheel_snapshot_byte_budget(tmp_path, monkeypatch, length):
    monkeypatch.setattr(audit, "MAX_AUDIT_WHEEL_BYTES", 7)
    wheel = tmp_path / "input.whl"
    snapshot = tmp_path / "snapshot.whl"
    raw = b"x" * length
    wheel.write_bytes(raw)
    if 0 < length <= 7:
        assert audit._copy_wheel_snapshot(wheel, snapshot) == (sha256(raw).hexdigest(), length)
        assert snapshot.read_bytes() == raw
    else:
        with pytest.raises(ValueError, match="audit byte budget"):
            audit._copy_wheel_snapshot(wheel, snapshot)
        assert not snapshot.exists()
    assert wheel.read_bytes() == raw


@pytest.mark.parametrize("final", [False, True])
@pytest.mark.parametrize("count", [1, 2, 3])
def test_res14_wheelhouse_enumeration_is_bounded(tmp_path, monkeypatch, final, count):
    from contextlib import contextmanager
    from types import SimpleNamespace
    calls = []

    @contextmanager
    def scandir(path):
        assert path == tmp_path
        def entries():
            for n in range(count):
                calls.append(n)
                yield SimpleNamespace(path=str(tmp_path / str(n)))
            if count > 2:
                pytest.fail("unbounded directory enumeration")
        yield entries()

    monkeypatch.setattr(audit.os, "scandir", scandir)
    if count == 2:
        assert audit._wheelhouse_entries(tmp_path, 2, final=final) == [
            tmp_path / "0", tmp_path / "1"]
    else:
        message = "changed during the evidence audit" if final else "inventory is incomplete or excessive"
        with pytest.raises(ValueError, match=message):
            audit._wheelhouse_entries(tmp_path, 2, final=final)
    assert len(calls) == count


@pytest.mark.parametrize("maximum", [1, 2, 3])
def test_res14_notice_scan_bounds_all_archive_members(fixture, monkeypatch, maximum):
    from email.parser import BytesParser
    _, _, _, wheel = fixture
    monkeypatch.setattr(audit, "MAX_AUDIT_WHEEL_MEMBERS", maximum)
    if maximum == 1:
        with pytest.raises(ValueError, match="archive-member budget"):
            audit._license_members(wheel, BytesParser().parsebytes(b"\n"))
    else:
        _, _, rows = audit._license_members(wheel, BytesParser().parsebytes(b"\n"))
        assert len(rows) == 1


@pytest.mark.parametrize("length", [0, 7, 8])
def test_res14_final_wheel_check_byte_budget(tmp_path, monkeypatch, length):
    monkeypatch.setattr(audit, "MAX_AUDIT_WHEEL_BYTES", 7)
    wheel = tmp_path / "input.whl"
    raw = b"x" * length
    wheel.write_bytes(raw)
    if length == 7:
        audit._verify_selected_wheel(wheel, length, sha256(raw).hexdigest())
    else:
        with pytest.raises(ValueError, match="audit byte budget"):
            audit._verify_selected_wheel(wheel, length, sha256(raw).hexdigest())


@pytest.mark.parametrize("mutation", ["extra", "rename"])
def test_res14_final_wheelhouse_inventory_mutation(fixture, monkeypatch, mutation):
    lock, sbom, wheels, wheel = fixture
    original = audit._verify_selected_wheel

    def mutate(*args):
        original(*args)
        if mutation == "extra":
            (wheels / "extra.txt").write_bytes(b"synthetic")
        else:
            wheel.rename(wheels / "other-1.0-py3-none-any.whl")

    monkeypatch.setattr(audit, "_verify_selected_wheel", mutate)
    with pytest.raises(ValueError, match="changed during the evidence audit"):
        audit.audit(lock, sbom, wheels)


@pytest.mark.parametrize("kind", ["plain", "comment", "zip64", "invalid", "size",
                                  "count", "size-bound", "count-bound"])
def test_res14_wheel_directory_preflight(tmp_path, monkeypatch, kind):
    import struct
    import zipfile
    path = tmp_path / "wheel.whl"
    if kind == "zip64":
        monkeypatch.setattr(zipfile, "ZIP_FILECOUNT_LIMIT", 1)
    with ZipFile(path, "w") as archive:
        archive.writestr("metadata", "hello")
        archive.writestr("license", "world")
        if kind == "comment":
            archive.comment = b"comment"
    raw = bytearray(path.read_bytes())
    end = raw.rfind(b"PK\x05\x06")
    if kind == "invalid":
        path.write_bytes(b"not a zip")
    if kind == "size":
        struct.pack_into("<I", raw, end + 12, 32 * 1024 * 1024 + 1)
        path.write_bytes(raw)
    if kind == "count":
        monkeypatch.setattr(audit, "MAX_AUDIT_WHEEL_MEMBERS", 1)
    if kind == "size-bound":
        monkeypatch.setattr(audit, "MAX_AUDIT_WHEEL_DIRECTORY_BYTES",
                            struct.unpack_from("<I", raw, end + 12)[0])
    if kind == "count-bound":
        monkeypatch.setattr(audit, "MAX_AUDIT_WHEEL_MEMBERS", 2)
    before = path.read_bytes()
    if kind in ("invalid", "size", "count"):
        messages = {"invalid": "invalid wheel central directory",
                    "size": "central-directory byte budget",
                    "count": "archive-member budget"}
        with pytest.raises(ValueError, match=messages[kind]):
            audit._bound_wheel_directory(path)
    else:
        audit._bound_wheel_directory(path)
    assert path.read_bytes() == before


@pytest.mark.parametrize("limit,match", [
    ("MAX_AUDIT_WHEEL_DIRECTORY_BYTES", "central-directory byte budget"),
    ("MAX_AUDIT_WHEEL_MEMBERS", "archive-member budget"),
])
def test_res14_directory_budget_precedes_metadata_parser(fixture, monkeypatch, limit, match):
    lock, sbom, wheels, wheel = fixture
    before = wheel.read_bytes()
    monkeypatch.setattr(audit, limit, 1)
    def unexpected(*args, **kwargs):
        pytest.fail("metadata parser ran before directory admission")
    monkeypatch.setattr(audit.bundle, "wheel_metadata", unexpected)
    with pytest.raises(ValueError, match=match):
        audit.audit(lock, sbom, wheels)
    assert wheel.read_bytes() == before


def test_res14_forged_low_count_does_not_replace_actual_count(fixture, monkeypatch):
    import struct
    lock, sbom, wheels, wheel = fixture
    raw = bytearray(wheel.read_bytes())
    end = raw.rfind(b"PK\x05\x06")
    struct.pack_into("<HH", raw, end + 8, 1, 1)
    wheel.write_bytes(raw)
    digest = sha256(raw).hexdigest()
    lock.write_text("example-fixture==1.0 --hash=sha256:" + digest + "\n")
    data = json.loads(sbom.read_text())
    data["components"][0]["hashes"][0]["content"] = digest
    sbom.write_text(json.dumps(data))
    monkeypatch.setattr(audit, "MAX_AUDIT_WHEEL_MEMBERS", 1)
    audit._bound_wheel_directory(wheel)

    def unexpected(*args, **kwargs):
        pytest.fail("over-budget archive reached alias or license scanning")

    monkeypatch.setattr(audit.bundle, "reject_archive_aliases", unexpected)
    monkeypatch.setattr(audit, "_license_members", unexpected)
    with pytest.raises(ValueError, match="archive-member budget"):
        audit.audit(lock, sbom, wheels)
    assert wheel.read_bytes() == raw



@pytest.mark.parametrize("method", [0, 8, 12, 14])
@pytest.mark.parametrize("selected", ["metadata", "license"])
def test_audit_codec_policy_on_exact_locked_wheel(fixture, monkeypatch, method, selected):
    from zipfile import ZipExtFile, ZIP_STORED, ZIP_DEFLATED
    lock, sbom, wheels, wheel = fixture
    with ZipFile(wheel) as archive:
        entries = [(info.filename, archive.read(info)) for info in archive.infolist()]
    with ZipFile(wheel, "w") as archive:
        for name, body in entries:
            is_selected = name.endswith("/METADATA") if selected == "metadata" else name.endswith("/LICENSE")
            archive.writestr(name, body, compress_type=method if is_selected else ZIP_STORED)
    raw = wheel.read_bytes()
    digest = sha256(raw).hexdigest()
    lock.write_text("example-fixture==1.0 --hash=sha256:" + digest + "\n")
    data = json.loads(sbom.read_text())
    data["components"][0]["hashes"][0]["content"] = digest
    sbom.write_text(json.dumps(data))
    original = ZipExtFile.read
    calls = []

    def tracked(stream, n=-1):
        calls.append((stream.name, n))
        return original(stream, n)

    monkeypatch.setattr(ZipExtFile, "read", tracked)
    if method in (ZIP_STORED, ZIP_DEFLATED):
        result = audit.audit(lock, sbom, wheels)
        row, = result["components"]
        assert row["sha256"] == digest
        assert row["license_members"][0]["sha256"] == sha256(entries[1][1]).hexdigest()
        assert result["redistribution_clearance"] == "NOT_ESTABLISHED"
        assert calls == [(name, len(body) + 1) for name, body in entries]
    else:
        with pytest.raises(ValueError, match=selected + ".*compression"):
            audit.audit(lock, sbom, wheels)
        assert calls == ([] if selected == "metadata" else [(entries[0][0], len(entries[0][1]) + 1)])
    assert wheel.read_bytes() == raw
