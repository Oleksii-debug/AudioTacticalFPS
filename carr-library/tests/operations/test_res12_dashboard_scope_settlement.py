"""Task observations must settle against the same selected library, even offline."""
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.operations import facade
from carr_library.operations.models import ResourceStateError


IDENTITY = 'a' * 32


def setup_dashboard(tmp_path):
    root = tmp_path / 'original'
    root.mkdir()
    other = tmp_path / 'other'
    other.mkdir()
    checkpoint = root / 'import-requests' / (IDENTITY + '.json')
    checkpoint.parent.mkdir()
    checkpoint.write_text('{}', encoding='utf-8')
    app = SimpleNamespace(root=root)
    dashboard = facade.OperationFacade(app)
    value = facade.OperationView('document', IDENTITY, None, 'running',
                                 0, 1, '', '', (), checkpoint.name)
    return app, dashboard, other, value


def invoke(dashboard, route, **kwargs):
    if route == 'get':
        return dashboard.get('document', IDENTITY, **kwargs)
    return dashboard.list(**kwargs)


@pytest.mark.parametrize('route', ['get', 'list'])
def test_scope_change_after_authorization_prevents_checkpoint_read(tmp_path, monkeypatch, route):
    app, dashboard, other, value = setup_dashboard(tmp_path)
    monkeypatch.setattr(dashboard, '_authorize', lambda _: setattr(app, 'root', other))
    monkeypatch.setattr(dashboard, '_read_view',
                        lambda *args: pytest.fail('Deselected library was read.'))
    with pytest.raises(ResourceStateError, match='selected data directory changed'):
        invoke(dashboard, route, workspace='example')


@pytest.mark.parametrize('route', ['get', 'list'])
@pytest.mark.parametrize('change', ['selection', 'directory-identity'])
def test_offline_observation_rejects_late_library_change(tmp_path, monkeypatch, route, change):
    app, dashboard, other, value = setup_dashboard(tmp_path)
    root = Path(app.root)
    def read(*args):
        if change == 'selection':
            app.root = other
        return value
    monkeypatch.setattr(dashboard, '_read_view', read)
    if change == 'directory-identity':
        # Replace after list's scandir handle closes (also on Windows).
        original_live = dashboard._live
        def settle(values, *, cancelled):
            root.rename(tmp_path / 'retained-original')
            root.mkdir()
            return original_live(values, cancelled=cancelled)
        monkeypatch.setattr(dashboard, '_live', settle)
    with pytest.raises(ResourceStateError, match='selected data directory changed'):
        invoke(dashboard, route)


@pytest.mark.parametrize('route', ['get', 'list'])
def test_initial_stop_precedes_scope_access(tmp_path, monkeypatch, route):
    _, dashboard, _, _ = setup_dashboard(tmp_path)
    monkeypatch.setattr(dashboard, '_validate_scope',
                        lambda: pytest.fail('Cancelled dashboard accessed the selected library.'))
    with pytest.raises(InterruptedError):
        invoke(dashboard, route, cancelled=lambda: True)


@pytest.mark.parametrize('route', ['get', 'list'])
def test_stop_during_scope_validation_precedes_authorization(tmp_path, monkeypatch, route):
    _, dashboard, _, _ = setup_dashboard(tmp_path)
    stop = Event()
    monkeypatch.setattr(dashboard, '_validate_scope', stop.set)
    monkeypatch.setattr(dashboard, '_authorize',
                        lambda _: pytest.fail('Cancelled dashboard opened workspace.'))
    with pytest.raises(InterruptedError):
        invoke(dashboard, route, workspace='example', cancelled=stop.is_set)


@pytest.mark.parametrize('route', ['get', 'list'])
def test_unchanged_offline_observation_retains_unknown_liveness(tmp_path, monkeypatch, route):
    _, dashboard, _, value = setup_dashboard(tmp_path)
    monkeypatch.setattr(dashboard, '_read_view', lambda *args: value)
    result = invoke(dashboard, route)
    assert result == (value if route == 'get' else (value,))
    assert value.live is None


@pytest.mark.parametrize('route', ['get', 'list'])
@pytest.mark.parametrize('change', ['selection', 'directory-identity'])
def test_final_false_stop_callback_cannot_return_stale_observation(tmp_path, monkeypatch, route, change):
    app, dashboard, other, value = setup_dashboard(tmp_path)
    root = Path(app.root)
    monkeypatch.setattr(dashboard, '_read_view', lambda *args: value)
    real_live = dashboard._live
    real_validate = dashboard._validate_scope
    inside = False
    settled = False
    changed = False

    def live(values, *, cancelled):
        nonlocal inside
        inside = True
        return real_live(values, cancelled=cancelled)

    def validate():
        nonlocal settled
        real_validate()
        if inside:
            settled = True

    def stop():
        nonlocal changed
        if settled and not changed:
            changed = True
            if change == 'selection':
                app.root = other
            else:
                root.rename(tmp_path / 'old-final-root')
                root.mkdir()
        return False

    monkeypatch.setattr(dashboard, '_live', live)
    monkeypatch.setattr(dashboard, '_validate_scope', validate)
    with pytest.raises(ResourceStateError, match='selected data directory changed'):
        invoke(dashboard, route, cancelled=stop)
    assert changed
