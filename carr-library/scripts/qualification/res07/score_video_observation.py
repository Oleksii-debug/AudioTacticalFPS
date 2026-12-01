"""Qualification of small local MOV/MP4 fixtures, not a production decoder."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import tempfile
import time

from score_observation import annotation, check, read_bound, score

MAX_FIXTURE = 64 * 1024**2


def timeline(probe):
    streams = probe.get('streams', [])
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    video = [s for s in streams if s.get('codec_type') == 'video']
    if len(audio) != 1 or len(video) != 1:
        raise ValueError('Expected exactly one audio and one video stream.')
    a = audio[0]
    for stream in (a, video[0]):
        if type(stream.get('start_pts')) is not int or stream['start_pts'] != 0:
            raise ValueError('Nonzero or unknown stream start needs explicit timeline mapping.')
    ticks = a.get('duration_ts')
    if type(ticks) is not int or ticks <= 0:
        raise ValueError('Missing exact audio duration ticks.')
    try:
        base = Fraction(a['time_base'])
    except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        raise ValueError('Invalid audio time base.') from exc
    if base <= 0:
        raise ValueError('Invalid audio time base.')
    duration = ticks * base * 1000
    ms = int(duration + Fraction(1, 2))
    if not 1 <= ms <= 7 * 86400 * 1000:
        raise ValueError('Unsupported audio duration.')
    return dict(audio_stream_index=a['index'], codec=a['codec_name'],
                audio_duration_ticks=ticks, time_base=str(base), duration_ms=ms,
                duration_ms_exact=str(duration), timeline='ZERO_ORIGIN_AUDIO_STREAM',
                decoded_sample_duration='NOT_RUN', acceptance='NOT_CERTIFIED')


def probe_snapshot(raw, ffprobe, cancelled):
    with tempfile.TemporaryDirectory(prefix='res07-video-') as folder:
        source = Path(folder) / 'fixture.mp4'
        source.write_bytes(raw)
        check(cancelled)
        command = [str(ffprobe), '-v', 'error', '-protocol_whitelist', 'file',
                   '-f', 'mov', '-enable_drefs', '0', '-use_absolute_path', '0',
                   '-show_entries', 'stream=index,codec_type,codec_name,start_pts,duration_ts,time_base',
                   '-of', 'json', '-i', str(source)]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            deadline = time.monotonic() + 30
            try:
                while True:
                    check(cancelled)
                    if time.monotonic() >= deadline:
                        raise TimeoutError('FFprobe qualification timed out.')
                    try:
                        out, err = proc.communicate(timeout=0.1)
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if proc.returncode or err or len(out) > 1024**2:
                    raise ValueError('FFprobe failed or produced unexpected output.')
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
        check(cancelled)
        return timeline(json.loads(out))


def score_video(media, reference, hypothesis, *, ffprobe, cancelled=lambda: False):
    if Path(media).suffix.lower() not in ('.mp4', '.mov'):
        raise ValueError('Only local MOV/MP4 qualification fixtures are supported.')
    # Probe immutable snapshot of the exact bytes hashed by the existing reader.
    media_hash, raw = read_bound(media, MAX_FIXTURE, cancelled, retain=True)
    ref_hash, ref = annotation(reference, 'reference', media_hash, cancelled)
    verified = probe_snapshot(raw, ffprobe, cancelled)
    if ref['duration_ms'] != verified['duration_ms']:
        raise ValueError('Observation duration differs from audio stream timeline.')
    check(cancelled)
    report = score(media, reference, hypothesis, cancelled=cancelled)
    if (report['reference_sha256'] != ref_hash or report['media_sha256'] != media_hash
            or report['duration_ms'] != verified['duration_ms']):
        raise ValueError('Observation changed between video verification and scoring.')
    check(cancelled)
    return dict(report, video_verification=verified)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('media', 'reference', 'hypothesis'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--ffprobe', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(score_video(args.media, args.reference, args.hypothesis,
                                 ffprobe=args.ffprobe), ensure_ascii=True,
                     allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
