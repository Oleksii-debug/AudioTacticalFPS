"""Capture one pinned P6 publisher metadata snapshot without weights or inference."""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import signal
import time
import urllib.parse
import urllib.request

REPOSITORY = 'onnx-community/gte-multilingual-reranker-base'
REVISION = '5807a06097ed1e68331fec2201751ccaf356d96b'
BASE_REPOSITORY = 'Alibaba-NLP/gte-multilingual-reranker-base'
BASE_REVISION_PREFIX = '8215cf0'
WEIGHT_PATH = 'onnx/model_quantized.onnx'
WEIGHT_SHA256 = 'ccf51dba7f8aa9205753761cfaa68c55f741792501463a3bf25d7e5bcdac7c35'
WEIGHT_BYTES = 340858200
FILES = {'README.md': 128 * 1024, 'config.json': 64 * 1024,
         'tokenizer_config.json': 64 * 1024, 'special_tokens_map.json': 64 * 1024,
         'tokenizer.json': 20 * 1024 * 1024}
API_MAX_BYTES = 2 * 1024 * 1024
MAX_REQUESTS = 10
WHOLE_SECONDS = 240
FILE_SECONDS = 180


class MetadataValidationError(ValueError):
    """A local constant validation reason, safe to retain without redirected URLs."""


def require(condition, message):
    if not condition:
        raise MetadataValidationError(message)


def unique(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, 'Duplicate metadata JSON member.')
        result[name] = value
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite metadata JSON.')))


def git_blob(raw):
    return sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


class PublisherRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        host = parsed.hostname or ''
        if (parsed.scheme != 'https' or parsed.username or parsed.password
                or parsed.port not in (None, 443)
                or not (host == 'huggingface.co' or host.endswith('.huggingface.co')
                        or host == 'hf.co' or host.endswith('.hf.co'))):
            raise MetadataValidationError('Publisher metadata redirected outside the declared HTTPS hosts.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def entries(raw):
    items = decode(raw)
    require(type(items) is list and len(items) <= 2000, 'Invalid bounded publisher tree.')
    result = {}
    for item in items:
        require(type(item) is dict and type(item.get('path')) is str,
                'Invalid publisher tree entry.')
        require(item['path'] not in result, 'Duplicate publisher tree path.')
        result[item['path']] = item
    return result


def binding(item, path, maximum):
    require(item.get('type') == 'file' and item.get('path') == path,
            'A declared metadata path is not a publisher file.')
    size, oid, lfs = item.get('size'), item.get('oid'), item.get('lfs')
    require(type(size) is int and 0 < size <= maximum and type(oid) is str
            and re.fullmatch('[0-9a-f]{40}', oid), 'Invalid publisher file size or Git identity.')
    if lfs is not None:
        require(type(lfs) is dict and type(lfs.get('oid')) is str
                and re.fullmatch('[0-9a-f]{64}', lfs['oid'])
                and type(lfs.get('size')) is int and lfs['size'] == size,
                'Invalid publisher LFS identity.')
    return dict(path=path, bytes=size, git_blob=oid,
                sha256=lfs['oid'] if lfs is not None else None,
                storage='LFS' if lfs is not None else 'GIT')


def verify_body(raw, expected):
    require(len(raw) == expected['bytes'], 'Received metadata size differs from its pinned tree.')
    if expected['storage'] == 'LFS':
        require(sha256(raw).hexdigest() == expected['sha256'],
                'Received metadata SHA256 differs from its pinned LFS identity.')
    else:
        require(git_blob(raw) == expected['git_blob'],
                'Received metadata Git blob differs from its pinned tree.')


def frontmatter(raw):
    text = raw.decode('utf-8')
    require(text.startswith('---\n') or text.startswith('---\r\n'),
            'Publisher model card has no metadata front matter.')
    parts = re.split(r'(?m)^---\s*$', text, maxsplit=2)
    require(len(parts) == 3, 'Publisher model card front matter is incomplete.')
    return text, parts[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = dict(schema='res11-p6-publisher-metadata/1',
        repository=REPOSITORY, revision=REVISION, base_repository=BASE_REPOSITORY,
        base_revision_prefix=BASE_REVISION_PREFIX, base_revision=None,
        source_commit=os.environ.get('GITHUB_SHA'), run_id=os.environ.get('GITHUB_RUN_ID'),
        run_attempt=os.environ.get('GITHUB_RUN_ATTEMPT'), status='INCOMPLETE',
        files=[], errors=[], maximum_whole_seconds=WHOLE_SECONDS,
        maximum_file_seconds=FILE_SECONDS, maximum_requests=MAX_REQUESTS,
        model_weights_downloaded=False, model_runtime_imported=False,
        model_graph_loaded=False, remote_python_executed=False, model_calls=0,
        automatic_retry=False, classification='METADATA_ONLY_NOT_MODEL_QUALIFICATION',
        tokenizer_pin_source='IMMUTABLE_PUBLISHER_ROOT_TREE_NOT_A_PREEXISTING_LOCAL_REGISTRY')

    def checkpoint():
        temporary = args.output / 'metadata-receipt.pending'
        with temporary.open('w', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
        os.replace(temporary, args.output / 'metadata-receipt.json')

    def expired(signum, frame):
        raise TimeoutError('The bounded metadata acquisition deadline expired.')

    checkpoint()
    previous_handler = signal.signal(signal.SIGALRM, expired)
    whole_deadline = time.monotonic() + WHOLE_SECONDS
    opener = urllib.request.build_opener(PublisherRedirects)
    name, row = None, None

    def fetch(target, url, maximum, expected=None):
        nonlocal name, row
        require(len(report['files']) < MAX_REQUESTS, 'The fixed metadata request bound was exhausted.')
        require(target not in {item['path'] for item in report['files']},
                'A first metadata body may not be requested twice.')
        remaining = whole_deadline - time.monotonic()
        require(remaining > 0, 'The whole metadata acquisition deadline expired.')
        name = target
        partial = args.output / (target + '.partial')
        row = dict(path=target, source_url=url, status='FETCHING',
            retained_path=partial.name, declared_max_bytes=maximum,
            maximum_retained_failure_prefix_bytes=maximum + 1,
            publisher_binding=expected, predeclared_sha256=expected.get('sha256') if expected else None)
        report['files'].append(row)
        checkpoint()
        signal.setitimer(signal.ITIMER_REAL, min(FILE_SECONDS, remaining))
        request = urllib.request.Request(url, headers={'User-Agent': 'Resonance-pinned-metadata/1'})
        size = 0
        with partial.open('xb') as stream:
            with opener.open(request, timeout=30) as response:
                require(response.status == 200, 'Publisher metadata request was not successful.')
                row['pagination_next_observed'] = 'rel="next"' in response.headers.get('Link', '')
                while True:
                    chunk = response.read(min(64 * 1024, maximum - size + 1))
                    if not chunk:
                        break
                    stream.write(chunk)
                    size += len(chunk)
                    require(size <= maximum, 'Publisher metadata exceeded the declared file bound.')
        raw = partial.read_bytes()
        os.replace(partial, args.output / target)
        row.update(retained_path=target, bytes=len(raw), status='RECEIVED_UNVALIDATED',
                   sha256=sha256(raw).hexdigest(), git_blob=git_blob(raw))
        checkpoint()
        require(raw, 'Empty publisher metadata.')
        require(not row.get('pagination_next_observed'),
                'Publisher metadata pagination is not allowed in the fixed snapshot.')
        if expected is not None:
            verify_body(raw, expected)
        return raw

    def verified():
        row['status'] = 'VERIFIED_AS_METADATA'
        checkpoint()
        remaining = whole_deadline - time.monotonic()
        require(remaining > 0, 'The whole metadata acquisition deadline expired.')
        signal.setitimer(signal.ITIMER_REAL, remaining)

    try:
        signal.setitimer(signal.ITIMER_REAL, WHOLE_SECONDS)
        require(os.environ.get('GITHUB_RUN_ATTEMPT', '1') == '1',
                'A metadata workflow rerun may not replace the first capture.')
        api = 'https://huggingface.co/api/models/'
        root_url = 'https://huggingface.co/' + REPOSITORY + '/resolve/' + REVISION + '/'
        info = decode(fetch('publisher-model.json',
            api + REPOSITORY + '/revision/' + REVISION, API_MAX_BYTES))
        require(type(info) is dict and info.get('sha') == REVISION
                and info.get('id', info.get('modelId')) == REPOSITORY,
                'The derivative publisher identity or immutable revision changed.')
        verified()
        root = entries(fetch('publisher-root-tree.json',
            api + REPOSITORY + '/tree/' + REVISION, API_MAX_BYTES))
        file_bindings = {path: binding(root[path], path, maximum) for path, maximum in FILES.items()}
        require(file_bindings['tokenizer.json']['storage'] == 'LFS',
                'The tokenizer requires an explicit immutable publisher SHA256.')
        verified()
        onnx = entries(fetch('publisher-onnx-tree.json',
            api + REPOSITORY + '/tree/' + REVISION + '/onnx', API_MAX_BYTES))
        weight = binding(onnx[WEIGHT_PATH], WEIGHT_PATH, WEIGHT_BYTES)
        require(weight['bytes'] == WEIGHT_BYTES and weight['storage'] == 'LFS'
                and weight['sha256'] == WEIGHT_SHA256,
                'The pinned quantized graph metadata differs from the selected single candidate.')
        report['weight_metadata'] = dict(weight, downloaded=False)
        verified()
        base_info = decode(fetch('base-model.json',
            api + BASE_REPOSITORY + '/revision/' + BASE_REVISION_PREFIX, API_MAX_BYTES))
        require(type(base_info) is dict and base_info.get('id', base_info.get('modelId')) == BASE_REPOSITORY,
                'The official base publisher identity changed.')
        base_revision = base_info.get('sha')
        require(type(base_revision) is str and re.fullmatch('[0-9a-f]{40}', base_revision)
                and base_revision.startswith(BASE_REVISION_PREFIX),
                'The reviewed official base revision did not resolve to one full immutable SHA.')
        report['base_revision'] = base_revision
        verified()
        base_card = fetch('base-README.md', 'https://huggingface.co/' + BASE_REPOSITORY
                          + '/resolve/' + base_revision + '/README.md', 128 * 1024)
        _, base_header = frontmatter(base_card)
        require(re.search(r'(?m)^license:\s*[\'"]?apache-2\.0[\'"]?\s*$', base_header),
                'The pinned official base card does not declare Apache-2.0.')
        report['license_provenance'] = dict(base_repository=BASE_REPOSITORY,
            base_revision=base_revision, base_card='base-README.md',
            base_card_sha256=sha256(base_card).hexdigest(), base_declared_license='apache-2.0',
            derivative_identifies_base=False, derivative_own_license_declaration=None)
        verified()
        for path, maximum in FILES.items():
            raw = fetch(path, root_url + path, maximum, file_bindings[path])
            if path == 'README.md':
                text, header = frontmatter(raw)
                declarations = [line for line in header.splitlines()
                                if line.startswith('base_model:')]
                require(len(declarations) <= 1, 'The optional derivative base-model declaration is duplicated.')
                declaration = declarations[0].partition(':')[2].strip(' \t') if declarations else None
                require(declaration is None or declaration in
                        (BASE_REPOSITORY, "'" + BASE_REPOSITORY + "'", '"' + BASE_REPOSITORY + '"'),
                        'The optional derivative base-model declaration differs from the reviewed official base.')
                require(re.search(r'https://huggingface\.co/' + re.escape(BASE_REPOSITORY)
                                  + r'(?=[\s)\]>]|$)', text),
                        'The pinned derivative card does not link the reviewed official base.')
                own_license = re.search(r'(?m)^license:\s*([^\n\r]+)$', header)
                report['license_provenance'].update(derivative_card_links_base=True,
                    derivative_base_model_declaration=declaration,
                    derivative_card='README.md', derivative_card_sha256=sha256(raw).hexdigest(),
                    derivative_own_license_declaration=own_license.group(1).strip() if own_license else None)
            else:
                value = decode(raw)
                require(type(value) is dict, 'Publisher metadata JSON must be an object.')
                if path == 'config.json':
                    require(value.get('_name_or_path') == BASE_REPOSITORY,
                            'The pinned derivative config does not identify the reviewed official base.')
                    require(report['license_provenance'].get('derivative_card_links_base') is True,
                            'The derivative card and config must agree on the reviewed official base.')
                    report['license_provenance'].update(derivative_identifies_base=True,
                        derivative_config='config.json', derivative_config_sha256=sha256(raw).hexdigest())
                    report['config_summary'] = {key: value.get(key) for key in
                        ('architectures', 'model_type', 'id2label', 'num_hidden_layers',
                         'hidden_size', 'vocab_size', 'max_position_embeddings', 'unpad_inputs',
                         'position_embedding_type', 'rope_theta', 'auto_map')}
                elif path == 'tokenizer.json':
                    report['tokenizer_metadata'] = dict(file_bindings[path],
                        received_sha256=sha256(raw).hexdigest(),
                        model_type=value.get('model', {}).get('type'),
                        tokenizer_runtime_loaded=False)
            verified()
        require(len(report['files']) == MAX_REQUESTS
                and all(item['status'] == 'VERIFIED_AS_METADATA' for item in report['files']),
                'The complete fixed metadata snapshot was not captured.')
        report['status'] = 'COMPLETE_PINNED_METADATA'
    except Exception as exc:
        signal.setitimer(signal.ITIMER_REAL, 0)
        report['status'] = 'FAIL'
        if row is not None:
            row['status'] = 'FAIL'
            retained = args.output / row['retained_path']
            if retained.is_file():
                raw = retained.read_bytes()
                row.update(bytes=len(raw), sha256=sha256(raw).hexdigest(), git_blob=git_blob(raw))
        report['errors'].append(dict(file=name, type=type(exc).__name__,
                                     http_status=getattr(exc, 'code', None),
                                     message=str(exc)[:1000] if isinstance(exc, MetadataValidationError) else None))
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
        checkpoint()
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report['status'] != 'COMPLETE_PINNED_METADATA')


if __name__ == '__main__':
    raise SystemExit(main())
