"""Verify the existing wheel against a locally available publication commit."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--repo', required=True, type=Path)
parser.add_argument('--wheel', required=True, type=Path)
parser.add_argument('--commit', required=True)
parser.add_argument('--output', type=Path)
args = parser.parse_args()
repo = args.repo.resolve(strict=True)
script = repo / 'carr-library/packaging/source_wheel.py'
committed = subprocess.check_output([
    'git', '-C', str(repo), 'show', args.commit + ':carr-library/packaging/source_wheel.py'])
if script.read_bytes() != committed:
    raise SystemExit('The verifier differs from the selected committed verifier.')
spec = importlib.util.spec_from_file_location('canonical_published_wheel_verifier', script)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
result = module.verify_application_wheel(args.wheel, repo, args.commit)
record = {'state': 'PASS', 'source_commit': args.commit,
          'wheel': str(args.wheel.resolve(strict=True)),
          'wheel_sha256': hashlib.sha256(args.wheel.read_bytes()).hexdigest(),
          'verifier_source_sha256': hashlib.sha256(committed).hexdigest(),
          'verification': result,
          'scope': 'Reverification of existing wheel bytes only; no rebuild or test rerun.'}
encoded = json.dumps(record, indent=2) + '\n'
if args.output is not None:
    args.output.write_text(encoded, encoding='utf-8')
print(encoded, end='')
