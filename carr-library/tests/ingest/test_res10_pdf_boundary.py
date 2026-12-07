"""Stop must win before further I/O and at successful PDF admission/cleanup."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import pytest
from carr_library.ingest import file_pdf as pdf


@pytest.fixture
def original(tmp_path):
    from pypdf import PdfWriter
    path = tmp_path / 'Ґанок-ľšč.pdf'
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    with path.open('wb') as stream:
        writer.write(stream)
    writer.close()
    return path


@pytest.mark.parametrize('operation', ['inspect', 'open'])
@pytest.mark.parametrize('boundary', ['entry', 'stat', 'reader_exit'])
def test_stop_at_file_boundaries(monkeypatch, original, operation, boundary):
    stop = boundary == 'entry'
    visited = []
    real_regular, real_reader = pdf._regular, pdf.verified_reader
    def regular(*args):
        nonlocal stop
        visited.append('stat')
        result = real_regular(*args)
        if boundary == 'stat':
            stop = True
        return result
    @contextmanager
    def reader(*args, **kwargs):
        nonlocal stop
        visited.append('open')
        with real_reader(*args, **kwargs) as stream:
            yield stream
        if boundary == 'reader_exit':
            stop = True
    monkeypatch.setattr(pdf, '_regular', regular)
    monkeypatch.setattr(pdf, 'verified_reader', reader)
    with pytest.raises(InterruptedError):
        if operation == 'inspect':
            pdf.inspect_pdf(original, pdf.PdfProfile(), cancelled=lambda: stop)
        else:
            with pdf.open_pdf(original, pdf.PdfProfile(), cancelled=lambda: stop):
                pass
    if boundary == 'entry':
        assert visited == []
    if boundary == 'stat':
        assert visited == ['stat']


@pytest.mark.parametrize('boundary', ['before_seek', 'before_eof'])
def test_hash_stop_before_io(boundary):
    stop = boundary == 'before_seek'
    class Stream(BytesIO):
        def seek(self, *args):
            assert not stop, 'seek after Stop'
            return super().seek(*args)
        def read(self, size):
            nonlocal stop
            assert not stop, 'read after Stop'
            block = super().read(size)
            if boundary == 'before_eof':
                stop = True
            return block
    with pytest.raises(InterruptedError):
        pdf._hash(Stream(b'%PDF-1.7'), 8, lambda: stop)


def test_stop_before_yield_after_native_page_count(monkeypatch, original):
    import pypdfium2
    real = pypdfium2.PdfDocument
    stop = False
    class Document:
        def __init__(self, stream):
            self.document = real(stream)
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.document.close()
        def __len__(self):
            nonlocal stop
            count = len(self.document)
            stop = True
            return count
    monkeypatch.setattr(pypdfium2, 'PdfDocument', Document)
    with pytest.raises(InterruptedError):
        with pdf.open_pdf(original, pdf.PdfProfile(), cancelled=lambda: stop):
            pytest.fail('A stopped document was admitted')


def test_native_success_and_source_unchanged(original):
    before = original.read_bytes()
    snapshot = pdf.inspect_pdf(original, pdf.PdfProfile())
    assert snapshot.digest == sha256(before).hexdigest()
    with pdf.open_pdf(original, pdf.PdfProfile(), expected_digest=snapshot.digest) as (reader, document, opened):
        assert len(reader.pages) == len(document) == 1
        assert opened == snapshot
    assert original.read_bytes() == before


def test_encrypted_pdf_is_inspectable_but_not_admitted(tmp_path):
    from pypdf import PdfWriter
    path = tmp_path / 'Захищено.pdf'
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.encrypt('synthetic-password')
    with path.open('wb') as stream:
        writer.write(stream)
    writer.close()
    before = path.read_bytes()
    snapshot = pdf.inspect_pdf(path, pdf.PdfProfile())
    assert snapshot.digest == sha256(before).hexdigest()
    with pytest.raises(ValueError, match='Encrypted PDF'):
        with pdf.open_pdf(path, pdf.PdfProfile()):
            pytest.fail('Encrypted PDF admitted without a password')
    assert path.read_bytes() == before


@pytest.mark.parametrize('content', [b'not a PDF', b'%PDF-1.7\ntruncated'])
def test_corrupt_pdf_never_reaches_parser_body(tmp_path, content):
    from pypdf.errors import PdfReadError
    path = tmp_path / 'Пошкоджено.pdf'
    path.write_bytes(content)
    with pytest.raises((ValueError, PdfReadError)):
        with pdf.open_pdf(path, pdf.PdfProfile()):
            pytest.fail('Corrupt PDF admitted')
    assert path.read_bytes() == content
