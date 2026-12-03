"""Selection intent, worker settlement and current-window guards."""
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio.local_runtime import RuntimeSelection, SelectionSnapshot
from carr_library.audio import runtime
from carr_library.ui import local_audio_settings as ui
from carr_library.ui.transcription_dialog import TranscriptionSession
from tests.ui.test_transcription_dialog import Control, Frame


def selection(tmp_path):
    return RuntimeSelection(str(tmp_path / 'Prepared audio ü & local/runtime'), 'b' * 64,
                            runtime.FFMPEG_ARCHIVE_SHA256, runtime.FFMPEG_SOURCE_COMMIT)


def view_fixture(tmp_path, *, language='en', snapshot=None):
    frame, queue = Frame(tmp_path), deque()
    frame.ui_language = language
    view = object.__new__(ui.LocalAudioSettingsDialog)
    view.frame, view.dialog, view._projecting = frame, object(), False
    view._translate = ui.dialog_translator(frame, ui._UK)
    view.snapshot = snapshot or SelectionSnapshot(None, None)
    view.reviewed = None
    view.store = SimpleNamespace(snapshot=Mock(return_value=view.snapshot),
        inspect=Mock(return_value=selection(tmp_path)), activate=Mock(), forget=Mock())
    view.wx = SimpleNamespace(CallAfter=lambda function, *args: queue.append((function, args)))
    view.details, view.status = Control(''), Control('')
    view.buttons = {key: Control() for key in ('choose', 'save', 'review', 'forget', 'stop', 'close')}
    view.session = TranscriptionSession(frame, dispatch=view.wx.CallAfter,
        changed=view.controls, report=view.report, close=Mock())
    view.controls()
    def finish():
        frame.finish()
        while queue:
            function, args = queue.popleft()
            function(*args)
    return view, finish


def confirmation(view, *, yes=True, during=lambda: None):
    view.wx.YES_NO, view.wx.NO_DEFAULT, view.wx.ICON_QUESTION, view.wx.ID_YES = 1, 2, 4, 10
    box = SimpleNamespace(Destroy=Mock())
    def shown():
        during()
        return view.wx.ID_YES if yes else 0
    box.ShowModal = shown
    view.wx.MessageDialog = Mock(return_value=box)
    return box


def test_component_review_runs_on_worker_and_requires_explicit_save(tmp_path):
    view, finish = view_fixture(tmp_path)
    root = tmp_path / 'runtime'
    view._inspect(root)
    view.store.inspect.assert_not_called()
    assert view.session.busy and not view.buttons['save'].enabled
    finish()
    view.store.inspect.assert_called_once_with(root, cancelled=view.session.stopped)
    assert view.reviewed == selection(tmp_path) and view.buttons['save'].enabled
    view.store.activate.assert_not_called()
    assert 'Nothing has been executed' in view.status.value


def test_save_forwards_exact_review_and_prior_preference_digest(tmp_path):
    snapshot = SelectionSnapshot(None, 'a' * 64)
    view, finish = view_fixture(tmp_path, snapshot=snapshot)
    reviewed = selection(tmp_path)
    view.reviewed = reviewed
    view.save()
    view.store.activate.assert_not_called()
    finish()
    view.store.activate.assert_called_once_with(reviewed, expected_sha256='a' * 64,
                                               cancelled=view.session.stopped)
    assert view.reviewed is None and 'without command-line settings' in view.status.value


def test_changed_component_failure_does_not_report_saved_or_discard_review(tmp_path):
    view, finish = view_fixture(tmp_path)
    reviewed = selection(tmp_path)
    view.reviewed = reviewed
    view.store.activate.side_effect = ValueError('The selected audio runtime manifest changed; review the local component again.')
    view.save()
    finish()
    assert view.reviewed is reviewed and 'changed' in view.status.value
    assert not view.status.value.startswith('Saved.')


