"""Objective PCM join diagnostics for qualification only; not a listening verdict."""
import math
import struct
import wave


def measure_joins(path, *, rate, chunk_frames, count):
    """Measure final published PCM, not pre-master checkpoint sample values.

    Read at most 40 ms per boundary. No audio or individual samples are exported.
    RMS and differences are in PCM16 units, not perceptual or loudness metrics.
    """
    if (type(rate) is not int or rate < 50 or type(chunk_frames) is not int
            or chunk_frames < 2 or type(count) is not int or count < 2):
        raise ValueError("Invalid join geometry")
    span = min(rate // 50, chunk_frames)
    results = []
    with wave.open(str(path), "rb") as stream:
        if (stream.getframerate(), stream.getnchannels(), stream.getsampwidth(),
                stream.getnframes()) != (rate, 1, 2, count * chunk_frames):
            raise ValueError("Unexpected final join PCM geometry")
        for index in range(1, count):
            offset = index * chunk_frames
            stream.setpos(offset - span)
            raw = stream.readframes(2 * span)
            if len(raw) != 4 * span:
                raise ValueError("Truncated final join PCM")
            values = struct.unpack(f"<{2 * span}h", raw)
            left, right = values[:span], values[span:]
            steps = [abs(b - a) for side in (left, right) for a, b in zip(side, side[1:])]
            results.append(dict(frame=offset, jump_pcm16=abs(right[0] - left[-1]),
                adjacent_max_step_pcm16=max(steps, default=0),
                left_rms_pcm16=math.sqrt(sum(v*v for v in left) / span),
                right_rms_pcm16=math.sqrt(sum(v*v for v in right) / span),
                full_scale_samples=sum(v in (-32768, 32767) for v in values)))
    return dict(schema=1, window_frames_per_side=span, joins=results,
                interpretation="diagnostics-only; listening NOT_RUN")
