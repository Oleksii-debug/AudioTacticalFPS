"""Source regressions for the owner's complete installed semantic admission."""
import base64
import csv
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import sysconfig
import types

import pytest


PROJECT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'owner_semantic_qualification', PROJECT / 'scripts/windows_owner_semantic_smoke.py')
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


def test_current_qualification_dependencies_load_and_enforce_complete_python_inventory(tmp_path):
    admit, installed_root, verify = PROBE._qualification_tools(PROJECT)
    assert callable(admit) and callable(installed_root)
    source, installed = tmp_path / 'source', tmp_path / 'installed'
    source.mkdir()
    (source / 'pyproject.toml').write_text(
        '[tool.setuptools]\npackages = ["carr_library", "bootstrap"]\n', encoding='utf-8')
    roots = {}
    for package, relative in (('carr_library', 'src/carr_library'), ('bootstrap', 'bootstrap')):
        expected, actual = source / relative, installed / package
        expected.mkdir(parents=True)
        actual.mkdir(parents=True)
        (expected / '__init__.py').write_bytes(b'VALUE = 1\n')
        (actual / '__init__.py').write_bytes(b'VALUE = 1\n')
        roots[package] = actual
    assert verify(source, roots) == 2
    (roots['bootstrap'] / 'unreviewed.py').write_bytes(b'EXTRA = True\n')
    with pytest.raises(SystemExit, match='inventory differs'):
        verify(source, roots)


@pytest.fixture
def imported_application(tmp_path, monkeypatch):
    for name in tuple(sys.modules):
        if name.split('.', 1)[0] in ('carr_library', 'bootstrap'):
            monkeypatch.delitem(sys.modules, name)
    checkout = tmp_path / 'checkout'
    package = tmp_path / 'installed/.venv/Lib/site-packages/carr_library'
    source = checkout / 'src/carr_library'
    source.mkdir(parents=True)
    package.mkdir(parents=True)
    (checkout / 'scripts').mkdir()
    for script in ('windows_installed_desktop_smoke.py', 'windows_automatic_ocr_smoke.py',
                   'windows_nvda_reader_smoke.py', 'ci_check.py'):
        shutil.copyfile(PROJECT / 'scripts' / script, checkout / 'scripts' / script)
    for name in ('__init__.py', 'semantic.py'):
        (source / name).write_bytes(b'VALUE = 1\n')
        (package / name).write_bytes(b'VALUE = 1\n')
    (package / 'namespace').mkdir()
    (source / 'namespace').mkdir()
    bootstrap_root = package.parent / 'bootstrap'
    bootstrap_source = checkout / 'bootstrap'
    bootstrap_root.mkdir()
    bootstrap_source.mkdir()
    (bootstrap_root / '__init__.py').write_bytes(b'VALUE = 1\n')
    (bootstrap_source / '__init__.py').write_bytes(b'VALUE = 1\n')
    (checkout / 'pyproject.toml').write_text(
        '[tool.setuptools]\npackages = ["carr_library", "bootstrap"]\n', encoding='utf-8')
    application = types.ModuleType('carr_library')
    application.__file__ = str(package / '__init__.py')
    application.__path__ = [str(package)]
    semantic = types.ModuleType('carr_library.semantic')
    semantic.__file__ = str(package / 'semantic.py')
    namespace = types.ModuleType('carr_library.namespace')
    namespace.__path__ = [str(package / 'namespace')]
    bootstrap = types.ModuleType('bootstrap')
    bootstrap.__file__ = str(bootstrap_root / '__init__.py')
    bootstrap.__path__ = [str(bootstrap_root)]
    for module in (application, semantic, namespace, bootstrap):
        monkeypatch.setitem(sys.modules, module.__name__, module)

    # Real PathDistribution parsing retains the stronger current wheel RECORD
    # checks while the original controller's package-origin cases are replayed.
    metadata = package.parent / 'carr_library-0.0.0.dist-info'
    metadata.mkdir()
    (metadata / 'METADATA').write_text('Name: carr-library\nVersion: 0.0.0\n', encoding='utf-8')
    with (metadata / 'RECORD').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream)
        for relative in ('carr_library/__init__.py', 'carr_library/semantic.py', 'bootstrap/__init__.py'):
            raw = (package.parent / relative).read_bytes()
            digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b'=').decode('ascii')
            writer.writerow((relative, 'sha256=' + digest, str(len(raw))))
    distribution = importlib.metadata.PathDistribution(metadata)
    monkeypatch.setattr(importlib.metadata, 'distributions', lambda: iter((distribution,)))
    paths = sysconfig.get_paths()
    monkeypatch.setattr(sysconfig, 'get_paths', lambda *args, **kwargs: {
        **paths, 'purelib': str(package.parent)})
    return checkout, package, application, semantic, namespace, bootstrap, metadata


