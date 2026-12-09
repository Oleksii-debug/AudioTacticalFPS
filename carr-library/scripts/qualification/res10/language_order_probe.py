"""Independent local native OCR qualification; synthetic text, no text repair."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse, json, os, subprocess, time, unicodedata
from PIL import Image, ImageDraw, ImageFont, ImageFilter

SAMPLES = {
    'ukr': 'Ґрунт, ґудзик, Ґанок і ґрати.\nЇжак, єдність, Київ, п’ять.\nГарний город, гілка, горіх.',
    'eng': 'The library retains original text.\nRead page 12 and verify the source.\nResearch notes remain separate.',
    'slk': 'Knižnica: ľalia, šťastie, čučoriedka.\nĽudovít číta, kôň, mäkký, dĺžka.\nVráť sa k pôvodnému textu.',
    'mixed1': 'Ґанок і ґрунт, гілка, їжак.\nEnglish research: original text.\nKnižnica: ľalia, šťastie, čučoriedka.',
    'mixed2': 'Kôň, mäkký, dĺžka. Read page 12.\nЄдність, ґудзик, Ганна, Ґедзь.\nOriginal text. Čítanie, Київ, п’ять.',
    'mixed3': 'Original source: Київ, ľalia, ґрунт.\nҐалаґан, Галина; čítanie, source.\nText: їжак, šťastie, ґанок, page 8.',
}
GLYPHS = 'ҐґЇїЄєІіЙйľĽĺĹšťŠŤčČôÔäÄ'
FONTS = ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
         '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf',
         '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
         '/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def normalize(text):
    return ' '.join(unicodedata.normalize('NFC', text).split())


def compare(expected, actual):
    a,b=normalize(expected),normalize(actual)
    d=[[0]*(len(b)+1) for _ in range(len(a)+1)]
    for i in range(len(a)+1): d[i][0]=i
    for j in range(len(b)+1): d[0][j]=j
    for i,x in enumerate(a,1):
        for j,y in enumerate(b,1):
            d[i][j]=min(d[i-1][j]+1,d[i][j-1]+1,d[i-1][j-1]+(x!=y))
    expected_counts={x:a.count(x) for x in GLYPHS}
    matches=dict.fromkeys(GLYPHS,0); false=dict.fromkeys(GLYPHS,0)
    i,j=len(a),len(b)
    while i or j:
        x=a[i-1] if i else None; y=b[j-1] if j else None
        if i and j and d[i][j]==d[i-1][j-1]+(x!=y):
            if y in matches: (matches if x==y else false)[y]+=1
            i-=1; j-=1
        elif i and d[i][j]==d[i-1][j]+1: i-=1
        else:
            if y in false: false[y]+=1
            j-=1
    return {'characters':len(a),'edits':d[-1][-1],'expected':expected_counts,'matched':matches,'false':false}


def fixtures(root, fonts):
    for label, text in SAMPLES.items():
        for f in fonts:
            for variant in ('clean','blur','low_resolution'):
                size=38 if variant!='low_resolution' else 22
                font=ImageFont.truetype(str(f),size)
                lines=text.splitlines()
                w=int(max(font.getlength(x) for x in lines))+80
                h=(size+20)*len(lines)+80
                im=Image.new('L',(w,h),255 if variant=='clean' else 225)
                draw=ImageDraw.Draw(im)
                for i,line in enumerate(lines): draw.text((40,30+i*(size+20)),line,font=font,fill=0 if variant=='clean' else 65)
                if variant=='blur':
                    blurred=im.filter(ImageFilter.GaussianBlur(1.0)); im.close(); im=blurred
                p=root/f'{label}-{f.stem}-{variant}.png'
                im.save(p,dpi=(300,300) if variant!='low_resolution' else (150,150)); im.close()
                yield label,text,f.name,variant,p,digest(p)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tessdata',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--font',type=Path,action='append')
    args=parser.parse_args(); start=time.monotonic()
    fonts=tuple(args.font or map(Path,FONTS)); assert len(fonts)==4 and len({f.name for f in fonts})==4
    models={l:args.tessdata/f'{l}.traineddata' for l in ('ukr','eng','slk')}
    hashes={l:digest(p) for l,p in models.items()}
    assert compare('ҐґГг','ҐґГг')['matched']['ґ']==1
    assert compare('Гг','Ґґ')['false']['Ґ']==1
    assert compare('Ї','')['matched']['Ї']==0
    orders=['+'.join(x) for x in permutations(models)]
    def run(job):
        (label,expected,font,variant,path,source_hash),langs=job
        command=['tesseract',str(path),'stdout','--tessdata-dir',str(args.tessdata),'-l',langs,'--oem','1','--psm','6']
        t=time.monotonic()
        p=subprocess.run(command,capture_output=True,encoding='utf-8',timeout=30,env={**os.environ,'OMP_THREAD_LIMIT':'1'})
        if p.returncode!=0 or digest(path)!=source_hash: raise RuntimeError(f'{label}: OCR failure or changed fixture: {p.stderr}')
        return {'label':label,'language_order':langs,'font':font,'variant':variant,'image_sha256':source_hash,'expected_raw':expected,'recognized_raw':p.stdout,'returncode':p.returncode,'seconds':round(time.monotonic()-t,4),**compare(expected,p.stdout)}
    with TemporaryDirectory(prefix='res10-language-order-') as tmp:
        inputs=list(fixtures(Path(tmp),fonts)); assert len(inputs)==72
        jobs=[(item,lang) for item in inputs for lang in (orders if item[0].startswith('mixed') else [item[0]])]
        with ThreadPoolExecutor(max_workers=4) as pool: rows=list(pool.map(run,jobs))
        assert len(rows)==252 and len({(r['label'],r['font'],r['variant'],r['language_order']) for r in rows})==252
        for item in inputs:
            assert all(r['image_sha256']==item[-1] for r in rows if (r['label'],r['font'],r['variant'])==(item[0],item[2],item[3]))
    assert hashes=={l:digest(p) for l,p in models.items()}
    summary={}
    for lang in [*models,*orders]:
        selected=[r for r in rows if r['language_order']==lang]
        char=sum(r['characters'] for r in selected); edits=sum(r['edits'] for r in selected)
        glyphs={x:{k:sum(r[k][x] for r in selected) for k in ('expected','matched','false')} for x in GLYPHS}
        summary[lang]={'runs':len(selected),'exact':sum(r['edits']==0 for r in selected),'cer_percent':round(100*edits/char,3),'glyphs':glyphs,'variant_cer_percent':{v:round(100*sum(r['edits'] for r in selected if r['variant']==v)/sum(r['characters'] for r in selected if r['variant']==v),3) for v in ('clean','blur','low_resolution')}}
    report={'scope':'native Tesseract only; no product integration or manual review; installed model identity recorded, not publisher provenance','version':subprocess.check_output(['tesseract','--version'],text=True).splitlines()[0],'model_sha256':hashes,'font_sha256':{f.name:digest(f) for f in fonts},'runs':len(rows),'elapsed_seconds':round(time.monotonic()-start,3),'execution':'PASS','summary':summary,'cases':rows}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='cases'},ensure_ascii=False,indent=2))

if __name__=='__main__': main()
