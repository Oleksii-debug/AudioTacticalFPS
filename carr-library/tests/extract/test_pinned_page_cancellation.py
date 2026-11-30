"""Pinned baseline OCR must propagate interruption before optional review."""
from hashlib import sha256
from types import SimpleNamespace
from PIL import Image, ImageDraw
from pypdf import PdfReader
import pypdfium2 as pdfium
import pytest
from carr_library.extract import page_ocr


@pytest.mark.parametrize('point', ['inventory', 'staging', 'invalid_model'])
def test_pinned_baseline_admission(monkeypatch, tmp_path, point):
    pdf = tmp_path / 'Скан ľ.pdf'
    image = Image.new('RGB', (400, 250), 'white')
    ImageDraw.Draw(image).rectangle((30, 30, 300, 50), fill='black')
    image.save(pdf, 'PDF', resolution=150)
    original = pdf.read_bytes()
    runtime = SimpleNamespace(executable='tesseract', portable=False)
    monkeypatch.setattr(page_ocr, 'discover_ocr_runtime', lambda *args, **kwargs: runtime)
    monkeypatch.setattr(page_ocr, 'bind_model_pack', lambda *args, **kwargs: runtime)
    calls = []
    stage_dirs = []
    def run(runtime, argv, **kwargs):
        calls.append(tuple(argv))
        assert argv == ['tesseract', '--list-langs']
        if point == 'inventory':
            raise InterruptedError('cancelled')
        return SimpleNamespace(stdout=b'inventory')
    def stage(report, languages, destination, remaining):
        stage_dirs.append(destination.parent)
        destination.mkdir()
        (destination / 'partial').write_bytes(b'test')
        if point == 'staging':
            raise InterruptedError('cancelled')
        raise ValueError('invalid model')
    monkeypatch.setattr(page_ocr, 'run_ocr', run)
    monkeypatch.setattr(page_ocr, 'stage_pinned_models', stage)
    cfg = page_ocr.Config(languages='eng', model_policy=page_ocr.POLICY, dpi=150)
    with pdfium.PdfDocument(pdf) as doc:
        def extract():
            return page_ocr._extract_page_document(PdfReader(pdf), doc, 1, cfg,
                                                   sha256(original).hexdigest())
        if point == 'invalid_model':
            result = extract()
            assert result['status'] == 'review_required'
            assert 'pinned_ocr_model_unavailable_or_invalid' in result['warnings']
            assert result['blocks'] == []
        else:
            with pytest.raises(InterruptedError, match='cancelled'):
                extract()
    assert calls == [('tesseract', '--list-langs')]
    assert len(stage_dirs) == (0 if point == 'inventory' else 1)
    assert all(not directory.exists() for directory in stage_dirs)
    assert pdf.read_bytes() == original
