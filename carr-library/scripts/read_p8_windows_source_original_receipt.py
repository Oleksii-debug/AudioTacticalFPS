"""Read the first Windows P8 source-gate failure artifact; never rerun its source."""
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
RELAY_BRANCH = 'res11/plan6-p8-windows-source-original-20261210'
FROZEN = json.loads(r'''{
  "schema": "res11-fixed-p8-windows-source-original-receipt/1",
  "repository": "Oleksii-debug/AudioTacticalFPS",
  "run": {
    "id": 48500609583,
    "attempt": 1,
    "source": "329f51301edc32bcd9f1be19de7bf88117d7379a",
    "branch": "res11/plan6-p8-windows-resource-preparation-20261210",
    "workflow_path": ".github/workflows/res11-p8-windows-resource-preparation.yml",
    "event": "push",
    "status": "completed",
    "conclusion": "failure"
  },
  "jobs": [
    {
      "id": 148993707277,
      "name": "Source gates then one permanent-source P8 derivation; zero inference",
      "status": "completed",
      "conclusion": "failure"
    }
  ],
  "artifact": {
    "id": 16379428335,
    "name": "res11-p8-first-windows-permanent-preparation-329f51301edc32bcd9f1be19de7bf88117d7379a",
    "bytes": 153125,
    "sha256": "d9e79745fd0dcf96834f0d954f640a919a155d9b5d3c428b1e1d8d0b350f87e4",
    "job_id": 148993707277,
    "expected_files": 15
  },
  "frozen_metadata_source": "Exact first terminal attempt 1 run/jobs/artifacts/source APIs and full job log, independently read and matched before this fixed receipt relay. Exactly one original artifact request; no retries or original source execution.",
  "original_api_blobs": {
    "run": {
      "blob_sha": "07e81d09345dea521ea0c4dd72c16e67d9e00d0c",
      "bytes": 13634,
      "sha256": "9cd9920eecbd5944031d564e31df397877a089f9f413b267bfc420bc278adc76"
    },
    "jobs": {
      "blob_sha": "77e0628a66221fe1650c5699c20d0f263272b7bd",
      "bytes": 4959,
      "sha256": "67954963b0fa7a4d984820bca7c9d6c50cdbf7fdd6167b51c46d42bc867ec7b0"
    },
    "artifacts": {
      "blob_sha": "fef8de424b575f30cc24aaffe6a558f05446bfff",
      "bytes": 853,
      "sha256": "1656b2ee970d3d94085821403a765aa9cc1b64694e131808e7d1207e2f3aea84"
    },
    "source_commit": {
      "blob_sha": "6a2437c92415254c1a0c8af0e96bda9baf48aa9f",
      "bytes": 1252,
      "sha256": "2f2ace43f4457486ffb7771c1ccd901b24020c5663d15c0adfc820c81f2df91d"
    }
  },
  "original_full_job_log": {
    "job_id": 148993707277,
    "blob_sha": "cceac9512bc8b02855b4a8614fce927ae1007172",
    "bytes": 176004,
    "sha256": "aa887919ef2561cb81c57991b5eca0272d498a6c6372b7fa528f5c34fd865c66"
  },
  "original_failure_archive": {
    "commit": "a4872572dbafef2bd9cfe2ff957392741343a214",
    "tree": "89f425be83b0796cf68201f3c494289556ec72ad",
    "intake_blob": "4586525da85326e86dd251ee43260aa94cf08cdf"
  },
  "original_product_result": "FAIL at source gate: all 57 focused controls passed; retained owned-audio 27 passed and model-bundle 12 passed; retained local-model setup suite had 22 passes and 13 failures because the offline runner denied its loopback fixtures. Actual permanent resource preparation was skipped; zero model resource bodies and zero model calls. The original failure and all outputs remain unchanged."
}''')
SELECTED = frozenset()
OUTPUT = Path('res11-p8-windows-source-original-48500609583')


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
        token = os.environ.get('P8_WINDOWS_SOURCE_RECEIPT_GITHUB_TOKEN', '')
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
            'schema': 'res11-p8-windows-source-original-receipt/1',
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
                'schema': 'res11-p8-windows-source-receipt-payload/1',
                'stream_id': kind + ':' + path, 'kind': kind, 'path': path,
                'artifact_id': pin['id'], 'original_run': FROZEN['run']['id'],
                'original_attempt': 1, 'original_source': FROZEN['run']['source'],
                'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
                'encoding': 'base64', 'chunks': count,
            }
            buffer.write('P8_WINDOWS_SOURCE_RECEIPT_V1_START ' + json.dumps(meta, sort_keys=True) + '\n')
            for index in range(count):
                chunk = {'stream_id': meta['stream_id'], 'artifact_id': pin['id'],
                         'index': index,
                         'base64': encoded[index * utility['CHUNK_CHARS']:
                                           (index + 1) * utility['CHUNK_CHARS']]}
                buffer.write('P8_WINDOWS_SOURCE_RECEIPT_V1_CHUNK ' + json.dumps(chunk, sort_keys=True) + '\n')
            buffer.write('P8_WINDOWS_SOURCE_RECEIPT_V1_END ' + json.dumps(meta, sort_keys=True) + '\n')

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
        print('P8_WINDOWS_SOURCE_RECEIPT_V1_ERROR ' + json.dumps({
            'status': 'FAIL', 'error_code': utility['fixed_error'](exc),
            'model_calls': 0, 'original_outputs_replaced': False,
        }, sort_keys=True), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
