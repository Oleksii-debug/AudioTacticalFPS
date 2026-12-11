"""Background saves retain the status being read; actual project I/O is exercised.

Only native controls/focus use a declared headless seam. The ordinary Studio
controller, project save, recovery draft and independent reopen remain real.
Windows UIA/MSAA/NVDA acceptance belongs to the existing native Studio probe.
"""
from types import SimpleNamespace

import pytest

from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
from carr_library.ui.studio_labels import studio_text


class Control:
    def __init__(self, value='', selection=-1):
        self.value, self.selection = value, selection
        self.focused = False
        self.changes = []

    def GetValue(self):
        return self.value

    def ChangeValue(self, value):
        self.value = value
        self.changes.append(value)

    def GetSelection(self):
        return self.selection

    def SetSelection(self, selection):
        self.selection = selection

    def SetFocus(self):
        self.focused = True

    def HasFocus(self):
        return self.focused


def make_studio(tmp_path, locale, kind):
    library = tmp_path / 'library'
    library.mkdir()
    controller = StudioController(private_root=library)
    controller.new('Original selected word.\nНезмінне джерело.', title='Autosave source')
    controller.configure(voice='test:default', language='en')
    base = None
    if kind == 'recovery':
        path = controller.save(tmp_path / 'project.json')
        base = path.read_bytes()
    start = controller.script.index('selected')
    controller.assign_span_voice(start, start + len('selected'), 'test:alternate')

    view = AudioStudioDialog.__new__(AudioStudioDialog)
    view.controller = controller
    view.parent = SimpleNamespace(ui_language=locale)
    view.dialog = SimpleNamespace(SetTitle=lambda value: None)
    view.wx = SimpleNamespace(NOT_FOUND=-1)
    view.busy = view.closed = view._loading = view._script_dirty = False
    view.editing_dirty = True
    view.title = Control(controller.title)
    view.language = Control(controller.language)
    view.script = Control(controller.script)
    view.output = Control()
    view.differences = Control()
    view.input_kind = Control(selection=0)
    view.voice = Control(selection=0)
    view.voice_rows = [{'id': controller.voice}]
    view.status = Control()
    queue_events = []
    view.queue_state = SimpleNamespace(autosave=lambda: queue_events.append('autosave'),
                                      bind=lambda: queue_events.append('bind'))
    confirmation = studio_text(locale, 'Selected-text voice assigned. Save the project to retain it.')
    view._message(confirmation, focus=True)
    return view, base, confirmation, queue_events


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('kind', ['library', 'recovery'])
@pytest.mark.parametrize('focused', [True, False])
def test_autosave_persists_actual_selected_voice_without_replacing_focused_confirmation(
        tmp_path, locale, kind, focused):
    view, base, confirmation, queue_events = make_studio(tmp_path, locale, kind)
    view.status.focused = focused
    before = view.controller.draft.to_dict()
    spans = view.controller.span_voices.to_dict()
    view.autosave()

    path = view.controller.project_path
    assert path is not None and path.is_file(), 'Autosave must still persist the project.'
    reopened = StudioController(private_root=view.controller.private_root).open(path)
    if kind == 'recovery':
        assert path.read_bytes() == base, 'Background recovery must not commit the saved project.'
        assert path.with_name(path.name + '.recovery.json').is_file()
        reopened.recover()
        assert view.controller.dirty and view.editing_dirty
        success = 'Recovery draft saved. Ctrl+S commits the project.'
        assert queue_events == ['autosave']
    else:
        assert not view.controller.dirty and not view.editing_dirty
        success = 'New audio project saved in the library, including its current draft.'
        assert queue_events == ['autosave', 'bind']
    assert reopened.draft.to_dict() == before
    assert reopened.span_voices.to_dict() == spans
    assert (reopened.voice, reopened.language) == ('test:default', 'en')
    assert view.status.GetValue() == (confirmation if focused else studio_text(locale, success))
    assert view.status.changes == ([confirmation] if focused else
                                   [confirmation, studio_text(locale, success)])
    assert view.status.HasFocus() is focused, 'Background success must not move keyboard focus.'


@pytest.mark.parametrize('locale', ['en', 'uk'])
def test_repeated_recovery_retains_focused_status_then_reports_success_after_focus_leaves(tmp_path, locale):
    view, base, confirmation, queue_events = make_studio(tmp_path, locale, 'recovery')
    for _ in range(2):
        view.autosave()
        assert view.status.GetValue() == confirmation
    assert view.status.changes == [confirmation]
    assert view.controller.project_path.read_bytes() == base
    reopened = StudioController(private_root=view.controller.private_root).open(view.controller.project_path)
    reopened.recover()
    assert reopened.span_voices.to_dict() == view.controller.span_voices.to_dict()
    view.status.focused = False
    view.autosave()
    assert view.status.GetValue() == studio_text(locale, 'Recovery draft saved. Ctrl+S commits the project.')
    assert queue_events == ['autosave'] * 3


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('kind', ['library', 'recovery'])
def test_real_autosave_failure_replaces_focused_status_without_replacing_conflicting_bytes(
        tmp_path, locale, kind):
    view, _, confirmation, queue_events = make_studio(tmp_path, locale, kind)
    conflict = (view.controller.private_root / 'audio-projects' if kind == 'library'
                else view.controller.project_path)
    conflicting_bytes = b'Unrelated external content must remain unchanged.'
    conflict.write_bytes(conflicting_bytes)
    before = view.controller.to_dict()
    view.autosave()
    assert view.status.GetValue() != confirmation
    assert view.status.GetValue().startswith(
        'Recovery draft was not saved: ' if locale == 'en' else 'Чернетку відновлення не збережено: ')
    assert len(view.status.changes) == 2 and view.status.HasFocus()
    assert conflict.read_bytes() == conflicting_bytes
    assert view.controller.to_dict() == before
    assert view.controller.dirty and view.editing_dirty
    assert queue_events == ['autosave']
    if kind == 'library':
        assert view.controller.project_path is None and view.controller.output_dir is None
    else:
        assert not conflict.with_name(conflict.name + '.recovery.json').exists()


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('focused', [True, False])
def test_standalone_save_as_warning_remains_visible_with_or_without_status_focus(tmp_path, locale, focused):
    view, _, confirmation, queue_events = make_studio(tmp_path, locale, 'library')
    output = tmp_path / 'external-audio'
    output.mkdir()
    view.output.ChangeValue(str(output))
    view.status.focused = focused
    view.autosave()
    warning = studio_text(locale, 'Use Save As to keep the draft for the selected standalone output folder.')
    assert view.status.changes == [confirmation, warning]
    assert view.status.HasFocus() is focused
    assert view.controller.project_path is None and view.controller.output_dir == output
    assert view.controller.dirty and view.editing_dirty
    assert not (view.controller.private_root / 'audio-projects').exists()
    assert not list(output.iterdir())
    assert queue_events == ['autosave']
