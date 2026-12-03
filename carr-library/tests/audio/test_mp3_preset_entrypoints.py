from pathlib import Path

import pytest

from carr_library.audio.media_types import AudioStream, ConversionPreset, MediaChoice, MediaInspection


def test_new_media_choice_rejects_inexact_mp3_but_accepts_reviewed_selection(tmp_path):
    source = MediaInspection(str(tmp_path / 'Original.wav'), 44, '0' * 64,
        (1, 2, 44, 3, 4), 'wav', False, (AudioStream(0, 'pcm_s16le', 48000, 1),),
        ('1' * 64, '2' * 64))
    with pytest.raises(ValueError, match='MP3'):
        MediaChoice(source, 0, ConversionPreset(format='mp3', sample_rate=8000))
    good = ConversionPreset(format='mp3', sample_rate=8000, bitrate_kbps=64)
    assert MediaChoice(source, 0, good).preset == good


def test_saved_legacy_preset_can_be_displayed_but_not_reapplied():
    from carr_library.ui.media_conversion import _CHOICES, apply_preset, preset_from_controls

    class Control:
        def SetSelection(self, index):
            self.index = index

        def GetSelection(self):
            return self.index

        def SetValue(self, value):
            self.value = value

        def GetValue(self):
            return self.value

    fields = {name: Control() for name in ConversionPreset.__dataclass_fields__}
    apply_preset(fields, ConversionPreset(format='mp3', sample_rate=96000))
    with pytest.raises(ValueError, match='96000 Hz'):
        preset_from_controls(fields)
    apply_preset(fields, ConversionPreset(format='mp3', sample_rate=48000))
    assert preset_from_controls(fields) == ConversionPreset(format='mp3')
