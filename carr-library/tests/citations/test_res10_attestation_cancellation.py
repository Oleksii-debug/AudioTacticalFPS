"""Cancellation is not a negative review; keep the exact historical source.

Synthetic authority callbacks, actual SQLite DDL and PDFium (when installed).
No test creates or asserts a human approval or a full import transaction.
"""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from itertools import product
import sqlite3

import pytest

from carr_library.citations.anchors import (
    Identity, LabelCorrection, Locator, Metadata, digest, make_anchor, resolve,
)
from carr_library.citations.historical import historical_loader
from carr_library.citations.pdf_review_attestation import (
    ReviewedPage, pdf_review_attestor, render_fingerprint,
)
from carr_library.citations.printed_label_attestation import printed_label_guard
from carr_library.citations.text_attestation import CONFIG, strict_text_attestor
from carr_library.storage.revisions import SCHEMA_V5


def fail_with(error):
    def fail(*_args):
        raise error('synthetic interruption or I/O error')
    return fail


def label(identity, locator):
    return LabelCorrection(identity, Locator('physical_page', locator.index),
                           locator, 'synthetic', 'test reviewer', 'b' * 64)


@pytest.mark.parametrize('route', ['lookup', 'asset', 'renderer', 'label',
                                    'label-text', 'unverified-text', 'nested-pdf'])
@pytest.mark.parametrize('error', [InterruptedError, TimeoutError, OSError])
def test_review_callback_failure_kind(route, error):
    data = b'synthetic callback input, not a PDF'
    identity = Identity('a', 'e', sha256(data).hexdigest(), 'r')
    locator = Locator('physical_page', 1, 'iv', True)
    raw_digest = digest('source')
    review = ReviewedPage(identity, 1, raw_digest, 'a' * 64, 'test renderer', 'test reviewer')
    failure = fail_with(error)
    pdf = pdf_review_attestor('a', failure if route == 'asset' else lambda _: data,
                              failure if route in ('lookup', 'nested-pdf') else lambda *_: review,
                              renderer=failure if route == 'renderer' else lambda *_: ('test renderer', 'a' * 64))
    if route in ('label', 'label-text', 'unverified-text', 'nested-pdf'):
        if route == 'unverified-text':
            locator = Locator('physical_page', 1)
        pdf = printed_label_guard('a', failure if route in ('label-text', 'unverified-text') else pdf,
                                  failure if route == 'label' else lambda *_: label(identity, locator))
    if error in (InterruptedError, TimeoutError):
        with pytest.raises(error, match='synthetic interruption'):
            pdf(identity, locator, raw_digest)
    else:
        assert pdf(identity, locator, raw_digest) is False


# Different scripts, decomposed and precomposed characters, CRLF/LF, BOM,
# two editions in two workspaces. Each revision has four distinct exact segments.
SCRIPTS = ('Ґанок, їжак, єдність, ї', 'Čučoriedka, ľad, ô, á',
           'English café and cafe\u0301', 'Ελληνικά, العربية, 日本語, 😀')
KEYS = list(product(('a', 'b'), range(len(SCRIPTS)), ('LF', 'CRLF'), (False, True), (1, 2)))


def insert_source(db, identity, data, config, rows, mime):
    db.execute('INSERT OR IGNORE INTO workspace VALUES(?)', (identity.workspace,))
    db.execute('INSERT OR IGNORE INTO catalog_collection(workspace,id,name) VALUES(?,?,?)',
               (identity.workspace, 'c', 'synthetic collection'))
    db.execute('INSERT OR IGNORE INTO catalog_asset VALUES(?,?,?)', (identity.asset_sha256, mime, len(data)))
    db.execute('INSERT OR IGNORE INTO catalog_work(workspace,id,title) VALUES(?,?,?)',
               (identity.workspace, identity.edition_id, 'synthetic work'))
    db.execute('INSERT INTO catalog_edition(workspace,id,work,asset) VALUES(?,?,?,?)',
               (identity.workspace, identity.edition_id, identity.edition_id, identity.asset_sha256))
    db.execute('INSERT INTO catalog_membership VALUES(?,?,?)', (identity.workspace, 'c', identity.edition_id))
    db.execute('INSERT INTO revision VALUES(?,?,?,?,?)', (identity.revision, identity.workspace,
               identity.edition_id, identity.asset_sha256, config))
    db.executemany('INSERT INTO page(revision,ordinal,physical,printed,verified,raw,digest) VALUES(?,?,?,?,?,?,?)',
                   [(identity.revision, index, locator.index if locator.kind == 'physical_page' else None,
                     locator.printed, int(locator.verified), raw, digest(raw))
                    for index, (locator, raw) in enumerate(rows, 1)])
    db.execute('INSERT INTO sealed VALUES(?)', (identity.revision,))


