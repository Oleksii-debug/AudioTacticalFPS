"""Real source import helpers, pinned detector and actual installed Tesseract.

These cases are required where selected by CI: absence of the English runtime
is a failure, never a skipped or synthetic successful recognition.
"""
from hashlib import sha256
import os
from pathlib import Path
import textwrap

import pytest
from PIL import Image, ImageDraw, ImageFont

from carr_library.extract import language_detection as lid, ocr_regions, page_ocr
from carr_library.extract.page_ocr import Config
from carr_library.extract.pinned_tessdata import POLICY, MODELS


TEXT = ('The research library preserves the original document and its exact words. '
        'A reader compares every proposed quotation with the printed page before approving it. '
        'The original source remains unchanged during language detection and regional review.')


def source(tmp_path):
    # The current importer admits PDF. This image-only PDF has no native text
    # layer; actual recognition must come from the selected Tesseract runtime.
    path = tmp_path / 'English scanned source.pdf'
    # Keep every physical line independently classifiable; a short orphan line
    # correctly defers automatic regional review under the production policy.
    lines = textwrap.wrap(TEXT, 65)
    assert all(sum(char.isalpha() for char in line) >= lid.MIN_LETTERS for line in lines)
    with Image.new('RGB', (1600, 650), 'white') as image:
        font = ImageFont.load_default(size=40)
        ImageDraw.Draw(image).multiline_text((55, 55), '\n'.join(lines),
                                             font=font, fill='black', spacing=25)
        image.save(path, 'PDF', resolution=150.0)
    from pypdf import PdfReader
    assert not (PdfReader(path).pages[0].extract_text() or '').strip()
    return path


@pytest.fixture
def actual_runtime(monkeypatch):
    # Full Windows CI supplies a sealed engine directory; ordinary Linux uses
    # its explicitly installed local Tesseract.
    if 'CARR_OCR_DIR' not in os.environ and os.environ.get('CARR_CI_OCR_DIR'):
        monkeypatch.setenv('CARR_OCR_DIR', os.environ['CARR_CI_OCR_DIR'])
    runtime = page_ocr.discover_ocr_runtime('eng')
    assert runtime is not None, 'This acceptance case requires actual English Tesseract.'
    return runtime


def test_actual_english_ocr_detects_language_and_keeps_region_and_source_evidence(
        tmp_path, actual_runtime):
    path = source(tmp_path)
    original = path.read_bytes()
    result = page_ocr.extract_page(path, 1, Config(languages='eng', dpi=150, timeout=120,
        model_policy=POLICY, automatic_languages=True))
    assert path.read_bytes() == original
    assert result['status'] == 'review_required' and result['printed_label_verified'] is False
    provenance = result['provenance']
    assert provenance['asset_sha256'] == sha256(original).hexdigest()
    assert provenance['ocr_model']['policy'] == POLICY
    assert provenance['ocr_model']['model_sha256'] == {'eng': MODELS['eng'][1]}
    assert provenance['ocr_model']['verification'] == 'staged_bytes_sha256'
    assert provenance['ocr_text'] == result['raw_text']
    assert 'research library' in result['raw_text'].lower()
    observation = provenance['language_detection']
    assert observation['model_sha256'] == lid.MODEL_SHA256
    assert observation['document']['language'] == 'en', observation
    accepted = [row for row in observation['regions'] if row['status'] == 'ocr_candidate']
    assert accepted, observation
    assert all(row['selected_model'] == 'eng' and row['raw_text'].strip()
               and row['raw_tsv'] and row['crop_rgb_sha256'] for row in accepted)
    assert 'automatic_language_candidates_require_review' in result['warnings']
    assert 'ocr_not_verified' in result['warnings']


def test_actual_manual_override_never_loads_or_executes_language_detector(
        tmp_path, actual_runtime, monkeypatch):
    path = source(tmp_path)
    def forbidden(*args, **kwargs):
        pytest.fail('Explicit manual OCR must not load the language detector.')
    monkeypatch.setattr(ocr_regions, 'Detector', forbidden)
    result = page_ocr.extract_page(path, 1, Config(languages='eng', timeout=120))
    assert 'research library' in result['raw_text'].lower()
    assert 'language_detection' not in result['provenance']
    assert result['status'] == 'review_required'


