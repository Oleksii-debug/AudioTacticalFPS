"""Exercise actual Search Center constructors with recorded native sibling order.

The doubles record window creation only; real MSAA names and NVDA speech remain
the separate Windows keyboard acceptance gate.
"""
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import checked_list_accessibility
from carr_library.ui import federated_search as module
from carr_library.ui.search_labels import search_caption


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_search_center_native_labels_precede_fields(monkeypatch, language):
    siblings = []
    flags = ('VERTICAL HORIZONTAL EXPAND ALL ALIGN_CENTER_VERTICAL LEFT RIGHT '
             'TE_PROCESS_ENTER LB_SINGLE TE_READONLY TE_MULTILINE ALIGN_RIGHT').split()
    wx = SimpleNamespace(**{name: 1 << index for index, name in enumerate(flags)})

    def construct(kind, *args, **kwargs):
        widget = Mock()
        widget.kind = kind
        widget.label = kwargs.get('label', '')
        widget.SetName.side_effect = lambda value: setattr(widget, 'control_name', value)
        widget.GetName.side_effect = lambda: widget.control_name
        if kind in ('StaticText', 'CheckListBox', 'TextCtrl', 'Choice', 'Button', 'ListBox'):
            siblings.append(widget)
        return widget

    for kind in ('Dialog', 'BoxSizer', 'StaticText', 'FlexGridSizer', 'CheckListBox',
                 'TextCtrl', 'Choice', 'Button', 'ListBox'):
        setattr(wx, kind, Mock(side_effect=lambda *a, kind=kind, **kw: construct(kind, *a, **kw)))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setattr(module, 'SearchCenter', Mock())
    monkeypatch.setattr(checked_list_accessibility, 'install_checked_list_accessibility',
                        lambda control: False)
    for method in ('_bind', 'clear_results', 'set_busy', 'report'):
        monkeypatch.setattr(module.NativeSearchCenter, method, Mock())

    libraries = (SimpleNamespace(id='source-library', name='Library {literal}'),)
    frame = SimpleNamespace(active=('source-library', None), ui_language=language)
    view = module.NativeSearchCenter(frame, libraries)
    fields = [
        ('Libraries to search (Space selects)', view.libraries_control),
        ('Search query (Enter starts search)', view.query),
        ('Retrieval method', view.retrieval),
        ('Result presentation', view.presentation),
        ('Maximum results per library', view.limit),
        ('Author contains', view.filters['author']),
        ('Title contains', view.filters['title']),
        ('Language code (exact)', view.filters['language']),
        ('Edition (exact)', view.filters['edition']),
        ('Selected source details, excerpt and verification status', view.details),
        ('Search Center status', view.status),
    ]
    for label, control in fields:
        position = siblings.index(control)
        assert position > 0
        previous = siblings[position - 1]
        assert previous.kind == 'StaticText', label
        assert previous.label == control.GetName() == search_caption(label, language), label

    # Static labels must not disturb the existing native Tab sequence or scope.
    focusable = [control for control in siblings if control.kind != 'StaticText']
    assert focusable[:9] == [control for _, control in fields[:9]]
    assert focusable[-2:] == [view.close_button, view.help_button]
    expected_short = ('Search checked libraries. Help: F1.' if language == 'en' else
                      'Пошук у позначених бібліотеках. Довідка — F1.')
    assert siblings[0].label == expected_short and len(expected_short) < 60
    assert search_caption(module.SEARCH_HELP_TEXT, language) not in [item.label for item in siblings]
    assert view.help_button.GetName() == (
        'Search help (F1)' if language == 'en' else 'Довідка про пошук (F1)')
    assert view.libraries == libraries
    view.libraries_control.Check.assert_called_once_with(0, True)
    view.query.SetFocus.assert_called_once_with()


ORIGINAL_HELP = {
    'en': ('Check the libraries to search. Space checks or unchecks a focused library. '
           'Results retain their source library; quotations can be saved only to its topics.'),
    'uk': ('Позначте бібліотеки для пошуку. Пробіл вмикає або вимикає позначку вибраної бібліотеки. '
           'Результати зберігають зв’язок із джерельною бібліотекою; цитати можна зберігати лише в її темах.'),
}


