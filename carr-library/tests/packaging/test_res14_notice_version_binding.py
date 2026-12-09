"""Supplemental notice authority is bound to the exact selected wheel version."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packaging"))
try:
    import build_windows_bundle as bundle
    import audit_wheel_license_evidence as audit
finally:
    sys.path.pop(0)


def record(source, component="fixture", version="1.0", suffix=""):
    name = component + suffix + "-LICENSE.txt"
    body = ("Synthetic license " + component + suffix).encode()
    (source / name).write_bytes(body)
    return {"component": component, "version": version, "file": name,
            "sha256": sha256(body).hexdigest(), "commit": "a" * 40,
            "source": "https://example.invalid/repo/blob/" + "a" * 40 + "/LICENSE"}


def setup(tmp_path):
    source = tmp_path / "notices"
    stage = tmp_path / "stage"
    source.mkdir()
    stage.mkdir()
    return source, stage


def run(source, stage, records, selected):
    (source / "SOURCES.json").write_text(json.dumps(records), encoding="utf-8")
    bundle.copy_wheel_notices(source, selected, stage)


def copied(stage):
    return json.loads((stage / "notices/wheels/SOURCES.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("selected_version", ["1.0", "1.1", "2.0", "1.0rc1", "1.0+local", "0!1.0"])
def test_unversioned_notice_cannot_authorize_any_selected_version(tmp_path, selected_version):
    source, stage = setup(tmp_path)
    item = record(source)
    del item["version"]
    with pytest.raises(ValueError):
        run(source, stage, [item], {"fixture": selected_version})
    assert list(stage.iterdir()) == []


@pytest.mark.parametrize("version", ["0", "1.0", "1.0.0", "1.0rc1", "1.0.post1", "1.0.dev1", "1!2.0", "1.0+local.1"])
def test_exact_version_record_is_published(tmp_path, version):
    source, stage = setup(tmp_path)
    item = record(source, version=version)
    run(source, stage, [item], {"fixture": version})
    assert copied(stage) == [item]
    assert (stage / "notices/wheels" / item["file"]).read_bytes() == (source / item["file"]).read_bytes()


@pytest.mark.parametrize("notice_version,selected_version", [
    ("1.0", "1.1"), ("1.0", "1.0.0"), ("1.0rc1", "1.0"), ("1.0", "1.0.post1"),
    ("1.0+one", "1.0+two"), ("1.0", "1!1.0"), ("2.0", "1.0"), ("1.0.dev1", "1.0rc1"),
])
@pytest.mark.parametrize("order", ["before", "after"])
def test_stale_selected_version_prevents_any_notice_publication(tmp_path, notice_version, selected_version, order):
    source, stage = setup(tmp_path)
    stale = record(source, version=notice_version)
    valid = record(source, component="other", version="3.0")
    records = [stale, valid] if order == "before" else [valid, stale]
    with pytest.raises(ValueError, match="version"):
        run(source, stage, records, {"fixture": selected_version, "other": "3.0"})
    assert list(stage.iterdir()) == []


@pytest.mark.parametrize("bad", [None, 1, True, [], {}, "", "latest", "1.*", "v1.0", " 1.0", "1.0 ",
                                 "01.0", "1.0-RC1", "1.0+LOCAL", "1.0-1", "0!1.0", "1.0\n"])
@pytest.mark.parametrize("selected", [True, False])
def test_invalid_or_noncanonical_notice_version_rejected(tmp_path, bad, selected):
    source, stage = setup(tmp_path)
    item = record(source, version=bad)
    with pytest.raises(ValueError, match="identity|version"):
        run(source, stage, [item], {"fixture": "1.0"} if selected else {})
    assert list(stage.iterdir()) == []


@pytest.mark.parametrize("reverse", [False, True])
def test_only_matching_version_records_are_published(tmp_path, reverse):
    source, stage = setup(tmp_path)
    old = record(source, version="1.0", suffix="-old")
    current = record(source, version="2.0", suffix="-current")
    extra = record(source, version="2.0", suffix="-extra")
    records = [old, current, extra]
    if reverse:
        records.reverse()
    run(source, stage, records, {"fixture": "2.0"})
    expected = [entry for entry in records if entry["version"] == "2.0"]
    assert copied(stage) == expected
    assert not (stage / "notices/wheels" / old["file"]).exists()


def test_unselected_version_record_does_not_require_its_file(tmp_path):
    source, stage = setup(tmp_path)
    unused = record(source, component="unselected", version="8.0")
    (source / unused["file"]).unlink()
    chosen = record(source)
    run(source, stage, [unused, chosen], {"fixture": "1.0"})
    assert copied(stage) == [chosen]


def audit_fixture(tmp_path, version):
    wheelhouse = tmp_path / "wheels"
    wheelhouse.mkdir()
    wheel = wheelhouse / ("fixture-" + version + "-py3-none-any.whl")
    with ZipFile(wheel, "w") as archive:
        archive.writestr("fixture-" + version + ".dist-info/METADATA",
                         "Metadata-Version: 2.4\nName: fixture\nVersion: " + version + "\n\n")
    digest = sha256(wheel.read_bytes()).hexdigest()
    lock = tmp_path / "runtime.lock"
    lock.write_text("fixture==" + version + " --hash=sha256:" + digest + "\n")
    sbom = tmp_path / "runtime.json"
    sbom.write_text(json.dumps({"bomFormat": "CycloneDX", "specVersion": "1.5", "components": [
        {"name": "fixture", "version": version, "hashes": [{"alg": "SHA-256", "content": digest}]}]}))
    return lock, sbom, wheelhouse


@pytest.mark.parametrize("version", ["1.0", "1.1", "1.0rc1", "1.0+local"])
def test_full_audit_binds_supplemental_notice_to_admitted_wheel(tmp_path, version):
    source, _ = setup(tmp_path)
    item = record(source, version=version)
    (source / "SOURCES.json").write_text(json.dumps([item]), encoding="utf-8")
    report = audit.audit(*audit_fixture(tmp_path, version), notices=source)
    assert report["redistribution_clearance"] == "NOT_ESTABLISHED"
    row = report["components"][0]
    assert row["version"] == version
    assert row["reviewed_supplemental_notices"] == [item]
    assert row["notice_review_required"] is False


@pytest.mark.parametrize("version", ["1.1", "1.0rc1", "1.0+local"])
def test_full_audit_rejects_stale_supplemental_notice(tmp_path, version):
    source, _ = setup(tmp_path)
    item = record(source, version="1.0")
    (source / "SOURCES.json").write_text(json.dumps([item]), encoding="utf-8")
    with pytest.raises(ValueError, match="version"):
        audit.audit(*audit_fixture(tmp_path, version), notices=source)


@pytest.mark.parametrize("damage", ["empty", "wrong-record", "malformed"])
def test_audit_uses_admitted_supplemental_records(tmp_path, monkeypatch, damage):
    source, _ = setup(tmp_path)
    item = record(source)
    (source / "SOURCES.json").write_text(json.dumps([item]), encoding="utf-8")
    original = bundle.copy_wheel_notices

    def change_temporary_manifest(*args):
        approved = original(*args)
        temporary = args[2] / "notices/wheels/SOURCES.json"
        if damage == "empty":
            temporary.write_text("[]", encoding="utf-8")
        elif damage == "wrong-record":
            temporary.write_text(json.dumps([dict(item, sha256="0" * 64)]), encoding="utf-8")
        else:
            temporary.write_text("{", encoding="utf-8")
        return approved

    monkeypatch.setattr(bundle, "copy_wheel_notices", change_temporary_manifest)
    report = audit.audit(*audit_fixture(tmp_path, "1.0"), notices=source)
    row = report["components"][0]
    assert row["reviewed_supplemental_notices"] == [item]
    assert row["notice_review_required"] is False
    assert report["redistribution_clearance"] == "NOT_ESTABLISHED"
