"""Read the complete first P8 development artifacts; never rerun source or models."""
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
RELAY_BRANCH = 'res11/plan6-p8-development-original-receipts-20261210'
FROZEN = json.loads(r'''{
  "schema": "res11-fixed-p8-development-original-receipts/1",
  "repository": "Oleksii-debug/AudioTacticalFPS",
  "run": {
    "id": 48492342637,
    "attempt": 1,
    "source": "f4e0052574ac093ae83183fc533265a815c8dcd2",
    "branch": "res11/plan6-p8-joint-development-20261209",
    "workflow_path": ".github/workflows/res11-p8-joint-development.yml",
    "event": "push",
    "status": "completed",
    "conclusion": "success"
  },
  "jobs": [
    {
      "id": 148966055021,
      "name": "source (ubuntu-24.04)",
      "status": "completed",
      "conclusion": "success"
    },
    {
      "id": 148966055237,
      "name": "source (windows-2022)",
      "status": "completed",
      "conclusion": "success"
    },
    {
      "id": 148966946288,
      "name": "windows-development",
      "status": "completed",
      "conclusion": "success"
    }
  ],
  "artifacts": [
    {
      "role": "ubuntu-source",
      "id": 16375526873,
      "name": "res11-p8-development-source-ubuntu-24.04-f4e0052574ac093ae83183fc533265a815c8dcd2",
      "bytes": 48193,
      "sha256": "64680b7326bb154f43854fe1f970005af733b4528cd00b99165e6177814dec9f",
      "job_id": 148966055021,
      "job_name": "source (ubuntu-24.04)",
      "job_conclusion": "success"
    },
    {
      "role": "windows-development",
      "id": 16375309140,
      "name": "res11-p8-first-development-f4e0052574ac093ae83183fc533265a815c8dcd2",
      "bytes": 218528,
      "sha256": "00ceccdc0eca079043ea9b76669eba84dab5c888615a88187661fcff0123cdd0",
      "job_id": 148966946288,
      "job_name": "windows-development",
      "job_conclusion": "success"
    },
    {
      "role": "windows-source",
      "id": 16374239535,
      "name": "res11-p8-development-source-windows-2022-f4e0052574ac093ae83183fc533265a815c8dcd2",
      "bytes": 47730,
      "sha256": "d2e86eb731fb612e78389832c508ecea535e2734a12c83624ce0f55dc36d94e8",
      "job_id": 148966055237,
      "job_name": "source (windows-2022)",
      "job_conclusion": "success"
    }
  ],
  "original_api_sha256": {
    "run": "7c10e021fa1f04db7ad9c73ad94774ac05041ec2098d71703e96132805067d2c",
    "jobs": "e0c9706fe8fbdc060443eba70801afd46a5a61c3a0ff71c7643065db0ac132f7",
    "artifacts": "0804e692dd8c92f73c108cc4eb2869d1b585cde006ff5ed3a15e234ccdb2d4b5"
  },
  "original_full_development_log": {
    "bytes": 86435,
    "sha256": "72d25f44951647c3b07fc94695032b098b3d57974f3780569f3e0c6dfe7811ca"
  },
  "original_product_result": "Both existing source gates and first actual development completed successfully. Observed selection status CANDIDATE_REQUIRES_ACTUAL_REPLAY; ordinary quality and default activation remain unassessed.",
  "transport": "Exactly one GET for each of the three fixed original artifacts. Frame every complete ZIP and full validated inventory; root separately decodes original members from those ZIP bytes. No source/model rerun, regenerated feature, substituted cutoff or acceptance relabelling."
}''')
SELECTED = frozenset()
OUTPUT = Path('res11-p8-development-originals-48492342637')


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
        token = os.environ.get('P8_DEVELOPMENT_RECEIPT_GITHUB_TOKEN', '')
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
                'schema': 'res11-p8-development-original-receipt/1',
                'status': 'PASS', 'scope': 'ORIGINAL_ARTIFACT_TRANSPORT_ONLY',
                'relay_source': source, 'relay_run': os.environ.get('GITHUB_RUN_ID'),
                'relay_attempt': 1, 'original': FROZEN, 'reader_sha256': READER_SHA256,
                'role': pin['role'], 'artifact': pin,
                'zip': {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()},
                'inventory': inventory, 'selected_members': sorted(selected),
                'selected_members_absent': sorted(SELECTED - selected.keys()),
                'artifact_fetches': 1, 'artifact_fetches_total_limit': 3, 'automatic_retry': False,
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
                    'schema': 'res11-p8-development-receipt-payload/1',
                    'stream_id': pin['role'] + ':' + kind + ':' + path,
                    'role': pin['role'], 'kind': kind, 'path': path,
                    'artifact_id': pin['id'], 'original_run': FROZEN['run']['id'],
                    'original_attempt': 1, 'original_source': FROZEN['run']['source'],
                    'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
                    'encoding': 'base64', 'chunks': count,
                }
                buffer.write('P8_DEVELOPMENT_RECEIPT_V1_START ' + json.dumps(meta, sort_keys=True) + '\n')
                for index in range(count):
                    chunk = {'stream_id': meta['stream_id'], 'artifact_id': pin['id'],
                             'index': index,
                             'base64': encoded[index * utility['CHUNK_CHARS']:
                                               (index + 1) * utility['CHUNK_CHARS']]}
                    buffer.write('P8_DEVELOPMENT_RECEIPT_V1_CHUNK ' + json.dumps(chunk, sort_keys=True) + '\n')
                buffer.write('P8_DEVELOPMENT_RECEIPT_V1_END ' + json.dumps(meta, sort_keys=True) + '\n')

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
        print('P8_DEVELOPMENT_RECEIPT_V1_ERROR ' + json.dumps({
            'status': 'FAIL', 'error_code': utility['fixed_error'](exc),
            'model_calls': 0, 'original_outputs_replaced': False,
        }, sort_keys=True), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
