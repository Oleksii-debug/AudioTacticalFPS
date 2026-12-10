"""RES-13: execute the Studio handlers with controlled dialogs and services.

No private samples, real inference, hardware, native providers or NVDA.
"""
from pathlib import Path
from threading import Event
from types import SimpleNamespace as NS

import pytest

from carr_library.ui.audio_studio import AudioStudioDialog
from carr_library.ui.studio_labels import studio_text


def harness(locale):
    events = []
    studio = NS(parent=NS(ui_language=locale), dialog=object(),
                cancelled=Event(), busy=False, closed=False, editing_dirty=True,
                status=NS(HasFocus=lambda: False),
                _capture=lambda: events.append(("capture",)),
                _refresh_text=lambda: events.append(("refresh",)),
                _message=lambda value, **kw: events.append(("message", value)),
                _error=lambda exc: pytest.fail(str(exc)))
    def run(title, action, finished):
        events.append(("job", title))
        finished(action())
    studio._run = run
    return studio, events


def picker(events, accepted, path="Книга {X}&.epub", selection=0):
    return NS(ShowModal=lambda: int(accepted), GetSelection=lambda: selection,
              GetPath=lambda: path, GetPaths=lambda: [path],
              Destroy=lambda: events.append(("destroy",)))


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("method,key,uk", [
    ("choose_output", "Choose local audio output folder",
     "Виберіть локальну папку аудіорезультатів"),
    ("choose_ffmpeg", "Choose reviewed local FFmpeg executable",
     "Виберіть перевірений локальний виконуваний файл FFmpeg"),
    ("add_recordings", "Add local WAV recordings to the playlist",
     "Додайте локальні записи WAV до списку відтворення"),
])
@pytest.mark.parametrize("accepted", [False, True])
def test_local_picker_preserves_path_and_cancellation(locale, method, key, uk, accepted):
    studio, events = harness(locale)
    path = "Мій {audio}&.wav"
    def select(parent, title, **kw):
        events.append(("title", title, kw))
        return picker(events, accepted, path)
    studio.wx = NS(DirDialog=select, FileDialog=select, ID_OK=1,
                   DD_DEFAULT_STYLE=1, DD_DIR_MUST_EXIST=2,
                   FD_OPEN=4, FD_FILE_MUST_EXIST=8, FD_MULTIPLE=16)
    studio.output = NS(SetValue=lambda value: events.append(("output", value)))
    studio.controller = NS(ffmpeg=path, configure=lambda **kw: events.append(("config", kw)))
    studio.runtime = NS(SetLabel=lambda value: events.append(("runtime", value)))
    studio.queue_state = NS(append=lambda paths: events.append(("playlist", paths)))
    getattr(AudioStudioDialog, method)(studio)
    assert events[0][1] == (key if locale == "en" else uk)
    assert events[-1] == ("destroy",)
    mutation = {
        "choose_output": ("output", path),
        "choose_ffmpeg": ("config", {"ffmpeg": path}),
        "add_recordings": ("playlist", [Path(path)]),
    }[method]
    assert (mutation in events) is accepted
    assert len([e for e in events if e[0] == mutation[0]]) == int(accepted)
    if method == "add_recordings":
        assert events[0][2]["wildcard"] == "PCM WAV (*.wav)|*.wav"


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("selection,english,ukrainian", [
    (0, "Select WAV references of one authorized speaker",
     "Виберіть WAV-референси одного мовця з дозволом"),
    (1, "Select a PCM speech WAV", "Виберіть запис мовлення PCM WAV"),
    (2, "Select the authorized local OpenVoice profile",
     "Виберіть дозволений локальний профіль OpenVoice"),
    (3, "Select WAV references of one authorized speaker",
     "Виберіть WAV-референси одного мовця з дозволом"),
    (4, "Select the authorized mono 24 kHz PCM16 voice WAV",
     "Виберіть дозволений запис голосу WAV, моно, 24 кГц, PCM16"),
    (-1, None, None), (5, None, None), (6, None, None),
])
def test_voice_menu_and_first_picker(monkeypatch, locale, selection, english, ukrainian):
    from carr_library.ui import omnivoice_toolkit_dialog, speech_preparation
    studio, events = harness(locale)
    installs, setups = [], []
    def installation(*args):
        installs.append(args)
        return Path("local-engine")
    monkeypatch.setattr(speech_preparation, "choose_kx47_installation", installation)
    monkeypatch.setattr(omnivoice_toolkit_dialog, "show_toolkit_setup", setups.append)
    def mode(parent, message, title, choices):
        events.append(("mode", message, title, choices))
        return picker(events, True, selection=selection)
    def file(parent, title, **kw):
        events.append(("file", title, kw))
        return picker(events, False)
    studio.wx = NS(SingleChoiceDialog=mode, FileDialog=file, ID_OK=1,
                   FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_MULTIPLE=8, FD_SAVE=16)
    AudioStudioDialog.kx47_voice(studio)
    assert events[0][1] == ("Choose a local voice operation." if locale == "en"
                            else "Виберіть локальну операцію з голосом.")
    assert events[0][2] == ("KX-47 voices" if locale == "en" else "Голоси KX-47")
    expected_choices = (
        ["Create a profile from same-speaker PCM WAV references",
         "Transfer a profile to recorded speech",
         "Register an OpenVoice profile as a local speaking voice",
         "Create and register a local speaking voice from WAV recordings",
         "Register a multilingual OmniVoice GGUF voice from a WAV and transcript",
         "Set up local OmniVoice from supplied files"]
        if locale == "en" else
        ["Створити профіль із референсів PCM WAV одного мовця",
         "Перенести профіль на записане мовлення",
         "Зареєструвати профіль OpenVoice як локальний голос синтезу",
         "Створити й зареєструвати локальний голос синтезу із записів WAV",
         "Зареєструвати багатомовний голос OmniVoice GGUF із WAV і транскрипту",
         "Налаштувати локальний OmniVoice із наданих файлів"])
    assert events[0][3] == expected_choices
    assert len(installs) == int(0 <= selection <= 4)
    assert setups == ([studio] if selection == 5 else [])
    files = [e for e in events if e[0] == "file"]
    if english is None:
        assert files == []
    else:
        assert len(files) == 1
        assert files[0][1] == (english if locale == "en" else ukrainian)
        assert files[0][2]["wildcard"].endswith("*.npz" if selection == 2 else "*.wav")
        assert bool(files[0][2]["style"] & 8) is (selection in (0, 3))
    assert not any(e[0] == "job" for e in events)


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("mode", ["empty", "no-selection", "cancel-file", "success"])
def test_verify_book_keeps_identity_and_job_ids(locale, mode):
    studio, events = harness(locale)
    identity = "receipt-{X}&"
    path = "Книга {X}&.epub"
    rows = [{"id": identity, "format": "epub", "status": "verified"}]
    def verify(given, filename, **kw):
        events.append(("verify", given, filename))
        return {"id": given, "output": str(filename)}
    studio.controller = NS(publication_receipts=lambda **kw: [] if mode == "empty" else rows,
                           verify_publication=verify)
    def choose(parent, message, title, options):
        events.append(("choice", message, title, options))
        return picker(events, True, selection=-1 if mode == "no-selection" else 0)
    def file(parent, title, **kw):
        events.append(("file", title, kw))
        return picker(events, mode != "cancel-file", path)
    studio.wx = NS(SingleChoiceDialog=choose, FileDialog=file, ID_OK=1,
                   FD_OPEN=2, FD_FILE_MUST_EXIST=4)
    AudioStudioDialog.verify_book(studio)
    jobs = [e[1] for e in events if e[0] == "job"]
    assert jobs[0] == "Loading saved audiobook receipts"
    if mode == "empty":
        assert ("message", "No saved audiobook publication receipt is available." if locale == "en"
                else "Немає збереженої квитанції публікації аудіокнижки.") in events
        assert not any(e[0] == "choice" for e in events)
    else:
        choice = next(e for e in events if e[0] == "choice")
        assert choice[1] == ("Choose the saved content receipt, then its existing audiobook file."
                             if locale == "en" else
                             "Виберіть збережену квитанцію вмісту, а потім наявний файл аудіокнижки.")
        assert choice[3] == [identity + "; epub; verified"]
    if mode == "success":
        assert jobs == ["Loading saved audiobook receipts", "Verifying saved audiobook bytes and provenance"]
        assert ("verify", identity, Path(path)) in events
        msg = next(e[1] for e in events if e[0] == "message")
        assert path in msg and identity in msg
        assert msg.startswith("Saved audiobook content verified." if locale == "en"
                              else "Вміст збереженої аудіокнижки перевірено.")
    else:
        assert len(jobs) == 1 and not any(e[0] == "verify" for e in events)


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("mode", ["standalone", "library", "recovery", "failure", "busy"])
def test_autosave_localizes_only_presentation(locale, mode):
    studio, events = harness(locale)
    error = "Disk {full}&"
    def recover():
        events.append(("recover",))
        if mode == "failure":
            raise OSError(error)
    studio.busy = mode == "busy"
    studio.controller = NS(
        project_path=None if mode in ("standalone", "library") else Path("project.json"),
        output_dir=Path("out") if mode == "standalone" else None,
        save_in_library=lambda: events.append(("save",)),
        save_recovery=recover)
    AudioStudioDialog.autosave(studio)
    texts = {
        "standalone": ("Use Save As to keep the draft for the selected standalone output folder.",
                       "Виберіть «Зберегти як», щоб зберегти чернетку для вибраної окремої папки результатів."),
        "library": ("New audio project saved in the library, including its current draft.",
                    "Новий аудіопроєкт збережено в бібліотеці разом із поточною чернеткою."),
        "recovery": ("Recovery draft saved. Ctrl+S commits the project.",
                     "Чернетку відновлення збережено. Ctrl+S зберігає проєкт."),
        "failure": ("Recovery draft was not saved: " + error,
                    "Чернетку відновлення не збережено: " + error),
    }
    if mode == "busy":
        assert events == []
    else:
        assert ("message", texts[mode][locale == "uk"]) in events
        assert (("save",) in events) is (mode == "library")
        assert (("recover",) in events) is (mode in ("recovery", "failure"))


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("external", [False, True])
@pytest.mark.parametrize("named_device", [False, True])
def test_playback_status_preserves_numbers_device_and_error(locale, external, named_device):
    studio, events = harness(locale)
    device = "Пристрій {A}&"
    error = "Device {E}&"
    status = NS(state="playing", position_seconds=65, duration_seconds=125,
                device_name=device if named_device else None,
                position_accuracy="external_player" if external else "exact", error=error)
    studio.playback = NS(poll=lambda: "sleep", status=lambda: status,
                         playlist_index=1, playlist=[1, 2, 3],
                         ab_loop=(1.25, 2.5), sleep_remaining_seconds=6)
    studio._last_playback_error = error
    studio.playback_status = NS(GetValue=lambda: "", ChangeValue=lambda value: events.append(("status", value)))
    AudioStudioDialog.refresh_playback(studio)
    value = events[-1][1]
    if external:
        expected = ("Playing. Duration: 00:02:05. The local external player does not report its playback position. Output: system default."
                    if locale == "en" else
                    "Відтворення. Тривалість: 00:02:05. Локальний зовнішній програвач не повідомляє позицію відтворення. Пристрій: типовий системний.")
    else:
        name = device if named_device else ("Windows default" if locale == "en" else "Типовий пристрій Windows")
        expected = ("Playing: 00:01:05 / 00:02:05. Output: " if locale == "en"
                    else "Відтворення: 00:01:05 / 00:02:05. Пристрій: ") + name + "."
    tail = (" Playlist 2 of 3. Repeating 1.25 to 2.50 seconds. Sleep in 6 seconds. Sleep timer stopped playback."
            if locale == "en" else
            " Список відтворення: 2 із 3. Повтор від 1.25 до 2.50 с. Зупинка через 6 с. Таймер сну зупинив відтворення.")
    assert value == expected + tail + " " + error


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("state", ["starting", "playing", "paused", "stopped",
                                   "completed", "error", "unavailable", "closed", "future"])
