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


def test_large_mixed_scope_preflight_and_cancel_retry(tmp_path, monkeypatch):
    from collections import Counter
    from carr_library.ingest import batch_scan

    sources = {f'текст-{i:04d}.txt': f'Оригінал {i}: café, č, ї, ґ\r\n'.encode()
               for i in range(700)}
    for suffix, factory in [('pdf', pdf), ('docx', docx), ('epub', epub)]:
        samples = [factory(f'Дослідження {i} — café') for i in range(20)]
        for i in range(100):
            sources[f'книга-{i:03d}.{suffix}'] = samples[i % 20]
    damaged = {'помилка.txt': b'\xff', 'помилка.pdf': b'%PDF',
               'помилка.docx': b'PK\x03\x04broken', 'помилка.epub': b'not epub'}
    roots = [tmp_path / 'бібліотека-А', tmp_path / 'бібліотека-Б']
    for root in roots:
        root.mkdir()
        for name, data in {**sources, **damaged}.items():
            (root / name).write_bytes(data)
    expected = {name: sha256(data).hexdigest() for name, data in sources.items()}
    all_hashes = {name: sha256(data).hexdigest() for name, data in {**sources, **damaged}.items()}
    assert len(set(expected.values())) == 760
    existing_a = tuple(expected[f'текст-{i:04d}.txt'] for i in range(10))
    existing_b = tuple(expected[f'текст-{i:04d}.txt'] for i in range(10, 30))

    def verify(root, rows, existing, queued):
        assert len(rows) == 1004 and len({row['source'] for row in rows}) == 1004
        assert Counter(row['state'] for row in rows) == {
            'queued': queued, 'duplicate': 1000 - queued, 'rejected': 4}
        known = {}
        for row in rows:
            assert Path(row['source']).parent == root
            if row['state'] == 'rejected':
                assert row['file'] in damaged and row['manifest'] is None
                continue
            digest = expected[row['file']]
            assert row['manifest']['sha256'] == digest
            assert row['manifest']['size'] == len(sources[row['file']])
            if digest in existing:
                assert row['duplicate_of'] == 'existing:' + digest
            elif digest in known:
                assert row['duplicate_of'] == known[digest]
            else:
                assert row['state'] == 'queued'
                known[digest] = row['source']
        assert {p.name: sha256(p.read_bytes()).hexdigest() for p in root.iterdir()} == all_hashes

    first = batch_scan.scan_paths([roots[0], roots[0]], existing_assets=existing_a)
    verify(roots[0], first, existing_a, 750)
    second = batch_scan.scan_paths([roots[1]], existing_assets=existing_b)
    verify(roots[1], second, existing_b, 740)
    actual_snapshot = batch_scan.planned_snapshot
    admitted = 0

    def counted(path):
        nonlocal admitted
        value = actual_snapshot(path)
        admitted += 1
        return value

    monkeypatch.setattr(batch_scan, 'planned_snapshot', counted)
    with pytest.raises(InterruptedError, match='scan cancelled'):
        batch_scan.scan_paths([roots[0]], existing_assets=existing_a,
                              cancelled=lambda: admitted >= 50)
    assert admitted == 50
    monkeypatch.setattr(batch_scan, 'planned_snapshot', actual_snapshot)
    retry = batch_scan.scan_paths([roots[0]], existing_assets=existing_a)
    assert retry == first
    verify(roots[0], retry, existing_a, 750)
    print('2008 source files; A 750 queued/250 duplicate/4 rejected; '
          'B 740 queued/260 duplicate/4 rejected; stop after 50 admissions; exact retry')


def test_legacy_invalid_selected_path(tmp_path):
    from carr_library.ingest.batch_scan import scan_paths
    with pytest.raises(ValueError, match='UTF-8'):
        scan_paths([tmp_path / 'bad\udcff.txt'])


