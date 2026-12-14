"""Real executor, current controller and native-lifetime speech-preview contracts."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from queue import Empty, Queue
from threading import Event, get_ident
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from carr_library.reader.narration import NarrationStore, encode_project, new_project
from carr_library.reader.speech_normalization import SpeechOptions
from carr_library.ui.narration_editor import NarrationController
from carr_library.ui import speech_preparation as ui
from tests.spelling._fixtures import ReaderWorker, Sizer, Widget


class CheckBox(Widget):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, value=False, **kwargs)


def native(wx_dialog=Widget, dispatch=lambda action, *args: action(*args)):
    constants = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VSCROLL', 'VERTICAL', 'HORIZONTAL',
        'ALL', 'EXPAND', 'TE_READONLY', 'TE_MULTILINE', 'EVT_BUTTON', 'EVT_CLOSE',
        'EVT_CHOICE', 'EVT_CHECKBOX', 'ID_CANCEL', 'EVT_WINDOW_DESTROY')
    return SimpleNamespace(**{key: index + 1 for index, key in enumerate(constants)},
        Dialog=wx_dialog, ScrolledWindow=Widget, StaticText=Widget, TextCtrl=Widget,
        Choice=Widget, CheckBox=CheckBox, Button=Widget, BoxSizer=Sizer, CallAfter=dispatch)


def configure(view):
    view.mode.SetSelection(1)
    view.locale.SetSelection(2)
    view.expansions['numbers'].SetValue(True)
    view.expansions['units'].SetValue(True)
    view.on_change()


@pytest.fixture
def view(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    state = SimpleNamespace(document=NarrationController(NarrationStore(root),
        new_project('😀 retained\r\nCount 12 kg; 5.', title='Speech preparation fixture')),
        selection=(0, 0), authorized=True, applied=0, undone=0, save_failure=False)
    def guard():
        if not state.authorized:
            raise ValueError('The source authorization changed.')
    state.document.guard = guard
    def capture():
        return ui.capture_speech(state.document, state.selection)
    def apply(proposal):
        ui.apply_speech(state.document, proposal, capture())
        state.selection = (proposal.bounds[0], proposal.bounds[0] + len(proposal.result.text))
        state.applied += 1
        accepted = capture()
        if state.save_failure:
            return accepted, 'The change remains in this reading copy; recovery saving failed.'
        return accepted, state.document.autosave()
    def undo(applied):
        ui.undo_speech(state.document, applied, capture())
        state.selection = (0, 0)
        state.undone += 1
        return state.document.autosave()
    cancel = Event()
    worker = ReaderWorker(cancel)
    parent, wx = Widget(), native()
    dialog = ui.create_speech_preparation(parent, capture=capture, apply=apply, undo=undo,
        guard=guard, run=worker, cancel=cancel, wx_module=wx)
    result = SimpleNamespace(root=root, state=state, cancel=cancel, worker=worker, parent=parent,
        wx=wx, dialog=dialog, capture=capture, apply=apply, undo=undo, guard=guard)
    try:
        yield result
    finally:
        worker.close()
        dialog.Destroy()
        if not parent.destroyed:
            parent.Destroy()


def review(view):
    configure(view.dialog)
    view.dialog.on_preview()
    assert view.dialog.busy and not view.dialog.buttons['apply'].enabled
    view.worker.drain()
    assert view.dialog.proposal is not None and not view.dialog.busy
    assert view.dialog.buttons['apply'].enabled


def test_default_verbatim_preview_does_not_change_text_or_create_recovery(view):
    before = encode_project(view.state.document.project)
    view.dialog.on_preview()
    view.worker.drain()
    assert view.dialog.proposal and not view.dialog.proposal.result.changed
    assert not view.dialog.buttons['apply'].enabled
    view.dialog.on_apply()
    assert not view.state.applied and encode_project(view.state.document.project) == before
    assert not (view.root / 'narration-projects').exists()


def test_local_ukrainian_stress_previews_and_changes_only_the_selected_reading_copy(view, monkeypatch):
    from carr_library.reader import ukrainian_stress

    source = '😀 Назва\r\nПривіт, як справи?'
    document = view.state.document
    document.project = new_project(source, title='Stress preview fixture')
    document.pending_text = source
    start = source.index('Привіт')
    view.state.selection = (start, len(source))
    view.dialog.scope.SetSelection(1)
    monkeypatch.setattr(ui, 'choose_kx47_installation', lambda *args: view.root)

    def suggest(root, text, *, cancelled):
        assert root == view.root and text == 'Привіт, як справи?' and not cancelled()
        return 'Приві́т, як спра́ви?'

    monkeypatch.setattr(ukrainian_stress, 'suggest_ukrainian_stress', suggest)
    view.dialog.on_stress()
    view.worker.drain()
    assert view.dialog.after.value == 'Приві́т, як спра́ви?'
    assert document.pending_text == source
    view.dialog.on_apply()
    assert document.pending_text == source[:start] + 'Приві́т, як спра́ви?'
    assert document.project.original_text == source
    view.dialog.on_undo()
    assert document.pending_text == source



@pytest.mark.parametrize('change', ['selection', 'text', 'options', 'authorization', 'close'])
def test_retired_stress_picker_never_dispatches_old_passage(view, monkeypatch, change):
    configure(view.dialog)
    previous = encode_project(view.state.document.project)
    old_before = view.dialog.before.value
    submitted = []
    monkeypatch.setattr(view.dialog, 'begin', lambda *args: submitted.append(args))

    def choose(*args):
        if change == 'selection':
            view.state.selection = (1, 2)
        elif change == 'text':
            view.state.document.set_text('A newer explicit reading copy')
        elif change == 'options':
            view.dialog.locale.SetSelection(1)
            view.dialog.on_change()
        elif change == 'authorization':
            view.state.authorized = False
        else:
            view.dialog.on_close()
        return view.root

    monkeypatch.setattr(ui, 'choose_kx47_installation', choose)
    view.dialog.on_stress()
    assert submitted == []
    assert view.dialog.before.value == old_before
    assert not view.state.applied and view.dialog.proposal is None
    assert encode_project(view.state.document.project) == previous


def test_newer_preview_during_stress_picker_retains_its_own_display_and_worker(view, monkeypatch):
    configure(view.dialog)
    text = view.state.document.pending_text
    start = text.index('12 kg')
    view.worker.gate.clear()

    def choose(*args):
        view.state.selection = (start, start + len('12 kg'))
        view.dialog.scope.SetSelection(1)
        view.dialog.on_preview()
        return view.root

    monkeypatch.setattr(ui, 'choose_kx47_installation', choose)
    try:
        view.dialog.on_stress()
        assert view.dialog.busy
        assert view.dialog.before.value == '12 kg'
    finally:
        view.worker.gate.set()
    view.worker.drain()
    assert view.dialog.proposal is not None
    assert view.dialog.after.value == 'twelve kilograms'
    assert view.state.document.pending_text == text and not view.state.applied


def test_explicit_profile_and_selected_scope_apply_and_undo_current_history(view):
    source = view.state.document.pending_text
    start = source.index('12')
    view.state.selection = (start, start + len('12 kg'))
    view.dialog.scope.SetSelection(1)
    review(view)
    assert view.dialog.before.value == '12 kg'
    assert view.dialog.after.value == 'twelve kilograms'
    assert view.state.document.pending_text == source and not view.state.applied
    view.dialog.on_apply()
    assert view.state.document.pending_text == source[:start] + 'twelve kilograms' + source[start + 5:]
    assert view.state.document.project.original_text == source and view.state.applied == 1
    saved, _ = view.state.document.store.load(view.state.document.project.id, draft=True)
    assert saved.current_text == view.state.document.pending_text
    view.dialog.on_undo()
    assert view.state.document.pending_text == source and view.state.undone == 1
    assert len(view.state.document.project.revisions) == 2
    assert view.worker.worker_threads and all(thread != get_ident() for thread in view.worker.worker_threads)


@pytest.mark.parametrize('changed', ['text', 'selection', 'revision', 'options', 'authorization'])
def test_late_preview_never_exposes_a_stale_apply(view, changed):
    configure(view.dialog)
    view.worker.gate.clear()
    view.dialog.on_preview()
    if changed == 'text':
        view.state.document.set_text('An independent edit')
    elif changed == 'selection':
        view.state.selection = (1, 2)
    elif changed == 'revision':
        view.state.document.project = replace(view.state.document.project, title='Other title')
    elif changed == 'options':
        view.dialog.locale.SetSelection(1)
    else:
        view.state.authorized = False
    before = encode_project(view.state.document.project)
    view.worker.gate.set()
    view.worker.drain()
    assert view.dialog.proposal is None and not view.state.applied
    assert encode_project(view.state.document.project) == before


@pytest.mark.parametrize('changed', ['text', 'selection', 'revision', 'options', 'authorization'])
def test_current_identity_and_options_are_rechecked_at_apply(view, changed):
    review(view)
    if changed == 'text':
        view.state.document.set_text('Another explicit edit')
    elif changed == 'selection':
        view.state.selection = (0, 1)
    elif changed == 'revision':
        view.state.document.project = replace(view.state.document.project, title='Renamed')
    elif changed == 'options':
        view.dialog.expansions['numbers'].SetValue(False)
    else:
        view.state.authorized = False
    before = view.state.document.pending_text
    view.dialog.on_apply()
    assert not view.state.applied and view.state.document.pending_text == before


def test_recovery_failure_does_not_discard_an_accepted_reading_edit(view):
    review(view)
    view.state.save_failure = True
    view.dialog.on_apply()
    assert view.state.applied == 1 and view.dialog.applied is not None
    assert 'recovery saving failed' in view.dialog.status.value
    assert 'twelve kilograms' in view.state.document.pending_text
    view.dialog.on_undo()
    assert view.state.undone == 1


def test_unrelated_later_edit_cannot_be_undone_as_this_preparation(view):
    review(view)
    view.dialog.on_apply()
    view.state.document.apply('Independent revision', label='Separate explicit edit')
    view.dialog.on_undo()
    assert view.state.document.pending_text == 'Independent revision' and not view.state.undone


def test_locale_is_required_and_operation_rejection_or_cancel_has_no_edit(view):
    view.dialog.mode.SetSelection(1)
    view.dialog.on_preview()
    assert 'explicitly' in view.dialog.status.value and not view.dialog.busy
    configure(view.dialog)
    view.worker.reject = True
    view.dialog.on_preview()
    assert not view.dialog.busy and 'current reader operation' in view.dialog.status.value
    view.worker.reject = False
    view.worker.gate.clear()
    view.dialog.on_preview()
    view.dialog.on_cancel()
    view.worker.gate.set()
    view.worker.drain()
    assert view.dialog.proposal is None and not view.state.applied
    review(view)


@pytest.mark.parametrize('phase', ['pending', 'queued'])
@pytest.mark.parametrize('mode', ['child', 'parent'])
def test_real_worker_after_forced_destruction_never_touches_native_controls_or_text(view, phase, mode):
    configure(view.dialog)
    view.worker.gate.clear()
    view.dialog.on_preview()
    if phase == 'queued':
        view.worker.gate.set()
        view.worker.ready()
    if mode == 'child':
        view.dialog.Destroy()
    else:
        view.parent.Destroy()
    view.worker.gate.set()
    view.worker.drain()
    for method in ('on_preview', 'on_apply', 'on_undo', 'on_change', 'on_cancel', 'on_close', 'controls'):
        getattr(view.dialog, method)()
    assert not view.state.applied and view.dialog.Destroy() is False


def test_failed_native_construction_disposes_partial_controls(view):
    created = []
    original = Widget.__init__
    def observed(self, *args, **kwargs):
        original(self, *args, **kwargs)
        created.append(self)
    with patch.object(Widget, '__init__', observed):
        with pytest.raises(ValueError, match='revoked'):
            ui.create_speech_preparation(view.parent, capture=view.capture, apply=view.apply, undo=view.undo,
                guard=lambda: (_ for _ in ()).throw(ValueError('Source revoked')),
                run=view.worker, cancel=view.cancel, wx_module=view.wx)
    assert created and all(widget.destroyed for widget in created)


def test_close_veto_waits_for_actual_existing_session_worker_settlement(tmp_path, monkeypatch):
    callbacks, owner = Queue(), get_ident()
    started, release = Event(), Event()
    controller = NarrationController(NarrationStore(tmp_path), new_project('12 kg'))
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path), cancel_event=Event(), working=False, _closing=False)
    futures, captured = [], {}
    def dispatch(action, *args):
        callbacks.put((action, args))
    class Modal(Widget):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.modal = False
        def ShowModal(self):
            self.native()
            self.modal = True
            while self.modal:
                action, args = callbacks.get(timeout=10)
                action(*args)
            return 1
        def IsModal(self):
            self.native()
            return self.modal
        def EndModal(self, result):
            self.native()
            self.modal = False
    with ThreadPoolExecutor(max_workers=1) as executor:
        def run_job(title, operation, done, failed, **kwargs):
            assert get_ident() == owner and not frame.working
            frame.working = True
            future = executor.submit(operation)
            futures.append(future)
            def arrived(future):
                def settle():
                    frame.working = False
                    try:
                        done(future.result())
                    except Exception as exc:
                        failed(exc)
                dispatch(settle)
            future.add_done_callback(arrived)
            return True
        frame.run_job = run_job
        actual = ui.prepare_selection
        def held(*args, **kwargs):
            started.set()
            assert release.wait(5)
            return actual(*args, **kwargs)
        monkeypatch.setattr(ui, 'prepare_selection', held)
        def ready(dialog, session):
            captured.update(dialog=dialog, session=session)
            configure(dialog)
            dialog.on_preview()
            assert started.wait(3)
            veto = []
            dialog.on_close(SimpleNamespace(CanVeto=lambda: True, Veto=lambda: veto.append(True)))
            assert veto == [True] and dialog.alive and dialog.IsModal()
            assert session.busy and session.close_requested and not session.closed
            release.set()
        try:
            ui.show_speech_preparation(None, frame=frame, library_root=tmp_path,
                capture=lambda: ui.capture_speech(controller, (0, 0)),
                apply=lambda *_: pytest.fail('Close applied text'), undo=lambda *_: pytest.fail('Close undid text'),
                guard=lambda: None, wx_module=native(Modal, dispatch), on_ready=ready)
            assert captured['session'].closed and captured['dialog'].destroyed
            assert controller.pending_text == '12 kg'
        finally:
            release.set()
            for future in futures:
                future.result(timeout=5)
            while True:
                try:
                    action, args = callbacks.get_nowait()
                except Empty:
                    break
                action(*args)
    assert all(future.done() for future in futures) and not frame.working


def test_current_normalized_revision_and_undo_survive_complete_backup(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Fixture')
    store = NarrationStore(app.root)
    controller = NarrationController(store, new_project('Original 12 kg\r\n', title='Separate copy'))
    snapshot = ui.capture_speech(controller, (0, len(controller.pending_text)))
    proposal = ui.prepare_selection(snapshot, snapshot.selection,
        SpeechOptions(mode='speech', locale='en-US', numbers=True, units=True))
    ui.apply_speech(controller, proposal, snapshot)
    controller.save()
    before = encode_project(controller.project)
    digest = create_backup(app, tmp_path / 'backup')
    verify_backup(tmp_path / 'backup', digest)
    restored = restore_backup(tmp_path / 'backup', tmp_path / 'restored', digest)
    saved, pin = NarrationStore(restored).load(controller.project.id)
    assert encode_project(saved) == before
    reopened = NarrationController(NarrationStore(restored), saved, expected_digest=pin)
    applied = ui.capture_speech(reopened, (0, 0))
    ui.undo_speech(reopened, applied, applied)
    assert reopened.pending_text == 'Original 12 kg\r\n'
    assert reopened.project.original_text == 'Original 12 kg\r\n'


@pytest.mark.parametrize("locale", ["en", "uk"])
def test_res13_speech_preparation_names_choices_and_canonical_options(view, locale):
    view.parent.ui_language = locale
    dialog = ui.create_speech_preparation(
        view.parent, capture=view.capture, apply=view.apply, undo=view.undo,
        guard=view.guard, run=view.worker, cancel=view.cancel, wx_module=view.wx)
    try:
        labels = {
            "mode": ("Preparation mode", "Режим підготовки"),
            "locale": ("Speech language", "Мова озвучення"),
            "scope": ("Text scope", "Обсяг тексту"),
            "numbers": ("Read numbers as", "Читати числа як"),
            "decimal": ("Decimal marker", "Десятковий роздільник"),
            "date_format": ("Exact date format", "Точний формат дати"),
            "before": ("Exact selected source", "Точне виділене джерело"),
            "after": ("Proposed reading text", "Запропонований текст для читання"),
            "status": ("Speech preparation status", "Стан підготовки до озвучення"),
        }
        uk = locale == "uk"
        for key, names in labels.items():
            assert getattr(dialog, key).GetName() == names[uk]
        assert dialog.mode.focused
        assert dialog.locale.choices == (
            ["Виберіть мову", "Українська — uk-UA", "Англійська — en-US"]
            if uk else ["Choose a locale", "Ukrainian — uk-UA", "English — en-US"])
        assert dialog.mode.GetSelection() == 0
        assert dialog.options(dialog.form()) == SpeechOptions()
        for key, names in {
            "preview": ("Preview", "Переглянути"),
            "apply": ("Apply reviewed text", "Застосувати перевірений текст"),
            "undo": ("Undo last preparation", "Скасувати останню підготовку"),
            "cancel": ("Cancel preview", "Скасувати перегляд"),
            "close": ("Close", "Закрити"),
        }.items():
            assert dialog.buttons[key].GetName() == names[uk]
        for key, letter in {"mode": "M", "locale": "L", "scope": "S"}.items():
            control = getattr(dialog, key)
            siblings = control.parent.children
            previous = siblings[siblings.index(control) - 1]
            assert "&" + letter in previous.label.upper()
        for key, letter in {"preview": "P", "apply": "A", "undo": "U"}.items():
            assert "&" + letter in dialog.buttons[key].label.upper()
        configure(dialog)
        options = dialog.options(dialog.form())
        assert options.locale == "en-US" and options.numbers and options.units
        assert dialog.structures["headings"].GetSelection() == 0
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("locale", ["en", "uk"])
def test_res13_speech_preparation_localized_status_keeps_original_and_notices(view, locale):
    view.parent.ui_language = locale
    dialog = ui.create_speech_preparation(
        view.parent, capture=view.capture, apply=view.apply, undo=view.undo,
        guard=view.guard, run=view.worker, cancel=view.cancel, wx_module=view.wx)
    try:
        source = view.state.document.pending_text
        dialog.mode.SetSelection(1)
        dialog.on_preview()
        assert dialog.status.value == (
            "Явно виберіть українську або англійську; резервна мова не вибирається."
            if locale == "uk" else
            "Choose Ukrainian or English explicitly; no fallback language is selected.")
        configure(dialog)
        dialog.on_preview()
        view.worker.drain()
        assert dialog.before.value == source
        assert dialog.proposal is not None
        assert "twelve kilograms" in dialog.after.value
        assert dialog.status.value.startswith(
            "Змін, прив’язаних до джерела:" if locale == "uk"
            else str(len(dialog.proposal.result.edits)) + " source-bound changes.")
        assert dialog.status.value.endswith("\n".join(dialog.proposal.result.notices))
        assert view.state.document.pending_text == source
        dialog.on_apply()
        assert view.state.document.project.original_text == source
        assert dialog.status.value.startswith(
            "Перевірений текст озвучення застосовано" if locale == "uk"
            else "Reviewed speech text applied")
        dialog.on_undo()
        assert view.state.document.pending_text == source
        assert dialog.status.value.startswith(
            "Попередній текст для читання відновлено." if locale == "uk"
            else "Earlier reading text restored.")
        raw = "External diagnostic {X}& 😀"
        dialog.report(raw)
        assert dialog.status.value == raw
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("locale", ["en", "uk"])
@pytest.mark.parametrize("accepted", [False, True])
def test_res13_kx47_directory_picker_language_and_path(locale, accepted):
    events = []
    raw = "Локальний {KX}&"
    def picker(parent, title, **kwargs):
        events.append((title, kwargs))
        return SimpleNamespace(
            ShowModal=lambda: int(accepted), GetPath=lambda: raw,
            Destroy=lambda: events.append(("destroy",)))
    wx = SimpleNamespace(DirDialog=picker, DD_DIR_MUST_EXIST=4, ID_OK=1)
    result = ui.choose_kx47_installation(SimpleNamespace(ui_language=locale), wx)
    from pathlib import Path
    assert result == (Path(raw) if accepted else None)
    assert events == [
        ("Виберіть наявну локальну інсталяцію KX-47" if locale == "uk"
         else "Choose the existing local KX-47 installation", {"style": 4}),
        ("destroy",),
    ]


@pytest.mark.parametrize("locale", ["en", "uk"])
def test_res13_speech_preparation_cancel_status_and_no_edit(view, locale):
    view.parent.ui_language = locale
    dialog = ui.create_speech_preparation(
        view.parent, capture=view.capture, apply=view.apply, undo=view.undo,
        guard=view.guard, run=view.worker, cancel=view.cancel, wx_module=view.wx)
    try:
        source = view.state.document.pending_text
        configure(dialog)
        view.worker.gate.clear()
        dialog.on_preview()
        dialog.on_cancel()
        assert dialog.status.value == (
            "Скасування перегляду; очікуємо завершення поточного процесу."
            if locale == "uk" else
            "Cancelling preview; waiting for the existing worker to settle.")
        view.worker.gate.set()
        view.worker.drain()
        assert dialog.proposal is None
        assert not dialog.buttons["apply"].enabled
        assert source == view.state.document.pending_text and not view.state.applied
    finally:
        view.worker.gate.set()
        dialog.Destroy()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_res13_speech_wrong_library_preflight_is_localized(language, tmp_path):
    parent = SimpleNamespace(ui_language=language)
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path / 'other'))
    def unexpected(*args):
        pytest.fail('Wrong library must not invoke a host callback or native control.')
    with pytest.raises(ValueError) as error:
        ui.show_speech_preparation(parent, frame=frame, library_root=tmp_path / 'expected',
            capture=unexpected, apply=unexpected, undo=unexpected, guard=unexpected, wx_module=object())
    assert str(error.value) == ('Копія для читання належить іншій вибраній бібліотеці.'
        if language == 'uk' else 'The reading copy belongs to a different selected library.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_res13_speech_missing_frame_preflight_is_localized(language, tmp_path, monkeypatch):
    from carr_library.ui import spellcheck_dialog
    def reject(*args):
        raise ValueError('no active frame')
    monkeypatch.setattr(spellcheck_dialog, 'spelling_frame', reject)
    with pytest.raises(ValueError) as error:
        ui.reading_frame(SimpleNamespace(ui_language=language), tmp_path)
    assert str(error.value) == ('Відкрийте підготовку до озвучення з поточного вікна читання бібліотеки.'
        if language == 'uk' else 'Open speech preparation from the current library reading window.')


@pytest.mark.parametrize('phase', ['reviewed', 'applied', 'worker'])
@pytest.mark.parametrize('fault', ['query', 'dismiss'])
def test_speech_close_native_failure_retries_without_reading_mutation(tmp_path, monkeypatch, phase, fault):
    """Use the real session, executor, saved project and controlled native close fault."""
    callbacks, owner = Queue(), get_ident()
    started, release = Event(), Event()
    source = '😀 retained\r\nCount 12 kg; 5.'
    controller = NarrationController(NarrationStore(tmp_path), new_project(source))
    controller.save()
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path), cancel_event=Event(), working=False, _closing=False)
    futures, captured, attempts, dismissals, nested_veto = [], {}, [], [], []
    primary = RuntimeError('Native speech close failed')

    def dispatch(action, *args):
        callbacks.put((action, args))

    def capture():
        return ui.capture_speech(controller, (0, 0))

    def apply(proposal):
        ui.apply_speech(controller, proposal, capture())
        controller.save()
        return capture(), ''

    def undo(applied):
        ui.undo_speech(controller, applied, capture())
        controller.save()
        return ''

    def close_event(veto):
        return SimpleNamespace(CanVeto=lambda: True, Veto=lambda: veto.append(True))

    class Modal(Widget):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.modal = False

        def ShowModal(self):
            self.native()
            self.modal = True
            while self.modal:
                action, args = callbacks.get(timeout=10)
                action(*args)
            return 1

        def IsModal(self):
            self.native()
            attempts.append(True)
            if fault == 'query' and len(attempts) == 1:
                raise primary
            return self.modal

        def EndModal(self, result):
            self.native()
            dismissals.append(result)
            if fault == 'dismiss' and len(dismissals) == 1:
                self.on_close(close_event(nested_veto))
                raise primary
            self.modal = False

    def pump_until(predicate):
        while not predicate():
            action, args = callbacks.get(timeout=10)
            action(*args)

    with ThreadPoolExecutor(max_workers=1) as executor:
        def run_job(title, operation, done, failed, **kwargs):
            assert get_ident() == owner and not frame.working
            frame.working = True
            future = executor.submit(operation)
            futures.append(future)
            def arrived(future):
                def settle():
                    frame.working = False
                    try:
                        done(future.result())
                    except Exception as exc:
                        failed(exc)
                dispatch(settle)
            future.add_done_callback(arrived)
            return True
        frame.run_job = run_job
        if phase == 'worker':
            actual = ui.prepare_selection
            def held(*args, **kwargs):
                started.set()
                assert release.wait(5)
                return actual(*args, **kwargs)
            monkeypatch.setattr(ui, 'prepare_selection', held)

        def ready(dialog, session):
            captured.update(dialog=dialog, session=session)
            configure(dialog)
            dialog.on_preview()
            if phase == 'worker':
                assert started.wait(3)
            else:
                pump_until(lambda: not dialog.busy)
                assert dialog.proposal is not None and dialog.proposal.result.changed
                if phase == 'applied':
                    dialog.on_apply()
                    assert dialog.applied is not None and 'twelve kilograms' in controller.pending_text
            before = encode_project(controller.project)
            pin = controller.saved_digest
            veto = []
            dialog.on_close(close_event(veto))
            assert veto == [True]
            if phase == 'worker':
                assert session.busy and not session.closed
                release.set()
                pump_until(lambda: session.closed)
            assert session.closed and dialog.alive and dialog.modal and dialog.close_requested
            assert attempts == [True], 'The first failed dismissal must not be retried implicitly.'
            assert dialog.status.value == str(primary)
            assert dialog.buttons['close'].enabled
            assert all(not button.enabled for key, button in dialog.buttons.items() if key != 'close')
            assert session.cancel.is_set()
            if fault == 'dismiss':
                assert nested_veto == [True]
            dialog.on_apply()
            dialog.on_undo()
            dialog.on_preview()
            dialog.on_stress()
            assert len(futures) == 1
            assert encode_project(controller.project) == before and controller.saved_digest == pin
            saved, digest = controller.store.load(controller.project.id)
            assert encode_project(saved) == before and digest == pin
            assert saved.original_text == source
            retry_veto = []
            dialog.on_close(close_event(retry_veto))
            assert retry_veto == [] and not dialog.modal and not dialog.alive
            assert len(attempts) == 2
            assert len(dismissals) == (2 if fault == 'dismiss' else 1)
            captured.update(before=before, pin=pin)

        try:
            ui.show_speech_preparation(None, frame=frame, library_root=tmp_path,
                capture=capture, apply=apply, undo=undo, guard=lambda: None,
                wx_module=native(Modal, dispatch), on_ready=ready)
            assert captured['session'].closed and captured['dialog'].destroyed
            saved, pin = controller.store.load(controller.project.id)
            reopened = NarrationController(controller.store, saved, expected_digest=pin)
            assert encode_project(reopened.project) == captured['before']
            assert reopened.saved_digest == captured['pin'] and not reopened.dirty
            assert reopened.project.original_text == source
        finally:
            release.set()
            for future in futures:
                future.result(timeout=5)
            while True:
                try:
                    action, args = callbacks.get_nowait()
                except Empty:
                    break
                action(*args)
    assert all(future.done() for future in futures) and not frame.working