@pytest.fixture(scope='module')
def text_corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp('джерела-č')
    db_path = root / 'каталог.sqlite'
    db = sqlite3.connect(db_path)
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript(SCHEMA_V5)
    sources = {}
    for workspace, script, newline, bom, revision in KEYS:
        key = (workspace, script, newline, bom, revision)
        name = f'{workspace}-{script}-{newline}-{int(bom)}-{revision}'
        end = '\r\n' if newline == 'CRLF' else '\n'
        pages = [f'{SCRIPTS[script]} {name} #{i}{end}exact tail {i}' for i in range(1, 5)]
        data = (('\ufeff' if bom else '') + '\f'.join(pages)).encode('utf-8')
        identity = Identity(workspace, 'edition-' + name, sha256(data).hexdigest(), 'revision-' + name)
        folder = root / workspace
        folder.mkdir(exist_ok=True)
        path = folder / ('текст-č-' + name + '.txt')
        path.write_bytes(data)
        insert_source(db, identity, data, CONFIG,
                      [(Locator('logical_segment', i), raw) for i, raw in enumerate(pages, 1)], 'text/plain')
        sources[key] = (identity, path, pages)
    db.commit()
    db.close()
    db = sqlite3.connect(db_path)
    db.execute('PRAGMA foreign_keys=ON')
    assert db.execute('PRAGMA user_version').fetchone() == (5,)
    assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
    assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    db.execute('BEGIN')
    try:
        yield db, sources
    finally:
        db.rollback()
        db.close()
        for identity, path, _pages in sources.values():
            assert sha256(path.read_bytes()).hexdigest() == identity.asset_sha256


