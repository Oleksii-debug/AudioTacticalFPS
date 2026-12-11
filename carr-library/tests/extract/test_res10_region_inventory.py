"""Bounded region inventory must not silently omit late words of admitted groups."""
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest
from PIL import Image

@pytest.fixture
def regions(monkeypatch):
    # Isolate the region adapter from optional detector and OCR binaries. The
    # actual production module is executed; synthetic dependencies do no OCR.
    package = '_res10_region_fixture'
    parent = types.ModuleType(package)
    parent.__path__ = []
    monkeypatch.setitem(sys.modules, package, parent)
    languages = types.ModuleType(package + '.ocr_languages')
    languages.model_ids = lambda value: tuple(value.split('+'))
    monkeypatch.setitem(sys.modules, languages.__name__, languages)
    detection = types.ModuleType(package + '.language_detection')
    class Detector:
        def __init__(self, *, remaining):
            remaining()
        def identify(self, text):
            return {'language': 'en'}
    detection.Detector = Detector
    detection.DetectorUnavailable = type('DetectorUnavailable', (RuntimeError,), {})
    detection.POLICY = 'synthetic-fixture'
    detection.MODEL_SHA256 = 'synthetic-fixture'
    detection.VERSION = 'fixture'
    detection.MIN_CONFIDENCE = .8
    detection.MIN_MARGIN = .1
    detection.MIN_LETTERS = 10
    detection.choose_model = lambda decision, selected: ('eng', 'fixture')
    monkeypatch.setitem(sys.modules, detection.__name__, detection)
    # Default to production source in the checkout, with a harness override
    # for standalone, independently blob-verified source copies.
    path = Path(os.environ.get('RES10_REGION_SOURCE', Path(__file__).resolve().parents[2] / 'src/carr_library/extract/ocr_regions.py'))
    spec = importlib.util.spec_from_file_location(package + '.ocr_regions', path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def word(group, n, script, *, line=None):
    return {'line': (group, 1, n + 1 if line is None else line), 'text': f'{script}-{group}-{n}',
            'bbox': (10 + n * 2, group * 4, 2, 3), 'confidence': 90.0}


@pytest.mark.parametrize('limit', [1, 2, 3, 5, 8, 12])
@pytest.mark.parametrize('excess', [0, 1, 3, 7])
@pytest.mark.parametrize('revisit', [1, 3, 5])
@pytest.mark.parametrize('cap', [1, 2, 4, 8])
@pytest.mark.parametrize('script', ['ґанок', 'ľúbiť', 'source'])
def test_admitted_groups_keep_late_rows(regions, monkeypatch, limit, excess, revisit, cap, script):
    monkeypatch.setattr(regions, 'MAX_REGIONS', limit)
    monkeypatch.setattr(regions, 'MAX_REGION_WORDS', cap)
    blocks = [word(g, 0, script) for g in range(1, limit + excess + 1)]
    for n in range(1, revisit + 1):
        blocks.extend(word(g, n, script) for g in range(limit + excess, 0, -1))
    expected = {}
    for item in blocks:
        key = item['line'][:2]
        if key not in expected and len(expected) >= limit:
            continue
        expected.setdefault(key, []).append(item)
    actual, truncated = regions._regions(iter(blocks))
    assert truncated == (excess > 0)
    assert len(actual) == limit
    for group, (key, all_words) in zip(actual, expected.items()):
        kept = all_words[:cap]
        assert group['source_paragraph'] == list(key)
        assert group['words'] == kept
        assert group['word_limit'] == (len(all_words) > cap)
        assert group['bbox'] == [min(w['bbox'][0] for w in kept),
                                 min(w['bbox'][1] for w in kept),
                                 max(w['bbox'][0] + w['bbox'][2] for w in kept),
                                 max(w['bbox'][1] + w['bbox'][3] for w in kept)]


@pytest.mark.parametrize('limit', [1, 2, 5, 12])
@pytest.mark.parametrize('script', ['ґанок', 'ľúbiť', 'source'])
def test_truncated_inventory_retains_baseline_and_complete_admitted_crops(regions, monkeypatch, limit, script):
    monkeypatch.setattr(regions, 'MAX_REGIONS', limit)
    # These horizontal, equal-y word boxes belong to one physical line. This
    # inventory fixture must preserve that geometry when late words arrive.
    blocks = [word(g, 0, script, line=1) for g in range(1, limit + 2)]
    blocks += [word(g, 5, script, line=1) for g in range(1, limit + 1)]
    page = types.ModuleType(regions.__package__ + '.page_ocr')
    page._matching_ocr_blocks = lambda tsv, size, raw: blocks if tsv == 'baseline' else []
    monkeypatch.setitem(sys.modules, page.__name__, page)
    calls = []
    def recognize(crop, name, **kwargs):
        calls.append((name, crop.size))
        return '', 'synthetic-region'
    cfg = types.SimpleNamespace(languages='eng+ukr', max_pixels=1_000_000)
    with Image.new('RGB', (100, 100), 'white') as image:
        observed, candidate = regions.language_candidates(image, 'baseline', 'baseline', cfg, lambda: 60, recognize)
    assert candidate is None
    assert observed['region_inventory_truncated'] is True
    assert observed['status'] == 'mixed_or_partial_region_candidates'
    assert len(calls) == limit
    assert len(observed['regions']) == limit
    for i, observation in enumerate(observed['regions'], 1):
        assert observation['first_pass_text'] == f'{script}-{i}-0 {script}-{i}-5'
        assert observation['bbox'] == [10, i * 4, 12, 3]
        assert observation['word_inventory_truncated'] is False
        # This fixture deliberately recognizes no second-pass words.  It
        # remains independent evidence and cannot authorize a page replacement.
        assert observation['status'] == 'empty_region_candidate'
        assert observation['raw_text'] == '' and observation['blocks'] == []
    assert all(name.startswith('language-region-') for name, _ in calls)


def test_empty_inventory(regions):
    assert regions._regions(iter(())) == ((), False)
