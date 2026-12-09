"""Portable lifecycle contract for the literal native Edit name adapter."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import literal_edit_name as names


class Edit:
    def __init__(self):
        self.SetName = Mock()
        self.GetHandle = Mock(return_value=42)
        self.Bind = Mock()


@pytest.fixture
def native(monkeypatch):
    edit = Edit()
    annotation = Mock(hwnd=42)
    factory = Mock(return_value=annotation)
    monkeypatch.setattr(names, '_native_edit', lambda control: True)
    monkeypatch.setattr(names, '_Annotation', factory)
    monkeypatch.setitem(names.sys.modules, 'wx', SimpleNamespace(EVT_WINDOW_DESTROY=object()))
    return edit, annotation, factory


@pytest.mark.parametrize('caption', ['A&B', 'A&&B', 'C&', '&', 'Пряшів & AT&T', 'A & Б'])
def test_exact_name(native, caption):
    edit, annotation, factory = native
    names.set_literal_edit_name(edit, caption)
    edit.SetName.assert_called_once_with(caption)
    factory.assert_called_once_with(42)
    annotation.reset.assert_called_once_with()
    annotation.apply.assert_called_once_with((names.MSAA_NAME,), caption)


def test_plain_then_annotated_then_plain(native):
    edit, annotation, factory = native
    names.set_literal_edit_name(edit, 'plain')
    factory.assert_not_called()
    names.set_literal_edit_name(edit, 'A&B')
    names.set_literal_edit_name(edit, 'plain again')
    assert annotation.reset.call_count == 2
    annotation.apply.assert_called_once()
    edit.Bind.assert_called_once()


def test_repeated_updates_reuse_owner(native):
    edit, annotation, factory = native
    names.set_literal_edit_name(edit, 'A&B')
    names.set_literal_edit_name(edit, 'C&D')
    factory.assert_called_once()
    assert annotation.reset.call_count == 2
    assert annotation.apply.call_count == 2
    edit.Bind.assert_called_once()


def test_destroy_clears_only_owned_control(native):
    edit, annotation, _ = native
    names.set_literal_edit_name(edit, 'A&B')
    handler = edit.Bind.call_args.args[1]
    other = Mock()
    other.GetEventObject.return_value = object()
    handler(other)
    annotation.close.assert_not_called()
    other.Skip.assert_called_once()
    event = Mock()
    event.GetEventObject.return_value = edit
    handler(event)
    handler(event)
    annotation.close.assert_called_once()
    assert event.Skip.call_count == 2


def test_bind_failure_releases_com(native):
    edit, annotation, _ = native
    edit.Bind.side_effect = RuntimeError('bind failed')
    with pytest.raises(RuntimeError, match='bind failed'):
        names.set_literal_edit_name(edit, 'A&B')
    annotation.close.assert_called_once()


def test_handle_change_rejected(native):
    edit, annotation, _ = native
    names.set_literal_edit_name(edit, 'A&B')
    edit.GetHandle.return_value = 43
    with pytest.raises(RuntimeError, match='handle changed'):
        names.set_literal_edit_name(edit, 'C&D')
    annotation.apply.assert_called_once()


@pytest.mark.parametrize('caption', [None, 42, 'a\0b', '\ud800'])
def test_invalid_caption_not_published(native, caption):
    edit, _, factory = native
    with pytest.raises((ValueError, UnicodeError)):
        names.set_literal_edit_name(edit, caption)
    edit.SetName.assert_not_called()
    factory.assert_not_called()


def test_portable_control_only_uses_wx_name(monkeypatch):
    edit = Edit()
    monkeypatch.setattr(names, '_native_edit', lambda control: False)
    names.set_literal_edit_name(edit, 'A&B')
    edit.SetName.assert_called_once_with('A&B')
    edit.GetHandle.assert_not_called()
    edit.Bind.assert_not_called()
