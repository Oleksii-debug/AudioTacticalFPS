"""Built-in, inert role-effect presets from the qualified RES-04 reference set.

These Python records travel with the existing audio package. They require no
filesystem picker, network access, new DSP engine or external resource files.
The portable JSON examples in docs/reference/studio-effect-presets are kept
identical by the source regression suite.
"""
from .effect_editing import EffectPreset
from .models import Effect


def builtin_effect_presets():
    """Return fresh validated immutable presets in stable keyboard order."""
    return (
        EffectPreset("Близький голос / Close voice", (
            Effect("highpass", (("frequency", 80),)),
            Effect("lowshelf", (("frequency", 180), ("gain_db", 2), ("q", 0.707),)),
            Effect("equalizer", (("frequency", 2200), ("gain_db", 3), ("q", 1),)),
        )),
        EffectPreset("Далекий голос / Distant voice", (
            Effect("highpass", (("frequency", 100),)),
            Effect("lowpass", (("frequency", 2600),)),
            Effect("gain", (("gain_db", -9),)),
            Effect("reverb", (("room_ms", 40), ("decay", 0.4), ("mix", 0.35),)),
        )),
        EffectPreset("Телефонний голос / Telephone voice", (
            Effect("highpass", (("frequency", 300),)),
            Effect("highpass", (("frequency", 300),)),
            Effect("lowpass", (("frequency", 3400),)),
            Effect("lowpass", (("frequency", 3400),)),
        )),
    )
