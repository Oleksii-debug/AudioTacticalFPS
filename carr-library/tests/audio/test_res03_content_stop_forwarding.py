"""Exercise real caller chains with a bounded renderer boundary, without synthesis."""
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.audio import production
from carr_library.audio.book_batch import BookBatchService
from carr_library.audio.jobs import RenderCancelled
from tests.audio.test_res03_render_stop import context as book_context


@pytest.mark.parametrize('route', ['book', 'batch'])
@pytest.mark.parametrize('signal', ['event', 'explicit', 'close'])
def test_book_callers_preserve_pure_stop_before_wrapping(book_context, monkeypatch, route, signal):
    case = book_context
    books = case.service
    books.renderer = None
    observed = []
    observer_calls = []

    def observer():
        observer_calls.append('observer')
        return case.stopped.is_set()

    cancelled = case.stopped.is_set if signal == 'event' else observer
    options = {'content_cancelled': case.stopped.is_set} if signal == 'explicit' else {}

    def query_is_pure(query):
        before = len(observer_calls)
        assert query() is False
        assert query() is False
        assert len(observer_calls) == before

    def saved(*args, content_cancelled, **kwargs):
        query_is_pure(content_cancelled)
        observed.append('saved')
        return None

    def render(*args, content_cancelled, **kwargs):
        query_is_pure(content_cancelled)
        observed.append('render')
        before = len(observer_calls)
        (books._closed if signal == 'close' else case.stopped).set()
        assert content_cancelled() is True
        assert len(observer_calls) == before
        raise RenderCancelled('Stop observed inside the content fence')

    monkeypatch.setattr(books, '_saved_completion', saved)
    monkeypatch.setattr(production, 'render_project', render)
    if route == 'book':
        result = books.run('plan', case.dest, approval='review', cancelled=cancelled, **options)
        assert result == ()
    else:
        batch = SimpleNamespace(id='batch', fingerprint='batch-fingerprint')
        plan = books.load('plan')
        review = books.review(plan, case.dest)
        groups = BookBatchService.__new__(BookBatchService)
        groups.books = books
        groups.load = lambda identity: batch
        groups.plans = lambda *a, **k: (plan,)
        groups.review = lambda *a, **k: SimpleNamespace(
            prepared=True, fingerprint='approved', books=(review,))
        result = groups.run(batch.id, (case.dest,), approval='approved',
                            cancelled=cancelled, **options)
        assert result['status'] == 'paused'
        assert result['books'] == [{'plan': plan.id, 'items': []}]
    assert observed == ['saved', 'render']
    assert list(case.dest.iterdir()) == []


def test_book_dialog_passes_its_actual_read_only_stop_query():
    from carr_library.ui.book_batch_dialog import BookBatchDialog
    dialog = BookBatchDialog.__new__(BookBatchDialog)
    dialog.cancel = Event()
    dialog.alive, dialog.closing = True, False
    dialog.library, dialog.scope = object(), ('workspace', None)
    dialog.frame = SimpleNamespace(cancel_event=Event(), library=dialog.library,
                                   active=dialog.scope, _closing=False)
    dialog.state = SimpleNamespace(
        snapshot=lambda: (None, SimpleNamespace(id='batch'), (), ()),
        reviewed=SimpleNamespace(prepared=True, fingerprint='approved'))
    dialog.operation_token, dialog.action = 0, 'pause'
    calls = []

    def run(identity, outputs, *, cancelled, content_cancelled, **kwargs):
        assert cancelled == dialog.stopped and content_cancelled == dialog.stopped
        assert content_cancelled() is False
        dialog.frame.cancel_event.set()
        assert content_cancelled() is True
        calls.append(identity)

    dialog.groups = SimpleNamespace(run=run)
    dialog.begin = lambda label, operation, completed, **kwargs: operation()
    dialog.preview(run=True)
    assert calls == ['batch']


@pytest.mark.parametrize('signal', ['event', 'explicit', 'deadline', 'pause', 'cancel'])
def test_assistant_run_reaches_renderer_with_pure_control(tmp_path, monkeypatch, signal):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Plan, Scope, Step
    from carr_library.assistant import production as adapter_module
    from carr_library.assistant import service as service_module
    from carr_library.operations import ResourceBroker

    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'output'
    output.mkdir()
    event, clock = Event(), [1_000_000_000]
    monkeypatch.setattr(service_module, 'perf_counter_ns', lambda: clock[0])
    monkeypatch.setattr(adapter_module, 'resolve_ffmpeg', lambda value: Path('fixture-ffmpeg'))
    monkeypatch.setattr(ResourceBroker, 'for_app', staticmethod(lambda *a, **k: object()))
    observer_calls, seen = [], []

    def observer():
        observer_calls.append('observer')
        return event.is_set()

    def renderer(*args, content_cancelled, **kwargs):
        before = len(observer_calls)
        assert content_cancelled() is False
        assert len(observer_calls) == before
        if signal == 'deadline':
            clock[0] += 1_000_000_000
        elif signal in ('pause', 'cancel'):
            getattr(service, signal)(identity)
        else:
            event.set()
        assert content_cancelled() is True
        assert len(observer_calls) == before
        seen.append('stopped')
        raise RenderCancelled('Pure content control stopped the renderer')

    monkeypatch.setattr(adapter_module, 'render_project', renderer)
    adapter = adapter_module.LocalProduction(app.root, renderer=renderer)
    service = AssistantService(app, production=adapter)
    script = production.parse_script('[pause 0.1]', title='Bounded Stop fixture').to_dict()
    identity = service.submit(Plan(Scope(output_root=output, max_seconds=1),
        (Step('audio.produce', {'script': script}),)))
    options = {'content_cancelled': event.is_set} if signal == 'explicit' else {}
    result = service.run(identity, cancelled=event.is_set if signal == 'event' else observer,
                         **options)
    assert result.status == ('cancelled' if signal == 'cancel' else 'paused'), result.message
    assert result.completed == 0 and result.results == ()
    assert seen == ['stopped'] and list(output.iterdir()) == []


@pytest.mark.parametrize('legacy', ['adapter', 'renderer'])
def test_injected_legacy_production_protocol_is_unchanged(tmp_path, monkeypatch, legacy):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Plan, Scope, Step
    from carr_library.assistant import production as adapter_module

    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'output'
    output.mkdir()
    calls = []

    def old_adapter(arguments, destination, cancelled, progress):
        calls.append('adapter')
        raise RenderCancelled('Legacy adapter cancellation')

    def old_renderer(plan, destination, *, engine, ffmpeg, cancelled, on_status):
        calls.append('renderer')
        raise RenderCancelled('Legacy renderer cancellation')

    monkeypatch.setattr(adapter_module, 'resolve_ffmpeg', lambda value: Path('fixture-ffmpeg'))
    adapter = (old_adapter if legacy == 'adapter' else
               adapter_module.LocalProduction(app.root, renderer=old_renderer))
    service = AssistantService(app, production=adapter)
    script = production.parse_script('[pause 0.1]', title='Legacy Stop fixture').to_dict()
    identity = service.submit(Plan(Scope(output_root=output),
        (Step('audio.produce', {'script': script}),)))
    result = service.run(identity, content_cancelled=Event().is_set)
    assert result.status == 'paused' and result.completed == 0, result.message
    assert calls == [legacy] and list(output.iterdir()) == []
