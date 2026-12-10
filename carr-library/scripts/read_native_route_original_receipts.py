"""Read both first successful native route artifacts; never rerun models."""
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
RELAY_BRANCH = 'res11/plan6-native-route-originals-20261210'
FROZEN = json.loads(r'''{
  "schema": "res11-fixed-native-route-original-receipts/1",
  "repository": "Oleksii-debug/AudioTacticalFPS",
  "run": {
    "id": 48494028950,
    "attempt": 1,
    "source": "22cc52c857de60a6ffe542d3eca80b6d3e693cf1",
    "branch": "res11/plan6-native-qwen3-research-proof-20261209",
    "workflow_path": ".github/workflows/res11-native-qwen3-research-proof.yml",
    "event": "push",
    "status": "completed",
    "conclusion": "success"
  },
  "jobs": [
    {
      "id": 148971722184,
      "name": "zero-model-prerequisites",
      "status": "completed",
      "conclusion": "success"
    },
    {
      "id": 148972586374,
      "name": "first-ordinary-model-route",
      "status": "completed",
      "conclusion": "success"
    }
  ],
  "artifacts": [
    {
      "role": "prerequisites",
      "id": 16376121636,
      "name": "res11-native-qwen3-prerequisites-22cc52c857de60a6ffe542d3eca80b6d3e693cf1",
      "bytes": 44705,
      "sha256": "38c606e5a3429b2f5c7c54c1ea52b13bd2204c329d05b29cb335df75835cfa98",
      "job_id": 148971722184,
      "job_name": "zero-model-prerequisites",
      "job_conclusion": "success",
      "expected_files": 20
    },
    {
      "role": "ordinary-route",
      "id": 16376640908,
      "name": "res11-native-qwen3-first-ordinary-route-22cc52c857de60a6ffe542d3eca80b6d3e693cf1",
      "bytes": 63348,
      "sha256": "29bb4f93aef008933422c10ac710374fdb6a8938482f0e175243835fca052638",
      "job_id": 148972586374,
      "job_name": "first-ordinary-model-route",
      "job_conclusion": "success",
      "expected_files": 52
    }
  ],
  "frozen_metadata_source": "Exact first terminal attempt1 run/jobs/artifacts/source APIs and both complete job logs, independently read and sealed before this fixed receipt relay. One GET per original artifact, no retries or original source execution.",
  "original_api_blobs": {
    "run": {
      "bytes": 13598,
      "sha256": "ed9713f5fb5c0ba78864aa5ca0326cb3f15f2e833758fb21bbfbe133e44e0930",
      "blob_sha": "b7b61e3ba5fedbec61fa8aeeeea2f558eda6a73b"
    },
    "jobs": {
      "bytes": 8116,
      "sha256": "cd07ac01989e026be9a8bdae72380178892f1702bec2da36549dfe73f31dcb88",
      "blob_sha": "573c54cab09313649d8f539bb2743eab937a1844"
    },
    "artifacts": {
      "bytes": 1648,
      "sha256": "34bec06c8c6d3d2b9745989120a1b4277415b988a5e47dc7c2f851c306a75bdb",
      "blob_sha": "db17fb462654992f2ae04e4fc3cd963fb95c103c"
    },
    "source_commit": {
      "bytes": 1215,
      "sha256": "9179ebac623ebc953a24f428ef08362086adeb67aa8499d935649cca16c6ba6e",
      "blob_sha": "e2ef88bd6cfe310a4e282c717c200090c11fdda2"
    }
  },
  "original_full_job_logs": [
    {
      "job_id": 148971722184,
      "bytes": 349729,
      "sha256": "5c1401893fcbfb49fafef0d5478b32f441b8e3634069821bfa7d84240cbf879b",
      "blob_sha": "67a2f13e1c2216030a101ae377be5589fa538e36"
    },
    {
      "job_id": 148972586374,
      "bytes": 168545,
      "sha256": "ea7b806f3035eddab5eb7487695c3eed9f84b44e59ef18072dce86472377491d",
      "blob_sha": "53531e48b4180e26a409042d2c12c0c9abbd1757"
    }
  ],
  "original_product_result": "First native4B route PASS:70 focused controls,228 dynamic menu tests,113 synthetic native checks per language; actual116 native checks, exactly2 original POSTs, zero observer violations, completion/save/reopen/Stop, and outer ordinary controller cleanup CONFIRMED. General semantic quality and actual Windows30B loading are not claimed."
}''')
SELECTED = frozenset()
OUTPUT = Path('res11-native-route-originals-48494028950')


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
        token = os.environ.get('NATIVE_ROUTE_RECEIPT_GITHUB_TOKEN', '')
        frozen_raw = (json.dumps(FROZEN, sort_keys=True, ensure_ascii=False,
                                indent=2) + '\n').encode('utf-8')
        utility['first_bytes'](OUTPUT / 'frozen-original-metadata.json', frozen_raw)
        emitted_bytes = total_members = total_uncompressed = 0
        for pin in FROZEN['artifacts']:
            output = OUTPUT / pin['role']
            output.mkdir(exist_ok=False)
            # One GET for this fixed original artifact; the proven bounded HTTPS redirect
            # handler may follow the signed archive location. There is no retry.
            raw = utility['fetch'](
                utility['API'] + '/actions/artifacts/' + str(pin['id']) + '/zip',
                token=token, deadline=deadline, maximum=pin['bytes'],
                allow_redirects=True, partial=output / 'original.zip.partial')
            require(len(raw) == pin['bytes']
                    and hashlib.sha256(raw).hexdigest() == pin['sha256'],
                    'original_zip_identity')
            utility['first_bytes'](output / 'original.zip', raw)
            # The unchanged reader validates every member, actual length and CRC.
            # Members are inspected in memory and never extracted to member paths.
            inventory = utility['inspect_zip'](raw, forbidden=token.encode('utf-8'))
            total_members += inventory['members']
            total_uncompressed += inventory['uncompressed_bytes']
            require(total_members <= utility['MAX_MEMBERS']
                    and total_uncompressed <= utility['MAX_TOTAL'],
                    'combined_original_inventory_bound')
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
                'schema': 'res11-native-route-original-receipt/1',
                'status': 'PASS', 'scope': 'ORIGINAL_ARTIFACT_TRANSPORT_ONLY',
                'relay_source': source, 'relay_run': os.environ.get('GITHUB_RUN_ID'),
                'relay_attempt': 1, 'original': FROZEN, 'reader_sha256': READER_SHA256,
                'role': pin['role'], 'artifact': pin,
                'zip': {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()},
                'inventory': inventory, 'selected_members': sorted(selected),
                'selected_members_absent': sorted(SELECTED - selected.keys()),
                'artifact_fetches': 1, 'artifact_fetches_total_limit': 2, 'automatic_retry': False,
                'model_calls': 0, 'evaluation_calls': 0, 'product_source_executed': False,
                'original_outputs_replaced': False, 'original_conclusion': 'success',
                'elapsed_seconds': round(time.monotonic() - started, 6),
            }
            utility['first_json'](output / 'receipt-summary.json', summary)
            buffer = io.StringIO()

            def emit(kind, path, content):
                encoded = base64.b64encode(content).decode('ascii')
                count = math.ceil(len(encoded) / utility['CHUNK_CHARS'])
                meta = {
                    'schema': 'res11-native-route-receipt-payload/1',
                    'stream_id': pin['role'] + ':' + kind + ':' + path,
                    'role': pin['role'], 'kind': kind, 'path': path,
                    'artifact_id': pin['id'], 'original_run': FROZEN['run']['id'],
                    'original_attempt': 1, 'original_source': FROZEN['run']['source'],
                    'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
                    'encoding': 'base64', 'chunks': count,
                }
                buffer.write('NATIVE_ROUTE_RECEIPT_V1_START ' + json.dumps(meta, sort_keys=True) + '\n')
                for index in range(count):
                    chunk = {'stream_id': meta['stream_id'], 'artifact_id': pin['id'],
                             'index': index,
                             'base64': encoded[index * utility['CHUNK_CHARS']:
                                               (index + 1) * utility['CHUNK_CHARS']]}
                    buffer.write('NATIVE_ROUTE_RECEIPT_V1_CHUNK ' + json.dumps(chunk, sort_keys=True) + '\n')
                buffer.write('NATIVE_ROUTE_RECEIPT_V1_END ' + json.dumps(meta, sort_keys=True) + '\n')

            emit('zip', 'original.zip', raw)
            emit('metadata', 'receipt-summary.json', (output / 'receipt-summary.json').read_bytes())
            for name, content in sorted(selected.items()):
                emit('member', name, content)
            utility['remaining'](deadline)
            stdout = buffer.getvalue().encode('utf-8')
            emitted_bytes += len(stdout)
            require(emitted_bytes <= utility['MAX_STDOUT'], 'receipt_stdout_bound')
            sys.stdout.buffer.write(stdout)
            sys.stdout.buffer.flush()
        return 0
    except BaseException as exc:
        print('NATIVE_ROUTE_RECEIPT_V1_ERROR ' + json.dumps({
            'status': 'FAIL', 'error_code': utility['fixed_error'](exc),
            'model_calls': 0, 'original_outputs_replaced': False,
        }, sort_keys=True), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
