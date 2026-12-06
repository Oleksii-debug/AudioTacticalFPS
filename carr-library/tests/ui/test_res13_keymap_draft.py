"""RES-13 keyboard draft and bilingual launcher source regressions."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.keyboard_labels import dialog_text, matches_command
from carr_library.ui.keyboard_settings import KeyboardSettingsDialog, _launcher_selection_state


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('query', ['де я', 'WHERE AM I', 'ctrl+shift+j', ''])
def test_command_filter_is_bilingual_in_either_interface(language, query):
    command = SimpleNamespace(command_id='reader.where', label='Where am I?')
    assert matches_command(language, command, 'Ctrl+Shift+J', query)
    assert not matches_command(language, command, 'Ctrl+Shift+J', 'експорт')


@pytest.mark.parametrize('count,index,enabled,expected', [
    (0, -1, {}, (False, 'No matching commands.')),
    (1, -1, {'a': True}, (False, 'Choose a command first.')),
    (1, True, {'a': True}, (False, 'Choose a command first.')),
    (1, 1, {'a': True}, (False, 'Choose a command first.')),
    (1, 0, {}, (False, 'This command is unavailable in the current view.')),
    (1, 0, {'a': False}, (False, 'This command is unavailable in the current view.')),
    (1, 0, {'a': True}, (True, 'Ready to run.')),
])
def test_launcher_state(count, index, enabled, expected):
    control = Mock()
    control.GetSelection.return_value = index
    rows = [SimpleNamespace(command_id='a')] * count
    assert _launcher_selection_state(control, rows, enabled) == expected
    assert dialog_text('en', expected[1]) == expected[1]
    assert dialog_text('uk', expected[1]) != expected[1]


def editor():
    original = {'library.new': 'Ctrl+Alt+9'}
    store = object()
    manager = SimpleNamespace(store=store, overrides=dict(original),
                              validate=Mock(side_effect=dict), apply_overrides=Mock())
    return SimpleNamespace(
        original_store=store, original_overrides=dict(original), manager=manager,
        draft={'library.new': 'Ctrl+Alt+8'}, contexts=['main'], rows=[],
        context=SimpleNamespace(GetSelection=lambda: 0), dialog=Mock(),
        wx=SimpleNamespace(ID_OK=1), tr=lambda message: message, _message=Mock())


@pytest.mark.parametrize('change', ['root', 'same-manager'])
def test_stale_draft_is_rejected_without_writing_or_closing(change):
    settings = editor()
    if change == 'root':
        settings.manager.store = object()
    else:
        settings.manager.overrides['library.new'] = 'Ctrl+Alt+7'
    newer = dict(settings.manager.overrides)
    KeyboardSettingsDialog.save(settings)
    assert settings.manager.overrides == newer
    assert settings.draft == {'library.new': 'Ctrl+Alt+8'}
    settings.manager.validate.assert_not_called()
    settings.manager.apply_overrides.assert_not_called()
    settings.dialog.EndModal.assert_not_called()
    message = settings._message.call_args.args[0]
    assert ('folder changed' if change == 'root' else 'shortcuts changed') in message
    assert dialog_text('uk', message) != message


def test_unchanged_manager_allows_explicit_save():
    settings = editor()
    KeyboardSettingsDialog.save(settings)
    settings.manager.apply_overrides.assert_called_once_with(settings.draft)
    settings.dialog.EndModal.assert_called_once_with(1)
    settings._message.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_dialog_snapshot_rejects_second_save(tmp_path, language):
    import sys
    if sys.platform != 'win32':
        pytest.skip('Native Windows controls; actual NVDA is a separate gate.')
    wx = pytest.importorskip('wx')
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame

    app = wx.GetApp() or wx.App(False)
    frame = DesktopFrame(LibraryApp(tmp_path / 'library'))
    manager = frame.keyboard_commands
    settings = None
    try:
        frame.set_interface_language(language)
        manager.apply_overrides({'library.new': 'Ctrl+Alt+9'})
        settings = KeyboardSettingsDialog(frame, manager)
        manager.apply_overrides({'library.new': 'Ctrl+Alt+8'})
        newer = manager.store.path.read_bytes()
        settings.save()
        assert manager.overrides == {'library.new': 'Ctrl+Alt+8'}
        assert manager.store.path.read_bytes() == newer
        assert settings.draft == {'library.new': 'Ctrl+Alt+9'}
        assert settings.status.GetValue() == dialog_text(language,
            'Keyboard shortcuts changed while this dialog was open. Close and reopen keyboard settings.')
    finally:
        if settings is not None:
            settings.dialog.Destroy()
        frame.Close()
        wx.YieldIfNeeded()
