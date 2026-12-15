"""A durable background save must not replace feedback currently being read.

Real Studio projects/recovery files; a controlled status surface and chooser.
The separate Windows qualifier remains the native UIA/MSAA proof.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
from carr_library.ui.studio_labels import studio_text


class Status:
    def __init__(self):
        self.value = ''
        self.focused = False

    def ChangeValue(self, value):
        self.value = value

    def GetValue(self):
        return self.value

    def SetFocus(self):
        self.focused = True

    def HasFocus(self):
        return self.focused


def selected_voice_view(tmp_path, monkeypatch, locale, *, saved=True):
    private = tmp_path / 'library'
    private.mkdir()
    controller = StudioController(private_root=private)
    source = 'Перший голос лишається точним.'
    controller.new(source, source_id='authored:feedback')
    controller.configure(voice='local:default', language='uk-UA')
    if saved:
        controller.save(tmp_path / 'studio.json')
    view = AudioStudioDialog.__new__(AudioStudioDialog)
    view.controller = controller
    view.parent = SimpleNamespace(ui_language=locale)
    view.status = Status()
    view.dialog = SimpleNamespace(SetTitle=lambda text: None)
    view.script = object()
    view.voice_rows = [{'id': 'local:alternate', 'name': 'Alternate', 'languages': ('uk-UA',)}]
    view.closed = view.close_pending = view.busy = view._loading = view._script_dirty = False
    view.editing_dirty = False
    view._save_edit_generation = 0
    view._capture = lambda: None
    view._refresh_text = lambda: None
    selected = source.index('голос')
    monkeypatch.setattr('carr_library.ui.live_reading.selected_source_offsets',
                        lambda control, text: (selected, selected + len('голос')))
    # The successor language-review chooser may ask a second question. Select
    # the explicit inherited-language option without substituting assignment.
    monkeypatch.setattr('carr_library.ui.research_actions.NativeDialogs.choose',
                        lambda *args, **kwargs: 0)
    view.choose_span_voice()
    assert controller.span_voices is not None
    assert len(controller.span_voices.selections) == 1
    assert view.status.focused and view.editing_dirty
    return view


@pytest.mark.parametrize('locale', ('en', 'uk'))
@pytest.mark.parametrize('saved', (True, False))
def test_selected_voice_feedback_survives_real_autosave(tmp_path, monkeypatch, locale, saved):
    view = selected_voice_view(tmp_path, monkeypatch, locale, saved=saved)
    controller = view.controller
    expected_feedback = view.status.GetValue()
    expected_record = controller.span_voices
    original = controller.draft.to_dict()
    previous_saved = controller.project_path.read_bytes() if saved else None

    for _ in range(3):
        view.autosave()
        assert view.status.GetValue() == expected_feedback
        assert view.status.HasFocus()
        assert controller.span_voices == expected_record
        assert controller.draft.to_dict() == original

    reopened = StudioController(private_root=controller.private_root).open(controller.project_path)
    if saved:
        assert controller.project_path.read_bytes() == previous_saved
        assert reopened.span_voices is None
        reopened.recover()
    assert reopened.span_voices == expected_record
    assert reopened.draft.to_dict() == original


@pytest.mark.parametrize('locale', ('en', 'uk'))
def test_unfocused_status_reports_success_and_keeps_real_recovery(tmp_path, monkeypatch, locale):
    view = selected_voice_view(tmp_path, monkeypatch, locale)
    view.status.focused = False
    view.autosave()
    assert view.status.GetValue() == studio_text(
        locale, 'Recovery draft saved. Ctrl+S commits the project.')
    reopened = StudioController(private_root=view.controller.private_root).open(view.controller.project_path)
    reopened.recover()
    assert reopened.span_voices == view.controller.span_voices


@pytest.mark.parametrize('locale', ('en', 'uk'))
def test_focused_status_still_reports_actual_recovery_conflict(tmp_path, monkeypatch, locale):
    view = selected_voice_view(tmp_path, monkeypatch, locale)
    original_feedback = view.status.GetValue()
    recovery = Path(str(view.controller.project_path) + '.recovery.json')
    recovery.write_bytes(b'Independent recovery bytes; do not overwrite.')
    before = recovery.read_bytes()
    view.autosave()
    expected_prefix = studio_text(locale, 'Recovery draft was not saved: {error}', error='')
    assert view.status.GetValue().startswith(expected_prefix)
    assert view.status.GetValue() != original_feedback
    assert recovery.read_bytes() == before
    assert view.status.HasFocus()


@pytest.mark.parametrize('locale', ('en', 'uk'))
def test_focused_status_still_explains_unsaved_external_output(tmp_path, monkeypatch, locale):
    view = selected_voice_view(tmp_path, monkeypatch, locale, saved=False)
    output = tmp_path / 'external-audio'
    output.mkdir()
    view.controller.configure(output_dir=output)
    view.autosave()
    assert view.status.GetValue() == studio_text(
        locale, 'Use Save As to keep the draft for the selected standalone output folder.')
    assert view.controller.project_path is None
    assert view.controller.span_voices is not None
