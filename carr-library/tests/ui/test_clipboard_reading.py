"""Explicit clipboard capture and current narration routing; no monitoring."""
from types import SimpleNamespace

import pytest

from carr_library.reader.narration import MAX_TEXT_BYTES
from carr_library.ui.clipboard_reading import read_clipboard_text
from carr_library.ui.productivity import NarrationActions


class Clipboard:
    def __init__(self, text='Exact text.\r\nУкраїнська мова.'):
        self.text = text
        self.opened = self.closed = self.reads = 0
        self.available = self.supported = self.capture = True
        self.on_read = lambda: None
    def Open(self):
        self.opened += 1
        return self.available
    def IsSupported(self, format):
        assert format == 'unicode'
        return self.supported
    def GetData(self, selected):
        self.reads += 1
        self.on_read()
        selected.text = self.text
        return self.capture
    def Close(self):
        self.closed += 1


class Data:
    def GetText(self):
        return self.text


def runtime(clipboard):
    return SimpleNamespace(TheClipboard=clipboard, DataFormat=lambda value: value,
                           DF_UNICODETEXT='unicode', TextDataObject=Data)


def test_one_unicode_capture_preserves_exact_text_and_closes_native_owner():
    clipboard = Clipboard()
    assert read_clipboard_text(wx_module=runtime(clipboard)) == clipboard.text
    assert (clipboard.opened, clipboard.closed, clipboard.reads) == (1, 1, 1)


