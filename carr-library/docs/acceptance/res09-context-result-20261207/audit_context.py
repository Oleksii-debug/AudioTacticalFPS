"""Independent, read-only replay of synthetic Hy-MT3 context evidence 47721917567."""
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

ARCHIVE = '5bacc498ef299c65c8a6fa2efc663b817c6ba39954900bb4258c9d27d62c4daf'
CASES = (
    ('Q004', 'en-uk', 'The spring broke in spring, not in winter.', 'A mechanical component failed; the second occurrence refers to the season.'),
    ('Q028', 'en-uk', 'The children saw the cranes near the construction site.', 'The children were watching heavy construction machinery, not birds.'),
    ('H101', 'en-uk', 'The cranes nested by the river, far from the construction site.', 'This is a description of wildlife and nesting birds.'),
    ('H102', 'en-uk', 'Spring arrived after a long winter.', 'The passage is about the seasons of the year.'),
    ('Q004', 'uk-en', 'Пружина зламалася навесні, а не взимку.', 'The first noun refers to a mechanical component; the time is a season.'),
    ('Q028', 'uk-en', 'Діти побачили крани біля будівельного майданчика.', 'The objects are heavy construction machinery, not water taps.'),
    ('H103', 'uk-en', 'Майстер замінив кран на кухні, а не на будівництві.', 'The object controls the flow of water in a kitchen.'),
    ('H104', 'uk-en', 'Він знайшов ключ від дверей біля джерела.', 'The object opens a door; the location is a natural water source.'),
)
ASSETS = {
    'downloads/llama-b12774-bin-win-cpu-x64.zip': (25288075, '44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836'),
    'models/Hy-MT3-7B-Q8_0.gguf': (8725748608, 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849'),
    'notices/model/README.md': (21327, '1403a13dc3fcf02af77bc90894bb9b424ba39c663812d7400b36201b98f2da4b'),
    'notices/model/LICENSE.txt': (9673, '974b62424d5627567283a4808181293e3ea53894cea7e75341d8e9f5f1b874cc'),
    'notices/llama/LICENSE': (1078, '94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d'),
}
FILES = {'asset-hashes-after.json','asset-hashes-before.json','firewall-after.json','firewall-before.json','firewall-cleanup.json','firewall-owned.json','firewall-profiles-before.json','pair/summary.json','pair/wire.jsonl','preparation.txt'}
ROW = {'request_sha256','response_hex','response_sha256','translation','id','direction','arm','source','source_sha256','background','message_sha256','prompt_sha256'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def obj(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, 'duplicate JSON key')
        out[key] = value
    return out


def load(raw):
    return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=obj,
                      parse_constant=lambda _: require(False, 'nonfinite JSON'))


def verify_rows(rows):
    require(len(rows) == 16, 'wrong row count')
    for i, (row, (case, direction, source, background)) in enumerate(zip(rows, [c for c in CASES for _ in range(2)])):
        arm = ('baseline', 'context')[i % 2]
        require(type(row) is dict and set(row) == ROW, 'wrong row fields')
        require((row['id'], row['direction'], row['arm'], row['source'], row['background']) ==
                (case, direction, arm, source, background if arm == 'context' else None), 'wrong case or order')
        a, b = direction.split('-')
        request = (json.dumps({'q': source, 'source': a, 'target': b, 'format': 'text'}, ensure_ascii=True, indent=2, allow_nan=False) + '\n').encode()
        require(row['source_sha256'] == digest(source.encode()) and row['request_sha256'] == digest(request), 'source/request mismatch')
        target = 'Ukrainian' if b == 'uk' else 'English'
        message = ('Translate the following text into ' + target + '. Note that you should only output the translated result without any additional explanation:\n\n' + source) if arm == 'baseline' else ('[Background Information]\n' + background + '\nPlease translate the following text into ' + target + ', taking the provided background information into consideration.\n[Source Text]\n' + source)
        require(row['message_sha256'] == digest(message.encode()), 'message mismatch')
        require(type(row['response_hex']) is str and re.fullmatch(r'(?:[0-9a-f]{2})+', row['response_hex']) is not None, 'invalid response hex')
        raw = bytes.fromhex(row['response_hex'])
        require(len(raw) <= 2 * 1024**2 and row['response_sha256'] == digest(raw), 'response hash mismatch')
        decoded = load(raw)
        require(type(decoded) is dict and set(decoded) == {'translatedText'} and type(row['translation']) is str and bool(row['translation'].strip()) and decoded['translatedText'] == row['translation'], 'response/text mismatch')
        require(type(row['prompt_sha256']) is str and re.fullmatch('[0-9a-f]{64}', row['prompt_sha256']) is not None, 'invalid rendered prompt digest')
        if i % 2:
            require(row['prompt_sha256'] != rows[i-1]['prompt_sha256'], 'context prompt unchanged')
    return {'responses': len(rows), 'pairs': len(rows)//2, 'identical_outputs': sum(rows[i]['translation'] == rows[i+1]['translation'] for i in range(0, len(rows), 2))}


def verify_assets(rows):
    require(type(rows) is list and len(rows) == len(ASSETS), 'asset count')
    got = {}
    for row in rows:
        require(type(row) is dict and set(row) == {'path','bytes','sha256'} and type(row['bytes']) is int and row['path'] not in got, 'asset row')
        got[row['path']] = (row['bytes'], row['sha256'])
    require(got == ASSETS, 'asset pin mismatch')


def verify_firewall(before, after, owned, profiles, cleanup):
    require(set(before) == set(after) == {'status','programs','rules'} and before['status'] == after['status'] == 'PASS', 'firewall state mismatch')
    for key in ('rules', 'programs'):
        require(type(before[key]) is list and type(after[key]) is list and sorted(before[key]) == sorted(after[key]), 'firewall inventory changed')
    rules, programs = before['rules'], before['programs']
    require(type(rules) is list and type(programs) is list and len(rules) == len(programs) == 24 and len(set(rules)) == len({p.casefold() for p in programs}) == 24, 'firewall inventory')
    require(set(rules) == set(owned) and all(re.fullmatch(r'RES09-context-[0-9a-f]{32}-[0-9]{1,3}', r) for r in rules), 'owned rule mismatch')
    require(len({r.rsplit('-', 1)[0] for r in rules}) == 1 and {r.rsplit('-', 1)[1] for r in rules} == {str(i) for i in range(24)}, 'rule sequence mismatch')
    require(any(p.lower().endswith('\\llama-server.exe') for p in programs) and sum(p.lower().endswith('\\python.exe') for p in programs) == 2, 'missing runtime executables')
    require(type(profiles) is list and len(profiles) == 3 and {p['Name'] for p in profiles} == {'Domain','Private','Public'} and cleanup == {'status':'PASS'}, 'profile/cleanup mismatch')


def verify(raw):
    require(digest(raw) == ARCHIVE, 'wrong original archive digest')
    import io
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(len(z.infolist()) == len(FILES) and set(z.namelist()) == FILES and z.testzip() is None, 'wrong ZIP inventory or CRC')
        def read(name): return load(z.read(name))
        rows = [load(line) for line in z.read('pair/wire.jsonl').splitlines()]
        result = verify_rows(rows)
        summary = read('pair/summary.json')
        require(summary['status'] == 'DIAGNOSTIC_COMPLETE' and summary['rows'] == 16 and summary['quality'] == 'NOT_RUN', 'summary mismatch')
        ready = summary['ready']
        require(ready['family'] == 'hy-mt3-7b-q8_0-llama-cpu-1' and ready['model_sha256'] == ASSETS['models/Hy-MT3-7B-Q8_0.gguf'][1] and ready['native_archive_sha256'] == ASSETS['downloads/llama-b12774-bin-win-cpu-x64.zip'][1] and ready['source_lock_sha256'] == '18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51' and ready['endpoint'] == 'http://127.0.0.1:18090' and ready['api_weight_attestation'] is False, 'runtime mismatch')
        verify_assets(read('asset-hashes-before.json'))
        after = read('asset-hashes-after.json')
        require(after['status'] == 'PASS', 'after hash stage failed')
        verify_assets(after['files'])
        verify_firewall(read('firewall-before.json'), read('firewall-after.json'), read('firewall-owned.json'), read('firewall-profiles-before.json'), read('firewall-cleanup.json'))
    return {**result, 'archive_sha256': ARCHIVE, 'zip_entries': len(FILES), 'asset_records_before_after': 10, 'firewall_rules': 24, 'quality': 'NOT_RUN_BY_VALIDATOR', 'rendered_prompt_bytes': 'NOT_RETAINED', 'weight_bytes_local_rehash': 'NOT_RUN'}


if __name__ == '__main__':
    print(json.dumps(verify(Path(sys.argv[1]).read_bytes()), indent=2))
