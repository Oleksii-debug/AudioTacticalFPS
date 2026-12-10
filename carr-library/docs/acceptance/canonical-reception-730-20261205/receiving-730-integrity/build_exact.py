"""Build a fresh committed-source wheel and retain its exact verification."""
import argparse
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
from zipfile import ZipFile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--repo', required=True, type=Path)
parser.add_argument('--commit', required=True)
parser.add_argument('--work', required=True, type=Path)
parser.add_argument('--evidence', required=True, type=Path)
parser.add_argument('--builder-python', required=True, type=Path)
parser.add_argument('--source-result', type=Path)
args = parser.parse_args()
assert re.fullmatch('[0-9a-f]{40}', args.commit)
repo = args.repo.resolve(strict=True)
work = args.work.resolve()
evidence = args.evidence.resolve(strict=True)
source_result_path = args.source_result or (evidence / 'source-strict.json')
source_result = json.loads(source_result_path.read_text())
assert source_result['status'] == 'PASS' and source_result['source_commit'] == args.commit


def git(*arguments):
    return subprocess.check_output(['git', '-C', str(repo), *arguments])


assert git('rev-parse', args.commit + '^{commit}').decode().strip() == args.commit
historical = Path('/workspace/scratch/65d05310cdc5/installed-c1d6-qualification/dist/universal_research_library-0.2.0.dev3-py3-none-any.whl')
historical_sha = hashlib.sha256(historical.read_bytes()).hexdigest()
assert historical_sha == '8fc7ab9b4be1bf336d9b14094e1198d7abdbc540187989a5823bfd25c69b5d37'
env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
env.pop('PYTHONPATH', None)
builder = json.loads(subprocess.check_output([str(args.builder_python), '-B', '-c',
    'import importlib.metadata as m,json,sys; print(json.dumps(dict(python=sys.version,setuptools=m.version("setuptools"),wheel=m.version("wheel"))))'], env=env))
work.mkdir()
snapshot_paths = ['carr-library/pyproject.toml', 'carr-library/MANIFEST.in',
                  'carr-library/src', 'carr-library/bootstrap', 'carr-library/docs/RUNNING.md']
snapshot = git('archive', '--format=tar', args.commit, *snapshot_paths)
(work / 'source-snapshot.tar').write_bytes(snapshot)
source = work / 'build-source'
source.mkdir()
with tarfile.open(fileobj=io.BytesIO(snapshot)) as archive:
    archive.extractall(source, filter='data')
dist = work / 'dist'
dist.mkdir()
command = [str(args.builder_python), '-B', '-c',
           'import sys; from setuptools.build_meta import build_wheel; print(build_wheel(sys.argv[1]))', str(dist)]
with (evidence / 'wheel-build.stdout.log').open('xb') as log:
    completed = subprocess.run(command, cwd=source / 'carr-library', env=env,
                               stdout=log, stderr=subprocess.STDOUT)
raw = (evidence / 'wheel-build.stdout.log').read_bytes()
zipped = gzip.compress(raw, compresslevel=9, mtime=0)
(evidence / 'wheel-build.stdout.log.gz').write_bytes(zipped)
assert gzip.decompress(zipped) == raw
assert completed.returncode == 0, 'Actual wheel build failed; complete stdout retained.'
wheels = list(dist.glob('*.whl'))
assert len(wheels) == 1
wheel = wheels[0]
script = repo / 'carr-library/packaging/source_wheel.py'
committed_verifier = git('show', args.commit + ':carr-library/packaging/source_wheel.py')
assert script.read_bytes() == committed_verifier
spec = importlib.util.spec_from_file_location('current_committed_wheel_verifier', script)
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)
verified = verifier.verify_application_wheel(wheel, repo, args.commit)
with ZipFile(wheel) as archive:
    python_files = [name for name in archive.namelist()
                    if name.endswith('.py') and name.startswith(('carr_library/', 'bootstrap/'))]
    helper = archive.read('carr_library/reader/_capture_original.py')
assert helper == git('show', args.commit + ':carr-library/src/carr_library/reader/_capture_original.py')
assert hashlib.sha256(historical.read_bytes()).hexdigest() == historical_sha
record = dict(state='PASS', source_commit=args.commit,
    source_qualification_result=str(source_result_path),
    source_qualification_result_sha256=hashlib.sha256(source_result_path.read_bytes()).hexdigest(),
    source_tree=git('rev-parse', args.commit + '^{tree}').decode().strip(),
    wheel=str(wheel), wheel_bytes=wheel.stat().st_size,
    wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
    python_module_count=len(python_files), private_reader_helper_included=True,
    private_reader_helper_sha256=hashlib.sha256(helper).hexdigest(),
    verifier_source_sha256=hashlib.sha256(committed_verifier).hexdigest(), verification=verified,
    historical_c1d6_wheel_unchanged=True, historical_c1d6_wheel_sha256=historical_sha,
    builder_python=str(args.builder_python), builder_versions=builder,
    build_command=command, build_cwd=str(source / 'carr-library'),
    snapshot_paths=snapshot_paths, snapshot_tar_bytes=len(snapshot),
    snapshot_tar_sha256=hashlib.sha256(snapshot).hexdigest(),
    build_log_bytes=len(raw), build_log_sha256=hashlib.sha256(raw).hexdigest(),
    compressed_build_log='wheel-build.stdout.log.gz', compressed_build_log_bytes=len(zipped),
    compressed_build_log_sha256=hashlib.sha256(zipped).hexdigest(),
    lossless_build_log_round_trip_verified=True, checkout_source_writes=False,
    free_workspace_bytes_after=shutil.disk_usage(repo).free)
(evidence / 'wheel-source-verification.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps(record, indent=2))
