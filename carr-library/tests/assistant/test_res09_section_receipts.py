"""Structured derivative assembly must not silently skip or misbind receipts."""
import copy
import json

import pytest

from carr_library.assistant.translation_state import text_hash
from carr_library.assistant.translation_structure import (
    SCHEMA, export_structure, parts_and_mask, section_results, source_text,
)


def sample():
    def section(kind, value, level=0):
        return dict(kind=kind, level=level, text=value, origin=None)
    document = dict(schema=SCHEMA, documents=[
        dict(title='Імена & числа', kind='selected-text', context=None, sections=[
            section('heading', 'Олена, 2026', 1), section('literal', '\r\n'),
            section('paragraph', 'Слово ' * 900), section('literal', '```\n<x>\n```'),
        ]),
        dict(title='Second <document>', kind='selected-text', context=None, sections=[
            section('paragraph', 'The bank & river'), section('literal', '\n'),
        ]),
    ])
    parts, mask = parts_and_mask(source_text(document), document)
    rows = []
    for index, (part, remote) in enumerate(zip(parts, mask)):
        output = f'Translated {index}: <script>& Україна' if remote else part
        rows.append(dict(index=index, source_sha256=text_hash(part), text=output,
                         translation_sha256=text_hash(output), detected_source=None,
                         operation_id=f'job_{index}' if remote else None,
                         request_hash='a'*64 if remote else None,
                         response_sha256='b'*64 if remote else None))
    return document, rows, parts, mask


def test_exact_order_immutable_source_and_escaped_output():
    doc, rows, parts, mask = sample()
    original = copy.deepcopy(doc)
    payloads = export_structure(doc, rows)
    data = json.loads(payloads['structured-translation.json'])
    assert data['source_is_immutable'] is True and data['quotation_authority'] is False
    assert doc == original
    assert '\n\n'.join(''.join(s['text'] for s in d['sections']) for d in data['documents']) == source_text(doc)
    # The long paragraph is split at receipts 2/3. Both provider outputs
    # omit its source space; only that artificial seam needs a separator.
    assert parts[2].endswith(' ') and not parts[3].startswith(' ')
    expected = ''.join((' ' if index == 3 else '') + row['text'] for index, row in enumerate(rows))
    assert '\n\n'.join(''.join(s['translated'] for s in d['sections']) for d in data['documents']) == expected
    assert '<script>' not in payloads['structured-bilingual.html']
    assert '&lt;script&gt;&amp;' in payloads['structured-bilingual.html']
    assert section_results(doc, tuple(rows)) == data['documents']


@pytest.mark.parametrize('defect', ['index-bool', 'index-float', 'wrong-index', 'source-hash',
                                   'output-hash', 'swapped', 'missing', 'extra', 'blank',
                                   'surrogate', 'nul', 'oversize', 'not-text', 'not-row'])
def test_bad_receipts_refused(defect):
    doc, rows, parts, mask = sample()
    if defect == 'index-bool': rows[0]['index'] = False
    elif defect == 'index-float': rows[0]['index'] = 0.0
    elif defect == 'wrong-index': rows[0]['index'] = 1
    elif defect == 'source-hash': rows[0]['source_sha256'] = '0'*64
    elif defect == 'output-hash': rows[0]['translation_sha256'] = '0'*64
    elif defect == 'swapped': rows[0], rows[2] = rows[2], rows[0]
    elif defect == 'missing': rows.pop()
    elif defect == 'extra': rows.append(rows[-1].copy())
    elif defect == 'not-row': rows[0] = None
    elif defect in ('blank', 'surrogate', 'nul', 'oversize', 'not-text'):
        value = {'blank': ' ', 'surrogate': '\ud800', 'nul': '\x00',
                 'oversize': 'x'*200001, 'not-text': 123}[defect]
        rows[0]['text'] = value
        if defect not in ('surrogate', 'not-text'):
            rows[0]['translation_sha256'] = text_hash(value)
    with pytest.raises(ValueError):
        export_structure(doc, rows)


@pytest.mark.parametrize('location', ['separator', 'literal'])
@pytest.mark.parametrize('defect', ['changed-text', 'operation_id', 'request_hash', 'response_sha256',
                                   'detected_source', 'missing-field'])
def test_literal_and_document_separator_must_be_exact(location, defect):
    doc, rows, parts, mask = sample()
    i = parts.index('\n\n') if location == 'separator' else parts.index('```\n<x>\n```')
    assert not mask[i]
    row = rows[i]
    if defect == 'changed-text':
        row['text'] = 'unexpected translation'
        row['translation_sha256'] = text_hash(row['text'])
    elif defect == 'missing-field':
        del row['operation_id']
    else:
        row[defect] = 'unexpected'
    with pytest.raises(ValueError):
        export_structure(doc, rows)


def test_aggregate_output_budget(monkeypatch):
    from carr_library.assistant import translation_state
    doc, rows, parts, mask = sample()
    monkeypatch.setattr(translation_state, 'MAX_OUTPUT_CHARACTERS', 30)
    with pytest.raises(ValueError, match='storage budget'):
        section_results(doc, rows)
