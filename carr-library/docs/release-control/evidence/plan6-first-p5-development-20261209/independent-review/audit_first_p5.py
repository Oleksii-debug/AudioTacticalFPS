"""Read original P5 artifacts; never import or execute product/model code.

This is a mechanical provenance/arithmetic audit of one declared development
attempt. It cannot certify semantic quality, native traffic, or product latency.
Only the Python standard library is used. The sole output is a new audit JSON.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha1, sha256
import io
import json
import math
import ntpath
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import zipfile

SOURCE = '13ebb5f303ad571d7b6e1c285562437160563bf1'
SOURCE_TREE = '1f1c282e8d1e299530d55b16870d88174e41e4d0'
BASE = '9f0bdb81fe39be00d40fde9d22b8bd9d82fdd645'
BASE_TREE = 'fdd07f514ae285794ae0be5edfc55db4002f47db'
RUN = 48429811763
BRANCH = 'res11/plan6-p5-joint-development-20261209'
WORKFLOW = '.github/workflows/res11-p5-joint-development.yml'
PREFIX = 'carr-library/'
PROTOCOL = PREFIX + 'docs/acceptance/res11-p5-development-20261209/PROTOCOL.json'
FIXTURE = PREFIX + 'tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json'
OLD = PREFIX + 'docs/release-control/evidence/plan6-first-p4-development-20261209/first029cf/'
ARCHIVE = PREFIX + 'docs/release-control/evidence/plan6-first-p5-publisher-metadata-20261209/'
HASHES = {
    FIXTURE: '3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683',
    OLD + 'features.json': '3f415d80e5ef7f9a9471e3f3e34b93e01906930544d0e6419c9dfc7a5da367bb',
    OLD + 'selection.json': 'd163b4fc8aa04e00375fdb487d12e6ade78240c89d056a2bcb2d6245d2c8cdce',
    PROTOCOL: '577c9a71f4147994bae08dbc6d7cf037b5ad0984b8679c4f308ebffa9e6cde8b',
    WORKFLOW: '183fafb4874cc33f016de3188133e51b41ab27d690e712868664b8b67805c035',
}
ADDED = {
    WORKFLOW: '76a560524dec2ea9716b952eaf3eb27d228a53e5',
    PROTOCOL: 'b71906343963aa1d3d5d1238e5521abca51ad656',
    PREFIX+'docs/acceptance/res11-p5-development-20261209/REVIEW-NOTES.md': '4624f16d486e057eab244030491bb2eb99175a03',
    PREFIX+'docs/acceptance/res11-p5-development-20261209/root-workflow-review.json': '5324f8de2c66b3e2f89a96dfed72ca4e4bf85c22',
    ARCHIVE+'README.md': '29edb2c90c5a0f84dff5cab710324ecf4c6d7bdf',
    ARCHIVE+'intake.json': '95fb234d8fb0074a88ff2386304df41fd0978e12',
    ARCHIVE+'jobs.json': '3453809d0f16e428ddf4d0b1fbbe0e4bcdce6aae',
    ARCHIVE+'metadata-receipt.json': 'fadcb03bd04dce59dc661e717c938f05ed7983cf',
    ARCHIVE+'original.zip': '1859b13528c6884897d5de84b32e4d5ab5221734',
    ARCHIVE+'run.json': '62d9e416e8d7c88f30f996ed4f7e5f7dbf97ade7',
    PREFIX+'scripts/acquire_p5_development.py': '81e56a43783368f56e2c5941342ddae3ac145fb3',
    PREFIX+'scripts/plan6_p5_development.py': '6cd867ee8320559fad84db9912fc0ee45a0f8516',
    PREFIX+'src/carr_library/semantic_p5.py': 'c8621aea63b098669ab2f38d15d0f1ba6c92d3c5',
    PREFIX+'src/carr_library/semantic_p5_registry.py': 'ee65a17e250bafb7ef39700c89f22a5d6aba3526',
    PREFIX+'tests/search/test_plan6_p5_acquisition.py': 'a56c9512447f527a58cf6a7ee4c91f1372b91f8c',
    PREFIX+'tests/search/test_plan6_p5_development.py': '860dec040bc1852146a2e73f2d4f8c2dffa5f1e9',
    PREFIX+'tests/search/test_plan6_p5_pair_scorer.py': '9468897f5270394dd3f52e7e1ff942dab09160a9',
}
EXTRAS = {FIXTURE, OLD+'features.json', OLD+'selection.json', PROTOCOL, WORKFLOW} | {
    PREFIX+name for name in (
        'scripts/plan6_p5_development.py', 'scripts/acquire_p5_development.py',
        'scripts/plan6_p4_development.py', 'scripts/observe_selected_query_development.py',
        'tests/search/test_plan6_p5_pair_scorer.py',
        'tests/search/test_plan6_p5_development.py', 'tests/search/test_plan6_p5_acquisition.py')}
HOSTS = {'huggingface.co', 'cdn-lfs.huggingface.co', 'cdn-lfs-us-1.huggingface.co',
         'cdn-lfs-eu-1.huggingface.co', 'cas-bridge.xethub.hf.co', 'us.aws.cdn.hf.co', 'us.gcp.cdn.hf.co'}
ARTIFACT_NAMES = {
    'windows-source': 'res11-p5-development-source-windows-2022-'+SOURCE,
    'ubuntu-source': 'res11-p5-development-source-ubuntu-24.04-'+SOURCE,
    'development': 'res11-p5-first-development-'+SOURCE,
    'resource-failure': 'res11-p5-first-resource-failure-'+SOURCE,
}


class AuditError(ValueError):
    pass


def require(value, message):
    if not value:
        raise AuditError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def same(actual, expected, label):
    require(canonical(actual) == canonical(expected), label+' differs')


def decode(raw):
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            require(key not in obj, 'Duplicate JSON key: '+key)
            obj[key] = value
        return obj
    def constant(value):
        raise AuditError('Nonfinite JSON constant: '+value)
    value = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique,
                       parse_constant=constant)
    canonical(value)  # Also rejects overflowed exponents and invalid Unicode.
    return value


def read(path, limit=32*1024*1024):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), 'Missing regular input: '+str(path))
    require(path.stat().st_size <= limit, 'Input byte bound: '+str(path))
    raw = path.read_bytes()
    require(len(raw) <= limit, 'Input grew beyond bound: '+str(path))
    return raw


def finite(value, low=None, high=None):
    require(type(value) in (int, float) and math.isfinite(value), 'Invalid finite number')
    require((low is None or value >= low) and (high is None or value <= high), 'Numeric bound')
    return float(value)


def integer(value, low, high):
    require(type(value) is int and low <= value <= high, 'Invalid bounded integer')
    return value


def blob(raw):
    return sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()


def safe_path(name):
    require(type(name) is str and name and '\\' not in name and '\0' not in name,
            'Invalid archive/tree path')
    path = PurePosixPath(name)
    require(not path.is_absolute() and all(p not in ('', '.', '..') for p in name.split('/')),
            'Unsafe archive/tree path')
    return path


def verified_tree(value, expected):
    require(type(value) is dict and value.get('sha') == expected and value.get('truncated') is False,
            'Wrong or truncated immutable Git tree')
    rows = value.get('tree')
    require(type(rows) is list and len(rows) <= 100000, 'Git tree entry bound')
    entries, children = {}, defaultdict(list)
    for row in rows:
        name = row['path']; path = safe_path(name)
        require(name not in entries and re.fullmatch('[0-9a-f]{40}', row['sha']), 'Duplicate/invalid Git entry')
        require((row['type'], row['mode']) in {('tree','040000'), ('blob','100644'),
                ('blob','100755'), ('blob','120000'), ('commit','160000')}, 'Unexpected Git entry mode')
        entries[name] = row
        parent = path.parent.as_posix(); parent = '' if parent == '.' else parent
        children[parent].append(row)
    for parent in children:
        require(not parent or parent in entries and entries[parent]['type'] == 'tree', 'Missing Git parent tree')
    for directory in ['']+[name for name,row in entries.items() if row['type']=='tree']:
        ordered = sorted(children[directory], key=lambda r: PurePosixPath(r['path']).name.encode()+
                         (b'/' if r['type']=='tree' else b''))
        payload = b''.join(r['mode'].lstrip('0').encode()+b' '+PurePosixPath(r['path']).name.encode()+
                           b'\0'+bytes.fromhex(r['sha']) for r in ordered)
        digest = sha1(b'tree '+str(len(payload)).encode()+b'\0'+payload).hexdigest()
        require(digest == (expected if not directory else entries[directory]['sha']),
                'Git Merkle reconstruction failed: '+directory)
    return entries


class Authority:
    def __init__(self, manifest):
        self.root = Path(manifest['source_directory'])
        self.overrides = manifest.get('source_overrides', {})
        self.cache = {}
        self.tree = verified_tree(decode(read(manifest['source_tree'])), SOURCE_TREE)
        base = verified_tree(decode(read(manifest['base_tree'])), BASE_TREE)
        leaves = lambda t: {name:(r['type'],r['mode'],r['sha']) for name,r in t.items() if r['type']!='tree'}
        a,b = leaves(self.tree),leaves(base)
        require(set(a)-set(b) == set(ADDED) and set(b)-set(a) == set(), 'Source composition is not exactly17 additions')
        require(all(a[name]==value for name,value in b.items()), 'An existing base source path changed')
        require(all(a[name][2]==digest for name,digest in ADDED.items()), 'A frozen added blob changed')
        for name in ADDED:
            self.bytes(name)
        expected = {name for name,r in self.tree.items() if name.startswith(PREFIX+'src/carr_library/')
                    and name.endswith('.py') and r['type']=='blob'} | EXTRAS
        on_disk = {p.relative_to(self.root).as_posix() for p in (self.root/PREFIX/'src/carr_library').rglob('*.py')}
        require(on_disk == {p for p in expected if p.startswith(PREFIX+'src/carr_library/')},
                'Source directory includes missing or untracked Python sources')
        self.inventory = {name:sha256(self.bytes(name)).hexdigest() for name in sorted(expected)}
        for name,digest in HASHES.items():
            require(sha256(self.bytes(name)).hexdigest()==digest, 'Frozen content SHA mismatch: '+name)
        self.protocol = decode(self.bytes(PROTOCOL))
        self.model = self.protocol['publisher_manifest']
        self.candidate = self.protocol['candidate']
        self.model_identity = sha256(canonical(self.model)).hexdigest()
        require(self.model_identity=='7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9',
                'Publisher manifest identity changed')
        self.docs,self.queries,self.rows = self.original_rows()
        self.preflight = dict(schema='plan6-p5-preflight/1', status='PASS_PRE_MODEL', source_commit=SOURCE,
            source_sha256=self.inventory, protocol_sha256=HASHES[PROTOCOL], fixture_sha256=HASHES[FIXTURE],
            old_features_sha256=HASHES[OLD+'features.json'], old_selection_sha256=HASHES[OLD+'selection.json'],
            projection_sha256=sha256(canonical(self.rows)).hexdigest(), candidate=self.candidate,
            model_manifest=self.model, model_identity=self.model_identity, model_initializations_attempted=0,
            model_instances=0, production_activation=False, quality_acceptance='NOT_ASSESSED')

    def bytes(self, name):
        if name not in self.cache:
            safe_path(name)
            path = Path(self.overrides.get(name, self.root/name))
            raw = read(path, 8*1024*1024)
            require(name in self.tree and self.tree[name]['type']=='blob' and blob(raw)==self.tree[name]['sha'],
                    'Local source differs from immutable Git blob: '+name)
            self.cache[name] = raw
        return self.cache[name]

    def original_rows(self):
        fixture = decode(self.bytes(FIXTURE)); old = decode(self.bytes(OLD+'features.json'))
        selected = decode(self.bytes(OLD+'selection.json'))
        docs, queries = fixture['documents'],fixture['queries']
        require(fixture['schema']=='carr-retrieval-gold/1' and len(docs)==16 and len(queries)==24,
                'Original fixture denominators changed')
        require(old['schema']=='plan6-p4-development-features/1' and old['status']=='COMPLETE'
                and old['source_commit']=='029cf0d5b2d96f5f927485bd6c7d32fbc23bdf66', 'Old authority changed')
        same(old['p3_prediction_parity'],dict(status='MATCH',complete=384,admitted=89,rejected=295),'Old P3 parity')
        rows=[]
        for qi,query in enumerate(queries,1):
            for di,doc in enumerate(docs,1):
                positive=doc['id'] in query['relevant']; prior=old['scopes'][len(rows)]
                row=dict(ordinal=len(rows)+1,query_ordinal=qi,document_ordinal=di,document_id=doc['id'],
                    language=query['language'],positive=positive,query_sha256=sha256(query['text'].encode()).hexdigest(),
                    source_sha256=sha256(doc['text'].encode()).hexdigest(),
                    subgroup='positive' if positive else 'wrong-edition' if query['relevant'] else 'original-negative')
                for key,value in row.items(): same(prior[key],value,'Original row '+key)
                require(prior['status']=='COMPLETE' and type(prior['lexical']) is bool,'Incomplete old row')
                row.update(lexical=prior['lexical'],whole_cosine=prior['whole_cosine'],
                    p3_admitted=bool(prior['lexical'] or prior['whole_cosine']>=.25 and prior['context_coverage']>=.21),
                    p4_admitted=bool(prior['lexical'] or prior['whole_cosine']>=.25 and prior['context_coverage']>=.21
                                     and prior['atomic_coverage']>=.335))
                rows.append(row)
        same(dict(Counter(r['subgroup'] for r in rows)),{'positive':36,'wrong-edition':156,'original-negative':192},'Original classes')
        require(all(sum(r['positive'] and r['language']==lang for r in rows)==12 for lang in ('uk','en','sk')),
                'Original language positives')
        require(sum(r['p3_admitted'] for r in rows)==89 and sum(r['p4_admitted'] for r in rows)==88,'Historical P3/P4 counts')
        same([r['p4_admitted'] for r in rows],selected['selected']['predictions'],'Historical P4 bits')
        return docs,queries,rows


class OriginalZip:
    def __init__(self, kind, path, metadata):
        require(kind in ARTIFACT_NAMES and metadata['name']==ARTIFACT_NAMES[kind], 'Wrong original artifact name')
        integer(metadata['id'],1,10**15)
        binding=metadata['workflow_run']
        require(binding['id']==RUN and binding['head_sha']==SOURCE and binding['head_branch']==BRANCH,
                'Artifact belongs to another workflow execution')
        self.raw=read(path,256*1024*1024); digest=sha256(self.raw).hexdigest()
        require(type(metadata['size_in_bytes']) is int and len(self.raw)==metadata['size_in_bytes']
                and metadata['digest']=='sha256:'+digest,'Original ZIP/API size or digest mismatch')
        self.data={}; self.members=[]
        with zipfile.ZipFile(io.BytesIO(self.raw)) as archive:
            infos=archive.infolist(); require(len(infos)<=4096,'Archive entry bound')
            require(sum(i.file_size for i in infos)<=256*1024*1024,'Archive expanded bound')
            names=set()
            for info in infos:
                name=info.filename.rstrip('/') if info.is_dir() else info.filename; safe_path(name)
                require(name not in names and not info.flag_bits&1,'Duplicate/encrypted ZIP member'); names.add(name)
                require(not stat.S_ISLNK(info.external_attr>>16),'ZIP symlink')
                if info.is_dir(): continue
                require(info.file_size<=160*1024*1024,'Archive member byte bound')
                h=sha256(); size=0; chunks=[]
                with archive.open(info) as stream:
                    while True:
                        block=stream.read(1024*1024)
                        if not block: break
                        size+=len(block); require(size<=info.file_size,'Archive member overflow'); h.update(block)
                        if info.file_size<=8*1024*1024: chunks.append(block)
                require(size==info.file_size,'Archive truncated member')
                self.members.append(dict(path=name,bytes=size,sha256=h.hexdigest(),crc32=f'{info.CRC:08x}'))
                if info.file_size<=8*1024*1024: self.data[name]=b''.join(chunks)
        self.summary=dict(kind=kind,id=metadata['id'],name=metadata['name'],bytes=len(self.raw),sha256=digest,
                          api_digest='MATCH',all_member_crc='PASS',members=self.members)

    def bytes(self,name):
        require(name in self.data,'Required original ZIP member absent: '+name)
        return self.data[name]

    def json(self,name): return decode(self.bytes(name))


def graph_contract(value):
    require(type(value) is dict and set(value)=={'inputs','outputs','providers'},'Graph envelope')
    inputs,outputs=value['inputs'],value['outputs']
    require(type(inputs) is list and type(outputs) is list,'Graph tensors')
    for row in inputs+outputs:
        require(type(row) is dict and set(row)=={'name','type','shape'} and type(row['name']) is str
                and type(row['type']) is str and type(row['shape']) is list,'Graph tensor metadata')
    names=[r['name'] for r in inputs]
    require(len(names)==len(set(names)) and set(names) in ({'input_ids','attention_mask'},
            {'input_ids','attention_mask','token_type_ids'}),'Graph input names')
    for row in inputs:
        require(row['type']=='tensor(int64)' and len(row['shape'])==2,'Graph input shape/type')
        for dim in row['shape']: require(dim is None or type(dim) is str or type(dim) is int and dim>0,'Graph dimension')
        require(type(row['shape'][0]) is not int or row['shape'][0]==1,'Native batch is not1')
        require(type(row['shape'][1]) is not int,'Graph has fixed/padded sequence shape')
    require(len(outputs)==1 and outputs[0]['name']=='logits' and outputs[0]['type']=='tensor(float)', 'Graph output')
    shape=outputs[0]['shape']; require(len(shape)==2 and type(shape[1]) is int and shape[1]==1,'Graph scalar shape')
    require(shape[0] is None or type(shape[0]) is str or type(shape[0]) is int and shape[0]==1,'Graph output batch')
    same(value['providers'],['CPUExecutionProvider'],'CPU provider')


def arithmetic(rows):
    require(len(rows)==384,'Partial denominator cannot be selected')
    scores=[finite(r['anchors'][0]['score']) for r in rows]
    positive=[s for r,s in zip(rows,scores) if r['positive']]
    require(len(positive)==36,'Wrong positive denominator')
    tau=min(positive)
    predicted=[r['lexical'] or (r['whole_cosine']>=.25 and score>=tau) for r,score in zip(rows,scores)]
    counts={}
    for language in ('overall','uk','en','sk'):
        pairs=[(r,p) for r,p in zip(rows,predicted) if language=='overall' or r['language']==language]
        counts[language]=dict(positive=sum(r['positive'] for r,p in pairs),
            retained_positive=sum(r['positive'] and p for r,p in pairs),negative=sum(not r['positive'] for r,p in pairs),
            admitted_negative=sum(not r['positive'] and p for r,p in pairs))
    feasible=counts['overall']['retained_positive']==36 and counts['overall']['admitted_negative']<=53
    return dict(schema='plan6-p5-development-selection/1',
        status='CANDIDATE_REQUIRES_ACTUAL_REPLAY' if feasible else 'NO_FEASIBLE_CANDIDATE',
        rule='highest inclusive scalar cutoff retaining all36 old positives; no negative-label choice',
        cutoff=tau,cutoff_hex=tau.hex(),cutoff_witness_ordinals=[r['ordinal'] for r,s in zip(rows,scores) if r['positive'] and s==tau],
        counts=counts,negative_by_subgroup={g:sum(p and r['subgroup']==g for r,p in zip(rows,predicted))
                                            for g in ('original-negative','wrong-edition')},
        original_negative_queries=len({r['query_ordinal'] for r,p in zip(rows,predicted) if p and r['subgroup']=='original-negative'}),
        wrong_edition_queries=len({r['query_ordinal'] for r,p in zip(rows,predicted) if p and r['subgroup']=='wrong-edition'}),
        predictions=predicted,admitted=sum(predicted),rejected=384-sum(predicted),
        p3_difference_ordinals=[r['ordinal'] for r,p in zip(rows,predicted) if r['p3_admitted']!=p],
        p4_difference_ordinals=[r['ordinal'] for r,p in zip(rows,predicted) if r['p4_admitted']!=p],
        negative_delta_vs_p3=counts['overall']['admitted_negative']-53,
        negative_delta_vs_p4=counts['overall']['admitted_negative']-52,
        production_readiness='NOT_READY_FOR_PRODUCTION',production_activation=False,
        quality_acceptance='NOT_ASSESSED',model_inference_performed_by_selector=False,automatic_retry=False)


def complete_features(report,authority):
    require(report.get('schema')=='plan6-p5-development-features/1' and report.get('status')=='COMPLETE','Features incomplete')
    for key in ('source_commit','source_sha256','protocol_sha256','fixture_sha256','old_features_sha256',
                'old_selection_sha256','projection_sha256','candidate','model_manifest','model_identity'):
        same(report[key],authority.preflight[key],'Feature '+key)
    for key,value in dict(model_initializations_attempted=1,model_instances=1,scorer_calls_started=384,
            complete_prevalidated_pairs=384,source_after_sha256=authority.inventory,source_unchanged=True,
            model_after_verified=True,runtime_released=True,automatic_retry=False,production_activation=False,
            quality_acceptance='NOT_ASSESSED',versions=authority.candidate['runtime_versions'],
            python_socket_policy='BLOCKED',native_egress='NOT_MEASURED',timing_scope='DEVELOPMENT_NOT_PRODUCT_LATENCY').items():
        same(report[key],value,'Feature '+key)
    require(not any(k in report for k in ('error','resource_cleanup_error','source_after_error',
                'completion_validation_error','deadline_error')),'First failure cannot be promoted')
    graph_contract(report['graph_contract'])
    same(report['resource_sizes'],{r['local']:r['bytes'] for r in authority.model['files']},'Resource sizes')
    host=report['host']; require(type(host) is dict and set(host)=={'system','machine','logical_cpu_count'}
                and host['system']=='Windows' and host['machine'] in ('AMD64','x86_64'),'Windows host')
    integer(host['logical_cpu_count'],1,256)
    elapsed=finite(report['elapsed_seconds'],0); require(elapsed<1200,'Collection deadline')
    finite(report['load_seconds'],0,elapsed)
    rows=report['scopes']; require(type(rows) is list and len(rows)==384,'All384 first scopes required')
    total_ms=0.0
    for row,old in zip(rows,authority.rows):
        require(type(row) is dict and set(row)==set(old)|{'status','anchors','eligible_max_score'},'Scope schema')
        for key,value in old.items(): same(row[key],value,'Scope '+str(old['ordinal'])+' '+key)
        require(row['status']=='COMPLETE' and type(row['anchors']) is list and len(row['anchors'])==1,'Incomplete exact anchor')
        anchor=row['anchors'][0]
        expected=dict(window_ordinal=1,start=0,end=len(authority.docs[old['document_ordinal']-1]['text']),
            window_sha256=old['source_sha256'],query_sha256=old['query_sha256'],whole_cosine=old['whole_cosine'],
            selected_eligible=old['whole_cosine']>=.25)
        require(type(anchor) is dict and set(anchor)==set(expected)|{'score','query_tokens','source_tokens','pair_tokens','elapsed_milliseconds'},'Anchor schema')
        for key,value in expected.items(): same(anchor[key],value,'Anchor '+key)
        score=finite(anchor['score'])
        for key in ('query_tokens','source_tokens','pair_tokens'): integer(anchor[key],1,512)
        require(anchor['pair_tokens']==anchor['query_tokens']+anchor['source_tokens']+4,'Complete pair token arithmetic')
        total_ms+=finite(anchor['elapsed_milliseconds'],0,elapsed*1000)
        maximum=score if expected['selected_eligible'] else None
        require(row['eligible_max_score']==maximum and (maximum is None or type(row['eligible_max_score']) in (int,float)),
                'Ineligible/altered document maximum')
    require(total_ms<=elapsed*1000+.001,'Pair duration sum exceeds complete collection')
    return rows


def acquisition(report,authority):
    require(report['schema']=='plan6-p5-first-resource-acquisition/1' and report['status']=='VERIFIED_NO_MODEL_LOAD',
            'Acquisition did not verify its complete first bundle')
    same(report['preflight'],authority.preflight,'Acquisition preflight')
    same(report['manifest'],authority.model,'Acquisition manifest')
    for key,value in dict(source_commit=SOURCE,automatic_retry=False,model_imports=False,model_calls=0,
                          production_activation=False,model_identity=authority.model_identity).items():
        same(report[key],value,'Acquisition '+key)
    require('error' not in report and finite(report['elapsed_seconds'],0)<300,'Acquisition error/deadline')
    resources=report['resources']; require(type(resources) is list and len(resources)==6,'Six resources required')
    for record,sealed in zip(resources,authority.model['files']):
        for key,value in dict(path=sealed['path'],local=sealed['local'],status='VERIFIED',requests_started=1,
                bytes_received=sealed['bytes'],sha256=sealed['sha256'],response_status=200,
                url='https://huggingface.co/'+authority.model['repo']+'/resolve/'+authority.model['revision']+'/'+sealed['path']).items():
            same(record[key],value,'Acquired resource '+key)
        require('error' not in record and record['final_host'] in HOSTS,'Failed or foreign resource')
        require(type(record['redirects']) is list and len(record['redirects'])<=5
                and all(host in HOSTS for host in record['redirects']),'Redirect host/count')
        if record.get('content_length_header') is not None:
            length=record['content_length_header']
            require(type(length) is str and length.isascii() and length.isdecimal() and int(length)==sealed['bytes'],
                    'Content-Length differs from seal')
            same(record['content_length'],sealed['bytes'],'Content-Length byte count')


def supervisor(value,phase,child_seconds):
    for key,expected in dict(source_commit=SOURCE,phase=phase,attempts=1,status='COMPLETE',exited=True,
            completed_before_deadline=True,stop_confirmed=True,exit_code=0,retry=False,
            hard_timeout_seconds=330 if phase=='acquisition' else 1230).items():
        same(value[key],expected,'Supervisor '+key)
    integer(value['process_id'],1,2**32-1)
    elapsed=finite(value['elapsed_seconds'],0)
    require(elapsed+.001>=child_seconds,'Child duration exceeds supervisor lifetime')
    same(value['model_calls'] if phase=='acquisition' else value['maximum_native_pairs'],
         0 if phase=='acquisition' else 384,'Supervisor declared call bound')


def native_proofs(archive):
    before,after=archive.json('firewall-before.json'),archive.json('firewall-after.json')
    programs=archive.json('firewall-programs.json'); owned=archive.json('firewall-owned.json')
    require(type(programs) is list and len(programs)==2 and len(set(programs))==2
            and all(type(p) is str and ntpath.isabs(p) and ntpath.splitext(p)[1].lower()=='.exe' for p in programs),
            'Native interpreter inventory')
    require(type(owned) is list and len(owned)==2 and len(set(owned))==2
            and all(re.fullmatch('RES11-p5-job-[0-9a-f]{32}-[01]',name) for name in owned)
            and {name[:-1] for name in owned}=={owned[0][:-1]},'Owned native rule inventory')
    for proof in (before,after):
        require(proof['status']=='PASS' and proof['scope']=='actual interpreter processes; ONNX in-process'
                and proof['attempt_measurement']=='NOT_MEASURED','Native proof scope/status')
        same(sorted(proof['programs']),sorted(programs),'Native programs before/after')
        same(sorted(proof['rules']),sorted(owned),'Native rules before/after')
    profiles=archive.json('firewall-profiles-before.json')
    require(type(profiles) is list and len(profiles)==3 and {p['Name'] for p in profiles}=={'Domain','Private','Public'}
            and all(set(p)=={'Name','Enabled'} for p in profiles),'Original firewall profiles')
    same(archive.json('firewall-cleanup.json'),{'status':'PASS'},'Owned firewall restoration')


def timestamp(value): return datetime.fromisoformat(value.replace('Z','+00:00'))


def run_bindings(run,jobs):
    for key,value in dict(id=RUN,head_sha=SOURCE,head_branch=BRANCH,run_attempt=1,event='push',status='completed').items():
        same(run[key],value,'Workflow run '+key)
    require(run['path']==WORKFLOW,'Unexpected workflow path')
    rows=jobs['jobs'] if type(jobs) is dict else jobs
    require(type(rows) is list and len(rows)==3,'Complete first job inventory required')
    by_name={job['name']:job for job in rows}
    require(set(by_name)=={'source (windows-2022)','source (ubuntu-24.04)','windows-development'},'Job scope changed')
    for job in rows:
        require(job['run_id']==RUN and job['head_sha']==SOURCE and job['run_attempt']==1
                and job['status']=='completed','Job source/attempt/status')
    return by_name


def audit(manifest,report):
    authority=Authority(manifest)
    report['source_authority']=dict(commit=SOURCE,tree=SOURCE_TREE,base=BASE,base_tree=BASE_TREE,
        exact_additions=ADDED,existing_changes=0,inventory_count=len(authority.inventory),
        inventory_sha256=sha256(canonical(authority.inventory)).hexdigest(),model_identity=authority.model_identity)
    run_raw,jobs_raw=read(manifest['run']),read(manifest['jobs'])
    run,jobs=decode(run_raw),decode(jobs_raw); jobmap=run_bindings(run,jobs)
    report['api_inputs']=dict(run_sha256=sha256(run_raw).hexdigest(),jobs_sha256=sha256(jobs_raw).hexdigest(),
                              original_run_conclusion=run['conclusion'])
    meta_raw=read(manifest['artifacts']); metadata=decode(meta_raw)
    metadata=metadata['artifacts'] if type(metadata) is dict else metadata
    require(type(metadata) is list,'Artifact API inventory')
    report['api_inputs']['artifacts_sha256']=sha256(meta_raw).hexdigest()
    archives={}
    for item in manifest['original_zips']:
        kind=item['kind']; require(kind not in archives,'Duplicate original artifact role')
        matches=[m for m in metadata if m['name']==ARTIFACT_NAMES[kind]]
        require(len(matches)==1,'Missing/ambiguous API artifact identity')
        archives[kind]=OriginalZip(kind,item['path'],matches[0])
    report['original_archives']=[a.summary for a in archives.values()]
    require(set(archives)>={'windows-source','ubuntu-source'},'Both original source-gate artifacts required')
    for kind,jobname in (('windows-source','source (windows-2022)'),('ubuntu-source','source (ubuntu-24.04)')):
        a=archives[kind]
        require(a.bytes('tested-commit.txt').decode('utf-8-sig').strip()==SOURCE,'Source-gate checkout')
        require(a.bytes('source-tree.txt').decode('utf-8-sig').strip()==authority.tree[PREFIX+'src']['sha'],
                'Source-gate source tree')
        same(a.json('p5-preflight.json'),authority.preflight,'Source gate preflight')
        a.bytes('strict-source.txt'); a.json('dependencies.json')
        require(jobmap[jobname]['conclusion']=='success','Source gate failed')
    if 'development' not in archives:
        report.update(status='FIRST_ATTEMPT_INCOMPLETE',development_projection='NO_ORIGINAL_DEVELOPMENT_ARTIFACT')
        return
    a=archives['development']; devjob=jobmap['windows-development']
    require(a.bytes('tested-commit.txt').decode('utf-8-sig').strip()==SOURCE,'Development checkout')
    same(a.json('p5-preflight.json'),authority.preflight,'Primary development preflight')
    if 'features.json' not in a.data or a.json('features.json').get('status')!='COMPLETE':
        first=a.json('features.json') if 'features.json' in a.data else None
        report.update(status='FIRST_ATTEMPT_INCOMPLETE',development_projection='NOT_COMPLETE_NOT_SELECTABLE',
                      first_feature_status=None if first is None else first.get('status'),
                      first_error=None if first is None else first.get('error'))
        return
    feature_raw=a.bytes('features.json'); features=decode(feature_raw)
    rows=complete_features(features,authority)
    acquired=a.json('acquisition.json'); acquisition(acquired,authority)
    supervisor(a.json('acquisition-process.json'),'acquisition',acquired['elapsed_seconds'])
    supervisor(a.json('collection-process.json'),'collection',features['elapsed_seconds'])
    native_proofs(a)
    expected=arithmetic(rows)
    expected.update(source_commit=SOURCE,features_sha256=sha256(feature_raw).hexdigest(),
        protocol_sha256=HASHES[PROTOCOL],model_identity=authority.model_identity,candidate=authority.candidate)
    selection=a.json('selection.json'); same(selection,expected,'Every selection field')
    steps={s['name']:s for s in devjob['steps']}
    names=(
        'Bind old 384 inputs and sealed publisher identity before acquisition',
        'Acquire the single sealed publisher bundle once with a hard process deadline',
        'Enforce process-scoped native outbound isolation for first development collection',
        'Collect all 384 first joint scores once without external network access',
        'Verify native outbound rules remained active through first development collection',
        'Restore only owned native firewall state',
        'Preserve all first development receipts and original failure text')
    require(all(steps[name]['conclusion']=='success' for name in names),'Execution/native proof step failed')
    selection_step=steps['Select the single analytic cutoff from all fixed positive pairs without model replay']
    feasible=selection['status']=='CANDIDATE_REQUIRES_ACTUAL_REPLAY'
    require(selection_step['conclusion']==('success' if feasible else 'failure'),'Selector exit contradicts outcome')
    require(devjob['conclusion']==('success' if feasible else 'failure') and run['conclusion']==devjob['conclusion'],
            'Run/job conclusion contradicts complete development result')
    acquire_start=timestamp(steps[names[1]]['started_at'])
    require(all(timestamp(jobmap[name]['completed_at'])<=acquire_start
                for name in ('source (windows-2022)','source (ubuntu-24.04)')),'Acquisition preceded source gates')
    require(timestamp(steps[names[2]]['completed_at'])<=timestamp(steps[names[3]]['started_at']),
            'Collection preceded native isolation')
    report.update(status='MECHANICAL_AUDIT_PASS',development_projection=selection['status'],
        independent_selection=expected,feature_sha256=sha256(feature_raw).hexdigest(),
        original_selection_sha256=sha256(a.bytes('selection.json')).hexdigest(),
        first_scores=384,positive_pairs=36,negative_pairs=348,
        acquisition_receipt_sha256=sha256(a.bytes('acquisition.json')).hexdigest(),
        timing_observations=dict(collection_seconds=features['elapsed_seconds'],load_seconds=features['load_seconds'],
            acquisition_seconds=acquired['elapsed_seconds'],maximum_reported_pair_tokens=max(r['anchors'][0]['pair_tokens'] for r in rows)),
        checks=dict(original_zip_api_digest_crc='PASS',immutable_source_and_original_inputs='PASS',
            whole_source_before_after='PASS',first_acquisition_seal_receipts='PASS',confirmed_process_exits='PASS',
            native_before_after_cleanup_receipts='PASS',all384_exact_rows_and_anchors='PASS',
            token_count_bounds_and_arithmetic='PASS',single_positive_minimum_tau='PASS',
            all384_predictions_and_every_selection_field='PASS'))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    require(not args.output.exists(),'Preserve previous independent audit output')
    report=dict(schema='plan6-p5-independent-first-artifact-audit/1',status='MECHANICAL_AUDIT_FAIL',
        source_commit=SOURCE,run_id=RUN,attempt=1,product_imports=0,model_calls=0,network_calls=0,
        quality_acceptance='NOT_ASSESSED',production_activation=False,
        scope='Original first old384 development provenance and arithmetic only',
        limitations=[
            'Resource hashes are independently bound to the sealed source and primary acquisition/after-load receipts; model weights are not downloaded or rehashed by this reader.',
            'Reported token counts and exact input bindings are checked without tokenizer execution.',
            'Workflow native isolation receipts are checked; attempted native egress was not measured.',
            'Development timing is not ordinary-search p95 qualification.',
            'A candidate projection still requires frozen ordinary-runtime replay, regressions and fresh independent quality qualification.'])
    try:
        raw=read(args.manifest); report['input_manifest_sha256']=sha256(raw).hexdigest()
        report['reader_sha256']=sha256(read(__file__)).hexdigest()
        audit(decode(raw),report)
    except (Exception,KeyboardInterrupt) as exc:
        report.update(status='MECHANICAL_AUDIT_FAIL',error=dict(type=type(exc).__name__,message=str(exc)))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('xb') as stream: stream.write(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False).encode()+b'\n')
    print(json.dumps({key:report.get(key) for key in ('status','development_projection','error','quality_acceptance')}))
    return 0 if report['status']=='MECHANICAL_AUDIT_PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
