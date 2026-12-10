"""Read the two first P8 source artifacts; never rerun source or models."""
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
RELAY_BRANCH = 'res11/plan6-p8-source-original-receipts-20261210'
FROZEN = json.loads(r'''{
  "schema": "res11-fixed-p8-source-original-receipts/1",
  "repository": "Oleksii-debug/AudioTacticalFPS",
  "run": {
    "id": 48491285808,
    "attempt": 1,
    "source": "c67bbcadb4dcf5c4a60960309c2deabba2ef5ca1",
    "branch": "res11/plan6-p8-joint-development-20261209",
    "workflow_path": ".github/workflows/res11-p8-joint-development.yml",
    "event": "push",
    "status": "completed",
    "conclusion": "failure"
  },
  "jobs": [
    {
      "id": 148962529046,
      "name": "source (windows-2022)",
      "status": "completed",
      "conclusion": "failure"
    },
    {
      "id": 148962529492,
      "name": "source (ubuntu-24.04)",
      "status": "completed",
      "conclusion": "success"
    },
    {
      "id": 148963394406,
      "name": "windows-development",
      "status": "completed",
      "conclusion": "skipped"
    }
  ],
  "artifacts": [
    {
      "role": "ubuntu-source",
      "id": 16374283228,
      "name": "res11-p8-development-source-ubuntu-24.04-c67bbcadb4dcf5c4a60960309c2deabba2ef5ca1",
      "bytes": 48135,
      "sha256": "0e5a5998b5344f85e88e8efaab17c315b9a3c05ab9863242882992dfb17e924f",
      "job_id": 148962529492,
      "job_name": "source (ubuntu-24.04)",
      "job_conclusion": "success",
      "expected_files": 5
    },
    {
      "role": "windows-source",
      "id": 16373548891,
      "name": "res11-p8-development-source-windows-2022-c67bbcadb4dcf5c4a60960309c2deabba2ef5ca1",
      "bytes": 48065,
      "sha256": "a24e9bdac1e6ebc4e69846b4e269ce7ce2d58a5f55a1122e587a552676739a20",
      "job_id": 148962529046,
      "job_name": "source (windows-2022)",
      "job_conclusion": "failure",
      "expected_files": 5
    }
  ],
  "frozen_metadata_source": "Exact archived terminal attempt1 APIs and both complete original job logs; one fixed GET per source artifact, at most two total. No source or model retry.",
  "original_archive": {
    "commit": "240d57850cd99875beec916d025a6b870e251424",
    "tree": "2c51c5e3126db9c3e0005ff895529ef0fa7d497e",
    "intake": {
      "path": "carr-library/docs/release-control/evidence/plan6-first-p8-source-c67bb-20261210/root-intake.json",
      "blob_sha": "c67375e718812cbba4be7bd9b7453fdd7cd47a29",
      "bytes": 13278,
      "sha256": "a2e27ac038a28e40a3cd5a9b8f4ecf91dfca83718fa96fcbc3e6f64ebf4236b3"
    }
  },
  "original_api_sha256": {
    "run": "cade2ecfae6361a593dc7d399bd7a98d65859fe5e88c1346e315a09bd07e3516",
    "jobs": "b2308afa34d6e73243fabb0b3db5708beca80ef8d8c12693cd2f013602e42d13",
    "artifacts": "a043f826ced9f741e508f5c022be00ecb5050f3c58791706318a85229365da16",
    "source-commit": "21dad66b399bf09a36c4404524d2d8da308529a283ff87f0bc48062eb3daabb8"
  },
  "original_full_job_logs": [
    {
      "path": "carr-library/docs/release-control/evidence/plan6-first-p8-source-c67bb-20261210/original-ubuntu-source.log",
      "blob_sha": "fbcb9082aab311cf21b53fc68ffd92327ce9cb25",
      "bytes": 245989,
      "sha256": "8fba6bebae9517a62dcf741eb08120fdfdd54c6c8353da2fdb5db15247d965fe"
    },
    {
      "path": "carr-library/docs/release-control/evidence/plan6-first-p8-source-c67bb-20261210/original-windows-source.log",
      "blob_sha": "c8a5888535822f368a6f493e7869794a6724d803",
      "bytes": 240419,
      "sha256": "ab53027d00d5cb0ebc4792bae11cb2687826a509ca8d3b7248d476d6d4489765"
    }
  ],
  "original_product_result": "First source gate FAIL: Windows acquisition path fixture1failure, Ubuntu808pass, actual development skipped; zero model sessions, inference calls, threshold selection or quality scores. These original results remain unchanged."
}''')
SELECTED = frozenset((
    'dependencies.json',
    'p8-preflight.json',
    'source-tree.txt',
    'strict-source.txt',
    'tested-commit.txt',
))
OUTPUT = Path('res11-p8-source-originals-48491285808')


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
        token = os.environ.get('P8_SOURCE_RECEIPT_GITHUB_TOKEN', '')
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
                'schema': 'res11-p8-source-original-receipt/1',
                'status': 'PASS', 'scope': 'ORIGINAL_ARTIFACT_TRANSPORT_ONLY',
                'relay_source': source, 'relay_run': os.environ.get('GITHUB_RUN_ID'),
                'relay_attempt': 1, 'original': FROZEN, 'reader_sha256': READER_SHA256,
                'role': pin['role'], 'artifact': pin,
                'zip': {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()},
                'inventory': inventory, 'selected_members': sorted(selected),
                'selected_members_absent': sorted(SELECTED - selected.keys()),
                'artifact_fetches': 1, 'artifact_fetches_total_limit': 2, 'automatic_retry': False,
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
                    'schema': 'res11-p8-source-receipt-payload/1',
                    'stream_id': pin['role'] + ':' + kind + ':' + path,
                    'role': pin['role'], 'kind': kind, 'path': path,
                    'artifact_id': pin['id'], 'original_run': FROZEN['run']['id'],
                    'original_attempt': 1, 'original_source': FROZEN['run']['source'],
                    'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
                    'encoding': 'base64', 'chunks': count,
                }
                buffer.write('P8_SOURCE_RECEIPT_V1_START ' + json.dumps(meta, sort_keys=True) + '\n')
                for index in range(count):
                    chunk = {'stream_id': meta['stream_id'], 'artifact_id': pin['id'],
                             'index': index,
                             'base64': encoded[index * utility['CHUNK_CHARS']:
                                               (index + 1) * utility['CHUNK_CHARS']]}
                    buffer.write('P8_SOURCE_RECEIPT_V1_CHUNK ' + json.dumps(chunk, sort_keys=True) + '\n')
                buffer.write('P8_SOURCE_RECEIPT_V1_END ' + json.dumps(meta, sort_keys=True) + '\n')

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
        print('P8_SOURCE_RECEIPT_V1_ERROR ' + json.dumps({
            'status': 'FAIL', 'error_code': utility['fixed_error'](exc),
            'model_calls': 0, 'original_outputs_replaced': False,
        }, sort_keys=True), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
