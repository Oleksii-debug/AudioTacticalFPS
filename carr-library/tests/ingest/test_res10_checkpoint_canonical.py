"""Reject noncanonical or oversized checkpoint rows, even with valid self-hashes."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

import pytest
from carr_library.ingest.pipeline import Ingest, IngestError, canonical, digest
from carr_library.storage.revisions import Storage


# This boundary is exercised without invoking OCR. Physical records here
# are synthetic checkpoint contracts, not recognized or reviewed PDF pages.
@pytest.fixture(params=['logical_segment', 'physical_page'])
def journal(tmp_path, request):
    with closing(Storage(tmp_path / 'catalog.sqlite', schema_version=5)) as storage:
        with closing(Ingest(tmp_path / 'journal.sqlite', storage)) as ingest:
            kind = request.param
            asset = sha256(b'fixture').hexdigest()
            config = canonical({'kind': kind})
            ingest.db.execute('INSERT INTO job VALUES(?,?,?,?,?,?,?,?,?)',
                              ('job', 'ws', 'edition', asset, config, 1, None, 'pending', None))
            record = dict(physical_index=1 if kind == 'physical_page' else None,
                          printed_label=None, printed_label_verified=False,
                          raw_text='Ґанок č e\u0301', status='candidate', blocks=[], warnings=[],
                          provenance=dict(asset_sha256=asset, method='native' if kind == 'physical_page' else 'strict_utf8'))
            yield ingest, record


def insert(ingest, payload):
    ingest.db.execute('INSERT INTO checkpoint VALUES(?,?,?,?)', ('job', 1, payload, digest(payload)))


def validate(ingest):
    return ingest._validated(ingest._job('ws', 'job'))


@pytest.mark.parametrize('field', ['physical_index', 'printed_label', 'printed_label_verified',
                                   'raw_text', 'status', 'blocks', 'warnings', 'provenance'])
@pytest.mark.parametrize('shadow', ['same', 'different'])
def test_duplicate_top_level_field(journal, field, shadow):
    ingest, record = journal
    prefix = json.dumps(field) + ':' + canonical(record[field] if shadow == 'same' else 'shadow')
    payload = '{' + prefix + ',' + canonical(record)[1:]
    assert json.loads(payload) == record
    insert(ingest, payload)
    with pytest.raises(IngestError, match='invalid checkpoint JSON'):
        validate(ingest)


@pytest.mark.parametrize('field', ['asset_sha256', 'method'])
@pytest.mark.parametrize('shadow', ['same', 'different'])
def test_duplicate_provenance_member(journal, field, shadow):
    ingest, record = journal
    prov = record['provenance']
    prefix = json.dumps(field) + ':' + canonical(prov[field] if shadow == 'same' else 'shadow')
    payload = canonical(record).replace(canonical(prov), '{' + prefix + ',' + canonical(prov)[1:])
    assert json.loads(payload) == record
    insert(ingest, payload)
    with pytest.raises(IngestError, match='invalid checkpoint JSON'):
        validate(ingest)


@pytest.mark.parametrize('style', ['spaces', 'unsorted', 'escaped', 'leading', 'trailing'])
def test_noncanonical_representation(journal, style):
    ingest, record = journal
    payload = {'spaces': lambda: json.dumps(record, sort_keys=True, ensure_ascii=False),
               'unsorted': lambda: json.dumps(record, ensure_ascii=False, separators=(',', ':')),
               'escaped': lambda: json.dumps(record, sort_keys=True, ensure_ascii=True, separators=(',', ':')),
               'leading': lambda: ' ' + canonical(record),
               'trailing': lambda: canonical(record) + '\n'}[style]()
    assert json.loads(payload) == record and payload != canonical(record)
    insert(ingest, payload)
    with pytest.raises(IngestError, match='invalid checkpoint JSON'):
        validate(ingest)


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -float('inf')])
@pytest.mark.parametrize('field', ['blocks', 'warnings', 'provenance'])
def test_nonfinite_json(journal, value, field):
    ingest, record = journal
    if field == 'provenance':
        record[field]['confidence'] = value
    else:
        record[field].append({'confidence': value})
    insert(ingest, canonical(record))
    with pytest.raises(IngestError, match='invalid checkpoint JSON'):
        validate(ingest)


@pytest.mark.parametrize('size', [16*1024*1024+1, 16*1024*1024+2])
def test_oversized_sqlite_value_rejected(journal, size):
    ingest, record = journal
    record['raw_text'] = ''
    overhead = len(canonical(record).encode())
    record['raw_text'] = 'x' * (size - overhead)
    payload = canonical(record)
    assert len(payload.encode()) == size
    insert(ingest, payload)
    with pytest.raises(IngestError, match='checkpoint integrity failure'):
        validate(ingest)


def test_valid_canonical_checkpoint(journal):
    ingest, record = journal
    insert(ingest, canonical(record))
    assert validate(ingest) == [record]


@pytest.mark.parametrize('value', [True, 1.0])
def test_physical_index_must_be_actual_int(journal, value):
    ingest, record = journal
    record['physical_index'] = value
    insert(ingest, canonical(record))
    with pytest.raises(IngestError, match='locator mismatch'):
        validate(ingest)
