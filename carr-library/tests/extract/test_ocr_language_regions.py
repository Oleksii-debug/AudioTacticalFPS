"""Actual paragraph crops and independent second-pass evidence; synthetic OCR callback."""
from copy import deepcopy
from hashlib import sha256
import subprocess

import pytest
from PIL import Image

from carr_library.extract.page_ocr import Config, _TSV_FIELDS
from carr_library.extract import ocr_regions as regions
from carr_library.extract.language_detection import MIN_CONFIDENCE


EN = 'The research library keeps the original document and exact wording for every source quotation.'
UK = 'Дослідницька бібліотека зберігає оригінальний документ і точні слова для кожної цитати.'


def layout(texts, width=1000):
    rows = ['\t'.join(_TSV_FIELDS)]
    for paragraph, text in enumerate(texts, 1):
        rows.append('\t'.join(map(str, [5, 1, paragraph, 1, 1, 1,
            20, 20 + (paragraph - 1) * 130, width - 40, 70, 95, text])))
    return '\n'.join(rows) + '\n'


def fixture_recognize(calls, *, fail_at=None):
    def recognize(image, name, *, languages, psm, maximum, budget):
        budget()
        calls.append({'name': name, 'languages': languages, 'psm': psm,
                      'size': image.size, 'sha256': sha256(image.tobytes()).hexdigest()})
        if fail_at is not None and len(calls) == fail_at:
            raise OSError('synthetic later OCR failure')
        text = 'Second pass preserves an independent regional candidate.'
        # Whole-page output must cover the existing paragraph geometry;
        # regional output is in the independent crop coordinate frame.
        box = (20, 20, image.width - 40, 70) if name == 'language-page' else (
            1, 1, image.width - 2, image.height - 2)
        rows = ['\t'.join(_TSV_FIELDS), '\t'.join(map(str,
            [5, 1, 1, 1, 1, 1, *box, 96, text]))]
        return text, '\n'.join(rows) + '\n'
    return recognize


def test_real_detector_mixed_regions_keep_original_offsets_and_independent_raw_outputs():
    with Image.new('RGB', (1000, 400), 'white') as image:
        calls = []
        raw, tsv = EN + '\n\n' + UK, layout([EN, UK])
        observations, selected = regions.language_candidates(image, raw, tsv,
            Config(languages='eng+ukr', automatic_languages=True), lambda: 30,
            fixture_recognize(calls))
    assert selected is None  # No invented concatenation or exact mixed-page ordering.
    assert [row['detection']['language'] for row in observations['regions']] == ['en', 'uk']
    assert [call['languages'] for call in calls] == ['eng', 'ukr']
    assert all(call['psm'] == 6 for call in calls)
    assert observations['status'] == 'mixed_or_partial_region_candidates'
    assert observations['regions'][0]['bbox'] == [20, 20, 960, 70]
    assert observations['regions'][1]['crop_bbox'] == [16, 146, 968, 78]
    assert all(row['status'] == 'ocr_candidate' and row['raw_tsv'] and row['blocks']
               for row in observations['regions'])


def test_single_language_page_candidate_preserves_exact_baseline_text_and_tsv():
    with Image.new('RGB', (1000, 200), 'white') as image:
        calls, raw, tsv = [], EN, layout([EN])
        observations, selected = regions.language_candidates(image, raw, tsv,
            Config(languages='eng+ukr', automatic_languages=True), lambda: 30,
            fixture_recognize(calls))
    assert selected is not None
    assert observations['status'] == 'single_language_page_candidate'
    assert observations['first_pass_raw_text'] == raw and observations['first_pass_raw_tsv'] == tsv
    assert observations['chosen_page_model'] == 'eng'
    assert [call['psm'] for call in calls] == [6, 3]


def test_outside_selected_pool_never_substitutes_an_installed_but_wrong_language():
    with Image.new('RGB', (1000, 200), 'white') as image:
        calls = []
        observations, selected = regions.language_candidates(image, UK, layout([UK]),
            Config(languages='eng', automatic_languages=True), lambda: 30,
            fixture_recognize(calls))
    assert not calls and selected is None
    assert observations['regions'][0]['detection']['language'] == 'uk'
    assert observations['regions'][0]['selection'] == 'outside_selected_model_pool'


