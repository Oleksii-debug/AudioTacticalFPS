"""Measure missing Slovak letters and potential false positives on actual native OCR."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import json, os, subprocess, time, unicodedata
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from language_order_probe import FONTS, compare, digest

TEXTS={
 'positive-l':'Ĺ ĺ Ĺ ĺ; dĺžka, stĺp, vĺča, tĺcť.',
 'positive-r':'Ŕ ŕ Ŕ ŕ; vŕba, tŕň, kŕdeľ, kŕč.',
 'negative-l':'L l Ľ ľ; list, ľalia, líška, leží.',
 'negative-r':'R r Ř ř; rieka, ruka, ríša, režim.',
 'all':'Á Ä Č Ď É Í Ĺ Ľ Ň Ó Ô Ŕ Š Ť Ú Ý Ž á ä č ď é í ĺ ľ ň ó ô ŕ š ť ú ý ž.',
}
TARGETS='ĺĹŕŔ'
ROOT=Path('/usr/share/tesseract-ocr/5/tessdata')
OUT=Path(__file__).parent
MODELS=('slk','slk+ces','slk+Latin')

def check_model(p):
    with TemporaryDirectory() as tmp:
        out=Path(tmp)/'model.lstm-unicharset'
        proc=subprocess.run(['combine_tessdata','-e',str(p),str(out)],capture_output=True,timeout=30)
        if proc.returncode or not out.is_file():
            return {'name':p.stem,'sha256':digest(p),'status':'unavailable','returncode':proc.returncode}
        raw=out.read_text(encoding='utf-8').splitlines()
        if int(raw[0])!=len(raw)-1: raise RuntimeError(f'alphabet count mismatch {p}')
        symbols={unicodedata.normalize('NFC',x.split(' ',1)[0]) for x in raw[1:]}
        return {'name':p.stem,'sha256':digest(p),'status':'PASS','count':len(raw)-1,'target_membership':{x:x in symbols for x in TARGETS}}

def run():
    start=time.monotonic()
    model_paths=sorted(ROOT.glob('*.traineddata'))
    with ThreadPoolExecutor(max_workers=4) as ex: census=list(ex.map(check_model,model_paths))
    if len(census)!=len(model_paths): raise RuntimeError('incomplete census')
    fixtures=[]
    with TemporaryDirectory() as tmp:
        for label,text in TEXTS.items():
            for font_path in map(Path,FONTS):
                for variant in ('clean','blur','low_resolution'):
                    sz=38 if variant!='low_resolution' else 22
                    f=ImageFont.truetype(str(font_path),sz)
                    p=Path(tmp)/f'{label}-{font_path.stem}-{variant}.png'
                    with Image.new('L',(int(f.getlength(text))+80,sz+80),255 if variant=='clean' else 225) as im:
                        ImageDraw.Draw(im).text((40,30),text,font=f,fill=0 if variant=='clean' else 65)
                        if variant=='blur':
                            with im.filter(ImageFilter.GaussianBlur(1)) as b: b.save(p,dpi=(300,300))
                        else: im.save(p,dpi=(300,300) if variant!='low_resolution' else (150,150))
                    fixtures.append((label,text,font_path.name,variant,p,digest(p)))
        def native(job):
            (label,text,font,variant,p,expected_hash),lang=job
            a=subprocess.run(['tesseract',str(p),'stdout','--tessdata-dir',str(ROOT),'-l',lang,'--oem','1','--psm','7'],capture_output=True,encoding='utf-8',timeout=30,env={**os.environ,'OMP_THREAD_LIMIT':'1'})
            if a.returncode or digest(p)!=expected_hash: raise RuntimeError(f'Native fail: {a.stderr}')
            # Extend the same aligned metrics by counting target matches directly
            # from a second edit-distance backtrace (rather than character totals).
            from language_order_probe import normalize
            x,y=normalize(text),normalize(a.stdout)
            dp=[[0]*(len(y)+1) for _ in range(len(x)+1)]
            for i in range(len(x)+1):dp[i][0]=i
            for j in range(len(y)+1):dp[0][j]=j
            for i,c in enumerate(x,1):
                for j,d in enumerate(y,1):dp[i][j]=min(dp[i-1][j]+1,dp[i][j-1]+1,dp[i-1][j-1]+(c!=d))
            matched=dict.fromkeys(TARGETS,0); false=dict.fromkeys(TARGETS,0)
            i,j=len(x),len(y)
            while i or j:
                c=x[i-1] if i else None; d=y[j-1] if j else None
                if i and j and dp[i][j]==dp[i-1][j-1]+(c!=d):
                    if d in matched:(matched if c==d else false)[d]+=1
                    i-=1;j-=1
                elif i and dp[i][j]==dp[i-1][j]+1:i-=1
                else:
                    if d in false:false[d]+=1
                    j-=1
            return {'label':label,'font':font,'variant':variant,'language':lang,'image_sha256':expected_hash,'expected_raw':text,'recognized_raw':a.stdout,'returncode':a.returncode,'edits':dp[-1][-1],'characters':len(x),'expected':{g:x.count(g) for g in TARGETS},'matched':matched,'false':false}
        with ThreadPoolExecutor(max_workers=4) as ex: rows=list(ex.map(native,[(f,m) for f in fixtures for m in MODELS]))
    assert len(rows)==180 and len({(r['label'],r['font'],r['variant'],r['language']) for r in rows})==180
    summary={m:{'runs':sum(r['language']==m for r in rows),'glyphs':{g:{k:sum(r[k][g] for r in rows if r['language']==m) for k in ('expected','matched','false')} for g in TARGETS}} for m in MODELS}
    report={'scope':'synthetic native line OCR; not a product test','execution':'PASS','version':subprocess.check_output(['tesseract','--version'],text=True).splitlines()[0],'census_files':len(census),'census_lstm':sum(r['status']=='PASS' for r in census),'models_with_targets':{g:[r['name'] for r in census if r.get('target_membership',{}).get(g)] for g in TARGETS},'census':census,'runs':len(rows),'summary':summary,'cases':rows,'elapsed_seconds':round(time.monotonic()-start,3)}
    (OUT/'slovak-glyph-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('cases','census')},ensure_ascii=False,indent=2))
if __name__=='__main__':run()
