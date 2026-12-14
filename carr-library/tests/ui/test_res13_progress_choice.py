"""Synthetic native-dialog routing tests; no Windows, speech or NVDA evidence."""
from types import SimpleNamespace

import pytest
from carr_library.ui import operation_progress as op


class Control:
    def __init__(self, parent=None, *args, **kwargs):
        self.parent = parent
        self.label = kwargs.get('label', '')
        self.value = kwargs.get('value', '')
        self.choices = kwargs.get('choices', [])
        self.selection = -1
        self.name = ''
        self.enabled = True
        self.bindings = {}
        self.children = []
        if isinstance(parent, Control):
            parent.children.append(self)

    def SetName(self, value): self.name = value
    def SetLabel(self, value): self.label = value
    def SetValue(self, value): self.value = value
    def GetValue(self): return self.value
    def SetSelection(self, value): self.selection = value
    def GetSelection(self): return self.selection
    def SetFocus(self): pass
    def SetSizer(self, value): pass
    def Add(self, *args): pass
    def Enable(self): self.enabled = True
    def Disable(self): self.enabled = False
    def Bind(self, event, callback, id=None): self.bindings[event, id] = callback
    def CreateButtonSizer(self, flags): return Control()
    def FindWindow(self, identity): return None
    def EndModal(self, value): self.result = value
    def Destroy(self): self.destroyed = True


class Future:
    def __init__(self): self.cancelled = False
    def cancel_operation(self): self.cancelled = True
    def cancel(self): self.cancelled = True


class Harness:
    def __init__(self, monkeypatch, language, script, nested=(), fail_at=None):
        self.library = object()
        self.frame = SimpleNamespace(library=self.library, ui_language=language)
        self.closed = False
        self.preferences = op.ProgressPreferences(voice_id='local:old', voice_language='en', voice_fingerprint='a' * 64)
        self.calls, self.tasks, self.selectors, self.futures = [], [], [], []
        self.fail_at = fail_at
        self.nested = list(nested)
        self.wx = SimpleNamespace(ID_OK=1, ID_CANCEL=2, OK=1, CANCEL=2, DEFAULT_DIALOG_STYLE=0,
            RESIZE_BORDER=0, VERTICAL=0, ALL=0, EXPAND=0, EVT_BUTTON='button',
            BoxSizer=Control, StaticText=Control, TextCtrl=Control, Choice=Control,
            CheckBox=Control, Button=Control)
        self.voices = [SimpleNamespace(id='local:first', name='First', languages=('en', 'uk'),
                                       available=True, controls=('volume',)),
                       SimpleNamespace(id='local:last', name='Last', languages=('en', 'sk'),
                                       available=True, controls=('volume',))]
        monkeypatch.setattr(op, 'configured_registry', lambda: SimpleNamespace(voices=lambda **kw: self.voices))
        self.fingerprints = []
        def fingerprint(registry, identity, lang, **kw):
            self.fingerprints.append((identity, lang))
            return 'b' * 64
        monkeypatch.setattr(op, 'voice_fingerprint', fingerprint)
        def dialog(*args, **kw):
            root = Control(*args, **kw)
            self.root = root
            root.result = self.wx.ID_CANCEL
            def show():
                script(self)
                return root.result
            root.ShowModal = show
            return root
        def selector(parent, message, title, labels):
            control = Control(parent, choices=labels)
            self.selectors.append(control)
            result, selection, stale = self.nested.pop(0)
            control.selection = selection
            control.buttons = {identity: Control() for identity in (1, 2)}
            control.FindWindow = control.buttons.get
            def show():
                if stale:
                    self.frame.library = object()
                return result
            control.ShowModal = show
            return control
        self.wx.Dialog = dialog
        self.wx.SingleChoiceDialog = selector

    @property
    def scope_current(self): return not self.closed and self.frame.library is self.library
    def configure(self, prefs, **kwargs): self.calls.append(prefs)
    def voice_task(self, action, done, failed, *, alive):
        if self.fail_at == len(self.futures):
            raise RuntimeError('synthetic submission failure')
        future = Future()
        self.futures.append(future)
        self.tasks.append((action, done, failed, alive))
        return future
    def run(self):
        action, done, failed, alive = self.tasks.pop(0)
        if alive():
            try:
                done(action(lambda: False))
            except Exception as exc:
                failed(exc)
    def choose(self):
        next(child for child in self.root.children if ('button', None) in child.bindings).bindings['button', None](None)
    def save(self): self.root.bindings['button', self.wx.ID_OK](None)
    def mode(self, index): self.root.children[1].SetSelection(index)
    def start(self): return op.show_progress_settings(self)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('index', [-1, -2, 4, 100, True, False, 1.0, None, '1'])
def test_invalid_mode_does_not_save(monkeypatch, language, index):
    def script(h):
        h.mode(index)
        h.save()
        assert h.root.children[-1].label == ('Виберіть один елемент зі списку.' if language == 'uk' else 'Choose one item from the list.')
    h = Harness(monkeypatch, language, script)
    assert not h.start()
    assert h.calls == []
    assert h.root.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('index,mode', enumerate(('off', 'beep', 'speech', 'beep_speech')))
