"""Isolated synthetic text-line comparison; not an OCR production adapter."""
from argparse import ArgumentParser
from hashlib import md5, sha256
from importlib.metadata import version
from io import BytesIO
import json
import math
import os
from pathlib import Path
import tempfile
import time
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from ukrainian_ocr_quality import TEXTS, GLYPHS, alignment, normalized, self_test

RELEASE_ASSET = 76523014
ARCHIVE_BYTES = 14140353
MODEL_NAME = 'cyrillic_g2.pth'
MODEL_MD5 = '19f85f43d9128a89ac21b8d6a06973fe'
MAX_MODEL_BYTES = 40 * 1024 * 1024
REQUIRED = 'ҐґГгЇїЄєІі'


def unpack(raw, *, expected_size=ARCHIVE_BYTES, expected_md5=MODEL_MD5):
    if len(raw) != expected_size:
        raise ValueError('unexpected upstream archive size')
    with ZipFile(BytesIO(raw)) as z:
        entries = z.infolist()
        if (len(entries) != 1 or entries[0].filename != MODEL_NAME
                or not 0 < entries[0].file_size <= MAX_MODEL_BYTES
                or entries[0].flag_bits & 1):
            raise ValueError('unexpected model archive inventory')
        data = z.read(entries[0])
    if len(data) > MAX_MODEL_BYTES or md5(data).hexdigest() != expected_md5:
        raise ValueError('upstream model checksum mismatch')
    return data


def contract():
    self_test()
    sample = b'synthetic-not-a-model'
    def archive(names):
        out = BytesIO()
        with ZipFile(out, 'w') as z:
            for name in names:
                z.writestr(name, sample)
        return out.getvalue()
    raw = archive([MODEL_NAME])
    h = md5(sample).hexdigest()
    assert unpack(raw, expected_size=len(raw), expected_md5=h) == sample
    for bad, size, checksum in (
            (raw, len(raw)+1, h),
            (raw, len(raw), '0'*32),
            (archive(['../'+MODEL_NAME]), len(archive(['../'+MODEL_NAME])), h),
            (archive([MODEL_NAME, 'extra']), len(archive([MODEL_NAME, 'extra'])), h)):
        try:
            unpack(bad, expected_size=size, expected_md5=checksum)
        except ValueError:
            pass
        else:
            raise AssertionError('unsafe model archive accepted')
    print('PASS: shared alignment and archive inventory/checksum controls')


