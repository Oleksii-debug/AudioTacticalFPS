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


@pytest.mark.parametrize('field', ['duration', 'elapsed_seconds', 'language_probability'])
def test_integer_overflow_is_invalid_observation(field):
    cases, rows = fixture()
    rows[0][field] = 10**400
    with pytest.raises(ValueError, match='metadata'):
        validate_observations(cases, rows)


def test_segment_cannot_extend_outside_recorded_duration():
    cases, rows = fixture()
    rows[0]['segments'][0]['end'] = 2.021
    with pytest.raises(ValueError, match='boundaries'):
        validate_observations(cases, rows)


def test_whisper_timestamp_rounding_is_allowed():
    cases, rows = fixture()
    rows[0]['segments'][0]['end'] = 2.02
    validate_observations(cases, rows)


def test_numeric_id_type_is_not_coerced():
    cases, rows = fixture()
    rows[0]['id'] = float(rows[0]['id'])
    with pytest.raises(ValueError, match='pinned case'):
        validate_observations(cases, rows)


@pytest.mark.parametrize('field,value', [
    ('reference_words', 0), ('recognized_words', -1), ('word_errors', True),
    ('word_errors', 0), ('deletions', 3), ('insertions', 1), ('substitutions', 4),
    ('word_errors', 1.0), ('deletions', None),
])
def test_aggregate_rejects_impossible_word_counts(field, value):
    _, rows = fixture()
    rows[0]['word_review'][field] = value
    with pytest.raises(ValueError, match='word counts'):
        aggregate(rows)


def test_aggregate_rejects_duplicate_score():
    _, rows = fixture()
    # Same language/profile, different input: counts remain unchanged.
    rows[4] = copy.deepcopy(rows[0])
    with pytest.raises(ValueError, match='score matrix'):
        aggregate(rows)


def test_aggregate_rejects_extra_unscored_profile():
    _, rows = fixture()
    extra = copy.deepcopy(rows[0])
    extra['decode_profile'] = 'other'
    with pytest.raises(ValueError, match='score matrix'):
        aggregate(rows + [extra])


def test_matched_reference_word_counts_are_identical():
    _, rows = fixture()
    rows[0]['word_review'].update(reference_words=3, deletions=2, word_errors=2)
    with pytest.raises(ValueError, match='matched reference'):
        aggregate(rows)


@pytest.mark.parametrize('index', [1, 2, 3])
def test_matched_input_duration_cannot_change(index):
    cases, rows = fixture()
    rows[index]['duration'] = 2.001
    with pytest.raises(ValueError, match='duration'):
        validate_observations(cases, rows)
    with pytest.raises(ValueError, match='duration'):
        aggregate(rows)


@pytest.mark.parametrize('field,value', [
    ('elapsed_seconds', -1), ('elapsed_seconds', float('nan')),
    ('elapsed_seconds', 10**400), ('detected_language', ''),
    ('language_probability', 2), ('duration', 0), ('inference_completed', False),
    ('vad_filter', True), ('beam_size', True), ('condition_on_previous_text', True),
    ('transcript', None), ('transcript', 'different'),
    ('segments', [{'start': 0, 'end': 3, 'text': 'one'}]),
    ('id', 10.0),
])
def test_aggregate_rejects_unvalidated_observation(field, value):
    _, rows = fixture()
    rows[0][field] = value
    with pytest.raises(ValueError):
        aggregate(rows)


@pytest.mark.parametrize('field', ['elapsed_seconds', 'detected_language', 'transcript', 'id', 'audio_sha256', 'reference'])
def test_aggregate_rejects_missing_field(field):
    _, rows = fixture()
    for row in rows:
        del row[field]
    with pytest.raises(ValueError):
        aggregate(rows)


def test_aggregate_rejects_infinite_total_elapsed_seconds():
    _, rows = fixture()
    for row in rows:
        row['elapsed_seconds'] = 1e308
    with pytest.raises(ValueError, match='elapsed'):
        aggregate(rows)


def test_matched_durations_vary_between_distinct_inputs_only():
    cases, rows = fixture()
    for row in rows:
        row['duration'] = 2 + row['row_index']
    validate_observations(cases, rows)
    assert aggregate(rows)['beam5']['auto']['reference_words'] == 6
