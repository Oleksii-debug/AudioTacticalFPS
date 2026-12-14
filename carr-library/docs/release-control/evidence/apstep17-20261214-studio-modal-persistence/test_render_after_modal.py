"""Bounded real Studio project replay with controlled native event delivery."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.audio.production import render_project
import math, struct, wave, shutil
from carr_library.ui.audio_studio import StudioController
from carr_library.ui.span_speech import show_span_speech

SOURCE = 'Start 🌿 голос кінцевий.\r\n\fUnchanged second page.\f'
START = SOURCE.index('голос')
END = START + len('голос')

class SpeechFixture:
    id = 'fixture'
    def __init__(self): self.calls = []
    def voices(self):
        return (Voice('fixture:voice', 'Speech fixture', ('en', 'uk'), self.id, controls=('rate','pitch','volume')),)
    def cache_identity(self, voice): return {'fixture':'span-speech-v1','voice':voice}
    def synthesize(self, text, output, *, voice, language, rate, pitch, volume, cancelled):
        self.calls.append((text,voice,language,rate,pitch,volume))
        frames = 1600-rate*60; frequency = 400*2**(pitch/12)
        with wave.open(str(output),'wb') as stream:
            stream.setparams((1,2,8000,frames,'NONE','not compressed'))
            stream.writeframes(b''.join(struct.pack('<h', int(5000*volume*math.sin(i*2*math.pi*frequency/8000))) for i in range(frames)))
        return output

class TextSelection:
    def __init__(self, value, selection): self.value, self.selection = value, selection
    def GetValue(self): return self.value
    def GetSelection(self): return self.selection
    def GetLastPosition(self): return len(self.value)
    def GetRange(self, start, end): return self.value[start:end]

def make_project(root):
    root.mkdir(exist_ok=True)
    private = root / 'private'; private.mkdir(exist_ok=True)
    controller = StudioController(private_root=private)
    controller.new(SOURCE, source_id='source:edition:3')
    controller.configure(voice='fixture:voice')
    controller.assign_span_voice(START, END, 'fixture:voice', language='uk', rate=1)
    return controller.save(root / 'studio.json')

@pytest.mark.parametrize('scenario', ['failed_then_ok','failed_then_retry','nested'])
def test_render_after_modal(scenario, tmp_path):
    # Each invocation consumes a copy of the exact old saved project from another process.
    old = Path(__file__).with_name('historical') / 'studio.json'
    private = tmp_path / 'private'; private.mkdir()
    path = tmp_path / 'studio.json'; path.write_bytes(old.read_bytes())
    fixture=SpeechFixture(); registry=VoiceRegistry((fixture,)); ffmpeg=Path(shutil.which('ffmpeg'))
    controller = StudioController(private_root=private, registry=registry, renderer=render_project, ffmpeg=ffmpeg); controller.open(path)
    (tmp_path/'audio').mkdir(); controller.configure(output_dir=tmp_path/'audio'); controller.save()
    initial = controller.render(); initial_audio=Path(initial['output']); initial_bytes=initial_audio.read_bytes()
    initial_calls=len(fixture.calls); before, saved=controller.to_dict(), path.read_bytes()
    assert controller.span_voices.selections[0].rate == 1
    assert controller.draft.source_text == SOURCE
    errors, changes, messages = [], [], []
    studio = SimpleNamespace(controller=controller, parent=SimpleNamespace(ui_language='en'),
        dialog=None, script=TextSelection(controller.script, (START, END)),
        voice_rows=[asdict(Voice('fixture:voice','Speech fixture',('en','uk'),'fixture',controls=('rate','pitch','volume')))],
        busy=False, closed=False, close_pending=False, _script_dirty=False, _save_edit_generation=0,
        _capture=lambda: None, _changed=lambda: changes.append(True), _error=errors.append,
        _message=lambda message, **kwargs: messages.append(message))
    named, closes, dispatch_errors, destroyed = {}, [], [], []
    primary = RuntimeError('modal dispatch fault'); secondary = OSError('destroy fault')
    class Control:
        def __init__(self, parent=None, identity=None, label='', *, value=None, initial=0, **kwargs):
            self.value = initial if value is None else value; self.handlers = {}
        def SetName(self, name): named[name] = self
        def GetValue(self): return self.value
        def SetValue(self, value): self.value = value
        def Enable(self, value): pass
        def Bind(self, event, callback): self.handlers[event] = callback
        def SetFocus(self): pass
        def SetDefault(self): pass
    def apply(): named['Apply speech settings'].handlers[1](None)
    def set_rate(value): named['Speech rate from -10 to 10'].SetValue(value)
    class Dialog(Control):
        def SetSizer(self, layout): pass
        def SetAffirmativeId(self, value): pass
        def SetEscapeId(self, value): pass
        def EndModal(self, value):
            closes.append(value)
            if scenario in ('failed_then_ok','failed_then_retry') and len(closes)==1: raise primary
            if scenario == 'nested' and len(closes)==1: set_rate(8); apply()
            self.code=value
        def ShowModal(self):
            if scenario == 'primary_cleanup': raise primary
            set_rate(3)
            if scenario in ('failed_then_ok','failed_then_retry'):
                try: apply()
                except RuntimeError as exc: dispatch_errors.append(exc)
                if scenario == 'failed_then_retry': set_rate(-2); apply()
                return 2
            apply(); return 3 if scenario == 'cancel' else self.code
        def Destroy(self):
            destroyed.append(True)
            if scenario in ('primary_cleanup','cleanup_only'): raise secondary
    wx = SimpleNamespace(Dialog=Dialog,TextCtrl=Control,StaticText=Control,SpinCtrl=Control,Button=Control,
        BoxSizer=lambda *args:SimpleNamespace(Add=lambda *a:None),DEFAULT_DIALOG_STYLE=1,RESIZE_BORDER=1,VERTICAL=1,HORIZONTAL=1,
        TE_READONLY=1,TE_MULTILINE=1,EXPAND=1,ALL=1,LEFT=1,RIGHT=1,TOP=1,BOTTOM=1,ALIGN_RIGHT=1,EVT_BUTTON=1,ID_OK=2,ID_CANCEL=3)
    with patch.dict(sys.modules, {'wx':wx}): show_span_speech(studio)
    assert destroyed == [True]
    assert path.read_bytes() == saved
    if scenario in ('failed_then_ok','failed_then_retry'): assert dispatch_errors == [primary]
    if scenario == 'nested': assert closes == [2]
    if scenario in ('failed_then_retry','nested','normal'):
        expected = -2 if scenario == 'failed_then_retry' else 3
        assert errors == []
        assert changes == [True]
        assert controller.span_voices.selections[0].rate == expected
        assert controller.span_voices.selections[0].language == 'uk'
        assert controller.draft.source_text == SOURCE
        controller.save()
        reopened = StudioController(private_root=private,registry=registry,renderer=render_project,ffmpeg=ffmpeg); reopened.open(path)
        assert reopened.span_voices == controller.span_voices
        assert reopened.plan() == controller.plan()
        assert reopened.draft.source_text == SOURCE
        assert not reopened.dirty
    else:
        assert changes == []
        assert controller.to_dict() == before
        assert not controller.dirty
        expected_error = primary if scenario == 'primary_cleanup' else secondary if scenario == 'cleanup_only' else None
        if expected_error is None: assert errors == []
        else: assert len(errors)==1 and errors[0] is expected_error
        reopened = StudioController(private_root=private,registry=registry,renderer=render_project,ffmpeg=ffmpeg); reopened.open(path)
        assert reopened.to_dict()==before
    rendered = reopened.render(); calls = fixture.calls[initial_calls:]
    if scenario == 'failed_then_ok':
        assert calls == []
        assert rendered['output'] == initial['output']
    else:
        expected = -2 if scenario == 'failed_then_retry' else 3
        assert calls == [('голос', 'fixture:voice', 'uk', expected, 0, 1.0)], calls
        assert rendered['run_key'] != initial['run_key']
        assert Path(rendered['output']).read_bytes() != initial_bytes
    assert initial_audio.read_bytes() == initial_bytes
    count=len(fixture.calls); assert reopened.render()['output']==rendered['output']; assert len(fixture.calls)==count
    print('render',scenario,'initial_calls',initial_calls,'new_calls',calls,'initial_sha256',hashlib.sha256(initial_bytes).hexdigest(),'output_sha256',hashlib.sha256(Path(rendered['output']).read_bytes()).hexdigest())

if __name__ == '__main__':
    path = make_project(Path(__file__).with_name('historical'))
    print(path, hashlib.sha256(path.read_bytes()).hexdigest())
