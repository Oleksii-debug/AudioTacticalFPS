"""Retain real diagnostic files without claiming a native Windows execution."""
import errno
import faulthandler
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    'res08_diagnostic_route', ROOT / 'scripts/windows_res08_native_picker_export.py')
route = importlib.util.module_from_spec(spec)
spec.loader.exec_module(route)


@pytest.fixture
def owned(tmp_path, monkeypatch):
    private, output = tmp_path / 'owned-private', tmp_path / 'retained'
    private.mkdir()
    output.mkdir()
    events = private / 'nvda-events.ndjson'
    events.write_bytes(b'{"sequence":1,"kind":"ready"}\n')
    state = SimpleNamespace(arms=[], cancels=0, stack=None, phase=None)
    original_open = Path.open

    def tracked_open(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        if path.name == 'native-journey-phases.ndjson' and args and args[0] == 'x':
            state.phase = stream
        return stream

    def arm(seconds, *, repeat, file, exit):
        assert not file.closed and os.fstat(file.fileno()).st_size == 0
        state.stack = file
        state.arms.append((seconds, repeat, exit))

    def cancel():
        assert state.stack is not None and not state.stack.closed
        state.cancels += 1

    monkeypatch.setattr(Path, 'open', tracked_open)
    monkeypatch.setattr(route.faulthandler, 'dump_traceback_later', arm)
    monkeypatch.setattr(route.faulthandler, 'cancel_dump_traceback_later', cancel)
    yield SimpleNamespace(private=private, events=events, output=output, state=state,
                          root=tmp_path, arm=arm, cancel=cancel)
    # These tests replace the timer, so a failed-cancel case owns no native writer.
    stream = route._diagnostic_stack_stream
    if stream is not None:
        stream.close()
        route._diagnostic_stack_stream = None


def diagnostics(f):
    return route.retained_journey_diagnostics(f.private, f.events, f.output)


def phases(f):
    path = f.output / 'native-journey-phases.ndjson'
    return [json.loads(row) for row in path.read_text(encoding='utf-8').splitlines()]


def test_live_link_sees_flushed_append_and_survives_original_unlink(owned):
    f = owned
    with diagnostics(f):
        live = f.output / 'nvda-live-events.ndjson'
        assert os.path.samefile(f.events, live)
        with f.events.open('ab') as observer:
            observer.write(b'{"sequence":2,"kind":"speech"}\n')
            observer.flush()
        expected = f.events.read_bytes()
        assert live.read_bytes() == expected
        # The existing normal finalizer still makes a distinct final transcript.
        final = f.output / 'nvda-events.ndjson'
        shutil.copyfile(f.events, final)
        assert final.read_bytes() == expected and not os.path.samefile(final, live)
        f.events.unlink()
        assert live.read_bytes() == expected
    assert live.read_bytes() == expected
    assert f.state.cancels == 1 and f.state.stack.closed and f.state.phase.closed
    assert route._diagnostic_stack_stream is None


@pytest.mark.parametrize('kind', ['file', 'directory', 'symlink'])
def test_existing_live_destination_is_never_overwritten(owned, kind):
    f = owned
    destination = f.output / 'nvda-live-events.ndjson'
    original = f.root / 'unrelated'
    original.write_bytes(b'existing evidence')
    if kind == 'directory':
        destination.mkdir()
    elif kind == 'symlink':
        destination.symlink_to(original)
    else:
        destination.write_bytes(b'existing evidence')
    with pytest.raises(AssertionError, match='destination already exists'):
        with diagnostics(f):
            pytest.fail('A pre-existing evidence path was accepted')
    assert destination.is_dir() if kind == 'directory' else destination.read_bytes() == b'existing evidence'
    assert original.read_bytes() == b'existing evidence'
    assert f.events.stat().st_nlink == 1 and f.state.arms == []


@pytest.mark.parametrize('kind', ['outside', 'wrong-name', 'symlink', 'shared', 'directory'])
def test_refuse_events_that_are_not_the_plain_owned_unshared_source(owned, kind):
    f = owned
    outside = f.root / 'foreign.ndjson'
    outside.write_bytes(b'foreign evidence')
    source = f.events
    if kind == 'outside':
        source = outside
    elif kind == 'wrong-name':
        source = f.private / 'other.ndjson'
        source.write_bytes(b'wrong path')
    else:
        f.events.unlink()
        if kind == 'symlink':
            f.events.symlink_to(outside)
        elif kind == 'shared':
            os.link(outside, f.events)
        else:
            f.events.mkdir()
    with pytest.raises(AssertionError, match='owned|plain|unshared'):
        with route.retained_journey_diagnostics(f.private, source, f.output):
            pytest.fail('An unowned source was retained')
    assert not list(f.output.iterdir()) and f.state.arms == []
    assert outside.read_bytes() == b'foreign evidence'


def test_cross_volume_link_error_is_explicit_without_copy_fallback(owned, monkeypatch):
    f = owned
    error = OSError(errno.EXDEV, 'cross-device link')

    def refuse(source, destination, *, follow_symlinks):
        assert source == f.events and destination == f.output / 'nvda-live-events.ndjson'
        assert follow_symlinks is False
        raise error

    monkeypatch.setattr(route.os, 'link', refuse)
    with pytest.raises(OSError) as caught:
        with diagnostics(f):
            pytest.fail('Copy fallback hid the hard-link failure')
    assert caught.value is error and any('same-volume' in note for note in error.__notes__)
    assert not list(f.output.iterdir()) and f.events.is_file() and f.state.arms == []


def test_source_replacement_during_link_is_rejected_by_held_identity(owned, monkeypatch):
    f = owned
    replacement = f.private / 'replacement'
    replacement.write_bytes(b'another file')
    link = os.link
    original = f.events.read_bytes()
    handle_refused = False

    def replaced(source, destination, *, follow_symlinks):
        nonlocal handle_refused
        try:
            os.replace(replacement, source)
        except PermissionError:
            # Windows may refuse replacement while our exact descriptor is held.
            handle_refused = True
            raise
        link(source, destination, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(route.os, 'link', replaced)
    with pytest.raises((AssertionError, PermissionError)) as caught:
        with diagnostics(f):
            pytest.fail('A different inode was accepted')
    if handle_refused:
        assert isinstance(caught.value, PermissionError) and f.events.read_bytes() == original
    else:
        assert 'identity' in str(caught.value) and f.events.read_bytes() == b'another file'
    assert not list(f.output.iterdir())
    assert f.state.arms == []


def test_hard_exit_retains_live_prefix_phase_and_periodic_stack_snapshots(owned):
    f = owned
    script = r'''
import importlib.util, os, sys, time
from pathlib import Path
spec = importlib.util.spec_from_file_location('hard_exit_route', sys.argv[1])
route = importlib.util.module_from_spec(spec)
spec.loader.exec_module(route)
private, events, output = map(Path, sys.argv[2:])
# Shorten only this isolated test process's diagnostic cadence, not a native gate.
route.TRACEBACK_INTERVAL_SECONDS = .05
with route.retained_journey_diagnostics(private, events, output) as mark:
    mark('player', 'begin')
    with events.open('ab') as observer:
        observer.write(b'{"sequence":2,"kind":"speech"}\n')
        observer.flush()
    stack = output / 'native-journey-stacks.txt'
    deadline = time.monotonic() + 3
    while stack.read_bytes().count(b'Timeout (') < 2:
        assert time.monotonic() < deadline, 'The independent watchdog did not write its snapshots'
        time.sleep(.02)
    os._exit(17)
'''
    result = subprocess.run([sys.executable, '-B', '-c', script,
        str(ROOT / 'scripts/windows_res08_native_picker_export.py'),
        str(f.private), str(f.events), str(f.output)],
        capture_output=True, timeout=8, check=False)
    assert result.returncode == 17, result.stderr.decode(errors='replace')
    live = f.output / 'nvda-live-events.ndjson'
    expected = f.events.read_bytes()
    assert expected.endswith(b'{"sequence":2,"kind":"speech"}\n')
    assert live.read_bytes() == expected
    f.events.unlink()
    assert live.read_bytes() == expected
    assert [(r['phase'], r['edge']) for r in phases(f)] == [('player', 'begin')]
    assert (f.output / 'native-journey-stacks.txt').read_bytes().count(b'Timeout (') >= 2
    assert not (f.output / 'nvda-events.ndjson').exists()


def test_exact_phase_order_is_flushed_before_each_unmodified_journey_call(owned, monkeypatch):
    f = owned
    native, nvda, support = object(), object(), object()
    report = {'output_directory': str(f.output)}
    called = []

    def action(phase):
        def run(*args, **kwargs):
            assert args == (f.private, f.events, nvda, native, report)
            assert kwargs == {'support': support}
            assert os.path.samefile(f.events, f.output / 'nvda-live-events.ndjson')
            assert (phases(f)[-1]['phase'], phases(f)[-1]['edge']) == (phase, 'begin')
            called.append(phase)
        return run

    monkeypatch.setattr(route.combined, 'continue_route', action('combined'))
    monkeypatch.setattr(route, 'extra_route', action('ui'))
    route.run_journey(action('player'), f.private, f.events, nvda, native, report, support=support)
    rows = phases(f)
    assert called == ['player', 'combined', 'ui']
    assert [(r['phase'], r['edge']) for r in rows] == list(route.PHASE_BOUNDARIES)
    assert [r['sequence'] for r in rows] == list(range(1, 7))
    assert all(r['product_pid'] == os.getpid() for r in rows)
    assert all(a['monotonic_ns'] <= b['monotonic_ns'] for a, b in zip(rows, rows[1:]))
    assert f.state.arms == [(30, True, False)] and f.state.cancels == 1
    assert f.state.stack.closed and f.state.phase.closed


@pytest.mark.parametrize('failed_phase', ['player', 'combined', 'ui'])
def test_phase_failure_is_preserved_and_no_later_stage_or_end_is_recorded(owned, monkeypatch, failed_phase):
    f = owned
    primary = RuntimeError('original ' + failed_phase + ' failure')
    called = []

    def action(phase):
        def run(*args, **kwargs):
            called.append(phase)
            if phase == failed_phase:
                raise primary
        return run

    monkeypatch.setattr(route.combined, 'continue_route', action('combined'))
    monkeypatch.setattr(route, 'extra_route', action('ui'))
    with pytest.raises(RuntimeError) as caught:
        route.run_journey(action('player'), f.private, f.events, object(), object(),
                          {'output_directory': str(f.output)}, support=object())
    assert caught.value is primary
    assert called == ['player', 'combined', 'ui'][:called.index(failed_phase) + 1]
    assert (phases(f)[-1]['phase'], phases(f)[-1]['edge']) == (failed_phase, 'begin')
    assert f.state.cancels == 1 and f.state.stack.closed and f.state.phase.closed


def test_phase_journal_refuses_additional_rows_without_changing_retained_bytes(owned):
    f = owned
    with diagnostics(f) as mark:
        for boundary in route.PHASE_BOUNDARIES:
            mark(*boundary)
        path = f.output / 'native-journey-phases.ndjson'
        accepted = path.read_bytes()
        assert len(accepted) <= 4096
        with pytest.raises(AssertionError, match='bound'):
            mark('ui', 'end')
        assert path.read_bytes() == accepted and len(phases(f)) == 6


def test_stack_descriptor_accepts_actual_faulthandler_dump_and_is_closed_after_cancel(owned):
    f = owned
    with diagnostics(f):
        faulthandler.dump_traceback(file=f.state.stack, all_threads=True)
        assert b'test_stack_descriptor_accepts_actual_faulthandler_dump' in (
            f.output / 'native-journey-stacks.txt').read_bytes()
        assert f.state.arms == [(30, True, False)] and not f.state.stack.closed
    assert f.state.cancels == 1 and f.state.stack.closed


def test_watchdog_setup_failure_still_cancels_and_closes_without_replacing_error(owned, monkeypatch):
    f = owned
    primary = RuntimeError('watchdog setup failed')

    def failed(*args, **kwargs):
        f.arm(*args, **kwargs)
        raise primary

    monkeypatch.setattr(route.faulthandler, 'dump_traceback_later', failed)
    with pytest.raises(RuntimeError) as caught:
        with diagnostics(f):
            pytest.fail('A failed watchdog setup entered the journey')
    assert caught.value is primary
    assert f.state.cancels == 1 and f.state.stack.closed and f.state.phase.closed


@pytest.mark.parametrize('with_primary', [False, True])
def test_failed_watchdog_cancel_keeps_raw_descriptor_owned_and_preserves_primary(owned, monkeypatch, with_primary):
    f = owned
    cleanup = OSError('cannot cancel watchdog')
    primary = KeyboardInterrupt('original journey failure') if with_primary else None
    monkeypatch.setattr(route.faulthandler, 'cancel_dump_traceback_later', lambda: (_ for _ in ()).throw(cleanup))
    with pytest.raises(BaseException) as caught:
        with diagnostics(f):
            if primary is not None:
                raise primary
    assert caught.value is (primary if with_primary else cleanup)
    assert route._diagnostic_stack_stream is f.state.stack and not f.state.stack.closed
    assert os.fstat(f.state.stack.fileno()).st_size == 0 and f.state.phase.closed
    if with_primary:
        assert any('cannot cancel watchdog' in note for note in primary.__notes__)


def test_stack_close_failure_is_added_to_primary_after_timer_cancellation(owned, monkeypatch):
    f = owned
    primary = RuntimeError('primary stage failure')
    with pytest.raises(RuntimeError) as caught:
        with diagnostics(f):
            close = f.state.stack.close

            def failing_close():
                assert f.state.cancels == 1
                close()
                raise OSError('stack close failed')

            monkeypatch.setattr(f.state.stack, 'close', failing_close)
            raise primary
    assert caught.value is primary and any('stack close failed' in note for note in primary.__notes__)
    assert f.state.stack.closed and f.state.phase.closed and route._diagnostic_stack_stream is None
