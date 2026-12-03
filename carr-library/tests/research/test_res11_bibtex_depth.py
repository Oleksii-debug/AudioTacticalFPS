"""Memoization must not make BibTeX depth limits depend on input order."""
from types import SimpleNamespace

import pytest

from carr_library.research import bibtex_import as bib


def _macros(count, reverse=False, terminal='{Дослідження Štúdia}'):
    pairs = [(f's{i}', SimpleNamespace(value=terminal if i == 0 else f's{i-1}'))
             for i in range(count)]
    return dict(reversed(pairs) if reverse else pairs)


@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('terminal', ['{Дослідження Štúdia}', 'jan'])
def test_macro_overdepth_rejected_in_either_order(reverse, terminal):
    definitions = _macros(bib.MAX_MACRO_DEPTH + 1, reverse, terminal)
    resolver = bib._Expressions(definitions)
    with pytest.raises(ValueError, match='nested'):
        for key in definitions:
            resolver.symbol(key, ())


@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('terminal,extra,expected', [
    ('{Дослідження Štúdia}', 0, 'Дослідження Štúdia'), ('jan', 1, 'January')])
def test_exact_macro_depth_preserves_values_and_provenance(reverse, terminal, extra, expected):
    count = bib.MAX_MACRO_DEPTH - extra
    definitions = _macros(count, reverse, terminal)
    resolver = bib._Expressions(definitions)
    for key in definitions:
        resolver.symbol(key, ())
    assert resolver.resolve(f'S{count-1}') == (expected, frozenset(definitions))


def test_cached_deep_branch_of_concatenation_still_counts():
    definitions = _macros(bib.MAX_MACRO_DEPTH)
    resolver = bib._Expressions(definitions)
    for key in definitions:
        resolver.symbol(key, ())
    definitions['extra'] = SimpleNamespace(value=f'{{prefix}} # S{bib.MAX_MACRO_DEPTH-1}')
    with pytest.raises(ValueError, match='nested'):
        resolver.symbol('extra', ())


def _records(count, reverse=False):
    pairs = []
    for i in range(count):
        key = f'r{i}'
        fields = {'title': f'Видання {i}', 'author': f'Author {i}', 'pages': str(i)}
        if i:
            fields['crossref'] = f'r{i-1}'
        else:
            fields['year'] = '2026'
            fields['doi'] = '10.1234/parent'
        pairs.append((key, (SimpleNamespace(key=key, entry_type='book'), fields, set(), [])))
    return dict(reversed(pairs) if reverse else pairs)


@pytest.mark.parametrize('reverse', [False, True])
def test_crossref_overdepth_rejected_in_either_order(reverse):
    with pytest.raises(ValueError, match='nested'):
        bib._inherit_records(_records(bib.MAX_CROSSREF_DEPTH + 1, reverse))


@pytest.mark.parametrize('reverse', [False, True])
def test_exact_crossref_depth_preserves_child_identity(reverse):
    records = _records(bib.MAX_CROSSREF_DEPTH, reverse)
    original = {key: dict(row[1]) for key, row in records.items()}
    resolved = bib._inherit_records(records)
    key = f'r{bib.MAX_CROSSREF_DEPTH-1}'
    assert resolved[key]['year'] == '2026'
    assert resolved[key]['title'] == original[key]['title']
    assert resolved[key]['author'] == original[key]['author']
    assert resolved[key]['pages'] == original[key]['pages']
    assert 'doi' not in resolved[key]
    assert {key: row[1] for key, row in records.items()} == original
