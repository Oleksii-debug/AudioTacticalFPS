"""RES-13 project lifecycle: presentation and admission, not physical keyboard/NVDA."""
from pathlib import Path
from types import SimpleNamespace
from threading import Event

import pytest

from carr_library.ui.audio_studio import AudioStudioDialog
from carr_library.ui.studio_labels import studio_text
from carr_library.ui.progress_labels import caption


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("choice,expected,saves", [(1, True, 1), (2, True, 0), (3, False, 0), (999, False, 0)])
def test_unsaved_explicit_discard_only(locale, choice, expected, saves):
    calls = []
    def prompt(parent, message, title, style):
        calls.append(("prompt", message, title, style))
        return SimpleNamespace(ShowModal=lambda: choice, Destroy=lambda: calls.append(("destroy",)))
    wx = SimpleNamespace(MessageDialog=prompt, ID_YES=1, ID_NO=2, ID_CANCEL=3,
                         YES_NO=1, CANCEL=2, CANCEL_DEFAULT=4, ICON_QUESTION=8)
    ui = SimpleNamespace(parent=SimpleNamespace(ui_language=locale), dialog=object(), wx=wx,
                         editing_dirty=True, controller=SimpleNamespace(dirty=False),
                         save=lambda: calls.append(("save",)) or True)
    assert AudioStudioDialog._unsaved(ui) is expected
    assert calls.count(("save",)) == saves
    assert calls.count(("destroy",)) == 1
    assert calls[0][1:] == (
        "Зберегти цей проєкт перед продовженням?" if locale == "uk" else "Save this project before continuing?",
        "Незбережені зміни аудіостудії" if locale == "uk" else "Unsaved Audio Studio changes", 15)


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("accepted", [False, True])
def test_backup_localizes_without_changing_path_or_job(monkeypatch, locale, accepted):
    from carr_library.audio import backup
    calls = []
    destination = Path("Копія {A}&.zip")
    source = Path("Проєкт {B}.json")
    folder = Path("Результати")
    def picker(parent, title, **kw):
        calls.append(("picker", title, kw))
        return SimpleNamespace(ShowModal=lambda: int(accepted), GetPath=lambda: str(destination),
                               Destroy=lambda: calls.append(("destroy",)))
    def service(src, dst, **kw):
        calls.append(("service", src, dst, kw["project_dir"]))
        return {"snapshot": dst, "files": 7, "bytes": 42}
    monkeypatch.setattr(backup, "backup_project", service)
    def run(label, action, done):
        calls.append(("job", label))
        done(action())
    ui = SimpleNamespace(parent=SimpleNamespace(ui_language=locale), dialog=object(),
                         wx=SimpleNamespace(FileDialog=picker, ID_OK=1, FD_SAVE=2),
                         busy=False, save=lambda: True, cancelled=Event(),
                         controller=SimpleNamespace(project_path=source, output_dir=folder),
                         _run=run, _message=lambda msg, **kw: calls.append(("message", msg, kw)))
    AudioStudioDialog.backup(ui)
    assert calls[0][1] == ("Створити нову резервну копію аудіопроєкту" if locale == "uk"
                           else "Create a new Audio Studio snapshot")
    assert calls[0][2]["wildcard"].endswith(" (*.zip)|*.zip")
    assert calls[0][2]["defaultFile"] == "audio-project-snapshot.zip"
    assert calls.count(("destroy",)) == 1
    if accepted:
        assert ("service", source, destination, folder) in calls
        label = "Backing up the idle audio project, recovery draft, assets, cache and completed output."
        assert ("job", label) in calls
        msg = next(c[1] for c in calls if c[0] == "message")
        assert str(destination) in msg and "7" in msg and "42" in msg
        assert msg.startswith("Резервну копію" if locale == "uk" else "Audio project snapshot saved:")
    else:
        assert not any(c[0] in ("job", "service", "message") for c in calls)


@pytest.mark.parametrize("label", [
    "Backing up the idle audio project, recovery draft, assets, cache and completed output.",
    "Verifying the snapshot before restoring into a new folder.",
])
def test_job_labels_preserve_english_identity(label):
    assert studio_text("en", label) == caption("en", label) == label
    assert studio_text("uk", label) == caption("uk", label) != label


def test_project_title_and_path_are_verbatim():
    value = "Проєкт {title}& / A"
    assert studio_text("uk", "{title} — project {index}", title=value, index=2) == value + " — проєкт 2"
    assert studio_text("uk", "Project saved to {path}", path=value) == "Проєкт збережено до " + value
