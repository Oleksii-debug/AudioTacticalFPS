"""Whole-attempt cooperative deadline, not model or acoustic qualification."""
import json
from dataclasses import replace
from threading import Event

import pytest

from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.operations.policy_backup import decode_policy
from carr_library.operations.thermal import ThermalPolicy
from carr_library.ui.operations_dialog import policy_fields, policy_from_fields
from carr_library.ui.operations_labels import task_text


@pytest.mark.parametrize('bad', [-1, 86401, True, 1.5, '10', None])
def test_invalid_deadline(bad):
    with pytest.raises(ValueError):
        ResourceLimits(production_seconds=bad)


def test_portable_deadline_coexists_with_thermal_and_legacy(tmp_path):
    old = ResourceLimits()
    assert 'production_seconds' not in old.to_dict()
    policy = replace(old, production_seconds=60,
                     thermal=ThermalPolicy('GPU-01234567-89ab-cdef-0123-456789abcdef', 78))
    assert decode_policy(json.dumps({'schema': 'carr-resource-policy/1',
                                    'limits': policy.to_dict()})) == policy
    assert policy_from_fields(**policy_fields(policy), previous=policy) == policy
    fields = policy_fields(policy)
    fields.pop('production_seconds')
    assert policy_from_fields(**fields, previous=policy) == policy
    fields['production_seconds'] = 0
    assert policy_from_fields(**fields, previous=policy) == replace(policy, production_seconds=0)
    broker = ResourceBroker(tmp_path / 'broker', limits=old)
    broker.configure(policy)
    assert ResourceBroker(tmp_path / 'broker').limits == policy
    label = 'Whole audio production time limit in seconds (0 disables)'
    assert task_text('uk', label) != label


def test_preflight_consumes_deadline_before_any_project_publication(tmp_path, monkeypatch):
    clock = [100.]
    monkeypatch.setattr(production, '_production_clock', lambda: clock[0])
    broker = ResourceBroker(tmp_path / 'broker', limits=ResourceLimits(production_seconds=5))
    plan = production.parse_script('Narrator: Test.')
    def source_guard():
        clock[0] = 105.
    project = tmp_path / 'project'
    with pytest.raises(RenderCancelled):
        production.render_project(plan, project, engine=object_with_synth(), ffmpeg=None,
                                  broker=broker, source_guard=source_guard)
    assert not project.exists()
    assert broker.snapshot()['leases'] == []


def object_with_synth():
    class Engine:
        def synthesize(self, *args, **kwargs):
            pytest.fail('synthetic engine must not be invoked')
    return Engine()


@pytest.mark.parametrize('disabled', [False, True])
def test_admission_and_final_pure_query_share_original_deadline(tmp_path, monkeypatch, disabled):
    from carr_library.operations import ResourceRequest
    from carr_library.operations import admission
    clock = [100.]
    monkeypatch.setattr(production, '_production_clock', lambda: clock[0])
    broker = ResourceBroker(tmp_path / 'broker', limits=ResourceLimits(
        production_seconds=0 if disabled else 5))
    stop = Event()
    observer_calls = []
    def observer():
        observer_calls.append(True)
        return stop.is_set()
    def request(*args, **kwargs):
        clock[0] = 104.
        return ResourceRequest()
    monkeypatch.setattr(admission, 'production_request', request)
    def render(plan, root, **kwargs):
        assert not kwargs['cancelled']()
        before = len(observer_calls)
        assert not kwargs['content_cancelled']()
        clock[0] = 105.
        assert bool(kwargs['content_cancelled']()) is not disabled
        assert len(observer_calls) == before
        assert bool(kwargs['cancelled']()) is not disabled
        if not disabled:
            raise RenderCancelled('deadline')
        return 'finished'
    monkeypatch.setattr(production, '_render_locked', render)
    args = (production.parse_script('Narrator: Test.'), tmp_path / 'project')
    options = dict(engine=object_with_synth(), ffmpeg=None, broker=broker,
                   cancelled=observer, content_cancelled=stop.is_set)
    if disabled:
        assert production.render_project(*args, **options) == 'finished'
    else:
        with pytest.raises(RenderCancelled):
            production.render_project(*args, **options)
    assert broker.snapshot()['leases'] == []

