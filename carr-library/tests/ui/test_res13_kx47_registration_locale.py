"""Authorized local voice dialog source contracts; no inference or private references."""
from pathlib import Path
from threading import Event
from types import SimpleNamespace as NS

import pytest

from carr_library.ui import kx47_named_voice_dialog as named
from carr_library.ui import kx47_omnivoice_dialog as omni
from carr_library.ui.studio_labels import studio_text
from carr_library.ui.progress_labels import caption


@pytest.mark.parametrize("indices", [(-1,), (2,), (True,), (0.0,), ("0",),
                                      (0, 0), (), (0, 1)])
def test_carrier_selection_never_accepts_undisplayed_or_duplicate_language(indices):
    pairs = [("en_US", NS(id="A")), ("EN-us", NS(id="B"))]
    with pytest.raises(ValueError):
        named._selected_carriers(pairs, indices)


@pytest.mark.parametrize("indices,expected", [((0,), {"uk-ua": "голос{A}&"}),
    ((1,), {"en-us": "voice-B"}), ((0, 1), {"uk-ua": "голос{A}&", "en-us": "voice-B"})])
def test_carrier_selection_preserves_displayed_identity(indices, expected):
    pairs = [("UK_ua", NS(id="голос{A}&")), ("en-US", NS(id="voice-B"))]
    assert named._selected_carriers(pairs, indices) == expected


def harness(locale, tmp_path):
    events = []
    studio = NS(parent=NS(ui_language=locale), dialog=object(), cancelled=Event(),
                close_pending=False, controller=NS(private_root=tmp_path / "library"),
                _message=lambda value, **kw: events.append(("message", value)))
    def run(title, action, finished):
        events.append(("job", title))
        if title == "Finding installed carrier voices":
            finished(action())
        else:
            pytest.fail("A registration worker was started without permission")
    studio._run = run
    registry = NS(engines={"test": object()}, voices=lambda **kw: [
        NS(available=True, languages=("uk-UA", "en-US"), engine="test",
           name="Carrier {X}&", id="voice{X}&")])
    studio.controller._registry = lambda: registry
    return studio, events


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("indices", [(-1,), (2,), (True,)])
def test_native_invalid_choice_never_reaches_folder_or_consent(locale, indices, tmp_path):
    studio, events = harness(locale, tmp_path)
    def choice(parent, message, title, choices):
        events.append(("choices", choices))
        return NS(ShowModal=lambda: 1, GetSelections=lambda: indices,
                  Destroy=lambda: events.append(("destroy",)))
    studio.wx = NS(MultiChoiceDialog=choice, ID_OK=1,
                   DirDialog=lambda *args, **kw: pytest.fail("invalid choice reached folder dialog"))
    with pytest.raises(ValueError, match="displayed carrier"):
        named.show_named_voice(studio, Path("engine"), Path("reference.npz"))
    assert events == [("job", "Finding installed carrier voices"),
                      ("choices", ["uk-UA — Carrier {X}&", "en-US — Carrier {X}&"]),
                      ("destroy",)]


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("kind", ["embedding", "recordings", "omnivoice"])
def test_registration_labels_and_denied_permission_preserve_form_identity(monkeypatch, locale, kind, tmp_path):
    studio, events = harness(locale, tmp_path)
    name = "Голос {name}&"
    folder = "profile-safe"
    parent = tmp_path / "voices"
    def fields(window, title, rows, explanation=''):
        events.append(("fields", title, rows))
        return {"name": name, "folder": folder, "transcript": "Original {X}&",
                "languages": "uk, en", "device": "CPU"}
    def choices(window, message, title, choices):
        events.append(("choice", message, title, choices))
        return NS(ShowModal=lambda: 1, GetSelections=lambda: [0, 1], Destroy=lambda: None)
    def directory(window, title, **kw):
        events.append(("folder", title))
        return NS(ShowModal=lambda: 1, GetPath=lambda: str(parent), Destroy=lambda: None)
    def consent(window, message, title, flags):
        events.append(("consent", message, title, flags))
        return NS(ShowModal=lambda: 2, Destroy=lambda: events.append(("destroy-consent",)))
    studio.wx = NS(MultiChoiceDialog=choices, DirDialog=directory, MessageDialog=consent,
                   ID_OK=1, ID_YES=3, DD_DIR_MUST_EXIST=4, YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32)
    for module in (named, omni):
        monkeypatch.setattr(module, "NativeDialogs", lambda: NS(fields=fields))
        monkeypatch.setattr(module, "EngineProfileStore",
                            lambda root: NS(library_root=Path(root)))
    if kind == "omnivoice":
        toolkit = tmp_path / "engine"
        toolkit.mkdir()
        omni.show_omnivoice(studio, toolkit, Path("reference.wav"))
    elif kind == "embedding":
        named.show_named_voice(studio, Path("engine"), Path("reference.npz"))
    else:
        named.show_named_voice(studio, Path("engine"), recordings=(Path("reference.wav"),))
    rows = next(e[2] for e in events if e[0] == "fields")
    assert [r[0] for r in rows] == (["name", "folder", "transcript", "languages", "device"]
                                     if kind == "omnivoice" else ["name", "folder"])
    assert rows[0][1] == ("Voice name in the voice list" if locale == "en" else "Назва голосу в списку голосів")
    assert rows[1][2] == ("omnivoice-profile" if kind == "omnivoice" else "openvoice-profile")
    if kind == "omnivoice":
        assert rows[3][2] == "uk, en" and rows[4][2] == "CPU"
    e = next(e for e in events if e[0] == "consent")
    assert e[2] == ("Local voice permission" if locale == "en" else "Дозвіл на використання локального голосу")
    assert e[3] & 16
    expected = {
        "embedding": ("Confirm that you may use this voice embedding for local synthesis.",
                      "Підтвердьте, що маєте дозвіл використовувати цей голосовий вектор для локального синтезу."),
        "recordings": ("Confirm that you may use these recordings to clone the speaker’s voice for local synthesis.",
                       "Підтвердьте, що маєте дозвіл використовувати ці записи для клонування голосу мовця для локального синтезу."),
        "omnivoice": ("Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.",
                      "Підтвердьте дозвіл на використання референсу цього мовця та особисте некомерційне використання локальних ваг GGUF."),
    }
    assert e[1] == expected[kind][locale == "uk"]
    assert events[-1] == ("destroy-consent",)
    assert [e[1] for e in events if e[0] == "job"] == (
        [] if kind == "omnivoice" else ["Finding installed carrier voices"])


