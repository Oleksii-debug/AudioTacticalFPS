"""The numeric WER and its optimal edit trace must describe the same alignment."""
from itertools import product
import pytest
from carr_library import transcription_quality as quality


def count_and_replay(expected, recognized, report):
    first, second = quality._words(expected), quality._words(recognized)
    cursor = 0
    replay = []
    counts = dict(replace=0, delete=0, insert=0)
    for row in report['minimum_edit_differences']:
        start = row['expected_position'] - 1
        assert cursor <= start <= len(first)
        replay.extend(first[cursor:start])
        a, b = tuple(row['expected'].split()), tuple(row['recognized'].split())
        assert first[start:start + len(a)] == a
        if row['kind'] == 'replace':
            assert len(a) == len(b) > 0
            assert all(x.casefold() != y.casefold() for x, y in zip(a, b))
        elif row['kind'] == 'delete':
            assert a and not b
        else:
            assert row['kind'] == 'insert' and not a and b
        counts[row['kind']] += max(len(a), len(b))
        replay.extend(b)
        cursor = start + len(a)
    replay.extend(first[cursor:])
    assert tuple(w.casefold() for w in replay) == tuple(w.casefold() for w in second)
    assert (counts['replace'], counts['delete'], counts['insert']) == (
        report['substitutions'], report['deletions'], report['insertions'])
    assert sum(counts.values()) == report['word_errors']


@pytest.mark.parametrize('expected,recognized', [
    ('a b', 'b a'), ('a b a b', 'b a b a'),
    ('we checked each word carefully', 'we checked word very carefully'),
    ('один два один три', 'два один два три'),
    ('П’ять books', "п'ять BOOKS!"), ('', ''), ('', 'unexpected words'),
    ('one two', ''), ('one', 'one two three'), ('one two', 'three four'),
    ('a a b a', 'a b a b'), ('x y z', 'z y x'),
    ('one two three', 'four two five six'), ('one two three four', 'one four'),
])
def test_trace_reconstructs_hypothesis_and_counts(expected, recognized):
    report = quality.review_recognized_words(expected, recognized, allow_empty_reference=not expected)
    count_and_replay(expected, recognized, report)


def test_reading_aid_retains_existing_semantics_but_minimum_trace_is_distinct():
    report = quality.review_recognized_words('a b', 'b a')
    assert report['substitutions'] == 2
    assert report['minimum_edit_differences'] == (dict(kind='replace', expected_position=1,
                                                     expected='a b', recognized='b a'),)
    assert report['differences'] != report['minimum_edit_differences']
    assert report['differences_semantics'] == 'reading_aid_not_minimum_edit_alignment'


def test_exhaustive_small_sequences_reconstruct_and_match_full_matrix():
    sequences = [p for n in range(5) for p in product(('a','b'), repeat=n)]
    for a in sequences:
        for b in sequences:
            x, y = ' '.join(a), ' '.join(b)
            report = quality.review_recognized_words(x, y, allow_empty_reference=not a)
            count_and_replay(x, y, report)
            matrix = [list(range(len(b)+1))]
            for i, word in enumerate(a, 1):
                row = [i]
                for j, other in enumerate(b, 1):
                    row.append(min(matrix[-1][j]+1, row[-1]+1, matrix[-1][j-1]+(word != other)))
                matrix.append(row)
            assert report['word_errors'] == matrix[-1][-1]


def test_maximum_word_budget_trace_is_complete():
    expected, recognized = 'a b ' * 1000, 'b a ' * 1000
    report = quality.review_recognized_words(expected, recognized)
    count_and_replay(expected, recognized, report)
    assert report['word_errors'] == 2