def test_failed_second_pass_retains_completed_evidence_without_changing_baseline():
    with Image.new('RGB', (1000, 400), 'white') as image:
        calls, raw, tsv = [], EN + '\n' + UK, layout([EN, UK])
        observations, selected = regions.language_candidates(image, raw, tsv,
            Config(languages='eng+ukr', automatic_languages=True), lambda: 30,
            fixture_recognize(calls, fail_at=2))
    assert selected is None and len(calls) == 2
    assert len(observations['regions']) == 1 and observations['regions'][0]['raw_text']
    assert observations['status'] == 'language_review_failed_or_timed_out'
    assert raw == EN + '\n' + UK and tsv == layout([EN, UK])


def test_empty_weak_and_over_budget_regions_keep_review_candidate(monkeypatch):
    monkeypatch.setattr(regions, 'MAX_REGIONAL_PIXELS', 1)
    with Image.new('RGB', (1000, 200), 'white') as image:
        calls = []
        observations, selected = regions.language_candidates(image, EN, layout([EN]),
            Config(languages='eng', automatic_languages=True), lambda: 30,
            fixture_recognize(calls))
    assert selected is None and not calls
    assert observations['regions'][0]['status'] == 'regional_pixel_budget'


def test_remaining_time_is_shared_and_never_extended_for_extra_passes():
    with Image.new('RGB', (1000, 200), 'white') as image:
        calls = []
        observations, selected = regions.language_candidates(image, EN, layout([EN]),
            Config(automatic_languages=True), lambda: 1,
            fixture_recognize(calls))
    assert observations['status'] == 'insufficient_remaining_time'
    assert not calls and selected is None


def test_bad_layout_and_unavailable_detector_do_not_create_alternative(monkeypatch):
    with Image.new('RGB', (1000, 200), 'white') as image:
        calls = []
        observations, selected = regions.language_candidates(image, EN, 'not-tsv',
            Config(automatic_languages=True), lambda: 30, fixture_recognize(calls))
        assert observations['status'] == 'language_review_failed_or_timed_out'
        def missing(**kwargs):
            raise regions.DetectorUnavailable('reviewed detector absent')
        monkeypatch.setattr(regions, 'Detector', missing)
        observations, selected = regions.language_candidates(image, EN, layout([EN]),
            Config(automatic_languages=True), lambda: 30, fixture_recognize(calls))
    assert observations['status'] == 'detector_unavailable'
    assert selected is None and not calls

def test_cancellation_is_not_reclassified_as_an_optional_detector_fallback():
    with Image.new('RGB', (1000, 200), 'white') as image:
        def stopped(image, name, **kwargs):
            raise InterruptedError('cancelled during region review')
        with pytest.raises(InterruptedError, match='cancelled'):
            regions.language_candidates(image, EN, layout([EN]),
                Config(automatic_languages=True), lambda: 30, stopped)


def test_deferred_region_evidence_still_obeys_the_shared_byte_bound(monkeypatch):
    monkeypatch.setattr(regions, 'MAX_EVIDENCE_BYTES', 100)
    with Image.new('RGB', (1000, 200), 'white') as image:
        calls = []
        result, candidate = regions.language_candidates(image, UK, layout([UK]),
            Config(automatic_languages=True), lambda: 30, fixture_recognize(calls))
    assert result['status'] == 'regional_evidence_budget'
    assert not calls and not result['regions'] and candidate is None


def test_disagreeing_baseline_layout_cannot_choose_regions_or_initialize_detector(monkeypatch):
    raw, tsv = EN, layout([UK])
    calls = []

    def forbidden_detector(**kwargs):
        pytest.fail('A conflicting baseline cannot reach language detection.')

    monkeypatch.setattr(regions, 'Detector', forbidden_detector)
    with Image.new('RGB', (1000, 400), 'white') as image:
        original = sha256(image.tobytes()).hexdigest()
        observations, selected = regions.language_candidates(image, raw, tsv,
            Config(languages='eng+ukr', automatic_languages=True), lambda: 30,
            fixture_recognize(calls))
        assert sha256(image.tobytes()).hexdigest() == original

    assert selected is None and calls == []
    assert observations['status'] == 'language_review_failed_or_timed_out'
    assert 'OCR layout and raw text disagree' in observations['detail']
    assert observations['regions'] == []
    assert raw == EN and tsv == layout([UK])