@pytest.mark.parametrize('key', KEYS)
@pytest.mark.parametrize('index', range(1, 5))
@pytest.mark.parametrize('check', ['exact', 'wrong-digest', 'foreign-workspace', 'wrong-bytes', 'shifted-offset'])
def test_text_source_binding_matrix(text_corpus, key, index, check):
    db, sources = text_corpus
    identity, path, pages = sources[key]
    locator, raw = Locator('logical_segment', index), pages[index - 1]
    resolve_asset = lambda _identity: path.read_bytes()
    attestor = strict_text_attestor(db, identity.workspace, resolve_asset)
    load = historical_loader(db, identity.workspace, attestor)
    if check == 'wrong-digest':
        assert attestor(identity, locator, digest(raw + '!')) is False
    elif check == 'foreign-workspace':
        foreign = replace(identity, workspace='b' if identity.workspace == 'a' else 'a')
        assert attestor(foreign, locator, digest(raw)) is False
        with pytest.raises(ValueError, match='cross-workspace'):
            load(foreign, locator)
    elif check == 'wrong-bytes':
        bad = strict_text_attestor(db, identity.workspace, lambda _: path.read_bytes() + b'!')
        assert bad(identity, locator, digest(raw)) is False
    else:
        found_id, found_loc, found_raw, verified = load(identity, locator)
        assert (found_id, found_loc, found_raw, verified) == (identity, locator, raw, True)
        anchor = make_anchor(identity, locator, raw, 0, len(raw) - 1, Metadata(None, 'Synthetic'), text_verified=True)
        if check == 'shifted-offset':
            # A shortened range with the old quote is structurally invalid.
            with pytest.raises(ValueError, match='^invalid source anchor
        else:
            assert resolve(anchor, found_id, found_loc, found_raw) == raw
            assert anchor.quote == raw[:-1]


@pytest.mark.parametrize('error', [InterruptedError, TimeoutError, OSError])
@pytest.mark.parametrize('wrapped', [False, True])
def test_text_resolver_failure_kind(text_corpus, error, wrapped):
    db, sources = text_corpus
    identity, _path, pages = sources[KEYS[0]]
    locator = Locator('logical_segment', 1)
    attest = strict_text_attestor(db, identity.workspace, fail_with(error))
    if wrapped:
        attest = printed_label_guard(identity.workspace, attest, lambda *_: pytest.fail('not paginated'))
    load = historical_loader(db, identity.workspace, attest)
    if error in (InterruptedError, TimeoutError):
        with pytest.raises(error):
            load(identity, locator)
    else:
        with pytest.raises(ValueError, match='unverified extraction'):
            load(identity, locator)


@pytest.fixture(scope='module')
def pdf_corpus(tmp_path_factory):
    pytest.importorskip('pypdfium2')
    pypdf = pytest.importorskip('pypdf')
    root = tmp_path_factory.mktemp('PDF-ґ-č')
    db = sqlite3.connect(root / 'catalog.sqlite')
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript(SCHEMA_V5)
    sources = {}
    for workspace, revision in product(('a', 'b'), (1, 2)):
        writer = pypdf.PdfWriter()
        for i in range(1, 5):
            writer.add_blank_page(width=110 + i * 7 + revision * 3, height=140 + i * 5)
        writer.add_metadata({'/Title': f'Synthetic {workspace} {revision}'})
        buf = BytesIO()
        writer.write(buf)
        data = buf.getvalue()
        name = f'{workspace}-{revision}'
        identity = Identity(workspace, 'edition-' + name, sha256(data).hexdigest(), 'revision-' + name)
        path = root / ('скан-' + name + '.pdf')
        path.write_bytes(data)
        rows = [(Locator('physical_page', i, str(i + 10), True), f'Synthetic reviewed text {name} page {i}') for i in range(1, 5)]
        insert_source(db, identity, data, '{}', rows, 'application/pdf')
        for locator, raw in rows:
            renderer, fingerprint = render_fingerprint(data, locator.index)
            review = ReviewedPage(identity, locator.index, digest(raw), fingerprint, renderer, 'synthetic reviewer')
            sources[(workspace, revision, locator.index)] = (identity, path, locator, raw, review)
    db.commit()
    db.execute('BEGIN')
    try:
        yield db, sources
    finally:
        db.rollback()
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        db.close()
        for identity, path, *_ in sources.values():
            assert sha256(path.read_bytes()).hexdigest() == identity.asset_sha256


@pytest.mark.parametrize('key', list(product(('a', 'b'), (1, 2), range(1, 5))))
@pytest.mark.parametrize('check', ['exact', 'wrong-render', 'wrong-renderer', 'wrong-review-page', 'wrong-review-revision', 'unapproved-label'])
def test_pdf_source_binding_matrix(pdf_corpus, key, check):
    db, sources = pdf_corpus
    identity, path, locator, raw, review = sources[key]
    if check == 'wrong-render':
        review = replace(review, rendered_sha256='0' * 64)
    elif check == 'wrong-renderer':
        review = replace(review, renderer='different renderer')
    elif check == 'wrong-review-page':
        review = replace(review, physical=5)
    elif check == 'wrong-review-revision':
        review = replace(review, identity=replace(identity, revision='another-revision'))
    attest = pdf_review_attestor(identity.workspace, lambda _: path.read_bytes(), lambda *_: review)
    guard = printed_label_guard(identity.workspace, attest,
                               lambda *_: None if check == 'unapproved-label' else label(identity, locator))
    load = historical_loader(db, identity.workspace, guard)
    if check == 'exact':
        assert load(identity, locator) == (identity, locator, raw, True)
    else:
        with pytest.raises(ValueError, match='unverified extraction'):
            load(identity, locator)
):
                resolve(replace(anchor, start=1), found_id, found_loc, found_raw)
            # A same-length shifted range is structurally valid but quotes the wrong text.
            assert raw[1:] != anchor.quote
            with pytest.raises(ValueError, match='^source digest or quotation mismatch
        else:
            assert resolve(anchor, found_id, found_loc, found_raw) == raw
            assert anchor.quote == raw[:-1]


@pytest.mark.parametrize('error', [InterruptedError, TimeoutError, OSError])
@pytest.mark.parametrize('wrapped', [False, True])
def test_text_resolver_failure_kind(text_corpus, error, wrapped):
    db, sources = text_corpus
    identity, _path, pages = sources[KEYS[0]]
    locator = Locator('logical_segment', 1)
    attest = strict_text_attestor(db, identity.workspace, fail_with(error))
    if wrapped:
        attest = printed_label_guard(identity.workspace, attest, lambda *_: pytest.fail('not paginated'))
    load = historical_loader(db, identity.workspace, attest)
    if error in (InterruptedError, TimeoutError):
        with pytest.raises(error):
            load(identity, locator)
    else:
        with pytest.raises(ValueError, match='unverified extraction'):
            load(identity, locator)


@pytest.fixture(scope='module')
def pdf_corpus(tmp_path_factory):
    pytest.importorskip('pypdfium2')
    pypdf = pytest.importorskip('pypdf')
    root = tmp_path_factory.mktemp('PDF-ґ-č')
    db = sqlite3.connect(root / 'catalog.sqlite')
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript(SCHEMA_V5)
    sources = {}
    for workspace, revision in product(('a', 'b'), (1, 2)):
        writer = pypdf.PdfWriter()
        for i in range(1, 5):
            writer.add_blank_page(width=110 + i * 7 + revision * 3, height=140 + i * 5)
        writer.add_metadata({'/Title': f'Synthetic {workspace} {revision}'})
        buf = BytesIO()
        writer.write(buf)
        data = buf.getvalue()
        name = f'{workspace}-{revision}'
        identity = Identity(workspace, 'edition-' + name, sha256(data).hexdigest(), 'revision-' + name)
        path = root / ('скан-' + name + '.pdf')
        path.write_bytes(data)
        rows = [(Locator('physical_page', i, str(i + 10), True), f'Synthetic reviewed text {name} page {i}') for i in range(1, 5)]
        insert_source(db, identity, data, '{}', rows, 'application/pdf')
        for locator, raw in rows:
            renderer, fingerprint = render_fingerprint(data, locator.index)
            review = ReviewedPage(identity, locator.index, digest(raw), fingerprint, renderer, 'synthetic reviewer')
            sources[(workspace, revision, locator.index)] = (identity, path, locator, raw, review)
    db.commit()
    db.execute('BEGIN')
    try:
        yield db, sources
    finally:
        db.rollback()
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        db.close()
        for identity, path, *_ in sources.values():
            assert sha256(path.read_bytes()).hexdigest() == identity.asset_sha256


@pytest.mark.parametrize('key', list(product(('a', 'b'), (1, 2), range(1, 5))))
@pytest.mark.parametrize('check', ['exact', 'wrong-render', 'wrong-renderer', 'wrong-review-page', 'wrong-review-revision', 'unapproved-label'])
def test_pdf_source_binding_matrix(pdf_corpus, key, check):
    db, sources = pdf_corpus
    identity, path, locator, raw, review = sources[key]
    if check == 'wrong-render':
        review = replace(review, rendered_sha256='0' * 64)
    elif check == 'wrong-renderer':
        review = replace(review, renderer='different renderer')
    elif check == 'wrong-review-page':
        review = replace(review, physical=5)
    elif check == 'wrong-review-revision':
        review = replace(review, identity=replace(identity, revision='another-revision'))
    attest = pdf_review_attestor(identity.workspace, lambda _: path.read_bytes(), lambda *_: review)
    guard = printed_label_guard(identity.workspace, attest,
                               lambda *_: None if check == 'unapproved-label' else label(identity, locator))
    load = historical_loader(db, identity.workspace, guard)
    if check == 'exact':
        assert load(identity, locator) == (identity, locator, raw, True)
    else:
        with pytest.raises(ValueError, match='unverified extraction'):
            load(identity, locator)
):
                resolve(replace(anchor, start=1, end=len(raw)), found_id, found_loc, found_raw)
        else:
            assert resolve(anchor, found_id, found_loc, found_raw) == raw
            assert anchor.quote == raw[:-1]


