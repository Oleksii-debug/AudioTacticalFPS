"""Bind the exact checkout and complete installed payload around a CI population.

Run from carr-library with the selected interpreter and -I -B:
    scripts/current_source_binding.py before source
    scripts/current_source_binding.py after source
    scripts/current_source_binding.py before installed
    scripts/current_source_binding.py after installed

The fixed scripts/current_source_binding.json is a reviewed declaration, not a
runtime selector. Both populations verify the whole tracked Git byte inventory
and the complete installed carr_library/bootstrap payload. A PASS is identity
evidence only; it does not claim that tests, native controls or models passed.
"""
import argparse
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tomllib

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('phase', choices=('before', 'after'))
parser.add_argument('population', choices=('source', 'installed'))
arguments = parser.parse_args()
phase, population = arguments.phase, arguments.population
if not sys.flags.isolated or not sys.flags.dont_write_bytecode or sys.flags.optimize:
    raise RuntimeError('Use the selected interpreter with -I -B and without optimization.')
project = Path.cwd().resolve(strict=True)
repository = project.parent
assert Path(__file__).resolve(strict=True) == project / 'scripts' / 'current_source_binding.py'

def git(*arguments):
    return subprocess.check_output(
        ['git', '--no-replace-objects', *arguments], cwd=repository,
        env=dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0'),
        timeout=30)

source = os.environ['CARR_EXPECTED_SOURCE_COMMIT']
assert re.fullmatch(r'[0-9a-f]{40}', source)
assert source == git('rev-parse', 'HEAD').decode('ascii').strip()
event = os.environ['GITHUB_EVENT_NAME']
assert event in ('push', 'pull_request', 'workflow_dispatch')
if event == 'pull_request':
    event_path = Path(os.environ['GITHUB_EVENT_PATH'])
    assert event_path.stat().st_size <= 4 * 1024 * 1024
    event_head = json.loads(event_path.read_text(encoding='utf-8'))['pull_request']['head']['sha']
    assert source == event_head
else:
    assert source == os.environ['GITHUB_SHA']
tree = git('rev-parse', 'HEAD^{tree}').decode('ascii').strip()
assert re.fullmatch(r'[0-9a-f]{40}', tree)
assert not git('diff', '--name-only', 'HEAD', '--', ':/').strip()
def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate binding configuration or receipt field: ' + key)
        result[key] = value
    return result

config_path = project / 'scripts' / 'current_source_binding.json'
config_info = config_path.lstat()
assert stat.S_ISREG(config_info.st_mode) and not config_path.is_symlink()
assert not getattr(config_info, 'st_file_attributes', 0) & 0x400
assert config_path.resolve(strict=True).is_relative_to(project)
with config_path.open('rb') as stream:
    config_raw = stream.read(4097)
assert 0 < len(config_raw) <= 4096, 'The fixed binding configuration exceeds its byte allowance.'
config = json.loads(config_raw.decode('utf-8'), object_pairs_hook=unique_object)
assert type(config) is dict and set(config) == {
    'schema', 'main_workflow_git_blob', 'package_recipe_git_blob'}
assert config['schema'] == 'carr-current-source-binding-config/1'
assert type(config['main_workflow_git_blob']) is str
assert re.fullmatch(r'[0-9a-f]{40}', config['main_workflow_git_blob'])
assert config['package_recipe_git_blob'] == 'bba3d0cda29b475d51347434d832af9187840547'
assert git('rev-parse', 'HEAD:.github/workflows/carr-windows.yml').decode('ascii').strip() == config['main_workflow_git_blob']
assert git('rev-parse', 'HEAD:carr-library/packaging/source_wheel.py').decode('ascii').strip() == config['package_recipe_git_blob']

def file_hash(path, git_blob=None):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        assert stat.S_ISREG(opened.st_mode), str(path)
        object_digest = hashlib.sha1(b'blob ' + str(opened.st_size).encode('ascii') + b'\0')
        observed_size = 0
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            object_digest.update(chunk)
            observed_size += len(chunk)
    assert observed_size == opened.st_size, str(path)
    if git_blob is not None:
        assert re.fullmatch(r'[0-9a-f]{40}', git_blob) and object_digest.hexdigest() == git_blob, str(path)
    return digest.hexdigest()

entries, checkout = {}, {}
for raw in git('ls-tree', '-rz', '--full-tree', 'HEAD').split(b'\0'):
    if not raw:
        continue
    header, raw_name = raw.split(b'\t', 1)
    mode, kind, identity = header.decode('ascii').split()
    name = raw_name.decode('utf-8')
    assert kind == 'blob' and mode in ('100644', '100755'), name
    path = repository / name
    info = path.lstat()
    assert stat.S_ISREG(info.st_mode) and not path.is_symlink(), name
    assert not getattr(info, 'st_file_attributes', 0) & 0x400, name
    assert path.resolve(strict=True).is_relative_to(repository), name
    entries[name] = (mode, kind, identity)
    checkout[name] = {'mode': mode, 'git_blob': identity, 'sha256': file_hash(path, identity)}
