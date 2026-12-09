"""QA-only deterministic bounded PCM16 gain. No trimming, resampling, or denoising."""
from array import array
import sys
import wave

TARGET_PEAK = 24576
MAX_GAIN = 10
# Fixed before measuring the new holdout: only signals below -18 dBFS.
LOW_LEVEL_PEAK = 4096
RATE = 16000
MAX_FRAMES = 2 * RATE * 60 + RATE // 2

def normalize_pcm(samples):
    if (not 1 <= len(samples) <= MAX_FRAMES
            or any(type(x) is not int or not -32768 <= x <= 32767 for x in samples)):
        raise ValueError("Invalid bounded PCM16 input.")
    peak = max(abs(x) for x in samples)
    # Exact rational arithmetic: never attenuate, never amplify digital silence.
    denominator = peak if 0 < peak <= LOW_LEVEL_PEAK else 1
    numerator = min(TARGET_PEAK, MAX_GAIN * peak) if 0 < peak <= LOW_LEVEL_PEAK else 1
    def scale(x):
        magnitude = (abs(x) * numerator + denominator // 2) // denominator
        return -magnitude if x < 0 else magnitude
    result = [scale(x) for x in samples]
    if any(not -32768 <= x <= 32767 for x in result):
        raise ValueError("Unexpected PCM gain clipping.")
    return result, {"frames": len(samples), "input_peak": peak,
                    "output_peak": max(abs(x) for x in result),
                    "gain_numerator": numerator, "gain_denominator": denominator,
                    "low_level_peak_limit": LOW_LEVEL_PEAK, "applied": numerator > denominator}

def read_bound_pcm(stream):
    with wave.open(stream, "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) != (1, 2, RATE, "NONE"):
            raise ValueError("Unexpected PCM geometry.")
        frames = wav.getnframes()
        if not 1 <= frames <= MAX_FRAMES:
            raise ValueError("Unexpected PCM duration.")
        raw = wav.readframes(frames)
        if len(raw) != 2 * frames:
            raise ValueError("Truncated PCM.")
    values = array("h")
    values.frombytes(raw)
    if sys.byteorder != "little":
        values.byteswap()
    return values.tolist()
