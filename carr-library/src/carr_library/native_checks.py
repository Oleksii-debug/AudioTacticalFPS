"""Check installed native dependencies without opening a desktop window.

Run after the installer has verified and installed the bundle. These checks
load real extension modules; a wheel inventory alone cannot detect a missing
Windows DLL. The canonical OCR diagnostic performs its own bounded synthetic
recognition check. No model session, network request or user document is used.
"""
from __future__ import annotations

import argparse
from importlib import import_module
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import stat
import sys

MAX_MANIFEST = 8 * 1024 * 1024
MAX_FILES = 50000
WORD_WHEEL = 'wheelhouse/comtypes-1.5.0-py3-none-any.whl'
WORD_SHA256 = 'c648ed3b243b1eb3b7cb893a873d1b35104ca1c8922061f4b1efafeb255bacb5'
TRUSTED_WHEELS = {
    'wheelhouse/tuf-7.0.1-py3-none-any.whl':
        'd30434bda6e079ab303fb30d1b3006d939a10ca34783b1573d61cd9b802fa45c',
    'wheelhouse/securesystemslib-1.6.0-py3-none-any.whl':
        '1c1aa00f058f4851f038d409c8ca4a727db854a91f07ec3a0fa047bb93e43e0e',
}
OCR_LANGUAGE_WHEEL = 'wheelhouse/py3langid-0.4.0-py3-none-any.whl'
OCR_LANGUAGE_SHA256 = 'c25bd038147951ba3a89efe9ec12cc7d2116cb6f311ff8af84ade398a8bc0616'
TARGET = 'Windows x64 / CPython 3.11'
NATIVE_MODULES = (
    ('wx desktop extension', 'wx._core'),
    ('PDFium renderer', 'pypdfium2.raw'),
    ('lxml document parser', 'lxml.etree'),
    ('Pillow image extension', 'PIL._imaging'),
)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate installation manifest key: ' + key)
        result[key] = value
    return result


def _manifest(root):
    path = root / 'bundle-manifest.json'
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or path.is_symlink()
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not 0 < info.st_size <= MAX_MANIFEST):
        raise ValueError('The installation manifest must be a bounded regular file.')
    with path.open('rb') as stream:
        raw = stream.read(MAX_MANIFEST + 1)
    if len(raw) != info.st_size:
        raise ValueError('The installation manifest changed while being read.')
    value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object)
    required = {'schema', 'target', 'bundled_python', 'bundled_model', 'bundled_ocr', 'files'}
    if (type(value) is not dict or not required <= value.keys()
            or value.keys() - required - {'source_commit', 'source_tree',
                                         'bundled_native_runtime', 'bundled_launcher',
                                         'bundled_audio_runtime'}
            or type(value['schema']) is not int or value['schema'] != 1
            or value['target'] != TARGET
            or any(type(value[name]) is not bool
                   for name in ('bundled_python', 'bundled_model', 'bundled_ocr'))
            or type(value['files']) is not dict or not 1 <= len(value['files']) <= MAX_FILES):
        raise ValueError('Unsupported installation manifest or optional-component flags.')
    for name in ('bundled_native_runtime', 'bundled_launcher', 'bundled_audio_runtime'):
        if name in value and type(value[name]) is not bool:
            raise ValueError(f'The {name} installation flag must be a boolean.')
    for name in ('source_commit', 'source_tree'):
        if name in value and (not isinstance(value[name], str)
                or not re.fullmatch('[0-9a-f]{40}', value[name])):
            raise ValueError(f'Invalid installation {name}.')
    folded = set()
    for name, digest in value['files'].items():
        if not isinstance(name, str):
            raise ValueError('Invalid installation inventory path.')
        path = PurePosixPath(name)
        if (not name or path.is_absolute() or path.as_posix() != name
                or '..' in path.parts or '\\' in name or ':' in name
                or any(ord(c) < 32 for c in name)
                or name == 'bundle-manifest.json' or name.casefold() in folded
                or any(part.endswith((' ', '.')) for part in path.parts)
                or not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest)):
            raise ValueError('Invalid or duplicate installation inventory entry.')
        folded.add(name.casefold())
    return value


