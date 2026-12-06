"""Read-only C12 paired audit using compact hash inventory, not raw current ZIP."""
import hashlib
import json
import re
from pathlib import Path
from collections import Counter

OLD_AUDIT_SHA = 'abe95b65cc437b918521b7e2752363356cb39d802ba7aeb38c678a07865dcb2a'
HEX = re.compile('[0-9a-f]{64}')

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def require(ok, label):
    if not ok:
        raise ValueError(label)

def parse_groups(raw):
    rows = {}
    for line in raw.splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        direction, request, response, ids = line.split()
        require(direction in ('en-uk','uk-en') and HEX.fullmatch(request) and HEX.fullmatch(response), 'invalid hash row')
        for i in map(int,ids.split(',')):
            require(i not in rows, f'duplicate {i}')
            rows[i] = (direction, request, response)
    require(set(rows) == set(range(1,46)), 'incomplete current inventory')
    return rows

def current_from_original(original):
    """Re-extract from exact GitHub hymt.json if available; check two receipts and member inventory."""
    records = {x['name']: x for x in original['selected_original_receipt_records']}
    def get(name):
        row = records[name]
        raw = row['text'].encode('utf-8')
        require({'bytes':len(raw),'sha256':sha(raw)} == row['observed_identity'] == row['expected_identity'], name+' identity')
        return json.loads(raw)
    outer = get('acceptance.json')
    inner = get('qualify/acceptance.json')['application']['ordinary_application']
    require(outer['application_commit']=='c12c71fd09681c7bbd650a7ba74a44b254a734e5', 'C12 identity')
    members = original['actual_outcome_summary']['members']
    rows, i = {}, 0
    for a,b in zip(outer['actual_directions'],inner['directions'],strict=True):
        require(a['direction']==b['direction'] and a['observed_response_sha256']==b['observed_response_sha256'] and a['posts']==len(a['observed_response_sha256']), 'receipt mismatch')
        for h in a['observed_response_sha256']:
            i += 1
            root = f'qualify/diagnostics/application-{i:03d}'
            req = members[root+'.request.json']['original_identity']['sha256']
            res = members[root+'.response.json']['original_identity']['sha256']
            require(res == h, f'member mismatch {i}')
            rows[i] = (a['direction'],req,res)
    require(set(rows)==set(range(1,46)), 'incomplete original inventory')
    return rows

def compare(old, rows):
    require(len(old['pairs'])==45 and set(rows)==set(range(1,46)), 'inventory length')
    counts = Counter()
    for i, pair in enumerate(old['pairs'],1):
        require(pair['id']==i, 'historical ordinal')
        source,target = pair['direction'].split('-')
        req = json.dumps({'format':'text','q':pair['source'],'source':source,'target':target},ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
        require(rows[i] == (pair['direction'],sha(req),pair['response_sha256']), f'paired mismatch {i}')
        counts[pair['direction']] += 1
    require(counts=={'en-uk':18,'uk-en':27}, 'direction count')
    defects = []
    for pair in old['pairs']:
        out = pair['translation']
        if 'There is a lock in the lock' in out:
            defects.append({'id':pair['id'],'kind':'castle/lock','source':pair['source'],'translation':out})
        if '17 спостереження' in out:
            defects.append({'id':pair['id'],'kind':'number agreement'})
        if 'згадується в джерело' in out:
            defects.append({'id':pair['id'],'kind':'case agreement'})
    for a,b in zip(old['pairs'],old['pairs'][1:]):
        if a['direction'] != b['direction']:
            continue
        left,right=a['translation'],b['translation']
        for suffix,prefix,kind in [('17','спостереження','number agreement seam'),('згадується в','джерело','case agreement seam')]:
            if left.endswith(suffix) and right.startswith(prefix):
                defects.append({'ids':[a['id'],b['id']],'kind':kind})
    return {'paired_requests':45,'paired_responses':45,'unique_pairs':len(set(rows.values())), 'directions':dict(counts),'reproduced_defects':defects,'quality_accepted':False,'scope':'request reconstruction and response hash equality; no fresh inference or raw C12 archive read'}

if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('--original',type=Path,help='full immutable receiving hymt.json from GitHub')
    args = p.parse_args()
    raw=Path('historical-audit.json').read_bytes()
    require(sha(raw)==OLD_AUDIT_SHA,'historical audit hash')
    rows=parse_groups(Path('current-groups.txt').read_text())
    if args.original:
        require(current_from_original(json.loads(args.original.read_bytes()))==rows,'compact inventory mismatch')
    print(json.dumps(compare(json.loads(raw),rows),ensure_ascii=False,indent=2))