@pytest.mark.parametrize("key", ["Registering the local OpenVoice profile", "Finding installed carrier voices",
                                 "Checking and registering the local OmniVoice GGUF profile"])
def test_registration_progress_uses_same_presentation_without_changing_canonical_id(key):
    assert studio_text("en", key) == caption("en", key) == key
    assert studio_text("uk", key) == caption("uk", key) != key


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("stage", ["scan", "choice", "folder", "fields", "consent"])
@pytest.mark.parametrize("signal", ["cancelled", "close_pending", "closed"])
def test_abandoned_discovery_or_modal_never_starts_registration(monkeypatch, locale, stage, signal, tmp_path):
    studio, _ = harness(locale, tmp_path)
    visited = []
    studio.closed = False

    def stop_here(name):
        visited.append(name)
        if name == stage:
            if signal == "cancelled":
                studio.cancelled.set()
            else:
                setattr(studio, signal, True)

    def run(title, action, finished):
        assert title == "Finding installed carrier voices", "Abandoned selection dispatched registration"
        result = action()
        stop_here("scan")
        finished(result)

    def modal(name, result, **extra):
        def show():
            stop_here(name)
            return result
        return NS(ShowModal=show, Destroy=lambda: visited.append("destroy-" + name), **extra)

    def fields(*args):
        stop_here("fields")
        return {"name": "Test", "folder": "profile"}

    studio._run = run
    studio.wx = NS(
        MultiChoiceDialog=lambda *args, **kw: modal("choice", 1, GetSelections=lambda: [0, 1]),
        DirDialog=lambda *args, **kw: modal("folder", 1, GetPath=lambda: str(tmp_path / "voices")),
        MessageDialog=lambda *args, **kw: modal("consent", 3),
        ID_OK=1, ID_YES=3, DD_DIR_MUST_EXIST=4, YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32)
    monkeypatch.setattr(named, "NativeDialogs", lambda: NS(fields=fields))
    monkeypatch.setattr(named, "EngineProfileStore", lambda root: NS(library_root=Path(root)))
    named.show_named_voice(studio, Path("engine"), Path("reference.npz"))
    order = ["scan", "choice", "folder", "fields", "consent"]
    reached = order[:order.index(stage) + 1]
    expected = []
    for step in reached:
        expected.append(step)
        if step in ("choice", "folder", "consent"):
            expected.append("destroy-" + step)
    assert visited == expected


