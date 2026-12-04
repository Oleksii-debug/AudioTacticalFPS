"""Build the exact received tree and install it into a fresh isolated venv."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

EVIDENCE = Path(__file__).resolve().parent
STATE = json.loads((EVIDENCE / 'setup-state.json').read_text())
BINDING = json.loads((EVIDENCE / 'candidate-source-binding.json').read_text())
WORKTREE = Path(STATE['worktree'])
PARENT = Path('/workspace/scratch/a5ad5a795848/resonance-venv/bin/python')
PARENT_SITE = Path('/workspace/scratch/a5ad5a795848/resonance-venv/lib/python3.12/site-packages')
TARGET = EVIDENCE / 'installed-build'
TARGET.mkdir()
temporary = Path(tempfile.mkdtemp(prefix='resonance-res04-installed-21263fa3-', dir='/tmp'))
source = temporary / 'source'
source.mkdir()
venv = temporary / 'venv'
python = venv / 'bin/python'
wheelhouse = temporary / 'wheelhouse'
wheelhouse.mkdir()
commands = []


def run(command, log_name, *, cwd=temporary):
    commands.append({'command': [str(item) for item in command], 'cwd': str(cwd),
                     'log': str(TARGET / log_name)})
    (TARGET / 'commands.json').write_text(json.dumps(commands, indent=2) + '\n')
    with (TARGET / log_name).open('wb') as log:
        subprocess.run(command, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, check=True)


archive_command = ['git', 'archive', BINDING['head'], 'carr-library']
commands.append({'command': archive_command, 'cwd': str(WORKTREE),
                 'extraction_root': str(source), 'format': 'streamed tar, data filter'})
with (TARGET / 'archive.log').open('wb') as log:
    process = subprocess.Popen(archive_command, cwd=WORKTREE, stdout=subprocess.PIPE, stderr=log)
    with tarfile.open(fileobj=process.stdout, mode='r|') as archive:
        archive.extractall(source, filter='data')
    process.stdout.close()
    if process.wait() != 0:
        raise RuntimeError('Exact source archive failed; see archive.log')
run([PARENT, '-B', '-m', 'venv', '--system-site-packages', venv], 'venv-create.log')
destination_site = Path(subprocess.check_output([python, '-I', '-B', '-c',
    'import sysconfig; print(sysconfig.get_paths()["purelib"])'], text=True).strip())
transfers = []
for distribution in importlib.metadata.distributions(path=[str(PARENT_SITE)]):
    name = distribution.metadata['Name']
    if name.lower().replace('_', '-') in {'pip', 'universal-research-library'}:
        continue
    copied = []
    skipped = 0
    for item in distribution.files or []:
        original = Path(distribution.locate_file(item)).resolve(strict=True)
        if (not original.is_relative_to(PARENT_SITE) or '__pycache__' in original.parts
                or original.suffix == '.pyc'):
            skipped += 1
            continue
        if original.suffix == '.pth':
            raise RuntimeError('Dependency transfer refuses .pth files')
        relative = original.relative_to(PARENT_SITE)
        if relative.parts[0] in {'carr_library', 'bootstrap'}:
            raise RuntimeError('Dependency transfer refuses application source')
        output = destination_site / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        raw = original.read_bytes()
        output.write_bytes(raw)
        assert output.read_bytes() == raw
        copied.append((relative.as_posix(), hashlib.sha256(raw).hexdigest(), len(raw)))
    manifest = ''.join(path + '\t' + digest + '\t' + str(size) + '\n'
                       for path, digest, size in sorted(copied)).encode()
    transfers.append({'distribution': name, 'version': distribution.version,
                      'copied_files': len(copied), 'copied_bytes': sum(row[2] for row in copied),
                      'file_manifest_sha256': hashlib.sha256(manifest).hexdigest(),
                      'skipped_external_entrypoints_or_bytecode': skipped})
(TARGET / 'dependency-transfer.json').write_text(json.dumps({
    'method': 'Copy existing parent dependency RECORD files under site-packages only; no .pth, application, source-path injection, external entrypoint scripts or bytecode caches. All copied files byte-verified. No network.',
    'parent_site_packages': str(PARENT_SITE), 'destination_site_packages': str(destination_site),
    'distributions': transfers}, indent=2) + '\n')
run([PARENT, '-B', '-m', 'pip', 'wheel', '--no-index', '--no-deps', '--no-build-isolation',
     '--wheel-dir', wheelhouse, source / 'carr-library'], 'wheel-build.log')
wheels = list(wheelhouse.glob('*.whl'))
assert len(wheels) == 1, wheels
wheel = wheels[0]
run([python, '-I', '-B', '-m', 'pip', 'install', '--no-index', '--no-deps', wheel], 'wheel-install.log')
record = {'source_commit': BINDING['head'], 'source_tree': BINDING['tree'],
          'temporary_root': str(temporary), 'source_archive_root': str(source / 'carr-library'),
          'installed_python': str(python), 'installed_site_packages': str(destination_site),
          'parent_python': str(PARENT), 'system_site_packages': True,
          'wheel': {'path': str(wheel), 'bytes': wheel.stat().st_size,
                    'sha256': hashlib.sha256(wheel.read_bytes()).hexdigest()}}
(TARGET / 'setup-state.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps(record, indent=2))
