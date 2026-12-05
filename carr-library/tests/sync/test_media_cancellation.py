"""Portable snapshot Stop reaches the real final retained-media reader."""
from types import SimpleNamespace
from threading import Event

import pytest

from carr_library.application import LibraryApp
from carr_library.sync.service import SyncService
from carr_library.sync import service as sync_service
from carr_library.sync.vault import Vault
from carr_library.ui.portable_sync import PortableSyncController
from tests.storage.test_incremental_media_cancellation import (
    add_completed_media, media_bytes, stop_during_content_read,
)
from tests.ui.test_portable_sync import DeferredExecutor, Dispatcher, View


@pytest.mark.parametrize('operation', ['publish', 'inspect', 'restore'])
def test_controller_stop_reaches_final_retained_media_read(tmp_path, monkeypatch, operation):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Retained portable media')
    add_completed_media(app, tmp_path)
    service = SyncService(app)
    folder, destination = tmp_path / 'portable', tmp_path / 'restored'
    token = service.publish(folder, 'Retained media', None)['token'] if operation != 'publish' else None
    before_media, before_history = media_bytes(app.root), service.list(folder)
    frame = SimpleNamespace(library=app, active=None, _closing=False)
    view, dispatch = View(), Dispatcher()
    controller = PortableSyncController(frame, view, service=service, dispatch=dispatch)
    controller.executor.shutdown(wait=True)
    executor = controller.executor = DeferredExecutor()

    def finish():
        executor.run()
        dispatch.pump(controller)

    try:
        if operation == 'publish':
            controller.refresh(folder)
            finish()
        elif operation == 'restore':
            controller.verify(folder, token)
            finish()
            assert controller.inspection is not None, view.messages

        _, visits, reads = stop_during_content_read(monkeypatch, controller.cancel_event.set)
        native = getattr(service, operation)
        errors = []

        def observed_service(*args, **options):
            try:
                return native(*args, **options)
            except BaseException as error:
                errors.append(error)
                raise

        monkeypatch.setattr(service, operation, observed_service)
        if operation == 'publish':
            controller.publish(folder, 'Retained media', confirmed=True)
        elif operation == 'inspect':
            controller.verify(folder, token)
        else:
            controller.restore(folder, token, destination, confirmed=True)
        finish()

        assert len(errors) == 1 and isinstance(errors[0], InterruptedError), errors
        assert len(visits) == 1 and reads == [1024**2]
        assert media_bytes(app.root) == before_media
        assert service.list(folder) == before_history
        assert not destination.exists()
        assert not list(tmp_path.glob('.carr-portable-restore-*'))
        assert not list(service.cache_root.iterdir())
        assert controller.inspection is None and not controller.running
        assert 'cancelled' in view.messages[-1].lower()
    finally:
        controller.dispose()


@pytest.mark.parametrize('operation', ['publish', 'inspect', 'restore'])
@pytest.mark.parametrize('channel', ['direct-event', 'explicit-pure'])
def test_service_preserves_pure_stop_and_ordinary_observer_boundaries(
        tmp_path, monkeypatch, operation, channel):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Retained portable media')
    add_completed_media(app, tmp_path)
    service = SyncService(app)
    folder, destination = tmp_path / 'portable', tmp_path / 'restored'
    token = service.publish(folder, 'Retained media', None)['token'] if operation != 'publish' else None
    before_media, before_history = media_bytes(app.root), service.list(folder)
    stop, observations = Event(), []
    active, visits, reads = stop_during_content_read(monkeypatch, stop.set)

    def observer():
        assert not active, 'Ordinary snapshot observer entered the final media fence.'
        observations.append(True)
        return False

    queries = ({'cancelled': stop.is_set} if channel == 'direct-event' else
               {'cancelled': observer, 'content_cancelled': stop.is_set})
    with pytest.raises(InterruptedError, match='stopped'):
        if operation == 'publish':
            service.publish(folder, 'Retained media', None, **queries)
        elif operation == 'inspect':
            service.inspect(folder, token, **queries)
        else:
            service.restore(folder, token, destination, **queries)
    assert len(visits) == 1 and reads == [1024**2]
    if channel == 'explicit-pure':
        assert observations
    assert media_bytes(app.root) == before_media
    assert service.list(folder) == before_history
    assert not destination.exists()
    assert not list(tmp_path.glob('.carr-portable-restore-*'))
    assert not list(service.cache_root.iterdir())


def test_resumed_publish_passes_pure_stop_to_cached_backup_validation(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Retained resumable media')
    add_completed_media(app, tmp_path)
    service, stop = SyncService(app), Event()
    folder = tmp_path / 'portable'

    def pause_upload(message):
        if message.startswith('Publishing checkpoint:'):
            stop.set()

    with pytest.raises(InterruptedError):
        service.publish(folder, 'Retained media', None,
                        cancelled=stop.is_set, on_status=pause_upload)
    ready, = service.cache_root.glob('*/ready.json')
    payload, = (ready.parent / 'payload').iterdir()
    saved_ready, saved_payload, saved_media = ready.read_bytes(), payload.read_bytes(), media_bytes(app.root)
    stop.clear()
    native_restore, probes = sync_service.restore_backup, []

    def restored(*args, **options):
        with monkeypatch.context() as patch:
            active, visits, reads = stop_during_content_read(patch, stop.set)
            probes.append((active, visits, reads))
            return native_restore(*args, **options)

    monkeypatch.setattr(sync_service, 'restore_backup', restored)
    with pytest.raises(InterruptedError, match='stopped'):
        service.publish(folder, 'Retained media', None, cancelled=lambda: False,
                        content_cancelled=stop.is_set)
    assert len(probes) == 1 and len(probes[0][1]) == 1 and probes[0][2] == [1024**2]
    assert ready.read_bytes() == saved_ready and payload.read_bytes() == saved_payload
    assert media_bytes(app.root) == saved_media
    assert Vault.open_existing(folder).head() is None
    assert list(service.cache_root.iterdir()) == [ready.parent]
