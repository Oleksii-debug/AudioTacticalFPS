"""Bind every declared Python file to the received Git tree, wheel and install."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tomllib
import zipfile

EVIDENCE = Path(__file__).resolve().parent
STATE = json.loads((EVIDENCE / 'setup-state.json').read_text())
BUILD = json.loads((EVIDENCE / 'installed-build/setup-state.json').read_text())
WORKTREE = Path(STATE['worktree'])
PROJECT = WORKTREE / 'carr-library'
head = BUILD['source_commit']
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=WORKTREE, text=True).strip() == head
assert subprocess.check_output(['git', 'status', '--porcelain'], cwd=WORKTREE, text=True) == ''
configuration = tomllib.loads((PROJECT / 'pyproject.toml').read_text())
declared = configuration['tool']['setuptools']['packages']
namespace = {}
for package in declared:
    root = 'src' if package.split('.')[0] == 'carr_library' else ''
    directory = PROJECT / root / package.replace('.', '/')
    for path in directory.glob('*.py'):
        wheel_path = package.replace('.', '/') + '/' + path.name
        namespace[wheel_path] = path
assert len(namespace) == 475, len(namespace)
requests = [head + ':' + path.relative_to(WORKTREE).as_posix() for path in namespace.values()]
response = subprocess.check_output(['git', 'cat-file', '--batch'], cwd=WORKTREE,
                                   input=('\n'.join(requests) + '\n').encode())
offset = 0
records = []
wheel = Path(BUILD['wheel']['path'])
site = Path(BUILD['installed_site_packages'])
with zipfile.ZipFile(wheel) as archive:
    shipped = {name for name in archive.namelist()
               if name.endswith('.py') and name.split('/')[0] in {'carr_library', 'bootstrap'}}
    assert shipped == set(namespace), (sorted(shipped - set(namespace)), sorted(set(namespace) - shipped))
    installed = {path.relative_to(site).as_posix()
                 for root in ('carr_library', 'bootstrap') for path in (site / root).rglob('*.py')}
    assert installed == set(namespace)
    for name, path in namespace.items():
        boundary = response.index(b'\n', offset)
        blob, kind, size = response[offset:boundary].decode().split()
        assert kind == 'blob'
        offset = boundary + 1
        size = int(size)
        raw = response[offset:offset + size]
        offset += size + 1
        assert raw == path.read_bytes() == archive.read(name) == (site / name).read_bytes(), name
        assert hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == blob
        records.append({'wheel_path': name, 'source_path': path.relative_to(WORKTREE).as_posix(),
                        'git_blob': blob, 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': size})
assert offset == len(response)
ordered = ''.join(row['wheel_path'] + '\t' + row['sha256'] + '\t' + row['git_blob'] + '\n'
                  for row in sorted(records, key=lambda row: row['wheel_path'])).encode()
receipt = {'source_commit': head, 'source_tree': BUILD['source_tree'],
           'wheel_sha256': hashlib.sha256(wheel.read_bytes()).hexdigest(),
           'all_source_wheel_installed_python_bytes_match': True,
           'exact_git_blob_matches': len(records),
           'package_python_counts': {root: sum(row['wheel_path'].startswith(root + '/') for row in records)
                                    for root in ('carr_library', 'bootstrap')},
           'total': len(records), 'ordered_binding_sha256': hashlib.sha256(ordered).hexdigest(),
           'binding_format': 'Sorted UTF-8 lines: wheel path, SHA256 of Python bytes, Git source blob, separated by tabs, terminated by LF.',
           'scope': 'Declared package Python files. The unchanged strict installed runner repeats its complete source-byte identity guard before each module.'}
name = sys.argv[1] if len(sys.argv) > 1 else 'installed-python-binding.json'
(EVIDENCE / name).write_text(json.dumps(receipt, indent=2) + '\n')
(EVIDENCE / 'installed-python-files.json').write_text(json.dumps(sorted(records, key=lambda row: row['wheel_path']), indent=2) + '\n')
print(json.dumps(receipt, indent=2))
