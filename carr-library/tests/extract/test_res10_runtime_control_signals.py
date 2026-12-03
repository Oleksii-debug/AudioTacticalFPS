"""Verify portable OCR control signals without executing untrusted fixture binaries."""
import hashlib
import json
from pathlib import Path

import pytest
from carr_library.extract.ocr_runtime import OcrRuntimeError, verify_ocr_bundle


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _bundle(root, languages, large):
    files = {'bin/tesseract.exe': b'synthetic, never executed', 'licenses/notice.txt': b'fixture'}
    for language in languages:
        files[f'tessdata/{language}.traineddata'] = (language.encode() * 37 + b'x' * large)
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    manifest = {'schema': 1, 'target': 'win_amd64', 'executable': 'bin/tesseract.exe',
                'tessdata': 'tessdata', 'files': {name: {'size': len(data), 'sha256': _hash(data)}
                                               for name, data in files.items()}}
    (root / 'ocr-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    return manifest


def _snapshot(root):
    return {p.relative_to(root).as_posix(): _hash(p.read_bytes())
            for p in root.rglob('*') if p.is_file()}


@pytest.fixture(params=[('eng',), ('eng', 'ukr'), ('eng', 'slk', 'osd'), ('eng', 'ukr', 'slk', 'osd')])
def bundles(request, tmp_path):
    a, b = tmp_path / 'Бібліотека А', tmp_path / 'Knižnica B'
    manifest = _bundle(a, request.param, 0)
    _bundle(b, request.param, 1024 * 1024 + 17)
    return a, b, manifest


@pytest.mark.parametrize('error_type', [InterruptedError, TimeoutError, OSError, PermissionError])
@pytest.mark.parametrize('entry', ['verify', 'recheck'])
@pytest.mark.parametrize('scope', [0, 1])
def test_control_signal_at_every_checkpoint(bundles, error_type, entry, scope):
    a, b, _ = bundles
    root = (a, b)[scope]
    before_a, before_b = _snapshot(a), _snapshot(b)
    runtime = verify_ocr_bundle(root)
    run = (lambda remaining: verify_ocr_bundle(root, remaining=remaining)) if entry == 'verify' else (
        lambda remaining: runtime.assert_unchanged(remaining))
    checkpoints = []
    run(lambda: checkpoints.append(True))
    assert len(checkpoints) > 10
    for point in range(1, len(checkpoints) + 1):
        signal = error_type('injected control or I/O signal')
        calls = 0

        def remaining():
            nonlocal calls
            calls += 1
            if calls == point:
                raise signal

        if error_type in (InterruptedError, TimeoutError):
            with pytest.raises(error_type) as caught:
                run(remaining)
            assert caught.value is signal
        else:
            with pytest.raises(OcrRuntimeError, match='unavailable or invalid'):
                run(remaining)
        assert calls == point
    assert verify_ocr_bundle(root) == runtime
    assert _snapshot(a) == before_a
    assert _snapshot(b) == before_b


@pytest.mark.parametrize('damage', ['missing', 'extra', 'same-size', 'manifest', 'size'])
@pytest.mark.parametrize('scope', [0, 1])
def test_invalid_bundle_still_rejected(bundles, damage, scope):
    a, b, _ = bundles
    root, other = (a, b) if scope == 0 else (b, a)
    before_other = _snapshot(other)
    old = verify_ocr_bundle(root)
    model = root / 'tessdata/eng.traineddata'
    if damage == 'missing':
        model.unlink()
    elif damage == 'extra':
        (root / 'extra').write_bytes(b'unknown')
    elif damage == 'same-size':
        value = model.read_bytes()
        model.write_bytes(bytes([value[0] ^ 1]) + value[1:])
    elif damage == 'manifest':
        (root / 'ocr-manifest.json').write_text('{', encoding='utf-8')
    else:
        with model.open('ab') as stream:
            stream.write(b'x')
    with pytest.raises(OcrRuntimeError):
        old.assert_unchanged()
    assert _snapshot(other) == before_other
    assert verify_ocr_bundle(other).portable
