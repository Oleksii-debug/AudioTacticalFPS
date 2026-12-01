"""Native multilingual OCR and mixed-layer quarantine, via actual V5 worker."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import unicodedata

import pytest
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from carr_library.application import LibraryApp
from carr_library.extract.page_ocr import Config
from carr_library.ingest.worker import load_request

RASTER = ('Rastermarker source evidence.',
          'Ґанок, ґрунт, їжак, єдність, п’ять.',
          'Čučoriedka, ľad, kôň, mäkký, dĺžka, žltý.')
HEADER = 'Nativemarker original heading.'

def norm(s):
    return ' '.join(unicodedata.normalize('NFC', s).split())

def distance(a,b):
    prior=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        row=[i]
        for j,y in enumerate(b,1):
            row.append(min(row[-1]+1,prior[j]+1,prior[j-1]+(x!=y)))
        prior=row
    return prior[-1]

def make_pdf(path, mixed, degraded):
    im=Image.new('RGB',(1400,420),'white')
    font=ImageFont.truetype('DejaVuSans.ttf',52 if not degraded else 39)
    draw=ImageDraw.Draw(im)
    for i,line in enumerate(RASTER):
        draw.text((40,32+i*100),line,font=font,fill='black')
    if degraded:im=im.filter(ImageFilter.GaussianBlur(radius=.75))
    c=Canvas(str(path),pagesize=(612,792),invariant=1)
    if mixed:c.drawString(55,740,HEADER)
    c.drawImage(ImageReader(im),50,460,500,150)
    c.showPage()
    c.save()

@pytest.mark.parametrize('languages',['ukr+eng+slk','eng+ukr+slk','slk+ukr+eng'])
@pytest.mark.parametrize('mixed',[False,True])
@pytest.mark.parametrize('degraded',[False,True])
def test_multilingual_real_worker_quarantines_exact_layer_evidence(tmp_path,languages,mixed,degraded):
    source=tmp_path/'Ревізія Č.pdf'
    make_pdf(source,mixed,degraded)
    original=source.read_bytes()
    digest=sha256(original).hexdigest()
    app=LibraryApp(tmp_path/'Бібліотека')
    ws=app.create_workspace('Source scope')
    other=app.create_workspace('Other scope')
    config=Config(languages=languages,dpi=300,timeout=60)
    result=app.import_file(ws,source,config=config)
    assert result['state']=='quarantined',result
    assert result['isolated'] is True and result['completed']==1
    assert app.browse(ws)==() and app.search(ws,'Rastermarker')==()
    request=load_request(app.root,result['request_id'])
    assert request['asset_sha256']==digest
    with sqlite3.connect(app.root/'imports.sqlite') as db:
        raw, checkpoint_digest=db.execute('SELECT payload,digest FROM checkpoint WHERE job=? AND ordinal=1',(result['id'],)).fetchone()
    assert sha256(raw.encode('utf-8')).hexdigest()==checkpoint_digest
    page=json.loads(raw)
    prov=page['provenance']
    assert page['physical_index']==1 and page['status']=='review_required'
    assert prov['asset_sha256']==digest
    assert prov['config']['languages']==languages
    assert prov['method']=='ocr_candidate' and prov['ocr_text'].strip()
    assert 'Rastermarker'.casefold() in prov['ocr_text'].casefold()
    assert prov['ocr_tsv'].startswith('level\tpage_num\t')
    assert prov['ocr_coordinate_frame']=='source_render_pixels_top_left'
    if mixed:
        assert HEADER in prov['native_text'] and HEADER in page['raw_text']
        assert 'Rastermarker' not in prov['native_text']
        assert 'mixed_native_and_image' in page['warnings']
        assert page['raw_text']==prov['native_text']
    else:
        assert not prov['native_text'].strip()
        assert page['raw_text']==prov['ocr_text']
    pending=app.pending_review(ws,result['request_id'])
    assert pending['physical']==1 and pending['asset_sha256']==digest
    assert pending['checkpoint_sha256']==checkpoint_digest
    assert pending['raw_sha256']==sha256(page['raw_text'].encode('utf-8')).hexdigest()
    assert pending['raw_text']==page['raw_text']
    assert len(pending['render_sha256'])==64
    with pytest.raises(ValueError,match='another library'):
        app.pending_review(other,result['request_id'])
    with pytest.raises(ValueError,match='must be confirmed'):
        app.confirm_import_review(ws,result['request_id'],'Synthetic reviewer',expected_checksum=pending['checksum'])
    assert app.browse(ws)==()
    assert app.assets.resolve(digest).read_bytes()==original and source.read_bytes()==original
    expected=norm(('\n'.join((HEADER,*RASTER))) if mixed else '\n'.join(RASTER))
    recognized=norm(prov['ocr_text'])
    report=os.getenv('RES10_DIAGNOSTIC_REPORT')
    if report:
        record=dict(languages=languages,mixed=mixed,degraded=degraded,chars=len(expected),
                    errors=distance(expected,recognized),expected=expected,recognized=recognized,
                    ocr_engine=prov['ocr_engine'],blocks=len(page['blocks']),
                    warnings=page['warnings'],state=result['state'],original_sha256=digest)
        with Path(report).open('a',encoding='utf-8') as out:
            out.write(json.dumps(record,ensure_ascii=False)+'\n')