@pytest.mark.parametrize('phase', ['region', 'page'])
def test_conflicting_alternative_layout_cannot_replace_baseline_or_expose_word_boxes(phase):
    raw, tsv, calls = EN, layout([EN]), []
    recognize = fixture_recognize(calls)

    def conflicting(image, name, **kwargs):
        actual_raw, actual_tsv = recognize(image, name, **kwargs)
        if ((phase == 'region' and name.startswith('language-region-'))
                or (phase == 'page' and name == 'language-page')):
            return actual_raw + ' changed', actual_tsv
        return actual_raw, actual_tsv

    with Image.new('RGB', (1000, 200), 'white') as image:
        original = sha256(image.tobytes()).hexdigest()
        observations, selected = regions.language_candidates(image, raw, tsv,
            Config(languages='eng+ukr', automatic_languages=True), lambda: 30, conflicting)
        assert sha256(image.tobytes()).hexdigest() == original

    assert selected is None
    assert observations['status'] == 'language_review_failed_or_timed_out'
    assert 'OCR layout and raw text disagree' in observations['detail']
    assert raw == EN and tsv == layout([EN])
    assert 'chosen_page_model' not in observations
    if phase == 'region':
        assert [call['name'] for call in calls] == ['language-region-1']
        assert observations['regions'] == []
    else:
        assert [call['name'] for call in calls] == ['language-region-1', 'language-page']
        assert len(observations['regions']) == 1
        accepted = observations['regions'][0]
        assert accepted['status'] == 'ocr_candidate'
        assert accepted['coordinate_frame'] == 'source_render_pixels_top_left'
        assert accepted['crop_coordinate_frame'].startswith('crop_pixels_top_left;')
        assert ''.join(accepted['raw_text'].split()) == ''.join(
            part for word in accepted['blocks'] for part in word['text'].split())


@pytest.mark.parametrize('paragraphs', [((2, 1), (1, 1)), ((1, 2), (1, 1))],
                         ids=['separate-columns', 'same-block-table-cells'])
def test_interleaved_mixed_language_inventory_keeps_source_order_and_coordinates(paragraphs):
    # Real TSV admission and the pinned language detector exercise the composed
    # adapter. The OCR callback alone is synthetic; this is not recognition or
    # universal table-segmentation accuracy evidence.
    rows = ['\t'.join(_TSV_FIELDS)]
    texts = []
    for line, top in enumerate((20, 110), 1):
        for column, ((block, paragraph), text) in enumerate(zip(paragraphs, (EN, UK))):
            rows.append('\t'.join(map(str, [5, 1, block, paragraph, line, 1,
                20 + column * 500, top, 450, 55, 95, text])))
            texts.append(text)
    raw, tsv = '\n'.join(texts), '\n'.join(rows) + '\n'
    calls = []
    with Image.new('RGB', (1000, 200), 'white') as image:
        before = sha256(image.tobytes()).hexdigest()
        observations, candidate = regions.language_candidates(image, raw, tsv,
            Config(languages='eng+ukr', automatic_languages=True), lambda: 30,
            fixture_recognize(calls))
        assert sha256(image.tobytes()).hexdigest() == before

    assert candidate is None
    assert observations['status'] == 'mixed_or_partial_region_candidates'
    assert observations['region_inventory_truncated'] is False
    assert [row['source_paragraph'] for row in observations['regions']] == [list(p) for p in paragraphs]
    assert [row['first_pass_text'] for row in observations['regions']] == [EN + ' ' + EN, UK + ' ' + UK]
    assert [row['bbox'] for row in observations['regions']] == [[20, 20, 450, 145], [520, 20, 450, 145]]
    assert [row['crop_bbox'] for row in observations['regions']] == [[16, 16, 458, 153], [516, 16, 458, 153]]
    assert [call['languages'] for call in calls] == ['eng', 'ukr']
    assert all(call['name'].startswith('language-region-') and call['psm'] == 6 for call in calls)


