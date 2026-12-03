"""Prepare exact upstream NVDA test tools in a new disposable Windows directory.

The executable, plugin and spy synthesizer never enter the product wheel or
release bundle. Only textual receipts and synthetic test transcripts are kept.
"""
from argparse import ArgumentParser
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request
from zipfile import ZipFile


def selected_source_commit(value=None):
    """Keep source identity separate from a cross-repository workflow event."""
    selected = os.environ.get('GITHUB_SHA') if value is None else value
    if (type(selected) is not str or len(selected) != 40
            or any(character not in '0123456789abcdef' for character in selected)):
        raise ValueError('Qualification requires a full lowercase source commit SHA.')
    return selected


def digest(path):
    raw = path.read_bytes()
    return {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}


def retrieve(entry):
    with urllib.request.urlopen(entry['url'], timeout=60) as response:
        raw = response.read(entry['bytes'] + 1)
    if len(raw) != entry['bytes']:
        raise ValueError('Pinned upstream byte count differs: ' + entry['url'])
    if 'sha256' in entry and sha256(raw).hexdigest() != entry['sha256']:
        raise ValueError('Pinned upstream SHA256 differs: ' + entry['url'])
    if 'git_blob_sha1' in entry:
        actual = sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
        if actual != entry['git_blob_sha1']:
            raise ValueError('Pinned upstream Git blob differs: ' + entry['url'])
    return raw


def prepare(destination, report, source_commit=None):
    if sys.platform != 'win32' or os.environ.get('GITHUB_ACTIONS') != 'true':
        raise RuntimeError('This qualification uses a disposable Windows Actions runner only.')
    expected = selected_source_commit(source_commit)
    workflow_commit = selected_source_commit()
    checkout = Path(__file__).resolve().parents[3]
    actual = subprocess.check_output(['git', '-C', str(checkout.parent), 'rev-parse', 'HEAD'],
                                    text=True, timeout=15).strip()
    if actual != expected:
        raise ValueError('Checked-out source differs from the selected source commit.')
    pins_path = Path(__file__).with_name('inputs.json')
    pins = json.loads(pins_path.read_text(encoding='utf-8'))
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=False)
    report = report.resolve()
    report.parent.mkdir(parents=True, exist_ok=True)
    installer = destination / pins['installer']['filename']
    installer.write_bytes(retrieve(pins['installer']))
    wheel = destination / pins['robotremoteserver']['filename']
    wheel.write_bytes(retrieve(pins['robotremoteserver']))
    received = []
    for row in pins['sources']:
        target = destination / row['destination']
        if not target.resolve().is_relative_to(destination):
            raise ValueError('Qualification source destination escaped its new directory.')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(retrieve(row))
        received.append({'source': row['source'], 'destination': row['destination'],
                         'git_blob_sha1': row['git_blob_sha1'], **digest(target)})
    dependency = destination / 'profile/scratchpad/globalPlugins/speechSpyGlobalPlugin/libs/robotremoteserver.py'
    dependency.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(wheel) as package:
        members = [item for item in package.infolist() if item.filename == 'robotremoteserver.py']
        if len(members) != 1 or not 1 <= members[0].file_size <= 128 * 1024:
            raise ValueError('The pinned remote-server wheel has no unique bounded Python module.')
        dependency.write_bytes(package.read(members[0]))
    portable = destination / 'portable'
    if portable.exists():
        raise FileExistsError(portable)
    log = report.parent / 'nvda-portable-creation.txt'
    with log.open('wb') as output:
        completed = subprocess.run([str(installer), '--create-portable-silent',
            '--portable-path=' + str(portable), '--minimal', '--no-sr-flag'],
            stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
            timeout=240, check=False)
    if completed.returncode != 0:
        raise RuntimeError('The pinned NVDA installer failed: ' + str(completed.returncode))
    executable = portable / 'nvda.exe'
    if not executable.is_file():
        raise RuntimeError('The official installer did not create its portable executable.')
    receipt = {'schema': 'res13-nvda-inputs/1', 'status': 'PASS',
        'source_commit': actual, 'workflow_commit': workflow_commit,
        'nvda_release': pins['nvda_release'], 'nvda_commit': pins['nvda_commit'],
        'pins': digest(pins_path), 'installer': digest(installer),
        'upstream_sources': received, 'robotremoteserver_wheel': digest(wheel),
        'robotremoteserver_module': digest(dependency), 'nvda_executable': digest(executable),
        'portable': str(portable), 'profile': str(destination / 'profile'),
        'boundary': pins['boundary']}
    report.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: receipt[key] for key in ('status', 'source_commit', 'nvda_release',
        'nvda_commit', 'nvda_executable', 'boundary')}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--source-commit',
                        help='Exact source checkout commit; defaults to the workflow event SHA.')
    args = parser.parse_args()
    prepare(args.destination, args.report, args.source_commit)
