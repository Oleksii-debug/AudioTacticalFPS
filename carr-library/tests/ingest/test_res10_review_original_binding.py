"""Bind pending independent review to the original bytes at render admission."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import pytest
from carr_library.ingest import worker
from carr_library.ingest.retained_assets import RetainedAssets

RID = 'a' * 32
JOB = 'b' * 64


def pdf(width):
    from pypdf import PdfWriter
    out = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=width, height=120)
    writer.write(out)
    return out.getvalue()


@pytest.fixture
def pending(tmp_path):
    root = tmp_path / 'Бібліотека č'
    root.mkdir()
    originals = root / 'originals'
    originals.mkdir()
    data = pdf(120)
    digest = sha256(data).hexdigest()
    source = originals / (digest + '.pdf')
    source.write_bytes(data)
    record = dict(status='review_required', physical_index=1,
                  raw_text='Ґрунт, їжак, čerešňa',
                  provenance=dict(asset_sha256=digest, method='ocr'))
    with closing(sqlite3.connect(root / 'imports.sqlite')) as db:
        db.executescript('''
            CREATE TABLE job(id TEXT PRIMARY KEY, workspace TEXT, edition TEXT,
                             asset TEXT, state TEXT, config TEXT);
            CREATE TABLE checkpoint(job TEXT, ordinal INTEGER, payload TEXT, digest TEXT);
        ''')
        db.execute('INSERT INTO job VALUES(?,?,?,?,?,?)',
                   (JOB, 'library-one', 'edition-one', digest, 'quarantined', '{}'))
        payload = worker.canonical(record)
        db.execute('INSERT INTO checkpoint VALUES(?,?,?,?)',
                   (JOB, 1, payload, sha256(payload.encode('utf-8')).hexdigest()))
        db.commit()
    worker._store(root, RID, dict(version=1, request_id=RID, data_dir=str(root.resolve()),
        workspace='library-one', job=JOB, metadata={'edition_id': 'edition-one'},
        asset_sha256=digest), create=True)
    return root, source, data, record


@pytest.fixture
def renderer(monkeypatch):
    pytest.importorskip('pypdfium2')
    from carr_library.citations.pdf_review_attestation import render_fingerprint
    calls = []
    def render(data, physical, *, cancelled):
        calls.append((sha256(data).hexdigest(), physical))
        return render_fingerprint(data, physical)
    monkeypatch.setattr(worker, 'isolated_render_fingerprint', render)
    return calls


def test_exact_pdfium_render_binding(pending, renderer):
    root, source, data, record = pending
    result = worker._pending_review(root, 'library-one', RID)
    assert renderer == [(sha256(data).hexdigest(), 1)]
    assert result['asset_sha256'] == sha256(data).hexdigest()
    assert result['raw_sha256'] == sha256(record['raw_text'].encode('utf-8')).hexdigest()
    assert result['raw_text'] == record['raw_text']
    assert source.read_bytes() == data
    assert len(result['render_sha256']) == 64
    assert worker._pending_review(root, 'library-one', RID) == result


def test_replacement_after_resolve_never_reaches_renderer(pending, renderer, monkeypatch):
    root, source, data, _ = pending
    resolve = RetainedAssets.resolve
    other = pdf(140)
    assert sha256(other).digest() != sha256(data).digest()
    def replace(self, *args, **kwargs):
        path = resolve(self, *args, **kwargs)
        path.write_bytes(other)
        return path
    monkeypatch.setattr(RetainedAssets, 'resolve', replace)
    with pytest.raises(ValueError, match='retained PDF changed'):
        worker._pending_review(root, 'library-one', RID)
    assert not renderer
    assert source.read_bytes() == other
    source.write_bytes(data)
    monkeypatch.setattr(RetainedAssets, 'resolve', resolve)
    assert worker._pending_review(root, 'library-one', RID)['asset_sha256'] == sha256(data).hexdigest()


def test_cancel_after_resolve_stops_before_render(pending, renderer, monkeypatch):
    root, source, data, _ = pending
    resolve = RetainedAssets.resolve
    stopped = []
    def stop(self, *args, **kwargs):
        assert kwargs.get('cancelled') is not None
        path = resolve(self, *args, **kwargs)
        stopped.append(True)
        return path
    monkeypatch.setattr(RetainedAssets, 'resolve', stop)
    with pytest.raises(InterruptedError):
        worker._pending_review(root, 'library-one', RID, cancelled=lambda: bool(stopped))
    assert stopped and not renderer
    assert source.read_bytes() == data


@pytest.mark.parametrize('bad', ['list', 'null', 'provenance-list', 'boolean-index'])
def test_malformed_checkpoint_with_valid_digest_rejected(pending, renderer, bad):
    root, source, data, record = pending
    if bad == 'list':
        record = []
    elif bad == 'null':
        record = None
    elif bad == 'provenance-list':
        record['provenance'] = []
    else:
        record['physical_index'] = True
    payload = worker.canonical(record)
    with closing(sqlite3.connect(root / 'imports.sqlite')) as db:
        db.execute('UPDATE checkpoint SET payload=?, digest=?',
                   (payload, sha256(payload.encode('utf-8')).hexdigest()))
        db.commit()
    with pytest.raises(ValueError, match='No intact extracted PDF text'):
        worker._pending_review(root, 'library-one', RID)
    assert not renderer and source.read_bytes() == data


def test_wrong_workspace_never_renders(pending, renderer):
    root, source, data, _ = pending
    with pytest.raises(ValueError, match='another library'):
        worker._pending_review(root, 'library-two', RID)
    assert not renderer and source.read_bytes() == data


def test_many_review_snapshots_two_independent_libraries(tmp_path, renderer):
    """Real journal files and 256 PDF originals; no human OCR approval implied."""
    expected = []
    for index in range(2):
        workspace = f'library-{index}'
        root = tmp_path / f'Бібліотека {index} č'
        root.mkdir()
        originals = root / 'originals'
        originals.mkdir()
        with closing(sqlite3.connect(root / 'imports.sqlite')) as db:
            db.executescript('''
            PRAGMA foreign_keys=ON;
            CREATE TABLE job(id TEXT PRIMARY KEY, workspace TEXT NOT NULL,
              edition TEXT NOT NULL, asset TEXT NOT NULL, config TEXT NOT NULL,
              count INTEGER NOT NULL, expected_active TEXT, state TEXT NOT NULL,
              error TEXT);
            CREATE TABLE checkpoint(job TEXT NOT NULL REFERENCES job(id),
              ordinal INTEGER NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL,
              PRIMARY KEY(job,ordinal));
            ''')
            for i in range(128):
                rid = f'{i + 1:032x}'  # deliberately reused in other private library
                job = f'{i + 1:064x}'
                edition = f'edition-{i // 2}'
                data = pdf(120 + i + 128 * index)
                digest = sha256(data).hexdigest()
                path = originals / (digest + '.pdf')
                path.write_bytes(data)
                raw = f'Ґрунт, їжак, čerešňa — {index}/{i}'
                record = dict(status='review_required', physical_index=1,
                    raw_text=raw, provenance=dict(asset_sha256=digest, method='ocr'))
                payload = worker.canonical(record)
                db.execute('INSERT INTO job VALUES(?,?,?,?,?,?,?,?,?)', (job, workspace,
                    edition, digest, '{}', 1, None, 'quarantined', None))
                db.execute('INSERT INTO checkpoint VALUES(?,?,?,?)',
                    (job, 1, payload, sha256(payload.encode('utf-8')).hexdigest()))
                worker._store(root, rid, dict(version=1, request_id=rid,
                    data_dir=str(root.resolve()), workspace=workspace, job=job,
                    metadata={'edition_id': edition}, asset_sha256=digest), create=True)
                expected.append((root, workspace, rid, path, digest, raw))
            db.commit()
            assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
    assert len({row[4] for row in expected}) == 256
    results = []
    for root, workspace, rid, path, digest, raw in expected:
        result = worker._pending_review(root, workspace, rid)
        assert (result['workspace'], result['asset_sha256'], result['raw_text']) == (workspace, digest, raw)
        assert result['physical'] == 1
        assert result['raw_sha256'] == sha256(raw.encode('utf-8')).hexdigest()
        results.append(result)
    for result, (root, workspace, rid, path, digest, _) in zip(results, expected):
        assert worker._pending_review(root, workspace, rid) == result
        assert sha256(path.read_bytes()).hexdigest() == digest
        with pytest.raises(ValueError, match='another library'):
            worker._pending_review(root, 'library-other', rid)
    assert len(renderer) == 512
    assert len({result['checksum'] for result in results}) == 256
    for index in range(2):
        root = tmp_path / f'Бібліотека {index} č'
        assert len(list((root / 'import-requests').glob('*.json'))) == 128
        assert not list(root.rglob('*.tmp'))
