"""Synthetic line-recognition qualification only; never promote OCR or repair text."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import math
import time

import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from ukrainian_ocr_quality import TEXTS, GLYPHS, alignment, normalized, self_test

REVISION = '9a32171fc5718746875e1a261818884517975013'
MODEL_SHA256 = 'b3018ef2b09a0250b6e0c8e871c927098363e5fd4df890cc68e8358eb0aaf1bd'
CONFIG_SHA256 = '025039bac23eb4a308efcefa4d58eab3af440767815c6ba6938468bf6353ee5a'
REQUIRED = 'ҐґГгЇїЄєІі'


def alphabet(config):
    p = config['PostProcess']
    if p['name'] != 'CTCLabelDecode':
        raise ValueError('unsupported decoder')
    chars = p['character_dict']
    if (not isinstance(chars, list) or not chars or
            any(not isinstance(c, str) or len(c) != 1 for c in chars) or
            len(set(chars)) != len(chars) or ' ' in chars or
            not set(REQUIRED).issubset(chars)):
        raise ValueError('invalid or incomplete upstream dictionary')
    # PaddleX CTCLabelDecode default: blank at zero, explicit space at end.
    return [None, *chars, ' ']


def tensor(image, static_width=None):
    w, h = image.size
    if not (0 < w <= 10000 and 0 < h <= 1000):
        raise ValueError('invalid diagnostic line size')
    scaled = math.ceil(w * 48 / h)
    width = max(320, scaled) if static_width is None else static_width
    if not (1 <= scaled <= width <= 3200):
        raise ValueError('line would be truncated or distorted')
    # RGB PIL input -> BGR, resize preserving ratio, scale [-1,1], zero padding.
    resized = image.convert('RGB').resize((scaled, 48), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32)[:, :, ::-1].transpose(2, 0, 1)
    out = np.zeros((1, 3, 48, width), dtype=np.float32)
    out[0, :, :, :scaled] = (arr / 255.0 - 0.5) / 0.5
    return out


def tensor_reference(image, static_width=None):
    """Match the PaddleX dynamic RecResizeImg width and OpenCV interpolation."""
    import cv2
    w, h = image.size
    if not (0 < w <= 10000 and 0 < h <= 1000):
        raise ValueError('invalid diagnostic line size')
    ratio = w / float(h)
    if static_width is not None:
        raise ValueError('reference diagnostic requires the observed dynamic-width model')
    width = int(48 * max(320 / 48, ratio))
    if not 1 <= width <= 3200:
        raise ValueError('line exceeds reference width limit')
    scaled = min(width, math.ceil(48 * ratio))
    bgr = np.asarray(image.convert('RGB'))[:, :, ::-1]
    pixels = cv2.resize(bgr, (scaled, 48), interpolation=cv2.INTER_LINEAR)
    out = np.zeros((1, 3, 48, width), dtype=np.float32)
    out[0, :, :, :scaled] = (pixels.astype(np.float32).transpose(2, 0, 1) / 255.0 - 0.5) / 0.5
    return out


def decode(prediction, chars):
    if (prediction.ndim != 3 or prediction.shape[0] != 1 or
            not 0 < prediction.shape[1] <= 3200 or
            prediction.shape[2] != len(chars) or not np.isfinite(prediction).all()):
        raise ValueError('CTC tensor shape or numeric contract mismatch')
    indices = prediction.argmax(axis=2)[0]
    result = []
    previous = 0
    for index in indices:
        if index != previous and index != 0:
            result.append(chars[index])
        previous = index
    return ''.join(result)


def test_contract(reference=False):
    self_test()
    chars = alphabet({'PostProcess': {'name': 'CTCLabelDecode', 'character_dict': list(REQUIRED)}})
    a, b = chars.index('Ґ'), chars.index('ґ')
    ids = [0, a, a, 0, a, b, b, len(chars)-1, b, 0]
    pred = np.eye(len(chars), dtype=np.float32)[ids][None, ...]
    assert decode(pred, chars) == 'ҐҐґ ґ'
    assert decode(np.eye(len(chars), dtype=np.float32)[[0, 0]][None, ...], chars) == ''
    for wrong in (pred[:, :, :-1], pred[0], np.full_like(pred, np.nan)):
        try:
            decode(wrong, chars)
        except ValueError:
            pass
        else:
            raise AssertionError('malformed output accepted')
    with Image.new('RGB', (40, 48), (255, 0, 0)) as im:
        x = tensor(im)
        assert x.shape == (1, 3, 48, 320) and x.dtype == np.float32
        assert np.array_equal(x[0, :, 0, 0], [-1, -1, 1])
        assert not x[:, :, :, 40:].any()
    with Image.new('RGB', (400, 48)) as im:
        try:
            tensor(im, 320)
        except ValueError:
            pass
        else:
            raise AssertionError('truncated line accepted')
    if reference:
        with Image.new('RGB', (40, 48), (255, 0, 0)) as im:
            x = tensor_reference(im)
            assert x.shape == (1, 3, 48, 320) and x.dtype == np.float32
            assert np.array_equal(x[0, :, 0, 0], [-1, -1, 1])
            assert not x[:, :, :, 40:].any()
        with Image.new('RGB', (501, 37), (255, 255, 255)) as im:
            x = tensor_reference(im)
            assert x.shape == (1, 3, 48, int(48*501/37))
            assert np.all(x == 1)
    print('PASS: alignment, dictionary, CTC blank/repeat/space, shape, finite, BGR, padding, width refusal; reference=' + str(reference))


def run(args):
    import onnxruntime as ort
    raw = args.model.read_bytes()
    if len(raw) > 10_000_000 or sha256(raw).hexdigest() != MODEL_SHA256:
        raise ValueError('model does not match pinned upstream SHA256')
    config_bytes = args.config.read_bytes()
    if len(config_bytes) > 100_000 or sha256(config_bytes).hexdigest() != CONFIG_SHA256:
        raise ValueError('configuration does not match pinned upstream SHA256')
    config = yaml.safe_load(config_bytes)
    chars = alphabet(config)
    ops = config['PreProcess']['transform_ops']
    if ({'DecodeImage': {'channel_first': False, 'img_mode': 'BGR'}} not in ops or
            {'RecResizeImg': {'image_shape': [3, 48, 320]}} not in ops):
        raise ValueError('unexpected upstream input contract')
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    session = ort.InferenceSession(raw, sess_options=options, providers=['CPUExecutionProvider'])
    inp, = session.get_inputs()
    out, = session.get_outputs()
    if inp.type != 'tensor(float)' or len(inp.shape) != 4 or inp.shape[1:3] != [3, 48]:
        raise ValueError('unexpected ONNX input contract')
    fixed = inp.shape[3] if isinstance(inp.shape[3], int) else None
    rows = []
    start = time.monotonic()
    for label, source in TEXTS.items():
        for path in args.font:
            for size in (32, 48):
                font = ImageFont.truetype(str(path), size)
                for variant in ('clean', 'degraded'):
                    for line_no, expected in enumerate(source.splitlines()):
                        bbox = font.getbbox(expected)
                        width = math.ceil(font.getlength(expected)) + 16
                        height = bbox[3] - bbox[1] + 16
                        with Image.new('RGB', (width, height), (255,)*3 if variant == 'clean' else (225,)*3) as im:
                            ImageDraw.Draw(im).text((8, 8-bbox[1]), expected, font=font, fill=(0,)*3 if variant == 'clean' else (80,)*3)
                            image = im.filter(ImageFilter.GaussianBlur(0.7)) if variant == 'degraded' else im
                            before = sha256(image.tobytes()).hexdigest()
                            x = tensor_reference(image, fixed) if args.reference_preprocess else tensor(image, fixed)
                            prediction, = session.run([out.name], {inp.name: x})
                            actual = decode(prediction, chars)
                            assert sha256(image.tobytes()).hexdigest() == before
                            if image is not im:
                                image.close()
                        row = alignment(normalized(expected), normalized(actual))
                        rows.append(dict(row, label=label, line=line_no, font=path.name, size=size, variant=variant, expected=expected, actual=actual, input_sha256=before))
    expected_runs = sum(len(s.splitlines()) for s in TEXTS.values()) * len(args.font) * 4
    assert len(rows) == expected_runs
    summaries = {}
    for label in TEXTS:
        subset = [r for r in rows if r['label'] == label]
        summary = {k: {c: sum(r[k][c] for r in subset) for c in GLYPHS} for k in ('expected_ghe', 'matched_ghe', 'false_ghe')}
        summary.update(runs=len(subset), exact=sum(r['edits'] == 0 for r in subset), cer_percent=100*sum(r['edits'] for r in subset)/sum(r['chars'] for r in subset))
        summaries[label] = summary
    # Mixed Slovak is diagnostic only: the upstream model declares UA/EN, not Slovak.
    required = [summaries[k] for k in ('positive', 'negative', 'ukrainian')]
    quality = all(r['expected_ghe'] == r['matched_ghe'] and not any(r['false_ghe'].values()) for r in required)
    report = dict(execution='PASS', synthetic_ukrainian_ghe_gate='PASS' if quality else 'FAIL',
                  scope='CPU text-line recognition on synthetic cropped lines; not whole-page OCR or product integration',
                  revision=REVISION, model_sha256=MODEL_SHA256, config_sha256=sha256(config_bytes).hexdigest(),
                  onnxruntime=ort.__version__, preprocessing='opencv-linear-reference' if args.reference_preprocess else 'pillow-bilinear', providers=session.get_providers(), input_shape=inp.shape,
                  output_shape=out.shape, alphabet_size=len(chars), runs=len(rows), summaries=summaries,
                  seconds=round(time.monotonic()-start, 3), cases=rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k != 'cases'}, ensure_ascii=False, indent=2))
    return 0 if quality else 1


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--reference-preprocess', action='store_true')
    parser.add_argument('--model', type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--font', type=Path, action='append')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    test_contract(args.reference_preprocess)
    if not args.self_test:
        if not (args.model and args.config and args.output and args.font and len(args.font) == 2 and len(set(args.font)) == 2):
            parser.error('require pinned model/config, output and two distinct fonts')
        raise SystemExit(run(args))
