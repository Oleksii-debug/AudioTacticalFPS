"""Independent, offline audit of paired Hy-MT3 synthetic export evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import unittest
from copy import deepcopy

FILES = {'original.txt', 'translated.txt', 'bilingual.txt', 'translation.narration.json',
         'structured-bilingual.html', 'structured-translation.json'}
DIRECTIONS = ('en-uk', 'uk-en')
CAP = 64 * 1024 * 1024


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def strict(raw):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            need(k not in out, 'duplicate JSON key')
            out[k] = v
        return out
    def constant(value):
        raise ValueError('nonfinite JSON constant: ' + value)
    return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique, parse_constant=constant)


def read(path):
    need(path.is_file() and not path.is_symlink() and path.stat().st_size <= CAP,
         'missing, linked or oversized evidence: ' + str(path))
    with path.open('rb') as stream:
        raw = stream.read(CAP + 1)
    need(len(raw) <= CAP, 'oversized evidence')
    return raw


def audit_direction(folder, direction, row, wire):
    src, dst = direction.split('-')
    manifest = strict(read(folder / 'translation-provenance.json'))
    need(manifest['schema'] == 'carr-translation-export/4'
         and (manifest['source_language'], manifest['target_language']) == (src, dst)
         and manifest['source_is_immutable'] is True and manifest['quotation_authority'] is False,
         'export provenance mismatch')
    need(set(manifest['files']) == FILES and manifest['files'] == row['files'], 'file inventory mismatch')
    for name in sorted(FILES):
        need(digest(read(folder / name)) == manifest['files'][name], 'file digest mismatch: ' + name)
    need(manifest['source_sha256'] == row['source_sha256'] == manifest['files']['original.txt'], 'original digest mismatch')
    chunks = manifest['chunks']
    need(type(chunks) is list and all(type(c['index']) is int and c['index'] == i for i,c in enumerate(chunks)), 'receipt order')
    remote = []
    operations = set()
    for c in chunks:
        for key in ('source_sha256', 'translation_sha256'):
            need(type(c[key]) is str and re.fullmatch('[0-9a-f]{64}', c[key]), 'invalid receipt hash')
        if c['operation_id'] is None:
            need(c['source_sha256'] == c['translation_sha256'] and c['response_sha256'] is None
                 and c['request_hash'] is None, 'literal receipt changed')
        else:
            op = c['operation_id']
            need(type(op) is str and bool(op) and op not in operations, 'duplicate or invalid operation')
            operations.add(op)
            remote.append(c)
    need(type(row['posts']) is int and row['posts'] == len(remote) == len(wire) >= 2
         and type(row['accepted_before_resume']) is int and row['accepted_before_resume'] == 1,
         'request count or pause mismatch')
    raw_hashes = []
    for c, entry in zip(remote, wire):
        request = entry['request']
        need(set(entry) == {'request', 'response_hex', 'response_sha256'} and type(request) is dict
             and set(request) == {'q','source','target','format'} and request['format'] == 'text'
             and (request['source'],request['target']) == (src,dst), 'wrong wire shape or direction')
        q = request['q']
        need(type(q) is str and 0 < len(q.encode('utf-8')) <= 512 and '\x00' not in q
             and digest(q.encode('utf-8')) == c['source_sha256'], 'wire source does not match receipt')
        encoded = entry['response_hex']
        need(type(encoded) is str and 0 < len(encoded) <= 2*1024*1024
             and len(encoded)%2 == 0 and re.fullmatch('[0-9a-f]+', encoded), 'invalid response bytes')
        raw = bytes.fromhex(encoded)
        h = digest(raw)
        need(h == entry['response_sha256'] == c['response_sha256'], 'wire response hash mismatch')
        response = strict(raw)
        need(type(response) is dict and set(response) == {'translatedText'}, 'response shape mismatch')
        t = response['translatedText']
        need(type(t) is str and 0 < len(t) <= 200000 and bool(t.strip()) and '\x00' not in t
             and digest(t.encode('utf-8')) == c['translation_sha256'], 'wire translated text does not match receipt')
        raw_hashes.append(h)
    need(raw_hashes == row['observed_response_sha256'], 'runtime response sequence mismatch')
    return {'direction': direction, 'remote': len(remote), 'literal': len(chunks)-len(remote),
            'source_sha256': manifest['source_sha256']}


def audit(root):
    summary = strict(read(root / 'paired-summary.json'))
    need(summary['status'] == 'PAIRED_APPLICATION_PATH_PASS', 'paired execution did not pass')
    results = {}
    for arm, schema in (('baseline','carr-translation-job/6'), ('candidate','carr-translation-job/9')):
        need(summary['schemas'][arm] == [schema,schema], 'wrong schema')
        report = strict(read(root / arm / 'runtime-evidence.json'))
        need(report['status'] == 'APPLICATION_PATH_PASS' and tuple(r['direction'] for r in report['directions']) == DIRECTIONS, 'runtime direction inventory')
        wire = [strict(line) for line in read(root / (arm+'-wire.jsonl')).splitlines()]
        results[arm] = []
        offset = 0
        for row in report['directions']:
            count = row['posts']
            need(type(count) is int and count >= 2, 'invalid count')
            results[arm].append(audit_direction(root / arm / row['direction'], row['direction'], row, wire[offset:offset+count]))
            offset += count
        need(offset == len(wire), 'extra wire records')
    need([r['source_sha256'] for r in results['baseline']] == [r['source_sha256'] for r in results['candidate']], 'comparison originals differ')
    return {'status':'PASS', 'scope':'wire/export internal consistency only', 'arms':results, 'linguistic_quality':'NOT_RUN'}


class Tests(unittest.TestCase):
    def fixture(self, folder):
        def h(s): return digest(s.encode())
        contents = {name: b'fixture' for name in FILES}
        contents['original.txt'] = b'first | second'
        contents['translated.txt'] = 'перший | другий'.encode()
        for name, raw in contents.items(): (folder/name).write_bytes(raw)
        files = {name:digest(raw) for name,raw in contents.items()}
        chunks, wire = [], []
        for i,(q,t) in enumerate((('first','перший'),(' | ',' | '),('second','другий'))):
            c = dict(index=i,source_sha256=h(q),translation_sha256=h(t),operation_id=None,request_hash=None,response_sha256=None)
            if i != 1:
                raw = json.dumps({'translatedText':t},ensure_ascii=False).encode()
                c.update(operation_id=str(i),request_hash=h(q+'request'),response_sha256=digest(raw))
                wire.append(dict(request=dict(q=q,source='en',target='uk',format='text'),response_hex=raw.hex(),response_sha256=digest(raw)))
            chunks.append(c)
        manifest = dict(schema='carr-translation-export/4',source_language='en',target_language='uk',source_is_immutable=True,quotation_authority=False,files=files,source_sha256=files['original.txt'],chunks=chunks)
        row = dict(direction='en-uk',files=files,source_sha256=files['original.txt'],posts=2,accepted_before_resume=1,observed_response_sha256=[w['response_sha256'] for w in wire])
        return manifest,row,wire

    def test_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp); m,r,w = self.fixture(folder)
            (folder/'translation-provenance.json').write_text(json.dumps(m),encoding='utf-8')
            self.assertEqual(audit_direction(folder,'en-uk',r,w)['remote'],2)

    def test_pair_and_extra(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            summary = {'status':'PAIRED_APPLICATION_PATH_PASS', 'schemas':{}}
            for arm, schema in (('baseline','carr-translation-job/6'), ('candidate','carr-translation-job/9')):
                summary['schemas'][arm] = [schema,schema]
                rows, wire = [], []
                for direction in DIRECTIONS:
                    folder = root/arm/direction
                    folder.mkdir(parents=True)
                    m,r,w = self.fixture(folder)
                    src,dst = direction.split('-')
                    m.update(source_language=src,target_language=dst)
                    r['direction'] = direction
                    for entry in w: entry['request'].update(source=src,target=dst)
                    (folder/'translation-provenance.json').write_text(json.dumps(m),encoding='utf-8')
                    rows.append(r); wire.extend(w)
                (root/arm/'runtime-evidence.json').write_text(json.dumps({'status':'APPLICATION_PATH_PASS','directions':rows}),encoding='utf-8')
                (root/(arm+'-wire.jsonl')).write_text(''.join(json.dumps(w)+'\n' for w in wire),encoding='utf-8')
            (root/'paired-summary.json').write_text(json.dumps(summary),encoding='utf-8')
            result = audit(root)
            self.assertEqual(sum(r['remote'] for arm in result['arms'].values() for r in arm),8)
            with (root/'candidate-wire.jsonl').open('a',encoding='utf-8') as stream:
                stream.write(json.dumps(wire[0])+'\n')
            with self.assertRaisesRegex(ValueError,'extra wire'): audit(root)

    def test_mutations(self):
        for mutation in ('source','pair','order','duplicate','literal','raw','translated','extra','missing','file','pause','duplicate_json','nonfinite','extra_field'):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as tmp:
                folder=Path(tmp); m,r,w=self.fixture(folder)
                if mutation=='source': w[0]['request']['q']='other'
                elif mutation=='pair': w[0]['request']['target']='en'
                elif mutation=='order': w.reverse()
                elif mutation=='duplicate': m['chunks'][2]['operation_id']=m['chunks'][0]['operation_id']
                elif mutation=='literal': m['chunks'][1]['translation_sha256']='a'*64
                elif mutation=='raw': w[0]['response_hex']='00'
                elif mutation=='extra': w.append(deepcopy(w[0]))
                elif mutation=='missing': w.pop()
                elif mutation=='file': (folder/'translated.txt').write_bytes(b'tampered')
                elif mutation=='pause': r['accepted_before_resume']=True
                else:
                    raw={'translated':b'{"translatedText":"different"}', 'duplicate_json':b'{"translatedText":"a","translatedText":"b"}', 'nonfinite':b'{"translatedText":NaN}', 'extra_field':b'{"translatedText":"a","extra":1}'}[mutation]
                    h=digest(raw); w[0].update(response_hex=raw.hex(),response_sha256=h); m['chunks'][0]['response_sha256']=h; r['observed_response_sha256'][0]=h
                (folder/'translation-provenance.json').write_text(json.dumps(m),encoding='utf-8')
                with self.assertRaises(ValueError): audit_direction(folder,'en-uk',r,w)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    print(json.dumps(audit(parser.parse_args().root),ensure_ascii=False,indent=2))