@pytest.mark.parametrize('error', [InterruptedError, TimeoutError, OSError])
@pytest.mark.parametrize('wrapped', [False, True])
def test_text_resolver_failure_kind(text_corpus, error, wrapped):
    db, sources = text_corpus
    identity, _path, pages = sources[KEYS[0]]
    locator = Locator('logical_segment', 1)
    attest = strict_text_attestor(db, identity.workspace, fail_with(error))
    if wrapped:
        attest = printed_label_guard(identity.workspace, attest, lambda *_: pytest.fail('not paginated'))
    load = historical_loader(db, identity.workspace, attest)
    if error in (InterruptedError, TimeoutError):
        with pytest.raises(error):
            load(identity, locator)
    else:
        with pytest.raises(ValueError, match='unverified extraction'):
            load(identity, locator)


@pytest.fixture(scope='module')
def pdf_corpus(tmp_path_factory):
    pytest.importorskip('pypdfium2')
    pypdf = pytest.importorskip('pypdf')
    root = tmp_path_factory.mktemp('PDF-ґ-č')
    db = sqlite3.connect(root / 'catalog.sqlite')
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript(SCHEMA_V5)
    sources = {}
    for workspace, revision in product(('a', 'b'), (1, 2)):
        writer = pypdf.PdfWriter()
        for i in range(1, 5):
            writer.add_blank_page(width=110 + i * 7 + revision * 3, height=140 + i * 5)
        writer.add_metadata({'/Title': f'Synthetic {workspace} {revision}'})
        buf = BytesIO()
        writer.write(buf)
        data = buf.getvalue()
        name = f'{workspace}-{revision}'
        identity = Identity(workspace, 'edition-' + name, sha256(data).hexdigest(), 'revision-' + name)
        path = root / ('скан-' + name + '.pdf')
        path.write_bytes(data)
        rows = [(Locator('physical_page', i, str(i + 10), True), f'Synthetic reviewed text {name} page {i}') for i in range(1, 5)]
        insert_source(db, identity, data, '{}', rows, 'application/pdf')
        for locator, raw in rows:
            renderer, fingerprint = render_fingerprint(data, locator.index)
            review = ReviewedPage(identity, locator.index, digest(raw), fingerprint, renderer, 'synthetic reviewer')
            sources[(workspace, revision, locator.index)] = (identity, path, locator, raw, review)
    db.commit()
    db.execute('BEGIN')
    try:
        yield db, sources
    finally:
        db.rollback()
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        db.close()
        for identity, path, *_ in sources.values():
            assert sha256(path.read_bytes()).hexdigest() == identity.asset_sha256


