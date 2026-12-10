"""One actual allowance covers a book/batch, including retained output and export.

ToneEngine emits synthetic PCM; these are real FFmpeg/checkpoint/resource tests,
not qualification of a speech model, physical playback or listening quality.
"""
from dataclasses import replace
from pathlib import Path
from threading import Event
import time

import pytest

from carr_library.audio import book_audio, book_batch, jobs
from carr_library.operations import ResourceBroker
from tests.audio.test_book_plans import library
from tests.audio.test_res03_book_error_receipts import prepare


def budget(library, seconds):
    broker = ResourceBroker.for_app(library[0].root)
    broker.configure(replace(broker.limits, production_seconds=seconds))
    return broker


@pytest.mark.parametrize('route', ['book', 'batch'])
def test_real_elapsed_allowance_stops_next_part_or_book_and_resume_reuses_export(
        library, tmp_path, route):
    s = prepare(library, tmp_path, chapters=route == 'book', books=2 if route == 'batch' else 1)
    # The pinned Windows FFmpeg is much larger than the local Linux executable.
    # Its real repeated identity checks belong to this same finite allowance;
    # leave enough time to acknowledge the first export before testing expiry.
    allowance_seconds = 60
    broker = budget(library, allowance_seconds)
    first = s.plans[0]
    started = time.monotonic()
    waited = []

    def progress(message):
        selected = ('Part 2/' if route == 'book' else 'Book 2/2: Part 1/')
        if message.startswith(selected) and not waited:
            # A real slow observer after the first durable export consumes the
            # SAME invocation's allowance; no synthetic clock/renderer/lease.
            waited.append(time.monotonic() - started)
            time.sleep(max(0, allowance_seconds + .1 - (time.monotonic() - started)))

    if route == 'book':
        rows = s.books.run(first.id, s.output, approval=s.ready.books[0].fingerprint,
                           progress=progress)
        items = list(rows)
    else:
        result = s.batches.run(s.batch.id, s.outputs, approval=s.ready.fingerprint,
                               progress=progress)
        items = [item for row in result['books'] for item in row['items']]
    elapsed = time.monotonic() - started
    print({'route': route, 'budget_seconds': allowance_seconds, 'elapsed_seconds': elapsed,
           'observer_reached_seconds': waited,
           'accepted_parts': len(items), 'synthetic_speech_calls': len(s.engine.calls)})
    assert waited and waited[0] < allowance_seconds
    assert allowance_seconds <= elapsed < allowance_seconds + 14
    if route == 'batch':
        assert result['status'] == 'paused'
    assert len(items) == 1 and items[0]['index'] == 1
    assert len(s.engine.calls) == 1
    assert broker.snapshot()['leases'] == []
    target = Path(items[0]['destination'])
    retained = {path.name: jobs.sha256_file(path) for path in target.iterdir()}
    assert 'complete.json' in retained and 'master.wav' in retained
    broker.configure(replace(broker.limits, production_seconds=120))
    if route == 'book':
        fresh = s.books.review(first, s.output)
        resumed = s.books.run(first.id, s.output, approval=fresh.fingerprint)
        assert len(resumed) == len(first.parts)
        assert resumed[0]['retained_completion'] and resumed[0]['reused']
        assert len(s.engine.calls) == len(first.parts)
    else:
        fresh = s.batches.review(s.batch, s.outputs)
        resumed = s.batches.run(s.batch.id, s.outputs, approval=fresh.fingerprint)
        assert resumed['status'] == 'complete'
        assert resumed['books'][0]['items'][0]['retained_completion']
        assert len(s.engine.calls) == 2
    assert {path.name: jobs.sha256_file(path) for path in target.iterdir()} == retained
    assert ResourceBroker.for_app(library[0].root).snapshot()['leases'] == []


