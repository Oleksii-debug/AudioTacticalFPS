"""Exercise real OCR admission when different Unicode labels share pixels.

Uses the retained synthetic Carlito TIFFs from the RES-10 raster experiment,
the existing pinned Tesseract models, and the actual isolated import worker.
No model output or independent review is fabricated. This is a publication
contract qualification, not an OCR accuracy or human review certificate.
"""
from contextlib import closing
import base64
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import struct
import time

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from carr_library.application import LibraryApp
from carr_library.extract.page_ocr import Config, config_dict
from carr_library.extract.pinned_tessdata import POLICY
from carr_library.ingest.worker import load_request


ARCHIVE_SHA256 = '7d1ceb2829064f50d49ebec3311d60d9e435c35514a7c104f65cc41c16c4c9aa'


def _sha(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def _source_pages(fixtures, directory):
    value = json.loads(fixtures.read_text(encoding='utf-8'))
    assert value['schema'] == 'res10-synthetic-raster-ambiguity/1'
    assert value['source_archive_sha256'] == ARCHIVE_SHA256
    assert len(value['items']) == 6
    directory.mkdir()
    pages = []
    for word in range(3):
        pair = []
        for apostrophe in range(2):
            item, = (item for item in value['items']
                     if item['word'] == word and item['apostrophe'] == apostrophe)
            data = base64.b64decode(item['tiff_base64'], validate=True)
            text = item['label'].encode('utf-8')
            assert sha256(data).hexdigest() == item['tiff_sha256']
            assert sha256(text).hexdigest() == item['label_sha256']
            truth = text.decode('utf-8').strip()
            assert ('\u2019', '\u02bc')[apostrophe] in truth
            with Image.open(BytesIO(data)) as original:
                with original.convert('RGB') as scan:
                    assert scan.size == (600, 250)
                    assert scan.getextrema() != ((255, 255),) * 3
                    raster = sha256(struct.pack('>II', *scan.size) + scan.tobytes()).hexdigest()
                    # The common heading gives PSM 3 a full line to segment;
                    # the retained word pixels below it remain unchanged.
                    with Image.new('RGB', (1400, 600), 'white') as page:
                        ImageDraw.Draw(page).text((40, 35), 'Ambiguous quote evidence',
                            font=ImageFont.load_default(size=64), fill='black')
                        page.paste(scan, (40, 160))
                        path = directory / f'Ревізія-{word}-{apostrophe}-č.pdf'
                        canvas = Canvas(str(path), pagesize=(336, 144), invariant=1)
                        canvas.setTitle(f'Synthetic edition {word}/{apostrophe}')
                        canvas.drawImage(ImageReader(page), 0, 0, 336, 144)
                        canvas.save()
            item = dict(path=str(path), word=word, apostrophe=apostrophe,
                        truth=truth, raster_sha256=raster,
                        asset_sha256=_sha(path))
            pair.append(item)
            pages.append(item)
        assert pair[0]['truth'] != pair[1]['truth']
        assert pair[0]['raster_sha256'] == pair[1]['raster_sha256']
        assert pair[0]['asset_sha256'] != pair[1]['asset_sha256']
    return pages


def qualify(fixtures, out, *, max_seconds=300):
    if type(max_seconds) is not int or not 1 <= max_seconds <= 900:
        raise ValueError('Choose a qualification deadline from 1 through 900 seconds.')
    deadline = time.monotonic() + max_seconds
    def cancelled():
        return time.monotonic() >= deadline
    out.mkdir(parents=True, exist_ok=False)
    pages = _source_pages(fixtures, out / 'originals')
    inputs = {Path(item['path']).name: item for item in pages}
    reports = []
    for number, languages in enumerate(('ukr+eng', 'eng+ukr'), 1):
        app = LibraryApp(out / f'Бібліотека-{number}-č')
        workspace = app.create_workspace(f'Ізольована бібліотека {number}')
        collections = tuple(app.create_collection(workspace, name)
                            for name in ('Неоднозначні скани', 'Контрольна колекція'))
        config = Config(languages=languages, dpi=300, timeout=60, model_policy=POLICY)
        plan = app.plan_import_batch(workspace, [out / 'originals'], config=config,
                                     collections=collections)
        batch = app.run_import_batch(workspace, plan['batch_id'], timeout=120, cancelled=cancelled)
        assert batch['counts']['quarantined'] == 6, batch
        assert batch['counts']['complete'] == batch['counts']['failed'] == 0
        assert batch['config'] == config_dict(config)
        records = []
        for row in batch['rows']:
            item = inputs[Path(row['source']).name]
            result = row['result']
            assert result['isolated'] is True and result['verified'] is False
            pending = app.pending_review(workspace, row['request_id'], cancelled=cancelled)
            assert pending['asset_sha256'] == item['asset_sha256']
            assert pending['raw_text'].strip()
            assert pending['raw_sha256'] == sha256(pending['raw_text'].encode('utf-8')).hexdigest()
            assert pending['physical'] == 1
            request = load_request(app.root, row['request_id'])
            assert request['config'] == config_dict(config)
            with closing(sqlite3.connect(app.root / 'imports.sqlite')) as db:
                payload, stored = db.execute('SELECT payload,digest FROM checkpoint WHERE job=?',
                                             (result['id'],)).fetchone()
            assert sha256(payload.encode('utf-8')).hexdigest() == stored
            checkpoint = json.loads(payload)
            assert checkpoint['raw_text'] == pending['raw_text']
            assert checkpoint['provenance']['ocr_text'] == pending['raw_text']
            assert checkpoint['provenance']['method'] == 'ocr_candidate'
            assert checkpoint['provenance']['ocr_model']['policy'] == POLICY
            assert checkpoint['printed_label_verified'] is False
            assert 'ocr_not_verified' in checkpoint['warnings']
            records.append({**item, 'request_id': row['request_id'],
                'job_id': result['id'], 'review': pending, 'checkpoint_sha256': stored})

        for word in range(3):
            first, second = sorted((item for item in records if item['word'] == word),
                                    key=lambda item: item['apostrophe'])
            assert first['review']['raw_text'] == second['review']['raw_text']
            assert first['review']['render_sha256'] == second['review']['render_sha256']
            assert first['review']['checksum'] != second['review']['checksum']
            try:
                app.confirm_import_review(workspace, second['request_id'], 'Synthetic fixture',
                    confirmed=True, expected_checksum=first['review']['checksum'], cancelled=cancelled)
            except ValueError as exc:
                assert 'displayed review changed' in str(exc)
            else:
                raise AssertionError('A different source review was accepted.')
        first = records[0]
        try:
            app.confirm_import_review(workspace, first['request_id'], 'Synthetic fixture',
                expected_checksum=first['review']['checksum'], cancelled=cancelled)
        except ValueError as exc:
            assert 'must be confirmed' in str(exc)
        else:
            raise AssertionError('An unconfirmed review was accepted.')
        reopened = LibraryApp(app.root)
        assert reopened.run_import_batch(workspace, plan['batch_id'], cancelled=cancelled)['rows'] == batch['rows']
        assert reopened.browse(workspace) == ()
        assert reopened.search(workspace, 'Ambiguous') == ()
        for collection in collections:
            assert reopened.browse(workspace, collection=collection) == ()
        with reopened.read(workspace) as db:
            for table in ('revision', 'page', 'catalog_edition', 'source_page_review'):
                assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 0
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
        for item in records:
            assert _sha(Path(item['path'])) == item['asset_sha256']
            assert _sha(reopened.assets.resolve(item['asset_sha256'])) == item['asset_sha256']
            assert reopened.pending_review(workspace, item['request_id'], cancelled=cancelled) == item['review']
        reports.append(dict(library=number, languages=languages, collections=len(collections),
                            quarantined=len(records), published=0, records=records))
    report = dict(verdict='PASS', scope='NATIVE_AMBIGUOUS_OCR_PUBLICATION_CONTRACT',
                  archive_sha256=ARCHIVE_SHA256, originals=len(pages),
                  fixture_sha256=_sha(fixtures),
                  isolated_worker_imports=12, languages=['ukr+eng', 'eng+ukr'],
                  independent_review='NOT_RUN: ambiguous pixels cannot establish exact Unicode',
                  ocr_accuracy='NOT_QUALIFIED: identical rasters have differing ground truth',
                  libraries=reports)
    (out / 'qualification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                                            encoding='utf-8')
    return report


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixtures', type=Path,
                        default=Path(__file__).with_name('raster_ambiguity_fixtures.json'))
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--max-seconds', type=int, default=300)
    args = parser.parse_args()
    result = qualify(args.fixtures, args.out, max_seconds=args.max_seconds)
    print(json.dumps({key: value for key, value in result.items() if key != 'libraries'},
                     ensure_ascii=False, sort_keys=True))
