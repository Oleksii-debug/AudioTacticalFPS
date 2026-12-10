"""One independent native probe; no source mutation or detector substitution."""
import argparse
from hashlib import sha256, sha1
import importlib.metadata as metadata
import json
from pathlib import Path
import resource
import subprocess
import time
import traceback

parser = argparse.ArgumentParser()
parser.add_argument('--head', required=True)
args = parser.parse_args()
root = Path('/workspace/scratch/9f892dd08f7e/ocr-review')
evidence = Path(__file__).resolve().parent
started = time.monotonic()
report = {'head': args.head, 'status': 'RUNNING', 'claim': 'One generated scan; actual pinned detector and Tesseract; not an accuracy corpus.'}
result = None
try:
    actual_head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    assert actual_head == args.head, (actual_head, args.head)
    paths = [
        'carr-library/src/carr_library/extract/page_ocr.py',
        'carr-library/src/carr_library/extract/ocr_regions.py',
        'carr-library/src/carr_library/extract/ocr_orientation_bridge.py',
        'carr-library/src/carr_library/extract/language_detection.py',
        'carr-library/tests/manual_ocr_corpus.py',
    ]
    report['source'] = {}
    for path in paths:
        raw = (root / path).read_bytes()
        blob = sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        expected = subprocess.check_output(['git', 'rev-parse', args.head + ':' + path], cwd=root, text=True).strip()
        assert blob == expected, path
        report['source'][path] = {'git_blob': blob, 'sha256': sha256(raw).hexdigest()}

    from pypdf import PdfReader, PdfWriter
    from carr_library.extract import page_ocr
    from carr_library.extract.page_ocr import Config
    from carr_library.extract.pinned_tessdata import POLICY, MODELS
    from carr_library.extract.language_detection import MODEL_SHA256, MIN_LETTERS, MIN_CONFIDENCE, MIN_MARGIN
    from tests.manual_ocr_corpus import source
    assert Path(page_ocr.__file__).resolve() == root / paths[0]
    report['packages'] = {name: metadata.version(name) for name in ['py3langid', 'numpy', 'pypdf', 'pypdfium2', 'Pillow']}
    report['thresholds'] = {'minimum_letters': MIN_LETTERS, 'minimum_confidence': MIN_CONFIDENCE, 'minimum_margin': MIN_MARGIN}
    assert report['thresholds'] == {'minimum_letters': 48, 'minimum_confidence': .85, 'minimum_margin': .20}

    upright = evidence / 'upright.pdf'
    source(upright, kind='long')
    selected = evidence / 'metadata-clockwise-90.pdf'
    reader = PdfReader(upright)
    writer = PdfWriter()
    writer.add_page(reader.pages[0])
    writer.pages[0].rotate(90)
    with selected.open('wb') as stream:
        writer.write(stream)
    original = selected.read_bytes()
    config = Config(languages='eng+ukr', dpi=150, timeout=120, model_policy=POLICY,
                    rotation_clockwise=270, automatic_languages=True, orientation=True)
    result = page_ocr.extract_page(selected, 1, config)
    provenance = result['provenance']
    rotation = provenance['manual_rotation']
    assert provenance['rotation'] == 90
    assert rotation['clockwise_degrees'] == 270
    assert rotation['source_size'] == (650, 1600), rotation
    assert rotation['transformed_size'] == provenance['render_size'] == (1600, 650)
    assert provenance['asset_sha256'] == sha256(original).hexdigest()
    assert rotation['coordinate_frame'] == provenance['ocr_coordinate_frame'] == 'manual_rotation_pixels_top_left'
    assert rotation['source_rgb_sha256'] != rotation['transformed_rgb_sha256']
    assert 'careful reader' in result['raw_text'].lower(), result
    assert result['status'] == 'review_required' and not result['printed_label_verified']
    assert provenance['ocr_model']['model_sha256'] == {key: MODELS[key][1] for key in ('eng', 'ukr')}
    observed = provenance['language_detection']
    assert observed['model_sha256'] == MODEL_SHA256
    assert observed['package_version'] == '0.4.0'
    candidates = [row for row in observed['regions'] if row['status'] == 'ocr_candidate']
    assert candidates, observed
    for row in candidates:
        assert row['coordinate_frame'] == 'manual_rotation_pixels_top_left', row
        assert row['crop_coordinate_frame'] == 'crop_pixels_top_left; add crop_bbox left/top for manual_rotation_pixels_top_left', row
        assert row['crop_rgb_sha256'] and row['raw_tsv'] and row['blocks']
    orientation = provenance['orientation']
    assert orientation['min_confidence'] == 15.0
    assert orientation['source_coordinate_frame'] == 'manual_rotation_pixels_top_left'
    assert orientation['source_rgb_sha256'] == rotation['transformed_rgb_sha256']
    assert orientation['source_size'] == rotation['transformed_size']
    assert selected.read_bytes() == original
    for path, expected in report['source'].items():
        assert sha256((root / path).read_bytes()).hexdigest() == expected['sha256'], path
    report.update(status='PASS', candidate_regions=len(candidates), language_status=observed['status'],
                  original_sha256=sha256(original).hexdigest(), source_unchanged=True)
except BaseException:
    report['status'] = 'FAIL'
    report['traceback'] = traceback.format_exc()
    raise
finally:
    report['elapsed_seconds'] = round(time.monotonic() - started, 3)
    report['maxrss_kib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report['children_maxrss_kib'] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    report['result'] = result
    (evidence / 'independent-probe.json').write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key not in ('result', 'source')}, ensure_ascii=False), flush=True)