@pytest.mark.parametrize('route', ['book', 'batch'])
def test_policy_preflight_consumes_allowance_before_saved_plan_read(
        library, tmp_path, monkeypatch, route):
    s = prepare(library, tmp_path)
    broker = budget(library, 5)
    clock = [100.]
    monkeypatch.setattr(book_audio, '_book_clock', lambda: clock[0])
    original = ResourceBroker.for_app

    def open_broker(cls, *args, **kwargs):
        result = original(*args, **kwargs)
        clock[0] = 105.
        return result

    monkeypatch.setattr(ResourceBroker, 'for_app', classmethod(open_broker))
    service = s.books if route == 'book' else s.batches
    monkeypatch.setattr(service, 'load', lambda *args: pytest.fail('Read after preflight expiry'))
    with pytest.raises(InterruptedError):
        if route == 'book':
            service.run(s.plans[0].id, s.output, approval=s.ready.books[0].fingerprint)
        else:
            service.run(s.batch.id, s.outputs, approval=s.ready.fingerprint)
    assert s.engine.calls == [] and list(s.output.iterdir()) == []
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('mode', ['deadline', 'manual-stop', 'disabled'])
def test_retained_export_pure_query_keeps_deadline_stop_and_disabled_policy(
        library, tmp_path, monkeypatch, mode):
    s = prepare(library, tmp_path)
    plan = s.plans[0]
    s.books.run(plan.id, s.output, approval=s.ready.books[0].fingerprint)
    original_calls = tuple(s.engine.calls)
    destination = tmp_path / 'second-reviewed-export'
    destination.mkdir()
    reviewed = s.books.review(plan, destination)
    broker = budget(library, 0 if mode == 'disabled' else 5)
    clock = [100.]
    monkeypatch.setattr(book_audio, '_book_clock', lambda: clock[0])
    stop, observers, pure_checks = Event(), [], []

    def observer():
        observers.append(True)
        return stop.is_set()

    original = book_audio.export_part

    def export(*args, **kwargs):
        assert not kwargs['content_cancelled']()
        clock[0] = 105.
        if mode == 'manual-stop':
            clock[0] = 101.
            stop.set()
        observed = len(observers)
        assert bool(kwargs['content_cancelled']()) is (mode != 'disabled')
        assert len(observers) == observed, 'Final content query ran an arbitrary observer'
        pure_checks.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(book_audio, 'export_part', export)
    rows = s.books.run(plan.id, destination, approval=reviewed.fingerprint,
                        cancelled=observer, content_cancelled=stop.is_set)
    assert pure_checks == [True] and tuple(s.engine.calls) == original_calls
    if mode == 'disabled':
        assert len(rows) == 1 and rows[0]['retained_completion']
        assert (Path(rows[0]['destination']) / 'complete.json').is_file()
    else:
        assert rows == () and list(destination.iterdir()) == []
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('route', ['book', 'batch'])
def test_expiry_after_last_acknowledged_export_retains_completion(
        library, tmp_path, monkeypatch, route):
    s = prepare(library, tmp_path)
    # Only the outer book clock is synthetic. The nested production clock and
    # FFmpeg work stay real, so they need enough finite time to reach this fence.
    allowance_seconds = 60
    budget(library, allowance_seconds)
    clock = [100.]
    monkeypatch.setattr(book_audio, '_book_clock', lambda: clock[0])
    original = book_audio.export_part

    def export(*args, **kwargs):
        result = original(*args, **kwargs)
        clock[0] = 100. + allowance_seconds
        return result

    monkeypatch.setattr(book_audio, 'export_part', export)
    if route == 'book':
        rows = s.books.run(s.plans[0].id, s.output, approval=s.ready.books[0].fingerprint)
    else:
        result = s.batches.run(s.batch.id, s.outputs, approval=s.ready.fingerprint)
        assert result['status'] == 'complete' and result['stored']['scan_completed'] is False
        rows = result['books'][0]['items']
    assert len(rows) == 1 and rows[0]['status'] == 'complete'
    assert (Path(rows[0]['destination']) / 'complete.json').is_file()
    assert ResourceBroker.for_app(library[0].root).snapshot()['leases'] == []
