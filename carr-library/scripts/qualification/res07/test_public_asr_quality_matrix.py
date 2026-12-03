import copy
import pytest
from public_asr_quality_matrix import PROFILES, LANGUAGES, validate_observations, aggregate


def fixture():
    cases = [dict(row_index=i, id=i+10, audio_sha256=str(i)*64, reference='one two') for i in range(3)]
    rows = [dict(**case, selected_language=lang, decode_profile=profile, beam_size=beam,
                 vad_filter=False, condition_on_previous_text=False, inference_completed=True,
                 duration=2., elapsed_seconds=1., detected_language='uk', language_probability=.9,
                 segments=[dict(start=0., end=1., text='one')], transcript='one',
                 word_review=dict(reference_words=2, recognized_words=1, word_errors=1,
                                  substitutions=0, deletions=1, insertions=0))
            for case in cases for lang in LANGUAGES for profile, beam in PROFILES.items()]
    return cases, rows


def test_exact_matrix_and_micro_average():
    cases, rows = fixture()
    validate_observations(cases, rows)
    totals = aggregate(rows)
    assert totals['beam1']['uk']['word_error_rate'] == .5
    assert totals['beam5']['auto']['reference_words'] == 6
    assert totals['beam5']['auto']['elapsed_seconds'] == 3


def test_empty_output_is_measurable_not_execution_failure():
    cases, rows = fixture()
    rows[0].update(segments=[], transcript='')
    rows[0]['word_review'].update(recognized_words=0, word_errors=2, deletions=2)
    validate_observations(cases, rows)
    assert aggregate(rows)['beam1']['uk']['empty_transcripts'] == 1
    assert aggregate(rows)['beam1']['uk']['word_error_rate'] == 4/6


@pytest.mark.parametrize('field,value', [
    ('row_index', True), ('row_index', 99), ('id', 99), ('audio_sha256', 'f'*64),
    ('reference', 'different'), ('selected_language', 'en'), ('decode_profile', 'other'),
    ('beam_size', 5), ('beam_size', True), ('vad_filter', True), ('inference_completed', 1),
    ('condition_on_previous_text', True), ('duration', float('nan')), ('duration', -1),
    ('elapsed_seconds', -1), ('language_probability', 2), ('detected_language', ''),
    ('segments', [{'start': -1, 'end': 1, 'text': 'one'}]),
    ('segments', [{'start': 1, 'end': 0, 'text': 'one'}]),
    ('segments', [{'start': 0, 'end': float('inf'), 'text': 'one'}]),
    ('transcript', 'different'),
])
def test_invalid_observation(field, value):
    cases, rows = fixture()
    rows[0][field] = value
    with pytest.raises(ValueError):
        validate_observations(cases, rows)


def test_duplicate_cannot_replace_missing_row():
    cases, rows = fixture()
    rows[-1] = copy.deepcopy(rows[0])
    with pytest.raises(ValueError, match='duplicate'):
        validate_observations(cases, rows)


def test_incomplete_matrix():
    cases, rows = fixture()
    with pytest.raises(ValueError, match='Incomplete'):
        validate_observations(cases, rows[:-1])
