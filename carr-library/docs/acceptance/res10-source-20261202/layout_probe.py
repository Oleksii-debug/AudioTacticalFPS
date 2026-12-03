"""Native synthetic OCR layout probe. Not product importer or human quality gate."""
from contextlib import closing
from hashlib import sha256
from itertools import permutations
from pathlib import Path
import csv, io, json, os, shutil, subprocess, unicodedata, time
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
import pypdfium2 as pdfium
from carr_library.extract.pinned_tessdata import MODELS, stage_pinned_models

root=Path(__file__).parent/'layout'; root.mkdir(exist_ok=True)
exe=shutil.which('tesseract'); report=subprocess.check_output([exe,'--list-langs'],text=True)
fontroot=Path('/usr/share/fonts/truetype/noto')
font=ImageFont.truetype(str(fontroot/'NotoSerif-Regular.ttf'),32)
small=ImageFont.truetype(str(fontroot/'NotoSans-Regular.ttf'),26)
lines=[('Ґрунт, ґанок, їжак, єдність.', 'Ľudovít číta: žltý kôň, vŕba.'),('Джерело збережено. Сторінка 12.', 'Prameň ostáva: strana 12.'),('Original quotation, page 17.', 'The source is unchanged.')]
def norm(s): return ' '.join(unicodedata.normalize('NFC',s).split())
def distance(a,b):
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        prev,row=row,[i]
        for j,y in enumerate(b,1): row.append(min(row[-1]+1,prev[j]+1,prev[j-1]+(x!=y)))
    return row[-1]
results=[]
for layout in ('columns','table'):
    w,h=1800,1200;dpi=200; im=Image.new('RGB',(w,h),'white'); d=ImageDraw.Draw(im)
    cells=[]
    if layout=='columns':
        for col in range(2):
            for i in range(9):
                x=90+col*900; y=90+i*105; val=lines[i%3][col];d.text((x,y),val,font=font,fill='black');cells.append((x-10,y-10,x+760,y+75,val))
    else:
        d.rectangle((60,65,1740,1120),outline='black',width=3);d.line((900,65,900,1120),fill='black',width=3)
        for i in range(9):
            y=80+i*115; d.line((60,y+100,1740,y+100),fill='gray',width=2)
            for col in range(2):
                x=90+col*840;val=lines[i%3][col];d.text((x,y+20),val,font=small,fill='black');cells.append((x-10,y,x+750,y+95,val))
        im=im.filter(ImageFilter.GaussianBlur(.7))
    pdf=root/f'Ґанок – Ľudovít {layout}.pdf'; c=Canvas(str(pdf),pagesize=(w*72/dpi,h*72/dpi));c.drawImage(ImageReader(im),0,0,w*72/dpi,h*72/dpi);c.showPage();c.drawString(40,40,'Native text control page.');c.save();original=sha256(pdf.read_bytes()).hexdigest()
    with closing(pdfium.PdfDocument(pdf)) as doc:
        assert len(doc)==2
        with closing(doc[0]) as p, closing(p.render(scale=dpi/72)) as bitmap:raster=bitmap.to_pil().convert('RGB')
        with closing(doc[1]) as p, closing(p.get_textpage()) as txt:assert 'Native text control page.' in txt.get_text_range()
    inp=root/f'{layout}.png';raster.save(inp,dpi=(dpi,dpi));pixel_hash=sha256(raster.tobytes()).hexdigest()
    for order in ['+'.join(p) for p in permutations(MODELS)]:
        stage=root/f'{layout}-{order}-models';start=time.monotonic()
        def remaining():
            v=60-(time.monotonic()-start)
            if v<=0:raise TimeoutError('probe deadline')
            return v
        args,receipt=stage_pinned_models(report,order,stage,remaining)
        out=root/f'{layout}-{order}';cmd=[exe,str(inp),str(out),'-l',order,'--dpi',str(dpi),'--psm','3',*args,'-c','tessedit_create_txt=1','-c','tessedit_create_tsv=1']
        proc=subprocess.run(cmd,capture_output=True,timeout=remaining(),env=dict(os.environ,OMP_THREAD_LIMIT='1'));assert proc.returncode==0,proc.stderr
        words=[r for r in csv.DictReader(io.StringIO(out.with_suffix('.tsv').read_text(encoding='utf8')),delimiter='\t') if r['level']=='5' and r['text'].strip()]
        assert words
        boxes=[]
        for row in words:
            x,y,bw,bh=(int(row[k]) for k in ('left','top','width','height'));assert 0<=x<x+bw<=raster.width and 0<=y<y+bh<=raster.height;boxes.append((x,y,bw,bh,row['text']))
        assigned=set(); errors=0; chars=0; cell_results=[]
        for x1,y1,x2,y2,truth in cells:
            selected=[(i,b) for i,b in enumerate(boxes) if x1<=b[0]+b[2]/2<x2 and y1<=b[1]+b[3]/2<y2]
            assert not assigned.intersection(i for i,b in selected);assigned.update(i for i,b in selected)
            recognized=norm(' '.join(b[4] for i,b in sorted(selected,key=lambda p:p[1][0])))
            n=distance(norm(truth),recognized);errors+=n;chars+=len(norm(truth));cell_results.append(dict(truth=truth,recognized=recognized,errors=n))
        # Report geometry-aligned cell CER separately from global read order.
        extra=len(words)-len(assigned)
        truth_order=norm(' '.join(c[4] for c in cells));raw=norm(out.with_suffix('.txt').read_text(encoding='utf8'));order_edits=distance(truth_order,raw)
        assert sha256(pdf.read_bytes()).hexdigest()==original and sha256(raster.tobytes()).hexdigest()==pixel_hash
        results.append(dict(layout=layout,order=order,chars=chars,cell_edits=errors,order_edits=order_edits,order_chars=len(truth_order),words=len(words),unassigned_words=extra,cells=cell_results,source_sha256=original,pixel_sha256=pixel_hash,command=cmd,model_receipt=receipt,elapsed=time.monotonic()-start))
        print(layout,order,'cell',errors,chars,'reading order',order_edits,len(truth_order),'words',len(words),'unassigned',extra,flush=True);shutil.rmtree(stage)
(root.parent/'layout-results.json').write_text(json.dumps(dict(source_sha='974f2e9c3dd50d3301775b4e532fe6fd0fbbc07c',engine=subprocess.check_output([exe,'--version'],text=True).splitlines()[0],engine_sha256=sha256(Path(exe).read_bytes()).hexdigest(),cases=results,scope='native engine PSM3, coordinate-based synthetic cells, not importer or manual quality acceptance'),ensure_ascii=False,indent=2),encoding='utf8')
print('PASS: 12 native runs with intact PDF and bounded word boxes; quality values reported, no threshold imposed.')
