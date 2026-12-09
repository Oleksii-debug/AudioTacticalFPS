"""Verify archive control signals at the two real preflight entry points."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile, ZipExtFile, ZIP_STORED, ZIP_DEFLATED

import pytest
from carr_library.catalog.office_archive import FORMATS
from carr_library.ingest.batch_scan import scan_paths
from carr_library.ingest.scan_pages import scan_page

MEMBER = 'Матеріали/Čerešňa.txt'


def make_archive(suffix, compression):
    mime, required = FORMATS[suffix]
    out = BytesIO()
    with ZipFile(out, 'w', compression=compression) as z:
        for name in sorted(required):
            if name == 'mimetype':
                z.writestr(name, mime, compress_type=ZIP_STORED)
            else:
                z.writestr(name, b'<synthetic/>')
        z.writestr(MEMBER, ('Синтетичний ' + suffix).encode('utf-8'))
    return out.getvalue()


def fault(monkeypatch, signal):
    original = ZipExtFile.read
    error = signal('synthetic parser interruption')
    calls = []
    def interrupted(self, *args, **kwargs):
        if self.name == MEMBER:
            calls.append(self.name)
            raise error
        return original(self, *args, **kwargs)
    monkeypatch.setattr(ZipExtFile, 'read', interrupted)
    return error, calls


@pytest.mark.parametrize('suffix', tuple(FORMATS))
@pytest.mark.parametrize('compression', [ZIP_STORED, ZIP_DEFLATED])
@pytest.mark.parametrize('signal', [InterruptedError, TimeoutError])
@pytest.mark.parametrize('route', ['legacy', 'paged'])
def test_preflight_control_signal_and_retry(tmp_path, monkeypatch, suffix, compression, signal, route):
    root = tmp_path / 'Бібліотека Č'
    root.mkdir()
    before = root / '01-раніше.txt'; before.write_bytes(b'earlier source')
    target = root / ('02-Ґанок' + suffix); target.write_bytes(make_archive(suffix, compression))
    after = root / '03-після.txt'; after.write_bytes(b'later source')
    sources = (before, target, after)
    hashes = {str(p): sha256(p.read_bytes()).hexdigest() for p in sources}
    if route == 'paged':
        first = scan_page([root], file_budget=1)
        assert len(first.rows) == 1 and first.rows[0]['source'] == str(before)
        assert first.next_cursor is not None
        cursor = first.next_cursor
        def run():
            return scan_page([root], cursor=cursor, file_budget=3).rows
        expected = (target, after)
    else:
        def run():
            return scan_paths([root])
        expected = sources
    with monkeypatch.context() as patch:
        error, calls = fault(patch, signal)
        with pytest.raises(signal) as exc:
            run()
        assert exc.value is error and calls == [MEMBER]
    rows = run()
    assert [r['source'] for r in rows] == list(map(str, expected))
    assert all(r['state'] == 'queued' for r in rows)
    assert all(r['manifest']['sha256'] == hashes[r['source']] for r in rows)
    assert all(sha256(p.read_bytes()).hexdigest() == hashes[str(p)] for p in sources)


@pytest.mark.parametrize('suffix', tuple(FORMATS))
@pytest.mark.parametrize('route', ['legacy', 'paged'])
def test_bad_archive_rejected_without_discarding_healthy_neighbour(tmp_path, suffix, route):
    bad = tmp_path / ('01-bad' + suffix)
    bad.write_bytes(make_archive(suffix, ZIP_DEFLATED)[:-22])
    good = tmp_path / ('02-good' + suffix)
    good.write_bytes(make_archive(suffix, ZIP_DEFLATED))
    rows = scan_paths([tmp_path]) if route == 'legacy' else scan_page([tmp_path]).rows
    assert [r['state'] for r in rows] == ['rejected','queued']
    assert rows[1]['manifest']['sha256'] == sha256(good.read_bytes()).hexdigest()
