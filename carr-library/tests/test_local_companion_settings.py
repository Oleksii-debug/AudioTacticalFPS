"""Actual bounded settings files; these tests never start a companion."""
import json
import os
from pathlib import Path

from filelock import FileLock
import pytest

from carr_library import local_companion_settings as settings


def test_two_explicit_selections_preserve_other_desktop_preferences(tmp_path):
    path = tmp_path / "local-companions.json"
    desktop = tmp_path / "settings.json"
    original = b'{"version":2,"active_data_dir":null,"ui_language":"uk","audio_runtime":null}\n'
    desktop.write_bytes(original)
    roots = {kind: tmp_path / kind for kind in settings.KINDS}
    for root in roots.values():
        root.mkdir()
        (root / "do-not-execute.py").write_text("raise AssertionError('must stay inert')")
    assert settings.selected_companion("translation", path) is None
    settings.remember_companion("translation", roots["translation"], "a" * 64, path)
    settings.remember_companion("planner", roots["planner"], "b" * 64, path)
    assert settings.selected_companion("translation", path) == {"root": str(roots["translation"]), "manifest_sha256": "a" * 64}
    assert settings.selected_companion("planner", path) == {"root": str(roots["planner"]), "manifest_sha256": "b" * 64}
    settings.forget_companion("translation", path)
    assert settings.selected_companion("translation", path) is None
    assert settings.selected_companion("planner", path)["manifest_sha256"] == "b" * 64
    assert all((root / "do-not-execute.py").is_file() for root in roots.values())
    assert desktop.read_bytes() == original


@pytest.mark.parametrize("kind", ["", "audio", "Translation", None, True])
def test_other_companion_kind_never_changes_selection(tmp_path, kind):
    path = tmp_path / "local-companions.json"
    root = tmp_path / "root"
    root.mkdir()
    settings.remember_companion("translation", root, "a" * 64, path)
    before = path.read_bytes()
    with pytest.raises(ValueError):
        settings.remember_companion(kind, root, "b" * 64, path)
    assert path.read_bytes() == before


@pytest.mark.parametrize("checksum", ["", "A" * 64, "a" * 63, None, "z" * 64])
def test_hash_must_be_exact_before_selection_is_saved(tmp_path, checksum):
    root = tmp_path / "runtime"
    root.mkdir()
    path = tmp_path / "selection.json"
    with pytest.raises(ValueError):
        settings.remember_companion("translation", root, checksum, path)
    assert not path.exists()


def test_another_window_lock_preserves_both_choices(tmp_path):
    root = tmp_path / "runtime"
    root.mkdir()
    path = tmp_path / "selection.json"
    settings.remember_companion("planner", root, "a" * 64, path)
    before = path.read_bytes()
    with FileLock(str(path) + ".lock"):
        with pytest.raises(RuntimeError, match="another window"):
            settings.remember_companion("translation", root, "b" * 64, path)
    assert path.read_bytes() == before


@pytest.mark.parametrize("raw", [
    b'{"version":1,"translation":null,"planner":null,"extra":0}',
    b'{"version":true,"translation":null,"planner":null}',
    b'{"version":1,"translation":null,"translation":null,"planner":null}',
    b'{"version":1,"translation":{"root":"relative","manifest_sha256":"' + b'a' * 64 + b'"},"planner":null}',
    b'x' * 64001,
])
def test_corrupt_or_ambiguous_settings_are_refused_without_rewrite(tmp_path, raw):
    path = tmp_path / "selection.json"
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        settings.selected_companion("translation", path)
    assert path.read_bytes() == raw


def test_hardlinked_settings_are_not_adopted_or_replaced(tmp_path):
    path = tmp_path / "selection.json"
    path.write_text('{"version":1,"translation":null,"planner":null}')
    alias = tmp_path / "other-owner.json"
    os.link(path, alias)
    with pytest.raises(ValueError, match="alias"):
        settings.selected_companion("planner", path)
    with pytest.raises(ValueError, match="alias"):
        settings.forget_companion("planner", path)
    assert path.read_bytes() == alias.read_bytes()
