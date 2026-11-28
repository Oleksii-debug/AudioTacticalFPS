"""Exact optional active-Word binding inventory; never starts or attaches to Office."""
from hashlib import sha256
import importlib.metadata
import importlib.util
import inspect
import json
from pathlib import Path
import sys
import tomllib

from packaging.requirements import Requirement
import pytest

ROOT = Path(__file__).resolve().parents[2]


def declaration():
    return json.loads((ROOT / "packaging/word-com-binding.json").read_text(encoding="utf-8"))


def bundle_builder():
    spec = importlib.util.spec_from_file_location(
        "_word_binding_bundle_inventory", ROOT / "packaging/build_windows_bundle.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("prefix,count", [("windows", 19), ("windows-semantic", 55)])
def test_exact_optional_binding_lock_graph_and_profiles(prefix, count):
    manifest = declaration()
    pins = bundle_builder().read_lock(ROOT / "packaging" / (prefix + "-cp311.lock"))
    assert len(pins) == count
    assert pins["comtypes"] == (manifest["version"], {manifest["wheel"]["sha256"]})
    roots = (ROOT / "packaging" / (prefix + "-roots.in")).read_text(encoding="utf-8").splitlines()
    assert roots.count("comtypes==1.5.0") == 1
    bom = json.loads((ROOT / "packaging" / (prefix + "-sbom.cdx.json")).read_text(encoding="utf-8"))
    matches = [row for row in bom["components"] if row["name"] == "comtypes"]
    assert len(matches) == 1
    component = matches[0]
    assert component["version"] == manifest["version"]
    assert component["licenses"] == [{"license": {"id": "MIT"}}]
    assert component["hashes"] == [{"alg": "SHA-256", "content": manifest["wheel"]["sha256"]}]
    graph = {row["ref"]: set(row.get("dependsOn", ())) for row in bom["dependencies"]}
    assert graph[component["bom-ref"]] == set()
    assert component["bom-ref"] in graph[bom["metadata"]["component"]["bom-ref"]]
    assert {row["name"]: row["version"] for row in bom["components"]} == {
        name: pin[0] for name, pin in pins.items()}


def test_optional_extra_excludes_other_platforms_and_keeps_base_dependencies_passive():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["optional-dependencies"]["word"] == ["comtypes==1.5.0; sys_platform == 'win32'"]
    requirement = Requirement(project["optional-dependencies"]["word"][0])
    assert requirement.marker.evaluate({"sys_platform": "win32"})
    assert not requirement.marker.evaluate({"sys_platform": "linux"})
    assert not requirement.marker.evaluate({"sys_platform": "darwin"})
    assert all(Requirement(item).name != "comtypes" for item in project["dependencies"])


def test_reviewed_notice_is_copied_by_existing_bundle_notice_inventory():
    manifest = declaration()
    notice = ROOT / "packaging" / manifest["notice"]["path"]
    raw = notice.read_bytes()
    assert len(raw) == manifest["notice"]["size"]
    assert sha256(raw).hexdigest() == manifest["notice"]["sha256"]
    rows = json.loads((ROOT / "packaging/wheel-notices/SOURCES.json").read_text(encoding="utf-8"))
    matches = [row for row in rows if row["component"] == "comtypes"]
    assert len(matches) == 1
    assert matches[0]["file"] == notice.name
    assert matches[0]["sha256"] == manifest["notice"]["sha256"]
    assert matches[0]["commit"] == manifest["upstream_commit"]
    assert "Permission is hereby granted" in raw.decode("utf-8")


def test_admission_records_the_published_wheel_and_exact_upstream_source():
    manifest = declaration()
    assert manifest["schema_version"] == 1
    assert manifest["package"] == "comtypes"
    assert manifest["version"] == "1.5.0"
    assert manifest["wheel"]["filename"] == "comtypes-1.5.0-py3-none-any.whl"
    assert manifest["wheel"]["sha256"] == "c648ed3b243b1eb3b7cb893a873d1b35104ca1c8922061f4b1efafeb255bacb5"
    assert manifest["upstream_commit"] == "7732dc3de25797e658d26f375e78310bd7febbda"
    assert manifest["required_dependencies"] == []
    assert manifest["license"] == "MIT"


def test_windows_installed_binding_has_exact_version_license_and_dynamic_active_object_api():
    manifest = declaration()
    if sys.platform != "win32":
        # The optional Windows binding is deliberately not imported on other OSes.
        assert manifest["platform"] == "win32"
        return
    distribution = importlib.metadata.distribution(manifest["package"])
    assert distribution.version == manifest["version"]
    assert distribution.requires in (None, [])
    notices = [path for path in distribution.files
               if path.name == "LICENSE.txt" and any(
                   part.endswith(".dist-info") for part in path.parts)]
    assert len(notices) == 1
    raw = Path(distribution.locate_file(notices[0])).read_bytes()
    assert sha256(raw).hexdigest() == manifest["notice"]["sha256"]
    from comtypes.client import GetActiveObject
    parameter = inspect.signature(GetActiveObject).parameters["dynamic"]
    assert parameter.default is False
