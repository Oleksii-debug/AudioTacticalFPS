"""Background recovery must leave a focused Studio announcement readable."""
from types import SimpleNamespace

import pytest

from carr_library.ui.audio_studio import AudioStudioDialog, StudioController


class Status:
    def __init__(self, focused, message):
        self.focused = focused
        self.value = message
        self.writes = []

    def HasFocus(self):
        return self.focused

    def GetValue(self):
        return self.value

    def ChangeValue(self, text):
        self.value = text
        self.writes.append(text)


def editor(tmp_path, language, focused):
    studio = AudioStudioDialog.__new__(AudioStudioDialog)
    studio.parent = SimpleNamespace(ui_language=language)
    studio.closed = studio.busy = False
    studio.editing_dirty = True
    studio._capture = lambda: None  # The edit has already reached the controller.
    studio.controller = StudioController(private_root=tmp_path / 'private')
    studio.controller.new('Original text')
    studio.controller.save(tmp_path / 'project.json')
    studio.controller.edit_script('Чернетка для відновлення')
    message = ('Призначення голосу виділеного тексту видалено. Збережіть проєкт.'
               if language == 'uk' else 'Selected-text voice assignment removed. Save the project.')
    studio.status = Status(focused, message)
    return studio


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_background_recovery_preserves_focused_feedback_and_the_real_draft(tmp_path, language):
    studio = editor(tmp_path, language, True)
    project = studio.controller.project_path
    original = project.read_bytes()
    for _ in range(2):
        studio.autosave()
    assert project.read_bytes() == original
    assert studio.controller.dirty
    restored = StudioController(private_root=studio.controller.private_root).open(project)
    restored.recover()
    assert restored.script == 'Чернетка для відновлення'
    # Even rewriting the same value can reset the selection or reading cursor.
    assert studio.status.writes == []
    studio.status.focused = False
    studio.autosave()
    assert studio.status.writes == [
        'Чернетку відновлення збережено. Ctrl+S зберігає проєкт.' if language == 'uk'
        else 'Recovery draft saved. Ctrl+S commits the project.']


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('focused', [False, True])
def test_recovery_failure_and_successful_retry_remain_visible(tmp_path, language, focused):
    studio = editor(tmp_path, language, focused)
    project = studio.controller.project_path
    original = project.read_bytes()
    project.write_bytes(b'other revision')
    studio.autosave()
    assert studio.status.GetValue().startswith('Чернетку відновлення не збережено:'
                                               if language == 'uk' else 'Recovery draft was not saved:')
    assert project.read_bytes() == b'other revision'
    project.write_bytes(original)
    studio.autosave()
    assert studio.status.GetValue() == (
        'Чернетку відновлення збережено. Ctrl+S зберігає проєкт.' if language == 'uk'
        else 'Recovery draft saved. Ctrl+S commits the project.')
    assert studio.controller.dirty and project.read_bytes() == original


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_focused_empty_status_announces_successful_recovery(tmp_path, language):
    studio = editor(tmp_path, language, True)
    studio.status.value = ''
    studio.autosave()
    assert len(studio.status.writes) == 1
    assert studio.status.GetValue() == (
        'Чернетку відновлення збережено. Ctrl+S зберігає проєкт.' if language == 'uk'
        else 'Recovery draft saved. Ctrl+S commits the project.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_first_managed_autosave_preserves_focused_feedback(tmp_path, language):
    studio = editor(tmp_path, language, True)
    # The ordinary desktop opens an existing private library before managed save.
    # Keep the real writer guard; initialize the same directory in this fixture.
    studio.controller.private_root.mkdir()
    studio.controller.new('Original unsaved text')
    studio.controller.edit_script('Чернетка для відновлення')
    studio._refresh_text = lambda: None  # Only the native control refresh is simulated.
    assert studio.controller.project_path is None
    studio.autosave()
    assert studio.controller.project_path is not None, studio.status.GetValue()
    assert studio.controller.project_path.is_file()
    assert studio.status.writes == []
    restored = StudioController(private_root=studio.controller.private_root).open(
        studio.controller.project_path)
    assert restored.script == 'Чернетка для відновлення'