def installed_modules(fixture, *, required=()):
    checkout, package, *_ = fixture
    _, modules = PROBE.installed_checks(checkout)
    return modules(package, required=required)


def test_imported_modules_match_exact_installed_paths_and_source(imported_application):
    result = installed_modules(imported_application, required=('carr_library.semantic',))
    assert result == {name: hashlib.sha256(b'VALUE = 1\n').hexdigest()
                      for name in ('carr_library', 'carr_library.semantic', 'bootstrap')}


def test_matching_source_bytes_do_not_authorize_checkout_import(imported_application):
    checkout, _, _, semantic, *_ = imported_application
    semantic.__file__ = str(checkout / 'src/carr_library/semantic.py')
    with pytest.raises(AssertionError, match='Unexpected product module origin'):
        installed_modules(imported_application)


def test_changed_installed_bytes_are_refused(imported_application):
    _, package, *_ = imported_application
    (package / 'semantic.py').write_bytes(b'VALUE = 2\n')
    with pytest.raises(AssertionError, match='bytes differ from the selected source'):
        installed_modules(imported_application)


@pytest.mark.parametrize('which', ['regular', 'namespace', 'bootstrap'])
def test_package_search_paths_cannot_include_another_origin(imported_application, which):
    checkout, _, application, _, namespace, bootstrap, _ = imported_application
    module = {'regular': application, 'namespace': namespace, 'bootstrap': bootstrap}[which]
    module.__path__.append(str(checkout / 'src/carr_library'))
    with pytest.raises(AssertionError, match='package search path'):
        installed_modules(imported_application)


def test_originless_module_is_refused(imported_application):
    _, _, _, semantic, *_ = imported_application
    del semantic.__file__
    with pytest.raises(AssertionError, match='no installed origin'):
        installed_modules(imported_application)


def test_required_module_must_have_executed(imported_application):
    with pytest.raises(AssertionError, match='Required production module was not executed'):
        installed_modules(imported_application, required=('carr_library.absent',))


def test_linked_namespace_cannot_import_same_bytes_outside_selected_package(imported_application, monkeypatch):
    checkout, package, *_ = imported_application
    outside = checkout.parent / 'external-namespace'
    outside.mkdir()
    raw = b'VALUE = 1\n'
    (outside / 'probe.py').write_bytes(raw)
    (checkout / 'src/carr_library/namespace/probe.py').write_bytes(raw)
    linked = package / 'namespace'
    linked.rmdir()
    if os.name == 'nt':
        import _winapi
        _winapi.CreateJunction(str(outside), str(linked))
    else:
        linked.symlink_to(outside, target_is_directory=True)
    module = types.ModuleType('carr_library.namespace.probe')
    module.__file__ = str(linked / 'probe.py')
    monkeypatch.setitem(sys.modules, module.__name__, module)
    with pytest.raises(AssertionError, match='package search path'):
        installed_modules(imported_application, required=(module.__name__,))


def test_canonical_inventory_refusal_is_retained_as_failed_receipt(imported_application, monkeypatch):
    checkout, package, *_ = imported_application
    (package.parent / 'bootstrap/__init__.py').write_bytes(b'VALUE = 2\n')
    _, installed_root, verify = PROBE._qualification_tools(checkout)
    monkeypatch.setattr(PROBE, '_qualification_tools', lambda unused: (
        lambda args: (args.bundle, 'a' * 64), installed_root, verify))
    admit, _ = PROBE.installed_checks(checkout)
    monkeypatch.setattr(PROBE, 'exercise', lambda receipt: admit(package.parents[3], 'b' * 40))
    monkeypatch.setattr(sys, 'platform', 'win32')
    receipt, report = checkout / 'owner.json', checkout / 'result.json'
    receipt.write_text('{}\n', encoding='utf-8')
    assert PROBE.main(['--receipt', str(receipt), '--report', str(report)]) == 1
    failure = json.loads(report.read_bytes())
    assert failure['status'] == 'FAIL'
    assert failure['error_type'] == 'AssertionError'
    assert 'Installed package differs from the tested source' in failure['error']


@pytest.mark.parametrize('change', ['hash', 'size', 'missing', 'duplicate'])
def test_source_matching_module_still_requires_exact_wheel_record(imported_application, change):
    *_, metadata = imported_application
    record = metadata / 'RECORD'
    with record.open(encoding='utf-8', newline='') as stream:
        rows = list(csv.reader(stream))
    selected = next(row for row in rows if row[0] == 'carr_library/semantic.py')
    if change == 'hash':
        selected[1] = 'sha256=' + 'A' * 43
    elif change == 'size':
        selected[2] = str(int(selected[2]) + 1)
    elif change == 'missing':
        rows.remove(selected)
    else:
        rows.append(selected.copy())
    with record.open('w', encoding='utf-8', newline='') as stream:
        csv.writer(stream).writerows(rows)
    with pytest.raises(AssertionError, match='RECORD'):
        installed_modules(imported_application)
