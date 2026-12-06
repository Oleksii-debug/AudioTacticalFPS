"""Read-only independent audit of run 47614854688 (synthetic corpus)."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

EXPECTED = '7f650b4b16ba7faea85105e289d69977cc46f3477ac29b4b6df43a208943b186'
PREFIX = 'qualify/diagnostics/'


def digest(value):
    return hashlib.sha256(value.encode('utf-8') if isinstance(value, str) else value).hexdigest()


def require(condition, label):
    if not condition:
        raise ValueError(label)


def load_archive(path):
    require(digest(Path(path).read_bytes()) == EXPECTED, 'archive digest')
    with ZipFile(path) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)) == 413, 'archive members')
        require(archive.testzip() is None, 'archive CRC')
        return {name: archive.read(name) for name in names}


def audit(files):
    read = lambda name: json.loads(files[name])
    retention = read('text-retention.json')
    require(set(retention['files']) == set(files) - {'text-retention.json'}, 'retention membership')
    require(sum(len(files[n]) for n in retention['files']) == retention['bytes'], 'retention bytes')
    for name, row in retention['files'].items():
        require((len(files[name]), digest(files[name])) == (row['bytes'], row['sha256']), 'retention: ' + name)
    index = read(PREFIX + 'index.json')
    require(not index['errors'] and index['application_posts'] == 45 and index['native_requests'] == 136, 'diagnostic counts')
    expected_names = {f'{kind}-{i:03d}.{side}.json' for kind, count in [('application', 45), ('native', 136)] for i in range(1, count+1) for side in ['request', 'response']}
    # The index also retains events.log and the ready receipt.
    require(expected_names <= set(index['files']), 'wire pair membership')
    for name, row in index['files'].items():
        require((len(files[PREFIX+name]), digest(files[PREFIX+name])) == (row['bytes'], row['sha256']), 'wire hash: '+name)
    get = lambda kind, i, side: read(PREFIX+f'{kind}-{i:03d}.{side}.json')
    require(get('native', 1, 'request')['route'] == '/props', 'initial props')
    props = get('native', 1, 'response')
    require(props['build_info'] == 'b12774-171527522' and props['model_ftype'] == 'Q8_0', 'runtime identity')
    pairs = []
    for i in range(1, 46):
        req, res = get('application', i, 'request'), get('application', i, 'response')
        native = [get('native', n, 'request') for n in range(3*i-1, 3*i+2)]
        returns = [get('native', n, 'response') for n in range(3*i-1, 3*i+2)]
        require([x['route'] for x in native] == ['/apply-template','/tokenize','/completion'], f'native routes {i}')
        require(native[0]['body']['messages'][0]['content'].endswith('\n\n'+req['q']), f'prompt source {i}')
        require(native[1]['body']['content'] == returns[0]['prompt'], f'template linkage {i}')
        require(native[2]['body']['prompt'] == returns[1]['tokens'], f'token linkage {i}')
        require(returns[2]['content'] == res['translatedText'], f'completion linkage {i}')
        require(returns[2]['stop_type'] == 'eos' and not returns[2]['truncated'], f'completion status {i}')
        require((req['source'], req['target']) in [('en','uk'), ('uk','en')], f'direction {i}')
        pairs.append({'id': i, 'direction': req['source']+'-'+req['target'], 'source': req['q'], 'translation': res['translatedText'], 'response_sha256': digest(files[PREFIX+f'application-{i:03d}.response.json'])})
    prep = read('preparation.json')
    require({k: {field: v[field] for field in ('bytes','sha256')} for k,v in prep['originals'].items()} == prep['original_readback'], 'original readback metadata')
    require(all(files['source-before.json'] == files[n] for n in ('source-after.json','source-after-build.json','source-after-prerequisite.json')), 'source inventories')
    outer = read('acceptance.json')
    result = {}
    for d in ('en-uk','uk-en'):
        path = 'qualify/ordinary-application/'+d+'/'
        prov = read(path+'translation-provenance.json')
        structured = read(path+'structured-translation.json')
        original, translated = (files[path+n].decode('utf-8') for n in ('original.txt','translated.txt'))
        reported = next(x for x in outer['actual_directions'] if x['direction'] == d)
        require(prov['files'] == reported['files'] and len(prov['files']) == 6, 'export membership '+d)
        for name, h in prov['files'].items():
            require(digest(files[path+name]) == h, 'export hash '+d+'/'+name)
        require(digest(original) == prov['source_sha256'] == reported['source_sha256'], 'source identity '+d)
        require(prov['source_is_immutable'] is True and prov['quotation_authority'] is False, 'source authority '+d)
        require(structured['source_is_immutable'] is True and structured['quotation_authority'] is False, 'structure authority '+d)
        docs = structured['documents']
        for key, value in [('text', original), ('translated', translated)]:
            require('\n\n'.join(''.join(s[key] for s in doc['sections']) for doc in docs) == value, 'structured reconstruction '+d+'/'+key)
        literals = [s for doc in docs for s in doc['sections'] if s['kind'] == 'literal']
        require(all(s['text'] == s['translated'] for s in literals), 'literal preservation '+d)
        narration = read(path+'translation.narration.json')
        require(narration['source_text'] == original and narration['source_sha256'] == digest(original) and narration['reading_sha256'] == digest(translated) and len(narration['edits']) == 1 and narration['edits'][0]['after'] == translated, 'narration lineage '+d)
        rows = [r for r in prov['chunks'] if r['operation_id'] is not None]
        directed = [p for p in pairs if p['direction'] == d]
        require(len(rows) == len(directed) == reported['posts'], 'receipt count '+d)
        for row, pair in zip(rows, directed):
            require((row['source_sha256'], row['translation_sha256'], row['response_sha256']) == (digest(pair['source']), digest(pair['translation']), pair['response_sha256']), 'receipt linkage '+d+':'+str(row['index']))
        for row in prov['chunks']:
            if row['operation_id'] is None:
                require(row['source_sha256'] == row['translation_sha256'] and row['response_sha256'] is None, 'local literal receipt '+d)
        long = docs[1]['sections'][0]
        terms = ('Kyiv','Київ','resonance','резонанс') if d == 'en-uk' else ('Київ','Kyiv','резонанс','resonance')
        counts = {k: [long['text'].count(a), long['translated'].count(b)] for k,a,b in [('number','17','17'),('city',*terms[:2]),('term',*terms[2:])]}
        require(all(x == [60,60] for x in counts.values()), 'long repetition counts '+d)
        result[d] = {'posts':len(rows),'chunks':len(prov['chunks']),'literals':len(literals),'source_chars':len(original),'translated_chars':len(translated),'long_counts':counts,'unique_sources':len(set(p['source'] for p in directed))}
    return {'archive_sha256':EXPECTED,'retained_files':len(retention['files']),'wire_hashes':len(index['files']),'native_completions':len(pairs),'source_inventory_files':read('source-before.json')['file_count'],'directions':result,'pairs':pairs,'model':prep['originals']['Hy-MT3-7B-Q8_0.gguf'],'model_bytes_independently_rehashed':False,'quality_accepted':False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('archive')
    parser.add_argument('--json', required=True)
    args = parser.parse_args()
    result = audit(load_archive(args.archive))
    Path(args.json).write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print('PASS: archive, retention, wire chain, exports and receipts; linguistic quality separate.')
