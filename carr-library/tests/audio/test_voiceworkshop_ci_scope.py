"""The focused VoiceWorkshop source workflow must cover its shared fences."""
from fnmatch import fnmatchcase
from pathlib import Path
import re
import shlex

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ".github/workflows/res01-voiceworkshop-pcm-source.yml"
PRODUCT = "carr-library/"
REQUIRED = {
    "carr-library/pyproject.toml",
    "carr-library/tests/conftest.py",
    "carr-library/src/carr_library/audio/jobs.py",
    "carr-library/src/carr_library/audio/ffmpeg.py",
    "carr-library/src/carr_library/audio/models.py",
    "carr-library/src/carr_library/audio/model_manifest.py",
    "carr-library/src/carr_library/audio/kx47_voice_profile.py",
    "carr-library/src/carr_library/audio/engines.py",
    "carr-library/src/carr_library/audio/paths.py",
    "carr-library/src/carr_library/audio/mp3_gapless.py",
    "carr-library/src/carr_library/reader/narration_text.py",
    "carr-library/src/carr_library/research/export_file.py",
    "carr-library/src/carr_library/progress.py",
    "carr-library/src/carr_library/native_file_metadata.py",
    "carr-library/src/carr_library/ingest/writer_guard.py",
}


def _scope():
    source = (ROOT / WORKFLOW).read_text(encoding="utf-8")
    match = re.search(r"(?m)^    paths:\s*\n((?:      - '[^'\n]+'\n)+)", source)
    assert match, "Expected explicit workflow path filters"
    paths = set(re.findall(r"(?m)^      - '([^']+)'$", match.group(1)))
    command = next(line.strip() for line in source.splitlines()
                   if line.strip().startswith("python -m pytest "))
    tests = [PRODUCT + item for item in shlex.split(command)
             if item.startswith("tests/") and item.endswith(".py")]
    return paths, tests


def test_workshop_shared_admission_and_progress_changes_trigger_ci():
    paths, _ = _scope()
    missing = {item for item in REQUIRED | {WORKFLOW}
               if not any(fnmatchcase(item, pattern) for pattern in paths)}
    assert not missing, sorted(missing)


def test_all_workshop_source_tests_are_selected_once():
    _, selected = _scope()
    expected = {p.relative_to(ROOT).as_posix()
                for p in (ROOT / PRODUCT / "tests/audio").glob("test_voiceworkshop_*.py")}
    assert len(selected) == len(set(selected))
    assert set(selected) == expected
    assert len(expected) >= 11


def test_all_selected_workshop_tests_trigger_ci():
    paths, selected = _scope()
    assert selected
    assert all(any(fnmatchcase(item, pattern) for pattern in paths) for item in selected)
