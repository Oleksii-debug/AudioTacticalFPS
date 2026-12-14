"""Controlled native handler boundary, actual session and backend."""
from collections import deque
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from carr_library.audio.media_types import ConversionPreset
from carr_library.ui import media_conversion as ui
class Control:
    def __init__(self, value=''):
        self.value, self.selection, self.items, self.enabled = value, -1, [], True
        self.focus = SimpleNamespace(window=None)
    def GetValue(self): return self.value
    def SetValue(self, value): self.value = value
    ChangeValue = SetValue
    def GetSelection(self): return self.selection
    def SetSelection(self, value): self.selection = value
    def GetStringSelection(self): return self.items[self.selection] if 0 <= self.selection < len(self.items) else ''
    def SetItems(self, values): self.items, self.selection = list(values), -1
    def Enable(self, enabled=True): self.enabled = bool(enabled)
    def IsEnabled(self): return self.enabled
    def SetFocus(self): self.focus.window = self
    def HasFocus(self): return self.focus.window is self
    def SetInsertionPoint(self, position): pass

def fields():
    controls = {name: Control() for name in ConversionPreset.__dataclass_fields__}
    ui.apply_preset(controls, ConversionPreset())
    return controls

class Frame:
    def __init__(self, root):
        self.library = SimpleNamespace(root=root)
        self.cancel_event = Event()
        self.working = self._closing = False
        self.pending, self.calls = None, []
        self.operation_progress = SimpleNamespace(request_cancel=Mock(), update=Mock())
    def run_job(self, title, operation, *, done, failed, **options):
        self.working = True
        self.pending = operation, done, failed
        self.calls.append((title, options))
    def finish(self, *, deliver=True):
        operation, done, failed = self.pending
        try:
            result = operation()
        except Exception as error:
            self.working = False
            if deliver: failed(error)
        else:
            self.working = False
            if deliver: done(result)

def view_fixture(tmp_path, language='en'):
    frame, queue = Frame(tmp_path), deque()
    frame.ui_language = language
    view = object.__new__(ui.MediaConversionDialog)
    view.frame, view.root, view.service = frame, tmp_path, None
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: queue.append((callback, args)))
    view.setup, view.sources = ui.MediaSetup(), ()
    view.current_job = view.definition = view.summary = None
    view.rows, view.preset_names = (), ()
    view.fields = fields()
    for name in ('title', 'runtime', 'identity', 'frozen_allowance', 'source_list', 'stream',
                 'jobs_list', 'outputs', 'status', 'preset_list'):
        setattr(view, name, Control('Synthetic media title' if name == 'title' else ''))
    view.disk, view.timeout, view.threads = Control(32), Control(60), Control(2)
    names = ('files', 'folder', 'remove', 'runtime', 'inspect', 'apply', 'all_single',
             'preset_load', 'preset_save', 'new', 'refresh', 'load', 'prepare', 'start',
             'pause', 'stop', 'verify', 'export', 'close')
    view.buttons = {name: Control() for name in names}
    focus = SimpleNamespace(window=None)
    for control in (*view.buttons.values(), view.status, view.outputs): control.focus = focus
    view.dialog = SimpleNamespace(IsShown=lambda: True, IsModal=lambda: True, IsActive=lambda: True)
    view.session = view._make_session(Mock())
    def finish(*, deliver=True):
        frame.finish(deliver=deliver)
        while queue:
            callback, args = queue.popleft()
            callback(*args)
    return view, finish
