"""The focused voice workflows must trigger when their tested code changes."""
from pathlib import Path
import re
import shlex

import pytest

ROOT = Path(__file__).resolve().parents[3]
PRODUCT = "carr-library/"
SHARED = {
    PRODUCT + "pyproject.toml",
    PRODUCT + "src/carr_library/runtime_settings.py",
    *(PRODUCT + "src/carr_library/audio/" + name + ".py" for name in (
        "engines", "jobs", "models", "model_manifest", "voice_profiles",
        "kx47_voice_profile", "kx47_named_voice", "kx47_omnivoice", "openvoice_npz",
    )),
}
EXTRA = {
    "omnivoice-receiver": {
        PRODUCT + "scripts/res01_omnivoice_acceptance.py",
        PRODUCT + "docs/reference/kx47/unified_model.py",
        PRODUCT + "src/carr_library/audio/production.py",
        PRODUCT + "src/carr_library/ui/audio_studio.py",
    },
    "openvoice-pcm": {PRODUCT + "src/carr_library/ui/kx47_named_voice_dialog.py"},
}


def workflow_paths(name):
    path = f".github/workflows/res01-{name}-source.yml"
    source = (ROOT / path).read_text(encoding="utf-8")
    # These workflows deliberately use literal, not glob/negative, path filters.
    # Restrict extraction to pull_request.paths and the actual pytest invocation.
    match = re.search(r"(?m)^    paths:\s*\n((?:      - '[^'\n]+'\n)+)", source)
    assert match, "Expected explicit pull_request.paths"
    paths = set(re.findall(r"(?m)^      - '([^']+)'$", match.group(1)))
    command = next(line.strip() for line in source.splitlines()
                   if line.strip().startswith("python -m pytest "))
    tests = {PRODUCT + item for item in shlex.split(command)
             if item.startswith("tests/") and item.endswith(".py")}
    assert tests
    return path, paths, tests


@pytest.mark.parametrize("name", tuple(EXTRA))
def test_every_selected_test_triggers_its_workflow(name):
    path, paths, tests = workflow_paths(name)
    assert {path, *tests} <= paths


@pytest.mark.parametrize("name", tuple(EXTRA))
def test_shared_voice_admission_changes_trigger_workflow(name):
    _, paths, _ = workflow_paths(name)
    assert SHARED | EXTRA[name] <= paths
