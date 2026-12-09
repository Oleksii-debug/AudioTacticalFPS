"""Detect exact raster collisions in synthetic, single-glyph OCR contrasts.

Different rasters are a necessary precondition, not evidence of OCR quality.
Only local synthetic monochrome inputs are supported by this qualification tool.
"""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from PIL import Image


def raster_identity(path):
    """Hash the actual monochrome raster, not TIFF metadata or file encoding."""
    with Image.open(Path(path)) as image:
        return image_identity(image)


def image_identity(image):
    """Use the same bounded monochrome pixel identity for native LSTMF lines."""
    if image.mode not in ('1', 'L') or getattr(image, 'n_frames', 1) != 1:
        raise ValueError('expected a single monochrome image')
    if image.width * image.height > 8_000_000:
        raise ValueError('synthetic raster exceeds pixel budget')
    with image.convert('L') as pixels:
        if pixels.getextrema()[0] == pixels.getextrema()[1]:
            raise ValueError('blank or uniform raster')
        payload = struct.pack('>II', *pixels.size) + pixels.tobytes()
    return hashlib.sha256(payload).hexdigest()


def contrast_receipt(variants):
    """Map exact ground-truth strings to rendered paths; vary one code point."""
    if not isinstance(variants, dict) or len(variants) < 2:
        raise ValueError('at least two distinct ground-truth variants are required')
    labels = list(variants)
    if any(not isinstance(s, str) or not s or '\n' in s or '\r' in s for s in labels):
        raise ValueError('ground truth must be nonempty single-line text')
    if len({len(s) for s in labels}) != 1:
        raise ValueError('ground truth must have equal code-point lengths')
    positions = [i for i in range(len(labels[0])) if len({s[i] for s in labels}) > 1]
    if len(positions) != 1 or len({s[positions[0]] for s in labels}) != len(labels):
        raise ValueError('exactly one distinct code point must vary')
    groups = {}
    for label, path in variants.items():
        digest = raster_identity(path)
        groups.setdefault(digest, []).append(label)
    collisions = [members for members in groups.values() if len(members) > 1]
    return {'scope': 'EXACT_RASTER_DISTINCTNESS_ONLY', 'position': positions[0],
            'variants': len(labels), 'unique_rasters': len(groups),
            'raster_groups': groups, 'collisions': collisions,
            'verdict': 'FAIL' if collisions else 'PASS'}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path, help='JSON mapping exact text to relative image paths')
    args = parser.parse_args(argv)
    try:
        raw = json.loads(args.manifest.read_text(encoding='utf-8'), object_pairs_hook=_unique_object)
        if not isinstance(raw, dict) or any(not isinstance(v, str) or not v for v in raw.values()):
            raise ValueError('manifest must map text to nonempty path strings')
        root = args.manifest.resolve().parent
        paths = {}
        for label, value in raw.items():
            relative = Path(value)
            if relative.is_absolute() or relative.drive or '..' in relative.parts:
                raise ValueError('manifest image paths must be local and relative')
            candidate = (root / relative).resolve()
            if not candidate.is_relative_to(root):
                raise ValueError('image path escapes manifest directory')
            paths[label] = candidate
        receipt = contrast_receipt(paths)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        print(f'Invalid raster contrast: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return int(receipt['verdict'] != 'PASS')


if __name__ == '__main__':
    raise SystemExit(main())
