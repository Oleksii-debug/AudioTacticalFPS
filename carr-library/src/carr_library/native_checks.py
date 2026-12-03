"""Check installed native dependencies without opening a desktop window.

Run after the installer has verified and installed the bundle. These checks
load real extension modules; a wheel inventory alone cannot detect a missing
Windows DLL. Included MiniLM and OCR packages also run bounded synthetic
inference through their production adapters. No network request or user
document is used.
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
from tempfile import TemporaryDirectory

MAX_MANIFEST = 8 * 1024 * 1024
MAX_FILES = 50000
TARGET = 'Windows x64 / CPython 3.11'
NATIVE_MODULES = (
    ('wx desktop extension', 'wx._core'),
    ('PDFium renderer', 'pypdfium2.raw'),
    ('lxml document parser', 'lxml.etree'),
    ('Pillow image extension', 'PIL._imaging'),
)


def _check_semantic_runtime(bundle_root):
    """Verify the included model and exercise real cross-language retrieval.

    A native-extension import cannot discover missing weights, a changed
    tokenizer or an incompatible ONNX graph. Reuse the pinned ranker and the
    public library service so this installation check also covers source
    authorization, exact quote copying and the cache's local storage path.
    These fixed synthetic examples check installation, not general relevance
    quality or whether a source answers an arbitrary research question.
    """
    semantic = import_module('carr_library.semantic')
    ranker = semantic.OfflineSemanticRanker(
        bundle_root / 'models' / 'minilm',
        bundle_root / 'models' / 'minilm-manifest.json')
    application = import_module('carr_library.application')
    checks = []
    with TemporaryDirectory(prefix='research-library-model-check-') as temp:
        app = application.LibraryApp(Path(temp) / 'library', semantic_ranker=ranker)
        workspace = app.create_workspace('Synthetic model check')
        foreign = app.create_workspace('Separate synthetic library')
        app.add_text(foreign, 'Excluded source',
                     'Trains linked manufacturing towns in another library.')
        cases = (
            ('English to Ukrainian', 'How did trains link manufacturing towns?',
             'Залізниця з’єднувала промислові міста.'),
            ('Ukrainian to English', 'Як залізниця сполучала промислові міста?',
             'Railway transport connected industrial cities.'),
        )
        for label, query, raw in cases:
            collection = app.create_collection(workspace, label)
            imported = app.add_text(workspace, label, raw, collections=(collection,))
            if imported['state'] != 'complete':
                raise RuntimeError('The synthetic model-check source was not imported.')
            notices = []
            hits = app.search(workspace, query, mode='semantic', collection=collection,
                              limit=5, timeout=30.0, on_status=notices.append)
            if (notices or len(hits) != 1 or hits[0].edition_id != imported['edition']
                    or hits[0].quote != raw or hits[0].verified is not True
                    or 'MiniLM' not in hits[0].reason):
                raise RuntimeError('The included model failed the synthetic ' + label + ' retrieval check.')
            hit = hits[0]
            if app.copy(workspace, hit.ref, hit.revision, 'quote') != raw:
                raise RuntimeError('The model result did not preserve its exact source quotation.')
            checks.append(label)
        # A collection belongs to its original workspace. Reusing the same
        # collection selector in another library must fail, not broaden scope.
        try:
            app.search(foreign, cases[0][1], mode='semantic', collection=collection,
                       limit=5, timeout=30.0)
        except ValueError:
            pass
        else:
            raise RuntimeError('The model-check collection escaped its source library.')
    return {'status': 'PASS', 'telemetry': 'disabled', 'inference': 'PASS',
            'model_bundle': 'PASS', 'cross_language_checks': checks,
            'exact_source_quotes': 'PASS', 'workspace_isolation': 'PASS',
            'quality_qualification': 'NOT_DECIDED'}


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
              'semantic': {'status': 'NOT_INCLUDED'}, 'ocr': {'status': 'NOT_INCLUDED'}}
    component = 'installation manifest'
    _runtime_handle = None
    try:
        root = Path(bundle_root).absolute()
        manifest = _manifest(root)
        report['bundle_target'] = manifest['target']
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
            component = 'bundled MiniLM inference and source retrieval'
            report['semantic'] = _check_semantic_runtime(root)
            report['checks'].append(component)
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
