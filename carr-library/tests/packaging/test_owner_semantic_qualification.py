"""Source regressions for the current owner's installed semantic admission."""
import base64
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import sys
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
        if name == 'carr_library' or name.startswith('carr_library.'):
            monkeypatch.delitem(sys.modules, name)
    checkout = tmp_path / 'checkout'
    package = tmp_path / 'installed/.venv/Lib/site-packages/carr_library'
    source = checkout / 'src/carr_library'
    source.mkdir(parents=True)
    package.mkdir(parents=True)
    for name in ('__init__.py', 'semantic.py'):
        (source / name).write_bytes(b'VALUE = 1\n')
        (package / name).write_bytes(b'VALUE = 1\n')
    # Use the standard wheel metadata reader, including real RECORD row parsing.
    metadata = package.parent / 'owner_fixture-1.dist-info'
    metadata.mkdir()
    rows = []
    for path in sorted(package.glob('*.py')):
        raw = path.read_bytes()
        encoded = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b'=').decode('ascii')
        rows.append(f'carr_library/{path.name},sha256={encoded},{len(raw)}\n')
    (metadata / 'RECORD').write_text(''.join(rows), encoding='utf-8')
    monkeypatch.setattr(PROBE.importlib.metadata, 'distributions',
                        lambda: (importlib.metadata.PathDistribution(metadata),))
    (package / 'namespace').mkdir()
    (source / 'namespace').mkdir()
    application = types.ModuleType('carr_library')
    application.__file__ = str(package / '__init__.py')
    application.__path__ = [str(package)]
    semantic = types.ModuleType('carr_library.semantic')
    semantic.__file__ = str(package / 'semantic.py')
    namespace = types.ModuleType('carr_library.namespace')
    namespace.__path__ = [str(package / 'namespace')]
    for module in (application, semantic, namespace):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    return checkout, package, application, semantic, namespace


def test_imported_modules_match_exact_installed_paths_and_source(imported_application):
    checkout, package, *_ = imported_application
    result = PROBE._installed_modules(package, checkout, required=('carr_library.semantic',))
    assert result == {name: hashlib.sha256(b'VALUE = 1\n').hexdigest()
                      for name in ('carr_library', 'carr_library.semantic')}


@pytest.mark.parametrize('change', ['missing', 'duplicate', 'digest', 'size', 'unhashed',
                                     'algorithm', 'no-owner', 'two-owners'])
def test_source_match_also_requires_exact_wheel_record(imported_application, monkeypatch, change):
    checkout, package, *_ = imported_application
    metadata = package.parent / 'owner_fixture-1.dist-info'
    record = metadata / 'RECORD'
    init, semantic = record.read_text(encoding='utf-8').splitlines(keepends=True)
    assert semantic.startswith('carr_library/semantic.py,')
    path, algorithm_digest, size = semantic.rstrip().split(',')
    if change == 'missing':
        semantic = ''
    elif change == 'duplicate':
        semantic += semantic
    elif change == 'digest':
        semantic = f'{path},sha256={"A" * 43},{size}\n'
    elif change == 'size':
        semantic = f'{path},{algorithm_digest},{int(size) + 1}\n'
    elif change == 'unhashed':
        semantic = f'{path},,\n'
    elif change == 'algorithm':
        semantic = semantic.replace('sha256=', 'sha512=')
    elif change == 'no-owner':
        init = ''
    elif change == 'two-owners':
        other = package.parent / 'second_fixture-1.dist-info'
        other.mkdir()
        (other / 'RECORD').write_text(init + semantic, encoding='utf-8')
        monkeypatch.setattr(PROBE.importlib.metadata, 'distributions',
                            lambda: tuple(importlib.metadata.PathDistribution(p) for p in (metadata, other)))
    record.write_text(init + semantic, encoding='utf-8')
    # Both source and installed Python remain byte-identical in every case.
    with pytest.raises(AssertionError, match='RECORD'):
        PROBE._installed_modules(package, checkout, required=('carr_library.semantic',))


def test_matching_source_bytes_do_not_authorize_checkout_import(imported_application):
    checkout, package, _, semantic, _ = imported_application
    semantic.__file__ = str(checkout / 'src/carr_library/semantic.py')
    with pytest.raises(AssertionError, match='outside the installed wheel'):
        PROBE._installed_modules(package, checkout)


def test_changed_installed_bytes_are_refused(imported_application):
    checkout, package, *_ = imported_application
    (package / 'semantic.py').write_bytes(b'VALUE = 2\n')
    with pytest.raises(AssertionError, match='differs from the selected application'):
        PROBE._installed_modules(package, checkout)


@pytest.mark.parametrize('which', ['regular', 'namespace'])
def test_package_search_paths_cannot_include_another_origin(imported_application, which):
    checkout, package, application, _, namespace = imported_application
    module = application if which == 'regular' else namespace
    module.__path__.append(str(checkout / 'src/carr_library'))
    with pytest.raises(AssertionError, match='package search path'):
        PROBE._installed_modules(package, checkout)


def test_originless_module_is_refused(imported_application):
    checkout, package, _, semantic, _ = imported_application
    del semantic.__file__
    with pytest.raises(AssertionError, match='no installed origin'):
        PROBE._installed_modules(package, checkout)


def test_required_module_must_have_executed(imported_application):
    checkout, package, *_ = imported_application
    with pytest.raises(AssertionError, match='required installed application module'):
        PROBE._installed_modules(package, checkout, required=('carr_library.absent',))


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
        PROBE._installed_modules(package, checkout, required=(module.__name__,))


def test_canonical_inventory_refusal_is_retained_as_failed_receipt(imported_application, monkeypatch):
    checkout, package, *_ = imported_application
    bundle = package.parents[3]
    bootstrap_root = package.parent / 'bootstrap'
    source_bootstrap = checkout / 'bootstrap'
    bootstrap_root.mkdir()
    source_bootstrap.mkdir()
    (source_bootstrap / '__init__.py').write_bytes(b'VALUE = 1\n')
    (bootstrap_root / '__init__.py').write_bytes(b'VALUE = 2\n')
    (checkout / 'pyproject.toml').write_text(
        '[tool.setuptools]\npackages = ["carr_library", "bootstrap"]\n', encoding='utf-8')
    bootstrap = types.ModuleType('bootstrap')
    bootstrap.__file__ = str(bootstrap_root / '__init__.py')
    bootstrap.__path__ = [str(bootstrap_root)]
    monkeypatch.setitem(sys.modules, 'bootstrap', bootstrap)
    _, _, verify = PROBE._qualification_tools(PROJECT)
    monkeypatch.setattr(PROBE, '_qualification_tools', lambda unused: (
        lambda args: (args.bundle, 'a' * 64), lambda *args: package, verify))
    monkeypatch.setattr(PROBE, 'exercise', lambda receipt: PROBE._admit_installed(bundle, 'b' * 40, checkout))
    monkeypatch.setattr(sys, 'platform', 'win32')
    receipt, report = checkout / 'owner.json', checkout / 'result.json'
    receipt.write_text('{}\n', encoding='utf-8')
    assert PROBE.main(['--receipt', str(receipt), '--report', str(report)]) == 1
    failure = json.loads(report.read_bytes())
    assert failure['status'] == 'FAIL'
    assert failure['error_type'] == 'AssertionError'
    assert 'Installed package differs from the tested source' in failure['error']
