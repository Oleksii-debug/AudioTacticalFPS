"""Fail-closed preflight for synthetic native Tesseract LSTMF training inputs.

Scope: little-endian v5 ImageData/TFile serialization, horizontal PNG lines
with the box/text alignment emitted by the pinned text2image training donor.
Format reviewed against Tesseract 5.5.0 src/ccstruct/imagedata.cpp,
rect.cpp, points.cpp and src/ccutil/serialis.h/.cpp. No production parser.
"""
from collections import Counter, defaultdict
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess

from PIL import Image
from ocr_raster_contrast import image_identity


def bounded_read(path, limit):
    with Path(path).open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('synthetic input exceeds byte budget')
    return raw


def native_records(raw):
    offset = 0

    def take(n):
        nonlocal offset
        if n < 0 or n > len(raw) - offset:
            raise ValueError('truncated native record')
        data = raw[offset:offset+n]
        offset += n
        return data

    def u32():
        return struct.unpack('<I', take(4))[0]

    def string(limit):
        size = u32()
        if size > limit:
            raise ValueError('native field exceeds synthetic bound')
        return take(size)

    count = u32()
    if not 1 <= count <= 4096:
        raise ValueError('invalid native record count')
    for i in range(count):
        if take(1) != b'\x01':
            raise ValueError('null or invalid native record')
        string(16384)  # filename
        take(4)  # page number
        png = string(16 * 1024 * 1024)
        string(4096)  # language
        truth = string(65536).decode('utf-8', errors='strict')
        if not truth.strip() or any(c in truth for c in '\r\n\x00'):
            raise ValueError('invalid ground truth')
        boxes = u32()
        if not 1 <= boxes <= 65536:
            raise ValueError('invalid native box count')
        take(boxes * 8)  # TBOX: four int16 coordinates
        labels = u32()
        if labels != boxes:
            raise ValueError('native box and label counts differ')
        box_text = ''.join(string(65536).decode('utf-8', errors='strict')
                           for _ in range(labels))
        if box_text != truth:
            raise ValueError('native box text differs from ground truth')
        if take(1) != b'\x00':
            raise ValueError('unsupported vertical sample')
        with Image.open(io.BytesIO(png)) as image:
            if image.format != 'PNG':
                raise ValueError('expected native PNG line')
            digest = image_identity(image)
        yield i, truth, digest
    if offset != len(raw):
        raise ValueError('trailing native record bytes')


def admission(samples):
    """Compare exact decoded truth counters and raster identity across samples."""
    seen = defaultdict(list)
    receipts = []
    names = set()
    total = 0
    for path in samples:
        p = Path(path)
        if p.suffix != '.lstmf' or p.name in names:
            raise ValueError('unexpected or duplicate sample identity')
        names.add(p.name)
        raw = bounded_read(p, 64 * 1024 * 1024)
        source = bounded_read(p.with_suffix('.txt'), 4 * 1024 * 1024)
        records = list(native_records(raw))
        expected = source.decode('utf-8', errors='strict').splitlines()
        if Counter(t for _, t, _ in records) != Counter(expected):
            raise ValueError(f'ground truth mismatch: {p.name}')
        total += len(records)
        if total > 100_000:
            raise ValueError('synthetic record budget exceeded')
        for index, truth, digest in records:
            seen[digest].append({'sample': p.name, 'record': index, 'truth': truth})
        receipts.append({'sample': p.name, 'records': len(records),
                         'truth_counts': dict(Counter(t for _, t, _ in records)),
                         'sha256': hashlib.sha256(raw).hexdigest(),
                         'source_sha256': hashlib.sha256(source).hexdigest()})
    if not receipts:
        raise ValueError('no native training samples')
    conflicts = [v for v in seen.values() if len({r['truth'] for r in v}) > 1]
    return {'scope': 'EXACT_SERIALIZED_LINE_RASTER_AND_TRUTH_ONLY',
            'verdict': 'FAIL' if conflicts else 'PASS', 'samples': receipts,
            'records': total, 'unique_rasters': len(seen), 'conflicting_rasters': conflicts}


