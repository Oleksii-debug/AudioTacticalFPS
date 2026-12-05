"""RES-10: targeted font/glyph coverage, reusing the pinned DAWG pilot.

The previous line/page sets are development regression sets, not fresh holdouts.
This wrapper keeps their evidence, and uses new texts/fonts for a separate gate.
"""
import argparse
import json
from pathlib import Path
import sys

import ocr_charset_balanced_probe as line
import ocr_charset_page_gate as page
from ocr_charset_dawg_gate import compare
from ocr_charset_corpus import prepare_samples

TRAIN_FONTS = (*line.TRAIN_FONTS, 'FreeSans', 'FreeMono')
FRESH_LINE_FONTS = ('FreeSerif', 'Noto Sans Mono')
FRESH_PAGE_FONTS = ('Noto Sans', 'Noto Serif')
PAIRS = {
    'ukr': [('І Ґ', 'І Г'), ('Ї Ґ', 'Ї Г'), ('І ґ', 'І г'), ('Її ґ', 'Її г'),
            ('ҐІ', 'ГІ'), ('ҐЇ', 'ГЇ'), ('ґі', 'гі'), ('ґї', 'гї')],
    'slk': [('ĺ', 'í'), ('ĺ', 'l'), ('ĺ', 'i'), ('sĺ', 'sí'),
            ('dĺ', 'dí'), ('pĺ', 'pl'), ('vĺ', 'ví'), ('Ĺ', 'L')],
}
TEMPLATES = {
    'ukr': ('Розрізнення знаків: {}.', 'У фрагменті надруковано {}.',
            'Зіставлення: {} / номер 42.', 'Редактор позначив {} на полях.'),
    'slk': ('Rozlíšenie znakov: {}.', 'Vo výreze je vytlačené {}.',
            'Porovnanie: {} / číslo 42.', 'Redaktor označil {} na okraji.'),
}
FRESH_LINES = {
    'ukr': ['Ґелґіт чути далеко за селом.', 'Іван і їжачок побачили гілку.',
            'На ґаночку висить рушник.', 'ҐЕҐА Й ҐЕРГЕЛЬ У СЛОВНИКУ.',
            'ГАЛИЧИНА: ГІРСЬКІ ПЕЧЕРИ.', 'ЇЇ ІНІЦІАЛИ І ГЕОГРАФІЯ.',
            'Абетка містить Ґ, ґ, Г та г.', 'Гарно і тихо у гаю.'],
    'slk': ['Dĺžnikovi prišiel nový list.', 'Hĺbkový vrt má presné rozmery.',
            'Vŕby rastú pri starej hrádzi.', 'Ĺ A Ŕ SÚ ZNAKY V ABECEDE.',
            'Vĺčik počúva spev vtákov.', 'Písmeno ĺ nie je í ani l.',
            'RÝCHLY VLAK A MALÝ PES.', 'Lipa kvitne na jar.'],
}
FRESH_PAGES = {
    'ukr': [('ҐЕДЗИК, ҐЕҐАННЯ — записи.', 'Її імена йдуть за абеткою.',
             'У гаю лунає ґелґотіння.', 'ГІРСЬКИЙ ХРЕБЕТ І ГІЛКИ.', 'Опис: аркуш 52, рядок 16.'),
            ('Ґонт лежить біля комори.', 'Із гілля звисають ґудзі.',
             'ҐЕРГЕЛЬ: назва в рукописі.', 'ЇЖАК І ГУСКА НА ПОДВІР’Ї.', 'Позначення: том 12, запис 73.')],
    'slk': [('Dĺžnik zaplatil pred lehotou.', 'Vŕšok je za zelenou lúkou.',
             'Písmená Ĺ a Ŕ majú dĺžeň.', 'Í A L NIE SÚ PÍSMENO Ĺ.', 'Záznam: strana 52, riadok 16.'),
            ('Stĺpik pri plote je nízky.', 'Mŕtvy konár leží pri ceste.',
             'KŔDLE VTÁKOV NAD DOLINOU.', 'Malé ĺ sa líši od í aj l.', 'Označenie: zväzok 12, číslo 73.')],
}


def added_lines(lang):
    # Distinct negatives can be shared by pairs; deduplicate after validating each pair.
    result = []
    for template in TEMPLATES[lang]:
        for a,b in PAIRS[lang]:
            if len(a)!=len(b) or sum(x!=y for x,y in zip(a,b))!=1 or sum(a.count(g) for g in line.TARGET[lang])!=1 or any(g in b for g in line.TARGET[lang]):
                raise ValueError('invalid single-glyph contrast')
            result.extend((template.format(a),template.format(b)))
    return list(dict.fromkeys(result))


def configure(lang):
    extra, control = line.corpus(lang)
    old_train = line.TRAIN[lang]+extra
    old_line = line.HOLDOUT[lang]+control
    old_page = [s for p in page.PAGES[lang] for s in p]
    additions = added_lines(lang)
    fresh_line = FRESH_LINES[lang]
    fresh_page = [s for p in FRESH_PAGES[lang] for s in p]
    groups = [old_train,old_line,old_page,additions,fresh_line,fresh_page]
    normalized = [set(map(page.norm,g)) for g in groups]
    if any(len(g)!=len(n) for g,n in zip(groups,normalized)) or any(a&b for i,a in enumerate(normalized) for b in normalized[i+1:]):
        raise ValueError('corpus overlap or duplicate')
    all_fonts = (*TRAIN_FONTS,*line.EVAL_FONTS,*page.FONTS,*FRESH_LINE_FONTS,*FRESH_PAGE_FONTS)
    hashes = {f:line.sha(line.font_path(f)) for f in all_fonts}
    if len(hashes)!=len(all_fonts) or len(set(hashes.values()))!=len(all_fonts):
        raise ValueError('font holdout overlap or substitution')
    line.TRAIN_FONTS = TRAIN_FONTS
    line.TRAIN[lang] += additions
    return {'extra_lines':len(additions),'training_lines':len(old_train)+len(additions),'fonts':hashes}


