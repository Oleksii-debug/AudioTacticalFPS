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
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def attach_runtime(bundle, runtime, output):
    """Create a fresh complete bundle; preserve the source bundle unchanged."""
    bundle, runtime, output = (Path(value).absolute() for value in (bundle, runtime, output))
    if output.exists() or output.is_symlink():
        raise FileExistsError('Use a new output folder.')
    if any('..' in path.parts for path in (bundle, runtime, output)):
        raise ValueError('Parent traversal is not supported.')
    if any(output.is_relative_to(source) or source.is_relative_to(output)
           for source in (bundle, runtime)):
        raise ValueError('The output must be outside the source bundle and runtime.')
    sys.path.insert(0, str(HERE.parent / 'src'))
    from carr_library.file_publication import publish_directory_no_replace
    from carr_library.native_runtime import (FILES, MANIFEST, MAX_MANIFEST, HOST_DLLS,
                                             _directory, _plain, _unique, verify_native_runtime)
    _directory(bundle)
    _directory(runtime)
    # Inspect the existing output ancestor before creating any directories.
    ancestor = output.parent
    while not ancestor.exists() and not ancestor.is_symlink():
        if ancestor.parent == ancestor:
            raise ValueError('The output must have an existing local ancestor.')
        ancestor = ancestor.parent
    _directory(ancestor)
    spec = importlib.util.spec_from_file_location('carr_bundle_installer', HERE / 'install_windows.py')
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    manifest_path = bundle / 'bundle-manifest.json'
    info = _plain(manifest_path)
    if not 0 < info.st_size <= MAX_MANIFEST:
        raise ValueError('Bundle manifest exceeds its size limit.')
    with manifest_path.open('rb') as stream:
        original = stream.read(MAX_MANIFEST + 1)
    if len(original) != info.st_size:
        raise ValueError('Bundle manifest changed while being read.')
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
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            # Keep timestamp-based runtime bytecode paired with its source.
            source = bundle / name
            _directory(source.parent)
            _plain(source)
            shutil.copy2(source, target)
            if digest(target) != expected:
                raise ValueError('Source installation changed while being copied.')
        # Check compatibility on the exact payload already admitted by its hash.
        with ZipFile(stage / applications[0]) as wheel:
            if not {'carr_library/native_runtime.py', 'carr_library/native_checks.py'}.issubset(wheel.namelist()):
                raise ValueError('Rebuild the application with native runtime activation and diagnostics first.')
        for name, expected in HOST_DLLS.items():
            if digest(stage / 'runtime' / name) != expected:
                raise ValueError('The bundled Python differs from the reviewed runtime compatibility evidence.')
        # Never sweep a mutable directory: a newly inserted unlisted file may
        # contain local private data. Copy only the reviewed supplement inventory.
        for name in sorted(FILES | {MANIFEST}):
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
        manifest['files'].update({p.relative_to(stage).as_posix(): digest(p)
                                  for p in (stage / 'native-runtime').rglob('*') if p.is_file()})
        raw = (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode('utf-8')
        (stage / 'bundle-manifest.json').write_bytes(raw)
        installer.verify(stage, manifest_bytes=raw)
        # One exclusive rename is the publication boundary. A failed operation
        # must not expose a partly copied installation or replace a competitor.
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
    main()
