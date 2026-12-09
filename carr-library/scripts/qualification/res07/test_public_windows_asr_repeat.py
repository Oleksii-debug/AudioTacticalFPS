"""Synthetic receipt contracts for the exact same-input diagnostic, not model evidence."""
import copy
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
try:
    import public_windows_asr_repeat as S
finally:
    sys.path.pop(0)


def fixture():
    cases = {i: {'frames': 32000, 'sha256': f'{i:064x}', 'reference': 'speech'} for i in range(3)}
    rows = []
    for i, case in cases.items():
        for mode in S.MODES:
            for repeat in range(S.REPEATS):
                rows.append(dict(pair=i, mode=mode, repeat=repeat, audio_sha256=case['sha256'],
                    reference='speech', duration=2., inference_completed=True, decoder_calls=1,
                    language_probability=.9, detected_language='en', transcript='speech',
                    configured_temperatures=[0., .2] if mode == 'default' else [0.],
                    segment_temperatures=[0.], segments=[dict(start=0., end=1., text='speech')]))
    def w(reference, transcript):
        return dict(word_errors=int(reference != transcript), reference_words=1,
                    word_error_rate=float(reference != transcript))
    def c(reference, transcript):
        return dict(character_errors=int(reference != transcript), reference_characters=6,
                    character_error_rate=int(reference != transcript)/6)
    return rows, cases, SimpleNamespace(review_recognized_words=w, review_recognized_characters=c)


def test_same_input_repeats_are_not_extra_quality_claims():
    rows, cases, quality = fixture()
    scores, groups = S.score_rows(rows, cases, quality)
    assert len(scores) == 18 and len(groups) == 6
    assert all(g['distinct_transcripts'] == g['distinct_segment_sequences'] == 1 for g in groups)
    assert all(g['boundary_failures'] == g['positive_temperature_runs'] == 0 for g in groups)


def test_positive_temperature_variation_and_boundary_remain_visible():
    rows, cases, quality = fixture()
    row = rows[0]
    row['segment_temperatures'] = [.2]
    row['segments'] = [dict(start=0., end=2.1, text='wrong')]
    row['transcript'] = 'wrong'
    scores, groups = S.score_rows(rows, cases, quality)
    assert scores[0]['boundary'] == 'FAIL'
    assert groups[0]['distinct_transcripts'] == groups[0]['distinct_segment_sequences'] == 2
    assert groups[0]['positive_temperature_runs'] == groups[0]['boundary_failures'] == 1
    assert groups[0]['WER_range'] == [0., 1.]


@pytest.mark.parametrize('bad', ['duplicate', 'missing', 'wrong_hash', 'wrong_reference',
    'fixed_sampling', 'unexpected_segment_sampling', 'wrong_segment_count', 'wrong_transcript', 'wrong_duration'])
def test_bad_repeat_receipts_rejected(bad):
    rows, cases, quality = fixture()
    if bad == 'duplicate':
        rows.append(copy.deepcopy(rows[0]))
    elif bad == 'missing':
        rows.pop()
    elif bad == 'wrong_hash':
        rows[0]['audio_sha256'] = 'f'*64
    elif bad == 'wrong_reference':
        rows[0]['reference'] = 'unrelated'
    elif bad == 'fixed_sampling':
        rows[3]['configured_temperatures'] = [0., .2]
    elif bad == 'unexpected_segment_sampling':
        rows[3]['segment_temperatures'] = [.2]
    elif bad == 'wrong_segment_count':
        rows[0]['segment_temperatures'] = []
    elif bad == 'wrong_transcript':
        rows[0]['transcript'] = 'unrelated'
    elif bad == 'wrong_duration':
        rows[0]['duration'] = 3.
    with pytest.raises(ValueError):
        S.score_rows(rows, cases, quality)
