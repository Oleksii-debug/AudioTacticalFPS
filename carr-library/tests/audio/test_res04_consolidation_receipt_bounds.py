"""Inert consolidation receipt bounds must match the existing PCM16 reader."""
from dataclasses import asdict

import pytest

from carr_library.audio.clip_consolidation import decode_receipt
from carr_library.audio.models import Clip


def receipt(*, rate=8000, channels=1, header=44):
    frames = rate // 4
    def source(asset):
        return dict(asset=asset, bytes=header + frames * channels * 2,
                    sha256='a'*64, sample_rate=rate, channels=channels, frames=frames)
    return dict(schema='carr-clip-consolidation/1', clip_revision=2, sample_rate=8000,
                processor=dict(binary_sha256='b'*64, version='ffmpeg fixture',
                               version_sha256='c'*64),
                inputs=[
                    dict(clip=asdict(Clip('one', 'one.wav', start=0)), audio=source('one.wav')),
                    dict(clip=asdict(Clip('two', 'two.wav', start=.25)), audio=source('two.wav')),
                ],
                output=dict(asset='d'*64 + '.wav', bytes=44 + 4000*4, sha256='d'*64,
                            sample_rate=8000, channels=2, frames=4000))


@pytest.mark.parametrize('rate', [8000, 11025, 44100, 96000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('header', [44, 80])
def test_valid_pcm_bounds(rate, channels, header):
    value = receipt(rate=rate, channels=channels, header=header)
    assert decode_receipt(value) == value


@pytest.mark.parametrize('rate', [4000, 7996, 192004, 384000])
def test_refuse_rate_outside_actual_pcm_reader(rate):
    with pytest.raises(ValueError, match='Consolidation PCM bounds'):
        decode_receipt(receipt(rate=rate))


@pytest.mark.parametrize('row', [0, 1, 'output'])
@pytest.mark.parametrize('missing', [1, 44, 45])
def test_refuse_byte_count_that_cannot_contain_pcm16(row, missing):
    value = receipt()
    record = value['output'] if row == 'output' else value['inputs'][row]['audio']
    record['bytes'] -= missing
    with pytest.raises(ValueError, match='Consolidation PCM bounds'):
        decode_receipt(value)
