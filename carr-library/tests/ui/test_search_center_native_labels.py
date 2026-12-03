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
    assert view.libraries == libraries
    view.libraries_control.Check.assert_called_once_with(0, True)
    view.query.SetFocus.assert_called_once_with()
