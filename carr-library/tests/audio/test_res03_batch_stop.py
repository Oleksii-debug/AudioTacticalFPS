"""Bounded book selection and partial acknowledgement; no real voice inference."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import threading

import pytest
from carr_library.audio import book_audio as audio, book_batch as batch
from carr_library import operations


@pytest.mark.parametrize('count', [33, 34, 128, 10000])
def test_oversized_iterator_stops_at_first_excess_item(count):
    seen = []
    def items():
        for number in range(count):
            seen.append(number)
            if number > batch.MAX_BOOKS:
                pytest.fail('Read past the first excess item')
            yield object()
    with pytest.raises(ValueError, match='32'):
        batch.select_books(items())
    assert len(seen) == batch.MAX_BOOKS + 1


@pytest.mark.parametrize('value', [None, 42, False, 2.5, object()])
def test_noniterable_selection_is_controlled(value):
    with pytest.raises(ValueError, match='typed book plans'):
        batch.select_books(value)


@pytest.mark.parametrize('value', [[], (), [object()], 'not a plan'])
def test_empty_or_untyped_selection_is_rejected(value):
    with pytest.raises(ValueError, match='typed book plans'):
        batch.select_books(value)


@pytest.mark.parametrize('stop_at', [1, 2, 3])
@pytest.mark.parametrize('phase', ['source', 'cache', 'render', 'export'])
def test_cancelled_part_preserves_prior_acknowledgements(monkeypatch, tmp_path, stop_at, phase):
    rows, calls, state = run_case(monkeypatch, tmp_path, stop_at, phase, True)
    assert [row['index'] for row in rows] == list(range(1, stop_at))
    assert all(row['status'] == 'complete' for row in rows)
    assert state.stopped
    assert not any(index > stop_at for _, index in calls)
    assert [index for action, index in calls if action == 'published'] == list(range(1, stop_at))


@pytest.mark.parametrize('phase', ['source', 'cache', 'render', 'export'])
def test_unexpected_interrupted_error_is_not_swallowed(monkeypatch, tmp_path, phase):
    with pytest.raises(InterruptedError, match='injected'):
        run_case(monkeypatch, tmp_path, 2, phase, False)


@pytest.mark.parametrize('phase', ['source', 'cache', 'render', 'export'])
def test_service_close_preserves_completed_parts(monkeypatch, tmp_path, phase):
    rows, calls, state = run_case(monkeypatch, tmp_path, 2, phase, 'close')
    assert [row['index'] for row in rows] == [1]
    assert [index for action, index in calls if action == 'published'] == [1]
    assert not state.stopped


def test_successful_run_keeps_all_acknowledgements(monkeypatch, tmp_path):
    rows, calls, _ = run_case(monkeypatch, tmp_path, 99, 'source', True)
    assert [row['index'] for row in rows] == [1, 2, 3]
    assert [index for action, index in calls if action == 'published'] == [1, 2, 3]


def run_case(monkeypatch, tmp_path, stop_at, phase, stop_mode):
    service = object.__new__(audio.BookAudioService)
    service._closed = threading.Event()
    service.library = SimpleNamespace(root=tmp_path)
    state = SimpleNamespace(stopped=False, index=0)
    calls = []
    plan = SimpleNamespace(id='plan', fingerprint='plan-fingerprint', parts=(1, 2, 3),
                           job_id=lambda i: str(i), project=lambda i: i)
    review = SimpleNamespace(prepared=True, fingerprint='approved', output_parent=str(tmp_path),
                             parent_identity=(1, 2))
    def check(action, index):
        calls.append((action, index))
        if action == phase and index == stop_at:
            if stop_mode == 'close':
                service._closed.set()
            elif stop_mode:
                state.stopped = True
            raise InterruptedError('injected')
    # The next source guard happens before paths() updates the current index.
    # Use the count of durably acknowledged parts to identify that next part.
    def validate(*args):
        index = 1 + sum(action == 'published' for action, _ in calls)
        check('source', index)
    def paths(identity):
        state.index = int(identity)
        return None, None, tmp_path / identity
    def saved(plan, index, *args, **kwargs):
        check('cache', index)
        return None
    def renderer(project, *args, **kwargs):
        check('render', project)
        return {'run_key': str(project)}
    def exported(plan, index, *args, **kwargs):
        check('export', index)
        calls.append(('published', index))
        return {'status': 'complete', 'destination': str(tmp_path / str(index))}
    service.load = lambda identity: plan
    service.review = lambda *a, **k: review
    service._validate = validate
    service._document = lambda *a: object()
    service.managed = SimpleNamespace(paths=paths)
    service._saved_completion = saved
    service.renderer = renderer
    service.ffmpeg = 'fixture'
    service._engine = lambda: object()
    monkeypatch.setattr(audio, 'resolve_ffmpeg', lambda value: Path(value))
    monkeypatch.setattr(audio, 'project_lock', lambda *a, **k: nullcontext())
    monkeypatch.setattr(audio, 'export_part', exported)
    monkeypatch.setattr(operations, 'ResourceBroker', SimpleNamespace(
        for_app=lambda *a, **k: SimpleNamespace(limits=operations.ResourceLimits())))
    rows = service.run(plan.id, tmp_path, approval='approved', cancelled=lambda: state.stopped)
    return rows, calls, state


def test_actual_multichapter_retry_keeps_first_export_and_render_cache(tmp_path, monkeypatch):
    """Full application + FFmpeg with deterministic synthetic tones, not speech."""
    from collections import Counter
    from hashlib import sha256
    from carr_library.application import LibraryApp
    from tests.audio.test_book_plans import make_plan
    from tests.audio.test_book_batch import services

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Synthetic batch')
    first = app.add_text(workspace, 'Три глави', 'Перша глава. Друга глава. Третя глава.',
                         authors=('Fixture',), language='uk')
    second = app.add_text(workspace, 'Other', 'A different book.',
                          authors=('Fixture',), language='en')
    library = (app, workspace, first, second)
    books, batches, engine = services(library)
    plans = (make_plan(library, mode='sentences'), make_plan(library, item=second))
    assert len(plans[0].parts) == 3
    selection = batch.select_books(plans)
    output = tmp_path / 'exports'
    output.mkdir()
    outputs = (output, output)
    review = batches.review(selection, outputs, plans=plans)
    ready = batches.prepare(selection, outputs, plans=plans, approval=review.fingerprint)
    real_export = audio.export_part
    stopped = False
    def stop_second(plan, index, *args, **kwargs):
        nonlocal stopped
        if plan.id == plans[0].id and index == 2:
            stopped = True
            raise InterruptedError('Injected stop before second export')
        return real_export(plan, index, *args, **kwargs)
    monkeypatch.setattr(audio, 'export_part', stop_second)
    partial = batches.run(selection.id, outputs, approval=ready.fingerprint,
                          cancelled=lambda: stopped)
    assert partial['status'] == 'paused'
    assert len(partial['books']) == 1
    assert [row['index'] for row in partial['books'][0]['items']] == [1]
    path = Path(partial['books'][0]['items'][0]['destination']) / 'master.wav'
    first_hash = sha256(path.read_bytes()).hexdigest()
    calls = Counter(engine.calls)
    assert calls
    monkeypatch.setattr(audio, 'export_part', real_export)
    fresh = batches.review(selection, outputs)
    complete = batches.run(selection.id, outputs, approval=fresh.fingerprint)
    assert complete['status'] == 'complete'
    items = complete['books'][0]['items']
    assert items[0]['reused'] and items[1]['retained_completion']
    assert sha256(path.read_bytes()).hexdigest() == first_hash
    assert all(Counter(engine.calls)[text] == count for text, count in calls.items())
