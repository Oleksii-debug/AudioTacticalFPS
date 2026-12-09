"""Compare a dictionary-free model and the same weights with rebuilt dictionaries."""
import argparse
import json
from pathlib import Path
from ocr_charset_dawg_probe import restore, sha
import ocr_charset_balanced_probe as line
import ocr_charset_page_gate as page


def matching_inputs(old, new, fields, old_model, new_model, *, same_raw=False):
    def index(rows, model):
        selected=[r for r in rows if r['model']==model]
        keys={tuple(r[f] for f in fields):r for r in selected}
        if len(keys)!=len(selected) or not keys:
            raise ValueError('duplicate or empty comparison matrix')
        return keys
    a,b=index(old,old_model),index(new,new_model)
    if a.keys()!=b.keys():
        raise ValueError('comparison matrix changed')
    for key in a:
        fields_to_check=['image_sha256','expected']+(['raw'] if same_raw else [])
        if any(a[key][f]!=b[key][f] for f in fields_to_check):
            raise ValueError('comparison input or baseline changed')


def compare(base,candidate,training_report,page_report,out):
    r=json.loads(training_report.read_text(encoding='utf-8'))
    old_page=json.loads(page_report.read_text(encoding='utf-8'))
    lang=r['lang']; targets=line.TARGET[lang]; name=lang+'_res10'
    if r['execution']!='PASS' or r['training']!='PASS' or old_page['execution']!='PASS' or old_page['lang']!=lang:
        raise ValueError('incomplete parent evidence')
    if old_page['models']!={'baseline':r['base_sha256'],'candidate':r['candidate_sha256']} or base.stem!=lang or candidate.stem!=name:
        raise ValueError('parent model identity mismatch')
    if {f:sha(line.font_path(f)) for f in line.EVAL_FONTS}!=r['holdout_fonts']:
        raise ValueError('line fonts changed')
    if {f:sha(line.font_path(f)) for f in line.TRAIN_FONTS}!=r['training_fonts']:
        raise ValueError('training font identity changed')
    final,receipt=restore(base,candidate,out,base_sha=r['base_sha256'],candidate_sha=r['candidate_sha256'])
    line.TRAIN[lang]=r['training_lines'];line.HOLDOUT[lang]=r['holdout_lines']
    line_dir=out/'line-result';line_dir.mkdir()
    rows,summary,passed=line.evaluate(lang,base.resolve(),final,line_dir)
    matching_inputs(r['rows'],rows,('font','line','degraded'),lang,lang,same_raw=True)
    matching_inputs(r['rows'],rows,('font','line','degraded'),name,name)
    if summary[lang]!=r['summary'][lang]:
        raise ValueError('line baseline changed')
    (line_dir/'report.json').write_text(json.dumps({'summary':summary,'rows':rows},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    # The original receipt stays immutable; bind derived weights and parent explicitly.
    derived={**r,'candidate_sha256':receipt['derived_candidate_sha256'],'parent_candidate_sha256':r['candidate_sha256']}
    derived_path=out/'derived-receipt.json'
    derived_path.write_text(json.dumps(derived,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    page_dir=out/'page-result';page.evaluate(lang,base,final,derived_path,page_dir)
    new_page=json.loads((page_dir/'page-report.json').read_text(encoding='utf-8'))
    if new_page['fonts']!=old_page['fonts']:
        raise ValueError('page fonts changed')
    fields=('font','page','condition','psm')
    matching_inputs(old_page['rows'],new_page['rows'],fields,'baseline','baseline',same_raw=True)
    matching_inputs(old_page['rows'],new_page['rows'],fields,'candidate','candidate')
    if new_page['summary']['baseline']!=old_page['summary']['baseline']:
        raise ValueError('page baseline changed')
    receipt.update(lang=lang,line_before=r['summary'][name],line_after=summary[name],
                   page_before=old_page['summary']['candidate'],page_after=new_page['summary']['candidate'],
                   line_quality='PASS_SYNTHETIC_ONLY' if passed else 'FAIL',page_quality=new_page['quality'],
                   quality='PASS_SYNTHETIC_ONLY' if passed and new_page['quality']=='PASS_SYNTHETIC_ONLY' else 'FAIL')
    (out/'dawg-report.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt,ensure_ascii=False))


def main():
    p=argparse.ArgumentParser()
    for f in ('base','candidate','training-report','page-report','out'):
        p.add_argument('--'+f,type=Path,required=True)
    a=p.parse_args();compare(a.base,a.candidate,a.training_report,a.page_report,a.out)


if __name__=='__main__':main()
