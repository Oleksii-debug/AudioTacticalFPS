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


@pytest.mark.parametrize('codec', ['legacy', 'version1'])
def test_res11_historical_reader_with_printed_label_guard(codec):
    import json
    import sqlite3
    from dataclasses import asdict
    from carr_library.citations.anchors import Identity, Locator, Metadata, digest
    from carr_library.citations.historical import historical_loader
    from carr_library.citations.printed_label_attestation import printed_label_guard
    from carr_library.research.span_snapshot import restore_span

    identity = Identity('library', 'edition', 'a' * 64, 'revision')
    metadata = Metadata('Author', 'Synthetic source', edition='1')
    raw = 'Джерело: exact evidence. Dôkaz.'
    for ch in _noncharacters():
        loc = dict(kind='physical_page', index=1, printed=ch, verified=True)
        item = dict(identity=asdict(identity), locator=loc, raw_sha256=digest(raw),
                    raw_length=len(raw), start=0, end=len(raw), quote=raw, metadata=asdict(metadata))
        wire = item if codec == 'legacy' else dict(version=1, anchors=[item])
        payload = json.dumps(wire, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        checksum = digest(payload)
        with sqlite3.connect(':memory:') as db:
            db.executescript('''CREATE TABLE revision(workspace,edition,asset,id);
                CREATE TABLE sealed(revision);
                CREATE TABLE page(revision,ordinal,physical,printed,verified,raw,digest);''')
            db.execute('INSERT INTO revision VALUES(?,?,?,?)',
                       ('library', 'edition', 'a' * 64, 'revision'))
            db.execute('INSERT INTO sealed VALUES(?)', ('revision',))
            db.execute('INSERT INTO page VALUES(?,?,?,?,?,?,?)',
                       ('revision', 1, 1, ch, 1, raw, digest(raw)))
            db.commit()
            db.execute('BEGIN')
            before = tuple(db.iterdump())
            def text_attestor(i, l, h):
                return i == identity and asdict(l) == loc and h == digest(raw)
            def unexpected_lookup(*_):
                pytest.fail('A legacy unknown label does not claim printed-page authority')
            guard = printed_label_guard('library', text_attestor, unexpected_lookup)
            load = historical_loader(db, 'library', guard)
            context = restore_span('library', payload, checksum, load, lambda i,m: i == identity and m == metadata)
            anchor = context.page(0).anchor
            assert asdict(anchor) == item
            assert context.clipboard('library', 0, 'quote', load) == raw
            assert not anchor.locator.has_verified_printed_label
            assert tuple(db.iterdump()) == before and digest(payload) == checksum
        db.close()


@pytest.mark.parametrize('case', ['foreign', 'wrong-text', 'cancelled', 'timeout'])
def test_legacy_label_does_not_waive_text_attestation(case):
    from carr_library.citations.anchors import Identity, Locator, digest
    from carr_library.citations.printed_label_attestation import printed_label_guard
    identity = Identity('foreign' if case == 'foreign' else 'library', 'edition', 'a'*64, 'rev')
    locator = Locator.from_persisted('physical_page', 1, '\uffff', True)
    def text(*_):
        if case == 'cancelled':
            raise InterruptedError('cancel')
        if case == 'timeout':
            raise TimeoutError('timeout')
        return False
    def lookup(*_):
        pytest.fail('No current printed-page authority')
    guard = printed_label_guard('library', text, lookup)
    if case in ('cancelled', 'timeout'):
        with pytest.raises(InterruptedError if case == 'cancelled' else TimeoutError):
            guard(identity, locator, digest('source'))
    else:
        assert guard(identity, locator, digest('source')) is False


@pytest.mark.parametrize('label', ['iv', '12\ufdd0', '頁十二'])
def test_current_label_still_requires_both_attestations(label):
    from carr_library.citations.anchors import Identity, LabelCorrection, Locator, digest
    from carr_library.citations.printed_label_attestation import printed_label_guard
    identity = Identity('library', 'edition', 'a'*64, 'rev')
    locator = Locator('physical_page', 1, label, True)
    approval = LabelCorrection(identity, Locator('physical_page', 1, label, False),
                               locator, 'review', 'reviewer', 'a'*64)
    checksum = digest('source')
    assert not printed_label_guard('library', lambda *_: True, lambda *_: None)(identity, locator, checksum)
    assert printed_label_guard('library', lambda *_: True, lambda *_: approval)(identity, locator, checksum)
    assert not printed_label_guard('library', lambda *_: False, lambda *_: approval)(identity, locator, checksum)


@pytest.mark.parametrize('mode,query', [('word', 'railway'), ('phrase', 'railway archive'),
    ('terms', 'railway archive'), ('advanced', 'railway'), ('paged', 'railway'),
    ('thematic', 'railway'), ('semantic-adapter', 'railway')])
def test_legacy_label_retrieval_projects_unknown_not_raw_flag(mode, query, monkeypatch):
    from contextlib import closing
    from hashlib import sha256
    import sqlite3
    from carr_library.search import literal, pagination, thematic
    from carr_library import semantic
    raw = 'railway archive. Дослідження.'
    checksum = sha256(raw.encode()).hexdigest()
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('CREATE TABLE active_page(id,workspace,edition,revision,asset,ordinal,physical,printed,verified,raw,digest)')
        db.execute('CREATE TABLE page(id,revision,raw)')
        db.execute('INSERT INTO page VALUES(1,?,?)', ('rev', raw))
        for ch in _noncharacters():
            db.execute('DELETE FROM active_page')
            db.execute('INSERT INTO active_page VALUES(1,?,?,?,?,1,1,?,1,?,?)',
                       ('w', 'e', 'rev', 'a'*64, ch, raw, checksum))
            before = tuple(db.iterdump())
            if mode == 'paged':
                source = (1,'w','e','rev','a'*64,1,1,ch,1,len(raw),checksum,'work')
                actual, hit, work = pagination._read_source(db, source, 'w', lambda: None)
                assert actual == raw and work == 'work'
            elif mode == 'thematic':
                hit, = thematic.search_active(db, 'w', {'e':'work'}, query)
            elif mode == 'semantic-adapter':
                ranker = object.__new__(semantic.OfflineSemanticRanker)
                ranker.tokenizer = object()
                def windows(workspace, passages, query, **kw):
                    p, = passages
                    return [dict(parent_passage_id=p.passage_id, physical_index=p.physical_index,
                        segment_index=p.segment_index, page_sha256=p.page_sha256,
                        reason='hybrid stub', raw_quote=p.raw_page)]
                monkeypatch.setattr(semantic, 'search_windowed', windows)
                hit, = semantic.search_snapshot(db, 'w', {'e':'work'}, query, ranker)
            else:
                hit, = literal.search(db, 'w', query, mode=mode)
                assert hit['raw_quote'] == raw[hit['start']:hit['end']]
            assert hit['physical_index'] == 1
            assert hit['printed_label'] is None and hit['printed_label_verified'] is False
            assert hit['raw_text_sha256'] == checksum
            if mode != 'semantic-adapter':
                assert hit['revision_id'] == 'rev'
            assert tuple(db.iterdump()) == before


def test_storage_backup_rehydrates_all_legacy_label_rows_without_rewriting(tmp_path):
    from contextlib import closing
    import sqlite3
    from carr_library.storage.revisions import Page, Storage
    from carr_library.search.literal import search_file
    path = tmp_path / 'old.sqlite'
    destination = tmp_path / 'backup.sqlite'
    values = _noncharacters()
    with closing(Storage(path)) as store:
        store.publish_revision('w','e','rev','a'*64,'fixture',
            [Page('railway archive', n, 'iv', False) for n in range(1,len(values)+1)])
        # Reconstruct the exact historically admitted row state, then reinstate
        # the canonical immutable trigger before checking and backing up.
        trigger = store.db.execute("SELECT sql FROM sqlite_master WHERE name='page_bu'").fetchone()[0]
        store.db.execute('DROP TRIGGER page_bu')
        store.db.executemany("UPDATE page SET printed=?,verified=1 WHERE revision='rev' AND ordinal=?",
                             [(ch,n) for n,ch in enumerate(values,1)])
        store.db.execute(trigger)
        store.db.commit()
        store.check()
        before = tuple(tuple(row) for row in store.db.execute(
            "SELECT ordinal,printed,verified,digest FROM page ORDER BY ordinal"))
        store.backup(destination)
        with pytest.raises((ValueError, sqlite3.IntegrityError)):
            store.publish_revision('w','e','new','a'*64,'fixture',[Page('new',1,values[0],True)])
    with closing(Storage(destination)) as restored:
        restored.check()
        assert tuple(tuple(row) for row in restored.db.execute(
            "SELECT ordinal,printed,verified,digest FROM page ORDER BY ordinal")) == before
    hits = search_file(destination, 'w', 'railway', limit=100)
    assert len(hits) == len(values)
    assert all(not h['printed_label_verified'] and h['printed_label'] is None for h in hits)
