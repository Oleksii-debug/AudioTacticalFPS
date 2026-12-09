"""MP4 audio presentation timescale, independent of encoder padding."""
import importlib
import os
import pytest

mode = os.environ.get('RES08_ENCODER_SOURCE')
if mode:
    module = importlib.import_module(mode)
    ConversionPreset, encoding_options = module.ConversionPreset, module.encoding_options
else:
    from carr_library.audio.media_types import ConversionPreset
    from carr_library.audio.media_worker import encoding_options

@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('fmt', ['m4a', 'm4b'])
def test_aac_movie_timescale_matches_audio_frames(fmt, rate):
    options = encoding_options(ConversionPreset(format=fmt, sample_rate=rate, title='Тест č'))
    assert options.count('-movie_timescale') == 1
    assert options[options.index('-movie_timescale') + 1] == str(rate)
    assert options[-2:] == ['-f', 'ipod']
    assert 'title=Тест č' in options

@pytest.mark.parametrize('fmt', ['wav', 'flac', 'mp3', 'opus', 'aiff', 'ogg', 'aac', 'wma'])
def test_no_mp4_muxer_option_for_other_containers(fmt):
    assert '-movie_timescale' not in encoding_options(ConversionPreset(format=fmt))
