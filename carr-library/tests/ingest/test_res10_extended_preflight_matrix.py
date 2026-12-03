"""Real disk preflight across every supported suffix, not extraction or V5 publication."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sqlite3
from zipfile import ZIP_STORED, ZIP_DEFLATED, ZipFile

import pytest
from carr_library.catalog.office_archive import FORMATS
from carr_library.extract.document_formats import FORMAT_BY_SUFFIX, SUPPORTED_SUFFIXES
from carr_library.ingest.scan_pages import scan_page
from carr_library.ingest.batch_scan import planned_snapshot


def _sample(suffix, revision):
    # Each source has distinguishable content; the same bytes are copied into
    # both library areas, and intentionally repeated within each area.
    label = f'Ґанок, ľúbim, книга {suffix} {revision:02d}'
    text = label.encode('utf-8')
    if suffix == '.txt' or suffix in ('.md', '.markdown'):
        return text + b'\r\n'
    if suffix in ('.html', '.htm', '.xhtml'):
        return b'<html><body><p>' + text + b'</p></body></html>'
    if suffix == '.eml':
        return b'Subject: Synthetic\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n' + text
    if suffix == '.fb2':
        return (b'<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
                b'<body><section><p>' + text + b'</p></section></body></FictionBook>')
    if suffix == '.pdf':
        from pypdf import PdfWriter
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.add_metadata({'/Title': label})
        buffer = BytesIO()
        writer.write(buffer)
        return buffer.getvalue()
    if suffix == '.docx':
        from docx import Document
        document = Document()
        document.add_paragraph(label)
        document.core_properties.title = label
        buffer = BytesIO()
        document.save(buffer)
        return buffer.getvalue()
    # Container-screening fixtures: these exercise the real ZIP member and CRC
    # checks. They do not purport to be complete authoring-format fixtures.
    mime, required = FORMATS[suffix]
    buffer = BytesIO()
    with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as archive:
        if 'mimetype' in required:
            archive.writestr('mimetype', mime, compress_type=ZIP_STORED)
        for name in sorted(required - {'mimetype'}):
            archive.writestr(name, b'<synthetic>' + text + b'</synthetic>')
    return buffer.getvalue()


def _mime(suffix):
    if suffix in FORMATS:
        return FORMATS[suffix][0]
    if suffix in FORMAT_BY_SUFFIX:
        return FORMAT_BY_SUFFIX[suffix].mime
    return {'.txt': 'text/plain', '.pdf': 'application/pdf'}[suffix]


def test_all_suffixes_scoped_replay(tmp_path):
    suffixes = sorted(SUPPORTED_SUFFIXES)
    revisions = 12
    copies = {suffix: [_sample(suffix, revision) for revision in range(revisions)]
              for suffix in suffixes}
    db_path = tmp_path / 'isolated-lookups.sqlite'
    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript('''
            CREATE TABLE known(scope TEXT, digest TEXT, PRIMARY KEY(scope,digest));
            CREATE TABLE cursor(scope TEXT PRIMARY KEY, value TEXT, complete INTEGER);
        ''')
        for scope in ('A', 'B'):
            db.execute('INSERT INTO cursor VALUES(?,NULL,0)', (scope,))
            first = 0 if scope == 'A' else 4
            db.executemany('INSERT INTO known VALUES(?,?)',
                [(scope, sha256(data).hexdigest()) for samples in copies.values()
                 for data in samples[first:first + 4]])
    for scope in ('A', 'B'):
        root = tmp_path / f'Бібліотека-{scope}-č'
        expected = {}
        for suffix, samples in copies.items():
            directory = root / ('формат-' + suffix[1:])
            directory.mkdir(parents=True)
            for i, data in enumerate(samples + [samples[0], b'\x00broken']):
                path = directory / f'видання-{i:02d}-ї{suffix}'
                path.write_bytes(data)
                expected[str(path)] = (sha256(data).hexdigest(), i == revisions + 1, suffix)
        seen, counts, pages = set(), Counter(), 0
        failed = False
        while True:
            with closing(sqlite3.connect(db_path)) as db, db:
                cursor, complete = db.execute('SELECT value,complete FROM cursor WHERE scope=?', (scope,)).fetchone()
                if complete:
                    break
                calls = 0
                def lookup(digest):
                    nonlocal calls
                    calls += 1
                    return db.execute('SELECT 1 FROM known WHERE scope=? AND digest=?',
                                      (scope, digest)).fetchone() is not None
                if pages == 1 and not failed:
                    def interrupt_lookup(digest):
                        result = lookup(digest)
                        if calls == 3:
                            raise InterruptedError('synthetic interruption')
                        return result
                    with pytest.raises(InterruptedError):
                        scan_page([root], cursor=cursor, file_budget=19, entry_budget=29,
                                  existing_contains=interrupt_lookup)
                    assert db.execute('SELECT value,complete FROM cursor WHERE scope=?', (scope,)).fetchone() == (cursor, 0)
                    failed = True
                page = scan_page([root], cursor=cursor, file_budget=19, entry_budget=29,
                                 existing_contains=lookup)
                for row in page.rows:
                    source = row['source']
                    assert source not in seen
                    seen.add(source)
                    digest, invalid, suffix = expected[source]
                    counts[row['state']] += 1
                    if invalid:
                        assert row['state'] == 'rejected'
                        assert row['manifest'] is None
                    else:
                        assert row['state'] in ('queued', 'duplicate')
                        assert row['manifest']['sha256'] == digest
                        assert row['manifest']['mime'] == _mime(suffix)
                        assert planned_snapshot(Path(source)).manifest() == row['manifest']
                        if row['state'] == 'queued':
                            db.execute('INSERT INTO known VALUES(?,?)', (scope, digest))
                db.execute('UPDATE cursor SET value=?,complete=? WHERE scope=?',
                           (page.next_cursor, int(page.complete), scope))
                pages += 1
                assert pages < 100
        assert failed
        assert seen == set(expected)
        assert counts == {'queued': len(suffixes) * 8, 'duplicate': len(suffixes) * 5,
                          'rejected': len(suffixes)}
        assert all(sha256(Path(path).read_bytes()).hexdigest() == digest
                   for path, (digest, _, _) in expected.items())
        print(f'{scope}: {len(suffixes)} suffixes, {len(expected)} files, {pages} pages, {dict(counts)}')
    with closing(sqlite3.connect(db_path)) as db, db:
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert db.execute('SELECT scope,count(*) FROM known GROUP BY scope ORDER BY scope').fetchall() == [
            ('A', len(suffixes) * revisions), ('B', len(suffixes) * revisions)]
