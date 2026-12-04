"""Independent synthetic Tesseract glyph qualification, no repair or application build."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import json, os, subprocess, unicodedata as ud
from PIL import Image, ImageDraw, ImageFont
BASE=Path(__file__).parent
MODELS=('ukr','Cyrillic','ukr+Cyrillic','Cyrillic+ukr')
ROOT=Path('/usr/share/tesseract-ocr/5/tessdata')
FONTS=('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf','/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf')
TEXTS={'positive-1':'Ґанок і ґанок. Ґрунт та ґрунт.\nЇжак і єнот, Іван та Київ.', 'positive-2':'Ґедзь, ґудзик, Ґалаґан.\nҐрати і ґніт, ґава та ґуля.', 'negative-1':'Ганна, гарний город, гілка.\nГори, горіхи, Григорій, глечик.', 'negative-2':'Їжак, Іван, єдність, Єва.\nГриць, горобець, гарбуз, гриби.'}
TARGET='Ґґ'
def normalize(s):return ' '.join(ud.normalize('NFC',s).split())
def metrics(expected, actual):
    a,b=normalize(expected),normalize(actual); d=[[0]*(len(b)+1) for _ in range(len(a)+1)]
    for i in range(len(a)+1):d[i][0]=i
    for j in range(len(b)+1):d[0][j]=j
    for i,x in enumerate(a,1):
        for j,y in enumerate(b,1):d[i][j]=min(d[i-1][j]+1,d[i][j-1]+1,d[i-1][j-1]+(x!=y))
    m=dict.fromkeys(TARGET,0);fp=dict.fromkeys(TARGET,0);i,j=len(a),len(b)
    while i or j:
        x=a[i-1] if i else None;y=b[j-1] if j else None
        if i and j and d[i][j]==d[i-1][j-1]+(x!=y):
            if y in TARGET:(m if x==y else fp)[y]+=1
            i-=1;j-=1
        elif i and d[i][j]==d[i-1][j]+1:i-=1
        else:
            if y in TARGET:fp[y]+=1
            j-=1
    return {'characters':len(a),'edits':d[-1][-1],'expected':{g:a.count(g) for g in TARGET},'matched':m,'false':fp}
assert metrics('Ґґ','Ґґ')['matched']=={'Ґ':1,'ґ':1}
assert metrics('Гг','Ґґ')['false']=={'Ґ':1,'ґ':1}
assert metrics('Ґґ','Гг')['matched']=={'Ґ':0,'ґ':0}
def digest(p):return sha256(p.read_bytes()).hexdigest()
model_hashes={m:digest(ROOT/f'{m}.traineddata') for m in ('ukr','Cyrillic')}
with TemporaryDirectory() as td:
    fixtures=[]
    for label,text in TEXTS.items():
        for fontpath in FONTS:
            font=ImageFont.truetype(fontpath,42); lines=text.splitlines(); p=Path(td)/f'{label}-{Path(fontpath).stem}.png'
            with Image.new('L',(int(max(font.getlength(l) for l in lines))+100,200),255) as im:
                draw=ImageDraw.Draw(im)
                for i,line in enumerate(lines):draw.text((50,25+i*65),line,font=font,fill=0)
                im.save(p,dpi=(300,300))
            fixtures.append((label,text,Path(fontpath).name,p,digest(p)))
    def run(job):
        (label,expected,font,p,hash_),lang=job
        command=['tesseract',str(p),'stdout','--tessdata-dir',str(ROOT),'-l',lang,'--oem','1','--psm','6']
        result=subprocess.run(command,capture_output=True,encoding='utf-8',timeout=30,env={**os.environ,'OMP_THREAD_LIMIT':'1'})
        assert result.returncode==0 and digest(p)==hash_,result.stderr
        return {'label':label,'font':font,'language':lang,'input_sha256':hash_,'expected_raw':expected,'recognized_raw':result.stdout,'exit':result.returncode,**metrics(expected,result.stdout)}
    with ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(run,[(f,m) for f in fixtures for m in MODELS]))
assert len(rows)==32 and len({(r['label'],r['font'],r['language']) for r in rows})==32
assert model_hashes=={m:digest(ROOT/f'{m}.traineddata') for m in model_hashes}
summary={}
for lang in MODELS:
    cases=[r for r in rows if r['language']==lang]
    summary[lang]={'runs':len(cases),'exact':sum(r['edits']==0 for r in cases),'expected':sum(sum(r['expected'].values()) for r in cases),'matched':sum(sum(r['matched'].values()) for r in cases),'false':sum(sum(r['false'].values()) for r in cases),'cer_percent':round(100*sum(r['edits'] for r in cases)/sum(r['characters'] for r in cases),3)}
report={'scope':'native synthetic OCR, not product integration or human review','version':subprocess.check_output(['tesseract','--version'],text=True).splitlines()[0],'model_sha256':model_hashes,'font_sha256':{Path(p).name:digest(Path(p)) for p in FONTS},'summary':summary,'cases':rows}
(BASE/'ghe_probe.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary,ensure_ascii=False,indent=2))