def test_close_waits_for_cancelled_inventory_verification(tmp_path):
    view, finish = view_fixture(tmp_path)
    def inspect(path, *, cancelled):
        assert cancelled()
        raise InterruptedError('Local audio verification cancelled.')
    view.store.inspect.side_effect = inspect
    view._inspect(tmp_path / 'runtime')
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    view.close(event)
    event.Veto.assert_called_once()
    assert view.session.busy and not view.session.closed
    finish()
    assert view.session.closed and not view.session.busy
    assert view.reviewed is None
    view.store.activate.assert_not_called()


@pytest.mark.parametrize('yes', [False, True])
def test_forget_is_explicit_and_never_deletes_runtime_files(tmp_path, yes):
    snapshot = SelectionSnapshot(selection(tmp_path), 'a' * 64)
    view, finish = view_fixture(tmp_path, snapshot=snapshot)
    box = confirmation(view, yes=yes)
    view.forget()
    box.Destroy.assert_called_once()
    if not yes:
        assert not view.session.busy
        view.store.forget.assert_not_called()
    else:
        view.store.forget.assert_not_called()
        finish()
        view.store.forget.assert_called_once_with(expected_sha256='a' * 64,
                                                 cancelled=view.session.stopped)
        assert 'prepared files remain' in view.status.value
    assert view.wx.MessageDialog.call_args.args[-1] & view.wx.NO_DEFAULT


def test_forget_confirmation_from_changed_selection_is_inert(tmp_path):
    view, finish = view_fixture(tmp_path, snapshot=SelectionSnapshot(selection(tmp_path), 'a' * 64))
    confirmation(view, during=lambda: setattr(view, 'snapshot', SelectionSnapshot(None, 'c' * 64)))
    view.forget()
    assert not view.session.busy
    view.store.forget.assert_not_called()


def test_picker_return_after_library_change_cannot_start_review(tmp_path):
    view, finish = view_fixture(tmp_path)
    view.wx.ID_OK, view.wx.FD_OPEN, view.wx.FD_FILE_MUST_EXIST = 1, 2, 4
    picker = SimpleNamespace(GetPath=Mock(return_value=str(tmp_path / 'runtime/ffmpeg.exe')), Destroy=Mock())
    def shown():
        view.frame.library = SimpleNamespace(root=tmp_path / 'another library')
        return view.wx.ID_OK
    picker.ShowModal = shown
    view.wx.FileDialog = Mock(return_value=picker)
    view.choose()
    assert not view.session.busy
    picker.GetPath.assert_not_called()
    view.store.inspect.assert_not_called()


def test_invalid_saved_settings_can_be_explicitly_forgotten(tmp_path):
    error = 'The saved local audio selection needs review. Open Local engine profiles, Local audio component to review or forget the saved selection.'
    view, finish = view_fixture(tmp_path, language='uk', snapshot=SelectionSnapshot(None, 'd' * 64, error))
    view.refresh()
    assert view.buttons['forget'].enabled and not view.buttons['review'].enabled
    assert 'потребує перевірки' in view.status.value


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_localized_presentation_preserves_literal_selected_path(tmp_path, language):
    view, finish = view_fixture(tmp_path, language=language)
    selected = selection(tmp_path)
    view._reviewed(selected, view.snapshot)
    assert str(Path(selected.directory) / 'ffmpeg.exe') in view.details.value
    assert selected.manifest_sha256 in view.details.value
    if language == 'uk':
        assert 'Нічого не запускалося' in view.status.value


def test_engine_settings_entry_uses_same_owner_and_is_disabled_during_work(tmp_path, monkeypatch):
    from tests.ui.test_engine_settings import view_fixture as engines_view
    view, finish = engines_view(tmp_path)
    view.dialog = object()
    show = Mock()
    monkeypatch.setattr(ui, 'show_local_audio_settings', show)
    view.session.submit('Verifying', lambda: (), Mock(), kind='review')
    assert not view.buttons['audio'].enabled
    view.audio()
    show.assert_not_called()
    finish()
    view.audio()
    show.assert_called_once_with(view.frame, parent=view.dialog)
    view.frame.library = SimpleNamespace(root=tmp_path / 'replacement')
    view.audio()
    assert show.call_count == 1
