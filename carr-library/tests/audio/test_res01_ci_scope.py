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
        "engines", "jobs", "paths", "models", "model_manifest", "voice_profiles", "ffmpeg",
        "kx47_voice_profile", "kx47_named_voice", "kx47_omnivoice", "openvoice_npz",
    )),
}
EXTRA = {
    "omnivoice-receiver": {
        PRODUCT + "scripts/res01_omnivoice_acceptance.py",
        PRODUCT + "docs/reference/kx47/unified_model.py",
        PRODUCT + "src/carr_library/audio/production.py",
        PRODUCT + "src/carr_library/ui/audio_studio.py",
        PRODUCT + "src/carr_library/ui/kx47_omnivoice_dialog.py",
        PRODUCT + "src/carr_library/operations/broker.py",
    },
    "openvoice-pcm": {
        PRODUCT + "src/carr_library/ui/kx47_named_voice_dialog.py",
        PRODUCT + "src/carr_library/ui/kx47_omnivoice_dialog.py",
        PRODUCT + "src/carr_library/ui/audio_studio.py",
        PRODUCT + "src/carr_library/ui/speech_preparation.py",
        PRODUCT + "src/carr_library/ui/studio_labels.py",
        PRODUCT + "src/carr_library/ui/progress_labels.py",
        PRODUCT + "src/carr_library/ui/research_actions.py",
        PRODUCT + "src/carr_library/audio/voiceworkshop_review.py",
        PRODUCT + "src/carr_library/audio/voiceworkshop_contour.py",
        PRODUCT + "src/carr_library/progress.py",
    },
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


def test_reference_quality_matrix_is_selected():
    _, paths, tests = workflow_paths("omnivoice-receiver")
    required = {PRODUCT + "tests/audio/" + name + ".py" for name in (
        "test_voice_reference_pcm_quality", "test_voice_reference_admission",
        "test_openvoice_reference_container",
    )}
    assert required <= paths & tests


@pytest.mark.parametrize("name,modules", [
    ("omnivoice-receiver", ("test_engine_registry_transaction", "test_engine_profiles")),
    ("openvoice-pcm", ("test_voiceworkshop_complete_pcm", "test_voiceworkshop_contour_seal")),
])
def test_registry_and_optional_workshop_matrices_are_selected(name, modules):
    _, paths, tests = workflow_paths(name)
    required = {PRODUCT + "tests/audio/" + module + ".py" for module in modules}
    assert required <= paths & tests


@pytest.mark.parametrize("fault", [
    None, "old-64-only", "missing-stem", "missing-mp3", "duplicate-stem",
    "duplicate-mp3", "skip-stem", "skip-mp3", "fail-stem", "fail-mp3",
    "error-stem", "error-mp3", "unrelated-replacement", "wrong-name",
    "old-79-only", "missing-chapter", "duplicate-chapter", "skip-chapter",
    "fail-chapter", "error-chapter", "unrelated-chapter-replacement", "wrong-chapter-name",
    "missing-premaster", "duplicate-premaster", "skip-premaster", "fail-premaster", "error-premaster",
    "missing-render", "duplicate-render", "skip-render", "fail-render", "error-render",
    "old-93-only", "wrong-render-name", "unrelated-premaster-replacement",
    "missing-policy", "duplicate-policy", "wrong-policy-name", "wrong-policy-module",
    "skip-policy", "fail-policy", "error-policy",
])
def test_physical_receipt_gate(tmp_path, fault):
    import subprocess
    import sys
    import textwrap
    import xml.etree.ElementTree as ET

    source = (ROOT / ".github/workflows/res01-omnivoice-receiver-source.yml").read_text(
        encoding="utf-8")
    match = re.search(
        r"(?ms)^          python - <<'PY'\n(          import xml\.etree\.ElementTree as ET\n.*?)^          PY$",
        source)
    assert match, "Expected physical JUnit evidence gate"
    guard = textwrap.dedent(match.group(1))
    root = ET.Element("testsuite")
    groups = {}
    for function, count in (("test_actual_stem_reconstruction", 64),
                            ("test_actual_listening_copy", 15),
                            ("test_actual_embedded_chapters", 14),
                            ("test_pre_master_stem_reconstruction", 27),
                            ("test_actual_current_script_render_receipt", 2)):
        groups[function] = [
            ET.SubElement(root, "testcase", classname="tests.audio.test_res01_dry_stem",
                          name=f"{function}[{i}]") for i in range(count)
        ]
    stem, mp3, chapter, premaster, render = groups.values()
    policy = [
        ET.SubElement(root, "testcase", classname="tests.audio.test_res01_omnivoice_avx2_guard",
                      name=name)
        for name in (
            "test_pack_policy_matches_exact_embedded_worker[vulkan]",
            "test_pack_policy_matches_exact_embedded_worker[cpu]",
            "test_pack_policy_matches_exact_embedded_worker[avx2]",
            "test_registered_avx2_policy_preserves_deadline_and_separates_old_cache",
        )
    ]
    if fault == "missing-policy":
        root.remove(policy[-1])
    elif fault == "duplicate-policy":
        policy[-1].set("name", policy[0].get("name"))
    elif fault == "wrong-policy-name":
        policy[-2].set("name", "test_pack_policy_matches_exact_embedded_worker[unknown]")
    elif fault == "wrong-policy-module":
        policy[-1].set("classname", "tests.audio.test_other")
    elif fault == "old-64-only":
        for case in mp3 + chapter:
            root.remove(case)
    elif fault == "old-79-only":
        for case in chapter:
            root.remove(case)
    elif fault == "old-93-only":
        for case in premaster + render:
            root.remove(case)
    elif fault == "missing-premaster":
        root.remove(premaster[-1])
    elif fault == "missing-render":
        root.remove(render[-1])
    elif fault == "duplicate-premaster":
        premaster[-1].set("name", premaster[0].get("name"))
    elif fault == "duplicate-render":
        render[-1].set("name", render[0].get("name"))
    elif fault == "wrong-render-name":
        render[-1].set("name", "test_other[0]")
    elif fault == "unrelated-premaster-replacement":
        premaster[-1].set("classname", "tests.audio.test_other")
    elif fault == "missing-stem":
        root.remove(stem[-1])
    elif fault == "missing-mp3":
        root.remove(mp3[-1])
    elif fault == "missing-chapter":
        root.remove(chapter[-1])
    elif fault == "duplicate-chapter":
        chapter[-1].set("name", chapter[0].get("name"))
    elif fault == "duplicate-stem":
        stem[-1].set("name", stem[0].get("name"))
    elif fault == "duplicate-mp3":
        mp3[-1].set("name", mp3[0].get("name"))
    elif fault and fault.split("-")[0] in ("skip", "fail", "error"):
        kind, group = fault.split("-")
        ET.SubElement({"stem": stem, "mp3": mp3, "chapter": chapter,
                       "premaster": premaster, "render": render, "policy": policy}[group][0],
                      {"skip": "skipped", "fail": "failure", "error": "error"}[kind])
    elif fault == "unrelated-replacement":
        mp3[-1].set("classname", "tests.audio.test_other")
    elif fault == "wrong-name":
        mp3[-1].set("name", "test_other[0]")
    elif fault == "unrelated-chapter-replacement":
        chapter[-1].set("classname", "tests.audio.test_other")
    elif fault == "wrong-chapter-name":
        chapter[-1].set("name", "test_other[0]")
    directory = tmp_path / "res01-source-results"
    directory.mkdir()
    ET.ElementTree(root).write(directory / "source.xml")
    result = subprocess.run([sys.executable, "-c", guard], cwd=tmp_path,
                            capture_output=True, text=True, timeout=30)
    assert (result.returncode == 0) == (fault is None), result.stdout + result.stderr
    if fault is None:
        assert all(f"{count} PASS" in result.stdout for count in (64, 15, 14, 27, 2))
        assert 'Required AVX2 policy cases: 4 PASS' in result.stdout


@pytest.mark.parametrize("module", [
    "test_omnivoice_worker_admission",
    "test_res01_omnivoice_final_admission",
    "test_res01_omnivoice_reference_runtime_matrix",
    "test_res01_source_provenance",
    "test_res01_preflight_language_evidence",
])
def test_received_omnivoice_matrix_is_selected(module):
    _, paths, tests = workflow_paths("omnivoice-receiver")
    required = PRODUCT + "tests/audio/" + module + ".py"
    assert required in paths & tests


def test_voice_registration_dialog_matrix_is_selected():
    _, paths, tests = workflow_paths("openvoice-pcm")
    required = PRODUCT + "tests/ui/test_res13_kx47_registration_locale.py"
    assert required in paths & tests


def test_openvoice_runtime_admission_matrix_is_selected():
    _, paths, tests = workflow_paths("openvoice-pcm")
    required = PRODUCT + "tests/audio/test_res01_openvoice_runtime_admission.py"
    assert required in paths & tests
