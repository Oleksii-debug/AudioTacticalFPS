"""Cooperative Stop during production resource estimation; no model required."""
from contextlib import contextmanager
from types import SimpleNamespace
import inspect
import pytest
from carr_library.audio import production as p
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Delivery
from carr_library import operations
from carr_library.operations import admission
from carr_library.operations.models import ResourceLimits, ResourceRequest, ResourceUnavailable


def plan_and_sounds(output='wav', stems=True, music=False, chapters=24):
    script = [f'[output format={output} sample_rate=48000 stems={str(stems).lower()}]',
              '[role A voice="local:a"]', '[role B voice="local:b"]']
    sounds = {}
    for i in range(chapters):
        take, sfx, reaction = f'take-{i}.wav', f'sfx-{i}.wav', f'reaction-{i}.wav'
        sounds.update({take: 1.0, sfx: .5, reaction: 2.0})
        script.extend([f'# Chapter {i+1}'])
        if music:
            script.append('[music mood=calm]')
        script.extend([f'[take {take}]', 'A: Приві́т?', '[delivery profile=dry]',
                       'B: Yes!', '[pause 0.25]', f'[sound {sfx}]',
                       f'[clip {reaction} id=reaction-{i} start=0 trim_start=0.25 duration=1 track=sfx]'])
    return p.parse_script('\n'.join(script)), sounds


class StopOnGet(dict):
    def __init__(self, values, stop_at):
        super().__init__(values)
        self.calls = []
        self.stop_at = stop_at
        self.stopped = False
    def get(self, name, default=None):
        self.calls.append(name)
        if len(self.calls) == self.stop_at:
            self.stopped = True
        return super().get(name, default)


def call_request(plan, root, limits, *, cancelled, **kwargs):
    # The unpatched implementation has no cancellation parameter. Exercise
    # that actual baseline rather than counting a keyword TypeError as proof.
    if 'cancelled' in inspect.signature(admission.production_request).parameters:
        kwargs['cancelled'] = cancelled
    return admission.production_request(plan, root, limits, **kwargs)


@pytest.mark.parametrize('stop_at', [1, 2, 3, 35, 36, 37, 70, 71, 72])
def test_stop_during_measured_events(tmp_path, stop_at, monkeypatch):
    plan, sounds = plan_and_sounds()
    tracked = StopOnGet(sounds, stop_at)
    constructed = []
    def construct(**kw):
        constructed.append(kw)
        return ResourceRequest(**kw)
    monkeypatch.setattr(admission, 'ResourceRequest', construct)
    with pytest.raises(RenderCancelled):
        call_request(plan, tmp_path, ResourceLimits(), sound_seconds=tracked,
                     cancelled=lambda: tracked.stopped)
    assert len(tracked.calls) == stop_at
    assert not constructed
    assert dict(tracked) == sounds


def test_pre_cancel_has_no_measurements(tmp_path):
    plan, sounds = plan_and_sounds()
    tracked = StopOnGet(sounds, 999)
    with pytest.raises(RenderCancelled):
        call_request(plan, tmp_path, ResourceLimits(), sound_seconds=tracked, cancelled=lambda: True)
    assert not tracked.calls


def test_stop_after_delivery_settings(tmp_path, monkeypatch):
    plan, sounds = plan_and_sounds()
    tracked = StopOnGet(sounds, 999)
    original = Delivery.settings
    calls = []
    def settings(self):
        calls.append(1)
        tracked.stopped = True
        return original(self)
    monkeypatch.setattr(Delivery, 'settings', settings)
    with pytest.raises(RenderCancelled):
        call_request(plan, tmp_path, ResourceLimits(), sound_seconds=tracked,
                     cancelled=lambda: tracked.stopped)
    assert len(calls) == 1
    assert tracked.calls == ['take-0.wav']


