"""Read-only independent audit of the two historical RES-09 synthetic evidence ZIPs."""
import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import zipfile

PINS = {'argos': 'c2e80cdc9fef5d80e7aaab3fac6fb6270fa92a50faf63fa2b811f4504b262507',
        'hplt': '651bb339ee4d1687dabd527a45c205a4aa7a45be4a1a9665e907c5e3c4b2a3bb'}
PINS['madlad'] = '1b3fce52cc387339185673f1316610dbd9f1129ee123b49441bb214aef9e6315'
MADLAD_FILES = {
    'model.bin': '77b9fd9ab97c1259d07089b5f854393dad81bc5fb5647d3f9a5d101c94f40daa',
    'spiece.model': 'ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c',
    'config.json': '90fb54962455a4e0a0bc7235c0f063d7e46d9c1a1ae003af8059809abd6aeece',
    'shared_vocabulary.json': 'c327551ce3ca6efc7b437e11a267f79979893332dda8a1d146e2c950815193f8',
    'README.md': '2eff7bccfc46f4d54591fcc34a0bed496407cfc104df5e5b883b4d5332ee62b0',
}
DIRECTIONS = ('en-uk', 'uk-en')
IDS = [f'Q{i:03}' for i in range(1, 33)]

def require(condition, message):
    if not condition:
        raise ValueError(message)

def digest(value):
    if isinstance(value, str):
        value = value.encode('utf-8')
    return sha256(value).hexdigest()

def read_json(z, name):
    return json.loads(z.read(name))

def bind_cases(documents, cases):
    matches = []
    for doc in documents:
        rows = doc['sections']
        markers = [(i, s['text'].strip()[6:]) for i,s in enumerate(rows)
                   if s['kind'] == 'literal' and re.fullmatch(r'RES09-Q\d{3}\n', s['text'])]
        if markers:
            matches.append((rows, markers))
    require(len(matches) == 1, 'quality corpus document inventory')
    rows, markers = matches[0]
    require([c['id'] for c in cases] == IDS and [cid for _,cid in markers] == IDS, 'quality case inventory/order')
    for pos, (index, cid) in enumerate(markers):
        case = cases[pos]
        require(index >= 1 and index+1 < len(rows), f'{cid} frame bounds')
        for row, expected in zip(rows[index-1:index+2], ('```text\n', 'RES09-'+cid+'\n', '```\n'), strict=True):
            require(row['kind']=='literal' and row['text']==row['translated']==expected, f'{cid} frame')
        stop = markers[pos+1][0]-1 if pos+1<len(markers) else len(rows)
        body = rows[index+2:stop]
        source = ''.join(s['text'] for s in body)
        output = ''.join(s['translated'] for s in body).rstrip('\r\n')
        require(source == case['source']+'\n\n' and output == case['derivative'], f'{cid} review/export mismatch')
        require(digest(case['source'])==case['source_sha256'] and digest(output)==case['derivative_sha256'], f'{cid} text hashes')
        tokens = {'Q023': ('QX-17',), 'Q024': ('A_B-09',)}.get(cid, ())
        def count(text, token):
            return len(re.findall(r'(?<![\w-])'+re.escape(token)+r'(?![\w-])', text))
        require(case['exact_tokens']=={t: count(case['source'],t)==count(output,t) for t in tokens}, f'{cid} exact token evidence')
    return cases

def madlad_manifest(raw):
    rows = [line.split('  ', 1) for line in raw.decode('utf-8').splitlines()]
    require(len(rows) == len(MADLAD_FILES) and all(len(row) == 2 for row in rows), 'MADLAD manifest inventory')
    require({name: checksum for checksum, name in rows} == MADLAD_FILES, 'MADLAD manifest pin mismatch')


