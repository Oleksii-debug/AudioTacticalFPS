"""Reject contradictory orientation evidence without changing source pixels."""
import shutil
import subprocess
from hashlib import sha256

import pytest
from PIL import Image, ImageDraw, ImageFont

from carr_library.extract.orientation import candidate_image, parse_osd

ANGLES = (0, 90, 180, 270)


def report(orientation, rotate, confidence='20'):
    return (f'Page number: 0\nOrientation in degrees: {orientation}\n'
            f'Rotate: {rotate}\nOrientation confidence: {confidence}\n'
            'Script: Latin\nScript confidence: 12.5\n')


@pytest.mark.parametrize('orientation', ANGLES)
@pytest.mark.parametrize('rotate', ANGLES)
def test_native_fields_agree(orientation, rotate):
    raw = report(orientation, rotate)
    evidence = parse_osd(raw)
    assert evidence.raw_osd == raw
    if (orientation + rotate) % 360 == 0:
        assert evidence.status == 'candidate'
        assert evidence.clockwise == rotate
    else:
        assert evidence.status == 'invalid_osd'
        assert evidence.clockwise is None
        with pytest.raises(ValueError):
            candidate_image(Image.new('RGB', (12, 8)), evidence)


@pytest.mark.parametrize('orientation', ['', '90.0', 'NaN', '-90', '360', '45', 'east'])
def test_invalid_reported_orientation(orientation):
    raw = report(orientation, 90)
    evidence = parse_osd(raw)
    assert evidence.status == 'invalid_osd'
    assert evidence.raw_osd == raw


@pytest.mark.parametrize('second', ['270', '90'])
def test_duplicate_orientation_field(second):
    raw = report('270', '90') + f'Orientation in degrees: {second}\n'
    assert parse_osd(raw).status == 'invalid_osd'


def test_contradiction_even_with_low_confidence():
    assert parse_osd(report(90, 90, '2')).status == 'invalid_osd'
    assert parse_osd(report(270, 90, '2')).status == 'uncertain'


@pytest.mark.parametrize('rotate', ANGLES)
def test_legacy_two_field_report(rotate):
    raw = f'Rotate: {rotate}\nOrientation confidence: 20\n'
    evidence = parse_osd(raw)
    assert evidence.status == 'candidate' and evidence.clockwise == rotate
    assert evidence.raw_osd == raw


@pytest.mark.parametrize('angle', ANGLES)
def test_real_osd_reports_consistent_rotation(tmp_path, angle):
    exe = shutil.which('tesseract')
    if exe is None:
        pytest.skip('Tesseract not installed')
    inventory = subprocess.check_output([exe, '--list-langs'], text=True, timeout=15)
    if 'osd' not in inventory.splitlines():
        pytest.skip('OSD model not installed')
    for font in ('DejaVuSans.ttf', 'arial.ttf'):
        try:
            face = ImageFont.truetype(font, 48)
            break
        except OSError:
            continue
    else:
        pytest.fail('A Unicode font is required')
    with Image.new('RGB', (1800, 1150), 'white') as source:
        text = ('The archive contains letters and historical notes.\n'
                'Researchers compare editions and original pages.\n'
                'A railway bridge connects the eastern villages.\n'
                'Every quotation retains its original punctuation.\n'
                'The library contains independent collections.\n'
                'A researcher can review the evidence carefully.\n'
                'Printed numbers may differ from physical pages.\n'
                'Documents are preserved in their original form.\n'
                'The source provides evidence for each statement.\n'
                'Different authors may use the same expression.')
        ImageDraw.Draw(source).multiline_text((60, 60), text, font=face, fill='black', spacing=24)
        with source.rotate(angle, expand=True) as rotated:
            path = tmp_path / 'scan.png'
            rotated.save(path, dpi=(240, 240))
            original = sha256(path.read_bytes()).hexdigest()
            raw = subprocess.check_output([exe, str(path), 'stdout', '-l', 'osd', '--psm', '0', '--oem', '0', '--dpi', '240'], text=True, timeout=20)
            evidence = parse_osd(raw)
            assert evidence.status == 'candidate' and evidence.clockwise == angle, raw
            assert 'Orientation in degrees:' in raw
            with candidate_image(rotated, evidence) as corrected:
                assert corrected.size == source.size
                assert corrected.tobytes() == source.tobytes()
            assert sha256(path.read_bytes()).hexdigest() == original
