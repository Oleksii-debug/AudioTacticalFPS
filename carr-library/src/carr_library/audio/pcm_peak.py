"""Exact bounded-block PCM16 peak scan without optional numeric dependencies."""
from array import array
import sys


# A high byte h belongs to absolute-value band h (positive) or 255-h
# (negative). Band r spans [256*r, 256*(r+1)], inclusive of the upper
# endpoint only for negative samples. No lower band can exceed a sample
# in the highest populated band, including -32768 and ties at boundaries.
_ABSOLUTE_BAND = bytes(h if h < 128 else 255 - h for h in range(256))


def _array_peak(block):
    values = array('h')
    values.frombytes(block)
    if sys.byteorder != 'little':
        values.byteswap()
    return max(abs(min(values)), abs(max(values)))


def pcm16_peak(block):
    """Return the exact integer absolute peak of nonempty little-endian PCM16.

    Use C-level byte searches for sparse extrema in long speech/music blocks;
    fall back to the original integer scan for short or dense extreme bands.
    Caller owns the existing bounded read, identity and cancellation checks.
    """
    if not block or len(block) % 2:
        raise ValueError('PCM peak requires complete nonempty 16-bit samples.')
    if len(block) < 4096:
        return _array_peak(block)
    if block.count(0) == len(block):
        return 0
    high = block[1::2]
    bands = high.translate(_ABSOLUTE_BAND)
    band = next(r for r in range(127, -1, -1) if r in bands)
    count = bands.count(band)
    if count > len(high) // 32:
        return _array_peak(block)
    needle = bytes((band,))
    position = -1
    peak = 0
    for _ in range(count):
        position = bands.find(needle, position + 1)
        value = (high[position] << 8) | block[2 * position]
        if value >= 32768:
            value -= 65536
        peak = max(peak, abs(value))
        if peak == 32768:
            break
    return peak
