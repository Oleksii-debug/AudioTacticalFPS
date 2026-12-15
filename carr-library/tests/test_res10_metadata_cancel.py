"""Exercise the parser boundary, not the native worker scheduler.

The cancellation/timeout exceptions are fault-injected at real parser and ZIP
entry points; normal documents are parsed by the actual installed libraries.
"""
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile
from xml.sax.saxutils import escape

import pytest
from carr_library.catalog import epub_metadata as epub, metadata_preview as meta, office_archive as office
from tests.archive_read_faults import interrupt_member_read

SIGNALS = (InterruptedError, TimeoutError)
FORMATS = tuple(office.FORMATS)
EPUB_CONTAINER = '''<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'''


def snapshot(data, mime):
    return SimpleNamespace(data=data, mime=mime, size=len(data), digest=sha256(data).hexdigest())


def archive_bytes(suffix, compression=ZIP_STORED, title='Ґанок Čerešňa', *, marker=None):
    mime, required = office.FORMATS[suffix]
    stream = BytesIO()
    with ZipFile(stream, 'w', compression=compression) as z:
        for name in sorted(required):
            if name == 'mimetype':
                z.writestr(name, mime if marker is None else marker, compress_type=ZIP_STORED)
            elif name == 'META-INF/container.xml':
                z.writestr(name, EPUB_CONTAINER)
            else:
                z.writestr(name, b'<synthetic/>')
        if suffix == '.epub':
            z.writestr('OEBPS/book.opf', f'''<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>{escape(title)}</dc:title><dc:creator>Автор</dc:creator><dc:language>uk</dc:language></metadata></package>''')
        z.writestr('Матеріали/Čerešňa.txt', title.encode('utf-8'))
    return stream.getvalue()


def inject(monkeypatch, obj, name, signal, *, predicate=lambda *a, **k: True):
    original = getattr(obj, name)
    error = signal('private fixture detail')
    calls = []
    def interrupted(*a, **k):
        if predicate(*a, **k):
            calls.append(True)
            raise error
        return original(*a, **k)
    monkeypatch.setattr(obj, name, interrupted)
    return error, calls


@pytest.mark.parametrize('suffix', FORMATS)
@pytest.mark.parametrize('compression', [ZIP_STORED, ZIP_DEFLATED])
@pytest.mark.parametrize('signal', SIGNALS)
@pytest.mark.parametrize('stage', ['constructor', 'inventory', 'member-open', 'member-read'])
def test_archive_control_signal(monkeypatch, suffix, compression, signal, stage):
    data = archive_bytes(suffix, compression)
    opened = None
    if stage == 'constructor':
        target, attr, pred = office.zipfile, 'ZipFile', lambda *a, **k: True
    elif stage == 'inventory':
        target, attr, pred = ZipFile, 'infolist', lambda *a, **k: True
    elif stage == 'member-open':
        target, attr, pred = ZipFile, 'open', lambda self, name, *a, **k: getattr(name,'filename',name) == 'Матеріали/Čerešňa.txt'
    else:
        err, calls, opened = interrupt_member_read(
            monkeypatch, data, 'Матеріали/Čerešňa.txt', signal)
    if opened is None:
        err, calls = inject(monkeypatch, target, attr, signal, predicate=pred)
    with pytest.raises(signal) as exc:
        office.validate_office(data, suffix)
    assert exc.value is err and calls == [True]
    if opened is not None:
        assert len(opened) == 1 and opened[0].closed


@pytest.mark.parametrize('suffix', FORMATS)
@pytest.mark.parametrize('compression', [ZIP_STORED, ZIP_DEFLATED])
def test_archive_normal_and_corrupt(suffix, compression):
    data = archive_bytes(suffix, compression)
    assert office.validate_office(data, suffix) == office.FORMATS[suffix][0]
    with pytest.raises(ValueError):
        office.validate_office(data[:-22], suffix)


@pytest.mark.parametrize('suffix', FORMATS)
@pytest.mark.parametrize('stage', ['constructor', 'read'])
def test_archive_ordinary_io_error(monkeypatch, suffix, stage):
    data = archive_bytes(suffix)
    if stage == 'constructor':
        inject(monkeypatch, office.zipfile, 'ZipFile', OSError)
    else:
        _, calls, opened = interrupt_member_read(
            monkeypatch, data, 'Матеріали/Čerešňa.txt', OSError)
    with pytest.raises(ValueError, match='invalid or corrupt document archive'):
        office.validate_office(data, suffix)
    if stage == 'read':
        assert calls == [True] and len(opened) == 1 and opened[0].closed


