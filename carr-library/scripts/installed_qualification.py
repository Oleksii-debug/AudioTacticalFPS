"""Shared admission for actual installed Windows product qualification.

The existing desktop probe binds the interpreter, installation marker and
manifest to the exact checkout. The existing OCR helper locates the actual
wheel owner. Every loaded product module must also match its unique RECORD
size/SHA256 and the selected source bytes. No checkout path is added to sys.path.
"""
import argparse
import base64
import hashlib
import importlib.metadata
import importlib.util
from pathlib import Path
import sys


def _load(checkout, relative, name):
    spec = importlib.util.spec_from_file_location(name, checkout / relative)
    if spec is None or spec.loader is None:
        raise RuntimeError('The required installed acceptance helper is unavailable.')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def admit_installed(bundle, source_commit, checkout):
    """Return the installed package root and exact existing manifest binding."""
    checkout = Path(checkout).resolve(strict=True)
    desktop = _load(checkout, 'scripts/windows_installed_desktop_smoke.py',
                    '_shared_installed_desktop_acceptance')
    bundle, manifest_digest = desktop.admit(
        argparse.Namespace(bundle=Path(bundle), source_commit=source_commit))
    import carr_library
    origin = _load(checkout, 'scripts/windows_automatic_ocr_smoke.py',
                   '_shared_installed_record_acceptance')
    package = origin._installed_package_root(
        importlib.metadata.distributions(), carr_library.__file__, checkout)
    expected = (bundle / '.venv/Lib/site-packages/carr_library').resolve(strict=True)
    if package != expected:
        raise AssertionError('The imported product package belongs to another installation.')
    return package, {'bundle': str(bundle), 'manifest_sha256': manifest_digest,
                     'interpreter': str(Path(sys.executable).resolve(strict=True)),
                     'package_root': str(package), 'source_commit': source_commit}


def _record_owner(package):
    owners = []
    initialization = package / '__init__.py'
    for distribution in importlib.metadata.distributions():
        members = tuple(distribution.files or ())
        for member in members:
            if str(member).replace('\\', '/') != 'carr_library/__init__.py':
                continue
            try:
                declared = Path(distribution.locate_file(member)).resolve(strict=True)
            except FileNotFoundError:
                continue
            if declared == initialization:
                owners.append((distribution, members))
    if len(owners) != 1:
        raise AssertionError('Exactly one wheel RECORD must own the installed product.')
    distribution, members = owners[0]
    records = {}
    for member in members:
        relative = str(member).replace('\\', '/')
        if not relative.startswith('carr_library/'):
            continue
        if relative in records:
            raise AssertionError('Duplicate installed product RECORD row: ' + relative)
        records[relative] = member
    return distribution, records


def installed_modules(package, checkout, *, required=()):
    """Verify every loaded product module's origin, RECORD and source bytes."""
    package = Path(package).resolve(strict=True)
    expected_source = Path(checkout).resolve(strict=True) / 'src/carr_library'
    distribution, records = _record_owner(package)
    hashes = {}
    for name, module in tuple(sys.modules.items()):
        if name != 'carr_library' and not name.startswith('carr_library.'):
            continue
        relative = Path(*name.split('.')[1:])
        filename = getattr(module, '__file__', None)
        if filename is None:
            origins = [Path(path).resolve(strict=True) for path in module.__path__]
            if origins != [package / relative]:
                raise AssertionError('Namespace package is outside the installed wheel: ' + name)
            continue
        relative = relative / '__init__.py' if hasattr(module, '__path__') else relative.with_suffix('.py')
        actual = Path(filename).resolve(strict=True)
        if actual != package / relative:
            raise AssertionError('Module is outside the installed wheel: ' + name)
        member = records.get('carr_library/' + relative.as_posix())
        if member is None:
            raise AssertionError('Missing installed product RECORD row: ' + name)
        if Path(distribution.locate_file(member)).resolve(strict=True) != actual:
            raise AssertionError('The wheel RECORD names another installed file: ' + name)
        data = actual.read_bytes()
        digest = hashlib.sha256(data)
        recorded = member.hash
        encoded = base64.urlsafe_b64encode(digest.digest()).rstrip(b'=').decode('ascii')
        if (type(member.size) is not int or member.size != len(data)
                or recorded is None or recorded.mode != 'sha256' or recorded.value != encoded):
            raise AssertionError('Installed module differs from its wheel RECORD: ' + name)
        if digest.digest() != hashlib.sha256((expected_source / relative).read_bytes()).digest():
            raise AssertionError('Installed module differs from the selected source: ' + name)
        hashes[name] = digest.hexdigest()
    for name in ('carr_library', *required):
        if name not in hashes:
            raise AssertionError('Required installed module was not executed: ' + name)
    return hashes
