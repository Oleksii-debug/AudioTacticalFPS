"""Exercise the real subprocess boundary without invoking a recognition model."""
import sys

import pytest
import score_video_observation as video


def command(code, *args):
    return [sys.executable, '-c', code, *map(str, args)]


@pytest.mark.parametrize('stream', ['stdout', 'stderr'])
def test_output_overflow_stops_live_child(tmp_path, stream):
    sentinel = tmp_path / 'survived'
    code = ('import sys,time,pathlib; '
            'getattr(sys,sys.argv[1]).buffer.write(b"x"*(1024**2+1)); '
            'getattr(sys,sys.argv[1]).buffer.flush(); time.sleep(0.7); '
            'pathlib.Path(sys.argv[2]).touch()')
    with pytest.raises(ValueError):
        video._run(command(code, stream, sentinel), lambda: False, 'probe')
    assert not sentinel.exists(), 'overflow must stop the child before it can continue'


def test_exact_stdout_limit():
    assert video._run(command('import sys; sys.stdout.buffer.write(b"x"*1024**2)'),
                      lambda: False, 'probe') == b'x'*1024**2


@pytest.mark.parametrize('code', ['raise SystemExit(2)', 'import sys; sys.stderr.write("error")'])
def test_child_failure(code):
    with pytest.raises(ValueError):
        video._run(command(code), lambda: False, 'probe')


def test_cancellation_stops_live_child(tmp_path):
    started, sentinel = tmp_path/'started', tmp_path/'survived'
    code = ('import sys,time,pathlib; pathlib.Path(sys.argv[1]).touch(); '
            'time.sleep(0.7); pathlib.Path(sys.argv[2]).touch()')
    with pytest.raises(InterruptedError):
        video._run(command(code, started, sentinel), started.exists, 'probe')
    assert started.exists() and not sentinel.exists()


def test_timeout_stops_live_child(tmp_path, monkeypatch):
    sentinel = tmp_path/'survived'
    monkeypatch.setattr(video, 'PROCESS_TIMEOUT', 0.1, raising=False)
    code = 'import sys,time,pathlib; time.sleep(0.7); pathlib.Path(sys.argv[1]).touch()'
    with pytest.raises(TimeoutError):
        video._run(command(code, sentinel), lambda: False, 'probe')
    assert not sentinel.exists()


@pytest.mark.parametrize('value', [True, 1, 0.5, '1.0', '1e-3', ' 1/16000 ', '1/0', '0/1'])
def test_time_base_must_be_exact_ffprobe_rational(value):
    probe = {'streams': [dict(index=1, codec_type='audio', codec_name='aac',
                              start_pts=0, duration_ts=16000, time_base=value),
                         dict(index=0, codec_type='video', start_pts=0)]}
    with pytest.raises(ValueError, match='time base'):
        video.timeline(probe)


@pytest.mark.parametrize('value', [True, -1, '1', None, 65536])
def test_audio_index_requires_valid_geometry(value):
    probe = {'streams': [dict(index=value, codec_type='audio', codec_name='aac',
                              start_pts=0, duration_ts=16000, time_base='1/16000'),
                         dict(index=0, codec_type='video', start_pts=0)]}
    with pytest.raises(ValueError, match='geometry'):
        video.timeline(probe)
