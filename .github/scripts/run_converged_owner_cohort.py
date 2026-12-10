"""Bind and qualify one committed receiver/canonical integration without old receipts.

The adjacent inventory is frozen before execution. It records the exact parent
pair, complete production files, current qualification inputs, all 69 canonical
modules and every collected case. This entrypoint never collects or rewrites its
own expected inventory. Historical qualification remains in its original mode.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
SELF = '.github/scripts/run_converged_owner_cohort.py'
HISTORICAL = '.github/scripts/run_canonical_focused_cohort.py'
INVENTORY = '.github/scripts/converged_owner_inventory.json'
RECEIVER = '5dca6c582d97447692c0b850019c882c37eeb41b'
CANONICAL = 'c03bda07538abcb40fefd5f7d52c33bffacfab98'
PRODUCTION_PREFIXES = ('carr-library/src/carr_library/', 'carr-library/bootstrap/')
PIN_PREFIXES = (*PRODUCTION_PREFIXES, 'carr-library/scripts/', 'carr-library/tests/',
                'carr-library/packaging/', '.github/scripts/', '.github/workflows/')
PIN_SUFFIXES = ('.py', '.json', '.lock', '.toml', '.in', '.c', '.h', '.rc', '.cmd',
                '.sql', '.txt', '.ps1', '.yml', '.yaml')
MAX_INVENTORY = 8 * 1024 * 1024
HEX40 = re.compile(r'[0-9a-f]{40}')
HEX64 = re.compile(r'[0-9a-f]{64}')


def pinned_path(path):
    return (path != INVENTORY and
            (path in ('carr-library/pyproject.toml', 'carr-library/MANIFEST.in') or
             path.startswith(PIN_PREFIXES) and path.endswith(PIN_SUFFIXES)))


def git(root, *arguments):
    return subprocess.check_output(['git', '--no-replace-objects', *arguments], cwd=root)


def committed_files(root):
    result = {}
    for row in git(root, 'ls-tree', '-r', '-z', 'HEAD').split(b'\0'):
        if not row:
            continue
        metadata, raw_path = row.split(b'\t', 1)
        mode, kind, digest = metadata.decode('ascii').split()
        path = raw_path.decode('utf-8')
        if path.startswith(PIN_PREFIXES) or path in (INVENTORY, 'carr-library/pyproject.toml',
                                                   'carr-library/MANIFEST.in'):
            assert mode == '100644' and kind == 'blob' and path not in result, path
            result[path] = digest
    return result


def relative_path(value):
    assert type(value) is str and value and '\\' not in value and '\0' not in value
    path = PurePosixPath(value)
    assert not path.is_absolute() and all(part not in ('', '.', '..') for part in value.split('/'))
    return value


def positive_integer(value):
    assert type(value) is int and value > 0
    return value


class SuccessorConfiguration:
    def __init__(self, project, historical):
        self.project = Path(project).resolve(strict=True)
        self.root = self.project.parent
        self.historical = historical
        assert self.project.name == 'carr-library'
        self.raw = historical.held_read(self.root / INVENTORY, MAX_INVENTORY)
        self.digest = hashlib.sha256(self.raw).hexdigest()
        self.plan = historical.owner_json(self.raw)
        self.validate()

    def validate(self):
        plan = self.plan
        assert plan['schema'] == 'resonance.converged-owner-inventory/1'
        assert plan['platform'] == 'win32' and plan['python'] == '3.11'
        assert plan['parents'] == [RECEIVER, CANONICAL]
        self.parents = plan['parents']
        self.modules = plan['module_blobs']
        assert type(self.modules) is dict and set(self.modules) == set(self.historical.MODULES)
        assert len(self.modules) == 69
        self.module_nodes = plan['module_nodes']
        assert type(self.module_nodes) is dict and set(self.module_nodes) == set(self.modules)
        self.nodes = []
        for module, digest in self.modules.items():
            relative_path(module)
            assert module.startswith('tests/') and module.endswith('.py') and HEX40.fullmatch(digest)
            nodes = self.module_nodes[module]
            assert type(nodes) is list and nodes and len(nodes) <= 20000
            assert all(type(node) is str and node.startswith(module + '::') and len(node) <= 16384
                       and '\n' not in node and '\r' not in node and '\0' not in node for node in nodes)
            assert nodes == sorted(set(nodes)), module
            self.nodes.extend(nodes)
        self.nodes.sort()
        self.cohort_cases = positive_integer(plan['cohort_cases'])
        assert len(self.nodes) == len(set(self.nodes)) == self.cohort_cases
        assert plan['expected_skips'] == self.historical.EXPECTED_SKIPS
        assert set(plan['expected_skips']) <= set(self.nodes)
        self.production_count = positive_integer(plan['production_count'])
        self.production_python_count = positive_integer(plan['production_python_count'])
        self.installed_python_files = positive_integer(plan['installed_python_files'])
        self.wheel_payload_files = positive_integer(plan['wheel_payload_files'])
        production = plan['production_files']
        assert type(production) is dict and len(production) == self.production_count
        assert sum(path.endswith('.py') for path in production) == self.production_python_count
        for path, row in production.items():
            relative_path(path)
            assert path.startswith(PRODUCTION_PREFIXES)
            assert type(row) is dict and set(row) == {'blob', 'bytes', 'sha256'}
            assert HEX40.fullmatch(row['blob']) and HEX64.fullmatch(row['sha256'])
            assert type(row['bytes']) is int and 0 <= row['bytes'] <= 2 * 1024 * 1024
        pins = plan['source_pins']
        assert type(pins) is dict and pins and len(pins) <= 20000
        for path, digest in pins.items():
            relative_path(path)
            assert pinned_path(path) and HEX40.fullmatch(digest), path
        for path in (SELF, HISTORICAL, 'carr-library/scripts/ci_check.py',
                     '.github/workflows/resonance-owner-install.yml',
                     'carr-library/packaging/install_windows.py', 'carr-library/packaging/source_wheel.py'):
            assert path in pins, path
        assert all(pins['carr-library/' + module] == digest for module, digest in self.modules.items())
        self.driver_blob = pins['carr-library/scripts/ci_check.py']
        assert plan['collection']['acceptance'] == 'NOT_RUN'
        assert plan['collection']['platform'] in ('linux', 'win32')

    def check_parents(self, root):
        # Inspect the exact commit object without asking Git to diff shallow ancestors.
        header = git(root, 'cat-file', 'commit', 'HEAD').split(b'\n\n', 1)[0]
        parents = [line[7:].decode('ascii') for line in header.splitlines() if line.startswith(b'parent ')]
        assert parents == self.parents, 'Only the exact reviewed integration parent pair is admitted.'
        return parents

    def physical_production(self):
        expected = set(self.plan['production_files'])
        expected_directories = set()
        for relative in expected:
            path = PurePosixPath(relative).parent
            while path.as_posix().startswith(PRODUCTION_PREFIXES):
                expected_directories.add(path.as_posix())
                path = path.parent
        roots = [self.root / prefix.rstrip('/') for prefix in PRODUCTION_PREFIXES]
        expected_directories.update(path.relative_to(self.root).as_posix() for path in roots)
        observed = set()
        pending = [(path, False) for path in roots]
        while pending:
            directory, cache = pending.pop()
            info = directory.lstat()
            assert stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
            assert not getattr(info, 'st_file_attributes', 0) & 0x400, directory
            with os.scandir(directory) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    relative = path.relative_to(self.root).as_posix()
                    metadata = entry.stat(follow_symlinks=False)
                    assert not stat.S_ISLNK(metadata.st_mode), relative
                    assert not getattr(metadata, 'st_file_attributes', 0) & 0x400, relative
                    if stat.S_ISDIR(metadata.st_mode):
                        assert not cache, 'Nested directories are not standard bytecode cache entries.'
                        if entry.name == '__pycache__':
                            pending.append((path, True))
                        else:
                            assert relative in expected_directories, relative
                            pending.append((path, False))
                    else:
                        assert stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1, relative
                        if cache:
                            assert path.suffix == '.pyc', 'Only ordinary bytecode cache files are excluded.'
                        else:
                            assert relative not in observed
                            observed.add(relative)
        assert observed == expected, 'The physical production inventory differs from the frozen source.'
        return observed

    def bind(self, project, *, require_receipt=True):
        assert Path(project).resolve(strict=True) == self.project
        h = self.historical
        assert h.held_read(self.root / INVENTORY, MAX_INVENTORY) == self.raw
        current = git(self.root, 'rev-parse', 'HEAD').decode('ascii').strip()
        assert HEX40.fullmatch(current) and current == os.environ['GITHUB_SHA']
        parents = self.check_parents(self.root)
        tree = git(self.root, 'rev-parse', 'HEAD^{tree}').decode('ascii').strip()
        files = committed_files(self.root)
        assert files[INVENTORY] == h.blob(self.raw), 'The inventory must be committed with this source.'
        production = self.plan['production_files']
        assert {path: digest for path, digest in files.items() if path.startswith(PRODUCTION_PREFIXES)} == {
            path: row['blob'] for path, row in production.items()}
        pins = self.plan['source_pins']
        assert {path: digest for path, digest in files.items() if pinned_path(path)} == pins
        self.physical_production()
        for relative, expected in pins.items():
            raw = h.held_read(self.root / relative, 2 * 1024 * 1024)
            assert h.blob(raw) == expected, relative
            if relative.endswith('.py'):
                compile(raw, relative, 'exec', dont_inherit=True)
        for relative, row in production.items():
            raw = h.held_read(self.root / relative, 2 * 1024 * 1024)
            assert len(raw) == row['bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256'], relative
            assert h.blob(raw) == row['blob'], relative
        self.physical_production()
        assert not git(self.root, 'status', '--porcelain', '--untracked-files=no').strip()
        result = {
            'schema': 'resonance.owner-focused-source/2', 'status': 'SOURCE_BOUND',
            'producer_commit': current, 'producer_tree': tree, 'producer_parents': parents,
            'inventory_sha256': self.digest, 'production_count': self.production_count,
            'production_python_count': self.production_python_count,
            'production_files': production, 'source_pins': pins,
            'source_only_contracts': h.SOURCE_ONLY_CONTRACTS,
            'source_only_input_blobs': h.SOURCE_ONLY_INPUT_BLOBS,
            'module_blobs': self.modules, 'cohort_cases': self.cohort_cases,
            'installed_python_files': self.installed_python_files,
            'wheel_payload_files': self.wheel_payload_files,
            'historical_receipts': 'PRESERVED_NOT_RELABELED',
            'source_execution': 'NOT_RUN', 'installed_execution': 'NOT_RUN',
        }
        if require_receipt:
            receipt = self.project / h.EVIDENCE_DIRECTORY / 'focused-source-binding.json'
            assert h.owner_json(h.held_read(receipt, MAX_INVENTORY)) == result
        return result


def load_historical():
    spec = importlib.util.spec_from_file_location('_converged_owner_implementation', ROOT / HISTORICAL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    if sys.argv[1:2] == ['--source-bind']:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--source-bind', action='store_true', required=True)
        parser.add_argument('--project', type=Path, required=True)
        args = parser.parse_args()
        historical = load_historical()
        config = SuccessorConfiguration(args.project, historical)
        record = config.bind(args.project, require_receipt=False)
        destination = config.project / historical.EVIDENCE_DIRECTORY / 'focused-source-binding.json'
        destination.parent.mkdir(exist_ok=True)
        historical.write_new(destination, historical.json_bytes(record), MAX_INVENTORY)
        assert config.bind(args.project) == record
        print(json.dumps({key: value for key, value in record.items()
                          if key not in ('source_pins', 'production_files', 'module_blobs',
                                         'source_only_contracts', 'source_only_input_blobs')}, sort_keys=True))
        return 0
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--project', type=Path, required=True)
    args, _ = parser.parse_known_args()
    historical = load_historical()
    config = SuccessorConfiguration(args.project, historical)
    if sys.argv[1:2] == ['--source-diagnostics']:
        return historical.source_diagnostics_main(config)
    return historical.main(config)


if __name__ == '__main__':
    raise SystemExit(main())