def test_valid_modes_keep_explicit_choice(monkeypatch, language, index, mode):
    def script(h):
        h.mode(index)
        h.save()
    h = Harness(monkeypatch, language, script)
    assert h.start()
    assert [row.mode for row in h.calls] == [mode]
    assert h.calls[0].voice_id == 'local:old'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['voice', 'language'])
@pytest.mark.parametrize('index', [-1, -2, 2, 100, True, False, 1.0, None, '1'])
def test_invalid_voice_or_language_never_verifies_or_replaces_previous_choice(monkeypatch, language, stage, index):
    nested = [(1, index, False), (1, 0, False)] if stage == 'voice' else [(1, 0, False), (1, index, False)]
    def script(h):
        h.choose()
        h.run()
        while h.tasks: h.run()
        h.save()
    h = Harness(monkeypatch, language, script, nested)
    assert h.start()
    assert h.fingerprints == []
    assert h.calls[0].voice_id == 'local:old'
    assert all(item.destroyed for item in h.selectors)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('voice,selection,expected', [(0, 0, 'en'), (0, 1, 'uk'), (1, 0, 'en'), (1, 1, 'sk')])
def test_valid_voice_language_binding(monkeypatch, language, voice, selection, expected):
    def script(h):
        h.choose()
        h.run()
        h.run()
        h.save()
    h = Harness(monkeypatch, language, script, [(1, voice, False), (1, selection, False)])
    assert h.start()
    assert h.fingerprints == [(h.voices[voice].id, expected)]
    assert h.calls[0].voice_id == h.voices[voice].id
    assert h.calls[0].voice_language == expected
    assert h.calls[0].voice_fingerprint == 'b' * 64


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['voice', 'language'])
@pytest.mark.parametrize('stale', [False, True])
def test_nested_cancel_or_context_change_never_verifies(monkeypatch, language, stage, stale):
    cancelled = (1 if stale else 2, 0, stale)
    nested = [cancelled] if stage == 'voice' else [(1, 0, False), cancelled]
    def script(h):
        h.choose()
        h.run()
        while h.tasks: h.run()
        h.save()
    h = Harness(monkeypatch, language, script, nested)
    assert h.start() is (not stale)
    assert h.fingerprints == []
    assert len(h.calls) == (0 if stale else 1)
    assert all(item.destroyed for item in h.selectors)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['discovery', 'verification'])
def test_no_save_or_duplicate_request_while_voice_is_pending(monkeypatch, language, stage):
    def script(h):
        h.choose()
        if stage == 'verification': h.run()
        before = len(h.futures)
        h.choose()
        assert len(h.futures) == before
        h.save()
        assert h.calls == []
        assert h.root.children[12].label == ('Дочекайтеся завершення перевірки голосу або скасуйте ці налаштування.' if language == 'uk' else 'Wait for voice verification to finish or cancel these settings.')
        while h.tasks: h.run()
        h.save()
    h = Harness(monkeypatch, language, script, [(1, 0, False), (1, 1, False)])
    assert h.start()
    assert len(h.calls) == 1 and h.calls[0].voice_language == 'uk'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('fail_at', [0, 1])
def test_submission_failure_preserves_previous_choice(monkeypatch, language, fail_at):
    def script(h):
        h.choose()
        while h.tasks: h.run()
        h.save()
    h = Harness(monkeypatch, language, script, [(1, 0, False), (1, 0, False)], fail_at=fail_at)
    assert h.start()
    assert h.fingerprints == [] and h.calls[0].voice_id == 'local:old'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_close_cancels_pending_future_without_publishing(monkeypatch, language):
    h = Harness(monkeypatch, language, lambda h: h.choose())
    assert not h.start()
    assert not h.calls
    assert all(item.cancelled for item in h.futures)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['voice', 'language'])
def test_nested_stock_buttons_are_localized_without_changing_ids(monkeypatch, language, stage):
    def script(h):
        h.choose()
        h.run()
    h = Harness(monkeypatch, language, script, [(1, 0, False), (2, 0, False)])
    assert not h.start()
    selector = h.selectors[0 if stage == 'voice' else 1]
    assert selector.destroyed
    assert set(selector.buttons) == {1, 2}
    expected = ('Гаразд', 'Скасувати') if language == 'uk' else ('OK', 'Cancel')
    assert tuple(selector.buttons[i].name for i in (1, 2)) == expected


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('reason', ['closed', 'closing', 'scope'])
def test_stale_host_cannot_open_progress_settings(monkeypatch, language, reason):
    h = Harness(monkeypatch, language, lambda h: pytest.fail('stale dialog opened'))
    if reason == 'closed': h.closed = True
    elif reason == 'closing': h.frame._closing = True
    else: h.frame.library = object()
    assert not h.start()
    assert not h.calls and not h.tasks
