"""Final Stop callbacks must not dispatch controls for a deselected library."""
from types import SimpleNamespace

import pytest

from carr_library.operations import facade
from carr_library.operations.models import ResourceStateError


ID = 'a' * 32


def setup(tmp_path, monkeypatch):
    root = tmp_path / 'original'
    root.mkdir()
    other = tmp_path / 'other'
    other.mkdir()
    app = SimpleNamespace(root=root)
    broker = SimpleNamespace(root=root / 'runtime/resources',
                             policy_path=root / 'state/operations/resources.json',
                             snapshot=lambda **kwargs: {'synthetic': True})
    dashboard = facade.OperationFacade(app, broker=broker)
    monkeypatch.setattr(facade, 'resource_view', lambda value: value)
    return dashboard, app, root, other


def change_at(app, root, other, *, call, change, stop=False):
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        if calls != call:
            return False
        if change == 'selection':
            app.root = other
        elif change == 'directory':
            root.rename(root.with_name('retained-original'))
            root.mkdir()
        return stop
    return cancelled


def install_control(dashboard, app, root, monkeypatch, kind):
    sent = []
    service = SimpleNamespace(library_root=root, root=root / 'transcription-jobs',
        app=app, store=SimpleNamespace(directory=root / 'state/assistant'),
        control=lambda *args: sent.append(args), cancel=lambda *args: sent.append(args))
    dashboard.services[kind] = service
    monkeypatch.setattr(dashboard, 'get', lambda *args, **kwargs:
        SimpleNamespace(key=kind + ':' + ID, controls=('cancel',)))
    return sent


@pytest.mark.parametrize('kind', ['asr', 'assistant', 'media'])
@pytest.mark.parametrize('change', ['selection', 'directory'])
@pytest.mark.parametrize('call', [1, 2])
def test_control_rejects_scope_change_in_stop_callback(tmp_path, monkeypatch, kind, change, call):
    dashboard, app, root, other = setup(tmp_path, monkeypatch)
    sent = install_control(dashboard, app, root, monkeypatch, kind)
    selections = []
    class ObservedServices(dict):
        def get(self, key):
            selections.append(key)
            return super().get(key)
    dashboard.services = ObservedServices(dashboard.services)
    cancelled = change_at(app, root, other, call=call, change=change)
    with pytest.raises(ResourceStateError, match='selected data directory changed'):
        dashboard.control(kind, ID, 'cancel', cancelled=cancelled)
    assert sent == []
    assert selections == ([] if call == 1 else [kind])


@pytest.mark.parametrize('change', ['selection', 'directory'])
def test_resources_rejects_scope_change_in_final_stop_callback(tmp_path, monkeypatch, change):
    dashboard, app, root, other = setup(tmp_path, monkeypatch)
    with pytest.raises(ResourceStateError, match='selected data directory changed'):
        dashboard.resources(cancelled=change_at(app, root, other, call=2, change=change))


@pytest.mark.parametrize('kind', ['asr', 'assistant', 'media'])
def test_control_dispatches_once_and_does_not_claim_acknowledgment(tmp_path, monkeypatch, kind):
    dashboard, app, root, other = setup(tmp_path, monkeypatch)
    sent = install_control(dashboard, app, root, monkeypatch, kind)
    result = dashboard.control(kind, ID, 'cancel')
    assert result == {'operation_id': kind + ':' + ID, 'action': 'cancel',
                      'requested': True, 'acknowledged': False}
    expected = (ID,) if kind == 'assistant' else (ID, 'stop' if kind == 'asr' else 'cancel')
    assert sent == [expected]


@pytest.mark.parametrize('kind', ['asr', 'assistant', 'media'])
def test_final_stop_remains_primary_and_no_control_is_sent(tmp_path, monkeypatch, kind):
    dashboard, app, root, other = setup(tmp_path, monkeypatch)
    sent = install_control(dashboard, app, root, monkeypatch, kind)
    with pytest.raises(InterruptedError):
        dashboard.control(kind, ID, 'cancel', cancelled=change_at(
            app, root, other, call=2, change='selection', stop=True))
    assert sent == []
