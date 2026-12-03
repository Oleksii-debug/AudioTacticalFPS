"""Optional OCR must preserve a nonempty baseline on empty or malformed alternatives."""
import csv
from types import SimpleNamespace

import pytest
from PIL import Image

from carr_library.extract import ocr_regions as regions

HEADER = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'


def wire(words, *, groups=1, distinct=False):
    return ' '.join(words), HEADER + ''.join(
        f'5\t1\t1\t{i % groups + 1}\t1\t{i + 1}\t{5 + (i % 8) * 8 if distinct else 5}\t{5 + (i // 8) * 8 if distinct else 5}\t6\t6\t95\t{word}\n'
        for i, word in enumerate(words))


@pytest.fixture
def classifier(monkeypatch):
    class Detector:
        def __init__(self, remaining):
            remaining()

        def identify(self, text):
            return {'language': 'en'}

    monkeypatch.setattr(regions, 'Detector', Detector)
    monkeypatch.setattr(regions, 'choose_model', lambda decision, selected: ('eng', 'selected'))


@pytest.mark.parametrize('groups', [1, 2, 4, 8, 12])
@pytest.mark.parametrize('words', [['alpha'], ['café', 'naïve'], ['їжак', 'Ґанок'], ['a', 'b', 'c']])
@pytest.mark.parametrize('empty', ['', ' ', '\n\f', '\t\r\n'])
@pytest.mark.parametrize('stage', ['region', 'page'])
def test_empty_alternative_retains_baseline(classifier, groups, words, empty, stage):
    raw, tsv = wire(words * groups, groups=groups)
    calls = []

    def recognize(image, name, **kwargs):
        calls.append(name)
        if (stage == 'region' and name == f'language-region-{groups}') or (stage == 'page' and name == 'language-page'):
            return empty, HEADER
        return wire(words)

    config = SimpleNamespace(languages='eng+ukr', max_pixels=20_000_000)
    with Image.new('RGB', (80, 80), 'white') as image:
        result, candidate = regions.language_candidates(image, raw, tsv, config, lambda: 60, recognize)
    assert candidate is None
    if stage == 'region':
        assert 'language-page' not in calls
        assert result['status'] == 'mixed_or_partial_region_candidates'
        assert result['regions'][-1]['status'] == 'empty_region_candidate'
        assert result['regions'][-1]['raw_text'] == empty
        assert result['regions'][-1]['blocks'] == []
    else:
        assert calls[-1] == 'language-page'
        assert result['status'] == 'empty_page_candidate'
    assert len(result['regions']) == groups
    assert all(r['status'] == 'ocr_candidate' for r in result['regions'][:groups - 1])


@pytest.mark.parametrize('stage', ['baseline', 'region', 'page'])
@pytest.mark.parametrize('limit', [64, 128, 256, 1024, 4096])
@pytest.mark.parametrize('symbol', ['a', 'ї', 'é'])
def test_csv_field_overflow_is_optional_failure(classifier, stage, limit, symbol):
    valid = wire(['alpha'])
    invalid = wire([symbol * (limit + 1)])
    raw, tsv = invalid if stage == 'baseline' else valid

    def recognize(image, name, **kwargs):
        if (stage == 'region' and name == 'language-region-1') or (stage == 'page' and name == 'language-page'):
            return invalid
        return valid

    previous = csv.field_size_limit(limit)
    try:
        with Image.new('RGB', (80, 80), 'white') as image:
            result, candidate = regions.language_candidates(image, raw, tsv,
                SimpleNamespace(languages='eng+ukr', max_pixels=20_000_000), lambda: 60, recognize)
    finally:
        csv.field_size_limit(previous)
    assert candidate is None
    assert result['status'] == 'language_review_failed_or_timed_out'
    assert 'field' in result['detail'].lower()


@pytest.mark.parametrize('groups', [1, 2, 4, 8, 12])
@pytest.mark.parametrize('word', ['alpha', 'їжак', 'café'])
def test_nonempty_valid_candidate_still_admitted(classifier, groups, word):
    raw, tsv = wire([word] * groups, groups=groups, distinct=True)
    with Image.new('RGB', (80, 80), 'white') as image:
        result, candidate = regions.language_candidates(image, raw, tsv,
            SimpleNamespace(languages='eng+ukr', max_pixels=20_000_000), lambda: 60,
            lambda image, name, **kwargs: (wire([word] * groups, groups=groups, distinct=True)
                if name == 'language-page' else wire([word])))
    assert candidate == wire([word] * groups, groups=groups, distinct=True)
    assert result['status'] == 'single_language_page_candidate'
    assert result['first_pass_raw_text'] == raw
    assert result['first_pass_raw_tsv'] == tsv


@pytest.mark.parametrize('groups', [2, 4, 8, 12])
@pytest.mark.parametrize('word', ['alpha', 'їжак', 'café'])
def test_nonempty_duplicate_geometry_retains_baseline(classifier, groups, word):
    raw, tsv = wire([word] * groups, groups=groups)
    with Image.new('RGB', (80, 80), 'white') as image:
        result, candidate = regions.language_candidates(image, raw, tsv,
            SimpleNamespace(languages='eng+ukr', max_pixels=20_000_000), lambda: 60,
            lambda image, name, **kwargs: ((raw, tsv)
                if name == 'language-page' else wire([word])))
    assert candidate is None
    assert result['status'] == 'page_candidate_incomplete_geometry'
    assert (result['first_pass_raw_text'], result['first_pass_raw_tsv']) == (raw, tsv)
    assert (result['candidate_raw_text'], result['candidate_raw_tsv']) == (raw, tsv)


@pytest.mark.parametrize('stage', ['region', 'page'])
def test_interruption_still_propagates(classifier, stage):
    raw, tsv = wire(['alpha'])

    def recognize(image, name, **kwargs):
        if (stage == 'region' and name == 'language-region-1') or (stage == 'page' and name == 'language-page'):
            raise InterruptedError('stop')
        return raw, tsv

    with Image.new('RGB', (80, 80), 'white') as image, pytest.raises(InterruptedError, match='stop'):
        regions.language_candidates(image, raw, tsv,
            SimpleNamespace(languages='eng+ukr', max_pixels=20_000_000), lambda: 60, recognize)
