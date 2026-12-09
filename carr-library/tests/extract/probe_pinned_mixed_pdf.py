"""Isolated actual OCR of synthetic native/scanned/mixed PDF pages, not LibraryApp."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import time
from tempfile import TemporaryDirectory
import unicodedata

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
import pypdfium2 as pdfium
from rapidfuzz.distance import Levenshtein
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader

from carr_library.extract.pinned_tessdata import MODELS, stage_pinned_models


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def normal(text):
    return ' '.join(unicodedata.normalize('NFC', text).split())


def make_pdf(path, revision):
    lines = [f'English archival inventory, edition {revision}.',
             f'Українська мова: ґрунт, їжак, єдність. Видання {revision}.',
             f'Slovenský jazyk: ľad, kôň, mäkký, žltý. Vydanie {revision}.']
    scan = Image.new('RGB', (1800, 480), 'white')
    draw = ImageDraw.Draw(scan)
    font = ImageFont.truetype('DejaVuSans.ttf', 48)
    for n, line in enumerate(lines):
        draw.text((40, 35 + n * 115), line, font=font, fill='black')
    pdf = Canvas(str(path), pagesize=(612, 792), invariant=1)
    native = f'Native archive heading, revision {revision}.'
    pdf.setFont('Helvetica', 16)
    pdf.drawString(45, 680, native)
    pdf.showPage()
    pdf.drawImage(ImageReader(scan), 45, 500, width=522, height=139.2)
    pdf.showPage()
    mixed = f'Mixed archive heading, revision {revision}.'
    pdf.setFont('Helvetica', 16)
    pdf.drawString(45, 670, mixed)
    pdf.drawImage(ImageReader(scan), 45, 500, width=522, height=139.2)
    pdf.showPage()
    pdf.save()
    return native, mixed, lines


def main(root):
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='res10-ocr-') as scratch:
        run_probe(root, Path(scratch) / 'models')


def run_probe(root, model_path):
    executable = shutil.which('tesseract')
    if not executable:
        raise RuntimeError('No local Tesseract.')
    version = subprocess.check_output([executable, '--version'], text=True).splitlines()[0]
    report = subprocess.check_output([executable, '--list-langs'], text=True)
    end = time.monotonic() + 120

    def remaining():
        left = end - time.monotonic()
        if left <= 0:
            raise TimeoutError('Probe deadline.')
        return left

    order = 'ukr+eng+slk'
    model_args, identity = stage_pinned_models(report, order, model_path, remaining)
    assert identity['model_sha256'] == {key: MODELS[key][1] for key in order.split('+')}
    results = []
    for revision in (1, 2):
        path = root / f'Дослідницька збірка – видання {revision}.pdf'
        native, mixed, lines = make_pdf(path, revision)
        before = digest(path)
        reader = PdfReader(path)
        assert len(reader.pages) == 3
        layers = [normal(page.extract_text() or '') for page in reader.pages]
        assert layers == [native, '', mixed]
        with closing(pdfium.PdfDocument(path)) as document:
            for dpi in (200, 300):
                for page_index in (1, 2):
                    with closing(document[page_index]) as page:
                        with closing(page.render(scale=dpi / 72)) as bitmap:
                            image = bitmap.to_pil().convert('RGB')
                    raster = root / f'скан-{revision}-{page_index + 1}-{dpi}.png'
                    image.save(raster, dpi=(dpi, dpi))
                    started = time.monotonic()
                    result = subprocess.run([executable, str(raster), 'stdout', '-l', order,
                                             '--dpi', str(dpi), '--psm', '6', *model_args],
                                            capture_output=True, check=True, timeout=remaining())
                    text = result.stdout.decode('utf-8')
                    expected = ([mixed] if page_index == 2 else []) + lines
                    seen = [normal(line) for line in text.splitlines() if line.strip()]
                    assert len(seen) == len(expected), (seen, expected)
                    metrics = [Levenshtein.distance(normal(ref), actual) / len(normal(ref))
                               for ref, actual in zip(expected, seen)]
                    assert max(metrics) <= 0.10, (metrics, seen)
                    assert all(str(revision) in line for line in seen), seen
                    results.append(dict(revision=revision, physical_page=page_index + 1,
                                        dpi=dpi, source_sha256=before, native_layer=layers[page_index],
                                        expected=expected, actual=seen, line_cer=metrics,
                                        seconds=time.monotonic() - started))
        assert digest(path) == before
    assert len({record['source_sha256'] for record in results}) == 2
    output = dict(engine=version, executable_sha256=digest(Path(executable)),
                  order=order, model_identity=identity, runs=results)
    (root / 'results.json').write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'{len(results)} real OCR runs; max line CER {max(max(r["line_cer"]) for r in results):.2%}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='Explicit synthetic evidence directory')
    main(parser.parse_args().output)
