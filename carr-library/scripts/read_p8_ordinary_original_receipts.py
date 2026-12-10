"""Read the complete first P8 ordinary artifacts; never rerun source or models."""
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
RELAY_BRANCH = 'res11/plan6-p8-ordinary-originals-20261210'
FROZEN = json.loads(r'''{
  "schema": "res11-fixed-p8-ordinary-original-receipts/1",
  "repository": "Oleksii-debug/AudioTacticalFPS",
  "run": {
    "id": 48499847329,
    "attempt": 1,
    "source": "2e855b2d8e508af237b3d2542f870d8b8510292a",
    "branch": "res11/plan6-p8-ordinary-regression-20261210",
    "workflow_path": ".github/workflows/res11-p8-ordinary-regression.yml",
    "event": "push",
    "status": "completed",
    "conclusion": "failure"
  },
  "jobs": [
    {
      "id": 148991136570,
      "name": "source (ubuntu-24.04)",
      "status": "completed",
      "conclusion": "success"
    },
    {
      "id": 148991137213,
      "name": "source (windows-2022)",
      "status": "completed",
      "conclusion": "success"
    },
    {
      "id": 148993198049,
      "name": "windows-model-evaluation",
      "status": "completed",
      "conclusion": "failure"
    }
  ],
  "artifacts": [
    {
      "role": "ubuntu-source",
      "id": 16379227665,
      "name": "res11-p8-source-ubuntu-24.04-2e855b2d8e508af237b3d2542f870d8b8510292a",
      "bytes": 98249,
      "sha256": "e649b67f7b0e3a8d60f89046bea47b3d0437358290dbe336dbac099a179ba4d8",
      "job_id": 148991136570,
      "job_name": "source (ubuntu-24.04)",
      "job_conclusion": "success"
    },
    {
      "role": "windows-model-evaluation",
      "id": 16381300840,
      "name": "res11-p8-model-evaluation-2e855b2d8e508af237b3d2542f870d8b8510292a",
      "bytes": 545122,
      "sha256": "32e84d8388de8fa1ee7a6e831394eb3cbe20eec78cf3161b94cd205310c0772e",
      "job_id": 148993198049,
      "job_name": "windows-model-evaluation",
      "job_conclusion": "failure"
    },
    {
      "role": "windows-source",
      "id": 16380782457,
      "name": "res11-p8-source-windows-2022-2e855b2d8e508af237b3d2542f870d8b8510292a",
      "bytes": 96983,
      "sha256": "2b6ffb61ee2207889fe14dca3c6b4fb0aa29681a896d0db1a863c8d9a0f4697a",
      "job_id": 148991137213,
      "job_name": "source (windows-2022)",
      "job_conclusion": "success"
    }
  ],
  "original_api_sha256": {
    "run": "2e167c59c3f4d57fff761ee2d79c5ee89e593cd8ffcd35a1f91e0a752cad9823",
    "jobs": "6d6b6a777693c08ffec7d00d2b0398dd2cedcff6dd07c08908f923e2cc52c85e",
    "artifacts": "b76e83544be3796fa3e6f9a1d953dbb71c6618aa153a50dbba54452a087ef831"
  },
  "original_full_model_log": {
    "bytes": 3667792,
    "sha256": "408ea0121ea8d576cf5a3ead308e2646c2dc288a6a33c47750252beb4a1b1de9"
  },
  "original_product_result": "Both source gates (63 suites per OS) passed. The first ordinary campaign ended FAIL; terminal qualifier reports 12 failures with 21 primary reports and 15 quality scopes. Original replay and all detailed quality outcomes await independent review of the authenticated original artifact members; no quality or default acceptance is inferred.",
  "transport": "Exactly one GET for each of the three fixed original artifacts. Frame every complete ZIP and full validated inventory; independently decode original members from those ZIP bytes. No source/model rerun, regenerated report, substituted cutoff or acceptance relabelling."
}''')
SELECTED = frozenset()
OUTPUT = Path('res11-p8-ordinary-originals-48499847329')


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
        token = os.environ.get('P8_ORDINARY_RECEIPT_GITHUB_TOKEN', '')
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
                'schema': 'res11-p8-ordinary-original-receipt/1',
                'status': 'PASS', 'scope': 'ORIGINAL_ARTIFACT_TRANSPORT_ONLY',
                'relay_source': source, 'relay_run': os.environ.get('GITHUB_RUN_ID'),
                'relay_attempt': 1, 'original': FROZEN, 'reader_sha256': READER_SHA256,
                'role': pin['role'], 'artifact': pin,
                'zip': {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()},
                'inventory': inventory, 'selected_members': sorted(selected),
                'selected_members_absent': sorted(SELECTED - selected.keys()),
                'artifact_fetches': 1, 'artifact_fetches_total_limit': 3, 'automatic_retry': False,
                'model_calls': 0, 'evaluation_calls': 0, 'product_source_executed': False,
                'original_outputs_replaced': False, 'original_conclusion': 'failure',
                'elapsed_seconds': round(time.monotonic() - started, 6),
            }
            utility['first_json'](output / 'receipt-summary.json', summary)
            buffer = io.StringIO()

            def emit(kind, path, content):
                encoded = base64.b64encode(content).decode('ascii')
                count = math.ceil(len(encoded) / utility['CHUNK_CHARS'])
                meta = {
                    'schema': 'res11-p8-ordinary-receipt-payload/1',
                    'stream_id': pin['role'] + ':' + kind + ':' + path,
                    'role': pin['role'], 'kind': kind, 'path': path,
                    'artifact_id': pin['id'], 'original_run': FROZEN['run']['id'],
                    'original_attempt': 1, 'original_source': FROZEN['run']['source'],
                    'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
                    'encoding': 'base64', 'chunks': count,
                }
                buffer.write('P8_ORDINARY_RECEIPT_V1_START ' + json.dumps(meta, sort_keys=True) + '\n')
                for index in range(count):
                    chunk = {'stream_id': meta['stream_id'], 'artifact_id': pin['id'],
                             'index': index,
                             'base64': encoded[index * utility['CHUNK_CHARS']:
                                               (index + 1) * utility['CHUNK_CHARS']]}
                    buffer.write('P8_ORDINARY_RECEIPT_V1_CHUNK ' + json.dumps(chunk, sort_keys=True) + '\n')
                buffer.write('P8_ORDINARY_RECEIPT_V1_END ' + json.dumps(meta, sort_keys=True) + '\n')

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
        print('P8_ORDINARY_RECEIPT_V1_ERROR ' + json.dumps({
            'status': 'FAIL', 'error_code': utility['fixed_error'](exc),
            'model_calls': 0, 'original_outputs_replaced': False,
        }, sort_keys=True), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
