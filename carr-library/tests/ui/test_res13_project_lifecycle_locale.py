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
        return SimpleNamespace(SetYesNoCancelLabels=lambda *labels: calls.append(("labels", *labels)),
                               ShowModal=lambda: calls.append(("modal",)) or choice,
                               Destroy=lambda: calls.append(("destroy",)))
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
    assert calls[1:4] == [
        ("labels", "Зберегти зміни", "Відхилити зміни", "Скасувати") if locale == "uk"
        else ("labels", "Save changes", "Discard changes", "Cancel"),
        ("modal",), ("destroy",)]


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
        assert kw["cancelled"] == kw["content_cancelled"] == ui.cancelled.is_set
        assert not kw["content_cancelled"]()
        ui.cancelled.set()
        assert kw["content_cancelled"]()
        ui.cancelled.clear()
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



@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("selected", [-1, 0, 1, 2])
def test_library_open_requires_valid_explicit_selection(monkeypatch, locale, selected):
    from carr_library.ui import audio_studio
    calls = []
    projects = [("Проєкт {A}&", Path("one.json")), ("Other", Path("two.json"))]
    monkeypatch.setattr(audio_studio, "ManagedProjects",
                        lambda root: SimpleNamespace(projects=lambda: projects))
    def choose(parent, message, title, labels):
        calls.append(("choose", message, title, labels))
        return SimpleNamespace(ShowModal=lambda: 1, GetSelection=lambda: selected,
                               Destroy=lambda: calls.append(("destroy",)))
    ui = SimpleNamespace(
        parent=SimpleNamespace(ui_language=locale), dialog=object(), busy=False,
        _unsaved=lambda: True, wx=SimpleNamespace(SingleChoiceDialog=choose, ID_OK=1),
        controller=SimpleNamespace(private_root=Path("library"),
                                   open=lambda value: calls.append(("open", value))),
        _stop_for_project_change=lambda: calls.append(("stop",)) or True,
        _refresh_text=lambda: calls.append(("refresh",)),
        plan_text=SimpleNamespace(ChangeValue=lambda value: calls.append(("plan", value))),
        _message=lambda message, **kw: calls.append(("message", message, kw)),
        _error=lambda exc: pytest.fail(str(exc)))
    AudioStudioDialog.open_library(ui)
    assert calls.count(("destroy",)) == 1
    assert calls[0][3][0] == projects[0][0] + (" — проєкт 1" if locale == "uk" else " — project 1")
    if 0 <= selected < len(projects):
        assert ("open", projects[selected][1]) in calls
        assert ("stop",) in calls
    else:
        assert not any(c[0] in ("open", "stop", "refresh") for c in calls)
        assert calls[-1] == ("message", "Виберіть один збережений аудіопроєкт."
                             if locale == "uk" else "Choose one saved audio project.", {"focus": True})


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("stage", ["snapshot", "parent", "name", "private", "complete"])
def test_restore_localized_routes_preserve_admission_and_paths(monkeypatch, tmp_path, locale, stage):
    from carr_library.audio import backup
    calls = []
    private = tmp_path / "library"
    private.mkdir()
    parent = private if stage == "private" else tmp_path
    snapshot = tmp_path / "Копія {A}&.zip"
    basename = "Відновлений {B}&"
    destination = parent / basename
    def picker(kind, path):
        def construct(owner, message, *args, **kw):
            calls.append(("dialog", kind, message, args, kw))
            return SimpleNamespace(ShowModal=lambda: 0 if stage == kind else 1,
                                   GetPath=lambda: str(path), GetValue=lambda: basename,
                                   Destroy=lambda: calls.append(("destroy", kind)))
        return construct
    def service(src, dst, **kw):
        calls.append(("service", src, dst))
        assert not kw["cancelled"]()
        return {"project_file": dst / "project.json", "directory": dst}
    monkeypatch.setattr(backup, "restore_project", service)
    def run(label, action, done):
        calls.append(("job", label))
        done(action())
    wx = SimpleNamespace(FileDialog=picker("snapshot", snapshot),
                         DirDialog=picker("parent", parent), TextEntryDialog=picker("name", None),
                         ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, DD_DEFAULT_STYLE=8, DD_DIR_MUST_EXIST=16)
    ui = SimpleNamespace(
        parent=SimpleNamespace(ui_language=locale), dialog=object(), wx=wx, busy=False,
        _unsaved=lambda: True, cancelled=Event(), _run=run,
        controller=SimpleNamespace(private_root=private, open=lambda p: calls.append(("open", p))),
        _refresh_text=lambda: calls.append(("refresh",)),
        plan_text=SimpleNamespace(ChangeValue=lambda s: calls.append(("plan", s))),
        _message=lambda message, **kw: calls.append(("message", message, kw)),
        _error=lambda exc: calls.append(("error", studio_text(locale, str(exc)))))
    AudioStudioDialog.restore(ui)
    expected_kinds = ["snapshot", "parent", "name"]
    if stage in expected_kinds:
        expected_kinds = expected_kinds[:expected_kinds.index(stage) + 1]
    assert [c[1] for c in calls if c[0] == "dialog"] == expected_kinds
    assert [c[1] for c in calls if c[0] == "destroy"] == expected_kinds
    assert calls[0][2] == ("Виберіть резервну копію аудіопроєкту" if locale == "uk"
                           else "Choose an Audio Studio snapshot")
    if stage == "complete":
        assert ("job", "Verifying the snapshot before restoring into a new folder.") in calls
        assert ("service", snapshot, destination) in calls
        assert ("open", destination / "project.json") in calls
        assert str(destination) in calls[-1][1] and calls[-1][2] == {"focus": True}
    else:
        assert not any(c[0] in ("job", "service", "open", "refresh") for c in calls)
        assert any(c[0] == "error" for c in calls) is (stage == "private")


@pytest.mark.parametrize("locale", ["en", "uk"])
def test_unsaved_failed_save_does_not_authorize_transition(locale):
    calls = []
    wx = SimpleNamespace(MessageDialog=lambda *args: SimpleNamespace(
        SetYesNoCancelLabels=lambda *labels: calls.append(labels),
        ShowModal=lambda: calls.append("modal") or 1, Destroy=lambda: calls.append("destroy")),
        ID_YES=1, ID_NO=2, YES_NO=1, CANCEL=2, CANCEL_DEFAULT=4, ICON_QUESTION=8)
    ui = SimpleNamespace(parent=SimpleNamespace(ui_language=locale), dialog=object(), wx=wx,
                         editing_dirty=True, controller=SimpleNamespace(dirty=False),
                         save=lambda: calls.append("save") or False)
    assert not AudioStudioDialog._unsaved(ui)
    assert calls == [("Зберегти зміни", "Відхилити зміни", "Скасувати") if locale == "uk"
                     else ("Save changes", "Discard changes", "Cancel"),
                     "modal", "destroy", "save"]


def test_progress_steps_localized_without_mutating_event():
    from carr_library.ui.progress_labels import progress_text
    event = SimpleNamespace(title="Verifying the snapshot before restoring into a new folder.",
                            state="running", percent=50, unit="steps", completed=2, total=4,
                            phase="", message="", total_changed_reason="", eta_seconds=None,
                            text="2 of 4 steps")
    assert "2 з 4 кроків" in progress_text(event, "uk")
    assert progress_text(event, "en") == event.text
    assert event.unit == "steps" and event.completed == 2 and event.total == 4