def run(args):
    import numpy as np
    import torch
    import easyocr
    from easyocr.config import recognition_models
    if version('easyocr') != '1.7.2' or os.environ.get('TORCH_FORCE_WEIGHTS_ONLY_LOAD') != '1':
        raise ValueError('require pinned EasyOCR and safe tensor-only model loading')
    config = recognition_models['gen2']['cyrillic_g2']
    if (config['filename'] != MODEL_NAME or config['md5sum'] != MODEL_MD5
            or not set(REQUIRED).issubset(config['characters'])):
        raise ValueError('unexpected upstream alphabet or weight identity')
    if args.archive.stat().st_size != ARCHIVE_BYTES:
        raise ValueError('unexpected release asset size')
    raw = args.archive.read_bytes()
    model = unpack(raw)
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    rows = []
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='res10-easyocr-') as tmp:
        folder = Path(tmp)
        (folder / MODEL_NAME).write_bytes(model)
        # v1.7.2 requests weights_only=False; prohibit it explicitly in the
        # isolated comparison in addition to the PyTorch environment override.
        load = torch.load
        def tensor_only(*a, **kw):
            kw['weights_only'] = True
            return load(*a, **kw)
        torch.load = tensor_only
        try:
            reader = easyocr.Reader(['uk', 'en'], gpu=False, detector=False,
                recognizer=True, quantize=False, download_enabled=False,
                model_storage_directory=str(folder), user_network_directory=str(folder),
                verbose=False)
        finally:
            torch.load = load
        assert set(REQUIRED).issubset(reader.character)
        assert set(REQUIRED).issubset(reader.lang_char)
        for label, source in TEXTS.items():
            for path in args.font:
                for size in (32, 48):
                    font = ImageFont.truetype(str(path), size)
                    for variant in ('clean', 'degraded'):
                        for line_no, expected in enumerate(source.splitlines()):
                            bbox = font.getbbox(expected)
                            width = math.ceil(font.getlength(expected)) + 16
                            height = bbox[3] - bbox[1] + 16
                            with Image.new('L', (width, height), 255 if variant == 'clean' else 225) as im:
                                ImageDraw.Draw(im).text((8, 8-bbox[1]), expected, font=font,
                                                        fill=0 if variant == 'clean' else 80)
                                image = im.filter(ImageFilter.GaussianBlur(0.7)) if variant == 'degraded' else im
                                before = sha256(image.tobytes()).hexdigest()
                                arr = np.asarray(image).copy()
                                result = reader.recognize(arr, horizontal_list=[[0,width,0,height]],
                                    free_list=[], detail=1, decoder=args.decoder,
                                    beamWidth=args.beam_width, workers=0,
                                    batch_size=1, paragraph=False, reformat=False)
                                assert sha256(arr.tobytes()).hexdigest() == before
                                assert sha256(image.tobytes()).hexdigest() == before
                                if image is not im:
                                    image.close()
                            assert len(result) == 1, result
                            _, actual, confidence = result[0]
                            assert isinstance(actual, str) and math.isfinite(float(confidence))
                            row = alignment(normalized(expected), normalized(actual))
                            rows.append(dict(row, label=label, line=line_no, font=path.name,
                                size=size, variant=variant, expected=expected, actual=actual,
                                confidence=float(confidence), input_sha256=before))
    assert len(rows) == sum(len(s.splitlines()) for s in TEXTS.values())*len(args.font)*4
    summaries = {}
    for label in TEXTS:
        subset = [r for r in rows if r['label'] == label]
        summary = {k: {c: sum(r[k][c] for r in subset) for c in GLYPHS}
                   for k in ('expected_ghe', 'matched_ghe', 'false_ghe')}
        summary.update(runs=len(subset), exact=sum(r['edits'] == 0 for r in subset),
                       cer_percent=100*sum(r['edits'] for r in subset)/sum(r['chars'] for r in subset))
        summaries[label] = summary
    required = [summaries[k] for k in ('positive', 'negative', 'ukrainian')]
    quality = all(r['expected_ghe'] == r['matched_ghe'] and not any(r['false_ghe'].values())
                  for r in required)
    report = dict(execution='PASS', synthetic_ukrainian_ghe_gate='PASS' if quality else 'FAIL',
        scope='CPU cropped line recognition; mixed Slovak diagnostic only; not production OCR',
        release_asset=RELEASE_ASSET, upstream_md5=MODEL_MD5, model_sha256=sha256(model).hexdigest(),
        archive_sha256=sha256(raw).hexdigest(), sha256_authority='measured, not publisher-supplied',
        easyocr=version('easyocr'), torch=version('torch'), device=str(reader.device),
        decoder=args.decoder, beam_width=args.beam_width,
        runs=len(rows), summaries=summaries, seconds=round(time.monotonic()-started, 3), cases=rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k != 'cases'}, ensure_ascii=False, indent=2))
    return 0 if quality else 1


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--font', type=Path, action='append')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--decoder', choices=('greedy', 'beamsearch'), default='greedy')
    parser.add_argument('--beam-width', type=int, choices=(5, 15), default=5)
    args = parser.parse_args()
    if args.decoder == 'greedy' and args.beam_width != 5:
        parser.error('greedy uses the fixed baseline width')
    contract()
    if not args.self_test:
        if not (args.archive and args.output and args.font and len(args.font) == 4 and len(set(args.font)) == 4):
            parser.error('require official archive, output and four distinct fonts')
        raise SystemExit(run(args))
