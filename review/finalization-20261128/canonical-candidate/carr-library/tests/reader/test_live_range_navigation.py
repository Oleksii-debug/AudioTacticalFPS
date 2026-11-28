"""Current SpeechSession source-range repetition and monotonic sleep.

Synthetic PCM proves exact dispatch and ownership. One child case launches the
real selected Python process through the current owned-family runner; no speech
quality or physical-output claim is made.
"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
from pathlib import Path
from threading import Event
from time import monotonic
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import capture_process
from carr_library.audio.capture_types import AudioBudget
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.reader.live_speech import (
    SpeechPositionStore, SpeechSelection, SpeechSession, SpeechSettings,
    checked_sleep_seconds,
)
from carr_library.reader.reading_desk import ReadingDesk
from tests.reader.test_live_speech import PcmEngine


@pytest.fixture
def source_session(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Current repeated source')
    middle = ('Čítanie 😀 e\u0301 ' * 190) + 'last'
    source = 'Prefix never selected. ' + middle + ' Suffix never selected.'
    book = app.add_text(workspace, 'Exact source for A–B', source)
    assert book['state'] == 'complete'
    desk = ReadingDesk(app, workspace, book['edition'])
    page = desk.page(1)
    original = app.assets.resolve(book['asset'])
    before = original.read_bytes()
    first, last = source.index(middle), source.index(middle) + len(middle)
    engine = PcmEngine()
    broker = ResourceBroker.for_app(app.root,
        limits=ResourceLimits(cpu_slots=1, memory_bytes=64 * 1024**2))
    value = SpeechSession(app.root, source, SpeechSettings('fixture:voice', 'en'),
        SpeechSelection(first, last), registry=engine, broker=broker,
        location=page.location, validate_source=lambda: desk.validate(page.location),
        repeat=True, temporary_parent=tmp_path)
    try:
        yield value, engine, broker, app, workspace, original, before
    finally:
        value.close()
        if hasattr(app, 'close_search'):
            assert app.close_search()


def one_pass(value):
    pieces, paths = [], []
    for _ in range(20):
        result = value.render_next()
        assert result is not None
        assert value.selection.start <= result.selection.start < result.selection.end <= value.selection.end
        pieces.append((result.selection.start, result.selection.end,
                       value.text[result.selection.start:result.selection.end]))
        paths.append(result.path)
        value.pin_playback()
        value.check_playback()
        assert result.path.is_file()
        value.release(completed=True)
        assert not result.path.exists()
        if result.selection.end == value.selection.end:
            return pieces, paths
    raise AssertionError('A bounded authored source did not finish one pass.')


def test_two_complete_multi_chunk_passes_keep_exact_source_coordinates_and_one_owner(source_session):
    value, engine, broker, app, workspace, original, before = source_session
    directory = value.directory
    initial = value.navigation_status()
    assert initial.repeat and initial.pass_number == 1 and initial.sleep_remaining is None
    first, first_paths = one_pass(value)
    assert len(first) >= 3 and value.navigation_status().pass_number == 1
    second, second_paths = one_pass(value)
    assert second == first and value.navigation_status().pass_number == 2
    assert not set(first_paths) & set(second_paths)
    assert value.directory == directory and list(directory.iterdir()) == []
    assert [text for text, _ in engine.calls] == [part[2] for part in first] * 2
    assert ''.join(''.join(part[2] for part in first).split()) == ''.join(
        value.text[value.selection.start:value.selection.end].split())
    value.checkpoint()
    assert SpeechPositionStore(app.root).load(value.text, value.location)['cursor'] == value.selection.end
    assert original.read_bytes() == before and sha256(before).hexdigest() == value.location.asset_sha256
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('change', ['original', 'workspace', 'voice'])
def test_next_pass_revalidates_actual_original_scope_and_selected_voice(source_session, change):
    value, engine, broker, app, workspace, original, before = source_session
    one_pass(value)
    rendered = len(engine.calls)
    if change == 'original':
        original.write_bytes(before.replace(b'Prefix', b'PREFIX', 1))
        assert original.read_bytes() != before
    elif change == 'workspace':
        app.archive_workspace(workspace)
    else:
        engine.revision = 'different current runtime'
    with pytest.raises((ValueError, PermissionError), match='digest|changed|archived|original'):
        value.render_next()
    assert len(engine.calls) == rendered and value.current is None
    assert value.navigation_status().pass_number == 1
    assert not list(value.directory.iterdir()) and broker.snapshot()['leases'] == []


def test_previous_audio_must_be_released_before_a_repeat_can_render(source_session):
    value, engine, broker, *_ = source_session
    first = value.render_next()
    value.pin_playback()
    with pytest.raises(RuntimeError, match='release'):
        value.render_next()
    assert value.current is first and first.path.exists() and len(engine.calls) == 1
    value.release(completed=False)
    again = value.render_next()
    assert again.selection == first.selection and again.path != first.path
    assert value.navigation_status().pass_number == 1 and value.cursor == value.selection.start
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('seconds', [0, -1, True, '1', float('nan'), float('inf'),
                                      86400.0001, 10**400])
def test_sleep_rejects_unbounded_or_untyped_values_before_creating_a_session(tmp_path, seconds):
    with pytest.raises(ValueError, match='sleep timer'):
        SpeechSession(tmp_path, 'Exact.', SpeechSettings('fixture:voice', 'en'),
            SpeechSelection(0, 6), registry=PcmEngine(), temporary_parent=tmp_path,
            sleep_seconds=seconds)
    assert not list(tmp_path.glob('carr-live-reading-*'))


def test_sleep_changes_only_the_current_owner_and_stop_revokes_repeat(source_session):
    value, engine, broker, *_ = source_session
    assert checked_sleep_seconds(None) is None
    value.set_sleep(86400)
    state = value.navigation_status()
    assert 0 < state.sleep_remaining <= 86400 and state.repeat
    value.set_sleep(None)
    assert value.navigation_status().sleep_remaining is None
    value.cancel_navigation()
    state = value.navigation_status()
    assert not state.repeat and state.sleep_remaining is None
    with pytest.raises(InterruptedError, match='Start a current'):
        value.set_sleep(1)
    with pytest.raises(InterruptedError):
        value.render_next()
    assert engine.calls == [] and broker.snapshot()['leases'] == []


def test_sleep_during_genuine_pcm_render_does_not_publish_or_release_before_worker_settles(source_session):
    value, engine, broker, *_ = source_session
    entered, release = Event(), Event()
    def hold():
        entered.set()
        if not release.wait(5):
            raise TimeoutError('The owned render hold was not released.')
    engine.hook = hold
    with ThreadPoolExecutor(max_workers=1) as worker:
        future = worker.submit(value.render_next)
        try:
            assert entered.wait(5)
            value.set_sleep(.03)
            assert not future.done() and list(value.directory.glob('*.wav'))
            Event().wait(.06)
            with pytest.raises(InterruptedError, match='sleep timer'):
                value.check_navigation()
            assert not future.done() and value.directory.exists()
        finally:
            release.set()
        with pytest.raises(InterruptedError, match='sleep timer'):
            future.result(timeout=5)
    assert value.sleep_expired and value.current is None
    assert not list(value.directory.iterdir()) and broker.snapshot()['leases'] == []
    assert value.cursor == value.selection.start


def test_expired_prepared_excerpt_cannot_advance_a_completion_cursor(source_session):
    value, engine, broker, *_ = source_session
    result = value.render_next()
    value.pin_playback()
    value.set_sleep(.01)
    Event().wait(.03)
    with pytest.raises(InterruptedError, match='sleep timer'):
        value.release(completed=True)
    assert value.current is result and result.path.exists()
    assert value.cursor == value.selection.start
    value.close()
    assert not result.path.exists() and not value.directory.exists()
    assert broker.snapshot()['leases'] == []


def test_sleep_interrupts_actual_owned_child_and_releases_its_family_before_return(tmp_path, monkeypatch):
    from carr_library.audio import windows_job
    processes, marker = [], tmp_path / 'actual-child.pid'
    real_popen, real_job = capture_process.subprocess.Popen, windows_job.JobProcess
    def popen(*args, **kwargs):
        result = real_popen(*args, **kwargs)
        processes.append(result)
        return result
    def job(*args, **kwargs):
        result = real_job(*args, **kwargs)
        processes.append(result)
        return result
    monkeypatch.setattr(capture_process.subprocess, 'Popen', popen)
    monkeypatch.setattr(windows_job, 'JobProcess', job)
    class ChildEngine(PcmEngine):
        def synthesize(self, text, output, *, cancelled, **settings):
            self.calls.append((text, settings))
            armed = False
            def check():
                nonlocal armed
                cancelled()
                if not armed and marker.is_file():
                    assert int(marker.read_text('ascii')) == processes[-1].pid
                    value.set_sleep(.05)
                    armed = True
                return False
            # Publish readiness only after the real child has closed its PID
            # bytes. Existence of write_text's still-empty destination is not
            # evidence that the child has finished writing its identity.
            code = ('import os,pathlib,sys,time; '
                    'target=pathlib.Path(sys.argv[1]); pending=target.with_suffix(".pending"); '
                    'pending.write_text(str(os.getpid()),encoding="ascii"); '
                    'pending.replace(target); time.sleep(30)')
            capture_process.run_process([str(Path(sys.executable).resolve()), '-I', '-B', '-c',
                code, str(marker)], budget=AudioBudget(timeout=5, reserve_disk_bytes=0),
                cancelled=check, watch=(output.parent,), owned_tree=True)
            raise AssertionError('The actual held child must be stopped by the sleep deadline.')
    root = tmp_path / 'library'
    root.mkdir()
    broker = ResourceBroker.for_app(root,
        limits=ResourceLimits(cpu_slots=1, memory_bytes=64 * 1024**2))
    value = SpeechSession(root, 'Actual child.', SpeechSettings('fixture:voice', 'en'),
        SpeechSelection(0, 13), registry=ChildEngine(), broker=broker, temporary_parent=tmp_path,
        repeat=True)
    try:
        with pytest.raises(InterruptedError, match='sleep timer'):
            value.render_next()
        assert len(processes) == 1 and marker.is_file()
        process = processes[0]
        assert process.poll() is not None
        if os.name == 'nt':
            assert not process._job and not process._process.hProcess and not process._members
        else:
            with pytest.raises(ProcessLookupError):
                os.kill(process.pid, 0)
        assert value.current is None and value.cursor == 0
        assert not list(value.directory.iterdir()) and broker.snapshot()['leases'] == []
    finally:
        value.close()
    assert not value.directory.exists()