@pytest.mark.parametrize('key', list(product(('a', 'b'), (1, 2), range(1, 5))))
@pytest.mark.parametrize('check', ['exact', 'wrong-render', 'wrong-renderer', 'wrong-review-page', 'wrong-review-revision', 'unapproved-label'])
def test_pdf_source_binding_matrix(pdf_corpus, key, check):
    db, sources = pdf_corpus
    identity, path, locator, raw, review = sources[key]
    if check == 'wrong-render':
        review = replace(review, rendered_sha256='0' * 64)
    elif check == 'wrong-renderer':
        review = replace(review, renderer='different renderer')
    elif check == 'wrong-review-page':
        review = replace(review, physical=5)
    elif check == 'wrong-review-revision':
        review = replace(review, identity=replace(identity, revision='another-revision'))
    attest = pdf_review_attestor(identity.workspace, lambda _: path.read_bytes(), lambda *_: review)
    guard = printed_label_guard(identity.workspace, attest,
                               lambda *_: None if check == 'unapproved-label' else label(identity, locator))
    load = historical_loader(db, identity.workspace, guard)
    if check == 'exact':
        assert load(identity, locator) == (identity, locator, raw, True)
    else:
        with pytest.raises(ValueError, match='unverified extraction'):
            load(identity, locator)