def test_actual_ocr_with_missing_detector_keeps_the_baseline_candidate(
        tmp_path, actual_runtime, monkeypatch):
    path = source(tmp_path)
    baseline = page_ocr.extract_page(path, 1, Config(languages='eng', timeout=120))
    def unavailable(**kwargs):
        raise lid.DetectorUnavailable('Deliberately unavailable for the boundary test.')
    monkeypatch.setattr(ocr_regions, 'Detector', unavailable)
    result = page_ocr.extract_page(path, 1, Config(languages='eng', timeout=120, automatic_languages=True))
    assert 'research library' in result['raw_text'].lower()
    assert result['raw_text'] == result['provenance']['ocr_text']
    assert result['provenance']['language_detection']['status'] == 'detector_unavailable'
    assert result['raw_text'] == baseline['raw_text']
    assert result['provenance']['ocr_tsv'] == baseline['provenance']['ocr_tsv']
    assert result['status'] == 'review_required'


@pytest.mark.parametrize('environment,expected', [
    ({'CARR_OCR_DIR': 'sealed-bundle/ocr', 'CARR_CI_OCR_DIR': 'prepared-source/ocr'},
     'sealed-bundle/ocr'),
    ({'CARR_CI_OCR_DIR': 'prepared-source/ocr'}, 'prepared-source/ocr'),
    ({'CARR_OCR_DIR': '', 'CARR_CI_OCR_DIR': 'prepared-source/ocr'}, ''),
    ({}, None),
], ids=['explicit-bundle-wins', 'source-default', 'explicit-empty-not-rebound', 'no-runtime-invented'])
def test_native_probe_environment_selection_preserves_explicit_runtime(environment, expected):
    # Serialization/selection control only; the three OCR cases above still
    # require and execute the real engine. No OCR result is mocked here.
    import importlib.util
    path = Path(__file__).resolve().parents[2] / 'scripts/windows_automatic_ocr_smoke.py'
    spec = importlib.util.spec_from_file_location('automatic_ocr_environment_probe', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    prior = dict(environment)
    module._seed_ci_ocr_environment(environment)
    assert environment.get('CARR_OCR_DIR') == expected
    assert {key: value for key, value in environment.items() if key != 'CARR_OCR_DIR'} == {
        key: value for key, value in prior.items() if key != 'CARR_OCR_DIR'}


@pytest.mark.parametrize('reason', ['weak', 'timeout'])
def test_actual_baseline_survives_low_confidence_or_optional_detector_timeout(
        tmp_path, actual_runtime, monkeypatch, reason):
    import subprocess
    path = source(tmp_path)
    original = path.read_bytes()
    manual = Config(languages='eng', dpi=150, timeout=120)
    baseline = page_ocr.extract_page(path, 1, manual)
    assert 'research library' in baseline['raw_text'].lower()
    class ReviewBoundary:
        def __init__(self, *, remaining):
            self.remaining = remaining
        def identify(self, text):
            self.remaining()
            if reason == 'timeout':
                raise subprocess.TimeoutExpired('bounded detector fixture', 12)
            return {'status': 'low_confidence', 'language': None,
                    'predicted_language': 'en', 'confidence': .51, 'margin': .02}
    monkeypatch.setattr(ocr_regions, 'Detector', ReviewBoundary)
    result = page_ocr.extract_page(path, 1, Config(languages='eng', dpi=150,
        timeout=120, automatic_languages=True))
    assert result['raw_text'] == baseline['raw_text']
    assert result['provenance']['ocr_tsv'] == baseline['provenance']['ocr_tsv']
    assert result['blocks'] == baseline['blocks']
    review = result['provenance']['language_detection']
    assert review['status'] == ('language_review_failed_or_timed_out' if reason == 'timeout'
                                else 'mixed_or_partial_region_candidates')
    if reason == 'weak':
        assert review['regions'] and all(row['selected_model'] is None
            and row['selection'] == 'low_confidence' for row in review['regions'])
    else:
        assert review['regions'] == []
    assert result['status'] == 'review_required' and result['printed_label_verified'] is False
    assert path.read_bytes() == original