@pytest.mark.parametrize('compression', [ZIP_STORED, ZIP_DEFLATED])
@pytest.mark.parametrize('signal', SIGNALS)
@pytest.mark.parametrize('stage', ['archive-screen', 'container', 'package', 'hint'])
def test_epub_control_signal(monkeypatch, compression, signal, stage):
    s = snapshot(archive_bytes('.epub', compression), 'application/epub+zip')
    if stage == 'archive-screen':
        err, calls = inject(monkeypatch, office, 'validate_office', signal)
    elif stage == 'hint':
        err, calls = inject(monkeypatch, epub, '_values', signal)
    else:
        name = 'META-INF/container.xml' if stage == 'container' else 'OEBPS/book.opf'
        err, calls = inject(monkeypatch, epub, '_xml', signal, predicate=lambda a, n, budget, **kw: n == name)
    with pytest.raises(signal) as exc:
        epub.preview_epub(s)
    assert exc.value is err and calls == [True]


def actual_metadata(kind, title):
    stream = BytesIO()
    if kind == 'pdf':
        from pypdf import PdfWriter
        w = PdfWriter(); w.add_blank_page(144,144); w.add_metadata({'/Title':title,'/Author':'Автор'}); w.write(stream)
        mime = 'application/pdf'
    else:
        from docx import Document
        d = Document(); d.add_paragraph('Синтетичний документ'); d.core_properties.title = title; d.core_properties.author='Автор'; d.core_properties.language='uk'; d.save(stream)
        mime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    return snapshot(stream.getvalue(), mime)


@pytest.mark.parametrize('kind', ['pdf','docx'])
@pytest.mark.parametrize('signal', SIGNALS)
@pytest.mark.parametrize('stage', ['open','properties'])
def test_metadata_control_signal(monkeypatch, kind, signal, stage):
    s = actual_metadata(kind, 'Ґанок Čerešňa')
    if kind == 'pdf':
        import pypdf as parser
        attr='PdfReader'
        prop='metadata'
    else:
        import docx as parser
        attr='Document'
        prop='core_properties'
    if stage=='open':
        error,calls=inject(monkeypatch,parser,attr,signal)
    else:
        doc = getattr(parser,attr)(BytesIO(s.data))
        error=signal('private fixture detail'); calls=[]
        def interrupted(self):
            calls.append(True); raise error
        monkeypatch.setattr(type(doc),prop,property(interrupted))
    with pytest.raises(signal) as exc:
        meta.preview_metadata(s)
    assert exc.value is error and calls == [True]


@pytest.mark.parametrize('kind', ['pdf','docx','epub'])
@pytest.mark.parametrize('title', ['Ґанок Čerešňa','Київ — Bratislava','e\u0301 / é','Ελληνικά العربية','日本語 한국어','Text № 3','𝄞 музика','Під’їзд'])
def test_real_metadata_roundtrip(kind,title):
    if kind=='epub':
        s=snapshot(archive_bytes('.epub',ZIP_DEFLATED,title),'application/epub+zip')
        hints=epub.preview_epub(s); assert hints.titles==(title,) and hints.creators==('Автор',)
    else:
        s=actual_metadata(kind,title); hints=meta.preview_metadata(s); assert hints.title==title and hints.author=='Автор'
    assert hints.asset_sha256==s.digest==sha256(s.data).hexdigest()
    assert hints.verification=='unverified'


@pytest.mark.parametrize('kind', ['pdf','docx','epub'])
@pytest.mark.parametrize('error', [OSError,ValueError,RuntimeError])
def test_metadata_errors_remain_redacted(monkeypatch,kind,error):
    if kind=='epub':
        s=snapshot(archive_bytes('.epub'),'application/epub+zip'); inject(monkeypatch,epub,'_xml',error); call=epub.preview_epub
    else:
        s=actual_metadata(kind,'title'); call=meta.preview_metadata
        if kind=='pdf':
            import pypdf; inject(monkeypatch,pypdf,'PdfReader',error)
        else:
            import docx; inject(monkeypatch,docx,'Document',error)
    with pytest.raises(ValueError) as exc:
        call(s)
    assert 'private fixture detail' not in str(exc.value)