@pytest.mark.parametrize("locale,labels,names", [
    ("en", ["&OK", "&Cancel"], ["OK", "Cancel"]),
    ("uk", ["Гаразд (&O)", "Скасувати (&C)"], ["Гаразд", "Скасувати"]),
])
def test_carrier_choice_reuses_stock_button_locale_and_native_ids(locale, labels, names, tmp_path):
    studio, events = harness(locale, tmp_path)
    studio.dialog = NS(ui_language=locale)
    recorded = {1: {}, 2: {}}

    def button(identity):
        return NS(SetLabel=lambda value: recorded[identity].update(label=value),
                  SetName=lambda value: recorded[identity].update(name=value))

    def choice(*args, **kwargs):
        return NS(FindWindow=button, ShowModal=lambda: 2,
                  Destroy=lambda: events.append(("destroy-choice",)))

    studio.wx = NS(MultiChoiceDialog=choice, ID_OK=1, ID_CANCEL=2,
                   DirDialog=lambda *args, **kw: pytest.fail("Cancel reached folder picker"))
    named.show_named_voice(studio, Path("engine"), Path("reference.npz"))
    assert [recorded[key]["label"] for key in (1, 2)] == labels
    assert [recorded[key]["name"] for key in (1, 2)] == names
    assert events == [("job", "Finding installed carrier voices"), ("destroy-choice",)]


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("stage,signal", [
    (stage, signal) for stage in ("entry", "fields", "folder", "folder-destroy", "consent", "consent-destroy")
    for signal in ("cancelled", "close_pending", "closed", "job")
    if (stage, signal) != ("entry", "job")
])
def test_omnivoice_abandoned_modal_chain_never_dispatches(monkeypatch, locale, stage, signal, tmp_path):
    studio, events = harness(locale, tmp_path)
    studio.closed = False
    studio.busy = False
    studio._job_token = object()
    visited = []

    def step(name):
        visited.append(name)
        if name == stage:
            if signal == "cancelled":
                studio.cancelled.set()
            elif signal == "job":
                studio._job_token = object()
            else:
                setattr(studio, signal, True)

    def fields(*args):
        step("fields")
        return {"name": "Voice {X}&", "folder": "profile", "transcript": "Original",
                "languages": "uk, en", "device": "CPU"}

    def modal(name, result, **extra):
        def show():
            step(name)
            return result
        return NS(ShowModal=show, Destroy=lambda: step(name + "-destroy"), **extra)

    studio._run = lambda *args: pytest.fail("Abandoned OmniVoice registration dispatched")
    studio.wx = NS(DirDialog=lambda *args, **kw: modal("folder", 1, GetPath=lambda: str(tmp_path / "voices")),
                   MessageDialog=lambda *args, **kw: modal("consent", 3),
                   ID_OK=1, ID_YES=3, DD_DIR_MUST_EXIST=4, YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32)
    monkeypatch.setattr(omni, "NativeDialogs", lambda: NS(fields=fields))
    monkeypatch.setattr(omni, "EngineProfileStore", lambda root: NS(library_root=Path(root)))
    toolkit = tmp_path / "engine"
    toolkit.mkdir()
    step("entry")
    omni.show_omnivoice(studio, toolkit, Path("reference.wav"))
    order = ["entry", "fields", "folder", "folder-destroy", "consent", "consent-destroy"]
    stop = order.index(stage)
    if stage in ("folder", "consent"):
        stop += 1
    assert visited == order[:stop + 1]


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("stage", ["mode", "mode-destroy", "toolkit", "file", "file-destroy"])
@pytest.mark.parametrize("signal", ["cancelled", "close_pending", "closed", "job"])
def test_kx47_abandoned_outer_picker_never_dispatches(monkeypatch, locale, stage, signal, tmp_path):
    from carr_library.ui.audio_studio import AudioStudioDialog
    from carr_library.ui import speech_preparation
    studio, events = harness(locale, tmp_path)
    studio.closed = False
    studio.busy = False
    studio._job_token = object()
    studio._error = lambda exc: pytest.fail(str(exc))
    visited = []

    def step(name):
        visited.append(name)
        if name == stage:
            if signal == "cancelled":
                studio.cancelled.set()
            elif signal == "job":
                studio._job_token = object()
            else:
                setattr(studio, signal, True)

    def modal(name, **extra):
        def show():
            step(name)
            return 1
        return NS(ShowModal=show, Destroy=lambda: step(name + "-destroy"), **extra)

    def toolkit(*args):
        step("toolkit")
        return Path("engine")

    studio.wx = NS(SingleChoiceDialog=lambda *args, **kw: modal("mode", GetSelection=lambda: 4),
                   FileDialog=lambda *args, **kw: modal("file", GetPath=lambda: "reference.wav"),
                   ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_MULTIPLE=8, FD_SAVE=16)
    monkeypatch.setattr(speech_preparation, "choose_kx47_installation", toolkit)
    monkeypatch.setattr(omni, "show_omnivoice", lambda *args: pytest.fail("Abandoned outer route opened registration"))
    AudioStudioDialog.kx47_voice(studio)
    order = ["mode", "mode-destroy", "toolkit", "file", "file-destroy"]
    stop = order.index(stage)
    if stage in ("mode", "file"):
        stop += 1
    assert visited == order[:stop + 1]


