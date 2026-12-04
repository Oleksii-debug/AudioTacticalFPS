"""Measure the immutable MADLAD7B-BT metadata; never request model tensor bytes.

Only public huggingface.co GETs are possible. The three LFS objects are inspected
as their bounded Git pointer files. Ordinary Git files are completely read and
bound to the advertised Git blob before their SHA256 enters the input contract.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
from pathlib import Path
import re
import ssl
import time
from urllib.parse import urljoin, urlsplit

REPOSITORY = 'Nextcloud-AI/madlad400-7b-mt-bt-ct2-int8_float32'
REVISION = '3a41f00d28a9018ca7106a47c5bb789f1b237718'
UPSTREAM = {'repository': 'google/madlad400-7b-mt-bt',
            'revision': '1259294dcefa2a4d8e0167ad418fdb47cfaeeca3',
            'license': 'Apache-2.0'}
FILES = frozenset(('.gitattributes', 'README.md', 'added_tokens.json',
    'config.json', 'generation_config.json', 'model.bin',
    'model.safetensors.index.json', 'shared_vocabulary.json',
    'special_tokens_map.json', 'spiece.model', 'tokenizer.json',
    'tokenizer_config.json'))
SELECTED = frozenset(('model.bin', 'spiece.model', 'config.json',
                      'shared_vocabulary.json', 'README.md'))
LFS = {
    'model.bin': (8312279065, '028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5'),
    'spiece.model': (4427844, 'ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c'),
    'tokenizer.json': (16629031, 'a2799ccc696b752ba00c34f58726bfe253a04921ceb6cfc620400f560474790b'),
}
CONFIG = {'add_source_bos': False, 'add_source_eos': False,
    'bos_token': '<s>', 'decoder_start_token': '<unk>', 'eos_token': '</s>',
    'layer_norm_epsilon': None, 'multi_query_attention': False,
    'unk_token': '<unk>'}
API_PATH = '/api/models/' + REPOSITORY + '/revision/' + REVISION + '?blobs=true'
RAW_PREFIX = '/' + REPOSITORY + '/raw/' + REVISION + '/'
CACHE_PREFIX = '/api/resolve-cache/models/' + REPOSITORY + '/' + REVISION + '/'
MAX_API = 128 * 1024
MAX_FILE = 6 * 1024**2
MAX_TOTAL = 8 * 1024**2
MAX_SECONDS = 240
MAX_OUTPUT = 256 * 1024


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON key.')
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite JSON.')))


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def allowed(url):
    require(type(url) is str and len(url) <= 4096 and
            all(ord(char) >= 33 and ord(char) != 127 for char in url),
            'Invalid metadata URL.')
    value = urlsplit(url)
    require(value.scheme == 'https' and value.hostname == 'huggingface.co'
            and value.port in (None, 443) and value.username is None
            and value.password is None and not value.fragment,
            'Metadata left its one public HTTPS authority.')
    if value.path == API_PATH.split('?')[0]:
        require(value.query == 'blobs=true', 'Unexpected metadata API query.')
    else:
        require(value.path in {prefix + name for prefix in (RAW_PREFIX, CACHE_PREFIX)
                               for name in FILES},
                'Only immutable raw Git files are admitted; no resolve/model body.')
        require(len(value.query) <= 2048, 'Metadata redirect query is oversized.')
    return value.path + ('?' + value.query if value.query else '')


def header(response, name):
    values = response.headers.get_all(name, [])
    require(len(values) <= 1, 'Repeated metadata framing header.')
    return values[0] if values else None


def fetch(path, maximum, deadline, *, connection=http.client.HTTPSConnection,
          clock=time.monotonic):
    require(type(maximum) is int and 0 < maximum <= MAX_FILE,
            'Invalid fixed metadata read bound.')
    url = 'https://huggingface.co' + path
    for _ in range(5):
        target = allowed(url)
        require(clock() < deadline, 'Metadata deadline exceeded.')
        conn = connection('huggingface.co', timeout=min(30, max(1, deadline - clock())),
                          context=ssl.create_default_context())
        response = None
        try:
            conn.request('GET', target, headers={
                'Accept-Encoding': 'identity', 'User-Agent': 'Resonance-MADLAD7-metadata/1'})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = header(response, 'Location')
                require(type(location) is str and location, 'Missing metadata redirect.')
                url = urljoin(url, location)
                allowed(url)
                continue
            require(response.status == 200, 'Metadata request did not return HTTP 200.')
            require(header(response, 'Content-Encoding') in (None, 'identity')
                    and header(response, 'Content-Range') is None,
                    'Metadata response is encoded or partial.')
            size = header(response, 'Content-Length')
            require(size is None or (re.fullmatch(r'[0-9]+', size) is not None
                    and 0 < int(size) <= maximum), 'Metadata length exceeds its bound.')
            chunks, total = [], 0
            while True:
                require(clock() < deadline, 'Metadata deadline exceeded.')
                block = response.read1(min(65536, maximum - total + 1))
                if not block:
                    break
                total += len(block)
                require(total <= maximum, 'Metadata body exceeds its bound.')
                chunks.append(block)
            require(total > 0 and (size is None or total == int(size)) and clock() < deadline,
                    'Metadata body is incomplete or late.')
            return b''.join(chunks)
        finally:
            if response is not None:
                response.close()
            conn.close()
    raise ValueError('Too many metadata redirects.')


def inventory(raw):
    value = decode(raw)
    require(type(value) is dict and value.get('id') == REPOSITORY
            and value.get('sha') == REVISION and value.get('private') is False
            and value.get('gated') is False, 'Wrong immutable public model identity.')
    require(type(value.get('cardData')) is dict
            and value['cardData'].get('license') == 'apache-2.0',
            'The declared model license differs.')
    siblings = value.get('siblings')
    require(type(siblings) is list and len(siblings) == len(FILES), 'Wrong fixed model tree.')
    rows = {}
    for row in siblings:
        require(type(row) is dict and row.get('rfilename') in FILES,
                'Unexpected model-tree entry.')
        name = row['rfilename']
        require(name not in rows and type(row.get('size')) is int and row['size'] > 0
                and type(row.get('blobId')) is str
                and re.fullmatch(r'[0-9a-f]{40}', row['blobId']) is not None,
                'Duplicate or malformed model-tree entry.')
        if name in LFS:
            large = row.get('lfs')
            require(type(large) is dict and type(large.get('size')) is int
                    and (large['size'], large.get('sha256')) == LFS[name]
                    and row['size'] == LFS[name][0],
                    'Exact large-file metadata differs.')
        else:
            require(row.get('lfs') is None and row['size'] <= MAX_FILE,
                    'Unexpected LFS or oversized ordinary Git file.')
        rows[name] = row
    require(set(rows) == FILES, 'Incomplete fixed model tree.')
    return rows


def asset(row, raw):
    name = row['rfilename']
    require(git_blob(raw) == row['blobId'], 'Immutable Git blob identity differs.')
    if name in LFS:
        expected = ('version https://git-lfs.github.com/spec/v1\n'
                    'oid sha256:' + LFS[name][1] + '\nsize ' + str(LFS[name][0]) + '\n').encode('ascii')
        require(raw == expected, 'Exact LFS pointer differs.')
        size, checksum = LFS[name]
    else:
        require(len(raw) == row['size'], 'Ordinary Git file size differs.')
        size, checksum = len(raw), sha256(raw)
    return {'path': name, 'bytes': size, 'sha256': checksum,
            'git_blob': row['blobId'], 'lfs': name in LFS,
            'payload_read': name not in LFS, 'raw_git_bytes': len(raw),
            'raw_git_sha256': sha256(raw),
            'url': 'https://huggingface.co/' + REPOSITORY + '/resolve/' + REVISION + '/' + name}


def collect(*, getter=fetch, clock=time.monotonic):
    deadline = clock() + MAX_SECONDS
    api = getter(API_PATH, MAX_API, deadline)
    require(len(api) <= MAX_API, 'Metadata API body exceeds its bound.')
    rows, measured, bodies, total = inventory(api), [], {}, len(api)
    for name in sorted(FILES):
        maximum = 1024 if name in LFS else min(MAX_FILE, rows[name]['size'])
        raw = getter(RAW_PREFIX + name, maximum, deadline)
        require(len(raw) <= maximum, 'Fixed raw body exceeds its bound.')
        total += len(raw)
        require(total <= MAX_TOTAL and clock() < deadline, 'Metadata aggregate bound exceeded.')
        measured.append(asset(rows[name], raw))
        if name not in LFS:
            bodies[name] = raw
    config = decode(bodies['config.json'])
    require(type(config) is dict and set(config) == set(CONFIG)
            and all(type(config[key]) is type(value) and config[key] == value
                    for key, value in CONFIG.items()), 'CT2 control-token configuration differs.')
    vocabulary = decode(bodies['shared_vocabulary.json'])
    require(type(vocabulary) is list and len(vocabulary) == 256000
            and all(type(item) is str for item in vocabulary)
            and len(set(vocabulary)) == len(vocabulary)
            and vocabulary[:3] == ['<unk>', '<s>', '</s>']
            and vocabulary.count('<2en>') == vocabulary.count('<2uk>') == 1,
            'Shared vocabulary or explicit direction tokens differ.')
    card = bodies['README.md'].decode('utf-8')
    require(len(bodies['README.md']) <= 65536 and 'license: apache-2.0' in card
            and 'MADLAD-400-7B-MT-BT' in card and '--quantization int8_float32' in card,
            'The conversion/model license card is not the expected original.')
    contract = {'schema': 'resonance-madlad7-input-contract/1', 'status': 'PINNED',
        'repository': REPOSITORY, 'revision': REVISION, 'license': 'Apache-2.0',
        'files': {item['path']: {'bytes': item['bytes'], 'sha256': item['sha256']}
                  for item in measured if item['path'] in SELECTED}}
    return {'schema': 'resonance-madlad7-metadata/1',
        'status': 'IMMUTABLE_METADATA_ADMITTED_NO_MODEL_EXECUTION',
        'repository': REPOSITORY, 'revision': REVISION, 'upstream': UPSTREAM,
        'metadata_api': {'bytes': len(api), 'sha256': sha256(api)},
        'request_body_bytes': total, 'assets': measured, 'input_contract': contract,
        'ct2_config': decode(bodies['config.json']),
        'vocabulary': {'count': len(vocabulary), 'en_token_id': vocabulary.index('<2en>'),
                       'uk_token_id': vocabulary.index('<2uk>')},
        'original_model_card_utf8': card,
        'model_tensor_bytes_downloaded': 0, 'model_import': 'NOT_RUN',
        'tokenizer_import': 'NOT_RUN', 'inference': 'NOT_RUN'}


def write_new(path, value):
    path = Path(path)
    require(path.is_absolute() and path.parent.resolve(strict=True) == path.parent
            and not path.exists() and not path.is_symlink(), 'Metadata output must be new and canonical.')
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()
    require(0 < len(raw) <= MAX_OUTPUT, 'Metadata report exceeds its bound.')
    with path.open('xb') as stream:
        stream.write(raw)
    require(path.read_bytes() == raw, 'Metadata output readback differs.')
    return {'bytes': len(raw), 'sha256': sha256(raw)}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    report = collect()
    identity = write_new(args.output, report)
    print(json.dumps({'status': report['status'], 'report': identity,
                      'assets': len(report['assets']), 'selected': len(SELECTED)}, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        raise SystemExit('MADLAD7 metadata refused: ' + type(error).__name__) from None