def audit(path, pin):
    require(pin in PINS.values(), 'unsupported archive pin')
    # Audit the exact immutable bytes whose pin was checked, not a reopened path.
    raw_archive = Path(path).read_bytes()
    require(digest(raw_archive) == pin, 'archive pin mismatch')
    with zipfile.ZipFile(BytesIO(raw_archive)) as z:
        require(len(set(z.namelist())) == len(z.namelist()) and z.testzip() is None, 'ZIP integrity')
        if pin == PINS['madlad']:
            before, after = 'model-before.sha256', 'model-after.sha256'
            madlad_manifest(z.read(before))
            require(digest(z.read('model-notice.md')) == MADLAD_FILES['README.md'], 'MADLAD notice hash')
            require(z.read('provenance.txt').decode().splitlines() == [
                'Nextcloud-AI/madlad400-3b-mt-ct2-int8',
                'aa32bbdeba7880eff2096ec044cb155a340a9400',
                'Upstream: google/madlad400-3b-mt; declared Apache-2.0',
                'Experimental conversion; distribution not cleared',
            ], 'MADLAD provenance')
        elif pin == PINS['hplt']:
            before, after = 'hplt-installed-before.sha256', 'hplt-installed-after.sha256'
            require(len(z.read(before).decode().splitlines()) == 14, 'HPLT installed inventory')
            for direction in DIRECTIONS:
                provenance = read_json(z, 'hplt-'+direction+'-provenance.json')
                require(provenance['declared_license']=='CC-BY-4.0' and provenance['distribution']=='NOT_CLEARED', 'HPLT rights boundary')
        else:
            before, after = 'installed-before.json', 'installed-after.json'
            installed = read_json(z, before)['packages']
            require([x['direction'] for x in installed]==list(DIRECTIONS), 'Argos installed inventory')
            require(all(x['archive_identity']=='PIN_MATCH' and x['status']=='SELECTED_TREE_MATCH' for x in installed), 'Argos package identity')
        require(z.read(before)==z.read(after), 'installed manifest changed')
        catalog = {row['code']:set(row['targets']) for row in read_json(z, 'live-languages.json')}
        expected_catalog = {'en': {'uk'}, 'uk': {'en'}} if pin == PINS['madlad'] else {'en': {'en','uk'}, 'uk': {'en','uk'}}
        require(catalog == expected_catalog, 'observed language catalog')
        runtime = read_json(z, 'probe/runtime-evidence.json')
        require(runtime['status']=='APPLICATION_PATH_PASS', 'runtime path status')
        require([d['direction'] for d in runtime['directions']]==list(DIRECTIONS), 'direction inventory')
        commit_name = 'product-commit.txt' if pin == PINS['madlad'] else 'commit.txt'
        result = {'commit':z.read(commit_name).decode().strip(), 'tree':z.read('product-tree.txt').decode().strip(), 'directions':{}}
        for d in runtime['directions']:
            direction = d['direction']; prefix='probe/'+direction+'/'
            require(len(d['files'])==6, 'export inventory')
            for name, expected in d['files'].items():
                require(digest(z.read(prefix+name))==expected, 'export hash '+name)
            original=z.read(prefix+'original.txt'); derivative=z.read(prefix+'translated.txt')
            p=read_json(z,prefix+'translation-provenance.json')
            require(digest(original)==d['source_sha256']==p['source_sha256'] and original!=derivative, 'source binding')
            require(len(original.decode('utf-8'))==d['source_characters'], 'source character count')
            chunks=[c for c in p['chunks'] if c['operation_id'] is not None]
            require(len(chunks)==len(set(c['operation_id'] for c in chunks))==d['posts'], 'operation inventory')
            require([c['response_sha256'] for c in chunks]==d['observed_response_sha256'], 'response binding')
            require(p['billed_cost']=='zero remote reservation; runtime operating costs not measured', 'budget evidence')
            docs=read_json(z,prefix+'structured-translation.json')['documents']
            literals=[s for doc in docs for s in doc['sections'] if s['kind']=='literal']
            require(all(s['text']==s['translated'] for s in literals), 'literal mutation')
            review=d['quality_review']; raw=z.read('probe/'+review['path'])
            require(digest(raw)==review['sha256'] and review['cases']==32, 'review hash/count')
            sheet=json.loads(raw); require(sheet['direction']==direction, 'review direction')
            cases=bind_cases(docs,sheet['cases'])
            result['directions'][direction]={'cases':cases,'posts':d['posts'],'literal_count':len(literals),'source_chars':d['source_characters'],'accepted_before_resume':d['accepted_before_resume']}
    return result

def compare(a,b):
    out={}
    for direction in DIRECTIONS:
        aa=a['directions'][direction]['cases']; bb=b['directions'][direction]['cases']
        require([x['id'] for x in aa]==[x['id'] for x in bb]==IDS,'paired case inventory')
        for x,y in zip(aa,bb,strict=True):
            require(all(x[k]==y[k] for k in ('id','source','reference','source_sha256','checklist')), 'incomparable source/reference '+x['id'])
        out[direction]={'paired_cases':len(aa),'different_outputs':sum(x['derivative']!=y['derivative'] for x,y in zip(aa,bb,strict=True)),
                        'argos_exact_pass':sum(v for c in aa for v in c['exact_tokens'].values()),
                        'hplt_exact_pass':sum(v for c in bb for v in c['exact_tokens'].values()),
                        'exact_checks':sum(len(c['exact_tokens']) for c in aa)}
    return out

def main():
    p=argparse.ArgumentParser(); p.add_argument('argos');p.add_argument('hplt');p.add_argument('--json',type=Path);p.add_argument('--madlad',type=Path);args=p.parse_args()
    a=audit(args.argos,PINS['argos']);b=audit(args.hplt,PINS['hplt']);out=compare(a,b)
    print(json.dumps(out,ensure_ascii=False,indent=2))
    for model,r in [('argos',a),('hplt',b)]:
        print(model,r['commit'],r['tree'],{d:{k:v for k,v in x.items() if k!='cases'} for d,x in r['directions'].items()})
    report = {'argos':a,'hplt':b,'comparison':out}
    if args.madlad:
        m = audit(args.madlad, PINS['madlad'])
        report['madlad'] = m
        for name, previous in [('argos', a), ('hplt', b)]:
            report[name+'_madlad_comparison'] = {
                direction: {'paired_cases': row['paired_cases'], 'different_outputs': row['different_outputs'],
                            name+'_exact_pass': row['argos_exact_pass'], 'madlad_exact_pass': row['hplt_exact_pass'],
                            'exact_checks': row['exact_checks']}
                for direction, row in compare(previous, m).items()
            }
        print(json.dumps({k:report[k] for k in ('argos_madlad_comparison','hplt_madlad_comparison')},ensure_ascii=False,indent=2))
    if args.json: args.json.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()
