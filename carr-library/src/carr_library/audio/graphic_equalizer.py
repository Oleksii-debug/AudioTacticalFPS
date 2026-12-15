"""A fixed-band preset made from the existing typed equalizer effects.

No new DSP, project schema or preset schema is introduced. Neutral bands are
explicitly bypassed, so even a low-rate source can use the neutral preset.
Enabled bands still pass the renderer's check against the actual input PCM
rate; the output/device rate never grants authority to use a higher band.
"""
from __future__ import annotations

from .effect_editing import EffectPreset
from .models import Effect, number


GRAPHIC_EQ_FREQUENCIES = (31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
GRAPHIC_EQ_Q = 1.41421356
GRAPHIC_EQ_MIN_GAIN = -12
GRAPHIC_EQ_MAX_GAIN = 12
GRAPHIC_EQ_STEP = 0.5


def graphic_equalizer_preset(gains=None, *, bypass=False, name='Graphic equalizer'):
    """Return ten bounded, nominal octave-spaced steps in frequency order."""
    if gains is None:
        gains = (0,) * len(GRAPHIC_EQ_FREQUENCIES)
    if type(gains) is not tuple or len(gains) != len(GRAPHIC_EQ_FREQUENCIES):
        raise ValueError('Enter one gain for each of the ten fixed equalizer bands.')
    if type(bypass) is not bool:
        raise ValueError('Choose whether to bypass the complete graphic equalizer.')
    selected = tuple(number(value, GRAPHIC_EQ_MIN_GAIN, GRAPHIC_EQ_MAX_GAIN,
                            'Graphic equalizer gain') for value in gains)
    return EffectPreset(name, tuple(
        Effect('equalizer', (('frequency', frequency), ('gain_db', gain), ('q', GRAPHIC_EQ_Q)),
               enabled=not bypass and gain != 0)
        for frequency, gain in zip(GRAPHIC_EQ_FREQUENCIES, selected)))


def graphic_equalizer_settings(effects):
    """Recognize only this complete fixed-band shape, never a custom chain.

Generic effect editing can freely change its frequency, Q, gain range, order,
enabled state or neighboring steps. Such a chain remains a custom preset and
is not reduced or silently rewritten by this convenience editor.
"""
    if type(effects) is not tuple or len(effects) != len(GRAPHIC_EQ_FREQUENCIES):
        return None
    gains = []
    for frequency, effect in zip(GRAPHIC_EQ_FREQUENCIES, effects):
        if not isinstance(effect, Effect) or effect.kind != 'equalizer':
            return None
        values = dict(effect.parameters)
        if (set(values) != {'frequency', 'gain_db', 'q'}
                or values['frequency'] != frequency or values['q'] != GRAPHIC_EQ_Q
                or not GRAPHIC_EQ_MIN_GAIN <= values['gain_db'] <= GRAPHIC_EQ_MAX_GAIN):
            return None
        gains.append(values['gain_db'])
    active = tuple(gain != 0 for gain in gains)
    enabled = tuple(effect.enabled for effect in effects)
    if enabled == active:
        return tuple(gains), False
    if not any(enabled):
        return tuple(gains), True
    return None
