"""Reject malformed native probe metadata before any fixture is certified."""
import json
from copy import deepcopy

import pytest
import score_video_observation as video


def probe():
    return {'streams': [dict(index=1, codec_type='audio', codec_name='aac', start_pts=0,
                             duration_ts=16000, time_base='1/16000', sample_rate='16000', channels=1),
                        dict(index=0, codec_type='video', codec_name='mpeg4', start_pts=0)]}


@pytest.mark.parametrize('bad', [None, [], 'streams', {'streams': None}, {'streams': {}},
                                 {'streams': [None]}, {'streams': [1]}, {'streams': ['audio']}])
def test_invalid_probe_structure(bad):
    with pytest.raises(ValueError, match='probe|stream'):
        video.timeline(bad)


@pytest.mark.parametrize('bad', [None, '', 1, [], 'a\x00ac', 'a' * 129])
def test_audio_codec_name_must_be_valid(bad):
    value = probe()
    value['streams'][0]['codec_name'] = bad
    with pytest.raises(ValueError, match='codec'):
        video.timeline(value)


@pytest.mark.parametrize('bad', [True, -1, '1', 65536, 1, None])
def test_explicit_video_index_must_be_valid_and_distinct(bad):
    value = probe()
    value['streams'][1]['index'] = bad
    with pytest.raises(ValueError, match='index|geometry'):
        video.timeline(value)


@pytest.mark.parametrize('raw', [b'{"streams":[],"streams":[]}',
    b'{"streams":[{"index":1,"index":2}]}', b'{"streams":[],"extra":NaN}',
    b'{"streams":[],"extra":Infinity}', b'{"streams":[],"extra":-Infinity}',
    b'{"streams":[],"extra":1e309}'])
def test_probe_json_rejects_duplicate_and_nonfinite_metadata(raw, monkeypatch):
    # Deliberately include otherwise valid metadata so acceptance cannot be
    # accidentally prevented by the separate audio/video count contract.
    valid = json.dumps(probe(), separators=(',', ':')).encode()
    if b'"extra"' in raw:
        raw = valid[:-1] + b',' + raw.split(b',',1)[1]
    elif b'"index"' in raw:
        raw = valid.replace(b'"index":1', b'"index":1,"index":1', 1)
    else:
        raw = valid[:-1] + b',' + valid[1:]
    monkeypatch.setattr(video, '_run', lambda *args: raw)
    with pytest.raises(ValueError, match='duplicate|non-finite'):
        video.probe_snapshot(b'fixture', 'synthetic-probe', lambda: False)


def test_normal_probe_unchanged():
    value = video.timeline(deepcopy(probe()))
    assert value['duration_ms'] == 1000 and value['codec'] == 'aac'
    assert value['audio_stream_index'] == 1
