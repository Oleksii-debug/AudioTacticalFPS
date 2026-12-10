"""Three fixed upstream text files; no weights, runtime, inference or retries."""
from __future__ import annotations

import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import ssl
import subprocess
import time
import urllib.parse
import urllib.request

MAX_BYTES = 256 * 1024
READ_SECONDS = 20
TOTAL_SECONDS = 90
BASE_REVISION = 'cdbee75f17c01a7cc42f958dc650907174af0554'
QUANT_REVISION = 'ae44f08e1392f39c0e474af10c3ff8355c8b6688'
FILES = (
    ('QWEN3_LICENSE.txt', 'Qwen/Qwen3-4B-Instruct-2507', BASE_REVISION, 'LICENSE'),
    ('QWEN3_MODEL_CARD.md', 'Qwen/Qwen3-4B-Instruct-2507', BASE_REVISION, 'README.md'),
    ('QUANT_MODEL_CARD.md', 'bartowski/Qwen_Qwen3-4B-Instruct-2507-GGUF', QUANT_REVISION, 'README.md'),
)


def write_json(path, value):
    with path.open('w', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write('\n')


def permitted_url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname != 'huggingface.co'
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError('Metadata redirect left the fixed public upstream host.')
    return value


class MetadataRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections, max_repeats = 3, 1

    def redirect_request(self, request, fp, code, message, headers, newurl):
        permitted_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def emit(row, data):
    header = {**row, 'encoding': 'base64', 'chunk_bytes': 3072,
              'chunks': (len(data) + 3071) // 3072}
    print('QWEN3_SETUP_METADATA_START ' + json.dumps(header, sort_keys=True), flush=True)
    for index, offset in enumerate(range(0, len(data), 3072)):
        print('QWEN3_SETUP_METADATA_CHUNK ' + json.dumps({
            'name': row['name'], 'index': index,
            'data': base64.b64encode(data[offset:offset + 3072]).decode('ascii')},
            sort_keys=True), flush=True)
    print('QWEN3_SETUP_METADATA_END ' + json.dumps({
        'name': row['name'], 'status': row['status'],
        'bytes': len(data), 'sha256': sha256(data).hexdigest()}, sort_keys=True), flush=True)


def capture(entry, output, deadline):
    name, repository, revision, upstream_path = entry
    url = permitted_url('https://huggingface.co/' + repository + '/resolve/' +
                        revision + '/' + upstream_path)
    data = bytearray()
    row = dict(name=name, repository=repository, revision=revision,
               upstream_path=upstream_path, url=url, status='FAIL', attempts=1)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        MetadataRedirect(), urllib.request.HTTPSHandler(context=context))
    try:
        request = urllib.request.Request(url, headers={
            'Accept-Encoding': 'identity', 'User-Agent': 'Resonance-metadata-only-capture/1'})
        with opener.open(request, timeout=READ_SECONDS) as response, (output / name).open('xb') as stream:
            permitted_url(response.geturl())
            if response.status != 200:
                raise ValueError('Metadata response is not complete.')
            while True:
                if time.monotonic() >= deadline:
                    raise TimeoutError('Metadata capture deadline exceeded.')
                block = response.read1(min(16384, MAX_BYTES - len(data) + 1))
                if not block:
                    break
                allowed = block[:MAX_BYTES - len(data)]
                data.extend(allowed)
                stream.write(allowed)
                stream.flush()
                if len(allowed) != len(block):
                    raise ValueError('Metadata response exceeds the fixed byte bound.')
            if not data or time.monotonic() >= deadline:
                raise ValueError('Metadata response is empty or late.')
        bytes(data).decode('utf-8', errors='strict')
        row['status'] = 'COMPLETE'
    except Exception as error:
        # Exception text may contain a redirected URL. Keep only its type.
        row['error_type'] = type(error).__name__
    row.update(bytes=len(data), sha256=sha256(data).hexdigest(),
               complete_original_bytes=row['status'] == 'COMPLETE')
    emit(row, bytes(data))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch('[0-9a-f]{40}', args.expected_source):
        raise ValueError('An exact source commit is required.')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    if actual != args.expected_source:
        raise ValueError('The metadata capture checkout changed.')
    subprocess.check_call(['git', 'diff', '--exit-code', 'HEAD', '--'])
    args.output.mkdir(parents=True, exist_ok=False)
    report = dict(schema='carr-qwen3-setup-upstream-metadata/1', status='RUNNING',
        source_commit=actual, maximum_bytes_per_file=MAX_BYTES,
        read_timeout_seconds=READ_SECONDS, cooperative_total_seconds=TOTAL_SECONDS,
        workflow_hard_process_seconds=120, automatic_retry=False, files=[],
        weights_acquired=False, runtime_acquired=False, model_calls=0,
        base_metadata_revision_is_quantization_parent='NOT_ESTABLISHED')
    receipt = args.output / 'metadata-receipt.json'
    write_json(receipt, report)
    deadline = time.monotonic() + TOTAL_SECONDS
    for entry in FILES:
        if time.monotonic() >= deadline:
            report['status'] = 'FAIL'
            report['remaining_files'] = [row[0] for row in FILES[len(report['files']):]]
            break
        report['files'].append(capture(entry, args.output, deadline))
        write_json(receipt, report)
        if report['files'][-1]['status'] != 'COMPLETE':
            report['status'] = 'FAIL'
            break
    subprocess.check_call(['git', 'diff', '--exit-code', 'HEAD', '--'])
    report['source_unchanged'] = (
        subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip() == actual)
    report['status'] = ('COMPLETE' if report['source_unchanged']
        and len(report['files']) == 3 and all(row['status'] == 'COMPLETE' for row in report['files'])
        else 'FAIL')
    write_json(receipt, report)
    print('QWEN3_SETUP_METADATA_RECEIPT ' + json.dumps(report, sort_keys=True), flush=True)
    raise SystemExit(0 if report['status'] == 'COMPLETE' else 2)


if __name__ == '__main__':
    main()
