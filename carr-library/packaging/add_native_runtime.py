"""Add the pinned C++ supplement to a private offline installation bundle.

This is a local packaging operation, with no download or executable launch.
Microsoft's original terms are retained. This operation does not establish a
right to redistribute Microsoft DLLs publicly or to third parties.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent


def digest(path, *, cancelled=lambda: False):
    # The bundle contains large files; hash the admitted descriptor length
    # rather than reading a possibly growing file to EOF.
    from carr_library.native_runtime import _plain, _stamp
    from carr_library.native_file_metadata import stream_change_time
    before = _plain(path)
    stamp = _stamp(before)
    flags = (os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_NONBLOCK', 0))
    result = hashlib.sha256()
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _stamp(opened) != stamp:
            raise ValueError('Staged installation file changed before hashing.')
        change_time = stream_change_time(stream)
        remaining = before.st_size
        while remaining:
            _check(cancelled)
            block = stream.read(min(remaining, 1024 * 1024))
            if not block:
                raise ValueError('Staged installation file shortened during hashing.')
            result.update(block)
            remaining -= len(block)
        if (stream.read(1) or _stamp(os.fstat(stream.fileno())) != stamp
                or stream_change_time(stream) != change_time or _stamp(_plain(path)) != stamp):
            raise ValueError('Staged installation file changed during hashing.')
    return result.hexdigest()


def _check(cancelled):
    from carr_library.security.updates import _cancel
    _cancel(cancelled)


def _verify_stage(stage, files, raw, *, cancelled=lambda: False):
    # Exact inventory, including directory names. An unknown object must not
    # be published even when the installer ignores it as an optional root file.
    from carr_library.native_runtime import MAX_MANIFEST, _directory, _plain, _read_bytes
    manifest_name = 'bundle-manifest.json'
    expected = set(files) | {manifest_name}
    directories = {parent.as_posix() for name in expected
                   for parent in PurePosixPath(name).parents if parent.parts}
    pending, seen, seen_dirs = [stage], set(), set()
    while pending:
        _check(cancelled)
        current = pending.pop()
        _directory(current)
        for path in current.iterdir():
            name = path.relative_to(stage).as_posix()
            if name in directories:
                _plain(path, directory=True)
                seen_dirs.add(name)
                pending.append(path)
            elif name in expected:
                _plain(path)
                seen.add(name)
                if name != manifest_name and digest(path, cancelled=cancelled) != files[name]:
                    raise ValueError('Staged installation checksum failed: ' + name)
            else:
                raise ValueError('Unexpected staged installation object.')
    if seen != expected or seen_dirs != directories:
        raise ValueError('Staged installation inventory is incomplete.')
    if _read_bytes(stage / manifest_name, MAX_MANIFEST) != raw:
        raise ValueError('Staged installation manifest changed before publication.')


def attach_runtime(bundle, runtime, output, *, installer=None, cancelled=lambda: False):
    """Create a fresh complete bundle; preserve the source bundle unchanged."""
    bundle, runtime, output = (Path(value).absolute() for value in (bundle, runtime, output))
    _check(cancelled)
    if output.exists() or output.is_symlink():
        raise FileExistsError('Use a new output folder.')
    if any('..' in path.parts for path in (bundle, runtime, output)):
        raise ValueError('Parent traversal is not supported.')
    if any(output.is_relative_to(source) or source.is_relative_to(output)
           for source in (bundle, runtime)):
        raise ValueError('The output must be outside the source bundle and runtime.')
    from carr_library.file_publication import publish_directory_no_replace
    from carr_library.native_runtime import (FILES, MANIFEST, MAX_MANIFEST, HOST_DLLS,
                                             _directory, _plain, _read_bytes, _read_snapshot,
                                             _unique, verify_native_runtime)
    _directory(bundle)
    _directory(runtime)
    # Inspect the existing output ancestor before creating any directories.
    ancestor = output.parent
    while not ancestor.exists() and not ancestor.is_symlink():
        if ancestor.parent == ancestor:
            raise ValueError('The output must have an existing local ancestor.')
        ancestor = ancestor.parent
    _directory(ancestor)
    if installer is None:
        spec = importlib.util.spec_from_file_location('carr_bundle_installer', HERE / 'install_windows.py')
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
    manifest_path = bundle / 'bundle-manifest.json'
    original = _read_bytes(manifest_path, MAX_MANIFEST)
    if not original:
        raise ValueError('Bundle manifest is empty.')
    manifest = json.loads(original.decode('utf-8'), object_pairs_hook=_unique)
    if type(manifest) is not dict or type(manifest.get('schema')) is not int:
        raise ValueError('Invalid bundle manifest.')
    installer.verify(bundle, manifest_bytes=original)
    if (manifest.get('bundled_native_runtime') or (bundle / 'native-runtime').exists()
            or any(name.startswith('native-runtime/') for name in manifest['files'])):
        raise ValueError('The source bundle already contains a native runtime.')
    if manifest.get('bundled_python') is not True:
        raise ValueError('This supplement requires the pinned bundled Python.')
    applications = [name for name in manifest['files']
                    if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]
    if len(applications) != 1:
        raise ValueError('Expected one application wheel.')
    report = verify_native_runtime(runtime)
    output.parent.mkdir(parents=True, exist_ok=True)
    _directory(output.parent)
    with TemporaryDirectory(prefix='carr-native-bundle-', dir=output.parent) as scratch:
        stage = Path(scratch) / 'bundle'
        stage.mkdir()
        # Copy only the verified installation inventory. Environments, caches,
        # research databases and other unlisted local files are never collected.
        for name, expected in manifest['files'].items():
            _check(cancelled)
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            # Keep timestamp-based runtime bytecode paired with its source.
            source = bundle / name
            _directory(source.parent)
            _plain(source)
            shutil.copy2(source, target)
            if digest(target, cancelled=cancelled) != expected:
                raise ValueError('Source installation changed while being copied.')
        # Check compatibility on the exact payload already admitted by its hash.
        with ZipFile(stage / applications[0]) as wheel:
            if not {'carr_library/native_runtime.py', 'carr_library/native_checks.py'}.issubset(wheel.namelist()):
                raise ValueError('Rebuild the application with native runtime activation and diagnostics first.')
        for name, expected in HOST_DLLS.items():
            if digest(stage / 'runtime' / name, cancelled=cancelled) != expected:
                raise ValueError('The bundled Python differs from the reviewed runtime compatibility evidence.')
        # Never sweep a mutable directory: a newly inserted unlisted file may
        # contain local private data. Copy only the reviewed supplement inventory.
        for name in sorted(FILES | {MANIFEST}):
            _check(cancelled)
            source = runtime / name
            _directory(source.parent)
            _plain(source)
            target = stage / 'native-runtime' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        verified = verify_native_runtime(stage / 'native-runtime')
        if verified != report:
            raise ValueError('Native runtime changed while being copied.')
        manifest['bundled_native_runtime'] = True
        manifest.setdefault('bundled_ocr', False)
        # Keep the verified inner manifest as authority, not a fresh sweep
        # whose new hashes could legitimize a changed or unadmitted payload.
        inner, inner_hash = _read_snapshot(stage / 'native-runtime' / MANIFEST)
        if inner_hash != verified['manifest_sha256']:
            raise ValueError('Native runtime manifest changed after verification.')
        inventory = dict(inner['files'], **{MANIFEST: inner_hash})
        manifest['files'].update({'native-runtime/' + name: checksum
                                  for name, checksum in inventory.items()})
        raw = (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode('utf-8')
        (stage / 'bundle-manifest.json').write_bytes(raw)
        installer.verify(stage, manifest_bytes=raw)
        _verify_stage(stage, manifest['files'], raw, cancelled=cancelled)
        # One exclusive rename is the publication boundary. A failed operation
        # must not expose a partly copied installation or replace a competitor.
        _check(cancelled)
        publish_directory_no_replace(stage, output)
    return {'output': str(output), 'manifest_sha256': hashlib.sha256(raw).hexdigest(),
            'native_runtime': report, 'native_windows_execution': 'NOT_RUN'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--native-runtime', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(attach_runtime(args.bundle, args.native_runtime, args.output), indent=2))


if __name__ == '__main__':
    sys.path.insert(0, str(HERE.parent / 'src'))
    main()
