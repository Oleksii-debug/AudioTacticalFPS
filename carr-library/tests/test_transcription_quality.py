from carr_library.transcription_quality import review_recognized_words


def test_comparison_ignores_ukrainian_stress_and_preserves_slovak_diacritics():
    assert review_recognized_words("П’ять слів в Украї́ні!", "п'ять слів в Україні.")['matches']
    report = review_recognized_words('Slovenská knižnica.', 'Slovenska knižnica.')
    assert not report['matches']
    assert report['differences'] == (dict(kind='replace', expected_position=1,
                                        expected='Slovenská', recognized='Slovenska'),)


def test_omitted_and_inserted_words_are_visible_and_empty_audio_can_be_reviewed():
    report = review_recognized_words('We checked each word carefully.', 'We checked word very carefully.')
    assert report['differences'] == (
        dict(kind='delete', expected_position=3, expected='each', recognized=''),
        dict(kind='insert', expected_position=5, expected='', recognized='very'),
    )
    empty = review_recognized_words('One word.', '')
    assert empty['reference_words'] == 2 and empty['recognized_words'] == 0
    assert empty['differences'][0]['kind'] == 'delete'


import pytest
from itertools import product


@pytest.mark.parametrize('expected,recognized,counts', [
    ('Привіт world', 'привіт WORLD!', (0, 0, 0)),
    ('one two three', 'one four three', (1, 0, 0)),
    ('one two three', 'one three', (0, 1, 0)),
    ('one three', 'one two three', (0, 0, 1)),
    ('one two', '', (0, 2, 0)),
    ('one', 'one two three', (0, 0, 2)),
    ('a b c', 'b c a', (0, 1, 1)),
    ('a b', 'b a', (2, 0, 0)),
    ('П’ять слів в Украї́ні!', "п'ять слів в Україні.", (0, 0, 0)),
    ('Slovenská knižnica', 'Slovenska knižnica', (1, 0, 0)),
    ('a b a b', 'b a b a', (0, 1, 1)),
])
def test_minimum_word_error_counts(expected, recognized, counts):
    report = review_recognized_words(expected, recognized)
    assert (report['substitutions'], report['deletions'], report['insertions']) == counts
    assert report['word_errors'] == sum(counts)
    assert report['word_error_rate'] == sum(counts) / report['reference_words']
    assert report['recognized_words'] == report['reference_words'] - counts[1] + counts[2]


def test_word_error_rate_matches_independent_full_matrix():
    sequences = [tuple(words) for n in range(5) for words in product('ab', repeat=n)]
    for reference in sequences[1:]:
        for transcript in sequences:
            matrix = [list(range(len(transcript) + 1))]
            for i, word in enumerate(reference, 1):
                row = [i]
                for j, other in enumerate(transcript, 1):
                    row.append(min(matrix[-1][j] + 1, row[-1] + 1,
                                   matrix[-1][j - 1] + (word != other)))
                matrix.append(row)
            report = review_recognized_words(' '.join(reference), ' '.join(transcript))
            assert report['word_errors'] == matrix[-1][-1]
            assert report['recognized_words'] == (report['reference_words']
                - report['deletions'] + report['insertions'])


@pytest.mark.parametrize('expected,recognized', [('', 'word'), ('!!!', ''),
    ('word ' * 2001, 'word'), ('word', 'word ' * 2001), ('a' * 24001, 'a')])
def test_word_error_rate_retains_input_guards(expected, recognized):
    with pytest.raises(ValueError):
        review_recognized_words(expected, recognized)
