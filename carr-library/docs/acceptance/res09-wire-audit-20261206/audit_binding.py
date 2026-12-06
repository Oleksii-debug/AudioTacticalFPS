"""Post-hoc receipt-to-export binding for the paired Hy-MT3 synthetic probe.

Uses the prior wire audit, and the canonical c03bda0 export contract. It does
not authenticate a wholly forged evidence bundle or assess language quality.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from audit_wire import audit, audit_direction, digest, need, read, strict, FILES, DIRECTIONS

PREFIX = 'MACHINE TRANSLATION DERIVATIVE; NOT SOURCE QUOTATION AUTHORITY\n\n'
START, MID = 'ORIGINAL\n', '\nTRANSLATION\n'
POLICY = 'restore missing source whitespace at artificial chunk seams; stored receipts unchanged'


def h(text):
    return digest(text.encode('utf-8'))


def decode(path):
    return read(path).decode('utf-8')


def source_chunks(original, bilingual, receipts, wire):
    """Use immutable original + exact wire + hash-disambiguated literal markers."""
    need(0 < len(original) <= 2_000_000 and 0 < len(receipts) <= 100_000,
         'source/receipt bound')
    need(bilingual.startswith(PREFIX), 'bilingual header changed')
    offset, cursor, remote = len(PREFIX), 0, iter(wire)
    pairs = []
    for i, row in enumerate(receipts):
        marker = ('\n\n' if i else '') + START
        need(bilingual.startswith(marker, offset), 'bilingual record header changed')
        offset += len(marker)
        literal = row['operation_id'] is None
        if literal:
            # The marker is not escaped by the product. Search only candidates
            # within the identical source prefix; hash distinguishes embedded markers.
            search = offset
            for _ in range(4096):
                end = bilingual.find(MID, search)
                need(end >= offset, 'literal delimiter missing')
                length = end-offset
                if length == 0:
                    search = end+1
                    continue
                need(0 < length <= len(original)-cursor and
                     bilingual.startswith(original[cursor:cursor+length], offset),
                     'literal source mismatch')
                part = original[cursor:cursor+length]
                if h(part) == row['source_sha256']:
                    break
                search = end+1
            else:
                raise ValueError('literal delimiter ambiguity bound')
            target = part
        else:
            entry = next(remote)
            part = entry['request']['q']
            target = strict(bytes.fromhex(entry['response_hex']))['translatedText']
        need(original.startswith(part, cursor) and part and
             h(part) == row['source_sha256'] and h(target) == row['translation_sha256'],
             'receipt does not bind immutable original/output')
        expected = part + MID + target
        need(bilingual.startswith(expected, offset), 'bilingual record changed')
        offset += len(expected)
        cursor += len(part)
        pairs.append((part, target, literal))
    need(cursor == len(original) and offset == len(bilingual) and next(remote, None) is None,
         'unaccounted original/bilingual/wire data')
    return pairs


def join_outputs(pairs):
    out = []
    for i, (source, target, _) in enumerate(pairs):
        if i and pairs[i-1][1] and target and not pairs[i-1][1][-1].isspace() and not target[0].isspace():
            previous = pairs[i-1][0]
            out.extend((previous[len(previous.rstrip()):], source[:len(source)-len(source.lstrip())]))
        out.append(target)
    return ''.join(out)


def structured_binding(payload, manifest, original, translated, pairs):
    need(payload['schema'] == 'carr-structured-translation-export/1' and
         payload['source_is_immutable'] is True and payload['quotation_authority'] is False,
         'structured authority changed')
    need(manifest['chunk_join_policy'] == POLICY, 'unknown or missing join policy')
    docs = payload['documents']
    need(type(docs) is list and len(docs) == manifest['documents'] == 2,
         'document inventory changed')
    source_docs, translated_docs, cursor = [], [], 0
    for i, doc in enumerate(docs):
        if i:
            need(cursor < len(pairs) and pairs[cursor] == ('\n\n','\n\n',True),
                 'document separator changed')
            cursor += 1
        need(type(doc['sections']) is list and doc['sections'], 'missing sections')
        source_parts, target_parts = [], []
        for row in doc['sections']:
            source, target = row['text'], row['translated']
            need(type(source) is str and bool(source) and type(target) is str and
                 row['kind'] in ('literal', 'paragraph', 'heading'), 'bad section')
            start, pos = cursor, 0
            while pos < len(source):
                need(cursor < len(pairs), 'missing section receipt')
                part, _, literal = pairs[cursor]
                need(source.startswith(part, pos) and literal == (row['kind'] == 'literal' or not part.strip()),
                     'receipt crosses source section or literal boundary')
                pos += len(part)
                cursor += 1
            need(join_outputs(pairs[start:cursor]) == target, 'translated section changed')
            source_parts.append(source); target_parts.append(target)
        source_docs.append(''.join(source_parts)); translated_docs.append(''.join(target_parts))
    need(cursor == len(pairs) and '\n\n'.join(source_docs) == original and
         '\n\n'.join(translated_docs) == translated and len(translated) <= 8_000_000,
         'structured original/derivative mismatch')
    structure = {'schema':'carr-translation-structure/1','documents':deepcopy(docs)}
    for doc in structure['documents']:
        for row in doc['sections']:
            del row['translated']
    canonical = json.dumps(structure, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    need(h(canonical) == manifest['structure_sha256'], 'structure identity changed')


def narration_binding(narration, original, translated):
    edits = [] if original == translated else [dict(start=0,end=len(original),before=original,after=translated,
             reason='Machine translation derivative; not a source quotation',substitutions=[])]
    expected = dict(kind='research-narration-draft', version=1, source_id='translation-source:'+h(original),
                    source_text=original, source_sha256=h(original), reading_sha256=h(translated), edits=edits)
    # Compare canonical encodings, not Python's bool == int coercion.
    need(json.dumps(narration,sort_keys=True,allow_nan=False) == json.dumps(expected,sort_keys=True,allow_nan=False),
         'narration provenance or reading changed')


def bind(folder, direction, row, wire):
    audit_direction(folder, direction, row, wire)
    manifest = strict(read(folder/'translation-provenance.json'))
    original, translated = decode(folder/'original.txt'), decode(folder/'translated.txt')
    pairs = source_chunks(original, decode(folder/'bilingual.txt'), manifest['chunks'], wire)
    structured_binding(strict(read(folder/'structured-translation.json')), manifest, original, translated, pairs)
    narration_binding(strict(read(folder/'translation.narration.json')), original, translated)
    return {'direction':direction,'receipts':len(pairs),'source_sha256':h(original),'translation_sha256':h(translated)}


def bind_pair(root):
    audit(root)
    result = {}
    for arm in ('baseline','candidate'):
        report = strict(read(root/arm/'runtime-evidence.json'))
        wire = [strict(line) for line in read(root/(arm+'-wire.jsonl')).splitlines()]
        offset=0; result[arm]=[]
        for row in report['directions']:
            count=row['posts']; direction=row['direction']
            result[arm].append(bind(root/arm/direction,direction,row,wire[offset:offset+count]))
            offset += count
        need(offset == len(wire),'unaccounted wire')
    return {'status':'PASS','scope':'retained wire, original, bilingual, structured JSON and narration content binding; HTML hash only',
            'arms':result,'linguistic_quality':'NOT_RUN'}


class Tests(unittest.TestCase):
    def fixture(self, folder, direction='en-uk'):
        src,dst=direction.split('-')
        # Two documents, embedded delimiter in literal, split translated paragraph,
        # missing seam space must be restored without changing stored receipts.
        literal='\nTRANSLATION\nKEEP_LITERAL_42\n'
        pairs=[('First ','Перше',False),('second.','друге.',False),(literal,literal,True),
               ('\n\n','\n\n',True),('Third','Третє',False)]
        if src=='uk':
            pairs=[(t,q,l) for q,t,l in pairs]
            # Preserve the source seam in the reversed fixture.
            pairs[0]=('Перше ','First',False)
            pairs[1]=('друге.','second.',False)
        def section(kind,text,translated):return dict(kind=kind,level=0,text=text,origin=None,translated=translated)
        docs=[dict(title='One',kind='selected-text',context=None,sections=[section('paragraph',''.join(p[0] for p in pairs[:2]),join_outputs(pairs[:2])),section('literal',literal,literal)]),
              dict(title='Two',kind='selected-text',context=None,sections=[section('paragraph',pairs[-1][0],pairs[-1][1])])]
        original=''.join(p[0] for p in pairs); translated='\n\n'.join(''.join(s['translated'] for s in d['sections']) for d in docs)
        structure={'schema':'carr-translation-structure/1','documents':deepcopy(docs)}
        for d in structure['documents']:
            for s in d['sections']:del s['translated']
        manifest=dict(schema='carr-translation-export/4',source_language=src,target_language=dst,source_is_immutable=True,quotation_authority=False,
                      source_sha256=h(original),documents=2,chunk_join_policy=POLICY,structure_sha256=h(json.dumps(structure,ensure_ascii=False,sort_keys=True,separators=(',',':'))),chunks=[])
        wire=[]
        for i,(q,t,l) in enumerate(pairs):
            c=dict(index=i,source_sha256=h(q),translation_sha256=h(t),operation_id=None,request_hash=None,response_sha256=None)
            if not l:
                raw=json.dumps({'translatedText':t},ensure_ascii=False).encode(); d=digest(raw)
                c.update(operation_id=str(i),request_hash=h(q+'request'),response_sha256=d)
                wire.append(dict(request=dict(q=q,source=src,target=dst,format='text'),response_hex=raw.hex(),response_sha256=d))
            manifest['chunks'].append(c)
        narration=dict(kind='research-narration-draft',version=1,source_id='translation-source:'+h(original),source_text=original,source_sha256=h(original),reading_sha256=h(translated),edits=[dict(start=0,end=len(original),before=original,after=translated,reason='Machine translation derivative; not a source quotation',substitutions=[])])
        payload=dict(schema='carr-structured-translation-export/1',documents=docs,source_is_immutable=True,quotation_authority=False)
        values={'original.txt':original,'translated.txt':translated,'bilingual.txt':PREFIX+'\n\n'.join(START+q+MID+t for q,t,_ in pairs),
                'structured-translation.json':json.dumps(payload,ensure_ascii=False),'translation.narration.json':json.dumps(narration,ensure_ascii=False),'structured-bilingual.html':'synthetic hash-only HTML'}
        for name,value in values.items():(folder/name).write_bytes(value.encode())
        manifest['files']={name:digest(read(folder/name)) for name in FILES}
        row=dict(direction=direction,files=dict(manifest['files']),source_sha256=h(original),posts=len(wire),accepted_before_resume=1,observed_response_sha256=[w['response_sha256'] for w in wire])
        self.seal(folder,manifest,row)
        return manifest,row,wire

    def seal(self, folder, manifest, row):
        manifest['files']={name:digest(read(folder/name)) for name in FILES}
        row['files']=dict(manifest['files'])
        (folder/'translation-provenance.json').write_bytes(json.dumps(manifest,ensure_ascii=False).encode())

    def test_valid_both_directions(self):
        for direction in DIRECTIONS:
            with self.subTest(direction=direction), tempfile.TemporaryDirectory() as tmp:
                folder=Path(tmp); m,r,w=self.fixture(folder,direction)
                self.assertEqual(bind(folder,direction,r,w)['receipts'],5)

    def test_resealed_mutations(self):
        for direction in DIRECTIONS:
            for mutation in ('bilingual','translated','narration','narration_bool','structured','section_source','literal','structure_hash','join_policy','original_tail','document_boundary','section_swap'):
                with self.subTest(direction=direction,mutation=mutation), tempfile.TemporaryDirectory() as tmp:
                    folder=Path(tmp); m,r,w=self.fixture(folder,direction)
                    if mutation in ('bilingual','translated'):
                        path=folder/(mutation+'.txt'); path.write_bytes(read(path)+b' changed')
                    elif mutation.startswith('narration'):
                        path=folder/'translation.narration.json'; val=strict(read(path)); val['version']=True if mutation.endswith('bool') else 2; path.write_bytes(json.dumps(val).encode())
                    elif mutation=='structure_hash':m['structure_sha256']='a'*64
                    elif mutation=='join_policy':m['chunk_join_policy']='unknown'
                    elif mutation=='original_tail':
                        path=folder/'original.txt'; path.write_bytes(read(path)+b'extra'); m['source_sha256']=r['source_sha256']=digest(read(path))
                    else:
                        path=folder/'structured-translation.json'; val=strict(read(path)); sec=val['documents'][0]['sections']
                        if mutation=='structured':sec[0]['translated']+='extra'
                        elif mutation=='section_source':sec[0]['text']+='extra'
                        elif mutation=='literal':sec[1]['translated']='changed'
                        elif mutation=='document_boundary':val['documents'].reverse()
                        else:sec.reverse()
                        path.write_bytes(json.dumps(val,ensure_ascii=False).encode())
                    self.seal(folder,m,r)
                    # Demonstrate the previous hash/wire-only admission accepts each resealed variant.
                    self.assertEqual(audit_direction(folder,direction,r,w)['remote'],3)
                    with self.assertRaises(ValueError):bind(folder,direction,r,w)

    def test_whitespace_part(self):
        pairs = [('A','X',False),(' ',' ',True),('B','Y',False),('\n\n','\n\n',True),('C','Z',False)]
        def doc(title, source, target):
            return dict(title=title,kind='selected-text',context=None,sections=[dict(kind='paragraph',level=0,text=source,origin=None,translated=target)])
        docs=[doc('One','A B','X Y'),doc('Two','C','Z')]
        structure={'schema':'carr-translation-structure/1','documents':deepcopy(docs)}
        for d in structure['documents']:
            for row in d['sections']:del row['translated']
        m=dict(chunk_join_policy=POLICY,documents=2,structure_sha256=h(json.dumps(structure,ensure_ascii=False,sort_keys=True,separators=(',',':'))))
        payload=dict(schema='carr-structured-translation-export/1',documents=docs,source_is_immutable=True,quotation_authority=False)
        structured_binding(payload,m,'A B\n\nC','X Y\n\nZ',pairs)

    def test_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); summary={'status':'PAIRED_APPLICATION_PATH_PASS','schemas':{}}
            for arm,schema in (('baseline','carr-translation-job/6'),('candidate','carr-translation-job/9')):
                summary['schemas'][arm]=[schema,schema]; rows=[]; wire=[]
                for direction in DIRECTIONS:
                    folder=root/arm/direction; folder.mkdir(parents=True)
                    _,r,w=self.fixture(folder,direction); rows.append(r); wire.extend(w)
                (root/arm/'runtime-evidence.json').write_bytes(json.dumps({'status':'APPLICATION_PATH_PASS','directions':rows}).encode())
                (root/(arm+'-wire.jsonl')).write_bytes(''.join(json.dumps(w)+'\n' for w in wire).encode())
            (root/'paired-summary.json').write_bytes(json.dumps(summary).encode())
            self.assertEqual(sum(r['receipts'] for arm in bind_pair(root)['arms'].values() for r in arm),20)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('root',type=Path)
    print(json.dumps(bind_pair(parser.parse_args().root),ensure_ascii=False,indent=2))
