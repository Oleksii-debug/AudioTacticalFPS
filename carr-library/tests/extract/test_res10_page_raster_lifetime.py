"""Owned page rasters and manual hashing strips are released explicitly."""
from hashlib import sha256
from pathlib import Path
import subprocess
from types import SimpleNamespace

from PIL import Image
import pytest
from carr_library.extract import page_ocr


def assert_closed(image):
    with pytest.raises(ValueError, match='closed image'):
        image.tobytes()


@pytest.mark.parametrize('size', [(800, 900), (350000, 2)])
@pytest.mark.parametrize('angle', [90, 180, 270])
def test_manual_hash_strips_closed(monkeypatch, size, angle):
    crops = []
    crop = Image.Image.crop
    def track(self, box):
        if crops:
            assert_closed(crops[-1])
        part = crop(self, box)
        crops.append(part)
        return part
    source = Image.new('RGB', size, 'white')
    source.putpixel((0, 0), (1, 2, 3))
    original = sha256(source.tobytes()).hexdigest()
    monkeypatch.setattr(Image.Image, 'crop', track)
    rotated = None
    try:
        rotated, evidence = page_ocr._manual_ocr_raster(source, angle, lambda: 60)
        assert len(crops) >= 4
        for part in crops:
            assert_closed(part)
        assert evidence['source_rgb_sha256'] == original
        assert evidence['transformed_rgb_sha256'] == sha256(rotated.tobytes()).hexdigest()
        assert sha256(source.tobytes()).hexdigest() == original
    finally:
        for part in crops:
            part.close()
        if rotated is not None:
            rotated.close()
        source.close()


@pytest.mark.parametrize('angle', [0, 90, 180, 270])
@pytest.mark.parametrize('outcome', ['blank', 'missing', 'success', 'timeout', 'cancel', 'unexpected'])
def test_page_rasters_closed(monkeypatch, angle, outcome):
    views, copies, rotations, bitmaps = [], [], [], []
    class Bitmap:
        def to_pil(self):
            image = Image.new('RGB', (12, 8), 'white')
            if outcome != 'blank':
                image.putpixel((0, 0), (0, 0, 0))
            views.append(image)
            return image
        def close(self):
            bitmaps.append('closed')
    class Page:
        def get_objects(self, **kw): return []
        def get_size(self): return (12, 8)
        def render(self, **kw): return Bitmap()
        def close(self): pass
    convert = Image.Image.convert
    def track(self, *args, **kw):
        image = convert(self, *args, **kw)
        copies.append(image)
        return image
    manual = page_ocr._manual_ocr_raster
    def rotate(*args):
        image, evidence = manual(*args)
        rotations.append(image)
        return image, evidence
    monkeypatch.setattr(Image.Image, 'convert', track)
    monkeypatch.setattr(page_ocr, '_manual_ocr_raster', rotate)
    runtime = SimpleNamespace(executable='synthetic', portable=False,
                              assert_unchanged=lambda remaining: None)
    def run(runtime, args, **kw):
        if '--version' in args:
            return SimpleNamespace(stdout=b'tesseract 5.5.0\n')
        assert_closed(views[0])
        if angle:
            assert_closed(copies[0])
        active = rotations[0] if angle else copies[0]
        active.tobytes()
        if outcome == 'timeout': raise subprocess.TimeoutExpired('synthetic', 1)
        if outcome == 'cancel': raise InterruptedError('cancel')
        if outcome == 'unexpected': raise RuntimeError('unexpected')
        output = Path(args[2])
        output.with_suffix('.txt').write_text('Synthetic', encoding='utf-8')
        output.with_suffix('.tsv').write_text('\t'.join(page_ocr._TSV_FIELDS) + '\n' +
            '5\t1\t1\t1\t1\t1\t0\t0\t1\t1\t99\tSynthetic\n', encoding='utf-8')
        return SimpleNamespace(stdout=b'')
    monkeypatch.setattr(page_ocr, 'discover_ocr_runtime', lambda *a, **k: None if outcome == 'missing' else runtime)
    monkeypatch.setattr(page_ocr, 'bind_model_pack', lambda runtime, *a, **k: runtime)
    monkeypatch.setattr(page_ocr, 'run_ocr', run)
    reader = SimpleNamespace(is_encrypted=False, pages=[SimpleNamespace(extract_text=lambda: '', rotation=0)])
    config = page_ocr.Config(rotation_clockwise=angle)
    try:
        if outcome in ('cancel', 'unexpected'):
            with pytest.raises(InterruptedError if outcome == 'cancel' else RuntimeError):
                page_ocr._extract_page_document(reader, [Page()], 1, config, 'synthetic')
        else:
            result = page_ocr._extract_page_document(reader, [Page()], 1, config, 'synthetic')
            assert result['status'] == ('blank' if outcome == 'blank' else 'review_required')
            if outcome == 'success':
                assert result['provenance']['ocr_engine'] == 'tesseract 5.5.0'
                assert result['raw_text'] == 'Synthetic'
                assert result['blocks'][0]['bbox'] == (0, 0, 1, 1)
            elif outcome == 'missing':
                assert 'ocr_engine_missing' in result['warnings']
            elif outcome == 'timeout':
                assert 'ocr_failed_or_timed_out' in result['warnings']
        assert bitmaps == ['closed']
        assert len(views) == len(copies) == 1
        assert len(rotations) == int(bool(angle) and outcome != 'blank')
        for image in views + copies + rotations:
            assert_closed(image)
    finally:
        for image in views + copies + rotations:
            image.close()


@pytest.mark.parametrize('blank', [False, True])
def test_native_visibility_rasters_closed(monkeypatch, blank):
    import pypdfium2 as pdfium
    views, copies, active = [], [], []
    class Bitmap:
        def to_pil(self):
            for previous in views + copies:
                assert_closed(previous)
            view = Image.new('RGB', (20, 20), 'white')
            if not blank and (not active or active[-1]):
                view.putpixel((1, 1), (0, 0, 0))
            views.append(view)
            return view
        def close(self): pass
    obj = SimpleNamespace(type=pdfium.raw.FPDF_PAGEOBJ_TEXT, raw=object(), level=0,
                          get_bounds=lambda: (1, 1, 2, 2))
    page = SimpleNamespace(get_bbox=lambda: (0, 0, 20, 20), get_size=lambda: (20, 20),
                           get_objects=lambda **kw: [obj], render=lambda **kw: Bitmap())
    convert = Image.Image.convert
    def track(self, *a, **k):
        image = convert(self, *a, **k)
        copies.append(image)
        return image
    monkeypatch.setattr(Image.Image, 'convert', track)
    monkeypatch.setattr(pdfium.raw, 'FPDFTextObj_GetTextRenderMode', lambda *a: pdfium.raw.FPDF_TEXTRENDERMODE_FILL)
    monkeypatch.setattr(pdfium.raw, 'FPDFPageObj_GetClipPath', lambda *a: None)
    monkeypatch.setattr(pdfium.raw, 'FPDFPageObj_SetIsActive', lambda obj, enabled: active.append(enabled) or True)
    try:
        assert page_ocr._native_visibility_warning(page, pdfium, 400) == ('native_text_on_blank_render' if blank else None)
        assert len(views) == len(copies) == (1 if blank else 2)
        assert active == ([] if blank else [False, True])
        for image in views + copies:
            assert_closed(image)
    finally:
        for image in views + copies:
            image.close()
