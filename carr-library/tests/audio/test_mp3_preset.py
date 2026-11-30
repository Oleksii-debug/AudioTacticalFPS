import pytest

from carr_library.audio.media_types import ConversionPreset


@pytest.mark.parametrize('rate,bitrate', [(96000, 192), (8000, 192), (8000, 80),
    (16000, 192), (22050, 320), (24000, 224), (44100, 144), (48000, 72)])
@pytest.mark.parametrize('channels', [1, 2])
def test_mp3_rejects_impossible_encoding_without_invalidating_old_settings(rate, bitrate, channels):
    old = ConversionPreset(format='mp3', sample_rate=rate, bitrate_kbps=bitrate, channels=channels)
    assert ConversionPreset.from_dict(old.to_dict()) == old
    with pytest.raises(ValueError, match='MP3'):
        old.validate_encoder()


@pytest.mark.parametrize('rate,bitrate', [(8000, 64), (16000, 160), (22050, 144),
    (24000, 128), (44100, 192), (48000, 320)])
@pytest.mark.parametrize('channels', [1, 2])
def test_mp3_valid_encoding_preserves_exact_preset(rate, bitrate, channels):
    preset = ConversionPreset(format='mp3', sample_rate=rate, bitrate_kbps=bitrate, channels=channels)
    assert preset.validate_encoder() is preset


@pytest.mark.parametrize('format', ['wav', 'flac', 'm4a', 'm4b', 'aiff', 'aac'])
def test_mp3_constraints_do_not_restrict_other_formats(format):
    preset = ConversionPreset(format=format, sample_rate=96000)
    assert preset.validate_encoder() is preset
