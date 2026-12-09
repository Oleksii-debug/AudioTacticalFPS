"""The SAPI 4 setup uses native labels and the existing supervised UI session."""
from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import sapi4_setup
from carr_library.ui.transcription_dialog import TranscriptionSession
from tests.ui.test_transcription_dialog import Control, Frame


def view(tmp_path):
    frame, pending = Frame(tmp_path), deque()
    dialog = object.__new__(sapi4_setup.SAPI4SetupDialog)
    dialog.frame, dialog.dialog = frame, object()
    dialog.t = lambda message, **values: message.format(**values)
    dialog.store = SimpleNamespace(library_root=tmp_path, inspect=Mock(), register=Mock())
    dialog.wx = SimpleNamespace(CallAfter=lambda function, *args: pending.append((function, args)))
    for name in ('folder', 'license_path', 'license_text', 'name', 'sample', 'status'):
        setattr(dialog, name, Control(''))
    dialog.accept = Control(False)
    dialog.voices = Control('')
    dialog.voices.SetSelection(-1)
    dialog.modes, dialog.license_sha256 = (), None
    dialog.buttons = {name: Control() for name in ('folder', 'license', 'discover', 'verify', 'stop', 'close')}
    dialog.session = TranscriptionSession(frame, dispatch=dialog.wx.CallAfter,
        changed=dialog.controls, report=dialog.report, close=Mock())
    def finish():
        frame.finish()
        while pending:
            function, args = pending.popleft()
            function(*args)
    return dialog, finish


def test_sapi4_permission_is_explicit_and_license_document_is_optional(tmp_path, monkeypatch):
    dialog, finish = view(tmp_path)
    discover = Mock(return_value=({'name': 'English voice', 'language': 'en-US', 'mode_id': 'mode'},))
    monkeypatch.setattr(sapi4_setup, 'discover', discover)
    dialog.folder.ChangeValue(str(tmp_path))
    dialog.discover()
    discover.assert_not_called()
    dialog.accept.SetValue(True)
    dialog.controls()
    assert dialog.buttons['discover'].enabled
    dialog.discover()
    assert dialog.session.busy
    discover.assert_not_called()
    finish()
    discover.assert_called_once_with(consent=True, cancelled=dialog.session.stopped)
    assert dialog.voices.GetSelection() == -1
    assert dialog.sample.GetValue() == ''  # UK interface never inserts Ukrainian text into an English voice.
    assert not dialog.buttons['verify'].enabled


def test_sapi4_voice_selection_preserves_exact_mode_and_requires_test_text(tmp_path):
    dialog, finish = view(tmp_path)
    selected = {'name': 'Same human name', 'language': 'en-US', 'mode_id': 'exact-mode'}
    dialog.modes = (selected, {'name': 'Same human name', 'language': 'uk-UA', 'mode_id': 'other-mode'})
    dialog.voices.SetSelection(0)
    dialog.folder.ChangeValue(str(tmp_path))
    dialog.accept.SetValue(True)
    dialog.selected()
    dialog.verify()
    assert not dialog.session.busy and dialog.store.register.call_count == 0
    assert dialog.modes[0] is selected
    assert 'nonempty test text' in dialog.status.GetValue()


def test_sapi4_stop_and_close_keep_worker_owned_until_settled(tmp_path):
    dialog, finish = view(tmp_path)
    finished = Mock()
    def operation():
        assert dialog.session.stopped()
        raise InterruptedError('Stopped before registration.')
    dialog.session.submit('SAPI 4 test', operation, finished, kind='configure')
    assert dialog.buttons['stop'].enabled
    dialog.session.stop()
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    dialog.close(event)
    event.Veto.assert_called_once()
    assert dialog.session.busy and not dialog.session.closed
    finish()
    assert dialog.session.closed and not dialog.session.busy
    finished.assert_not_called()
    dialog.store.register.assert_not_called()


def test_changed_library_never_receives_a_late_sapi4_registration_result(tmp_path):
    dialog, finish = view(tmp_path)
    after = Mock()
    dialog.session.submit('SAPI 4 discovery', lambda: (), after, kind='review')
    dialog.frame.library = SimpleNamespace(root=tmp_path / 'changed')
    finish()
    after.assert_not_called()
    assert dialog.session.closed
    dialog.store.register.assert_not_called()


def test_every_new_native_text_field_has_its_preceding_visible_label():
    created = []
    class Widget:
        def __init__(self, kind, label=''):
            self.kind, self.label = kind, label
            self.name = None
            created.append(self)
        def SetName(self, name): self.name = name
        def SetMaxLength(self, value): pass
    class Sizer:
        def __init__(self, *args): pass
        def Add(self, *args): pass
    class Window:
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): pass
    wx = SimpleNamespace(VERTICAL=1, TE_READONLY=2, TE_MULTILINE=4, EXPAND=8, ALL=16,
        HORIZONTAL=32, LB_SINGLE=64, ID_CLOSE=1, ID_ANY=-1,
        BoxSizer=Sizer, WrapSizer=Sizer,
        StaticText=lambda parent, label: Widget('label', label),
        TextCtrl=lambda parent, **kwargs: Widget('text'),
        CheckBox=lambda parent, label: Widget('checkbox', label),
        ListBox=lambda parent, **kwargs: Widget('list'),
        Button=lambda parent, id, label: Widget('button', label))
    dialog = object.__new__(sapi4_setup.SAPI4SetupDialog)
    dialog.wx, dialog.dialog, dialog.t = wx, Window(), lambda value: value
    dialog._build()
    fields = [widget for widget in created if widget.kind in {'text', 'list'}]
    assert len(fields) == 7
    for widget in fields:
        previous = created[created.index(widget) - 1]
        assert previous.kind == 'label' and previous.label.strip()
        assert widget.name and widget.name.strip()
    assert dialog.sample.name == 'Test text in the selected voice language'
    assert dialog.buttons['stop'].label == '&Stop verification'
