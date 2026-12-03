"""Pure shared labels: no native GUI or service authorization claim."""
from itertools import permutations
import unicodedata

from carr_library.ui.scope_bindings import scope_labels


def test_unique_unicode_labels_unchanged():
    assert scope_labels(iter([('a', None, 'Бібліотека'), ('a', 't', 'Výskum')])) == [
        'Бібліотека', 'Výskum']


def test_library_and_topic_none_disambiguation():
    labels = scope_labels([('a', None, 'Same'), ('a', 'none', 'Same')])
    assert labels == ['Same (library a; library only)', 'Same (library a; topic none)']


def test_generated_label_collision_in_both_orders():
    rows = [('a', 'one', 'Same'), ('a', 'two', 'Same'),
            ('a', 'three', 'Same (library a; topic one)')]
    for ordered in (rows, list(reversed(rows))):
        labels = scope_labels(ordered)
        assert len(labels) == len(set(labels)) == 3
        assert all(label.startswith(row[2]) for row, label in zip(ordered, labels))


def test_empty_choices():
    assert scope_labels([]) == []


import unicodedata
import pytest


@pytest.mark.parametrize('names', [
    ('Café', 'Cafe\u0301'),
    ('Історія', 'Історія '),
    ('Research  methods', 'Research methods'),
])
def test_presentation_collision(names):
    rows = [('a', 'one', names[0]), ('a', 'two', names[1])]
    labels = scope_labels(rows)
    assert len(set(labels)) == 2
    assert len({' '.join(unicodedata.normalize('NFC', x).split()) for x in labels}) == 2
    assert all(label.startswith(row[2]) for row, label in zip(rows, labels))


def test_canonical_generated_label_collisions_preserve_names_and_order():
    rows = [('a', 'one', 'Café'), ('a', 'two', 'Cafe\u0301'),
            ('a', 'three', 'CAFÉ (LIBRARY a; TOPIC one)'),
            ('a', 'four', 'Café (library a; topic one) (choice 2)')]
    for ordered in permutations(rows):
        labels = scope_labels(ordered)
        keys = {' '.join(unicodedata.normalize('NFC', label).split()).casefold() for label in labels}
        assert len(keys) == len(ordered)
        assert all(label.startswith(row[2]) for row, label in zip(ordered, labels))


def test_case_equivalent_identifiers_get_distinct_presentation_without_retargeting():
    labels = scope_labels([('a', None, 'Same'), ('A', None, 'same')])
    assert labels == ['Same (library a; library only)', 'same (library A; library only) (choice 2)']


def _uk(message, **values):
    return {
        'library only': 'лише бібліотека',
        'topic {topic}': 'тема {topic}',
        '{label} (library {workspace}; {kind})': '{label} (бібліотека {workspace}; {kind})',
        '{original} (choice {number})': '{original} (варіант {number})',
    }[message].format(**values)


def test_localized_labels_keep_braces_and_unicode_literal():
    rows = [('a{w}', None, 'Café {name}'), ('a{w}', '{t}', 'Cafe\u0301 {name}')]
    assert scope_labels(rows, translate=_uk) == [
        'Café {name} (бібліотека a{w}; лише бібліотека)',
        'Cafe\u0301 {name} (бібліотека a{w}; тема {t})',
    ]


def test_localized_generated_collisions_all_permutations():
    rows = [('a', 'one', 'Café'), ('a', 'two', 'Cafe\u0301'),
            ('a', 'three', 'CAFÉ (БІБЛІОТЕКА a; ТЕМА one)'),
            ('a', 'four', 'Café (бібліотека a; тема one) (варіант 2)')]
    for ordered in permutations(rows):
        labels = scope_labels(ordered, translate=_uk)
        keys = {' '.join(unicodedata.normalize('NFC', label).split()).casefold() for label in labels}
        assert len(keys) == len(ordered)
        assert all(label.startswith(row[2]) for row, label in zip(ordered, labels))


def test_unique_titles_never_passed_to_translator():
    def forbidden(*args, **kwargs):
        raise AssertionError('unique title must not be translated')
    assert scope_labels([('a', None, 'Пошук {literal}')], translate=forbidden) == ['Пошук {literal}']