def check_native_dependencies(bundle_root):
    """Return a truthful host-specific report; failure never means installed."""
    report = {'status': 'FAIL', 'platform': sys.platform, 'machine': platform.machine(),
              'python': platform.python_version(), 'windows_execution': 'NOT_RUN',
              'native_gui': 'NOT_RUN', 'windows_nvda': 'NOT_RUN', 'checks': [],
              'semantic': {'status': 'NOT_INCLUDED'}, 'ocr': {'status': 'NOT_INCLUDED'},
              'ocr_language_detection': {'status': 'NOT_INCLUDED', 'inference': 'NOT_RUN'},
              'word': {'status': 'NOT_INCLUDED', 'application': 'NOT_RUN', 'user_document': 'NOT_RUN'},
              'trusted_client': {'status': 'NOT_INCLUDED', 'authority': 'NOT_CONFIGURED',
                                 'activation': 'NOT_RUN'}}
    component = 'installation manifest'
    _runtime_handle = None
    try:
        root = Path(bundle_root).absolute()
        manifest = _manifest(root)
        report['bundle_target'] = manifest['target']
        word_wheels = [name for name in manifest['files']
                       if name.casefold().startswith('wheelhouse/comtypes-')]
        if word_wheels:
            report['word']['status'] = 'NOT_RUN'
        trusted_wheels = {name: digest for name, digest in manifest['files'].items()
                          if name.casefold().startswith(('wheelhouse/tuf-', 'wheelhouse/securesystemslib-'))}
        if trusted_wheels:
            report['trusted_client']['status'] = 'NOT_RUN'
        detector_wheels = {name: digest for name, digest in manifest['files'].items()
                           if name.casefold().startswith('wheelhouse/py3langid-')}
        if detector_wheels:
            report['ocr_language_detection']['status'] = 'NOT_RUN'
        for name, flag in (('semantic', 'bundled_model'), ('ocr', 'bundled_ocr')):
            if manifest[flag]:
                report[name]['status'] = 'NOT_RUN'
        component = 'bundled native runtime'
        native_runtime = import_module('carr_library.native_runtime')
        # Keep the shared loader's returned directory handle alive until all
        # extension loading finishes, including delayed semantic dependencies.
        _runtime_handle = native_runtime.activate_bundled_runtime(bundle_root=root)
        for component, module in NATIVE_MODULES:
            import_module(module)
            report['checks'].append(component)
        if word_wheels:
            report['word']['status'] = 'FAIL'
            component = 'Word COM client import'
            if word_wheels != [WORD_WHEEL] or manifest['files'][WORD_WHEEL] != WORD_SHA256:
                raise ValueError('The Word client differs from its sealed reviewed wheel.')
            client = import_module('comtypes')
            if getattr(client, '__version__', None) != '1.5.0':
                raise ValueError('The installed Word client version differs from its sealed wheel.')
            # Import only. Bootstrap never queries, starts or attaches to Word.
            import_module('comtypes.client')
            report['checks'].append(component)
            report['word'] = {'status': 'PASS', 'version': '1.5.0',
                              'application': 'NOT_RUN', 'user_document': 'NOT_RUN'}
        if trusted_wheels:
            report['trusted_client']['status'] = 'FAIL'
            component = 'Signed-update client import'
            if trusted_wheels != TRUSTED_WHEELS:
                raise ValueError('The update client differs from its sealed reviewed wheels.')
            updates = import_module('carr_library.security.updates')
            versions = updates.require_update_runtime()
            report['checks'].append(component)
            report['trusted_client'] = {'status': 'PASS', 'versions': versions,
                                        'authority': 'NOT_CONFIGURED', 'activation': 'NOT_RUN'}
        if detector_wheels:
            report['ocr_language_detection']['status'] = 'FAIL'
            component = 'Automatic OCR language detector identity'
            if detector_wheels != {OCR_LANGUAGE_WHEEL: OCR_LANGUAGE_SHA256}:
                raise ValueError('The OCR language detector differs from its sealed reviewed wheel.')
            numpy = import_module('numpy')
            if getattr(numpy, '__version__', None) != '2.3.5':
                raise ValueError('The OCR language detector needs its reviewed NumPy 2.3.5 runtime.')
            import_module('numpy._core._multiarray_umath')
            detector = import_module('carr_library.extract.language_detection')
            # Verify the exact installed sources and embedded model. Bootstrap
            # does not instantiate a classifier or infer a language.
            identity = detector.detector_identity()
            report['ocr_language_detection'] = {'status': 'PASS', 'identity': identity,
                                                'numpy': '2.3.5', 'inference': 'NOT_RUN'}
            report['checks'].append(component)
        if manifest['bundled_model']:
            report['semantic']['status'] = 'FAIL'
            component = 'ONNX Runtime offline initialization'
            # The shared policy sets ORT_DISABLE_TELEMETRY before importing the
            # pinned runtime, then calls its official telemetry-disable API.
            policy = import_module('carr_library.offline_policy')
            policy.disable_native_telemetry()
            report['checks'].append(component)
            component = 'tokenizers native extension'
            import_module('tokenizers.tokenizers')
            report['checks'].append(component)
            report['semantic'] = {'status': 'PASS', 'telemetry': 'disabled', 'inference': 'NOT_RUN'}
        if manifest['bundled_ocr']:
            report['ocr']['status'] = 'FAIL'
            component = 'bundled OCR engine'
            previous = os.environ.get('CARR_OCR_DIR')
            os.environ['CARR_OCR_DIR'] = str(root / 'ocr')
            try:
                diagnostic = import_module('carr_library.extract.ocr_runtime')
                result = diagnostic.check_runtime(timeout=30)
            finally:
                if previous is None:
                    os.environ.pop('CARR_OCR_DIR', None)
                else:
                    os.environ['CARR_OCR_DIR'] = previous
            if type(result) is not dict or result.get('status') != 'PASS':
                raise RuntimeError('The canonical OCR installation check did not pass.')
            report['ocr'] = result
            report['checks'].append(component)
        report['status'] = 'PASS'
    except Exception as exc:
        report['failed_component'] = component
        report['error'] = f'{component}: {type(exc).__name__}: {exc}'
    finally:
        if _runtime_handle is not None:
            _runtime_handle.close()
    if sys.platform == 'win32':
        report['windows_execution'] = report['status']
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle-root', required=True, type=Path)
    arguments = parser.parse_args(argv)
    report = check_native_dependencies(arguments.bundle_root)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
