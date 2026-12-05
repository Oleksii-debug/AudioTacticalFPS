"""Independent synthetic page qualification. Never installs or registers models."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import unicodedata
from PIL import Image, ImageDraw, ImageFilter, ImageFont

TARGET = {'ukr': 'Ґґ', 'slk': 'ĹĺŔŕ'}
PAGES = {
    'ukr': [('Ґринджоли стоять біля сараю.', 'Ганна і Григорій оглядають город.', 'У зошиті записано ґатунок зерна.', 'ҐАЛУН, ҐАРД І ҐУҐЛЯ — назви.', 'Джерело: том 7, сторінка 38.'),
            ('На дорозі лежить дзиґа; поруч гілка.', 'ҐРУНТОЗНАВСТВО: дослід на полі.', 'ГЕОЛОГІЯ: каміння, глина, граніт.', 'Майстер ґаптує візерунок на тканині.', "Її ім'я є в реєстрі; цитату звірено.")],
    'slk': [('Dĺžnik splatil pôžičku včas.', 'Mladý vlk prebehol cez cestu.', 'Ĺ je veľké písmeno; ĺ je malé.', 'Ŕ je veľké písmeno; ŕ je malé.', 'Prameň: zväzok 7, strana 38.'),
            ('VŔTANIE otvoru do dreva a kovu.', 'STĹPIK v tabuľke má presnú šírku.', 'Vŕzgajúce dvere prebudili dieťa.', 'Pĺzne aj zviera, ktoré žije v lese.', 'Rýchly čitateľ overil názov a zdroj.')],
}
FONTS = ('Liberation Mono', 'DejaVu Sans Mono')
CONDITIONS = ('clean', 'blur', 'half')
PSMS = (3, 6)


def focus_lines():
    words = ('ҐАЗДА', 'ҐЕРДАН', 'ҐВИНТ', 'ҐУНЯ', 'ҐЛЕЙ', 'ҐАБЛІ', 'ҐНОТ', 'ҐУЗЬ')
    templates = ('{} — новий запис.', 'Код {} у переліку.', 'Підпис: {} / 2026.', 'Архів містить напис {}.')
    result = []
    for word in words:
        for form in (word, word.capitalize()):
            for template in templates:
                p = template.format(form)
                result.extend((p, p.replace('Ґ', 'Г', 1)))
    if len(set(result)) != len(result):
        raise ValueError('duplicate focus rows')
    return result


def norm(s):
    return ' '.join(unicodedata.normalize('NFC', s).split())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def score(expected, observed, glyphs):
    """Independent exact edit-distance oracle; diagonal-first ties."""
    a, b = norm(expected), norm(observed)
    n, m = len(a), len(b)
    dp = [list(range(m+1))] + [[i]+[0]*m for i in range(1,n+1)]
    for i in range(1,n+1):
        for j in range(1,m+1):
            dp[i][j] = min(dp[i-1][j]+1, dp[i][j-1]+1, dp[i-1][j-1]+(a[i-1]!=b[j-1]))
    counts = {g: {'expected': a.count(g), 'correct': 0, 'false': 0} for g in glyphs}
    i,j = n,m
    while i or j:
        if i and j and dp[i][j] == dp[i-1][j-1]+(a[i-1]!=b[j-1]):
            if b[j-1] in counts:
                counts[b[j-1]]['correct' if a[i-1]==b[j-1] else 'false'] += 1
            i-=1; j-=1
        elif i and dp[i][j] == dp[i-1][j]+1:
            i-=1
        else:
            if b[j-1] in counts:
                counts[b[j-1]]['false']+=1
            j-=1
    if any(v['correct']+v['false']!=b.count(g) for g,v in counts.items()):
        raise ValueError('glyph accounting mismatch')
    return {'characters':n,'edits':dp[n][m],'glyphs':counts}


def summarize(rows, glyphs):
    chars=sum(r['characters'] for r in rows)
    edits=sum(r['edits'] for r in rows)
    if not chars:
        raise ValueError('empty evaluation')
    return dict(recognitions=len(rows), characters=chars, edits=edits, cer=edits/chars,
                glyphs={g:{k:sum(r['glyphs'][g][k] for r in rows) for k in ('expected','correct','false')} for g in glyphs})


def gate(old,new):
    if (old['characters'],old['recognitions']) != (new['characters'],new['recognitions']) or old['glyphs'].keys()!=new['glyphs'].keys() or any(old['glyphs'][g]['expected']!=v['expected'] for g,v in new['glyphs'].items()):
        raise ValueError('nonmatching evaluation')
    return all(v['expected']>0 and v['correct']==v['expected'] and not v['false'] for v in new['glyphs'].values()) and new['cer']<=old['cer']+0.005


def font_path(family):
    raw=subprocess.check_output(['fc-match','-f','%{family}\t%{file}',family],text=True)
    name,path=raw.split('\t',1)
    if family not in name.split(','):
        raise ValueError('font substitution')
    return Path(path)


def render(lines,font,condition,dest):
    with Image.new('L',(1600,900),255) as base:
        draw=ImageDraw.Draw(base)
        for i,line in enumerate(lines):
            pos=(75,70+115*i)
            if draw.textbbox(pos,line,font=font)[2]>=base.width-75:
                raise ValueError('clipped fixture')
            draw.text(pos,line,font=font,fill=0)
        result=base.filter(ImageFilter.GaussianBlur(1)) if condition=='blur' else base.resize((800,450),Image.Resampling.LANCZOS) if condition=='half' else base.copy()
        with result:
            result.save(dest,dpi=(150,150) if condition=='half' else (300,300))


def evaluate(lang,old,new,receipt_path,out):
    models={'baseline':old.resolve()}
    fonts={k:font_path(k) for k in FONTS}
    if len({sha(p) for p in fonts.values()})!=len(FONTS):
        raise ValueError('duplicate font bytes')
    if new is not None:
        models['candidate']=new.resolve()
        if receipt_path is None:
            raise ValueError('missing training receipt')
        r=json.loads(receipt_path.read_text(encoding='utf-8'))
        if r['lang']!=lang or r['execution']!='PASS' or r['base_sha256']!=sha(old) or r['candidate_sha256']!=sha(new):
            raise ValueError('candidate identity mismatch')
        if {norm(x) for x in r['training_lines']+r['holdout_lines']} & {norm(x) for page in PAGES[lang] for x in page}:
            raise ValueError('prior text overlap')
        if {sha(p) for p in fonts.values()} & (set(r['training_fonts'].values())|set(r['holdout_fonts'].values())):
            raise ValueError('prior font overlap')
    elif receipt_path is not None:
        raise ValueError('receipt without candidate')
    out.mkdir(parents=True,exist_ok=False)
    rows=[]
    for family,path in fonts.items():
        font=ImageFont.truetype(str(path),38)
        for index,lines in enumerate(PAGES[lang]):
            expected='\n'.join(lines)
            for condition in CONDITIONS:
                inp=out/f'Скан ž - {family} {index} {condition}.png'
                render(lines,font,condition,inp)
                image_hash=sha(inp)
                for psm in PSMS:
                    for label,model in models.items():
                        cmd=['tesseract',str(inp),'stdout','-l',model.stem,'--tessdata-dir',str(model.parent),'--oem','1','--psm',str(psm)]
                        p=subprocess.run(cmd,capture_output=True,timeout=30,env={**os.environ,'OMP_THREAD_LIMIT':'1'})
                        if p.returncode:
                            raise RuntimeError(f'native OCR failed: {p.stderr!r}')
                        raw=p.stdout.decode('utf-8')
                        rows.append(dict(model=label,font=family,page=index,condition=condition,psm=psm,image_sha256=image_hash,expected=expected,raw=raw,stderr=p.stderr.decode('utf-8','replace'),**score(expected,raw,TARGET[lang])))
                if sha(inp)!=image_hash:
                    raise ValueError('input mutated')
    summary={k:summarize([r for r in rows if r['model']==k],TARGET[lang]) for k in models}
    if len(rows)!=len(FONTS)*len(PAGES[lang])*len(CONDITIONS)*len(PSMS)*len(models):
        raise ValueError('incomplete evaluation')
    quality='NOT_RUN' if new is None else 'PASS_SYNTHETIC_ONLY' if gate(summary['baseline'],summary['candidate']) else 'FAIL'
    report=dict(lang=lang,execution='PASS',quality=quality,engine=subprocess.check_output(['tesseract','--version'],text=True).splitlines()[0],models={k:sha(p) for k,p in models.items()},fonts={k:sha(p) for k,p in fonts.items()},summary=summary,rows=rows)
    (out/'page-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:report[k] for k in ('lang','execution','quality','summary')},ensure_ascii=False))


def main():
    import sys
    if len(sys.argv)>1 and sys.argv[1]=='--train-focus':
        sys.argv.pop(1)
        import ocr_charset_balanced_probe as pilot
        extra,control=pilot.corpus('ukr')
        focus=focus_lines()
        if set(focus)&set(pilot.TRAIN['ukr']+pilot.HOLDOUT['ukr']+extra+control):
            raise ValueError('focus corpus overlap')
        pilot.TRAIN['ukr']+=focus
        pilot.main()
        return
    p=argparse.ArgumentParser()
    p.add_argument('--lang',choices=TARGET,required=True)
    p.add_argument('--base',type=Path,required=True)
    p.add_argument('--candidate',type=Path)
    p.add_argument('--training-report',type=Path)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    evaluate(a.lang,a.base,a.candidate,a.training_report,a.out)


if __name__=='__main__':
    main()
