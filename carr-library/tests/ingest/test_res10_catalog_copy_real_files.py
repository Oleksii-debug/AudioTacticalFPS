"""Real retention and SQLite catalog-copy qualification on synthetic originals.

The SQLite fixture models the catalog boundary only, not a production migration.
The copy does not parse, OCR, index or approve quotations.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sqlite3
from zipfile import ZipFile, ZIP_STORED

import pytest

from carr_library.ingest.catalog_asset_copy import copy_catalog_assets, verify_catalog_assets
from carr_library.ingest.retained_assets import RetainedAssets, RetentionError, SUFFIXES

CONSENT = dict(include_all_workspaces=True)


def digest_file(path):
    h = sha256()
    with path.open('rb') as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


@pytest.fixture
def catalog(tmp_path):
    root = tmp_path / 'Оригінали – ľšč'
    root.mkdir()
    db = sqlite3.connect(tmp_path / 'snapshot.db')
    db.executescript('''
        PRAGMA foreign_keys=ON;
        CREATE TABLE catalog_asset(digest TEXT PRIMARY KEY,mime TEXT,size INTEGER);
        CREATE TABLE catalog_edition(workspace TEXT,id TEXT,asset TEXT REFERENCES catalog_asset(digest),PRIMARY KEY(workspace,id));
        CREATE TABLE revision(id TEXT PRIMARY KEY,workspace TEXT,edition TEXT,asset TEXT,config TEXT);
        CREATE TABLE sealed(revision TEXT PRIMARY KEY REFERENCES revision(id));
    ''')
    def add(data, mime, edition):
        digest = sha256(data).hexdigest()
        path = root / (digest + SUFFIXES[mime])
        if not path.exists():
            path.write_bytes(data)
        db.execute('INSERT OR IGNORE INTO catalog_asset VALUES(?,?,?)', (digest, mime, len(data)))
        for workspace in ('a', 'b'):
            revision = workspace + edition
            db.execute('INSERT INTO catalog_edition VALUES(?,?,?)', (workspace, edition, digest))
            db.execute('INSERT INTO revision VALUES(?,?,?,?,?)', (revision, workspace, edition, digest, '{}'))
            db.execute('INSERT INTO sealed VALUES(?)', (revision,))
        db.commit()
        return path
    try:
        yield db, RetainedAssets(root), add
    finally:
        db.close()


def documents(index):
    from docx import Document
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    title = f'Оригінал {index} — ľšč'
    yield 'text/plain', (title + '\r\nSecond line\fThird line').encode()
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
        DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(f'BT /F1 16 Tf 40 700 Td (Synthetic document {index}) Tj ET'.encode('ascii'))
    page[NameObject('/Contents')] = writer._add_object(stream)
    out = BytesIO()
    writer.write(out)
    writer.close()
    yield 'application/pdf', out.getvalue()
    doc = Document()
    doc.add_heading(title, 1)
    doc.add_paragraph('Текст із діакритикою: ґ, ї, ľ, š, č.')
    doc.add_table(rows=1, cols=1).cell(0, 0).text = 'Table evidence'
    out = BytesIO()
    doc.save(out)
    yield 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', out.getvalue()
    out = BytesIO()
    with ZipFile(out, 'w') as archive:
        archive.writestr('mimetype', 'application/epub+zip', compress_type=ZIP_STORED)
        archive.writestr('META-INF/container.xml', '''<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>''')
        archive.writestr('OEBPS/book.opf', f'''<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="bookid">urn:synthetic:{index}</dc:identifier><dc:title>{title}</dc:title><dc:language>uk</dc:language><meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata><manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="ch" href="chapter.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="ch"/></spine></package>''')
        archive.writestr('OEBPS/chapter.xhtml', f'''<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>{title}</title></head><body><h1 id="chapter">{title}</h1><p>Ґанок, їжак, ľšč.</p></body></html>''')
        archive.writestr('OEBPS/nav.xhtml', '''<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Contents</title></head><body><nav epub:type="toc"><ol><li><a href="chapter.xhtml#chapter">Chapter</a></li></ol></nav></body></html>''')
    yield 'application/epub+zip', out.getvalue()


def test_real_mixed_original_copy_and_restore(catalog, tmp_path):
    db, store, add = catalog
    expected = {}
    for i in range(30):
        for j, (mime, data) in enumerate(documents(i)):
            p = add(data, mime, f'{i}-{j}')
            expected[p.name] = (len(data), p.stem)
    assert len(expected) == 120
    assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 240
    # The same bytes get another edition in each workspace, not another asset.
    first = next(iter(store.root.iterdir()))
    mime = next(m for m, suffix in SUFFIXES.items() if first.suffix == suffix)
    assert add(first.read_bytes(), mime, 'repeated') == first
    assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 242
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    backup = tmp_path / 'Копія'
    restored = tmp_path / 'Відновлення'
    entries = copy_catalog_assets(db, store, backup, **CONSENT)
    assert len(entries) == 120
    assert copy_catalog_assets(db, RetainedAssets(backup), restored, **CONSENT) == entries
    for root in (store.root, backup, restored):
        assert {p.name: (p.stat().st_size, digest_file(p)) for p in root.iterdir()} == expected
    assert all(not (store.root / name).samefile(restored / name) for name in expected)
    with pytest.raises(FileExistsError):
        copy_catalog_assets(db, store, restored, **CONSENT)


def test_real_stream_cancel_and_restart_on_fresh_destination(catalog, tmp_path):
    db, store, add = catalog
    original = add(b'0123456789abcdef' * (512 * 1024), 'text/plain', 'large')
    before = digest_file(original)
    partial = tmp_path / 'partial'
    stopped = []
    def cancel():
        if partial.exists():
            for stage in partial.glob('.carr-original-*/original'):
                if stage.stat().st_size >= 1024 * 1024:
                    stopped.append(stage.stat().st_size)
                    return True
        return False
    with pytest.raises(InterruptedError):
        copy_catalog_assets(db, store, partial, cancelled=cancel, **CONSENT)
    assert stopped and stopped[0] < original.stat().st_size
    assert list(partial.iterdir()) == [] and digest_file(original) == before
    with pytest.raises(RetentionError, match='namespace'):
        verify_catalog_assets(db, RetainedAssets(partial), **CONSENT)
    retry = tmp_path / 'retry'
    entry, = copy_catalog_assets(db, store, retry, **CONSENT)
    assert entry.digest == before and digest_file(retry / original.name) == before
    assert not original.samefile(retry / original.name)


def test_real_cancel_after_last_asset_publication_is_not_success(catalog, tmp_path):
    db, store, add = catalog
    original = add('Кінцевий оригінал'.encode(), 'text/plain', 'final')
    dst = tmp_path / 'last'
    with pytest.raises(InterruptedError):
        copy_catalog_assets(db, store, dst, cancelled=lambda: (dst / original.name).exists(), **CONSENT)
    # The atomic file is valid; the cancelled operation did not certify it.
    assert (dst / original.name).read_bytes() == original.read_bytes()
    assert len(verify_catalog_assets(db, RetainedAssets(dst), **CONSENT)) == 1


def test_real_cancel_during_atomic_publication_flush(catalog, tmp_path, monkeypatch):
    from carr_library.audio import jobs
    db, store, add = catalog
    original = add(b'cancel during final durable flush', 'text/plain', 'flush')
    dst = tmp_path / 'flush'
    calls = []
    fsync = jobs.os.fsync
    def stop_after_second_sync(fd):
        fsync(fd)
        calls.append(True)
    monkeypatch.setattr(jobs.os, 'fsync', stop_after_second_sync)
    with pytest.raises(InterruptedError):
        copy_catalog_assets(db, store, dst, cancelled=lambda: len(calls) >= 2, **CONSENT)
    assert len(calls) >= 2 and list(dst.iterdir()) == []
    assert digest_file(original) == original.stem
