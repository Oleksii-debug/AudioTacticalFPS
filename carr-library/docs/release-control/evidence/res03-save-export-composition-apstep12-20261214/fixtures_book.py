"""Deterministic synthetic tone engine, copied from test_production.py."""
import math
import struct
import wave


class ToneEngine:
    """A deterministic fixture, never a proof of real speech quality."""
    def __init__(self):
        self.calls = []

    def cache_identity(self, voice):
        return {'fixture': 'synthetic-tone-v1', 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        rate, frames = 8000, 1600
        freq = 330 + (sum(map(ord, text)) % 200)
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, rate, frames, 'NONE', 'not compressed'))
            stream.writeframes(b''.join(struct.pack('<h', int(7000*math.sin(i*2*math.pi*freq/rate))) for i in range(frames)))
        return output
