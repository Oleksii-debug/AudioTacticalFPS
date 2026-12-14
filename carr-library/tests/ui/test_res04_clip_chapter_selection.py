"""Controlled wx event ordering with the real saved Studio consumer."""
import sys
import wave
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.ui.audio_clips import show_clip_editor
from carr_library.ui.audio_studio import StudioController


@pytest.fixture
def clip_peer(monkeypatch):
    pending = []

    class Control:
        def __init__(self, parent=None, *args, value='', choices=(), **kwargs):
            self.value, self.items = value, list(choices)
            self.selection = -1
            self.handlers = {}
            self.focused = False
            self.enabled = True

        def SetValue(self, value): self.value = value
        ChangeValue = SetValue
        def GetValue(self): return self.value
        def SetItems(self, items): self.items = list(items)
        def SetSelection(self, index): self.selection = index
        def GetSelection(self): return self.selection
        def SetFocus(self): self.focused = True
        def Enable(self, value): self.enabled = value
        def Bind(self, event, callback): self.handlers[event] = callback
        def SetName(self, value): pass
        def SetSizer(self, value): pass
        def SetScrollRate(self, *args): pass
        def FitInside(self): pass
        def SetEscapeId(self, value): pass

    class Dialog(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.live, self.result = False, None

        def ShowModal(self):
            self.live = True
            while pending:
                callback, args = pending.pop(0)
                callback(*args)
            assert self.result is not None
            return self.result

        def IsModal(self): return self.live
        IsShown = IsModal
        def EndModal(self, value): self.live, self.result = False, value
        def Destroy(self): self.live = False

    class Sizer:
        def __init__(self, *args, **kwargs): pass
        def Add(self, *args, **kwargs): pass
        def AddGrowableCol(self, *args): pass

    wx = SimpleNamespace(Dialog=Dialog, StaticText=Control, TextCtrl=Control,
        Choice=Control, Button=Control, ScrolledWindow=Control,
        BoxSizer=Sizer, FlexGridSizer=Sizer, ID_OK=1, ID_CANCEL=2,
        EVT_BUTTON='button', EVT_CHOICE='choice',
        CallAfter=lambda callback, *args: pending.append((callback, args)))
    for name in ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
        'EXPAND', 'ALL', 'VSCROLL', 'ALIGN_CENTER_VERTICAL', 'LEFT', 'RIGHT',
        'TE_READONLY', 'TE_MULTILINE', 'ALIGN_RIGHT'):
        setattr(wx, name, 0)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action', ['remove', 'edit'])
def test_clip_command_refuses_new_chapter_with_old_visible_clip_and_retries(
        clip_peer, tmp_path, language, action):
    wx = clip_peer
    parent = SimpleNamespace(ui_language=language)
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Two chapters')
    studio = StudioController(private_root=app.root)
    script = ('# First\n[clip first.wav id=one duration=.1 title=First]\n[duration 1]\n'
              '# Second\n[clip second.wav id=two duration=.1 title=Second]\n[duration 1]')
    studio.new(script, input_kind='script')
    studio.save_in_library()
    assets = studio.output_dir / 'assets'
    assets.mkdir(exist_ok=True)
    original_audio = {}
    for name, value in [('first.wav', 100), ('second.wav', 200)]:
        with wave.open(str(assets / name), 'wb') as stream:
            stream.setparams((1, 2, 8000, 1600, 'NONE', 'PCM'))
            stream.writeframes(value.to_bytes(2, 'little', signed=True) * 1600)
        original_audio[name] = (assets / name).read_bytes()
    committed = studio.project_path.read_bytes()
    observed = {}

    def stale(dialog, fields, buttons, status):
        assert fields['clip'].GetSelection() == 0
        assert fields['title'].GetValue() == 'First'
        # The native chapter control has changed, but its choice event has
        # not refreshed the old clip rows/fields yet.
        fields['scene'].SetSelection(1)
        buttons[action].handlers[wx.EVT_BUTTON](None)
        observed.update(live=dialog.IsShown(), status=status.GetValue(),
                        focus=status.focused, selection=fields['clip'].GetSelection(),
                        enabled=buttons[action].enabled)
        if dialog.IsShown():
            dialog.EndModal(wx.ID_CANCEL)

    rejected = show_clip_editor(parent, studio.plan(), selected_id='one', on_ready=stale)
    assert rejected is None and observed['live']
    assert observed['focus'] and observed['selection'] == -1 and not observed['enabled']
    assert observed['status'] == ('The selected chapter changed. Review its clips and try again.'
        if language == 'en' else 'Вибрана глава змінилася. Перевірте її кліпи й повторіть спробу.')
    assert studio.project_path.read_bytes() == committed and studio.script == script

    def ordinary(dialog, fields, buttons, status):
        assert fields['title'].GetValue() == 'Second'
        if action == 'edit':
            fields['title'].SetValue('Оновлено')
        buttons[action].handlers[wx.EVT_BUTTON](None)

    request = show_clip_editor(parent, studio.plan(), selected_id='two', on_ready=ordinary)
    assert request['clip_id'] == 'two' and request['scene_id'] == 'scene-000002'
    editor = studio.clip_editor(studio.clip_snapshot())
    studio.accept_clip_edit(studio.prepare_clip_edit(editor, request))
    studio.save()
    reopened = StudioController(private_root=app.root).open(studio.project_path)
    first, second = reopened.plan().scenes
    assert first.clips[0].id == 'one' and first.clips[0].title == 'First'
    if action == 'remove':
        assert second.clips == ()
    else:
        assert second.clips[0].id == 'two' and second.clips[0].title == 'Оновлено'
    assert all((assets / name).read_bytes() == data for name, data in original_audio.items())
