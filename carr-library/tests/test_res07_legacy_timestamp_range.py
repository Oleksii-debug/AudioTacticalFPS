"""Archived transcript timestamp validation must not leak OverflowError."""
import json

import pytest
from carr_library import legacy_transcription_values as values


@pytest.mark.parametrize('bad', [10**400, -(10**400)], ids=['positive', 'negative'])
@pytest.mark.parametrize('field', ['duration', 'segment_start', 'segment_end', 'word_start', 'word_end'])
def test_large_json_integer_is_rejected_by_result_validator(bad, field):
    word = dict(start=0.1, end=0.9, word='Привіт')
    segment = dict(start=0, end=1, text='Привіт', words=[word])
    result = dict(language='uk', duration=1, segments=[segment], text='Привіт')
    if field == 'duration':
        result[field] = bad
    else:
        kind, name = field.split('_')
        (segment if kind == 'segment' else word)[name] = bad
    # Real untrusted JSON parsing, not an int subclass or a mock.
    parsed = json.loads(json.dumps(result, ensure_ascii=False))
    with pytest.raises(ValueError, match='invalid timestamp'):
        values.validated_result(parsed, parsed['text'])


@pytest.mark.parametrize('bad', [10**400, -(10**400), True, None, -1, 30*86400+1, float('nan'), float('inf')],
                         ids=['huge-positive', 'huge-negative', 'bool', 'null', 'negative', 'too-late', 'nan', 'inf'])
@pytest.mark.parametrize('vtt', [False, True])
def test_invalid_timestamp_formatter_rejected(bad, vtt):
    with pytest.raises(ValueError, match='invalid timestamp'):
        values.timestamp(bad, vtt=vtt)


@pytest.mark.parametrize('time,expected', [(0, '00:00:00'), (59.9999, '00:01:00'),
                                            (3599.9999, '01:00:00'), (30*86400, '720:00:00')])
def test_valid_timestamp_format_unchanged(time, expected):
    assert values.timestamp(time) == expected + ',000'
    assert values.timestamp(time, vtt=True) == expected + '.000'
