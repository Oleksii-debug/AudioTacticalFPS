"""Numeric admission tests for the supplied ASR bridge and native diarization.

No model is loaded and no native process is started by these tests.
"""
import pytest

from scripts import supplied_asr_v43_bridge as bridge
from carr_library import transcription_diarization as native

LIMIT = 30 * 86400


@pytest.mark.parametrize('bad', [
    LIMIT + 1, LIMIT + .001, 10**100, 1e308, float('inf'), float('nan'), -1, True,
])
def test_duration_bound(bad):
    with pytest.raises(ValueError, match='language and duration'):
        bridge.verified_segments(dict(detected_language='uk', duration=bad, segments=[]),
                                 dict(language='auto'))


@pytest.mark.parametrize('start,end', [
    (LIMIT, LIMIT + .5), (LIMIT + .1, LIMIT + .5), (0, LIMIT + 1),
])
def test_segment_bound(start, end):
    rows = [dict(start=start, end=end, text='текст')]
    with pytest.raises(ValueError, match='transcript timing'):
        bridge.verified_segments(dict(detected_language='uk', duration=LIMIT, segments=rows),
                                 dict(language='auto'))


@pytest.mark.parametrize('duration,end', [(0, 0), (2, 2.5), (LIMIT, LIMIT)])
def test_existing_timestamp_contract(duration, end):
    rows = [dict(start=0, end=end, text='text')]
    assert bridge.verified_segments(dict(detected_language='uk', duration=duration, segments=rows),
                                    dict(language='uk')) == rows


@pytest.mark.parametrize('bad', [
    10**400, -(10**400), 0, 604801, float('inf'), float('nan'), True, '60', None,
])
def test_diarization_invalid_deadline(bad, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('Invalid deadline reached model admission.')
    monkeypatch.setattr(native, 'content_hash', forbidden)
    with pytest.raises(ValueError, match='speaker detection deadline'):
        native.diarize_project(None, None, None, expected_manifest_sha256='', private_root=None,
                               timeout=bad)


@pytest.mark.parametrize('good', [1, 1.5, 604800])
def test_diarization_valid_deadline(good, monkeypatch):
    class ReachedAdmission(Exception):
        pass
    def admitted(*args, **kwargs):
        raise ReachedAdmission()
    monkeypatch.setattr(native, 'content_hash', admitted)
    with pytest.raises(ReachedAdmission):
        native.diarize_project(None, None, None, expected_manifest_sha256='', private_root=None,
                               timeout=good)
