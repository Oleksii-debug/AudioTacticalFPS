"""Automatic detection has an exact FULL closure; manual base profiles stay unchanged."""
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import tomllib

import pytest

import carr_library.extract.page_ocr as page_ocr


ROOT = Path(__file__).resolve().parents[2]


def builder():
    spec = importlib.util.spec_from_file_location(
        "_automatic_ocr_bundle_inventory", ROOT / "packaging/build_windows_bundle.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def declaration():
    return json.loads(Path(page_ocr.__file__).with_name(
        "ocr-language-detector.json").read_text(encoding="utf-8"))


def test_full_detector_inventory_uses_existing_reviewed_numpy_and_exact_model():
    build = builder()
    manifest = declaration()
    pins = build.read_lock(ROOT / "packaging/windows-semantic-cp311.lock")
    assert len(pins) == 57
    assert pins["numpy"][0] == "2.3.5"
    assert pins["py3langid"] == ("0.4.0", {manifest["wheel"]["sha256"]})
    assert manifest["wheel"]["size"] == 4600605
    assert manifest["files"]["py3langid/data/model.npz.xz"]["size"] == 4586720
    assert manifest["upstream_commit"] == "3b99caf00d0dcbc9416a9d06f8e5b690e919a74e"
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["optional-dependencies"]["ocr-language-detection"] == [
        "py3langid==0.4.0", "numpy==2.3.5"]
    bom = json.loads((ROOT / "packaging/windows-semantic-sbom.cdx.json").read_bytes())
    components = {row["name"]: row for row in bom["components"]}
    detector = components["py3langid"]
    assert detector["version"] == pins["py3langid"][0]
    assert detector["hashes"] == [{"alg": "SHA-256", "content": manifest["wheel"]["sha256"]}]
    assert detector["licenses"] == [{"license": {"id": "BSD-3-Clause"}}]
    graph = {row["ref"]: set(row.get("dependsOn", ())) for row in bom["dependencies"]}
    assert detector["bom-ref"] in graph[bom["metadata"]["component"]["bom-ref"]]
    assert graph[detector["bom-ref"]] == {components["numpy"]["bom-ref"]}
    assert {row["name"]: row["value"] for row in detector["properties"]}[
        "carr:model:sha256"] == manifest["files"]["py3langid/data/model.npz.xz"]["sha256"]


@pytest.mark.parametrize("trusted,count", [(False, 17), (True, 20)])
def test_manual_core_and_trusted_profiles_do_not_gain_detector_or_numpy(trusted, count):
    build = builder()
    pins = build.read_lock(ROOT / "packaging/windows-cp311.lock")
    if trusted:
        pins.update(build.read_lock(ROOT / "packaging/trusted-client.lock"))
    assert len(pins) == count
    assert "py3langid" not in pins and "numpy" not in pins
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert not any(item.lower().startswith(("py3langid", "numpy"))
                   for item in project["project"]["dependencies"])


def test_actual_installed_detector_model_code_and_notice_match_reviewed_admission():
    manifest = declaration()
    distribution = importlib.metadata.distribution(manifest["package"])
    assert distribution.version == manifest["version"]
    for relative, identity in manifest["files"].items():
        path = Path(distribution.locate_file(relative))
        assert path.is_file()
        assert path.stat().st_size == identity["size"]
        digest = sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(64 * 1024):
                digest.update(chunk)
        assert digest.hexdigest() == identity["sha256"], relative
    notice = Path(page_ocr.__file__).with_name("PY3LANGID_LICENSE")
    identity = manifest["files"]["py3langid-0.4.0.dist-info/licenses/LICENSE"]
    assert notice.stat().st_size == identity["size"]
    assert sha256(notice.read_bytes()).hexdigest() == identity["sha256"]
