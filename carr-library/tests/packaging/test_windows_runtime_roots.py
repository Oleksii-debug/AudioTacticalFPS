"""Keep selected Windows features connected to their reviewed runtime inventory."""
import json
from pathlib import Path
import tomllib

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("profile,extras", [
    ("windows", ("desktop", "sync")),
    ("windows-semantic", ("desktop", "sync", "semantic")),
])
def test_selected_windows_features_are_direct_sbom_dependencies(profile, extras):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    environment = default_environment()
    environment.update(os_name="nt", sys_platform="win32", platform_system="Windows",
                       platform_machine="AMD64", python_version="3.11",
                       python_full_version="3.11.0", extra="")
    selected = list(project["dependencies"])
    for extra in extras:
        selected.extend(project["optional-dependencies"][extra])
    requirements = [Requirement(row) for row in selected]
    requirements = [row for row in requirements
                    if row.marker is None or row.marker.evaluate(environment)]

    bom = json.loads((ROOT / "packaging" / (profile + "-sbom.cdx.json")).read_text(encoding="utf-8"))
    components = {canonicalize_name(row["name"]): row for row in bom["components"]}
    root = bom["metadata"]["component"]["bom-ref"]
    roots = [row for row in bom["dependencies"] if row["ref"] == root]
    assert len(roots) == 1
    direct = roots[0]["dependsOn"]
    assert len(direct) == len(set(direct))
    for requirement in requirements:
        component = components[canonicalize_name(requirement.name)]
        assert component["version"] in requirement.specifier
        assert component["bom-ref"] in direct, requirement.name


@pytest.mark.parametrize("profile", ["windows", "windows-semantic"])
def test_com_component_retains_the_reviewed_upstream_identity(profile):
    provenance = json.loads((ROOT / "docs/third_party/canonical-speech/UPSTREAM.json")
                            .read_text(encoding="utf-8"))["native_com_client"]
    bom = json.loads((ROOT / "packaging" / (profile + "-sbom.cdx.json")).read_text(encoding="utf-8"))
    components = [row for row in bom["components"] if row["name"] == provenance["name"]]
    assert len(components) == 1
    component = components[0]
    assert component["version"] == provenance["version"]
    assert component["licenses"] == [{"license": {"id": provenance["license"]}}]
    assert component["hashes"] == [{"alg": "SHA-256", "content": provenance["wheel_sha256"]}]