def _same_paragraph_layout(texts):
    rows = ['\t'.join(_TSV_FIELDS)]
    for index, text in enumerate(texts, 1):
        rows.append('\t'.join(map(str, [5, 1, 1, 1, index, 1,
            20, 20 + (index - 1) * 70, 960, 50, 95, text])))
    return '\n'.join(rows) + '\n'


@pytest.mark.parametrize('case', ['contradiction', 'outside-pool', 'consistent', 'budget'])
def test_independent_long_line_language_guard(monkeypatch, case):
    # Synthetic classifier forces the paragraph/document to EN even when a
    # confident independently classifiable line contradicts that decision.
    lines = [EN, UK if case in ('contradiction', 'outside-pool') else EN]
    raw, tsv = '\n'.join(lines), _same_paragraph_layout(lines)
    decisions = []
    calls = []

    class Classifier:
        def __init__(self, *, remaining):
            self.remaining = remaining

        def identify(self, text):
            self.remaining()
            decisions.append(text)
            language = 'uk' if text == UK else 'en'
            return {'status': 'confident', 'language': language,
                    'predicted_language': language, 'confidence': .99, 'margin': .95}

    monkeypatch.setattr(regions, 'Detector', Classifier)
    if case == 'budget':
        monkeypatch.setattr(regions, 'MAX_LINE_REVIEWS', 1)
    original_recognize = fixture_recognize(calls)

    def recognize(image, name, **kwargs):
        result = original_recognize(image, name, **kwargs)
        return (raw, tsv) if name == 'language-page' else result

    # Both possible language codes need not be admitted. An independently
    # detected outside-pool line is still contradictory evidence.
    pool = 'eng+deu' if case == 'outside-pool' else 'eng+ukr'
    with Image.new('RGB', (1000, 200), 'white') as image:
        before = sha256(image.tobytes()).hexdigest()
        result, candidate = regions.language_candidates(image, raw, tsv,
            Config(languages=pool, automatic_languages=True), lambda: 30, recognize)
        assert sha256(image.tobytes()).hexdigest() == before

    region, = result['regions']
    if case in ('contradiction', 'outside-pool'):
        assert candidate is None and not calls
        assert region['status'] == 'mixed_paragraph_language_evidence'
        assert region['conflicting_line']['source_line'] == [1, 1, 2]
        assert region['conflicting_line']['detection']['language'] == 'uk'
        assert region['line_language_reviews'] == 2
    elif case == 'budget':
        assert candidate is None and not calls
        assert region['status'] == 'line_language_review_limit'
        assert region['line_language_reviews'] == 1
    else:
        assert candidate == (raw, tsv)
        assert [call['psm'] for call in calls] == [6, 3]
        assert region['line_language_reviews'] == 2
    assert raw == '\n'.join(lines) and tsv == _same_paragraph_layout(lines)


def test_short_and_weak_lines_are_not_confident_language_evidence():
    # Keep the existing confidence and length gates instead of inferring a
    # model from a few letters or unreliable OCR.
    calls = []
    class Classifier:
        def identify(self, text):
            calls.append(text)
            raise AssertionError('short/weak line reached classifier')
    words = [
        {'line': (1, 1, 1), 'text': 'Ґанок', 'confidence': 99},
        {'line': (1, 1, 2), 'text': UK, 'confidence': 39},
    ]
    assert regions._conflicting_line(words, 'en', Classifier(), lambda: 30, 0) == (None, 0, False, {'source_line': [1, 1, 1], 'reason': 'insufficient_text'})
    assert not calls


