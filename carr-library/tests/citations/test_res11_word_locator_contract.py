"""Keep passive Word locator records consistent with the existing CSL contract."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from carr_library.citations import word_records as model
from carr_library.citations.csl import _LABELS

_spec = importlib.util.spec_from_file_location(
    'res11_locator_contract_fixtures', Path(__file__).with_name('word_fixtures.py'))
fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fixture)


def _with_item(data, fields):
    cluster = data['clusters'][0]
    cluster['items'][0].update(fields)
    cluster['locator_evidence'][0]['locator_verified'] = (
        True if 'locator' in fields else None)
    return data


def _raw_xml(metadata):
    # Do not use the validating writer to manufacture an invalid reader fixture.
    payload = model.canonical(metadata)
    node = ET.Element('{' + model.NAMESPACE + '}citations',
                      {'schema': '1', 'sha256': sha256(payload).hexdigest()})
    node.text = payload.decode('ascii')
    return ET.tostring(node, encoding='unicode')


INVALID = [
    pytest.param({'label': 'page'}, id='orphan-page-label'),
    pytest.param({'label': None}, id='orphan-null-label'),
    pytest.param({'label': ['page']}, id='orphan-list-label'),
    pytest.param({'locator': '12', 'label': 'pages'}, id='unsupported-plural-label'),
    pytest.param({'locator': '§ 2', 'label': 'невідома'}, id='unsupported-unicode-label'),
]


@pytest.mark.parametrize('fields', INVALID)
def test_invalid_locator_rejected_at_preview(fields):
    current = fixture.capture()
    proposal = fixture.proposal(current)
    _with_item(proposal['interchange'], fields)
    before = deepcopy((current, proposal))
    with pytest.raises(ValueError, match='locator label'):
        model.validate_proposal(proposal, current)
    assert (current, proposal) == before


@pytest.mark.parametrize('fields', INVALID)
def test_invalid_locator_rejected_on_reopen_even_with_matching_hash(fields):
    metadata = fixture.installed_capture(fixture.proposal())['metadata']
    _with_item(metadata['interchange'], fields)
    before = deepcopy(metadata)
    with pytest.raises(ValueError, match='locator label'):
        model.parse_metadata_xml(_raw_xml(metadata))
    with pytest.raises(ValueError, match='locator label'):
        model.metadata_xml(metadata)
    assert metadata == before


@pytest.mark.parametrize('fields', [
    {}, {'locator': '12', 'label': 'page'},
    {'locator': '§ 2', 'label': 'section'},
    {'locator': 'IV', 'label': 'chapter'},
    {'locator': '3–5', 'label': 'paragraph'},
])
def test_valid_locator_roundtrip_preserves_exact_fields(fields):
    current = fixture.capture()
    proposal = fixture.proposal(current)
    _with_item(proposal['interchange'], fields)
    before = deepcopy(proposal)
    assert model.validate_proposal(proposal, current) is proposal
    metadata = fixture.installed_capture(proposal)['metadata']
    assert model.parse_metadata_xml(model.metadata_xml(metadata)) == metadata
    assert proposal == before


def test_all_existing_csl_labels_remain_admitted_without_a_second_vocabulary():
    for label in sorted(_LABELS):
        data = _with_item(fixture.interchange(), {'locator': '12', 'label': label})
        assert model.validate_interchange(data) is data


# A page pinpoint with a Boolean evidence flag is still not admissible when
# its label is invisible or contains disallowed page-display controls.
@pytest.mark.parametrize('locator', [
    '\u200b', '\u0301', '\u20dd', '\u2800',
    '\u115f', '\u1160', '\u3164', '\uffa0',
    '1\u202e2', '1\u0085', '1\u2028', '1\u200f2',
], ids=['zero-width', 'combining', 'enclosing', 'blank-braille',
        'hangul-leading', 'hangul-vowel', 'hangul-filler', 'halfwidth-filler',
        'directional-override', 'c1-control', 'line-separator', 'rtl-mark'])
def test_verified_page_requires_visible_label_at_preview_and_reopen(locator):
    current = fixture.capture()
    proposal = fixture.proposal(current)
    _with_item(proposal['interchange'], {'locator': locator, 'label': 'page'})
    before = deepcopy((current, proposal))
    with pytest.raises(ValueError, match='verified page locator'):
        model.validate_proposal(proposal, current)
    assert (current, proposal) == before

    metadata = fixture.installed_capture(fixture.proposal())['metadata']
    _with_item(metadata['interchange'], {'locator': locator, 'label': 'page'})
    before = deepcopy(metadata)
    with pytest.raises(ValueError, match='verified page locator'):
        model.parse_metadata_xml(_raw_xml(metadata))
    with pytest.raises(ValueError, match='verified page locator'):
        model.metadata_xml(metadata)
    assert metadata == before


@pytest.mark.parametrize('locator', [
    '12', 'IV', '3–5', 'А-12', '١٢', 'A\u0301', '1\u200d2', '第十二頁',
])
def test_verified_visible_page_label_roundtrips_exactly(locator):
    current = fixture.capture()
    proposal = fixture.proposal(current)
    _with_item(proposal['interchange'], {'locator': locator, 'label': 'page'})
    before = deepcopy(proposal)
    assert model.validate_proposal(proposal, current) is proposal
    metadata = fixture.installed_capture(proposal)['metadata']
    assert model.parse_metadata_xml(model.metadata_xml(metadata)) == metadata
    assert proposal == before


# Noncharacters are permanently reserved, not printable page evidence.
@pytest.mark.parametrize('locator', [
    '\ufdd0', '\ufdef', '\ufffe', '\uffff', '\U0001fffe',
    '\U0010ffff', '1\ufdd02', 'IV\U0002ffff',
])
def test_noncharacters_rejected_at_preview_and_reopen(locator):
    test_verified_page_requires_visible_label_at_preview_and_reopen(locator)


def _noncharacters():
    return (tuple(chr(c) for c in range(0xFDD0, 0xFDF0))
            + tuple(chr((plane << 16) | end) for plane in range(17)
                    for end in (0xFFFE, 0xFFFF)))


def test_all_66_noncharacters_are_not_visible_edition_bases():
    from carr_library.citations.anchors import has_visible_label_base
    values = _noncharacters()
    assert len(set(values)) == 66
    assert all(not has_visible_label_base(c) for c in values)


def test_all_noncharacter_candidates_remain_unverified_and_unchanged():
    from carr_library.citations.anchors import Locator
    for c in _noncharacters():
        loc = Locator('physical_page', 1, '12' + c, False)
        assert loc.printed == '12' + c and not loc.verified
        assert loc.display() == 'PDF page 1 (printed page unverified)'


def test_noncharacters_do_not_erase_a_real_edition_base():
    from carr_library.citations.anchors import has_visible_label_base
    assert all(has_visible_label_base('2' + c) for c in _noncharacters())


def test_all_noncharacter_mixed_historical_locators_keep_exact_identity():
    from carr_library.citations.anchors import Locator
    for ch in _noncharacters():
        loc = Locator('physical_page', 1, '12' + ch, True)
        assert loc.printed == '12' + ch and loc.verified


def test_all_noncharacter_only_locators_cannot_establish_page_authority():
    from carr_library.citations.anchors import Locator
    for ch in _noncharacters():
        with pytest.raises(ValueError, match='no base character'):
            Locator('physical_page', 1, ch, True)


@pytest.mark.parametrize('codec', ['legacy', 'version1'])
def test_all_noncharacter_only_historical_snapshots_reopen_without_authority(codec):
    import json
    import sqlite3
    from dataclasses import asdict
    from carr_library.citations.anchors import Identity, Locator, Metadata, digest
    from carr_library.citations.historical import historical_loader
    from carr_library.research.span_snapshot import restore_span

    identity = Identity('library', 'edition', 'a' * 64, 'revision')
    metadata = Metadata('Author', 'Synthetic source', edition='1')
    raw = 'Джерело: exact evidence. Dôkaz.'
    for ch in _noncharacters():
        # This is the exact canonical old wire shape; the former constructor
        # admitted each of the 66 values. Do not silently rewrite the flag.
        original_locator = dict(kind='physical_page', index=1, printed=ch, verified=True)
        item = dict(identity=asdict(identity), locator=original_locator,
                    raw_sha256=digest(raw), raw_length=len(raw),
                    start=0, end=len(raw), quote=raw, metadata=asdict(metadata))
        wire = item if codec == 'legacy' else dict(version=1, anchors=[item])
        payload = json.dumps(wire, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        checksum = digest(payload)
        db = sqlite3.connect(':memory:')
        try:
            db.executescript('''
                CREATE TABLE revision(workspace TEXT, edition TEXT, asset TEXT, id TEXT);
                CREATE TABLE sealed(revision TEXT);
                CREATE TABLE page(revision TEXT, ordinal INTEGER, physical INTEGER,
                                  printed TEXT, verified INTEGER, raw TEXT, digest TEXT);
            ''')
            db.execute('INSERT INTO revision VALUES(?,?,?,?)',
                       ('library', 'edition', 'a' * 64, 'revision'))
            db.execute('INSERT INTO sealed VALUES(?)', ('revision',))
            db.execute('INSERT INTO page VALUES(?,?,?,?,?,?,?)',
                       ('revision', 1, 1, ch, 1, raw, digest(raw)))
            db.commit()
            db.execute('BEGIN')
            before = tuple(db.iterdump())
            reader = historical_loader(db, 'library',
                lambda i, loc, sha: i == identity and asdict(loc) == original_locator
                                     and sha == digest(raw))
            context = restore_span('library', payload, checksum, reader,
                lambda i, m: i == identity and m == metadata)
            anchor = context.page(0).anchor
            assert asdict(anchor) == item
            assert anchor.locator.verified is True
            assert not anchor.locator.has_verified_printed_label
            assert anchor.locator.display() == 'PDF page 1 (printed page unverified)'
            assert context.clipboard('library', 0, 'quote', reader) == raw
            assert tuple(db.iterdump()) == before and digest(payload) == checksum
            with pytest.raises(ValueError, match='no base character'):
                Locator('physical_page', 1, ch, True)
        finally:
            db.close()


@pytest.mark.parametrize('label', [' ', '\u0301', '\u200d', '\u2800', '\x00', '\u202e', '\ud800'])
def test_historical_rehydration_does_not_weaken_preexisting_label_guards(label):
    from carr_library.citations.anchors import Locator
    with pytest.raises(ValueError):
        Locator.from_persisted('physical_page', 1, label, True)


def test_persisted_mixed_labels_keep_authority_and_original_wire():
    from dataclasses import asdict
    from carr_library.citations.anchors import Locator
    for ch in _noncharacters():
        loc = Locator.from_persisted('physical_page', 1, '12' + ch, True)
        assert loc.has_verified_printed_label
        assert loc == Locator('physical_page', 1, '12' + ch, True)
        assert asdict(loc) == dict(kind='physical_page', index=1, printed='12' + ch, verified=True)
