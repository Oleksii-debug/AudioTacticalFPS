from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import subprocess, unicodedata as ud, json
ROOT=Path('/usr/share/tesseract-ocr/5/tessdata')
TARGETS='ҐґЇїЄєІіĹĺŔŕ'
def check(p):
    with TemporaryDirectory() as td:
        out=Path(td)/'model.lstm-unicharset'
        r=subprocess.run(['combine_tessdata','-e',str(p),str(out)],capture_output=True,timeout=30)
        if r.returncode or not out.is_file():return {'model':p.stem,'status':'NOT_AVAILABLE','returncode':r.returncode}
        rows=out.read_text(encoding='utf-8').splitlines(); assert int(rows[0])==len(rows)-1, p
        raw={row.split(' ',1)[0] for row in rows[1:]}; symbols={ud.normalize('NFC',x) for x in raw}
        return {'model':p.stem,'status':'PASS','sha256':sha256(p.read_bytes()).hexdigest(),'count':len(raw),'contains':{g:g in symbols for g in TARGETS},'combining_acute':'\u0301' in raw,'combining_acute_inside_symbol':any('\u0301' in s for s in raw)}
files=sorted(ROOT.glob('*.traineddata'))
with ThreadPoolExecutor(max_workers=4) as ex: rows=list(ex.map(check,files))
valid=[r for r in rows if r['status']=='PASS']; summary={'total':len(rows),'valid':len(valid),'models_with_targets':{g:[r['model'] for r in valid if r['contains'][g]] for g in TARGETS},'models_with_both_ghe':[r['model'] for r in valid if all(r['contains'][g] for g in 'Ґґ')],'models_with_all_ukrainian':[r['model'] for r in valid if all(r['contains'][g] for g in 'ҐґЇїЄєІі')],'models_with_combining_acute':[r['model'] for r in valid if r['combining_acute']]}
report={'scope':'native installed LSTM symbol inventory only, no inference or quality claim','tesseract':subprocess.check_output(['tesseract','--version'],text=True).splitlines()[0],'summary':summary,'models':rows}; Path(__file__).with_name('census.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary,ensure_ascii=False,indent=2))