def test_measured_whole_attempt_pause_stop_then_resume_with_sealed_pcm(tmp_path):
    """Actual elapsed time, production service, resource lease, PCM and FFmpeg.

    Speech is deterministic synthetic PCM; no real inference or acoustic claim.
    No clock, admission, renderer, or publication functions are patched.
    """
    import math
    import shutil
    import struct
    import time
    import wave
    from pathlib import Path
    from carr_library.audio.ffmpeg import wav_info

    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg, 'An actual local FFmpeg executable is required for this gate.'

    class Tone:
        def __init__(self):
            self.calls = []

        def cache_identity(self, voice):
            return {'fixture': 'res06-measured-deadline-tone-v1', 'voice': voice}

        def synthesize(self, text, output, **settings):
            assert not settings['cancelled']()
            self.calls.append(text)
            frames, rate = 1600, 8000
            frequency = 330 + sum(map(ord, text)) % 200
            with wave.open(str(output), 'wb') as stream:
                stream.setparams((1, 2, rate, frames, 'NONE', 'not compressed'))
                stream.writeframes(b''.join(struct.pack('<h', int(
                    7000 * math.sin(i * 2 * math.pi * frequency / rate)))
                    for i in range(frames)))
            return output

    root = tmp_path / 'project'
    journal = root / 'render-journal.json'
    limits = ResourceLimits(cpu_slots=1, production_seconds=8)
    broker = ResourceBroker(tmp_path / 'broker', limits=limits)
    plan = production.parse_script('[output sample_rate=8000 stems=false]\n'
                                   '# First\nNarrator: One.\n'
                                   '# Second\nNarrator: Two.')
    engine = Tone()
    pause = False
    observed = []
    started = time.monotonic()

    def status(message):
        nonlocal pause
        if 'saved an audio step' in message:
            pause = True
        if 'paused at a safe checkpoint' in message:
            receipt = json.loads(journal.read_text(encoding='utf-8'))
            observed.append((receipt['state'], receipt['completed_steps'],
                             tuple(engine.calls)))
            assert len(broker.snapshot()['leases']) == 1

    # A bounded fallback prevents an implementation regression from hanging CI.
    # It cannot make the test pass: only the real deadline may raise cancellation.
    def pause_requested():
        return pause and time.monotonic() - started < 20

    with pytest.raises(RenderCancelled):
        production.render_project(plan, root, engine=engine, ffmpeg=Path(ffmpeg),
                                  broker=broker, on_status=status,
                                  pause_requested=pause_requested)
    elapsed = time.monotonic() - started
    assert 8 <= elapsed < 20, elapsed
    assert observed == [('paused', 1, ('One.',))]
    cancelled_state = json.loads(journal.read_text(encoding='utf-8'))
    assert cancelled_state['state'] == 'cancelled'
    assert cancelled_state['completed_steps'] == 1
    assert engine.calls == ['One.']
    assert broker.snapshot()['leases'] == []

    # Fresh broker and explicit resumed attempt, with a new nonzero allowance.
    broker.configure(replace(limits, production_seconds=60))
    reopened = ResourceBroker(tmp_path / 'broker')
    assert reopened.limits.production_seconds == 60
    result = production.render_project(plan, root, engine=engine, ffmpeg=Path(ffmpeg),
                                       broker=reopened)
    assert engine.calls == ['One.', 'Two.']
    info = wav_info(result['output'])
    assert (info.frames, info.rate, info.channels) == (3200, 8000, 2)
    assert json.loads(journal.read_text(encoding='utf-8'))['state'] == 'complete'
    assert reopened.snapshot()['leases'] == []
