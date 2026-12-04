"""A refused Resume must retain the active execution's durable Stop request."""
from threading import Event, Thread

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Scope


def _queued(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    service = AssistantService(app)
    identity = service.submit(service.preview('List libraries', Scope()))
    return app, service, identity


@pytest.mark.parametrize('command', ['pause', 'cancel'])
@pytest.mark.parametrize('reopened', [False, True], ids=['same-service', 'reopened-service'])
def test_refused_concurrent_resume_retains_active_stop(tmp_path, monkeypatch, command, reopened):
    app, service, identity = _queued(tmp_path)
    entered, release = Event(), Event()
    dispatched, reports, errors = [], [], []
    original = service._execute

    def held_execute(step, scope, record, checkpoint, persist, cancelled, progress, index):
        entered.set()
        if not release.wait(10):
            raise RuntimeError('The test did not release its owned worker.')
        if cancelled():
            raise InterruptedError('The active operation observed its Stop request.')
        dispatched.append(step.tool)
        return original(step, scope, record, checkpoint, persist, cancelled, progress, index)

    monkeypatch.setattr(service, '_execute', held_execute)

    def run():
        try:
            reports.append(service.run(identity))
        except BaseException as error:
            errors.append(error)

    worker = Thread(target=run)
    worker.start()
    try:
        assert entered.wait(10)
        getattr(service, command)(identity)
        marker = service.store.path(identity).with_suffix('.control.json')
        marker_before = marker.read_bytes()
        checkpoint_before = service.store.path(identity).read_bytes()
        challenger = AssistantService(app) if reopened else service
        with pytest.raises(RuntimeError, match='already running'):
            challenger.resume(identity)
        observed_control = service.store.control(identity)
        observed_marker = marker.read_bytes() if marker.exists() else None
        assert service.store.path(identity).read_bytes() == checkpoint_before
    finally:
        release.set()
        worker.join(10)
    assert not worker.is_alive() and not errors
    assert observed_control == command
    assert observed_marker == marker_before
    assert not dispatched
    assert len(reports) == 1
    assert reports[0].status == ('cancelled' if command == 'cancel' else 'paused')
    assert reports[0].completed == 0


@pytest.mark.parametrize('command', ['pause', 'cancel'])
def test_refused_reentrant_resume_does_not_dispatch_after_stop(tmp_path, monkeypatch, command):
    _, service, identity = _queued(tmp_path)
    observations, dispatches = [], []
    original = service._execute

    def execute(*args):
        dispatches.append(True)
        return original(*args)

    def progress(done, total, state):
        if state != 'library.list':
            return
        getattr(service, command)(identity)
        with pytest.raises(RuntimeError, match='already running'):
            service.resume(identity)
        observations.append(service.store.control(identity))

    monkeypatch.setattr(service, '_execute', execute)
    report = service.run(identity, progress=progress)
    assert observations == [command]
    assert not dispatches
    assert report.status == ('cancelled' if command == 'cancel' else 'paused')


@pytest.mark.parametrize('command', ['pause', 'cancel'])
def test_invalid_resume_arguments_leave_stop_and_checkpoint_unchanged(tmp_path, command):
    _, service, identity = _queued(tmp_path)
    getattr(service, command)(identity)
    path = service.store.path(identity)
    marker = path.with_suffix('.control.json')
    checkpoint_before, marker_before = path.read_bytes(), marker.read_bytes()
    with pytest.raises(TypeError, match='unexpected keyword'):
        service.resume(identity, unsupported_execution_option=True)
    assert path.read_bytes() == checkpoint_before
    assert marker.exists() and marker.read_bytes() == marker_before


@pytest.mark.parametrize('command', ['pause', 'cancel'])
def test_admitted_resume_clears_stop_inside_the_execution_lock(tmp_path, monkeypatch, command):
    app, service, identity = _queued(tmp_path)
    getattr(service, command)(identity)
    original = service.store.clear_control
    observations = []

    def clear_while_owned(selected):
        challenger = AssistantService(app)
        with pytest.raises(RuntimeError, match='already running'):
            with challenger.store.lock(selected):
                pytest.fail('Resume must own its actual job lock before clearing Stop.')
        observations.append(service.store.control(selected))
        original(selected)

    monkeypatch.setattr(service.store, 'clear_control', clear_while_owned)
    report = service.resume(identity)
    assert observations == [command]
    assert report.status == 'complete' and report.completed == 1
    assert not service.store.path(identity).with_suffix('.control.json').exists()
