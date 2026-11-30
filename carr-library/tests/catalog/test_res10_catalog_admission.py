from hashlib import sha256
from io import BytesIO
from pathlib import Path
from dataclasses import replace
from zipfile import ZipFile
import os
import pytest
from pypdf import PdfWriter
from docx import Document
from carr_library.catalog import intake, metadata_preview as mp, epub_metadata as em, office_archive as oa


def epub(text='Історія'):
    out = BytesIO()
    with ZipFile(out, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('META-INF/container.xml', '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr('book.opf', '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>'+text+'</dc:title><dc:creator>Автор</dc:creator><dc:language>uk</dc:language></metadata></package>')
    return out.getvalue()


def pdf(title='Історія', encrypted=False):
    w = PdfWriter()
    w.add_blank_page(72, 72)
    w.add_metadata({'/Title': title, '/Author': 'Автор'})
    if encrypted:
        w.encrypt('synthetic')
    out = BytesIO()
    w.write(out)
    return out.getvalue()


def docx(title='Історія'):
    d = Document()
    d.core_properties.title = title
    d.core_properties.author = 'Автор'
    d.core_properties.language = 'uk-UA'
    d.add_paragraph('Текст оригіналу — café, č, ї, ґ.')
    out = BytesIO()
    d.save(out)
    return out.getvalue()


@pytest.mark.parametrize('bad', [True, 16.0, '16', None])
def test_exact_file_budget_before_io(tmp_path, bad):
    with pytest.raises(intake.IntakeError, match='invalid size limit'):
        intake.snapshot(tmp_path, 'missing.txt', max_bytes=bad)


def test_invalid_surrogate_before_io(tmp_path):
    with pytest.raises(intake.IntakeError, match='unsafe relative path'):
        intake.snapshot(tmp_path, 'bad\udcff.txt')


@pytest.mark.parametrize('key', ['max_expanded','max_members','max_member'])
@pytest.mark.parametrize('value', [1000.0, True, None, '1000'])
def test_exact_archive_budget(key, value, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError('invalid budget reached ZIP parser')
    monkeypatch.setattr(oa.zipfile, 'ZipFile', fail)
    with pytest.raises(ValueError, match='invalid limit'):
        oa.validate_office(b'not accessed', '.epub', **{key:value})


@pytest.mark.parametrize('action', ['before_open_write','before_open_growth','after_read_replace','after_read_delete','after_read_link'])
def test_identity_changes(tmp_path, monkeypatch, action):
    if os.name == 'nt' and action.startswith('after_read'):
        pytest.skip('POSIX mutation of an open file; native Windows sharing is separate')
    p = tmp_path / 'книга.txt'
    p.write_bytes(b'old')
    other = tmp_path / 'new.txt'
    other.write_bytes(b'new')
    real_open = Path.open
    class Wrapped:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): return self
        def __exit__(self, *args): self.stream.close()
        def fileno(self): return self.stream.fileno()
        def read(self, size):
            data = self.stream.read(size)
            if action == 'after_read_replace': os.replace(other, p)
            if action == 'after_read_delete': p.unlink()
            if action == 'after_read_link': os.link(p, tmp_path / 'alias.txt')
            return data
    def opening(path, *args, **kwargs):
        if path == p:
            if action.startswith('before_open'):
                with real_open(p, 'wb') as stream:
                    stream.write(b'new' if action.endswith('write') else b'longer')
                os.utime(p, ns=(1_000_000_000, 1_000_000_000))
            return Wrapped(real_open(path, *args, **kwargs))
        return real_open(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', opening)
    with pytest.raises(intake.IntakeError, match='changed|replaced|disappeared'):
        intake.snapshot(tmp_path, p.name, max_bytes=10)


def test_native_freshness_boundary(tmp_path, monkeypatch):
    p = tmp_path / 'file.txt'; p.write_bytes(b'abc')
    times = iter((1,2))
    # Simulate the native Windows change-time observation, not Windows itself.
    monkeypatch.setattr(intake, 'stream_change_time', lambda stream: next(times), raising=False)
    with pytest.raises(intake.IntakeError, match='changed during read'):
        intake.snapshot(tmp_path,p.name)


def test_read_bound_uses_admitted_size(tmp_path, monkeypatch):
    p = tmp_path / 'file.txt'; p.write_bytes(b'abc')
    real_open = Path.open
    class Wrapped:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): return self
        def __exit__(self,*args): self.stream.close()
        def fileno(self): return self.stream.fileno()
        def read(self,size):
            assert size == 4
            return self.stream.read(size)
    monkeypatch.setattr(Path,'open',lambda path,*a,**kw: Wrapped(real_open(path,*a,**kw)))
    assert intake.snapshot(tmp_path,p.name).data == b'abc'


@pytest.mark.parametrize('char',['\x80','\x85','\x9f','\ud800','\udfff'])
def test_unsafe_hint_unicode(char):
    assert mp._hint('title'+char+'tail') is None


@pytest.mark.parametrize('ext, factory, preview', [('pdf',pdf,mp.preview_metadata),('docx',docx,mp.preview_metadata),('epub',epub,em.preview_epub)])
def test_integral_snapshot_size(tmp_path, ext, factory, preview):
    p=tmp_path/('книга.'+ext); p.write_bytes(factory())
    s=intake.snapshot(tmp_path,p.name)
    with pytest.raises(ValueError, match='invalid .*snapshot'):
        preview(replace(s,size=float(s.size)))


@pytest.mark.parametrize('char',['&#128;','&#133;','&#159;'])
def test_epub_control_metadata(tmp_path,char):
    p=tmp_path/'книга.epub'; p.write_bytes(epub('title'+char+'tail'))
    s=intake.snapshot(tmp_path,p.name)
    h=em.preview_epub(s)
    assert h.titles == () and h.creators == ('Автор',)


@pytest.mark.parametrize('ext,factory,preview', [('pdf',pdf,mp.preview_metadata),('docx',docx,mp.preview_metadata),('epub',epub,em.preview_epub)])
@pytest.mark.parametrize('title',['Історія','Výskum café','עברית العربية','Cafe\u0301'])
def test_valid_unicode_and_distinct_revisions(tmp_path,ext,factory,preview,title):
    p=tmp_path/('книга.'+ext); q=tmp_path/('копія.'+ext)
    data=factory(title); p.write_bytes(data); q.write_bytes(data)
    s=intake.snapshot(tmp_path,p.name); t=intake.snapshot(tmp_path,q.name)
    assert s == t and s.data == data and s.digest == sha256(data).hexdigest()
    h=preview(s)
    assert (h.titles[0] if ext=='epub' else h.title)==title
    assert h.verification=='unverified' and h.asset_sha256==s.digest
    p.write_bytes(factory(title+' 2'))
    r=intake.snapshot(tmp_path,p.name)
    assert r.digest != s.digest and q.read_bytes() == data and s.data == data


def test_corrupt_encrypted_pdf(tmp_path):
    p=tmp_path/'encrypted.pdf'; data=pdf(encrypted=True); p.write_bytes(data)
    with pytest.raises(mp.MetadataUnavailable, match='encrypted PDF'):
        mp.preview_metadata(intake.snapshot(tmp_path,p.name))
    assert p.read_bytes()==data
    p.write_bytes(b'%PDF-1.7\ntruncated')
    with pytest.raises(mp.MetadataUnavailable, match='could not be read'):
        mp.preview_metadata(intake.snapshot(tmp_path,p.name))


def test_valid_archive_boundary():
    data=epub()
    with ZipFile(BytesIO(data)) as z:
        sizes=[i.file_size for i in z.infolist()]
    assert oa.validate_office(data,'.epub',max_expanded=sum(sizes),max_members=len(sizes),max_member=max(sizes)) == 'application/epub+zip'
    for kw in [dict(max_expanded=sum(sizes)-1),dict(max_members=len(sizes)-1),dict(max_member=max(sizes)-1)]:
        with pytest.raises(ValueError): oa.validate_office(data,'.epub',**kw)
