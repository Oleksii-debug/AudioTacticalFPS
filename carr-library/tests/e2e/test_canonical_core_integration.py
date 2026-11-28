"""Real entrypoint/profile integration boundaries; no desktop or hardware claim."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest

from carr_library.application import LibraryApp, open_existing_library


ROOT = Path(__file__).resolve().parents[2]


def _run(data_dir, *arguments, expected=0):
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.pathsep.join((str(ROOT / "src"), str(ROOT)))
    environment["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [sys.executable, "-m", "carr_library", "--data-dir", str(data_dir), *arguments],
        cwd=data_dir.parent, env=environment, capture_output=True, text=True,
        encoding="utf-8", timeout=40,
    )
    assert result.returncode == expected, (result.returncode, result.stdout, result.stderr)
    assert "Traceback" not in result.stderr
    return result


@pytest.mark.parametrize("arguments", [
    ("--search", "marker", "--workspace", "not-opened", "--search-page", "--search-page-sources", "0"),
    ("--search", "marker", "--workspace", "not-opened", "--search-pages", "--search-page-sources", "20001"),
    ("--search", "marker", "--workspace", "not-opened", "--search-page", "--search-library-budget", "0"),
    ("--search", "marker", "--workspace", "not-opened", "--search-page", "--search-library-budget", "21"),
    ("--search", "marker", "--workspace", "not-opened", "--search-timeout", "nan"),
    ("--search", "marker", "--workspace", "not-opened", "--search-timeout", "inf"),
    ("--search", "marker", "--workspace", "not-opened", "--search-timeout", "0"),
    ("--search", "marker", "--workspace", "not-opened", "--search-timeout", "61"),
    ("--search", "marker", "--workspace", "not-opened", "--search-page-sources", "100"),
    ("--search", "marker", "--workspace", "not-opened", "--search-library-budget", "1"),
    ("--search-pages", "--search-page-sources", "500"),
    ("--backup-capacity-profile", "large-source-v1"),
])
def test_invalid_or_ignored_explicit_policies_fail_before_creating_library(tmp_path, arguments):
    destination = tmp_path / "must-not-be-created"
    result = _run(destination, *arguments, expected=2)
    assert not result.stdout.strip()
    assert not destination.exists()


@pytest.mark.parametrize("flag", ["--search-page", "--search-pages"])
def test_aliases_continue_same_authorized_libraries_and_bind_explicit_policy(tmp_path, flag):
    app = LibraryApp(tmp_path / "research")
    libraries = [app.create_workspace("First"), app.create_workspace("Second")]
    for index, workspace in enumerate(libraries):
        result = app.add_text(workspace, "Retained source", "Exact source marker.",
                              authors=(f"Author {index}",))
        assert result["state"] == "complete"
    selected = [libraries[1], libraries[0]]
    scope = ("--search", "marker", "--workspace", selected[0], "--workspace", selected[1],
             flag, "--search-page-sources", "20000", "--search-library-budget", "1",
             "--search-timeout", "60")
    first = json.loads(_run(app.root, *scope).stdout)
    first_hits = [hit for group in first["libraries"] for hit in group["results"]]
    assert first_hits and all(hit["workspace"] == selected[0] for hit in first_hits)
    assert all(hit["verified"] and hit["quote"] == "Exact source marker." for hit in first_hits)
    assert first["page_number"] == 1 and first["next_cursor"]
    second = json.loads(_run(app.root, *scope, "--search-cursor", first["next_cursor"]).stdout)
    second_hits = [hit for group in second["libraries"] for hit in group["results"]]
    assert second_hits and all(hit["workspace"] == selected[1] for hit in second_hits)
    assert second["page_number"] == 2 and second["next_cursor"] is None
    # Altering a saved policy cannot reinterpret its cursor or print partial results.
    changed = list(scope)
    changed[changed.index("--search-page-sources") + 1] = "100"
    rejected = _run(app.root, *changed, "--search-cursor", first["next_cursor"], expected=1)
    assert not rejected.stdout.strip()


@pytest.mark.parametrize("command,module", [
    ("books", "carr_library.audio.book_cli"),
    ("import-large", "carr_library.large_import_cli"),
    ("translation", "carr_library.translation_cli"),
    ("transcription", "carr_library.supplied_transcription_cli"),
    ("transcribe", "carr_library.transcription_cli"),
    ("import-text", "carr_library.streamed_import_cli"),
    ("assistant", "carr_library.assistant.cli"),
])
def test_new_and_existing_routes_forward_the_same_explicit_authority(monkeypatch, command, module):
    from carr_library.__main__ import main
    seen = []
    authority = object()
    boundary = ModuleType(module)
    def invoked(arguments, *, trust_controller):
        seen.append((arguments, trust_controller))
        return 19
    boundary.main = invoked
    monkeypatch.setitem(sys.modules, module, boundary)
    assert main([command, "--route-sentinel"], trust_controller=authority) == 19
    assert seen == [(["--route-sentinel"], authority)]


def test_existing_library_binding_keeps_explicit_authority_and_database_bytes(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / "existing")
    workspace = app.create_workspace("Retained library")
    before = sha256(app.database.read_bytes()).hexdigest()
    names = sorted(str(path.relative_to(app.root)) for path in app.root.rglob("*"))
    authority = object()
    calls = []
    def checked(value):
        calls.append(value)
        return value
    monkeypatch.setattr("carr_library.security.admission.checked_controller", checked)
    existing = open_existing_library(app.root, trust_controller=authority)
    assert existing.trust_controller is authority and calls == [authority]
    assert existing.workspaces()[0].id == workspace
    assert sha256(app.database.read_bytes()).hexdigest() == before
    assert sorted(str(path.relative_to(app.root)) for path in app.root.rglob("*")) == names


def test_existing_library_binding_never_creates_missing_directories(tmp_path):
    missing = tmp_path / "not-a-library"
    with pytest.raises((ValueError, OSError)):
        open_existing_library(missing)
    assert not missing.exists()
