"""Exercise production preflight across real formats, scoped lookups and retries.

This is not a worker V5 publication test. SQLite here is a scoped lookup
fixture, not the application database; preflight never extracts documents.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sqlite3
from zipfile import ZipFile

import pytest
from docx import Document
from pypdf import PdfWriter
from carr_library.ingest import scan_pages as sp


def _pdf(title, encrypted=False):
    out = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(72, 72)
    writer.add_metadata({'/Title': title})
    if encrypted:
        writer.encrypt('synthetic-password')
    writer.write(out)
    return out.getvalue()


def _docx(title):
    out = BytesIO()
    doc = Document()
    doc.core_properties.title = title
    doc.add_paragraph('Оригінал: ґ, ї, є, café, č — ' + title)
    doc.save(out)
    return out.getvalue()


def _epub(title):
    out = BytesIO()
    with ZipFile(out, 'w') as archive:
        archive.writestr('mimetype', 'application/epub+zip')
        archive.writestr('META-INF/container.xml', '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        archive.writestr('book.opf', '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>' + title + '</dc:title></metadata><manifest><item id="c" href="c.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c"/></spine></package>')
        archive.writestr('c.xhtml', '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>Ґ, ї, č, café.</p></body></html>')
    return out.getvalue()


@pytest.fixture(scope='module')
def corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp('res10-matrix') / 'джерела'
    data = {
        'A-ґ.txt': 'Ревізія 1: ґ ї є café č'.encode(),
        'a-ї.pdf': _pdf('Перше видання'),
        'b/ревізія.txt': 'Ревізія 2: ґ ї є café č'.encode(),
        'b/книга.docx': _docx('Ревізія 1'),
        'b/вкладена/книга.docx': _docx('Ревізія 2'),
        'b/вкладена/архів.epub': _epub('Видання 1'),
        'z/архів.epub': _epub('Видання 2'),
        'z/зашифровано.pdf': _pdf('Locked', encrypted=True),
        'z/помилка.txt': b'\xff',
        'z/помилка.pdf': b'%PDF',
        'z/помилка.docx': b'PK\x03\x04broken',
        'z/помилка.epub': b'not epub',
    }
    for name, content in data.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    (root / 'b' / 'порожня').mkdir()
    hashes = {str(root / name): sha256(content).hexdigest() for name, content in data.items()}
    valid = {str(root / name): hashes[str(root / name)] for name in data if 'помилка' not in name}
    return root, hashes, valid


def _selection(root, mode):
    if mode == 'directory':
        return [root]
    if mode == 'overlapping-folder':
        return [root / 'b', root]
    if mode == 'overlapping-file':
        return [root / 'z' / 'архів.epub', root]
    return sorted(p for p in root.rglob('*') if p.is_file())


@pytest.mark.parametrize('selection', ['directory', 'overlapping-folder', 'overlapping-file', 'explicit-files'])
@pytest.mark.parametrize('file_budget', [1, 3, 7])
@pytest.mark.parametrize('entry_budget', [1, 4, 9])
@pytest.mark.parametrize('seed_mode', ['none', 'partial', 'all'])
@pytest.mark.parametrize('fault', ['cancel', 'lookup'])
def test_scoped_pagination_retry_matrix(corpus, selection, file_budget, entry_budget, seed_mode, fault):
    root, hashes, valid = corpus
    roots = _selection(root, selection)
    selected = list(map(str, sp.selected_paths(roots, True)))
    ordered = sorted(valid.values())
    seeds = set(ordered if seed_mode == 'all' else ordered[::2] if seed_mode == 'partial' else ())
    db = sqlite3.connect(':memory:')
    try:
        db.execute('CREATE TABLE assets(scope TEXT, digest TEXT, PRIMARY KEY(scope,digest))')
        db.executemany('INSERT INTO assets VALUES(?,?)', [('A', d) for d in seeds] + [('B', d) for d in set(ordered)-seeds])
        def lookup(digest):
            return db.execute('SELECT 1 FROM assets WHERE scope=? AND digest=?', ('A', digest)).fetchone() is not None
        cursor, previous = None, None
        visited = {}
        injected = False
        for number in range(1, 100):
            options = dict(cursor=cursor, file_budget=file_budget, entry_budget=entry_budget)
            page = sp.scan_page(roots, existing_contains=lookup, **options)
            if not injected and number > 1 and any(row['manifest'] for row in page.rows):
                calls = 0
                def failing_lookup(digest):
                    nonlocal calls
                    calls += 1
                    if fault == 'lookup':
                        raise OSError('synthetic lookup unavailable')
                    return lookup(digest)
                with pytest.raises(InterruptedError if fault == 'cancel' else ValueError):
                    sp.scan_page(roots, existing_contains=failing_lookup,
                                 cancelled=lambda: fault == 'cancel' and calls > 0, **options)
                assert calls == 1
                assert sp.scan_page(roots, existing_contains=lookup, **options) == page
                injected = True
            batch_id = 'a' * 32 if previous is None else sp.successor_id(previous, cursor)
            record = dict(schema=sp.BATCH_SCAN_SCHEMA, roots=selected, input_cursor=cursor,
                next_cursor=page.next_cursor, page=number, previous_batch=previous,
                next_batch=None, resumable=True, file_budget=file_budget, entry_budget=entry_budget,
                timeout=60, examined_files=page.examined_files, scanned_entries=page.scanned_entries,
                rejected_entries=page.rejected_entries)
            assert sp.validate_batch_scan(record, batch_id=batch_id, recursive=True) is record
            for row in page.rows:
                source = row['source']
                assert source not in visited
                visited[source] = row['state']
                if source in valid:
                    assert row['manifest']['sha256'] == valid[source]
                    assert row['manifest']['size'] == Path(source).stat().st_size
                    assert row['state'] == ('duplicate' if valid[source] in seeds else 'queued')
                else:
                    assert row['manifest'] is None
                    assert row['state'] == 'rejected'
            if page.next_cursor is None:
                break
            previous, cursor = batch_id, page.next_cursor
        else:
            pytest.fail('Bounded scan did not terminate')
        assert injected
        assert set(visited) == set(hashes)
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert all(sha256(Path(path).read_bytes()).hexdigest() == digest for path, digest in hashes.items())
    finally:
        db.close()
