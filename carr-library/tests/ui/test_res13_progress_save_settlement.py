"""Real saved progress preferences and live consumer; no native device claim."""
from contextlib import contextmanager
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library import progress
from carr_library.progress import ProgressPreferences
from carr_library.progress_audio import NotificationWorker
from carr_library.ui import operation_progress as ui
from carr_library.ui.progress_labels import caption


@pytest.fixture
def presenter(tmp_path):
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path), _closing=False)
    worker = NotificationWorker()
    p = ui.OperationProgress(frame, Mock(), Mock(),
                             wx_module=SimpleNamespace(GetActiveWindow=lambda: frame),
                             notifications=worker, start_timer=False)
    try:
        yield p
    finally:
        p.close()


def reopened(p):
    worker = NotificationWorker()
    new = ui.OperationProgress(p.frame, Mock(), Mock(), wx_module=p.wx,
                               notifications=worker, start_timer=False)
    try:
        return new.preferences, worker._preferences
    finally:
        new.close()


@pytest.mark.parametrize('previous', ['absent', 'v1'])
@pytest.mark.parametrize('failure', [OSError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('phase', ['before', 'after'])
def test_progress_live_and_reopened_preferences_follow_atomic_publication(
        presenter, monkeypatch, previous, failure, phase):
    p = presenter
    root = p.library.root
    path = root / progress.FILENAME
    if previous == 'v1':
        data = json.loads(progress.encode_preferences(ProgressPreferences(mode='beep', volume=.2)))
        data['version'] = 1
        for key in ('voice_id', 'voice_language', 'voice_fingerprint'):
            del data['preferences'][key]
        path.write_text(json.dumps(data), encoding='utf-8')
        p.change_root()
    old = p.preferences
    original_bytes = path.read_bytes() if path.exists() else None
    target = ProgressPreferences(mode='beep', quiet=True, volume=.3)
    primary = failure('controlled preference save failure')
    original_guard = progress.exclusive_writer

    @contextmanager
    def fail_after(*args, **kwargs):
        with original_guard(*args, **kwargs):
            yield
        raise primary

    def fail_before(*args, **kwargs):
        raise primary

    with monkeypatch.context() as patch:
        if phase == 'before':
            patch.setattr(progress.os, 'replace', fail_before)
        else:
            patch.setattr(progress, 'exclusive_writer', fail_after)
        with pytest.raises(failure) as caught:
            p.configure(target)
        assert caught.value is primary
    assert getattr(caught.value, 'progress_preferences_published', False) == (phase == 'after')
    expected = target if phase == 'after' else old
    assert p.preferences == p.notifications._preferences == expected
    assert reopened(p) == (expected, expected)
    if phase == 'before':
        assert (path.read_bytes() if path.exists() else None) == original_bytes
    else:
        assert path.read_bytes() == progress.encode_preferences(target)
    assert not list(root.glob('.progress-*.tmp'))
    retry = ProgressPreferences(mode='beep', interval_seconds=9, volume=.1)
    assert p.configure(retry) == retry
    assert p.preferences == p.notifications._preferences == retry
    assert reopened(p) == (retry, retry)
    assert not list(root.glob('.progress-*.tmp'))


@pytest.mark.parametrize('failure', [None, OSError])
def test_committed_settings_never_apply_to_a_different_library(
        presenter, monkeypatch, tmp_path, failure):
    p = presenter
    root = p.library.root
    target = ProgressPreferences(mode='beep', volume=.3)
    other = tmp_path / 'Other library'
    other.mkdir()
    other_prefs = ProgressPreferences(mode='off', volume=.7)
    progress.save_preferences(other, other_prefs)
    other_bytes = (other / progress.FILENAME).read_bytes()
    original_guard = progress.exclusive_writer
    primary = failure('controlled writer release failure') if failure else None

    @contextmanager
    def change_library(*args, **kwargs):
        with original_guard(*args, **kwargs):
            yield
        p.frame.library = SimpleNamespace(root=other)
        p.change_root()
        if primary:
            raise primary

    with monkeypatch.context() as patch:
        patch.setattr(progress, 'exclusive_writer', change_library)
        with pytest.raises(failure or ValueError) as caught:
            p.configure(target)
        if primary:
            assert caught.value is primary
    assert getattr(caught.value, 'progress_preferences_published', False)
    assert progress.load_preferences(root) == target
    assert (other / progress.FILENAME).read_bytes() == other_bytes
    assert p.scope_current
    assert p.preferences == p.notifications._preferences == other_prefs
    assert reopened(p) == (other_prefs, other_prefs)


@pytest.mark.parametrize('primary_type', [OSError, KeyboardInterrupt])
@pytest.mark.parametrize('secondary_type', [OSError, KeyboardInterrupt])
def test_postpublication_live_update_retains_error_precedence(
        presenter, monkeypatch, primary_type, secondary_type):
    p = presenter
    target = ProgressPreferences(mode='beep', volume=.3)
    primary = primary_type('controlled writer release failure')
    secondary = secondary_type('controlled live update failure')
    original_guard = progress.exclusive_writer
    original = p.notifications.configure

    @contextmanager
    def fail_after(*args, **kwargs):
        with original_guard(*args, **kwargs):
            yield
        raise primary

    def fail_live(value):
        original(value)
        raise secondary

    expected = secondary if primary_type is OSError and secondary_type is KeyboardInterrupt else primary
    with monkeypatch.context() as patch:
        patch.setattr(progress, 'exclusive_writer', fail_after)
        patch.setattr(p.notifications, 'configure', fail_live)
        with pytest.raises(type(expected)) as caught:
            p.configure(target)
        assert caught.value is expected
    assert getattr(caught.value, 'progress_preferences_published', False)
    note = ('Progress settings completion also failed: OSError' if expected is secondary
            else 'Progress settings live update also failed: ' + secondary_type.__name__)
    assert note in getattr(caught.value, '__notes__', ())
    assert p.preferences == p.notifications._preferences == target
    assert reopened(p) == (target, target)
    p.configure(ProgressPreferences())
    assert reopened(p) == (ProgressPreferences(), ProgressPreferences())


def test_ordinary_save_live_failure_reports_replacement(presenter, monkeypatch):
    p = presenter
    target = ProgressPreferences(mode='beep', volume=.3)
    primary = RuntimeError('controlled notification configuration failure')
    original = p.notifications.configure

    def fail_live(value):
        original(value)
        raise primary

    with monkeypatch.context() as patch:
        patch.setattr(p.notifications, 'configure', fail_live)
        with pytest.raises(RuntimeError) as caught:
            p.configure(target)
        assert caught.value is primary
    assert getattr(caught.value, 'progress_preferences_published', False)
    assert p.preferences == p.notifications._preferences == target
    assert reopened(p) == (target, target)


def test_committed_cleanup_caption_is_bilingual():
    message = 'Progress settings file was updated, but completion failed. '
    assert caption('en', message) == message
    assert caption('uk', message) == 'Файл налаштувань перебігу оновлено, але завершення операції не вдалося. '


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('phase', ['before', 'after', 'success'])
def test_progress_dialog_reports_replacement_without_false_success(
        presenter, monkeypatch, language, phase):
    p = presenter
    p.frame.ui_language = language
    primary = OSError('controlled write completion failure')
    original_guard = progress.exclusive_writer
    controls = {}
    result = []

    class Control:
        def __init__(self, parent=None, *, label='', value='', **options):
            self.name = ''
            self.label = label
            self.value = value
            self.selection = 0

        def SetName(self, value):
            self.name = value
            controls[value] = self

        def SetLabel(self, value):
            self.label = value

        def SetValue(self, value):
            self.value = value

        def GetValue(self):
            return self.value

        def SetSelection(self, value):
            self.selection = value

        def GetSelection(self):
            return self.selection

        def SetFocus(self):
            pass

        def Bind(self, *args, **kwargs):
            pass

    class Dialog(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.ended = []
            self.destroyed = False
            result.append(self)

        def CreateButtonSizer(self, flags):
            return Mock()

        def SetSizer(self, layout):
            pass

        def FindWindow(self, identity):
            return None

        def Bind(self, event, action, *, id):
            assert id == 1
            self.save = action

        def ShowModal(self):
            controls[caption(language, 'Progress audio mode')].SetSelection(1)
            self.save(None)
            return self.ended[-1] if self.ended else 2

        def EndModal(self, value):
            self.ended.append(value)

        def Destroy(self):
            self.destroyed = True

    @contextmanager
    def fail_after(*args, **kwargs):
        with original_guard(*args, **kwargs):
            yield
        raise primary

    def fail_before(*args, **kwargs):
        raise primary

    p.wx = SimpleNamespace(Dialog=Dialog, BoxSizer=lambda *args: Mock(),
        StaticText=Control, TextCtrl=Control, Choice=Control, CheckBox=Control,
        Button=Control, DEFAULT_DIALOG_STYLE=0, RESIZE_BORDER=0, VERTICAL=0,
        ALL=0, EXPAND=0, OK=1, CANCEL=2, ID_OK=1, ID_CANCEL=2, EVT_BUTTON=object(),
        GetActiveWindow=lambda: p.frame)
    with monkeypatch.context() as patch:
        if phase == 'before':
            patch.setattr(progress.os, 'replace', fail_before)
        elif phase == 'after':
            patch.setattr(progress, 'exclusive_writer', fail_after)
        assert ui.show_progress_settings(p) == (phase == 'success')
    assert len(result) == 1 and result[0].destroyed
    assert result[0].ended == ([1] if phase == 'success' else [])
    if phase == 'before':
        assert controls[caption(language, 'Progress settings status')].label == str(primary)
        assert reopened(p) == (ProgressPreferences(), ProgressPreferences())
    elif phase == 'after':
        prefix = ('Progress settings file was updated, but completion failed. ' if language == 'en'
                  else 'Файл налаштувань перебігу оновлено, але завершення операції не вдалося. ')
        assert controls[caption(language, 'Progress settings status')].label == prefix + str(primary)
    expected = ProgressPreferences(mode='off' if phase == 'before' else 'beep')
    assert p.preferences == p.notifications._preferences == expected
    assert reopened(p) == (expected, expected)
