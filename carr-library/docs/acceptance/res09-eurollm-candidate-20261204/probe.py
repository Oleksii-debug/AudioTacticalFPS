#!/usr/bin/env python3
"""Experimental EuroLLM direct public-corpus probe, not a product adapter."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import math
import socket
import subprocess
import sys
import time
import urllib.request

MODEL_ALIAS = 'eurollm-1.7b-instruct-q8_0-diagnostic'
MODEL_REVISION = '1e6a4278bdf71c468033052ec4f1094cfd3ddca2'
MODEL = ('EuroLLM-1.7B-Instruct.Q8_0.gguf', 1763775616,
         'c3672eb97ff1eeac40f8cb227802467f7ba99264b7df0cf0a86995a4f3faf0ac',
         'https://huggingface.co/QuantFactory/EuroLLM-1.7B-Instruct-GGUF/resolve/'
         + MODEL_REVISION + '/EuroLLM-1.7B-Instruct.Q8_0.gguf')
CORPUS_SHA = '5cd0962f763092ceeb46ac569a17878abe9f28fdd03ced688c313ee63d32f06c'
RUNTIME = ('runtime.zip', 13113111,
           '66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5',
           'https://github.com/ggml-org/llama.cpp/releases/download/b6000/llama-b6000-bin-ubuntu-x64.zip')
HELPER_COMMIT = 'ef1539b9847b812a84c30269c926474c632182c7'
NAMES = {'en': 'English', 'uk': 'Ukrainian'}
FIELDS = ('index', 'content', 'model', 'prompt', 'stop', 'stop_type', 'stopping_word',
          'truncated', 'tokens_evaluated', 'tokens_predicted', 'generation_settings')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text_sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON field')
        result[key] = value
    return result


def finite_float(value):
    result = float(value)
    require(math.isfinite(result), "Nonfinite JSON")
    return result


def decode(raw):
    require(isinstance(raw, bytes) and 0 < len(raw) <= 1024 * 1024, 'Invalid response size')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_float=finite_float,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))


def read_corpus(raw, expected=CORPUS_SHA):
    require(hashlib.sha256(raw).hexdigest() == expected, 'Frozen corpus hash mismatch')
    rows = [decode(line) for line in raw.splitlines() if line.strip()]
    keys = [(r['direction'], r['id']) for r in rows]
    wanted = {(d, f'Q{i:03}') for d in ('en-uk', 'uk-en') for i in range(1, 33)}
    require(len(keys) == 64 and set(keys) == wanted, 'Frozen corpus inventory mismatch')
    for row in rows:
        require(type(row['source']) is str and text_sha(row['source']) == row['source_sha256'],
                'Frozen source hash mismatch')
        require(type(row['derivative']) is str and text_sha(row['derivative']) == row['derivative_sha256'],
                'Historical derivative hash mismatch')
    return sorted(rows, key=lambda row: (row['direction'], row['id']))


def wire(source, direction):
    require(direction in ('en-uk', 'uk-en'), 'Unsupported direction')
    require(type(source) is str and source.strip() and '\x00' not in source
            and '<|' not in source and '|>' not in source, 'Unsafe or empty source')
    src, dst = (NAMES[x] for x in direction.split('-'))
    prompt = (f'<|im_start|>system\n<|im_end|>\n<|im_start|>user\n'
              f'Translate the following {src} source text to {dst}:\n'
              f'{src}: {source}\n{dst}: <|im_end|>\n<|im_start|>assistant\n')
    require(len(prompt.encode('utf-8')) + 64 <= 2048, 'Input allowance exceeded')
    return {'model': MODEL_ALIAS, 'prompt': prompt, 'stream': False, 'temperature': 0,
            'seed': 42, 'top_k': 1, 'top_p': 1, 'min_p': 0, 'repeat_penalty': 1,
            'n_predict': 512, 'cache_prompt': False, 'ignore_eos': False, 'stop': [],
            'response_fields': list(FIELDS)}


def expected_echo(prompt):
    """Exact b6000 detokenized ChatML echo (BOS and special-token spacing)."""
    return ('<s>' + prompt.replace('<|im_start|>', '<|im_start|> ')
            .replace('<|im_end|>\n', '<|im_end|> \n'))


def accept(raw, request):
    r = decode(raw)
    require(type(r) is dict and set(r) == set(FIELDS), 'Invalid receipt fields')
    require(type(r['index']) is int and r['index'] == 0 and r['model'] == MODEL_ALIAS
            and r['prompt'] == expected_echo(request['prompt']) and r['truncated'] is False
            and r['stop'] is True and r['stop_type'] == 'eos' and r['stopping_word'] == '',
            'Receipt is incomplete or does not bind source/model')
    a, b = r['tokens_evaluated'], r['tokens_predicted']
    require(type(a) is int and type(b) is int and 0 < a <= 2048 and 0 < b <= 512,
            'Token allowance exceeded')
    settings = r['generation_settings']
    expected = {'max_tokens': 512, 'temperature': 0, 'seed': 42, 'top_k': 1, 'top_p': 1,
                'min_p': 0, 'repeat_penalty': 1, 'ignore_eos': False, 'stream': False, 'stop': []}
    require(type(settings) is dict and all(settings.get(k) == v for k, v in expected.items())
            and all(type(settings[k]) is int for k in ('max_tokens', 'seed', 'top_k'))
            and all(type(settings[k]) in (int, float) for k in ('temperature', 'top_p', 'min_p', 'repeat_penalty'))
            and settings['ignore_eos'] is False and settings['stream'] is False, 'Generation settings differ')
    result = r['content']
    require(type(result) is str and result.strip() and '\x00' not in result
            and '<|' not in result and '|>' not in result, 'Empty or control-bearing output')
    result.encode('utf-8', errors='strict')
    return result


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Loopback redirect refused')


def call(port, endpoint, body=None, timeout=120):
    require(type(port) is int and 1 <= port <= 65535 and endpoint in ('/health', '/v1/models', '/completion'),
            'Only explicit numeric loopback endpoints allowed')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    url = f'http://127.0.0.1:{port}{endpoint}'
    raw = None if body is None else json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8')
    req = urllib.request.Request(url, data=raw, headers={'Content-Type': 'application/json'})
    with opener.open(req, timeout=timeout) as response:
        require(response.status == 200, 'Unexpected HTTP status')
        raw = response.read(1024 * 1024 + 1)
    require(0 < len(raw) <= 1024 * 1024, 'Loopback response exceeds allowance')
    return raw


def owns_port(pid, port):
    """Linux only: verify listening socket inode belongs to launched process."""
    sockets = set()
    for fd in Path(f'/proc/{pid}/fd').iterdir():
        try:
            value = os.readlink(fd)
        except FileNotFoundError:
            continue
        if value.startswith('socket:['):
            sockets.add(value[8:-1])
    address = f'0100007F:{port:04X}'
    for line in Path('/proc/net/tcp').read_text().splitlines()[1:]:
        fields = line.split()
        if fields[1] == address and fields[3] == '0A' and fields[9] in sockets:
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--helper-checkout', type=Path, required=True)
    parser.add_argument('--corpus', type=Path, required=True)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--allow-public-download', action='store_true')
    args = parser.parse_args()
    require(args.allow_public_download, 'Explicit permission for pinned public downloads is required')
    require(sys.platform.startswith('linux'), 'Diagnostic runner is Linux only')
    helper_root = args.helper_checkout.resolve(strict=True)
    require(subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=helper_root, text=True).strip() == HELPER_COMMIT,
            'Reviewed helper checkout differs')
    require(not subprocess.check_output(['git', 'status', '--porcelain'], cwd=helper_root, text=True).strip(),
            'Reviewed helper checkout is not clean')
    sys.path.insert(0, str(helper_root / 'carr-library/scripts'))
    from res09_qwen_ci_controller import prepare_asset, extract_runtime, inventory, settle, save, digest
    rows = read_corpus(args.corpus.read_bytes())
    assets = args.assets.resolve()
    output = args.output.resolve()
    assets.mkdir(parents=True, exist_ok=False)
    output.mkdir(parents=True, exist_ok=False)
    report = {'schema': 'res09-eurollm-direct-corpus/1', 'status': 'IN_PROGRESS',
              'model_revision': MODEL_REVISION, 'corpus_sha256': CORPUS_SHA, 'rows': [],
              'human_review': 'NOT_RUN', 'product_application': 'NOT_RUN', 'quality': 'NOT_ACCEPTED',
              'os_egress_sandbox': 'NOT_RUN', 'distribution': 'NOT_CLEARED'}
    server = None
    try:
        report['assets'] = [prepare_asset(assets, d) for d in (MODEL, RUNTIME)]
        binary = extract_runtime(assets / RUNTIME[0], assets / 'runtime')
        report['runtime_inventory'] = inventory(assets / 'runtime')
        home = assets / 'home'
        home.mkdir()
        env = {'PATH': os.defpath, 'HOME': str(home), 'LANG': 'C.UTF-8', 'LC_ALL': 'C.UTF-8',
               'OMP_NUM_THREADS': '2', 'OPENBLAS_NUM_THREADS': '1', 'HF_HUB_OFFLINE': '1',
               'TRANSFORMERS_OFFLINE': '1', 'HF_HUB_DISABLE_TELEMETRY': '1'}
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        cmd = [str(binary), '--model', str(assets / MODEL[0]), '--alias', MODEL_ALIAS,
               '--host', '127.0.0.1', '--port', str(port), '--ctx-size', '4096', '--parallel', '1',
               '--threads', '2', '--threads-batch', '2', '--n-gpu-layers', '0', '--chat-template', 'chatml',
               '--no-webui', '--override-tensor', '.*=CPU', '--batch-size', '128', '--ubatch-size', '64',
               '--no-warmup', '--no-context-shift']
        report['server_command'] = cmd
        with (output / 'server.log').open('xb') as log:
            server = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                      env=env, start_new_session=True)
            deadline = time.monotonic() + 180
            while True:
                require(server.poll() is None and time.monotonic() < deadline, 'Owned server readiness failed')
                if owns_port(server.pid, port):
                    try:
                        if decode(call(port, '/health', timeout=2)).get('status') == 'ok':
                            break
                    except (OSError, ValueError):
                        pass
                time.sleep(0.5)
            models = decode(call(port, '/v1/models', timeout=5))
            require([m.get('id') for m in models.get('data', [])] == [MODEL_ALIAS], 'Model declaration mismatch')
            for row in rows:
                require(server.poll() is None and owns_port(server.pid, port), 'Owned server lost')
                label = row['direction'] + '-' + row['id']
                request = wire(row['source'], row['direction'])
                item = {'direction': row['direction'], 'id': row['id'], 'source': row['source'],
                        'source_sha256': row['source_sha256'], 'status': 'FAIL'}
                save(output / (label + '-request.json'), request)
                start = time.monotonic()
                try:
                    raw = call(port, '/completion', request)
                    (output / (label + '-response.json')).write_bytes(raw)
                    result = accept(raw, request)
                    item.update(status='PASS', derivative=result, derivative_sha256=text_sha(result))
                except (OSError, ValueError) as error:
                    item['error'] = str(error)
                item['seconds'] = round(time.monotonic() - start, 3)
                report['rows'].append(item)
                save(output / 'result.json', report)
                print('PUBLIC_EUROLLM_PAIR', json.dumps(item, ensure_ascii=True), flush=True)
        report['status'] = 'COMPLETE' if all(r['status'] == 'PASS' for r in report['rows']) else 'FAIL'
    except BaseException as error:
        report['status'] = 'FAIL'
        report['error'] = str(error)
        raise
    finally:
        report['server_exit'] = settle(server)
        if report['status'] == 'COMPLETE':
            report['model_after_sha256'] = digest(assets / MODEL[0])
            report['runtime_inventory_after'] = inventory(assets / 'runtime')
            if (report['model_after_sha256'] != MODEL[2]
                    or report['runtime_inventory_after'] != report['runtime_inventory']):
                report['status'] = 'FAIL'
                report['error'] = 'Asset inventory changed during inference'
        report['rows_completed'] = len(report['rows'])
        save(output / 'result.json', report)
    require(report['status'] == 'COMPLETE', 'One or more direct model receipts failed')


if __name__ == '__main__':
    main()
