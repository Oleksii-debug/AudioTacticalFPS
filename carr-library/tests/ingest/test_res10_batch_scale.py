"""Large mixed-format durable queue exercise (not actual extraction)."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from uuid import uuid4
from zipfile import ZipFile

import pytest
from carr_library.ingest import batches
from carr_library.ingest.writer_guard import exclusive_writer, WriterBusy
from test_res10_batch_state import store, publish_fixture_rows


def test_plain_plan_admission_uses_existing_writer_guard(store, monkeypatch):
    from carr_library.ingest import batch_scan
    monkeypatch.setattr(batch_scan, 'scan_paths', lambda *args, **kwargs: ())
    with exclusive_writer(store.root):
        with pytest.raises(WriterBusy):
            store.plan('library-one', [store.root])
    assert not list(store._directory().glob('*.json'))
    assert store.plan('library-one', [store.root])['state'] == 'complete'


def corpus(root, count):
    from pypdf import PdfWriter
    from docx import Document
    pdf = PdfWriter(); pdf.add_blank_page(width=200, height=200)
    pdf.add_metadata({'/Title': 'Ґрунт, čítanie'})
    p = BytesIO(); pdf.write(p)
    d = Document(); d.add_paragraph('Ґрунт, čítanie — original'); b = BytesIO(); d.save(b)
    e = BytesIO()
    with ZipFile(e, 'w') as archive:
        archive.writestr('mimetype', 'application/epub+zip')
        archive.writestr('META-INF/container.xml', '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        archive.writestr('book.opf', '<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Ґрунт, čítanie</dc:title></metadata><manifest><item id="c" href="chapter.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c"/></spine></package>')
        archive.writestr('chapter.xhtml', '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>Ґрунт, čítanie — original</p></body></html>')
    templates = [('txt', 'text/plain', 'Ґрунт, čítanie — original'.encode()),
        ('pdf', 'application/pdf', p.getvalue()),
        ('docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', b.getvalue()),
        ('epub', 'application/epub+zip', e.getvalue())]
    rows = []
    for i in range(count):
        ext, mime, data = templates[i % len(templates)]
        # Repeated bytes deliberately model different paths to identical assets.
        path = root / f'Книга-{i:04d}-ľšč.{ext}'
        path.write_bytes(data)
        rows.append(dict(row_id=uuid4().hex, work_id=uuid4().hex, edition_id=uuid4().hex,
            request_id=uuid4().hex, source=str(path), file=path.name, title=path.stem,
            state='queued', message='', manifest=dict(sha256=sha256(data).hexdigest(),
            mime=mime, size=len(data)), duplicate_of=None, result=None))
    return rows


def test_large_mixed_queue_external_completion_pause_and_reopen(store, monkeypatch):
    from copy import deepcopy
    import time
    from collections import Counter
    start = time.monotonic()
    rows = corpus(store.root, 1200)
    base = dict(version=1, data_dir=str(store.root), created=batches._now(), updated=batches._now(),
        state='queued', recursive=True, config=batches.config_dict(batches.Config()), counts={}, total=0)
    one = dict(base, batch_id=uuid4().hex, workspace='one', collections=['collection-one'], rows=rows)
    two_rows = [dict(deepcopy(row), row_id=uuid4().hex, work_id=uuid4().hex,
        edition_id=uuid4().hex, request_id=uuid4().hex) for row in rows]
    two = dict(base, batch_id=uuid4().hex, workspace='two', collections=['collection-two'], rows=two_rows)
    store._store(one, paused=True)
    store._store(two, paused=True)
    request_records = {}
    for record in (one, two):
        request_records.update(publish_fixture_rows(store, record, record['rows'][:300]))
    def load(root, request_id):
        try:
            return request_records[request_id]
        except KeyError:
            raise FileNotFoundError from None
    monkeypatch.setattr(batches, 'load_request', load)
    # The read-only status check must not rewrite a paused durable journal.
    for record in (one, two):
        path = store._path(record['batch_id'])
        prior = path.read_bytes()
        view = store.get(record['workspace'], record['batch_id'])
        assert view['state'] == 'paused'
        assert view['counts']['complete'] == 300 and view['counts']['queued'] == 900
        assert path.read_bytes() == prior
        # A stopped queue may persist reconciled results, without a new worker.
        final = store.run(record['workspace'], record['batch_id'], cancelled=lambda: True)
        assert final['state'] == 'paused'
        assert final['counts']['complete'] == 300 and final['counts']['queued'] == 900
        assert store._load(record['batch_id']) == final
        assert [x['request_id'] for x in final['rows']] == [x['request_id'] for x in record['rows']]
        assert len({x['request_id'] for x in final['rows']}) == 1200
    assert store.list('one')[0]['batch_id'] == one['batch_id']
    assert store.list('two')[0]['batch_id'] == two['batch_id']
    with pytest.raises(ValueError, match='another library'):
        store.get('one', two['batch_id'])
    with store.app.read('one') as db:
        assert db.execute('SELECT count(*) FROM sealed').fetchone()[0] == 600
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 600
        assert db.execute('SELECT count(*) FROM catalog_membership').fetchone()[0] == 600
    assert all(sha256(Path(r['source']).read_bytes()).hexdigest() == r['manifest']['sha256'] for r in rows)
    print('MIXED_QUEUE', dict(files=len(rows), format_counts=Counter(Path(r['file']).suffix for r in rows),
        queue_rows=2400, workspaces=2, externally_completed=600, queued=1800,
        unique_request_ids=len({r['request_id'] for r in rows+two_rows}),
        journal_bytes=sum(p.stat().st_size for p in store._directory().glob('*.json')),
        elapsed_seconds=round(time.monotonic()-start,3)))
