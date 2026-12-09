"""Run exact Set-Content pipeline and direct Python marker benchmark."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--powershell', type=Path, required=True)
parser.add_argument('--python', type=Path, default=Path(sys.executable))
parser.add_argument('--cases', type=int, default=25133)
args = parser.parse_args()
POWERSHELL, PYTHON, CASES = args.powershell.resolve(), args.python.resolve(), args.cases
if CASES <= 0:
    parser.error('--cases must be positive')
version = subprocess.check_output([str(POWERSHELL), '-NoLogo', '-NoProfile', '-NonInteractive',
                                   '-Command', '$PSVersionTable.GitCommitId'], text=True).strip()
assert version == '7.7.0', 'Use the exact reviewed PowerShell release'
records = []
env = dict(os.environ, PYTHONUTF8='1', PYTHONUNBUFFERED='1')
with tempfile.TemporaryDirectory(prefix='audio-markers-') as temporary:
    for mode in ('stdout', 'legacy', 'python-markers'):
        destination = Path(temporary) / mode
        output = Path(temporary) / (mode + '.stdout')
        command = [str(POWERSHELL), '-NoLogo', '-NoProfile', '-NonInteractive',
                   '-File', str(ROOT / 'pipeline.ps1'), '-Python', str(PYTHON),
                   '-Producer', str(ROOT / 'producer.py'), '-Destination', str(destination),
                   '-Cases', str(CASES), '-Mode', mode]
        print('START ' + mode, flush=True)
        started = time.monotonic()
        with output.open('wb') as stream:
            process = subprocess.run(command, env=env, stdout=stream, stderr=subprocess.STDOUT)
        elapsed = time.monotonic() - started
        raw = output.read_bytes()
        assert process.returncode == 0, raw[-4000:]
        paths = ('audio-source-last-start.txt', 'audio-source-last-end.txt')
        markers = ({name: (destination / 'audio-ci-results' / name).read_bytes().decode('utf-8-sig')
                    for name in paths} if mode != 'stdout' else {})
        record = dict(mode=mode, cases=CASES, seconds=elapsed, stdout_bytes=len(raw),
                      stdout_sha256=hashlib.sha256(raw).hexdigest(),
                      marker_updates=2 * CASES if mode != 'stdout' else 0, markers=markers)
        records.append(record)
        print(json.dumps(record, ensure_ascii=False), flush=True)
assert len({r['stdout_sha256'] for r in records}) == 1, 'Forwarded output differs'
assert records[1]['markers'] == records[2]['markers'], 'Final markers differ'
result = dict(schema='resonance-audio-marker-overhead-benchmark/1',
              host=platform.platform(), powershell='7.7.0 Linux x64',
              powershell_archive_sha256='c89d9c682d2c403dfe726f3df948e359675235a5bd6fab535776de69729ca0cb',
              powershell_binary_sha256=hashlib.sha256(POWERSHELL.read_bytes()).hexdigest(),
              python=subprocess.check_output([str(PYTHON), '--version'], text=True).strip(),
              cases=CASES, records=records,
              limits='Synthetic marker/reporting workload on Linux, not a measured Windows total or a complete test run',
              preserved='Exact stdout bytes and final marker values are identical')
(ROOT / 'measurement.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print('DONE markers and stdout bytes match', flush=True)