def help_view(monkeypatch, language='en'):
    view = module.NativeSearchCenter.__new__(module.NativeSearchCenter)
    view._window_alive, view._language = True, language
    view.window, previous = object(), Mock()
    previous.IsShown.return_value = previous.IsEnabled.return_value = True
    view.help_button = Mock()
    view.help_button.IsEnabled.return_value = True
    view.wx = SimpleNamespace(
        WXK_ESCAPE=27, WXK_F1=340,
        Window=SimpleNamespace(FindFocus=Mock(return_value=previous)),
        GetTopLevelParent=Mock(return_value=view.window))
    dialogs = Mock()
    factory = Mock(return_value=dialogs)
    monkeypatch.setattr(module, 'NativeDialogs', factory)
    return view, previous, dialogs, factory


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_f1_opens_one_native_reader_with_all_original_instructions_and_restores_own_focus(monkeypatch, language):
    view, previous, dialogs, factory = help_view(monkeypatch, language)
    event = Mock()
    event.GetKeyCode.return_value = view.wx.WXK_F1
    view._key(event)
    factory.assert_called_once_with()
    dialogs.show.assert_called_once_with(
        view.window, 'Search help' if language == 'en' else 'Довідка про пошук', ORIGINAL_HELP[language])
    previous.SetFocus.assert_called_once_with()
    event.Skip.assert_not_called()


@pytest.mark.parametrize('unavailable', ['closed', 'busy'])
def test_help_does_not_open_after_dialog_close_or_while_its_controls_are_disabled(monkeypatch, unavailable):
    view, previous, dialogs, factory = help_view(monkeypatch)
    if unavailable == 'closed':
        view._window_alive = False
    else:
        view.help_button.IsEnabled.return_value = False
    view._help()
    factory.assert_not_called()
    previous.SetFocus.assert_not_called()


@pytest.mark.parametrize('changed', ['foreign-parent', 'hidden', 'disabled', 'destroyed'])
def test_help_never_restores_focus_to_an_unavailable_or_foreign_control(monkeypatch, changed):
    view, previous, dialogs, _ = help_view(monkeypatch)
    if changed == 'foreign-parent':
        view.wx.GetTopLevelParent.return_value = object()
    elif changed == 'hidden':
        previous.IsShown.return_value = False
    elif changed == 'disabled':
        previous.IsEnabled.return_value = False
    else:
        view.wx.GetTopLevelParent.side_effect = RuntimeError('destroyed native control')
    view._help()
    dialogs.show.assert_called_once()
    previous.SetFocus.assert_not_called()


def test_help_reader_failure_remains_the_original_error_after_owned_focus_cleanup(monkeypatch):
    view, previous, dialogs, _ = help_view(monkeypatch)
    original = RuntimeError('original reader failure')
    dialogs.show.side_effect = original
    with pytest.raises(RuntimeError) as caught:
        view._help()
    assert caught.value is original
    previous.SetFocus.assert_called_once_with()


def test_help_can_close_when_no_original_control_had_focus(monkeypatch):
    view, previous, dialogs, _ = help_view(monkeypatch)
    view.wx.Window.FindFocus.return_value = None
    view._help()
    dialogs.show.assert_called_once()
    previous.SetFocus.assert_not_called()


def test_help_does_not_touch_the_parent_after_it_is_destroyed_during_the_nested_reader(monkeypatch):
    view, previous, dialogs, _ = help_view(monkeypatch)
    dialogs.show.side_effect = lambda *args: setattr(view, '_window_alive', False)
    view._help()
    previous.SetFocus.assert_not_called()


def test_non_help_native_keys_keep_their_original_propagation(monkeypatch):
    view, previous, dialogs, factory = help_view(monkeypatch)
    event = Mock()
    event.GetKeyCode.return_value = ord('Q')
    view._key(event)
    event.Skip.assert_called_once_with()
    factory.assert_not_called()
    previous.SetFocus.assert_not_called()


def test_the_real_constructor_binds_the_help_button_and_disables_it_with_the_existing_operation(monkeypatch):
    from tests.ui.test_federated_labels import native_dialog
    view, _ = native_dialog(monkeypatch, [SimpleNamespace(id='current', name='Library')], 'current')
    view.help_button.Bind.assert_called_once_with(view.wx.EVT_BUTTON, view._help)
    view.set_busy(True)
    view.help_button.Enable.assert_any_call(False)
    view.set_busy(False)
    assert view.help_button.Enable.call_args.args == (True,)
