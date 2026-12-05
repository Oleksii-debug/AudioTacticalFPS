"""Exercise the real Markdown capture, chunk and receipt contracts, not model inference."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest
from carr_library.assistant.translation_structure import (
    capture_text, parts_and_mask, section_parts, section_results, source_text,
)

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import res09_quality_cases as quality
import res09_local_runtime_probe as probe
sys.path.pop(0)


def digest(value):
    return sha256(value.encode('utf-8')).hexdigest()


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('preamble', (False, True))
def test_frozen_corpus_through_real_capture_and_receipts(language, preamble):
    field = 1 if language == 'en' else 2
    prefix = probe.FIXTURES[language][0] + '\n' if preamble else ''
    original = prefix + quality.render_cases(language)
    document = capture_text(original, markdown=True)
    assert source_text(document) == original
    parts, mask = parts_and_mask(original, document)
    assert ''.join(parts) == original
    references = {}
    for case in quality.CASES:
        for source, reference in zip(case[field].split('\n\n'), case[3-field].split('\n\n'), strict=True):
            # Support old persisted paragraph spans and newly captured
            # literal line-ending spans without changing their receipts.
            references[source] = reference
            references[source + '\n'] = reference + '\n'
            # Q023/Q024 are captured as prose / exact ID / prose. Reference
            # substitutions remain synthetic controls, not model outputs.
            for token in (' QX-17 ', ' A_B-09 '):
                if token in source and token in reference:
                    left, right = source.split(token)
                    ref_left, ref_right = reference.split(token)
                    references[left] = ref_left
                    references[right] = ref_right
                    references[right + '\n'] = ref_right + '\n'
    receipts = []
    for index, (part, remote) in enumerate(zip(parts, mask, strict=True)):
        output = references.get(part, 'Synthetic derivative\n') if remote else part
        receipts.append(dict(index=index, source_sha256=digest(part), text=output,
            translation_sha256=digest(output), detected_source=None,
            operation_id=f'synthetic_{index}' if remote else None,
            request_hash='1'*64 if remote else None, response_sha256='2'*64 if remote else None))
    result = section_results(document, receipts)
    report = quality.collect_review(result[0]['sections'], language, expected_prefix=prefix)
    assert len(report['cases']) == len(quality.CASES)
    assert report['linguistic_quality'] == 'NOT_RUN'
    for item, case in zip(report['cases'], quality.CASES, strict=True):
        assert item['id'] == case[0]
        assert item['source'] == case[field]
        assert item['derivative'] == case[3-field]
        assert item['source_sha256'] == digest(case[field])
        assert item['derivative_sha256'] == digest(case[3-field])
        assert all(item['exact_tokens'].values())
        assert item['derivative_paragraphs'] == item['source_paragraphs']
        assert item['paragraph_count_matches_source'] is True
    assert source_text(document) == original


@pytest.mark.parametrize('language', ('en', 'uk'))
def test_real_long_document_chunking_preserves_original(language):
    original = probe.FIXTURES[language][1]
    document = capture_text(original, markdown=True)
    parts, mask = parts_and_mask(original, document)
    assert len(parts) >= 2 and all(mask)
    assert all(0 < len(part) <= 4500 for part in parts)
    assert tuple(parts) == section_parts(document['documents'][0]['sections'][0])
    assert ''.join(parts) == source_text(document) == original


def batch_fixture(language):
    first = capture_text('## Heading\n\n<script>literal</script>\n\n```\nA_B-09\n```\n', markdown=True)
    second = capture_text(probe.FIXTURES[language][1], markdown=True)
    document = {**first, 'documents': first['documents'] + second['documents']}
    original = source_text(document)
    parts, mask = parts_and_mask(original, document)
    receipts = []
    for index, (part, remote) in enumerate(zip(parts, mask, strict=True)):
        output = '<script>synthetic derivative</script>' if remote else part
        receipts.append(dict(index=index, source_sha256=digest(part), text=output,
            translation_sha256=digest(output), detected_source=None,
            operation_id=f'synthetic_{index}' if remote else None,
            request_hash='1'*64 if remote else None, response_sha256='2'*64 if remote else None))
    return document, original, parts, mask, receipts


@pytest.mark.parametrize('language', ('en', 'uk'))
def test_two_document_export_retains_order_literal_sections_and_escapes_html(language):
    import json
    from carr_library.assistant.translation_structure import export_structure
    document, original, parts, mask, receipts = batch_fixture(language)
    assert ''.join(parts) == original
    assert len(document['documents']) == 2
    result = section_results(document, receipts)
    exported = export_structure(document, receipts)
    payload = json.loads(exported['structured-translation.json'])
    assert payload['documents'] == result
    assert payload['source_is_immutable'] is True
    assert payload['quotation_authority'] is False
    assert source_text(document) == original
    assert '\n\n'.join(''.join(s['text'] for s in d['sections']) for d in result) == original
    for item in result:
        for section in item['sections']:
            if section['kind'] == 'literal':
                assert section['translated'] == section['text']
    html = exported['structured-bilingual.html']
    assert '<script>' not in html
    assert '&lt;script&gt;literal&lt;/script&gt;' in html
    assert '&lt;script&gt;synthetic derivative&lt;/script&gt;' in html
    assert html.count('<article>') == 2


@pytest.mark.parametrize('mutation', ('source_hash', 'output_hash', 'index', 'literal_text',
    'literal_operation', 'missing', 'extra'))
def test_real_batch_rejects_corrupted_receipt_inventory(mutation):
    from carr_library.assistant.translation_structure import export_structure
    document, original, parts, mask, receipts = batch_fixture('uk')
    remote = next(i for i, flag in enumerate(mask) if flag)
    literal = next(i for i, flag in enumerate(mask) if not flag)
    if mutation == 'source_hash':
        receipts[remote]['source_sha256'] = '0'*64
    elif mutation == 'output_hash':
        receipts[remote]['translation_sha256'] = '0'*64
    elif mutation == 'index':
        receipts[remote]['index'] = remote + 1
    elif mutation == 'literal_text':
        receipts[literal]['text'] += '!'
        receipts[literal]['translation_sha256'] = digest(receipts[literal]['text'])
    elif mutation == 'literal_operation':
        receipts[literal]['operation_id'] = 'unexpected'
    elif mutation == 'missing':
        receipts.pop()
    else:
        receipts.append(dict(receipts[-1]))
    with pytest.raises(ValueError):
        export_structure(document, receipts)
    assert source_text(document) == original
