"""The FULL offline profile carries the reviewed optional OCR detector closure."""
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


def inventory(build, prefix):
    pins = build.read_lock(ROOT / "packaging" / f"{prefix}-cp311.lock")
    # The cloud-handoff builder performs its SBOM admission inside build_bundle;
    # it has no standalone loader from the independently evolved donor branch.
    # Inspect the committed inventory through the same JSON wire format while
    # retaining the exact format, uniqueness, lock and graph assertions below.
    bom = json.loads((ROOT / "packaging" / f"{prefix}-sbom.cdx.json").read_bytes())
    assert bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.5"
    references = [row["bom-ref"] for row in bom["components"]]
    assert len(references) == len(set(references)) == len(pins)
    components = {build.canonicalize_name(row["name"]): row for row in bom["components"]}
    # Counts come from the selected lock and independently sealed inventory,
    # rather than stale dependency counts from a different integration branch.
    assert len(pins) == len(components) == len(bom["components"])
    assert {name: row["version"] for name, row in components.items()} == {
        name: pin[0] for name, pin in pins.items()}
    return pins, bom, components


def test_full_detector_inventory_uses_reviewed_numpy_and_exact_model():
    build = builder()
    manifest = declaration()
    pins, bom, components = inventory(build, "windows-semantic")
    assert pins["numpy"][0] == "2.3.5"
    assert pins["py3langid"] == ("0.4.0", {manifest["wheel"]["sha256"]})
    assert manifest["wheel"]["sha256"] == (
        "c25bd038147951ba3a89efe9ec12cc7d2116cb6f311ff8af84ade398a8bc0616")
    assert manifest["wheel"]["size"] == 4600605
    model = manifest["files"]["py3langid/data/model.npz.xz"]
    assert model == {
        "git_blob": "2221d7ba925849f78981d97d610fec208a89ed97",
        "size": 4586720,
        "sha256": "f4f4a2c3465ca1f081541037f9cac23021d68151c2f709c55ae5eedfca522963"}
    assert manifest["upstream_commit"] == "3b99caf00d0dcbc9416a9d06f8e5b690e919a74e"
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["optional-dependencies"]["ocr-language-detection"] == [
        "py3langid==0.4.0", "numpy==2.3.5"]
    detector = components["py3langid"]
    assert detector["hashes"] == [{"alg": "SHA-256", "content": manifest["wheel"]["sha256"]}]
    assert detector["licenses"] == [{"license": {"id": "BSD-3-Clause"}}]
    assert detector["purl"] == "pkg:pypi/py3langid@0.4.0"
    graph = {row["ref"]: set(row.get("dependsOn", ())) for row in bom["dependencies"]}
    assert detector["bom-ref"] in graph[bom["metadata"]["component"]["bom-ref"]]
    assert graph[detector["bom-ref"]] == {components["numpy"]["bom-ref"]}
    assert {row["name"]: row["value"] for row in detector["properties"]}[
        "carr:model:sha256"] == model["sha256"]


@pytest.mark.parametrize("trusted", [False, True])
def test_manual_core_and_trusted_profiles_retain_their_existing_numpy(trusted):
    build = builder()
    pins, _bom, components = inventory(build, "windows")
    expected_names = set(components)
    if trusted:
        additions = build.read_lock(ROOT / "packaging/trusted-client.lock")
        assert all(pins[name][0] == value[0] for name, value in additions.items() if name in pins)
        expected_names.update(additions)
        pins.update(additions)
    assert set(pins) == expected_names
    assert len(pins) == len(expected_names)
    assert "py3langid" not in pins
    assert pins["numpy"][0] == "2.4.6"
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert not any(build.canonicalize_name(build.Requirement(row).name) == "py3langid"
                   for row in project["project"]["dependencies"])


def test_actual_detector_requirements_are_satisfied_by_full_offline_lock():
    build = builder()
    pins = build.read_lock(ROOT / "packaging/windows-semantic-cp311.lock")
    distribution = importlib.metadata.distribution("py3langid")
    assert distribution.version == pins["py3langid"][0]
    environment = build.default_environment()
    environment.update(os_name="nt", sys_platform="win32", platform_system="Windows",
                       platform_machine="AMD64", python_version="3.11",
                       python_full_version="3.11.0", implementation_name="cpython",
                       platform_python_implementation="CPython", extra="")
    requirements = [build.Requirement(raw) for raw in distribution.requires or ()]
    active = [row for row in requirements if not row.marker or row.marker.evaluate(environment)]
    assert {build.canonicalize_name(row.name) for row in active} == {"numpy"}
    for requirement in active:
        assert requirement.url is None and not requirement.extras
        version = pins[build.canonicalize_name(requirement.name)][0]
        assert version in requirement.specifier
        assert importlib.metadata.version(requirement.name) == version


def test_actual_installed_detector_model_code_and_notice_match_reviewed_admission():
    manifest = declaration()
    distribution = importlib.metadata.distribution(manifest["package"])
    assert distribution.version == manifest["version"]
    assert distribution.metadata["License-Expression"] == "BSD-3-Clause"
    assert distribution.metadata.get_all("License-File") == ["LICENSE"]
    for relative, identity in manifest["files"].items():
        path = Path(distribution.locate_file(relative))
        assert path.is_file(), relative
        assert path.stat().st_size == identity["size"], relative
        with path.open("rb") as stream:
            digest = sha256()
            while chunk := stream.read(64 * 1024):
                digest.update(chunk)
        assert digest.hexdigest() == identity["sha256"], relative
    notice = Path(page_ocr.__file__).with_name("PY3LANGID_LICENSE")
    identity = manifest["files"]["py3langid-0.4.0.dist-info/licenses/LICENSE"]
    assert identity["size"] == 1676
    assert identity["sha256"] == (
        "1694ffed7731df5c6e3d95ad5aa2398bf64f9377636ead34a23f385dd3598a0c")
    assert identity["git_blob"] == "0fe5497e6ec0c31a974783851d8b9d0a97cafd12"
    assert notice.stat().st_size == identity["size"]
    assert sha256(notice.read_bytes()).hexdigest() == identity["sha256"]