@pytest.mark.skipif(os.name == 'nt', reason='POSIX undecodable filename bytes')
@pytest.mark.parametrize('bad_name', [b'\xff.txt', b'\xff.bin', b'dir-\xff'])
@pytest.mark.parametrize('mode', ['legacy', 'paged'])
def test_unrepresentable_folder_entry_has_explicit_boundary(tmp_path, bad_name, mode):
    from carr_library.ingest import batch_scan, scan_pages
    import json
    root = tmp_path / 'корпус'; root.mkdir()
    other = tmp_path / 'інший'; other.mkdir()
    good = other / 'Книга-😀.txt'; good.write_text('Історія', encoding='utf-8')
    raw = os.fsencode(root) + b'/' + bad_name
    if bad_name.startswith(b'dir'):
        os.mkdir(raw)
    else:
        with open(raw, 'wb') as stream:
            stream.write(b'synthetic')
    if mode == 'legacy':
        rows = batch_scan.scan_paths([root, other])
        assert len(rows) == 2
        rejected, = [r for r in rows if r['state']=='rejected']
        assert rejected['source'] == str(root) and 'UTF-8' in rejected['message']
        json.dumps(rows, ensure_ascii=False).encode('utf-8')
        assert any(r['state']=='queued' and r['source']==str(good) for r in rows)
    else:
        with pytest.raises(ValueError, match='filename that cannot be represented in UTF-8'):
            scan_pages.scan_page([root], file_budget=1, entry_budget=1)
    if bad_name.startswith(b'dir'):
        os.rmdir(raw)
    else:
        os.unlink(raw)
    (root/'Книга-😀.txt').write_text('Історія', encoding='utf-8')
    page = scan_pages.scan_page([root], file_budget=2, entry_budget=2)
    assert page.complete and len(page.rows)==1 and page.rows[0]['state']=='queued'


@pytest.mark.parametrize('relative', [False, True])
def test_unrepresentable_archived_cursor_refused(relative):
    from carr_library.ingest import scan_pages
    import json
    from base64 import urlsafe_b64encode
    stack = [dict(relative='', after='bad\udcff', identity=[0]*7)]
    if relative:
        stack.append(dict(relative='bad\udcff', after=None, identity=[0]*7))
    raw = json.dumps(dict(schema=scan_pages.SCHEMA, binding='a'*64, root=0, stack=stack))
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        scan_pages.validate_cursor(urlsafe_b64encode(raw.encode('ascii')).decode('ascii'))


def test_paged_scan_cancel_and_exact_continuation(tmp_path, monkeypatch):
    from carr_library.ingest import batch_scan, scan_pages
    root=tmp_path/'джерела'; root.mkdir()
    expected={}
    for i in range(317):
        parent=root/f'тема-{i%7}'; parent.mkdir(exist_ok=True)
        path=parent/f'книга-{i:04d}.txt'; data=f'Текст {i} — cafe\u0301\r\n'.encode()
        path.write_bytes(data); expected[str(path)]=sha256(data).hexdigest()
    args=dict(file_budget=19, entry_budget=23)
    first=scan_pages.scan_page([root], **args)
    assert first.next_cursor and first.rows
    cursor=first.next_cursor
    original=batch_scan.planned_snapshot; count=0
    def counted(path):
        nonlocal count
        result=original(path); count+=1
        return result
    monkeypatch.setattr(batch_scan,'planned_snapshot',counted)
    with pytest.raises(InterruptedError,match='previous saved page remains usable'):
        scan_pages.scan_page([root],cursor=cursor,cancelled=lambda:count>=3,**args)
    assert count==3
    monkeypatch.setattr(batch_scan,'planned_snapshot',original)
    rows=list(first.rows); cursors={cursor}; pages=1
    while cursor is not None:
        page=scan_pages.scan_page([root],cursor=cursor,**args)
        assert page.examined_files<=19 and page.scanned_entries<=23
        pages+=1; rows.extend(page.rows); cursor=page.next_cursor
        if cursor is not None:
            assert cursor not in cursors
            cursors.add(cursor)
    assert len(rows)==len(expected)==317
    assert {row['source']:row['manifest']['sha256'] for row in rows}==expected
    assert all(row['state']=='queued' for row in rows)
    assert {str(p):sha256(p.read_bytes()).hexdigest() for p in root.rglob('*.txt')}==expected
    active=scan_pages.validate_cursor(first.next_cursor)['stack'][-1]['relative']
    changed=root/active/'new.txt'; changed.write_bytes(b'changed')
    with pytest.raises(ValueError,match='source folder changed'):
        scan_pages.scan_page([root],cursor=first.next_cursor,**args)
    print(f'317 unique files, {pages} pages; cancellation after 3 admissions; exact continuation; changed folder rejected')
