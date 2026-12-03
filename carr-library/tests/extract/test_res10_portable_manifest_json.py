"""Portable OCR manifests must fail closed on invalid JSON, without native execution."""
from hashlib import sha256
import json
import sys

import pytest
from carr_library.extract.ocr_runtime import OcrRuntimeError, verify_ocr_bundle


def bundle(root, models):
    payload = {'bin/tesseract.exe': b'fixture, never executed', 'licenses/notice.txt': b'fixture'}
    payload.update({f'tessdata/{code}.traineddata': code.encode() * 37 for code in models})
    for name, value in payload.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
    manifest = {'schema': 1, 'target': 'win_amd64', 'executable': 'bin/tesseract.exe',
                'tessdata': 'tessdata', 'files': {name: {'size': len(value), 'sha256': sha256(value).hexdigest()}
                                               for name, value in payload.items()}}
    return manifest


def snapshot(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def manifest_bytes(manifest, fragment):
    return (json.dumps(manifest, ensure_ascii=False)[:-1] + ', "provenance": ' + fragment + '}').encode('utf-8')


@pytest.mark.parametrize('models', [('eng',), ('eng', 'ukr'), ('eng', 'slk', 'osd'), ('eng', 'ukr', 'slk', 'osd')])
@pytest.mark.parametrize('library', ['Бібліотека А', 'Knižnica B'])
@pytest.mark.parametrize('fragment', [
    '{"number": NaN}', '{"number": Infinity}', '{"number": -Infinity}',
    '{"nested": [{"value": NaN}]}', '{"nested": [Infinity]}', '{"nested": [-Infinity]}',
    '{"deep": ' + '[' * 2048 + '0' + ']' * 2048 + '}',
    '{"deep": ' + '{"x":' * 2048 + '0' + '}' * 2048 + '}',
    '{"dup": 1, "dup": 2}', '{"broken": }',
], ids=['nan', 'inf', 'negative-inf', 'nested-nan', 'nested-inf', 'nested-negative-inf',
        'deep-array', 'deep-object', 'duplicate', 'malformed'])
@pytest.mark.parametrize('entry', ['verify', 'recheck'])
def test_invalid_manifest_is_domain_error(tmp_path, monkeypatch, models, library, fragment, entry):
    root = tmp_path / library
    other = tmp_path / 'Контрольна область'
    manifest = bundle(root, models)
    other_manifest = bundle(other, ('eng',))
    control = manifest_bytes(manifest, '{"origin":"synthetic Україна Slovensko","nested":[1, true, null]}')
    manifest_path = root / 'ocr-manifest.json'
    manifest_path.write_bytes(control)
    (other / 'ocr-manifest.json').write_bytes(manifest_bytes(other_manifest, '{}'))
    original = verify_ocr_bundle(root)
    other_original = verify_ocr_bundle(other)
    other_before = snapshot(other)
    manifest_path.write_bytes(manifest_bytes(manifest, fragment))
    damaged_before = snapshot(root)
    # Exercise the standard library's recursive Python decoder as well as
    # the default accelerated decoder, whose nesting behavior varies by version.
    with monkeypatch.context() as m:
        limit = sys.getrecursionlimit()
        try:
            if fragment.startswith('{"deep":'):
                m.setattr(json.scanner, 'make_scanner', json.scanner.py_make_scanner)
                sys.setrecursionlimit(1000)
            with pytest.raises(OcrRuntimeError):
                if entry == 'verify':
                    verify_ocr_bundle(root)
                else:
                    original.assert_unchanged()
        finally:
            sys.setrecursionlimit(limit)
    assert snapshot(root) == damaged_before
    assert snapshot(other) == other_before
    assert verify_ocr_bundle(other) == other_original
    manifest_path.write_bytes(control)
    assert verify_ocr_bundle(root) == original


@pytest.mark.parametrize('models', [('eng',), ('eng', 'ukr', 'slk', 'osd')])
@pytest.mark.parametrize('library', ['Бібліотека А', 'Knižnica B'])
@pytest.mark.parametrize('fragment', ['{}', '{"origin":"NaN Infinity -Infinity"}',
                                      '{"value":[0,-1,2.5,null,true,false,{"m":"Ґанок ľ"}]}'])
def test_valid_provenance_preserves_exact_manifest_identity(tmp_path, models, library, fragment):
    root = tmp_path / library
    raw = manifest_bytes(bundle(root, models), fragment)
    (root / 'ocr-manifest.json').write_bytes(raw)
    before = snapshot(root)
    runtime = verify_ocr_bundle(root)
    assert runtime.manifest_sha256 == sha256(raw).hexdigest()
    assert runtime.languages == tuple(sorted(models))
    runtime.assert_unchanged()
    assert snapshot(root) == before