def _corpus_coverage(lines, fonts, sizes, receipts, admitted):
    expected = Counter(lines)
    expected_groups = {(font, size) for font in fonts for size in sizes}
    groups = defaultdict(Counter)
    valid = len(receipts) == len(admitted)
    for donor, native in zip(receipts, admitted):
        if not isinstance(donor, dict):
            valid = False
            continue
        font, size = donor.get('font'), donor.get('size')
        if not isinstance(font, str) or type(size) is not int or (font, size) not in expected_groups:
            valid = False
            continue
        groups[font, size].update(native['truth_counts'])
    summaries = [{'font': font, 'size': size, 'records': sum(groups[font, size].values()),
                  'matches_expected': groups[font, size] == expected}
                 for font, size in sorted(expected_groups)]
    matched = valid and all(row['matches_expected'] for row in summaries)
    return matched, {'lines_per_group': len(lines), 'expected_groups': len(expected_groups),
                     'groups': summaries}


def _write_admission(root, result):
    payload = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    with (Path(root) / 'serialized-admission.json').open('x', encoding='utf-8') as stream:
        stream.write(payload)


def guarded_prepare(prepare, lang, lines, fonts, old, train_config, out, *, font_sizes):
    """Bind every admitted line to the requested donor corpus before fitting.

    The caller supplies FONT_SIZE from the same pinned corpus donor. Snapshot
    input authority before preparation; self-consistent partial output is not
    evidence that all requested font/size variants have survived preparation.
    """
    if isinstance(lines, str) or isinstance(fonts, str):
        raise ValueError('expected explicit training corpus and fonts')
    expected_lines, expected_fonts, expected_sizes = tuple(lines), tuple(fonts), tuple(font_sizes)
    if (not expected_lines or any(not isinstance(s, str) or not s.strip()
                                  or any(c in s for c in '\r\n\x00') for s in expected_lines)
            or len(set(expected_lines)) != len(expected_lines)):
        raise ValueError('invalid expected training corpus')
    if (not expected_fonts or any(not isinstance(s, str) or not s for s in expected_fonts)
            or len(set(expected_fonts)) != len(expected_fonts)
            or not expected_sizes or any(type(n) is not int or n <= 0 for n in expected_sizes)
            or len(set(expected_sizes)) != len(expected_sizes)):
        raise ValueError('invalid expected font/size coverage')
    boxes, samples, receipts = prepare(lang, lines, fonts, old, train_config, out)
    try:
        result = admission(samples)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        _write_admission(out, {'scope': 'EXACT_SERIALIZED_LINE_RASTER_AND_TRUTH_ONLY',
                              'verdict': 'FAIL', 'reason': str(exc)})
        raise
    if not isinstance(receipts, (list, tuple)):
        receipts_for_check = []
    else:
        receipts_for_check = receipts
    matched = len(receipts_for_check) == len(result['samples']) and all(
        isinstance(donor, dict) and donor.get('sample') == native['sample']
        and type(donor.get('lines')) is int and donor['lines'] == native['records']
        and donor.get('sha256') == native['sha256']
        for donor, native in zip(receipts_for_check, result['samples']))
    result['donor_receipts_match'] = matched
    covered, coverage = _corpus_coverage(expected_lines, expected_fonts, expected_sizes,
                                         receipts_for_check, result['samples'])
    result['corpus_coverage_match'] = covered
    result['corpus_coverage'] = coverage
    if not matched or not covered:
        result['verdict'] = 'FAIL'
    _write_admission(out, result)
    if result['conflicting_rasters']:
        raise ValueError('conflicting exact native training rasters')
    if not matched:
        raise ValueError('native sample receipts do not match admitted samples')
    if not covered:
        raise ValueError('native corpus coverage does not match requested font/size groups')
    return boxes, samples, receipts


def require_font_coverage(font, texts):
    """Require the actual font face to encode every non-whitespace code point.

    Fontconfig is already a native dependency of the pinned qualification
    workflow. This checks coverage, not that different code points look distinct.
    """
    raw = subprocess.check_output(['fc-query', '--index', '0', '--format',
                                   '%{charset}', str(font)], text=True, timeout=15)
    ranges = []
    for field in raw.split():
        endpoints = [int(x, 16) for x in field.split('-')]
        if len(endpoints) not in (1, 2) or not 0 <= endpoints[0] <= endpoints[-1] <= 0x10ffff:
            raise ValueError('invalid font charset range')
        ranges.append((endpoints[0], endpoints[-1]))
    if not ranges:
        raise ValueError('empty font charset')
    missing = sorted({ord(c) for text in texts for c in text if not c.isspace()
                      and not any(a <= ord(c) <= b for a, b in ranges)})
    if missing:
        raise ValueError(f'font {Path(font).name} missing ' + ', '.join(f'U+{c:04X}' for c in missing))
