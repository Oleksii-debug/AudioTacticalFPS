"""Real owned voice children retain primary failures through stream cleanup.

Only the terminal cleanup failure is injected. The accepted manifest, worker,
native child, PCM protocol, process-family stop, threads and pipes are real.
"""
import threading

import pytest

from carr_library.audio import engines
from tests.audio.test_dordiai_discovery import installed
from tests.audio.test_dordiai_native_child import VOICE, native_installation, no_live_child


class ObservedPipe:
    def __init__(self, stream, name, child, events, failure=None):
        self.stream, self.name, self.child = stream, name, child
        self.events, self.failure = events, failure

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def close(self):
        assert self.child._carr_family_quiescent is True
        assert self.child.poll() is not None
        self.events.append('close-' + self.name)
        try:
            self.stream.close()
        finally:
            if self.failure is not None:
                raise self.failure


@pytest.fixture
def observed_render(installed, tmp_path, monkeypatch):
    children, pipes, errors, events, threads = [], {}, [], [], []
    actual_start = engines.start_owned_process
    actual_stop = engines._stop
    actual_join = threading.Thread.join

    def run(*, primary=None, close_failures=None, join_failure=None, stop_failure=None):
        provider, record, _, _ = native_installation(
            installed, tmp_path, monkeypatch, mode='block' if primary is not None else 'audio')
        provider.voices()
        close_failures = close_failures or {}

        def launch(command, **options):
            child = actual_start(command, **options)
            children.append(child)
            errors.append(options['stderr'])
            for name in ('stdin', 'stdout'):
                pipe = ObservedPipe(getattr(child, name), name, child, events,
                                    close_failures.get(name))
                pipes[name] = pipe
                setattr(child, name, pipe)
            return child

        def stop(child):
            assert child is children[0]
            result = actual_stop(child)
            events.append('family-stopped')
            if stop_failure is not None:
                raise stop_failure
            return result

        def join(thread, *args, **kwargs):
            result = actual_join(thread, *args, **kwargs)
            if thread.name in ('dordiai-voices request writer', 'dordiai-voices PCM reader'):
                threads.append(thread)
                assert not thread.is_alive()
                label = 'writer' if thread.name.endswith('writer') else 'reader'
                events.append('join-' + label)
                if join_failure is not None and join_failure[0] == label:
                    raise join_failure[1]
            return result

        def cancelled():
            if primary is not None and record.exists():
                raise primary
            return False

        monkeypatch.setattr(engines, 'start_owned_process', launch)
        monkeypatch.setattr(engines, '_stop', stop)
        monkeypatch.setattr(threading.Thread, 'join', join)
        target = tmp_path / 'published.wav'

        def invoke():
            return provider.synthesize('Public synthetic cleanup text.', target,
                                       voice=VOICE, language='ru', cancelled=cancelled)

        def settled(*, published=False):
            assert len(children) == 1 and children[0].poll() is not None
            assert children[0]._carr_family_quiescent is True
            no_live_child(record)
            assert events.count('family-stopped') == 1
            assert events.count('close-stdin') == events.count('close-stdout') == 1
            assert all(pipe.stream.closed for pipe in pipes.values())
            assert len(errors) == 1 and errors[0].closed
            assert len(threads) == 2 and all(not thread.is_alive() for thread in threads)
            assert target.is_file() is published
            assert not list(tmp_path.glob('.speech-*'))

        return invoke, settled

    try:
        yield run
    finally:
        # A failing pre-fix assertion still leaves no fixture-owned live child or
        # descriptors. This cleanup is separate from the observed adapter path.
        for child in children:
            actual_stop(child)
        for thread in threads:
            actual_join(thread, timeout=2)
        for pipe in pipes.values():
            if not pipe.stream.closed:
                pipe.stream.close()


@pytest.mark.parametrize('kind', ['stop', 'engine', 'timeout'])
@pytest.mark.parametrize('pipe', ['stdin', 'stdout'])
def test_primary_failure_keeps_its_identity_and_both_pipes_are_closed(observed_render, kind, pipe):
    primary = {'stop': InterruptedError, 'engine': engines.EngineUnavailable,
               'timeout': TimeoutError}[kind]('original operation failure')
    cleanup = BrokenPipeError('terminal pipe cleanup failure')
    invoke, settled = observed_render(primary=primary, close_failures={pipe: cleanup})
    with pytest.raises(type(primary)) as caught:
        invoke()
    assert caught.value is primary
    assert any(pipe in note and 'BrokenPipeError' in note for note in primary.__notes__)
    settled()


@pytest.mark.parametrize('pipe', ['stdin', 'stdout'])
def test_successful_protocol_does_not_hide_pipe_cleanup_failure(observed_render, pipe):
    cleanup = BrokenPipeError('terminal pipe cleanup failure')
    invoke, settled = observed_render(close_failures={pipe: cleanup})
    with pytest.raises(BrokenPipeError) as caught:
        invoke()
    assert caught.value is cleanup
    settled()


@pytest.mark.parametrize('has_primary', [False, True], ids=['successful-protocol', 'original-stop'])
def test_both_close_failures_remain_observable_and_do_not_abort_cleanup(observed_render, has_primary):
    primary = InterruptedError('original Stop') if has_primary else None
    first, second = BrokenPipeError('stdin terminal failure'), OSError('stdout terminal failure')
    invoke, settled = observed_render(primary=primary, close_failures={'stdin': first, 'stdout': second})
    expected = primary if has_primary else first
    with pytest.raises(type(expected)) as caught:
        invoke()
    assert caught.value is expected
    assert any('stdout' in note and 'OSError' in note for note in expected.__notes__)
    if has_primary:
        assert any('stdin' in note and 'BrokenPipeError' in note for note in primary.__notes__)
    settled()


@pytest.mark.parametrize('has_primary', [False, True], ids=['successful-protocol', 'original-stop'])
@pytest.mark.parametrize('thread', ['writer', 'reader'])
def test_join_error_keeps_primary_and_still_closes_each_stopped_pipe(observed_render, has_primary, thread):
    primary = InterruptedError('original Stop') if has_primary else None
    cleanup = RuntimeError('terminal join failure')
    invoke, settled = observed_render(primary=primary, join_failure=(thread, cleanup))
    expected = primary if has_primary else cleanup
    with pytest.raises(type(expected)) as caught:
        invoke()
    assert caught.value is expected
    if has_primary:
        assert any(thread in note and 'RuntimeError' in note for note in primary.__notes__)
    settled()


@pytest.mark.parametrize('has_primary', [False, True], ids=['successful-protocol', 'original-stop'])
@pytest.mark.parametrize('kind', [RuntimeError, KeyboardInterrupt], ids=['error', 'interrupt'])
def test_error_after_actual_family_stop_keeps_primary_and_cleans_all_pipes(observed_render, has_primary, kind):
    primary = InterruptedError('original Stop') if has_primary else None
    cleanup = kind('terminal owned-family failure')
    invoke, settled = observed_render(primary=primary, stop_failure=cleanup)
    expected = primary if has_primary else cleanup
    with pytest.raises(type(expected)) as caught:
        invoke()
    assert caught.value is expected
    if has_primary:
        assert any('family' in note and kind.__name__ in note for note in primary.__notes__)
    settled()


def test_successful_render_closes_both_streams_after_actual_family_stop(observed_render):
    invoke, settled = observed_render()
    assert invoke().is_file()
    settled(published=True)
