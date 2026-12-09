"""A file-backed source deadline must remain an interruptible operation.

The saved revisions and originals are real; failures are injected only at the
authority adapters' callbacks. These tests do not attest a human OCR review.
"""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import sqlite3

import pytest

from carr_library.citations.anchors import Identity, Locator, digest
from carr_library.citations.file_pdf_attestation import file_pdf_attestor
from carr_library.citations.historical import historical_loader
from carr_library.citations.pdf_review_attestation import ReviewedPage, render_fingerprint
from carr_library.citations.printed_label_attestation import printed_label_guard
from carr_library.citations.streamed_text_attestation import streamed_text_attestor
from carr_library.extract.page_ocr import Config
from carr_library.ingest.pipeline import canonical
from carr_library.ingest.source_profiles import LargeTextProfile, PdfProfile
from carr_library.ingest.streamed_text import TextProfile
from carr_library.storage.revisions import SCHEMA_V5
from tests.citations.test_res10_attestation_cancellation import insert_source


@pytest.fixture(params=('stream-v1', 'stream-v2', 'file-pdf'))
def source(tmp_path, request):
    raw = "Ґанок: об’єкт, обʼєкт, об'єкт; čučoriedka, cafe\u0301.\r\n"
    route = request.param
    if route == 'file-pdf':
        from pypdf import PdfWriter
        data_stream = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=240)
        writer.write(data_stream)
        data = data_stream.getvalue()
        profile = PdfProfile(1024 * 1024)
        config = profile.configuration(Config(), {}, pypdf='fixture', pdfium='fixture')
        locator = Locator('physical_page', 1)
    else:
        data = raw.encode('utf-8')
        profile = TextProfile() if route == 'stream-v1' else LargeTextProfile()
        config = profile.configuration()
        locator = Locator('logical_segment', 1)
    original = tmp_path / ('Джерело-ž' + profile.suffix)
    original.write_bytes(data)
    identity = Identity('Бібліотека-č', 'edition', sha256(data).hexdigest(), 'revision')
    with closing(sqlite3.connect(tmp_path / 'catalog.sqlite')) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.executescript(SCHEMA_V5)
        insert_source(db, identity, data, canonical(config), [(locator, raw)], profile.mime)
        db.commit()
        db.execute('BEGIN')
        before = tuple(db.iterdump())
        yield route, db, original, data, identity, locator, raw
        assert tuple(db.iterdump()) == before
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        assert original.read_bytes() == data
        db.rollback()


@pytest.mark.parametrize('wrapped', (False, True), ids=('direct', 'historical-label-guard'))
@pytest.mark.parametrize('stage', ('resolve', 'proof'))
@pytest.mark.parametrize('error_type', (InterruptedError, TimeoutError, OSError))
def test_file_source_control_signals_keep_identity_and_allow_retry(
        source, monkeypatch, wrapped, stage, error_type):
    route, db, original, data, identity, locator, raw = source
    error = error_type('Synthetic source deadline or I/O failure')
    stopped = True

    def resolve(_identity):
        assert _identity == identity
        if stopped and stage == 'resolve':
            raise error
        return original

    if route == 'file-pdf':
        from carr_library.ingest import worker
        renderer, pixels = render_fingerprint(data, 1)
        review = ReviewedPage(identity, 1, digest(raw), pixels, renderer, 'Synthetic fixture')

        def proof(path, physical, profile, **kwargs):
            if stopped and stage == 'proof':
                raise error
            assert path == original and physical == 1
            assert kwargs['expected_digest'] == sha256(path.read_bytes()).hexdigest()
            return render_fingerprint(path.read_bytes(), physical)

        monkeypatch.setattr(worker, 'isolated_render_file_fingerprint', proof)
        attest = file_pdf_attestor(db, identity.workspace, resolve, lambda *_: review)
    else:
        from carr_library.citations import streamed_text_attestation as module
        actual = module.inspect_text

        def proof(*args, **kwargs):
            if stopped and stage == 'proof':
                raise error
            return actual(*args, **kwargs)

        monkeypatch.setattr(module, 'inspect_text', proof)
        attest = streamed_text_attestor(db, identity.workspace, resolve)

    if wrapped:
        guarded = printed_label_guard(identity.workspace, attest,
                                      lambda *_: pytest.fail('No printed label authority is needed.'))
        load = historical_loader(db, identity.workspace, guarded)
        action = lambda: load(identity, locator)
    else:
        action = lambda: attest(identity, locator, digest(raw))

    if error_type in (InterruptedError, TimeoutError):
        with pytest.raises(error_type) as caught:
            action()
        assert caught.value is error
    elif wrapped:
        with pytest.raises(ValueError, match='unverified extraction'):
            action()
    else:
        assert action() is False

    # A failed proof must not poison a later read or mutate the source/review.
    stopped = False
    expected = (identity, locator, raw, True) if wrapped else True
    assert action() == expected


@pytest.mark.parametrize('error_type', (InterruptedError, TimeoutError, OSError))
@pytest.mark.parametrize('source', ('file-pdf',), indirect=True)
def test_file_pdf_review_lookup_control_signals(source, error_type):
    route, db, original, data, identity, locator, raw = source
    assert route == 'file-pdf'
    error = error_type('Synthetic review lookup interruption')
    def lookup(*_):
        raise error
    attest = file_pdf_attestor(db, identity.workspace, lambda _: original, lookup)
    if error_type in (InterruptedError, TimeoutError):
        with pytest.raises(error_type) as caught:
            attest(identity, locator, digest(raw))
        assert caught.value is error
    else:
        assert not attest(identity, locator, digest(raw))
