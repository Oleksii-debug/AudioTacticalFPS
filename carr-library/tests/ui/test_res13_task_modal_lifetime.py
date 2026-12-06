"""Exercise the exact dialog close/start handlers at the native modal boundary."""
import ast
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def native(monkeypatch):
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/operations_dialog.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    factory = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                   and n.name == 'create_operations_dialog')
    dialog = next(n for n in factory.body if isinstance(n, ast.ClassDef)
                  and n.name == 'OperationsDialog')
    methods = [n for n in dialog.body if isinstance(n, ast.FunctionDef)
               and n.name in ('live_modal', 'close')]
    show = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                and n.name == 'show_operations')
    queued = []
    wx = SimpleNamespace(ID_CLOSE=42, CallAfter=lambda f, *a: queued.append(lambda: f(*a)))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    node = ast.ClassDef(name='Dialog', bases=[], keywords=[], body=methods, decorator_list=[])
    ns = {'wx': wx}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node, show], type_ignores=[])),
                 str(source), 'exec'), ns)
    d = ns['Dialog']()
    d.shown = d.modal = True
    d.IsShown = lambda: d.shown
    d.IsModal = lambda: d.modal
    d.controller = SimpleNamespace(closed=False, close_pending=False,
                                   close=Mock(return_value=True), refresh=Mock(), dispose=Mock())
    d.CentreOnParent, d.Destroy = Mock(), Mock()
    d.ended = []

    def end_modal(result):
        assert d.shown and d.modal, 'EndModal on hidden or non-modal task window'
        d.ended.append(result)
        d.shown = False  # MSW can remain modal until ShowModal unwinds.

    d.EndModal = end_modal
    ns['create_operations_dialog'] = lambda frame: d
    return d, ns['show_operations'], queued


@pytest.mark.parametrize('state', ['hidden', 'nonmodal', 'disposed'])
def test_stale_close_is_inert(native, state):
    d, _, _ = native
    if state == 'hidden':
        d.shown = False
    elif state == 'nonmodal':
        d.modal = False
    else:
        d.controller.closed = True
    d.close()
    d.controller.close.assert_not_called()
    assert d.ended == []


def test_duplicate_close_before_modal_unwind(native):
    d, _, _ = native
    d.close()
    assert d.modal and not d.shown
    d.close()
    assert d.ended == [42]
    d.controller.close.assert_called_once_with()


def test_reentrant_hide_during_controller_close(native):
    d, _, _ = native
    d.controller.close.side_effect = lambda: d.EndModal(42) or True
    d.close()
    assert d.ended == [42]


def test_busy_close_veto_and_later_settlement(native):
    d, _, _ = native
    event = Mock()
    event.CanVeto.return_value = True
    d.controller.close.return_value = False
    d.close(event)
    event.Veto.assert_called_once_with()
    assert d.ended == [] and d.shown
    d.controller.close.return_value = True
    d.close()
    assert d.ended == [42]


@pytest.mark.parametrize('state', ['hidden', 'closing', 'disposed', 'normal', 'refresh-hides'])
def test_deferred_start_and_ready_respect_modal_lifetime(native, state):
    d, show, queued = native
    ready = Mock()

    def modal():
        if state == 'hidden':
            d.shown = False
        elif state == 'closing':
            d.controller.close_pending = True
        elif state == 'disposed':
            d.controller.closed = True
        elif state == 'refresh-hides':
            d.controller.refresh.side_effect = lambda: d.EndModal(42)
        for callback in list(queued):
            callback()
        return 42

    d.ShowModal = modal
    assert show(object(), on_ready=ready) == 42
    if state in ('normal', 'refresh-hides'):
        d.controller.refresh.assert_called_once_with()
    else:
        d.controller.refresh.assert_not_called()
    if state == 'normal':
        ready.assert_called_once_with(d)
    else:
        ready.assert_not_called()
    d.controller.dispose.assert_called_once_with()
    d.Destroy.assert_called_once_with()
