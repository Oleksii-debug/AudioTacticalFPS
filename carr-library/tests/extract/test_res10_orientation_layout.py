"""A rotated candidate must pass the same TXT/TSV gate as the baseline."""
from types import SimpleNamespace
from hashlib import sha256

from PIL import Image
import pytest
from carr_library.extract import ocr_orientation_bridge as bridge

HEADER = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'


def word(text='Ґанок', *, left=1, top=2, width=4, height=5, conf=95, ordinal=1, line=1):
    return f'5\t1\t1\t1\t{line}\t{ordinal}\t{left}\t{top}\t{width}\t{height}\t{conf}\t{text}\n'


@pytest.mark.parametrize('raw,tsv,status', [
    ('Ґанок\n', HEADER + word(), 'ocr_candidate'),
    ('Ґанок Žilina\n', HEADER + word() + word('Žilina', ordinal=2), 'ocr_candidate'),
    ('Ґанок\nŽilina\n', HEADER + word() + word('Žilina', line=2), 'ocr_candidate'),
    ('other', HEADER + word(), 'orientation_candidate_layout_invalid'),
    ('Ґанок', HEADER + word(left=49, width=2), 'orientation_candidate_layout_invalid'),
    ('Ґанок', HEADER + word(top=39, height=2), 'orientation_candidate_layout_invalid'),
    ('Ґанок', HEADER + word(conf='nan'), 'orientation_candidate_layout_invalid'),
    ('Ґанок Ґанок', HEADER + word() + word(), 'orientation_candidate_layout_invalid'),
    ('Ґанок', 'malformed header\n', 'orientation_candidate_layout_invalid'),
    ('Ґанок', HEADER, 'orientation_candidate_layout_invalid'),
    ('', HEADER + word(), 'orientation_candidate_layout_invalid'),
    ('', HEADER, 'orientation_candidate_empty'),
    ('\n\t ', HEADER, 'orientation_candidate_empty'),
])
def test_rotated_candidate_layout_gate(raw, tsv, status):
    cfg = SimpleNamespace(dpi=150, max_pixels=10000, languages='eng', model_policy='default')
    image = Image.new('RGB', (40, 50), 'white')
    image.putpixel((1, 2), (0, 0, 0))
    before = sha256(image.tobytes()).hexdigest()
    def run(argv):
        if '--list-langs' in argv:
            return SimpleNamespace(stdout=b'')
        return SimpleNamespace(stdout=b'Rotate: 90\nOrientation confidence: 20.0\n')
    def recognize(rotated, name):
        assert rotated.size == (50, 40) and name == 'oriented'
        return raw, tsv
    result = bridge.orientation_candidate(image, cfg, 'tesseract', lambda: 10, run,
                                          recognize, native_cli=True)
    assert result['status'] == status
    assert result['raw_text'] == raw and result['raw_tsv'] == tsv
    assert result['source_rgb_sha256'] == before == sha256(image.tobytes()).hexdigest()
    assert result['transformed_size'] == (50, 40)
    assert result['coordinate_frame'] == 'orientation_candidate_pixels_top_left'