@pytest.mark.parametrize('output', ['wav', 'mp3'])
@pytest.mark.parametrize('stems', [True, False])
@pytest.mark.parametrize('music', [True, False])
def test_unchanged_budget(tmp_path, output, stems, music):
    plan, sounds = plan_and_sounds(output, stems, music)
    result = call_request(plan, tmp_path, ResourceLimits(cpu_slots=2), sound_seconds=sounds,
                          cancelled=lambda: False)
    # Independently derive exact expected working-copy budget for this fixture.
    tempo, _, _, pause = plan.scenes[0].events[1].delivery.settings()
    per_scene = 1.0 + len('Yes!') * .5 / tempo + pause + .25 + .5
    import math
    pcm = math.ceil(max(1.0, sum([per_scene] * 24)) * 48000 * 4)
    expected = pcm * (8 + (4 if plan.render_schema_version >= 3 else 0) + 3 * (4 if stems else 0) + 3 * int(music) + int(output != 'wav')) + 24 * 48000 * 4 * 3 + 32 * 1024**2
    assert result.disk_bytes == expected
    assert result.cpu_slots == 2
    assert result.disk_path == tmp_path
    assert result.gpu_device is None


@pytest.mark.parametrize('bad_value', [None, -1, float('nan'), float('inf')])
def test_invalid_duration_still_rejected(tmp_path, bad_value):
    plan, sounds = plan_and_sounds()
    sounds['take-0.wav'] = bad_value
    with pytest.raises(ResourceUnavailable):
        call_request(plan, tmp_path, ResourceLimits(), sound_seconds=sounds, cancelled=lambda: False)


def test_render_forwards_stop_to_real_request(tmp_path, monkeypatch):
    plan, sounds = plan_and_sounds()
    stop = False
    trace = []
    original = admission.production_request
    @contextmanager
    def lock(_):
        try: yield
        finally: trace.append('unlock')
    class Broker:
        limits = ResourceLimits()
        def reserve(self, *args, **kwargs):
            trace.append('reserve')
            raise AssertionError('cancelled estimate must not reserve')
    class Measured(dict):
        def get(self, name, default=None):
            nonlocal stop
            trace.append(name)
            stop = True
            return super().get(name, default)
    def estimate(*args, **kwargs):
        kwargs['sound_seconds'] = Measured(kwargs['sound_seconds'])
        # Allow the original signature to run as the actual baseline.
        if 'cancelled' not in inspect.signature(original).parameters:
            kwargs.pop('cancelled', None)
        return original(*args, **kwargs)
    monkeypatch.setattr(operations, 'ResourceBroker', Broker)
    monkeypatch.setattr(p, 'checked_directory', lambda path, **kw: path)
    monkeypatch.setattr(p, 'regular_file', lambda path: None)
    monkeypatch.setattr(p, 'project_lock', lock)
    monkeypatch.setattr(p.audio, 'wav_info', lambda path: SimpleNamespace(seconds=sounds[path.name]))
    monkeypatch.setattr(admission, 'production_request', estimate)
    with pytest.raises(RenderCancelled):
        p.render_project(plan, tmp_path, engine=SimpleNamespace(synthesize=lambda: None), ffmpeg=None,
                         broker=Broker(), cancelled=lambda: stop)
    assert trace == ['take-0.wav', 'unlock']


@pytest.mark.parametrize('stop_at', [4, 17, 81])
def test_stop_in_unmeasured_speech_and_pause_loop(tmp_path, stop_at, monkeypatch):
    script = ['[role A voice="local:a"]', '[role B voice="local:b"]']
    for i in range(24):
        script.extend([f'# Chapter {i+1}', 'A: Приві́т?', '[pause 0.25]', 'B: Yes!'])
    plan = p.parse_script('\n'.join(script))
    polls = []
    constructed = []
    def cancelled():
        polls.append(1)
        return len(polls) >= stop_at
    def construct(**kw):
        constructed.append(kw)
        return ResourceRequest(**kw)
    monkeypatch.setattr(admission, 'ResourceRequest', construct)
    with pytest.raises(RenderCancelled):
        call_request(plan, tmp_path, ResourceLimits(), cancelled=cancelled)
    assert len(polls) == stop_at
    assert not constructed


def test_existing_default_cancellation_contract(tmp_path):
    plan, sounds = plan_and_sounds()
    default = admission.production_request(plan, tmp_path, ResourceLimits(), sound_seconds=sounds)
    explicit = call_request(plan, tmp_path, ResourceLimits(), sound_seconds=sounds, cancelled=lambda: False)
    assert default == explicit
