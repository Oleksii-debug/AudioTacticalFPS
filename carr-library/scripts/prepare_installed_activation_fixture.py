"""Derive only a private activation-test A from the exact caller source.

The resulting Git commit is local CI fixture evidence, never a published
release. Both actual source trees are recorded; no installed or sealed file is
modified. The production B checkout and all dependency inputs remain exact.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tomllib

VERSIONS = {
    'carr-library/pyproject.toml': (b'version = "0.2.0.dev3"', b'version = "0.2.0.dev2"'),
    'carr-library/src/carr_library/__init__.py': (b"__version__ = '0.2.0.dev3'",
                                               b"__version__ = '0.2.0.dev2'"),
}


def command(root, *values, environment=None):
    result = subprocess.run(['git', '-C', str(root), *values], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=30, env=environment)
    if len(result.stdout) > 4 * 1024**2 or len(result.stderr) > 256 * 1024:
        raise RuntimeError('The local fixture Git output exceeds its finite bound.')
    return result.stdout


def plain(path, *, folder=False):
    path = Path(path).absolute()
    if '..' in path.parts or path.resolve(strict=True) != path:
        raise RuntimeError('Use exact unaliased fixture checkout paths.')
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise RuntimeError('A fixture input has a redirected ancestor.')
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) if folder else
            not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
        raise RuntimeError('The fixture source is not an ordinary local file/directory.')
    return path


def tree(root, ref):
    records = command(root, 'ls-tree', '-r', '-z', ref)
    result = {}
    for value in records.split(b'\0'):
        if not value:
            continue
        metadata, path = value.split(b'\t', 1)
        if len(result) >= 10000:
            raise RuntimeError('The selected source tree exceeds the finite fixture bound.')
        result[path.decode('utf-8')] = metadata.decode('ascii')
    return result


def prepare(source_a, source_b, expected, report):
    if not re.fullmatch('[0-9a-f]{40}', expected):
        raise ValueError('Select the exact caller commit.')
    source_a, source_b = plain(source_a, folder=True), plain(source_b, folder=True)
    if source_a == source_b or source_a.is_relative_to(source_b) or source_b.is_relative_to(source_a):
        raise RuntimeError('The private A and unchanged B need separate complete checkouts.')
    for root in (source_a, source_b):
        if (command(root, 'rev-parse', 'HEAD').decode().strip() != expected
                or command(root, 'status', '--porcelain', '--untracked-files=no')):
            raise RuntimeError('Both checkouts must begin at the clean exact caller commit.')
    original_tree = tree(source_b, expected)
    if tree(source_a, expected) != original_tree:
        raise RuntimeError('The starting A/B source trees differ.')
    reviewed = {}
    for path, (old, new) in VERSIONS.items():
        a, b = plain(source_a / path), plain(source_b / path)
        before = a.read_bytes()
        if len(before) > 1024 * 1024 or before != b.read_bytes():
            raise RuntimeError('The selected original fixture files differ.')
        if before != command(source_b, 'show', expected + ':' + path) or before.count(old) != 1:
            raise RuntimeError('The current version literal is not the exact reviewed source.')
        after = before.replace(old, new)
        if after.replace(new, old) != before:
            raise RuntimeError('The synthetic version change would affect another source literal.')
        reviewed[path] = dict(before_sha256=sha256(before).hexdigest(),
                              after_sha256=sha256(after).hexdigest())
        with a.open('wb') as stream:
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        if a.read_bytes() != after:
            raise RuntimeError('The exact private version change did not persist.')
    pyproject = tomllib.loads((source_a / 'carr-library/pyproject.toml').read_text(encoding='utf-8'))
    syntax = ast.parse((source_a / 'carr-library/src/carr_library/__init__.py').read_text(encoding='utf-8'))
    versions = [node.value.value for node in syntax.body
                if isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == '__version__'
                and isinstance(node.value, ast.Constant)]
    if pyproject['project']['version'] != '0.2.0.dev2' or versions != ['0.2.0.dev2']:
        raise RuntimeError('The actual A package and source versions are inconsistent.')
    changed = command(source_a, 'diff', '--name-only', 'HEAD').decode().splitlines()
    if sorted(changed) != sorted(VERSIONS):
        raise RuntimeError('The private fixture modified more than the two allowed version files.')
    command(source_a, 'add', '--', *VERSIONS)
    environment = os.environ.copy()
    environment.update(GIT_AUTHOR_DATE=datetime.now(timezone.utc).isoformat(),
                       GIT_COMMITTER_DATE=datetime.now(timezone.utc).isoformat())
    command(source_a, '-c', 'user.name=Resonance activation CI fixture',
        '-c', 'user.email=activation-fixture@invalid',
        'commit', '-m', 'Private installed activation A fixture: exact caller with two version literals',
        environment=environment)
    derived = command(source_a, 'rev-parse', 'HEAD').decode().strip()
    if (not re.fullmatch('[0-9a-f]{40}', derived) or derived == expected
            or command(source_a, 'rev-list', '--parents', '-n', '1', derived).decode().split() != [derived, expected]
            or command(source_a, 'status', '--porcelain', '--untracked-files=no')):
        raise RuntimeError('The derived fixture is not one actual clean child commit of B.')
    actual_tree = tree(source_a, derived)
    if set(actual_tree) != set(original_tree):
        raise RuntimeError('The private fixture added or removed a source path.')
    changed = sorted(path for path in actual_tree if actual_tree[path] != original_tree[path])
    if changed != sorted(VERSIONS):
        raise RuntimeError('The actual derived commit changed more than the two reviewed paths.')
    for path in VERSIONS:
        if actual_tree[path].split()[:2] != original_tree[path].split()[:2]:
            raise RuntimeError('The fixture changed a file mode or object type.')
        if sha256(plain(source_a / path).read_bytes()).hexdigest() != reviewed[path]['after_sha256']:
            raise RuntimeError('The private fixture changed after commit.')
        if sha256(plain(source_b / path).read_bytes()).hexdigest() != reviewed[path]['before_sha256']:
            raise RuntimeError('The unchanged caller source was modified.')
    if (command(source_b, 'rev-parse', 'HEAD').decode().strip() != expected
            or command(source_b, 'status', '--porcelain', '--untracked-files=no')
            or tree(source_b, expected) != original_tree):
        raise RuntimeError('The production B checkout changed during fixture derivation.')
    record = dict(schema='carr-derived-activation-fixture/1',
        base_commit=expected, derived_commit=derived,
        base_tree=command(source_b, 'rev-parse', expected + '^{tree}').decode().strip(),
        derived_tree=command(source_a, 'rev-parse', derived + '^{tree}').decode().strip(),
        source_files=len(actual_tree), changed_paths=changed, file_changes=reviewed,
        version_before='0.2.0.dev3', version_after='0.2.0.dev2',
        provenance='Local synthetic activation acceptance fixture; not a published release.',
        code_injection=False, dependency_changes=False, b_unchanged=True)
    report = Path(report).absolute()
    with report.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, sort_keys=True, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-a', required=True, type=Path)
    parser.add_argument('--source-b', required=True, type=Path)
    parser.add_argument('--expected-head', required=True)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(prepare(args.source_a, args.source_b, args.expected_head, args.report),
                     sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
