"""Reconcile donor Stop/deadline boundaries with receiver resource admission."""
from pathlib import Path
import wave

import pytest

from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled
from carr_library.operations import ResourceBroker
from tests.audio.test_production import ToneEngine
from tests.audio.test_res04_completed_output_set import make_output


@pytest.mark.parametrize('rate', [8000, 44100, 96000])
@pytest.mark.parametrize('boundary', ['receipt', 'hash', 'geometry'])
def test_deadline_is_not_corruption(tmp_path, monkeypatch, rate, boundary):
    plan, receipt = make_output(tmp_path, rate)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    def deadline(*args, **kwargs):
        raise TimeoutError('operation deadline expired')

    if boundary == 'receipt':
        target, attr = production, '_read_json'
    elif boundary == 'hash':
        target, attr = production, 'sha256_file'
    else:
        target, attr = production.audio, 'wav_info'
    with monkeypatch.context() as patch:
        patch.setattr(target, attr, deadline)
        with pytest.raises(TimeoutError, match='operation deadline expired'):
            production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    assert production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan) == receipt


def test_stop_from_source_guard_precedes_project_creation(tmp_path):
    stopped = False

    def guard():
        nonlocal stopped
        stopped = True

    root = tmp_path / 'not-created'
    engine = ToneEngine()
    with pytest.raises(RenderCancelled):
        production.render_project(production.parse_script('Hello.'), root,
                                  engine=engine, ffmpeg=None,
                                  source_guard=guard, cancelled=lambda: stopped)
    assert not root.exists()
    assert not engine.calls


def test_stop_from_status_precedes_broker_reservation(tmp_path, monkeypatch):
    broker = ResourceBroker(tmp_path / 'coordinator')
    stopped = False

    def status(message):
        nonlocal stopped
        assert 'Waiting for shared local resources' in message
        stopped = True

    def forbidden(*args, **kwargs):
        pytest.fail('A stopped job tried to reserve resources.')

    monkeypatch.setattr(broker, 'reserve', forbidden)
    engine = ToneEngine()
    with pytest.raises(RenderCancelled):
        production.render_project(production.parse_script('Hello.'), tmp_path / 'project',
                                  engine=engine, ffmpeg=None, broker=broker,
                                  on_status=status, cancelled=lambda: stopped)
    assert stopped
    assert not engine.calls


def test_stop_after_first_sound_header_precedes_second_sound_read(tmp_path, monkeypatch):
    broker = ResourceBroker(tmp_path / 'coordinator')
    root = tmp_path / 'project'
    assets = root / 'assets'
    assets.mkdir(parents=True)
    for name in ('one.wav', 'two.wav'):
        with wave.open(str(assets / name), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x00\x00' * 800)
    calls = []
    actual = production.audio.wav_info

    def header(path):
        assert not calls, 'Another WAV was inspected after Stop.'
        info = actual(path)
        calls.append(Path(path).name)
        return info

    monkeypatch.setattr(production.audio, 'wav_info', header)
    engine = ToneEngine()
    plan = production.parse_script('[sound one.wav]\n[sound two.wav]\nHello.')
    with pytest.raises(RenderCancelled):
        production.render_project(plan, root, engine=engine, ffmpeg=None, broker=broker,
                                  cancelled=lambda: bool(calls))
    assert calls == ['one.wav']
    assert not engine.calls
