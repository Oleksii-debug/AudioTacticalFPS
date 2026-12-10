"""Reader-specific thermal admission carry; no real GPU, model or playback claim."""
import sys

import pytest

from carr_library.audio import engines
from carr_library.audio.engines import Voice
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.operations.models import ResourceCancelled
from carr_library.operations import thermal
from carr_library.reader.live_speech import (
    SpeechPositionStore, SpeechSelection, SpeechSession, SpeechSettings, text_hash,
)

UUID = 'GPU-01234567-89ab-cdef-0123-456789abcdef'
SOURCE = 'First. Second!'


@pytest.mark.parametrize('fault', ['limit', 'missing'])
def test_reader_thermal_stop_retains_completed_position_and_retries_exact_text(
        tmp_path, monkeypatch, fault):
    root = tmp_path / 'library'
    root.mkdir()
    marker = tmp_path / 'owned-worker-started'
    policy = thermal.ThermalPolicy(UUID, 78)

    def telemetry(_):
        if not marker.exists():
            return 50
        if fault == 'missing':
            raise thermal.ThermalError('Selected NVIDIA thermal telemetry is unavailable; no work started or continued.')
        return 80

    monkeypatch.setattr(thermal, 'read_nvidia_temperature', telemetry)
    monkeypatch.setattr(thermal, '_POLL_SECONDS', .01)
    broker = ResourceBroker.for_app(root, limits=ResourceLimits(
        cpu_slots=1, memory_bytes=64 * 1024**2, thermal=policy))
    calls = []
    stopped = []
    original_stop = engines._stop

    def stop(process):
        # The real native worker remains owned until process cleanup returns.
        assert len(broker.snapshot()['leases']) == 1
        result = original_stop(process)
        stopped.append(True)
        return result

    monkeypatch.setattr(engines, '_stop', stop)

    class NativePcmFixture:
        fail = False

        def voices(self, *, cancelled):
            cancelled()
            return (Voice('fixture:voice', 'Synthetic native PCM', ('en',), 'fixture'),)

        def cache_identity(self, voice, *, cancelled):
            cancelled()
            return {'engine': 'fixture', 'revision': 'synthetic-1', 'voice': voice}

        def synthesize(self, text, output, *, cancelled, **settings):
            calls.append(text)
            script = (
                'import sys,pathlib,time; '
                'data=sys.stdin.buffer.read(); '
                'sys.stdout.buffer.write(bytes([1,0])*800); sys.stdout.buffer.flush(); '
                'pathlib.Path(sys.argv[1]).write_bytes(data); time.sleep(30)'
                if self.fail else
                'import sys; sys.stdin.buffer.read(); '
                'sys.stdout.buffer.write(bytes([1,0])*800); sys.stdout.buffer.flush()'
            )
            engines._run([sys.executable, '-c', script, str(marker)],
                         data=text.encode('utf-8'), cancelled=cancelled,
                         timeout=12, output=output, pcm_rate=8000)
            return output

    engine = NativePcmFixture()
    settings = SpeechSettings('fixture:voice', 'en')

    def make(start):
        return SpeechSession(root, SOURCE, settings,
                             SpeechSelection(start, len(SOURCE)),
                             registry=engine, broker=broker, temporary_parent=tmp_path)

    session = make(0)
    store = SpeechPositionStore(root)
    try:
        first = session.render_next()
        assert first.selection == SpeechSelection(0, 6)
        assert first.text_sha256 == text_hash('First.')
        assert (first.frames, first.sample_rate) == (800, 8000)
        session.release(completed=True)
        assert session.checkpoint()['cursor'] == 6
        durable = store.path.read_bytes()

        engine.fail = True
        with pytest.raises(ResourceCancelled, match='NVIDIA'):
            session.render_next()
        assert marker.read_bytes() == b'Second!'
        assert len(stopped) == 2
        assert broker.snapshot()['leases'] == []
        assert session.cursor == 6 and session.current is None
        assert not list(session.directory.iterdir())
        assert store.path.read_bytes() == durable
        assert store.load(SOURCE)['cursor'] == 6
    finally:
        session.close()

    marker.unlink()
    engine.fail = False
    restored = make(store.load(SOURCE)['cursor'])
    try:
        second = restored.render_next()
        assert second.selection == SpeechSelection(7, 14)
        assert second.text_sha256 == text_hash('Second!')
        assert (second.frames, second.sample_rate) == (800, 8000)
        restored.release(completed=True)
        assert restored.checkpoint()['cursor'] == len(SOURCE)
        assert restored.render_next() is None
    finally:
        restored.close()
    assert calls == ['First.', 'Second!', 'Second!']
    assert len(stopped) == 3 and broker.snapshot()['leases'] == []