def test_playback_state_labels_are_display_only(locale, state):
    expected = {"starting": "Запуск", "playing": "Відтворення", "paused": "Пауза",
                "stopped": "Зупинено", "completed": "Завершено", "error": "Помилка",
                "unavailable": "Недоступно", "closed": "Закрито"}
    assert studio_text(locale, state.capitalize()) == (
        state.capitalize() if locale == "en" else expected.get(state, state.capitalize()))


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("choice,save_result,expected", [
    ("yes", True, True), ("yes", False, False),
    ("no", False, True), ("cancel", True, False),
])
def test_unsaved_prompt_localizes_decisions_before_modal(locale, choice, save_result, expected):
    studio, events = harness(locale)
    studio.controller = NS(dirty=True)
    ids = {"yes": 1, "no": 2, "cancel": 3}
    captions = (("Save changes", "Discard changes", "Cancel") if locale == "en"
                else ("Зберегти зміни", "Відхилити зміни", "Скасувати"))
    def message_dialog(parent, message, title, style):
        assert parent is studio.dialog
        assert style == 1 | 2 | 4 | 8
        events.append(("dialog", message, title))
        return NS(SetYesNoCancelLabels=lambda *names: events.append(("labels", names)),
                  ShowModal=lambda: (events.append(("show",)), ids[choice])[1],
                  Destroy=lambda: events.append(("destroy",)))
    studio.wx = NS(MessageDialog=message_dialog, YES_NO=1, CANCEL=2, CANCEL_DEFAULT=4,
                   ICON_QUESTION=8, ID_YES=1, ID_NO=2)
    studio.save = lambda: (events.append(("save",)), save_result)[1]
    assert AudioStudioDialog._unsaved(studio) is expected
    assert events[1:4] == [("labels", captions), ("show",), ("destroy",)]
    assert events[4:] == ([("save",)] if choice == "yes" else [])