@pytest.mark.parametrize('case', ['short', 'weak', 'abstain', 'nonlinguistic', 'short_then_conflict'])
def test_unverified_line_cannot_authorize_monolingual_replacement(monkeypatch, case):
    other = {'short': 'Vŕba rastie pri potoku.', 'weak': UK, 'abstain': UK,
             'nonlinguistic': '123 / 456', 'short_then_conflict': 'Vŕba rastie pri potoku.'}[case]
    lines = [EN, other] + ([UK] if case == 'short_then_conflict' else [])
    raw = '\n'.join(lines)
    tsv = _same_paragraph_layout(lines)
    if case == 'weak':
        tsv = tsv.replace('\t95\t' + UK, '\t39\t' + UK)
    calls = []

    class Classifier:
        def __init__(self, *, remaining):
            self.remaining = remaining

        def identify(self, text):
            self.remaining()
            if text == UK and case == 'abstain':
                return {'status': 'low_confidence', 'language': None}
            language = 'uk' if text == UK else 'en'
            return {'status': 'confident', 'language': language,
                    'predicted_language': language, 'confidence': .99, 'margin': .95}

    monkeypatch.setattr(regions, 'Detector', Classifier)
    with Image.new('RGB', (1000, 300), 'white') as image:
        result, candidate = regions.language_candidates(image, raw, tsv,
            Config(languages='eng+ukr', automatic_languages=True), lambda: 30,
            fixture_recognize(calls))
    assert candidate is None and not calls
    assert 'chosen_page_model' not in result
    region, = result['regions']
    assert region['status'] == ('mixed_paragraph_language_evidence' if case == 'short_then_conflict'
                                else 'unverified_line_language')
    assert region['unverified_line']['source_line'] == [1, 1, 2]
    assert region['unverified_line']['reason'] == {
        'short': 'insufficient_text', 'weak': 'weak_first_pass_ocr',
        'abstain': 'low_confidence', 'nonlinguistic': 'insufficient_text',
        'short_then_conflict': 'insufficient_text'}[case]
    if case == 'short_then_conflict':
        assert region['conflicting_line']['source_line'] == [1, 1, 3]


@pytest.mark.parametrize('case', ['region', 'document', 'complete'])
def test_prefix_language_evidence_cannot_authorize_unexamined_suffix(monkeypatch, case):
    from carr_library.extract.language_detection import MAX_SAMPLE_BYTES

    if case == 'region':
        texts = [(EN + ' ') * 110 + UK]
    elif case == 'document':
        texts = [(EN + ' ') * 49 + EN, (EN + ' ') * 50 + EN]
    else:
        texts = [EN, EN]
    raw, tsv = '\n\n'.join(texts), layout(texts)
    calls = []

    class PrefixClassifier:
        def __init__(self, *, remaining):
            self.remaining = remaining

        def identify(self, text):
            self.remaining()
            # Simulate the published detector's byte-bound flag, not its accuracy.
            return {'status': 'confident', 'language': 'en',
                    'predicted_language': 'en', 'confidence': .99, 'margin': .95,
                    'sample_truncated': len(text.encode('utf-8')) > MAX_SAMPLE_BYTES}

    monkeypatch.setattr(regions, 'Detector', PrefixClassifier)
    callback = fixture_recognize(calls)

    def recognize(image, name, **kwargs):
        result = callback(image, name, **kwargs)
        return (raw, tsv) if name == 'language-page' else result

    with Image.new('RGB', (1000, 400), 'white') as image:
        before = sha256(image.tobytes()).hexdigest()
        result, candidate = regions.language_candidates(image, raw, tsv,
            Config(languages='eng+ukr', automatic_languages=True), lambda: 30, recognize)
        assert sha256(image.tobytes()).hexdigest() == before

    if case == 'complete':
        assert candidate == (raw, tsv)
        assert result['chosen_page_model'] == 'eng'
        assert [call['name'] for call in calls] == [
            'language-region-1', 'language-region-2', 'language-page']
    else:
        assert candidate is None
        assert 'chosen_page_model' not in result
        assert result['document']['sample_truncated'] is True
        assert result['document_selection'] == 'truncated_language_sample'
        if case == 'region':
            assert not calls
            assert result['regions'][0]['status'] == 'truncated_language_sample'
            assert result['regions'][0]['first_pass_text'] == texts[0]
        else:
            assert [call['name'] for call in calls] == [
                'language-region-1', 'language-region-2']
            assert all(row['status'] == 'ocr_candidate' for row in result['regions'])


