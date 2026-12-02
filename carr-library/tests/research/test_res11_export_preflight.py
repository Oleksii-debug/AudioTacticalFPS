"""Reject corrupt saved evidence before any historical source is opened."""
import csv
from dataclasses import replace
import io
import json
from types import SimpleNamespace

import pytest
from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor
from carr_library.research.anchored_export import SavedEvidence, export_saved
from carr_library.research.evidence_export import export_topic


def fixture():
    identity = Identity('library', 'edition-a', 'a' * 64, 'revision-1')
    metadata = Metadata('Автор', 'Дослідження')
    first, second = 'Ґрунт\r\n', 'cita\u0301cia'
    loc1 = Locator('physical_page', 1, 'iv', True)
    loc2 = Locator('physical_page', 2, '99', False)
    a = make_anchor(identity, loc1, first, 0, len(first), metadata, text_verified=True)
    b = make_anchor(identity, loc2, second, 0, len(second), metadata, text_verified=True)
    good = SavedEvidence('topic', 'good', a, 'note', (a, b))
    other = replace(good, evidence_id='other')
    pages = {(identity, loc1): first, (identity, loc2): second}
    calls = []

    def load(identity, locator):
        calls.append((identity, locator))
        return identity, locator, pages[identity, locator], True
    return good, other, calls, load, pages


@pytest.mark.parametrize('bad', [
    'id-nul', 'id-surrogate', 'note-surrogate', 'identity', 'locator',
    'offset-bool', 'offset-float', 'raw-length', 'mixed-revision', 'gap',
    'mixed-metadata', 'digest', 'digest-type', 'quote-type', 'quote-length',
    'quote-surrogate',
])
def test_late_corruption_does_not_open_any_source(bad):
    good, other, calls, load, pages = fixture()
    a, b = other.anchors
    if bad == 'id-nul':
        other = replace(other, evidence_id='bad\x00id')
    elif bad == 'id-surrogate':
        other = replace(other, evidence_id='bad\ud800')
    elif bad == 'note-surrogate':
        other = replace(other, note='\ud800')
    else:
        changes = {
            'identity': {'identity': SimpleNamespace(workspace='library')},
            'locator': {'locator': None},
            'offset-bool': {'end': True},
            'offset-float': {'end': float(b.end)},
            'raw-length': {'raw_length': -1},
            'mixed-revision': {'identity': replace(b.identity, revision='revision-2')},
            'gap': {'locator': replace(b.locator, index=3)},
            'mixed-metadata': {'metadata': replace(b.metadata, edition='2')},
            'digest': {'raw_sha256': 'x' * 64},
            'digest-type': {'raw_sha256': 42},
            'quote-type': {'quote': 42},
            'quote-length': {'quote': 'x'},
            'quote-surrogate': {'quote': '\ud800' * len(b.quote)},
        }[bad]
        other = replace(other, span=(a, replace(b, **changes)))
    with pytest.raises(ValueError):
        export_saved('library', 'topic', (good, other), load)
    assert calls == []
    assert len(pages) == 2


@pytest.mark.parametrize('scope', ['bad\x00id', 'bad\ud800'])
def test_bad_topic_rejected_before_source_io(scope):
    good, _, calls, load, _ = fixture()
    with pytest.raises(ValueError, match='scope'):
        export_saved('library', scope, (replace(good, topic_id=scope),), load)
    assert calls == []


@pytest.mark.parametrize('format', ['unknown', None, []])
def test_unsupported_format_rejected_before_iteration_or_source_io(format):
    good, _, calls, load, _ = fixture()
    consumed = []

    def rows():
        consumed.append(True)
        yield good

    with pytest.raises(ValueError, match='unsupported export format'):
        export_saved('library', 'topic', rows(), load, format=format)
    assert consumed == calls == []
    with pytest.raises(ValueError, match='unsupported export format'):
        export_topic('library', 'topic', rows(), format=format)
    assert consumed == []


def test_loader_must_be_callable_even_for_empty_dossier():
    with pytest.raises(ValueError, match='loader'):
        export_saved('library', 'topic', (), None)


@pytest.mark.parametrize('format', ['text', 'markdown', 'csv', 'bibtex'])
def test_valid_two_slice_export_preserves_original_and_unknown_labels(format):
    good, _, calls, load, pages = fixture()
    before = pages.copy()
    result = export_saved('library', 'topic', (good,), load, format=format)
    assert calls == [(a.identity, a.locator) for a in good.anchors]
    assert pages == before
    assert 'printed page unknown' in result and 'printed page 99' not in result
    if format == 'csv':
        records = list(csv.DictReader(io.StringIO(result)))
        assert [json.loads(row['quotation_json']) for row in records] == [a.quote for a in good.anchors]
        assert [json.loads(row['revision_id_json']) for row in records] == ['revision-1'] * 2
    elif format == 'bibtex':
        assert 'Ґрунт' not in result and 'cita' not in result
    else:
        assert json.dumps(good.anchors[0].quote, ensure_ascii=False) in result
        assert json.dumps(good.anchors[1].quote, ensure_ascii=False) in result


def test_well_formed_but_stale_digest_still_requires_authoritative_read():
    good, _, calls, load, pages = fixture()
    a, b = good.anchors
    pages[b.identity, b.locator] += ' changed'
    with pytest.raises(ValueError, match='digest'):
        export_saved('library', 'topic', (good,), load)
    assert calls == [(a.identity, a.locator), (b.identity, b.locator)]
