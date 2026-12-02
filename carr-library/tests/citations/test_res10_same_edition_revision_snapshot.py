"""Synthetic review authority, real PDFium, real SQLite DDL; not production import or human OCR review."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import sqlite3
import unicodedata

import pytest
from pypdf import PdfWriter

from carr_library.citations.anchors import (
    Identity, LabelCorrection, Locator, Metadata, digest, make_anchor, resolve,
)
from carr_library.citations.historical import historical_loader
from carr_library.citations.pdf_review_attestation import (
    ReviewedPage, pdf_review_attestor, render_fingerprint,
)
from carr_library.citations.printed_label_attestation import printed_label_guard
from carr_library.storage.revisions import SCHEMA_V2


def connect(path):
    db = sqlite3.connect(path, isolation_level=None)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA recursive_triggers=ON')
    return db


def stage(db, ident, loc, text):
    db.execute('INSERT INTO revision VALUES(?,?,?,?,?)', (
        ident.revision, ident.workspace, ident.edition_id, ident.asset_sha256, '{}'))
    db.execute('INSERT INTO page(revision,ordinal,physical,printed,verified,raw,digest) VALUES(?,?,?,?,?,?,?)', (
        ident.revision, 1, loc.index, loc.printed, int(loc.verified), text, digest(text)))
    db.execute('INSERT INTO sealed VALUES(?)', (ident.revision,))
    db.execute('DELETE FROM indexed WHERE id IN (SELECT id FROM active_page WHERE workspace=? AND edition=?)', (
        ident.workspace, ident.edition_id))
    db.execute('INSERT INTO active VALUES(?,?,?) ON CONFLICT(workspace,edition) DO UPDATE SET revision=excluded.revision', (
        ident.workspace, ident.edition_id, ident.revision))
    db.execute('INSERT INTO indexed SELECT id,raw FROM page WHERE revision=?', (ident.revision,))


@pytest.mark.parametrize('change', ['text', 'label', 'both'])
@pytest.mark.parametrize('decision', ['commit', 'rollback'])
def test_same_original_revision_review_isolation(tmp_path, change, decision):
    root = tmp_path / 'ґанок-č'; root.mkdir()
    asset = root / 'першоджерело.pdf'
    writer = PdfWriter(); writer.add_blank_page(150, 200)
    out = BytesIO(); writer.write(out); data = out.getvalue(); asset.write_bytes(data)
    asset_hash = sha256(data).hexdigest()
    renderer, raster = render_fingerprint(data, 1)
    old = Identity('a', 'shared-edition', asset_hash, 'a-old')
    new = replace(old, revision='a-new')
    foreign = replace(old, workspace='b', revision='b-old')
    old_loc = Locator('physical_page', 1, 'iv', True)
    new_loc = replace(old_loc, printed='v') if change in ('label', 'both') else old_loc
    old_raw = 'Ґанок ї\r\nточна цитата 😀'
    new_raw = unicodedata.normalize('NFC', old_raw).replace('\r\n', '\n') if change in ('text', 'both') else old_raw
    reviews = {old: ReviewedPage(old, 1, digest(old_raw), raster, renderer, 'synthetic')}
    labels = {old: LabelCorrection(old, Locator('physical_page', 1), old_loc, 'synthetic', 'reviewer', 'b' * 64)}
    meta = Metadata('Автор', 'Назва')
    anchor = make_anchor(old, old_loc, old_raw, 0, len(old_raw), meta, text_verified=True)
    path = root / 'каталог.sqlite'
    with closing(connect(path)) as read, closing(connect(path)) as write:
        read.execute('PRAGMA journal_mode=WAL')
        read.executescript(SCHEMA_V2)
        read.execute('INSERT INTO catalog_asset VALUES(?,?,?)', (asset_hash, 'application/pdf', len(data)))
        for ws in ('a', 'b'):
            read.execute('INSERT INTO workspace VALUES(?)', (ws,))
            read.execute('INSERT INTO catalog_work(workspace,id,title) VALUES(?,?,?)', (ws, 'w', 'synthetic'))
            read.execute('INSERT INTO catalog_edition(workspace,id,work,asset) VALUES(?,?,?,?)', (ws, old.edition_id, 'w', asset_hash))
            for col in ('one', 'two'):
                read.execute('INSERT INTO catalog_collection(workspace,id,name) VALUES(?,?,?)', (ws, col, col))
                read.execute('INSERT INTO catalog_membership VALUES(?,?,?)', (ws, col, old.edition_id))
        read.execute('BEGIN'); stage(read, old, old_loc, old_raw); stage(read, foreign, old_loc, old_raw); read.commit()
        att = pdf_review_attestor('a', lambda _: asset.read_bytes(), lambda i, _: reviews.get(i))
        load = historical_loader(read, 'a', printed_label_guard('a', att, lambda i, _: labels.get(i)))
        read.execute('BEGIN')
        assert load(old, old_loc)[2:] == (old_raw, True)
        write.execute('BEGIN IMMEDIATE'); stage(write, new, new_loc, new_raw)
        if decision == 'commit': write.commit()
        else: write.rollback()
        # The reader holds the old snapshot even after the other connection commits.
        assert read.execute('SELECT revision FROM active WHERE workspace=? AND edition=?', ('a', old.edition_id)).fetchone() == (old.revision,)
        with pytest.raises(ValueError, match='missing or ambiguous'):
            load(new, new_loc)
        read.commit(); read.execute('BEGIN')
        assert load(old, old_loc)[2:] == (old_raw, True)
        assert resolve(anchor, old, old_loc, old_raw) == old_raw
        with pytest.raises(ValueError, match='cross-workspace'):
            load(foreign, old_loc)
        assert read.execute('SELECT revision FROM active WHERE workspace=? AND edition=?', ('b', old.edition_id)).fetchone() == (foreign.revision,)
        if decision == 'commit':
            assert read.execute('SELECT revision FROM active WHERE workspace=? AND edition=?', ('a', old.edition_id)).fetchone() == (new.revision,)
            # Old review and label may not be borrowed, even for the same bytes and page.
            reviews[new] = reviews[old]; labels[new] = labels[old]
            with pytest.raises(ValueError, match='unverified extraction'):
                load(new, new_loc)
            reviews[new] = replace(reviews[old], identity=new, raw_sha256=digest(new_raw))
            with pytest.raises(ValueError, match='unverified extraction'):
                load(new, new_loc)
            labels[new] = replace(labels[old], identity=new, replacement=new_loc)
            assert load(new, new_loc)[2:] == (new_raw, True)
            with pytest.raises(ValueError, match='identity or locator mismatch'):
                resolve(anchor, new, new_loc, new_raw)
            # The original quote still resolves to old raw text, even after new approval.
            assert load(old, old_loc)[2:] == (old_raw, True)
        else:
            with pytest.raises(ValueError, match='missing or ambiguous'):
                load(new, new_loc)
        assert read.execute('SELECT count(*) FROM catalog_asset').fetchone() == (1,)
        assert read.execute('SELECT count(*) FROM catalog_membership').fetchone() == (4,)
        assert read.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert not read.execute('PRAGMA foreign_key_check').fetchall()
        read.rollback()
    assert sha256(asset.read_bytes()).hexdigest() == asset_hash