@pytest.mark.parametrize('first_language,later_language,expected_conflict', [
    ('en', 'en', False), ('uk', 'en', False),
    ('en', 'uk', True), ('uk', 'uk', True),
])
def test_truncated_line_is_unverified_and_does_not_hide_later_conflict(
        first_language, later_language, expected_conflict):
    from carr_library.extract.language_detection import MAX_SAMPLE_BYTES
    long_text = (EN + ' ') * 110 + UK
    assert len(long_text.encode('utf-8')) > MAX_SAMPLE_BYTES
    words = [
        {'line': (1, 1, 1), 'text': long_text, 'confidence': 99},
        {'line': (1, 1, 2), 'text': EN, 'confidence': 99},
    ]

    class Classifier:
        def identify(self, text):
            truncated = len(text.encode('utf-8')) > MAX_SAMPLE_BYTES
            return {'status': 'confident',
                    'language': first_language if truncated else later_language,
                    'sample_truncated': truncated}

    conflict, reviewed, limited, unverified = regions._conflicting_line(
        words, 'en', Classifier(), lambda: 30, 2)
    assert reviewed == 2 and limited is False
    assert unverified == {'source_line': [1, 1, 1], 'reason': 'truncated_language_sample'}
    assert bool(conflict) is expected_conflict
    if conflict:
        assert conflict['source_line'] == [1, 1, 2]


@pytest.mark.parametrize('case', ['normal', 'primary_stop', 'late_stop',
                                   'primary_failure', 'close_failure', 'deadline'])
def test_region_crop_settlement_preserves_primary_and_observes_stop(monkeypatch, case):
    class Classifier:
        def __init__(self, *, remaining):
            self.remaining = remaining

        def identify(self, text):
            self.remaining()
            return {'status': 'confident', 'language': 'en', 'confidence': .99,
                    'margin': .95, 'sample_truncated': False}

    monkeypatch.setattr(regions, 'Detector', Classifier)
    real_crop = Image.Image.crop
    closed, calls = [], []
    stop = InterruptedError('original region Stop')

    def observed_crop(image, box):
        crop = real_crop(image, box)
        real_close = crop.close

        def close():
            real_close()
            closed.append(crop)
            if case in ('primary_stop', 'primary_failure', 'close_failure'):
                raise OSError('secondary crop close failure')

        crop.close = close
        return crop

    monkeypatch.setattr(Image.Image, 'crop', observed_crop)

    def remaining():
        if closed and case == 'late_stop':
            raise stop
        if closed and case == 'deadline':
            raise subprocess.TimeoutExpired('regional review deadline', 12)
        return 30

    callback = fixture_recognize(calls)

    def recognize(image, name, **kwargs):
        if case == 'primary_stop':
            raise stop
        if case == 'primary_failure':
            raise OSError('original region recognition failure')
        return callback(image, name, **kwargs)

    with Image.new('RGB', (1000, 200), 'white') as image:
        before = sha256(image.tobytes()).hexdigest()
        args = (image, EN, layout([EN]), Config(languages='eng', automatic_languages=True),
                remaining, recognize)
        if case in ('primary_stop', 'late_stop'):
            with pytest.raises(InterruptedError) as caught:
                regions.language_candidates(*args)
            assert caught.value is stop
        else:
            result, selected = regions.language_candidates(*args)
            assert selected is None
            if case == 'normal':
                assert result['status'] == 'region_candidates'
                assert len(result['regions']) == 1
                assert result['regions'][0]['status'] == 'ocr_candidate'
            else:
                assert result['status'] == 'language_review_failed_or_timed_out'
                assert not result['regions']
                expected = {'primary_failure': 'original region recognition failure',
                            'close_failure': 'secondary crop close failure',
                            'deadline': 'regional review deadline'}[case]
                assert expected in result['detail']
        assert sha256(image.tobytes()).hexdigest() == before
    assert len(closed) == 1
    with pytest.raises(ValueError):
        closed[0].tobytes()
