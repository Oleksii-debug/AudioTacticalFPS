"""Independent source modal settlement regressions; native wx/Windows NOT_RUN."""
import sys
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from carr_library.ui import media_metadata as media, reading_import as reading


@pytest.mark.parametrize('mode', ['ok', 'cancel', 'refused', 'dual'])
def test_reading_import_path_requires_cleanup_and_keeps_primary(monkeypatch, tmp_path, mode):
    target = tmp_path / 'Україна.json'
    target.write_bytes(b'original history')
    picker = Mock()
    picker.ShowModal.return_value = 1
    picker.GetPath.return_value = str(target)
    picker.Destroy.return_value = True
    primary = RuntimeError('display failed')
    if mode == 'cancel':
        picker.ShowModal.return_value = 0
    if mode == 'refused':
        picker.Destroy.return_value = False
    if mode == 'dual':
        picker.ShowModal.side_effect = primary
        picker.Destroy.side_effect = OSError('cleanup failed')
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        FileDialog=lambda *args, **kwargs: picker, FD_OPEN=1, FD_FILE_MUST_EXIST=2, ID_OK=1))
    parent = SimpleNamespace(ui_language='en')
    if mode == 'dual':
        with pytest.raises(RuntimeError, match='display failed') as caught:
            reading.ReadingImportDialogs().path(parent)
        assert caught.value is primary
        assert any('cleanup failed' in note for note in primary.__notes__)
    elif mode == 'refused':
        with pytest.raises(RuntimeError, match='did not confirm closure'):
            reading.ReadingImportDialogs().path(parent)
    else:
        assert reading.ReadingImportDialogs().path(parent) == (target if mode == 'ok' else None)
    picker.Destroy.assert_called_once()
    assert target.read_bytes() == b'original history'


@pytest.mark.parametrize('kind', ['source', 'parent', 'cover'])
@pytest.mark.parametrize('mode', ['ok', 'cancel', 'refused', 'cleanup', 'dual', 'stale', 'reentry'])
def test_metadata_picker_requires_current_owner_and_cleanup(monkeypatch, kind, mode):
    view = object.__new__(media.MediaMetadataDialog)
    view.frame = SimpleNamespace(working=False)
    view.session = SimpleNamespace(busy=False, generation=0)
    view._alive = lambda: True
    view._t = lambda text, **values: text.format(**values)
    view.dialog = object()
    view.report, view.edited = Mock(), Mock()
    value = ['previous choice']
    field = SimpleNamespace(GetValue=lambda: value[0],
        SetValue=Mock(side_effect=lambda selected: value.__setitem__(0, selected)))
    view.fields = {kind: field}
    picker = Mock()
    picker.GetId.return_value = 42
    picker.ShowModal.return_value = 1
    picker.GetPath.return_value = 'Україна'
    picker.Destroy.return_value = True
    factory = Mock(return_value=picker)
    view.wx = SimpleNamespace(FileDialog=factory, DirDialog=factory, FD_OPEN=1,
        FD_FILE_MUST_EXIST=2, DD_DEFAULT_STYLE=4, DD_DIR_MUST_EXIST=8,
        ID_OK=1, EVT_WINDOW_DESTROY=16)
    primary = RuntimeError('display failed')
    observed = []
    actual_error_text = media._error_text
    def capture(error, translate):
        observed.append(error)
        return actual_error_text(error, translate)
    monkeypatch.setattr(media, '_error_text', capture)
    if mode == 'cancel':
        picker.ShowModal.return_value = 0
    if mode == 'refused':
        picker.Destroy.return_value = False
    if mode == 'cleanup':
        picker.Destroy.side_effect = OSError('cleanup failed')
    if mode == 'dual':
        picker.ShowModal.side_effect = primary
        picker.Destroy.side_effect = OSError('cleanup failed')
    if mode == 'stale':
        def destroy():
            view.session.generation += 1
            return True
        picker.Destroy.side_effect = destroy
    if mode == 'reentry':
        entered = []
        def modal():
            if not entered:
                entered.append(True)
                view.choose(kind)
            return 1
        picker.ShowModal.side_effect = modal
    view.choose(kind)
    if mode in ('ok', 'reentry'):
        assert value[0] == 'Україна'
        view.edited.assert_called_once()
        factory.assert_called_once()
    else:
        assert value[0] == 'previous choice'
        view.edited.assert_not_called()
    if mode in ('refused', 'cleanup', 'dual'):
        view.report.assert_called_once()
        assert len(observed) == 1
    else:
        view.report.assert_not_called()
    if mode == 'dual':
        assert observed[0] is primary
        assert any('cleanup failed' in note for note in primary.__notes__)
    picker.Destroy.assert_called_once()
    assert not view._picker_active
    picker.ShowModal.side_effect = picker.Destroy.side_effect = None
    picker.ShowModal.return_value = 1
    picker.Destroy.return_value = True
    picker.GetPath.return_value = 'Повтор'
    view.choose(kind)
    assert value[0] == 'Повтор'
    assert picker.Destroy.call_count == 2


@pytest.mark.parametrize('mode', ['ok', 'cancel', 'refused', 'dual'])
def test_reading_import_revision_modal_requires_cleanup(monkeypatch, mode):
    picker = Mock()
    picker.GetChildren.return_value = []
    picker.ShowModal.return_value = 1
    picker.GetSelection.return_value = 1
    picker.Destroy.return_value = True
    primary = RuntimeError('display failed')
    if mode == 'cancel':
        picker.ShowModal.return_value = 0
    if mode == 'refused':
        picker.Destroy.return_value = False
    if mode == 'dual':
        picker.ShowModal.side_effect = primary
        picker.Destroy.side_effect = OSError('cleanup failed')
    from carr_library.ui import research_actions
    monkeypatch.setattr(research_actions, 'localize_dialog_buttons', lambda *args: None)
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        SingleChoiceDialog=lambda *args, **kwargs: picker,
        ID_OK=1, ID_CANCEL=0, ListBox=type('ListBox', (), {})))
    parent = SimpleNamespace(ui_language='en')
    invoke = lambda: reading.ReadingImportDialogs().choose(parent,
        'Choose historical reading revision', 'Select', ('0', '1'))
    if mode == 'dual':
        with pytest.raises(RuntimeError, match='display failed') as caught:
            invoke()
        assert caught.value is primary
        assert any('cleanup failed' in note for note in primary.__notes__)
    elif mode == 'refused':
        with pytest.raises(RuntimeError, match='did not confirm closure'):
            invoke()
    else:
        assert invoke() == (1 if mode == 'ok' else None)
    picker.Destroy.assert_called_once()