@pytest.mark.parametrize('failure', ['busy', 'format', 'capture', 'empty', 'nul', 'oversize', 'utf8-oversize', 'invalid-unicode', 'not-text'])
def test_refusal_has_no_edit_or_retry_and_always_closes_acquired_owner(failure):
    clipboard = Clipboard()
    if failure == 'busy':
        clipboard.available = False
    elif failure == 'format':
        clipboard.supported = False
    elif failure == 'capture':
        clipboard.capture = False
    elif failure == 'empty':
        clipboard.text = ' \r\n\t'
    elif failure == 'nul':
        clipboard.text = 'unreadable\0text'
    elif failure == 'oversize':
        clipboard.text = 'x' * (MAX_TEXT_BYTES + 1)
    elif failure == 'utf8-oversize':
        clipboard.text = '😀' * (MAX_TEXT_BYTES // 4 + 1)
    elif failure == 'invalid-unicode':
        clipboard.text = 'invalid \ud800'
    else:
        clipboard.text = None
    with pytest.raises(ValueError):
        read_clipboard_text(wx_module=runtime(clipboard))
    assert clipboard.opened == 1 and clipboard.closed == (0 if failure == 'busy' else 1)
    assert clipboard.reads <= 1


@pytest.mark.parametrize('error', [OSError, KeyboardInterrupt, SystemExit])
def test_capture_exception_releases_clipboard_before_propagation(error):
    clipboard = Clipboard()
    def interrupted():
        raise error('Native clipboard transfer interrupted')
    clipboard.on_read = interrupted
    with pytest.raises(error):
        read_clipboard_text(wx_module=runtime(clipboard))
    assert clipboard.closed == 1


def frame_for(root):
    messages = []
    library = SimpleNamespace(root=root)
    return SimpleNamespace(library=library, active=None, working=False,
                           busy=False, _closing=False, report=messages.append), messages


def test_current_action_opens_one_unsaved_narration_copy_with_no_source_authority(tmp_path, monkeypatch):
    from carr_library.ui import clipboard_reading, narration_editor
    root = tmp_path / 'library'
    root.mkdir()
    frame, messages = frame_for(root)
    captured = []
    text = 'Clipboard text.\r\nExact captured newline.'
    monkeypatch.setattr(clipboard_reading, 'read_clipboard_text', lambda: text)
    monkeypatch.setattr(narration_editor, 'open_narration_editor',
                        lambda parent, store, project, **options:
                            captured.append((parent, store.root, project, options)))
    NarrationActions(frame).clipboard()
    assert len(captured) == 1 and messages == []
    parent, actual_root, project, options = captured[0]
    assert parent is frame and actual_root == root
    assert project.original_text == project.current_text == text
    assert project.source_location is None and project.original_path is None
    assert project.title == 'Clipboard reading copy'
    assert not (root / 'narration-projects').exists()
    frame.library = SimpleNamespace(root=tmp_path)
    with pytest.raises(ValueError, match='library changed'):
        options['guard']()


@pytest.mark.parametrize('changed', ['library', 'scope', 'closing'])
def test_clipboard_capture_cannot_switch_the_bound_current_owner(tmp_path, monkeypatch, changed):
    from carr_library.ui import clipboard_reading, narration_editor
    root = tmp_path / 'library'
    root.mkdir()
    frame, messages = frame_for(root)
    def capture():
        if changed == 'library':
            frame.library = SimpleNamespace(root=tmp_path)
        elif changed == 'scope':
            frame.active = ('other-workspace', None)
        else:
            frame._closing = True
        return 'Authored clipboard input'
    monkeypatch.setattr(clipboard_reading, 'read_clipboard_text', capture)
    monkeypatch.setattr(narration_editor, 'open_narration_editor',
                        lambda *a, **k: pytest.fail('A stale clipboard owner opened an editor.'))
    NarrationActions(frame).clipboard()
    assert len(messages) == 1 and 'library changed' in messages[0]
    assert not (root / 'narration-projects').exists()


def test_busy_current_action_does_not_read_user_clipboard(tmp_path, monkeypatch):
    from carr_library.ui import clipboard_reading
    frame, messages = frame_for(tmp_path)
    frame.working = True
    monkeypatch.setattr(clipboard_reading, 'read_clipboard_text',
                        lambda: pytest.fail('Clipboard read without an idle current owner.'))
    NarrationActions(frame).clipboard()
    assert len(messages) == 1 and 'Wait for the current operation' in messages[0]


def test_ukrainian_clipboard_action_and_validation_preserve_exact_snapshot(tmp_path, monkeypatch):
    from carr_library.ui import clipboard_reading, narration_editor
    frame, messages = frame_for(tmp_path)
    frame.ui_language = 'uk'
    text = '😀 e\u0301\r\nТочний текст 🦉.'
    projects = []
    monkeypatch.setattr(clipboard_reading, 'read_clipboard_text', lambda: text)
    monkeypatch.setattr(narration_editor, 'open_narration_editor',
                        lambda parent, store, project, **options: projects.append(project))
    NarrationActions(frame).clipboard()
    assert projects[0].original_text == projects[0].current_text == text
    assert projects[0].title == 'Копія для читання з буфера обміну'
    def failed():
        raise ValueError('The clipboard does not contain Unicode text.')
    monkeypatch.setattr(clipboard_reading, 'read_clipboard_text', failed)
    NarrationActions(frame).clipboard()
    assert len(projects) == 1
    assert messages == ['Не вдалося відкрити копію з буфера обміну: Буфер обміну не містить тексту Unicode.']


def _failed_clipboard_close(clipboard):
    failure = RuntimeError('Native clipboard close failed')
    close = clipboard.Close

    def fail():
        close()
        raise failure

    clipboard.Close = fail
    return close, failure


@pytest.mark.parametrize('error', [OSError, KeyboardInterrupt, SystemExit])
def test_capture_and_close_failures_retain_exact_primary(error):
    clipboard = Clipboard()
    primary = error('Native clipboard transfer interrupted')

    def interrupted():
        raise primary

    clipboard.on_read = interrupted
    _failed_clipboard_close(clipboard)
    with pytest.raises(error) as caught:
        read_clipboard_text(wx_module=runtime(clipboard))
    assert caught.value is primary
    assert caught.value.__notes__ == ['Clipboard close also failed; no reading copy was opened.']
    assert (clipboard.opened, clipboard.closed, clipboard.reads) == (1, 1, 1)


@pytest.mark.parametrize('mode, message, reads', [
    ('format', 'The clipboard does not contain Unicode text.', 0),
    ('capture', 'Clipboard text could not be captured. Copy it again and retry.', 1),
])
def test_native_close_failure_does_not_replace_primary_refusal(mode, message, reads):
    clipboard = Clipboard()
    setattr(clipboard, 'supported' if mode == 'format' else 'capture', False)
    _failed_clipboard_close(clipboard)
    with pytest.raises(ValueError) as caught:
        read_clipboard_text(wx_module=runtime(clipboard))
    assert str(caught.value) == message
    assert (clipboard.opened, clipboard.closed, clipboard.reads) == (1, 1, reads)


def test_close_failure_after_transfer_prevents_return_and_explicit_retry_is_exact():
    clipboard = Clipboard()
    close, failure = _failed_clipboard_close(clipboard)
    with pytest.raises(RuntimeError) as caught:
        read_clipboard_text(wx_module=runtime(clipboard))
    assert caught.value is failure
    assert (clipboard.opened, clipboard.closed, clipboard.reads) == (1, 1, 1)
    clipboard.Close = close
    assert read_clipboard_text(wx_module=runtime(clipboard)) == clipboard.text
    assert (clipboard.opened, clipboard.closed, clipboard.reads) == (2, 2, 2)


def test_current_ukrainian_clipboard_action_retains_primary_and_retries_only_explicitly(tmp_path, monkeypatch):
    from carr_library.ui import clipboard_reading, narration_editor
    frame, messages = frame_for(tmp_path)
    frame.ui_language = 'uk'
    clipboard = Clipboard('😀 e\u0301\r\nТочний текст 🦉.')
    clipboard.supported = False
    close, _ = _failed_clipboard_close(clipboard)
    original_capture = clipboard_reading.read_clipboard_text
    monkeypatch.setattr(clipboard_reading, 'read_clipboard_text',
                        lambda: original_capture(wx_module=runtime(clipboard)))
    projects = []
    monkeypatch.setattr(narration_editor, 'open_narration_editor',
                        lambda parent, store, project, **options: projects.append(project))
    action = NarrationActions(frame)
    action.clipboard()
    assert projects == []
    assert messages == ['Не вдалося відкрити копію з буфера обміну: Буфер обміну не містить тексту Unicode.']
    assert (clipboard.opened, clipboard.closed, clipboard.reads) == (1, 1, 0)
    assert not (tmp_path / 'narration-projects').exists()

    clipboard.supported = True
    clipboard.Close = close
    action.clipboard()
    assert len(projects) == 1
    assert projects[0].original_text == projects[0].current_text == clipboard.text
    assert projects[0].source_location is None and projects[0].original_path is None
    assert (clipboard.opened, clipboard.closed, clipboard.reads) == (2, 2, 1)
    assert len(messages) == 1
    assert not (tmp_path / 'narration-projects').exists()