assert checkout
assert checkout['carr-library/scripts/current_source_binding.json']['sha256'] == hashlib.sha256(config_raw).hexdigest()

spec = importlib.util.spec_from_file_location(
    '_native_main_source_wheel', project / 'packaging' / 'source_wheel.py')
recipe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recipe)
metadata = tomllib.loads(recipe._blob(repository, entries, 'carr-library/pyproject.toml').decode('utf-8'))
admitted, required = recipe._inventory(metadata, entries)
assert required and {name.split('/')[0] for name in admitted} == {'carr_library', 'bootstrap'}
expected = {name: checkout[origin]['sha256'] for name, origin in admitted.items()}
prefix = Path(sys.prefix).resolve(strict=True)
origins, installed = {}, {}
for package in ('carr_library', 'bootstrap'):
    origin = Path(importlib.import_module(package).__file__).resolve(strict=True)
    assert origin.is_relative_to(prefix) and 'site-packages' in {part.casefold() for part in origin.parts}
    origins[package] = str(origin)
    for path in origin.parent.rglob('*'):
        info = path.lstat()
        assert not path.is_symlink() and not getattr(info, 'st_file_attributes', 0) & 0x400, str(path)
        assert path.resolve(strict=True).is_relative_to(origin.parent), str(path)
        if stat.S_ISDIR(info.st_mode):
            continue
        assert stat.S_ISREG(info.st_mode), str(path)
        relative = path.relative_to(origin.parent)
        if '__pycache__' in relative.parts and path.suffix == '.pyc':
            continue
        installed[package + '/' + relative.as_posix()] = file_hash(path)
assert installed == expected, 'Complete installed package payload differs from the selected source recipe.'
identity = {
    'source_commit': source, 'source_tree': tree,
    'run_id': int(os.environ['GITHUB_RUN_ID']), 'run_attempt': int(os.environ['GITHUB_RUN_ATTEMPT']),
    'population': population, 'event': event,
    'isolated': True, 'python': sys.version, 'python_executable': str(Path(sys.executable).resolve(strict=True)),
    'binding_script_sha256': file_hash(Path(__file__)),
    'binding_config_sha256': hashlib.sha256(config_raw).hexdigest(),
    'binding_config_git_blob': checkout['carr-library/scripts/current_source_binding.json']['git_blob'],
    'module_origins': origins, 'tracked_source': checkout, 'installed_package_files': installed,
    'required_runtime_files': len(required),
    'main_workflow_git_blob': config['main_workflow_git_blob'],
    'package_recipe_git_blob': config['package_recipe_git_blob'],
}
results = project / 'ci-results'
results_info = results.lstat()
assert stat.S_ISDIR(results_info.st_mode) and not results.is_symlink()
assert not getattr(results_info, 'st_file_attributes', 0) & 0x400
assert results.resolve(strict=True).parent == project
if phase == 'after':
    before_path = results / ('current-' + population + '-binding-before.json')
    before_info = before_path.lstat()
    assert stat.S_ISREG(before_info.st_mode) and not before_path.is_symlink()
    assert not getattr(before_info, 'st_file_attributes', 0) & 0x400
    with before_path.open('rb') as stream:
        before_raw = stream.read(32 * 1024 * 1024 + 1)
    assert len(before_raw) <= 32 * 1024 * 1024, 'The prior binding receipt exceeds its byte allowance.'
    before = json.loads(before_raw.decode('utf-8'), object_pairs_hook=unique_object)
    assert type(before) is dict and set(before) == {'schema', 'status', 'phase', 'population', 'identity'}
    assert before['schema'] == 'carr-current-source-binding/1' and before['status'] == 'PASS' and before['phase'] == 'before'
    assert before['population'] == population
    assert before['identity'] == identity, 'Source, installed payload, interpreter or binding changed during the selected population.'
report = {'schema': 'carr-current-source-binding/1', 'status': 'PASS',
          'phase': phase, 'population': population, 'identity': identity}
output = results / ('current-' + population + '-binding-' + phase + '.json')
with output.open('x', encoding='utf-8') as stream:
    json.dump(report, stream, ensure_ascii=False, sort_keys=True, indent=2)
    stream.write('\n')
    stream.flush()
    os.fsync(stream.fileno())
print(json.dumps({'status': 'PASS', 'phase': phase, 'population': population,
                  'source_commit': source, 'source_tree': tree,
                  'tracked_files': len(checkout), 'installed_package_files': len(installed),
                  'receipt_sha256': file_hash(output)}, sort_keys=True), flush=True)