@pytest.mark.parametrize("failure_stage", ["labels", "modal"])
def test_unsaved_prompt_destroys_owned_dialog_on_exception(failure_stage):
    studio, events = harness("uk")
    studio.controller = NS(dirty=True)
    def stage(name):
        events.append((name,))
        if name == failure_stage:
            raise RuntimeError("controlled prompt failure")
    studio.wx = NS(MessageDialog=lambda *args: NS(
        SetYesNoCancelLabels=lambda *names: stage("labels"),
        ShowModal=lambda: stage("modal"), Destroy=lambda: events.append(("destroy",))),
        YES_NO=1, CANCEL=2, CANCEL_DEFAULT=4, ICON_QUESTION=8, ID_YES=1, ID_NO=2)
    with pytest.raises(RuntimeError, match="controlled prompt failure"):
        AudioStudioDialog._unsaved(studio)
    assert events[-1] == ("destroy",)


def test_native_plan_caption_precedes_readonly_edit_in_source():
    # Structural regression, not an actual MSAA/NVDA assertion.
    import ast
    import inspect
    import textwrap
    tree = ast.parse(textwrap.dedent(inspect.getsource(AudioStudioDialog.__init__)))
    required = [
        "plan_label = _studio_text(self, 'Production plan; exact roles, directions and local output')",
        'prod_layout.Add(wx.StaticText(production_page, label=plan_label), 0, wx.ALL, 5)',
        'self.plan_text = wx.TextCtrl(production_page, style=wx.TE_MULTILINE | wx.TE_READONLY)',
        'self.plan_text.SetName(plan_label)',
        'prod_layout.Add(self.plan_text, 1, wx.EXPAND | wx.ALL, 5)',
    ]
    signature = [ast.dump(ast.parse(item).body[0], include_attributes=False) for item in required]
    blocks = [node for node in ast.walk(tree) if hasattr(node, "body") and isinstance(node.body, list)]
    assert any([ast.dump(node, include_attributes=False) for node in block.body][i:i+len(signature)] == signature
               for block in blocks for i in range(len(block.body)-len(signature)+1))
    assert studio_text("uk", "Production plan; exact roles, directions and local output") == (
        "План виробництва; точні ролі, вказівки й локальний результат")
