"""Qualification of small local MOV/MP4 fixtures, not a production decoder."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import re
import threading
import tempfile
import time
import wave

from score_observation import annotation, check, read_bound, score

MAX_FIXTURE = 64 * 1024**2
MAX_DECODED_PCM = 64 * 1024**2
MAX_PROCESS_OUTPUT = 1024**2
PROCESS_TIMEOUT = 30
PCM_CODECS = {'pcm_s16le', 'pcm_s24le', 'pcm_s32le', 'pcm_u8'}
MOV_OPTIONS = ('-protocol_whitelist', 'file', '-f', 'mov',
               '-enable_drefs', '0', '-use_absolute_path', '0')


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
    index = a.get('index')
    if type(index) is not int or not 0 <= index <= 65535:
        raise ValueError('Invalid audio stream geometry.')
    base_text = a.get('time_base')
    if type(base_text) is not str or re.fullmatch(r'[0-9]{1,10}/[0-9]{1,10}', base_text) is None:
        raise ValueError('Invalid audio time base.')
    try:
        base = Fraction(base_text)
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


def _run(command, cancelled, label):
    """Drain both pipes concurrently with a hard in-memory retention limit.

    FFmpeg/FFprobe are trusted direct executables, not arbitrary process trees.
    Any diagnostic output is a failure under this qualification policy.
    """
    check(cancelled)
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, bufsize=0) as proc:
        output = bytearray()
        failed = threading.Event()
        done = [threading.Event(), threading.Event()]

        def drain(pipe, retain, finished):
            try:
                while True:
                    block = pipe.read(65536)
                    if not block:
                        break
                    if not retain or len(output) + len(block) > MAX_PROCESS_OUTPUT:
                        failed.set()
                        break
                    output.extend(block)
            except OSError:
                failed.set()
            finally:
                finished.set()

        readers = [threading.Thread(target=drain, args=(pipe, retain, finished), daemon=True)
                   for pipe, retain, finished in zip((proc.stdout, proc.stderr), (True, False), done)]
        deadline = time.monotonic() + PROCESS_TIMEOUT
        try:
            for reader in readers:
                reader.start()
            while True:
                check(cancelled)
                if failed.is_set():
                    raise ValueError(label + ' failed or produced unexpected output.')
                if time.monotonic() >= deadline:
                    raise TimeoutError(label + ' qualification timed out.')
                if proc.poll() is not None and all(event.is_set() for event in done):
                    # Observe the final reader state before accepting EOF.
                    if proc.returncode or failed.is_set():
                        raise ValueError(label + ' failed or produced unexpected output.')
                    break
                failed.wait(0.02)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            for reader in readers:
                if reader.ident is not None:
                    reader.join(timeout=0.2)
    check(cancelled)
    return bytes(output)


def _decode_geometry(probe, verified):
    audio = next(s for s in probe['streams'] if s.get('codec_type') == 'audio')
    rate_text, channels, index = audio.get('sample_rate'), audio.get('channels'), audio.get('index')
    if (type(rate_text) is not str or not rate_text.isascii() or not rate_text.isdecimal()
            or len(rate_text) > 6 or not 1 <= int(rate_text) <= 768000
            or type(channels) is not int or not 1 <= channels <= 2
            or type(index) is not int or not 0 <= index <= 65535):
        raise ValueError('Unsupported decoded audio geometry.')
    codec = verified['codec']
    if codec not in PCM_CODECS and codec != 'aac':
        raise ValueError('Decoded qualification supports AAC and selected integer PCM only.')
    rate = int(rate_text)
    exact = (verified['audio_duration_ticks'] * Fraction(verified['time_base']) * rate)
    if exact.denominator != 1 or exact <= 0:
        raise ValueError('Audio timeline does not map to integral source sample frames.')
    frames = int(exact)
    # Allow at most one 2048-frame AAC block of untrimmed terminal padding.
    # This is deliberately a restricted fixture policy, not AAC gapless proof.
    allowance = 2048 if codec == 'aac' else 0
    if (frames + allowance) * channels * 2 + 4096 >= MAX_DECODED_PCM:
        raise ValueError('Decoded audio fixture exceeds qualification budget.')
    return rate, channels, index, frames, allowance


def _decode_snapshot(source, ffmpeg, probe, verified, cancelled):
    rate, channels, index, expected, allowance = _decode_geometry(probe, verified)
    destination = source.with_name('decoded.wav')
    command = [str(ffmpeg), '-nostdin', '-v', 'error', '-xerror', '-err_detect', 'explode',
               *MOV_OPTIONS, '-i', str(source), '-map', '0:' + str(index),
               '-vn', '-sn', '-dn', '-c:a', 'pcm_s16le', '-f', 'wav',
               '-fs', str(MAX_DECODED_PCM), '-n', str(destination)]
    _run(command, cancelled, 'FFmpeg audio decode')
    size = destination.stat().st_size
    if not 0 < size < MAX_DECODED_PCM:
        raise ValueError('Decoded PCM is empty or oversized.')
    # Inspect the decoder's actual output geometry rather than assuming it
    # matches the input metadata. Count physically readable frames, not merely
    # the WAV header's declaration.
    with wave.open(str(destination), 'rb') as decoded:
        if (decoded.getframerate(), decoded.getnchannels(), decoded.getsampwidth(),
                decoded.getcomptype()) != (rate, channels, 2, 'NONE'):
            raise ValueError('Decoded PCM geometry differs from the declared timeline.')
        frames = 0
        while True:
            check(cancelled)
            chunk = decoded.readframes(65536)
            if not chunk:
                break
            if len(chunk) % (channels * 2):
                raise ValueError('Decoded PCM is not frame-aligned.')
            frames += len(chunk) // (channels * 2)
        if frames != decoded.getnframes() or not frames:
            raise ValueError('Decoded PCM header differs from readable frames.')
    delta = frames - expected
    if not 0 <= delta <= allowance:
        raise ValueError('Decoded PCM frame count differs from the declared timeline.')
    check(cancelled)
    return dict(decoded_sample_duration='MEASURED_PCM_FRAMES',
                decoded_sample_rate_hz=rate, decoded_channels=channels,
                decoded_pcm_frames=frames, declared_pcm_frames=expected,
                decoded_duration_ms_exact=str(Fraction(frames * 1000, rate)),
                decoded_extra_frames=delta,
                decoded_timeline_relation=('EXACT_FRAME_COUNT' if delta == 0
                                           else 'AAC_EXTRA_FRAMES_NOT_TRIM_VERIFIED'),
                decoded_gapless_accuracy='NOT_CERTIFIED')


def probe_snapshot(raw, ffprobe, cancelled, ffmpeg=None):
    with tempfile.TemporaryDirectory(prefix='res07-video-') as folder:
        source = Path(folder) / 'fixture.mp4'
        source.write_bytes(raw)
        check(cancelled)
        command = [str(ffprobe), '-v', 'error', *MOV_OPTIONS,
                   '-show_entries', 'stream=index,codec_type,codec_name,start_pts,duration_ts,time_base,sample_rate,channels',
                   '-of', 'json', '-i', str(source)]
        probe = json.loads(_run(command, cancelled, 'FFprobe'))
        verified = timeline(probe)
        if ffmpeg is not None:
            verified.update(_decode_snapshot(source, ffmpeg, probe, verified, cancelled))
        check(cancelled)
        return verified


def score_video(media, reference, hypothesis, *, ffprobe, ffmpeg=None, cancelled=lambda: False):
    if Path(media).suffix.lower() not in ('.mp4', '.mov'):
        raise ValueError('Only local MOV/MP4 qualification fixtures are supported.')
    # Probe immutable snapshot of the exact bytes hashed by the existing reader.
    media_hash, raw = read_bound(media, MAX_FIXTURE, cancelled, retain=True)
    ref_hash, ref = annotation(reference, 'reference', media_hash, cancelled)
    verified = probe_snapshot(raw, ffprobe, cancelled, ffmpeg)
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
    parser.add_argument('--ffmpeg', type=Path, help='Also independently decode the exact fixture audio to bounded PCM.')
    args = parser.parse_args()
    print(json.dumps(score_video(args.media, args.reference, args.hypothesis,
                                 ffprobe=args.ffprobe, ffmpeg=args.ffmpeg), ensure_ascii=True,
                     allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
