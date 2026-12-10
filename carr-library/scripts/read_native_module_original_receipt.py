"""Read one already-failed native cleanup artifact; never rerun its source."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time
import zipfile

READER_SHA256 = 'd1b3729be7f870c505ac2b5374e2c1e642c0c551321a48e93ada1a16a8e78e9d'
RELAY_BRANCH = 'res11/plan6-native-cleanup-original-receipt-20261210'
FROZEN = json.loads(r'''{
  "schema": "res11-fixed-native-module-original-receipt/1",
  "repository": "Oleksii-debug/AudioTacticalFPS",
  "run": {
    "id": 48487454010,
    "attempt": 1,
    "source": "2e56f3e2325284ce1340d7b442cbeca740bd115f",
    "branch": "res11/plan6-native-qwen3-research-proof-20261209",
    "workflow_path": ".github/workflows/res11-native-qwen3-research-proof.yml",
    "event": "push",
    "status": "completed",
    "conclusion": "failure"
  },
  "jobs": [
    {
      "id": 148949782497,
      "name": "zero-model-prerequisites",
      "status": "completed",
      "conclusion": "success"
    },
    {
      "id": 148950392333,
      "name": "first-ordinary-model-route",
      "status": "completed",
      "conclusion": "failure"
    }
  ],
  "artifact": {
    "id": 16372448493,
    "name": "res11-native-qwen3-first-ordinary-route-2e56f3e2325284ce1340d7b442cbeca740bd115f",
    "bytes": 72044,
    "sha256": "f850ddda2787aa9b138a5077915d02739321f5fcedd891e132af042f7e4b01cc",
    "job_id": 148950392333
  },
  "frozen_metadata_source": "Original terminal run-attempt/jobs/artifacts APIs already read by reviewer; no fresh API evaluation and exactly one original artifact request.",
  "original_api_sha256": {
    "run": "2b37fa546dae523672daa2eae0e8189eec390b77801c1e1d2d379fdfee5bfe2f",
    "jobs": "b0d62b323e7c04765bae9815cd6e72448f430ef52610711e96e90c5bf565b5d3",
    "artifacts": "da62077402c651847c74343aa9403ec5c39c7d31b595deffd2f12d543eb618e0",
    "source_commit": "a1cd7913808b835ff6540031efd79da99b2bcf273240159339dfd8b66c8a01a7"
  },
  "original_full_job_log": {
    "job_id": 148950392333,
    "blob_sha": "5449475b0381f377bf8d8008cb91d7ff133949cb",
    "bytes": 170666,
    "sha256": "cf5d08d8ab614e8312421fdfe625bcf0c066e89e9c7b80239dd45c88e928252a"
  },
  "original_product_result": "FAIL after actual native UI completion/save/reopen and post-send Stop PASS; exactly2 original POSTs; ordinary controller/firewall cleanup FAIL. No original output replaced."
}''')
SELECTED = frozenset((
    'ordinary-route/firewall-profiles-before.json',
    'ordinary-route/firewall-owned.json',
    'ordinary-route/firewall-before.json',
    'ordinary-route/firewall-after.json',
    'ordinary-route/firewall-cleanup-worker.json',
    'ordinary-route/firewall-cleanup-supervisor.json',
    'ordinary-route/firewall-cleanup-liveness-worker.json',
    'ordinary-route/firewall-cleanup-liveness-supervisor.json',
    'ordinary-route/firewall-helper-install-worker.json',
    'ordinary-route/firewall-helper-cleanup-worker.json',
    'ordinary-route/firewall-helper-cleanup-supervisor.json',
    'ordinary-route/ordinary-controller-cleanup.json',
    'ordinary-route/execution.json',
))
OUTPUT = Path('res11-native-cleanup-originals-48487454010')


def main():
    reader = Path(__file__).with_name('custody_reasoned_answers_originals.py')
    if hashlib.sha256(reader.read_bytes()).hexdigest() != READER_SHA256:
        raise ValueError('fixed_reader_identity')
    utility = runpy.run_path(str(reader))
    require = utility['require']
    try:
        require(os.environ.get('GITHUB_REPOSITORY') == FROZEN['repository']
                and os.environ.get('GITHUB_RUN_ATTEMPT') == '1'
                and os.environ.get('GITHUB_EVENT_NAME') == 'push'
                and os.environ.get('GITHUB_REF') == 'refs/heads/' + RELAY_BRANCH,
                'fixed_receipt_execution_context')
        source = subprocess.check_output(
            ['git', 'rev-parse', 'HEAD'], text=True, timeout=20,
            stderr=subprocess.DEVNULL).strip()
        require(len(source) == 40 and source == os.environ.get('GITHUB_SHA'),
                'receipt_source_checkout')
        subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--'],
                       check=True, timeout=20, stdin=subprocess.DEVNULL)
        OUTPUT.mkdir(exist_ok=False)
        started = time.monotonic()
        deadline = started + utility['COOPERATIVE_SECONDS']
        token = os.environ.get('NATIVE_RECEIPT_GITHUB_TOKEN', '')
        pin = FROZEN['artifact']
        frozen_raw = (json.dumps(FROZEN, sort_keys=True, ensure_ascii=False,
                                indent=2) + '\n').encode('utf-8')
        utility['first_bytes'](OUTPUT / 'frozen-original-metadata.json', frozen_raw)
        # One original artifact GET; only the proven bounded HTTPS redirect
        # handler may follow the signed archive location. There is no retry.
        raw = utility['fetch'](
            utility['API'] + '/actions/artifacts/' + str(pin['id']) + '/zip',
            token=token, deadline=deadline, maximum=pin['bytes'],
            allow_redirects=True, partial=OUTPUT / 'original.zip.partial')
        require(len(raw) == pin['bytes']
                and hashlib.sha256(raw).hexdigest() == pin['sha256'],
                'original_zip_identity')
        utility['first_bytes'](OUTPUT / 'original.zip', raw)
        # The unchanged reader validates every member, actual length and CRC.
        # Members are inspected in memory and never extracted to member paths.
        inventory = utility['inspect_zip'](raw, forbidden=token.encode('utf-8'))
        selected = {}
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for row in inventory['files']:
                name = row['name']
                if name in SELECTED and not row['directory']:
                    with archive.open(name, 'r') as stream:
                        content = stream.read(utility['MAX_MEMBER'] + 1)
                    require(len(content) == row['bytes']
                            and hashlib.sha256(content).hexdigest() == row['sha256'],
                            'selected_original_identity')
                    selected[name] = content
        summary = {
            'schema': 'res11-native-module-original-receipt/1',
            'status': 'PASS', 'scope': 'ORIGINAL_ARTIFACT_TRANSPORT_ONLY',
            'relay_source': source, 'relay_run': os.environ.get('GITHUB_RUN_ID'),
            'relay_attempt': 1, 'original': FROZEN, 'reader_sha256': READER_SHA256,
            'zip': {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()},
            'inventory': inventory, 'selected_members': sorted(selected),
            'selected_members_absent': sorted(SELECTED - selected.keys()),
            'artifact_fetches': 1, 'automatic_retry': False,
            'model_calls': 0, 'evaluation_calls': 0, 'product_source_executed': False,
            'original_outputs_replaced': False, 'original_conclusion': 'failure',
            'elapsed_seconds': round(time.monotonic() - started, 6),
        }
        utility['first_json'](OUTPUT / 'receipt-summary.json', summary)
        buffer = io.StringIO()

        def emit(kind, path, content):
            encoded = base64.b64encode(content).decode('ascii')
            count = math.ceil(len(encoded) / utility['CHUNK_CHARS'])
            meta = {
                'schema': 'res11-native-module-receipt-payload/1',
                'stream_id': kind + ':' + path, 'kind': kind, 'path': path,
                'artifact_id': pin['id'], 'original_run': FROZEN['run']['id'],
                'original_attempt': 1, 'original_source': FROZEN['run']['source'],
                'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
                'encoding': 'base64', 'chunks': count,
            }
            buffer.write('NATIVE_MODULE_RECEIPT_V1_START ' + json.dumps(meta, sort_keys=True) + '\n')
            for index in range(count):
                chunk = {'stream_id': meta['stream_id'], 'artifact_id': pin['id'],
                         'index': index,
                         'base64': encoded[index * utility['CHUNK_CHARS']:
                                           (index + 1) * utility['CHUNK_CHARS']]}
                buffer.write('NATIVE_MODULE_RECEIPT_V1_CHUNK ' + json.dumps(chunk, sort_keys=True) + '\n')
            buffer.write('NATIVE_MODULE_RECEIPT_V1_END ' + json.dumps(meta, sort_keys=True) + '\n')

        emit('zip', 'original.zip', raw)
        emit('metadata', 'receipt-summary.json', (OUTPUT / 'receipt-summary.json').read_bytes())
        for name, content in sorted(selected.items()):
            emit('member', name, content)
        utility['remaining'](deadline)
        stdout = buffer.getvalue().encode('utf-8')
        require(len(stdout) <= utility['MAX_STDOUT'], 'receipt_stdout_bound')
        sys.stdout.buffer.write(stdout)
        sys.stdout.buffer.flush()
        return 0
    except BaseException as exc:
        print('NATIVE_MODULE_RECEIPT_V1_ERROR ' + json.dumps({
            'status': 'FAIL', 'error_code': utility['fixed_error'](exc),
            'model_calls': 0, 'original_outputs_replaced': False,
        }, sort_keys=True), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