@pytest.mark.parametrize("locale", ["en", "uk"])
def test_kx47_new_explicit_command_can_retry_after_previous_cancellation(monkeypatch, locale, tmp_path):
    from carr_library.ui.audio_studio import AudioStudioDialog
    from carr_library.ui import speech_preparation
    studio, events = harness(locale, tmp_path)
    studio.closed = False
    studio.busy = False
    studio.cancelled.set()
    studio._error = lambda exc: pytest.fail(str(exc))
    studio.wx = NS(SingleChoiceDialog=lambda *args, **kw: NS(ShowModal=lambda: 1,
                   GetSelection=lambda: 4, Destroy=lambda: None),
                   FileDialog=lambda *args, **kw: NS(ShowModal=lambda: 1,
                   GetPath=lambda: "reference.wav", Destroy=lambda: None),
                   ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_MULTIPLE=8, FD_SAVE=16)
    monkeypatch.setattr(speech_preparation, "choose_kx47_installation", lambda *args: Path("engine"))

    def selected(owner, toolkit, recording):
        assert not owner.cancelled.is_set()
        events.append((toolkit, recording))

    monkeypatch.setattr(omni, "show_omnivoice", selected)
    AudioStudioDialog.kx47_voice(studio)
    assert events == [(Path("engine"), Path("reference.wav"))]


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("include_base", [False, True])
def test_openvoice_carrier_picker_uses_same_base_only_admission(locale, include_base, tmp_path):
    from carr_library.audio.kx47_named_voice import NamedOpenVoiceEngine
    from carr_library.audio.kx47_omnivoice import OmniVoiceEngine
    from carr_library.audio.voice_profiles import ManagedVoiceEngine

    studio, events = harness(locale, tmp_path)
    engines = {"openvoice": object.__new__(NamedOpenVoiceEngine),
               "omnivoice": object.__new__(OmniVoiceEngine),
               "managed": object.__new__(ManagedVoiceEngine)}
    if include_base:
        engines["base"] = object()
    rows = [NS(available=True, languages=("uk-UA", "en-US"), engine=key,
               name=key, id=key + ":voice") for key in engines]
    studio.controller._registry = lambda: NS(engines=engines, voices=lambda **kw: rows)
    def choice(parent, message, title, choices):
        assert include_base
        assert choices == ["uk-UA — base", "en-US — base"]
        events.append(("choices", choices))
        return NS(ShowModal=lambda: 2, Destroy=lambda: events.append(("destroy",)))
    studio.wx = NS(MultiChoiceDialog=choice, ID_OK=1, ID_CANCEL=2,
                   DirDialog=lambda *args, **kw: pytest.fail("No carrier was selected"))
    if include_base:
        named.show_named_voice(studio, Path("engine"), Path("reference.npz"))
        assert events[-1] == ("destroy",)
    else:
        with pytest.raises(ValueError, match="local carrier voice"):
            named.show_named_voice(studio, Path("engine"), Path("reference.npz"))
        assert events == [("job", "Finding installed carrier voices")]


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("stage,signal", [
    (stage, signal)
    for stage in ("scan-result", "choice", "choice-destroy", "folder", "folder-destroy",
                  "fields", "consent", "consent-destroy")
    for signal in ("job", "window", "controller", "busy")
] + [("none", "none")])
def test_openvoice_discovery_modal_chain_retains_owner(monkeypatch, locale, stage, signal, tmp_path):
    studio, events = harness(locale, tmp_path)
    studio.closed = False
    studio.busy = False
    studio._job_token = object()
    visited, dispatched = [], []

    def step(name):
        visited.append(name)
        if name != stage:
            return
        if signal == "job":
            studio._job_token = object()
        elif signal == "window":
            studio.dialog = object()
        elif signal == "controller":
            studio.controller = NS(private_root=tmp_path / "different-library")
        elif signal == "busy":
            studio.busy = True

    def run(title, action, finished):
        if title == "Finding installed carrier voices":
            # Match the real _run: the scan gets a new identity before work.
            studio._job_token = object()
            result = action()
            step("scan-result")
            finished(result)
        else:
            dispatched.append(title)

    def modal(name, result, **extra):
        def show():
            step(name)
            return result
        return NS(ShowModal=show, Destroy=lambda: step(name + "-destroy"), **extra)

    def fields(*args):
        step("fields")
        return {"name": "Voice {X}&", "folder": "profile"}

    studio._run = run
    studio.wx = NS(MultiChoiceDialog=lambda *args, **kw: modal("choice", 1, GetSelections=lambda: [0, 1]),
                   DirDialog=lambda *args, **kw: modal("folder", 1, GetPath=lambda: str(tmp_path / "voices")),
                   MessageDialog=lambda *args, **kw: modal("consent", 3),
                   ID_OK=1, ID_YES=3, DD_DIR_MUST_EXIST=4, YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32)
    monkeypatch.setattr(named, "NativeDialogs", lambda: NS(fields=fields))
    monkeypatch.setattr(named, "EngineProfileStore", lambda root: NS(library_root=Path(root)))
    named.show_named_voice(studio, Path("engine"), Path("reference.npz"))
    order = ["scan-result", "choice", "choice-destroy", "folder", "folder-destroy",
             "fields", "consent", "consent-destroy"]
    if stage == "none":
        assert visited == order
        assert dispatched == ["Registering the local OpenVoice profile"]
    else:
        stop = order.index(stage)
        if stage in ("choice", "folder", "consent"):
            stop += 1
        assert visited == order[:stop + 1]
        assert not dispatched
