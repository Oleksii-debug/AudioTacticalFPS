"""OSD public boundaries, typed candidate geometry and cancellation."""
import math
from itertools import product

import pytest
from PIL import Image
from carr_library.extract.orientation import Orientation, candidate_image, detect_orientation, parse_osd

RAW = 'Rotate: 90\nOrientation confidence: 25.0\n'


@pytest.mark.parametrize('value', [True, False, None, '', '15', [], {}, complex(1, 0), 10**400, -(10**400), math.inf, -math.inf, math.nan, -1, 0, 120.01], ids=lambda v: str(type(v).__name__) + (str(v)[:16] if isinstance(v, (int, float, str)) else ''))
def test_invalid_timeout_is_value_error(value, monkeypatch):
    p = pytest.importorskip('pytesseract')
    monkeypatch.setattr(p, 'image_to_osd', lambda *a, **k: pytest.fail('invalid timeout admitted'))
    with pytest.raises(ValueError):
        detect_orientation(Image.new('RGB', (4, 4)), timeout=value)


@pytest.mark.parametrize('value', [True, False, None, '', '15', [], {}, complex(1, 0), 10**400, -(10**400), math.inf, -math.inf, math.nan, -0.01])
@pytest.mark.parametrize('entry', ['parser', 'wrapper'])
def test_invalid_threshold_is_value_error(value, entry, monkeypatch):
    if entry == 'parser':
        with pytest.raises(ValueError):
            parse_osd(RAW, min_confidence=value)
    else:
        p = pytest.importorskip('pytesseract')
        monkeypatch.setattr(p, 'image_to_osd', lambda *a, **k: pytest.fail('invalid threshold admitted'))
        with pytest.raises(ValueError):
            detect_orientation(Image.new('RGB', (4, 4)), min_confidence=value)


@pytest.mark.parametrize('angle', [False, True, 0.0, 90.0, 180.0, 270.0, None, '90', [], {}, -90, 45, 360])
def test_candidate_requires_exact_integer_right_angle(angle):
    image = Image.new('RGB', (3, 2))
    with pytest.raises(ValueError):
        candidate_image(image, Orientation('candidate', angle, 25))


def test_interruption_remains_cancellation(monkeypatch):
    p = pytest.importorskip('pytesseract')
    def interrupted(*a, **k):
        raise InterruptedError('cancelled')
    monkeypatch.setattr(p, 'image_to_osd', interrupted)
    with pytest.raises(InterruptedError):
        detect_orientation(Image.new('RGB', (4, 4)))


@pytest.mark.parametrize('error', [OSError, RuntimeError])
def test_engine_failure_still_reported(error, monkeypatch):
    p = pytest.importorskip('pytesseract')
    def fail(*a, **k):
        raise error('synthetic engine failure')
    monkeypatch.setattr(p, 'image_to_osd', fail)
    assert detect_orientation(Image.new('RGB', (4, 4))).status == 'osd_failed_or_timed_out'


@pytest.mark.parametrize('angle,confidence,threshold', list(product([0, 90, 180, 270], [0, 0.01, 14.99, 15, 15.01, 100], [0, 15, 100])))
def test_confidence_threshold_and_geometry(angle, confidence, threshold):
    raw = f'Rotate: {angle}\nOrientation confidence: {confidence}\n'
    evidence = parse_osd(raw, min_confidence=threshold)
    assert evidence.raw_osd == raw
    assert evidence.confidence == confidence
    image = Image.new('RGB', (3, 2), 'black')
    image.putpixel((0, 0), (255, 255, 255))
    before = image.tobytes()
    if confidence < threshold:
        assert evidence.status == 'uncertain' and evidence.clockwise is None
        with pytest.raises(ValueError):
            candidate_image(image, evidence)
    else:
        assert evidence.status == 'candidate' and evidence.clockwise == angle
        rotated = candidate_image(image, evidence)
        assert rotated is not image
        assert rotated.size == ((2, 3) if angle in (90, 270) else (3, 2))
        assert rotated.getpixel({0:(0,0), 90:(1,0), 180:(2,1), 270:(0,2)}[angle]) == (255,255,255)
    assert image.tobytes() == before


@pytest.mark.parametrize('timeout', [0.01, 1, 15, 120])
@pytest.mark.parametrize('dpi', [72, 300, 400])
def test_valid_limits_forwarded(timeout, dpi, monkeypatch):
    p = pytest.importorskip('pytesseract')
    def osd(image, **kwargs):
        assert kwargs == {'lang': 'osd', 'config': f'--dpi {dpi}', 'timeout': timeout}
        return RAW
    monkeypatch.setattr(p, 'image_to_osd', osd)
    assert detect_orientation(Image.new('RGB', (4, 4)), timeout=timeout, dpi=dpi).status == 'candidate'


@pytest.mark.parametrize('raw', ['', 'Rotate: 90', 'Orientation confidence: 25', 'Rotate: 90\nRotate: 90\nOrientation confidence: 25', 'Rotate: 90\nOrientation confidence: 25\nOrientation confidence: 25', 'Rotate: -90\nOrientation confidence: 25', 'Rotate: 360\nOrientation confidence: 25', 'Rotate: 45\nOrientation confidence: 25', 'Rotate: 90.0\nOrientation confidence: 25', 'Rotate: 90\nOrientation confidence: -1', 'Rotate: 90\nOrientation confidence: inf', 'Rotate: 90\nOrientation confidence: nan', 'Rotate: 90\nOrientation confidence: garbage'])
def test_invalid_engine_output_never_yields_transform(raw):
    evidence = parse_osd(raw)
    assert evidence.status == 'invalid_osd' and evidence.raw_osd == raw and evidence.clockwise is None
    with pytest.raises(ValueError):
        candidate_image(Image.new('RGB', (3, 2)), evidence)
