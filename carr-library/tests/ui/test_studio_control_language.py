"""Programmatic control contracts; physical keyboard and NVDA are separate."""
from pathlib import Path
from types import SimpleNamespace
import threading

import pytest
from carr_library.ui.audio_studio import AudioStudioDialog


class Control:
    def __init__(self, parent=None, *, label=None, value=None):
        self.label, self.value, self.name = label, value, None
        self.items, self.selection, self.binding = [], -1, None

    def SetName(self, value): self.name = value
    def SetLabel(self, value): self.label = value
    def SetItems(self, value):
        self.items, self.selection = list(value), -1
    def GetItems(self): return list(self.items)
    def SetSelection(self, value): self.selection = value
    def GetSelection(self): return self.selection
    def Bind(self, event, handler): self.binding = (event, handler)


def studio(language):
    obj = AudioStudioDialog.__new__(AudioStudioDialog)
    obj.parent = SimpleNamespace(ui_language=language)
    obj.controls = []
    obj.wx = SimpleNamespace(StaticText=Control, TextCtrl=Control, Button=Control,
        LEFT=1, RIGHT=2, TOP=4, EXPAND=8, ALL=16, EVT_BUTTON='button')
    obj.messages = []
    obj._message = lambda text, **kw: obj.messages.append((text, kw))
    obj.cancelled = threading.Event()
    return obj


@pytest.mark.parametrize('language', ['uk','en','unknown'])
def test_control_labels_and_user_values(language):
    obj = studio(language)
    added = []
    layout = SimpleNamespace(Add=lambda item,*args:added.append(item))
    value = 'Project title {оригінал}'
    text = obj._text(None, layout, 'Project title', value)
    handler = lambda event: None
    button = obj._button(None, layout, 'Generate local audio...', handler)
    cancel = obj._button(None, layout, 'Cancel studio operation', handler, busy_safe=True)
    assert text.value == value and added[0].label == text.name
    assert text.name == ('Назва проєкту' if language=='uk' else 'Project title')
    assert button.label == button.name == ('Згенерувати локальне аудіо...' if language=='uk' else 'Generate local audio...')
    assert cancel.label == cancel.name == ('Скасувати операцію студії' if language=='uk' else 'Cancel studio operation')
    assert obj.controls == [text,button] and button.binding == ('button',handler)


@pytest.mark.parametrize('language', ['uk','en'])
def test_pause_cancel_caption_and_state(language):
    obj=studio(language)
    obj.busy=True
    obj._active_render_pause=threading.Event()
    obj.pause_render_button=Control()
    obj.toggle_render_pause()
    assert obj._active_render_pause.is_set()
    assert obj.pause_render_button.label == obj.pause_render_button.name == ('Продовжити виробництво' if language=='uk' else 'Continue production')
    obj.toggle_render_pause()
    assert not obj._active_render_pause.is_set()
    assert obj.pause_render_button.label == obj.pause_render_button.name == ('Призупинити виробництво' if language=='uk' else 'Pause production')
    seen=[]
    obj.operation_progress=SimpleNamespace(request_cancel=lambda:seen.append(True))
    obj.cancel()
    assert obj.cancelled.is_set() and seen==[True] and obj.messages[-1][1]=={'focus':True}
    assert obj.messages[-1][0].startswith('Запитано скасування.' if language=='uk' else 'Cancellation requested.')
    obj.toggle_render_pause()
    assert not obj._active_render_pause.is_set()


@pytest.mark.parametrize('language', ['uk','en'])
def test_device_names_and_segment_identity(monkeypatch, language):
    from carr_library.audio import playback
    obj=studio(language)
    obj.playback_device=Control()
    device='Output {реальний пристрій}'
    monkeypatch.setattr(playback,'playback_capabilities',lambda:{'devices':[{'id':7,'name':device}],'available':True})
    obj.reload_playback_devices()
    assert obj.playback_device_ids == [None,7] and obj.playback_device.selection == 0
    assert obj.playback_device.items == (['Типовий пристрій Windows','Пристрій 8: '+device] if language=='uk'
        else ['Windows default output','Output 8: '+device])
    obj.playlist_choice,obj.segment_choice=Control(),Control()
    title='Chapter {назва}'
    obj.playback=SimpleNamespace(playlist=[Path('Файл {1}.wav')],playlist_index=0,
                                 path=Path('Файл {1}.wav'),segments=[(1.25,title)])
    obj._refresh_playback_choices()
    assert obj.playlist_choice.items == ['1. Файл {1}.wav']
    assert obj.segment_choice.items == [('1.25 с — ' if language=='uk' else '1.25 seconds — ')+title]
    assert obj.segment_choice.selection==0


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_localized_choice_refresh_preserves_pending_selection(language):
    obj = studio(language)
    obj.playlist_choice, obj.segment_choice = Control(), Control()
    one, two = Path('Файл {1}.wav'), Path('Other {2}.wav')
    obj.playback = SimpleNamespace(playlist=[one, two], playlist_index=0, path=one,
                                   segments=[(1.25, 'Chapter {one}'), (2.5, 'Розділ {two}')])
    obj._refresh_playback_choices()
    obj.playlist_choice.SetSelection(1)
    obj.segment_choice.SetSelection(1)
    obj._refresh_playback_choices()
    assert obj.playlist_choice.GetSelection() == obj.segment_choice.GetSelection() == 1
    assert obj.playlist_choice.GetItems() == ['1. Файл {1}.wav', '2. Other {2}.wav']
    assert obj.segment_choice.GetItems()[1].endswith('Розділ {two}')
    obj.playback.path = two
    obj.playback._queue = object()
    obj._refresh_playback_choices()
    assert obj.playlist_choice.GetSelection() == obj.segment_choice.GetSelection() == 0