def fresh(lang, base, candidate, receipt, out):
    r=json.loads(receipt.read_text(encoding='utf-8'))
    fixture=r.get('fixture_only') is True
    if r['lang']!=lang or r['execution']!='PASS' or r['base_sha256']!=line.sha(base) or r['candidate_sha256']!=line.sha(candidate):
        raise ValueError('fresh candidate receipt mismatch')
    if not fixture and (r.get('training')!='PASS' or not r.get('parent_candidate_sha256') or r['candidate_sha256']==r['base_sha256']):
        raise ValueError('fresh qualification requires a derived trained model')
    prior_text=set(map(page.norm,r['training_lines']+r['holdout_lines']))
    prior_fonts=set(r['training_fonts'].values())|set(r['holdout_fonts'].values())
    fresh_fonts={line.sha(line.font_path(f)) for f in (*FRESH_LINE_FONTS,*FRESH_PAGE_FONTS)}
    if len(fresh_fonts)!=4 or fresh_fonts&prior_fonts or prior_text&set(map(page.norm,FRESH_LINES[lang]+[s for p in FRESH_PAGES[lang] for s in p])):
        raise ValueError('fresh holdout overlap')
    line.TRAIN[lang]=r['training_lines']; line.HOLDOUT[lang]=FRESH_LINES[lang]
    line.EVAL_FONTS=FRESH_LINE_FONTS
    out.mkdir(parents=True,exist_ok=False)
    line_dir=out/'lines'; line_dir.mkdir()
    models={'baseline':line.sha(base),'candidate':line.sha(candidate)}
    receipt_sha=line.sha(receipt)
    (out/'training-receipt.json').write_bytes(receipt.read_bytes())
    if line.sha(out/'training-receipt.json')!=receipt_sha:
        raise ValueError('fresh training receipt copy changed')
    fonts={f:line.sha(line.font_path(f)) for f in FRESH_LINE_FONTS}
    rows,summary,passed=line.evaluate(lang,base,candidate,line_dir)
    line_quality='PASS_SYNTHETIC_ONLY' if passed else 'FAIL'
    (line_dir/'report.json').write_text(json.dumps({'lang':lang,'execution':'PASS','fixture_only':fixture,'models':models,'fonts':fonts,'training_report_sha256':receipt_sha,'summary':summary,'rows':rows,'quality':line_quality},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    page.FONTS=FRESH_PAGE_FONTS; page.PAGES[lang]=FRESH_PAGES[lang]
    page.evaluate(lang,base,candidate,receipt,out/'pages')
    p=json.loads((out/'pages'/'page-report.json').read_text(encoding='utf-8'))
    if p['models']!=models or models!={'baseline':line.sha(base),'candidate':line.sha(candidate)} or line.sha(receipt)!=receipt_sha:
        raise ValueError('fresh evidence identity changed')
    quality='NOT_APPLICABLE_FIXTURE' if fixture else 'PASS_SYNTHETIC_ONLY' if passed and p['quality']=='PASS_SYNTHETIC_ONLY' else 'FAIL'
    (out/'fresh-report.json').write_text(json.dumps({'lang':lang,'execution':'PASS','fixture_only':fixture,'models':models,'training_report_sha256':receipt_sha,'line_quality':line_quality,'page_quality':p['quality'],'quality':quality},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('train','page','dawg','fresh','prepare-sample','fresh-baseline'))
    p.add_argument('--lang',choices=line.TARGET,required=True)
    p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--candidate',type=Path);p.add_argument('--training-report',type=Path);p.add_argument('--page-report',type=Path)
    p.add_argument('--script-dir',type=Path);p.add_argument('--iterations',type=int,default=5000)
    p.add_argument('--train-config',type=Path,default=Path('/usr/share/tesseract-ocr/5/tessdata/configs/lstm.train'))
    a=p.parse_args(); meta=configure(a.lang)
    print(json.dumps(meta,ensure_ascii=False))
    if a.mode=='train':
        sys.argv=[sys.argv[0],'--lang',a.lang,'--base',str(a.base),'--out',str(a.out),'--script-dir',str(a.script_dir),'--iterations',str(a.iterations),'--train-config',str(a.train_config)]
        line.main()
    elif a.mode=='prepare-sample':
        a.out.mkdir(parents=True,exist_ok=False)
        _,_,receipts=prepare_samples(a.lang,added_lines(a.lang),TRAIN_FONTS,a.base,a.train_config,a.out)
        print(json.dumps({'samples':len(receipts),'serialized_lines':sum(r['lines'] for r in receipts)}))
    elif a.mode=='page':
        page.evaluate(a.lang,a.base,a.candidate,a.training_report,a.out)
    elif a.mode=='dawg':
        compare(a.base,a.candidate,a.training_report,a.page_report,a.out)
    elif a.mode=='fresh':
        fresh(a.lang,a.base,a.candidate,a.training_report,a.out)
    else:
        page.FONTS=FRESH_PAGE_FONTS; page.PAGES[a.lang]=FRESH_PAGES[a.lang]
        page.evaluate(a.lang,a.base,None,None,a.out)


if __name__=='__main__':main()
