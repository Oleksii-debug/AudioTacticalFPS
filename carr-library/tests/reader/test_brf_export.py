"""BRF encoding/layout and real file publication contracts; native translation is a separate gate."""
from hashlib import sha256

import pytest

from carr_library.reader import braille_export as module
from carr_library.research.export_file import capture_export_destination


# Normative six-dot assignments, written in dot notation rather than the
# production Unicode-indexed lookup. Actual Windows acceptance additionally
# reads the original pinned Liblouis en-us-brf.dis from the NVDA distribution.
DOTS = {
    ' ': '0', 'A': '1', 'B': '12', 'C': '14', 'D': '145', 'E': '15',
    'F': '124', 'G': '1245', 'H': '125', 'I': '24', 'J': '245', 'K': '13',
    'L': '123', 'M': '134', 'N': '1345', 'O': '135', 'P': '1234',
    'Q': '12345', 'R': '1235', 'S': '234', 'T': '2345', 'U': '136',
    'V': '1236', 'W': '2456', 'X': '1346', 'Y': '13456', 'Z': '1356',
    '0': '356', '1': '2', '2': '23', '3': '25', '4': '256', '5': '26',
    '6': '235', '7': '2356', '8': '236', '9': '35', "'": '3', '@': '4',
    '"': '5', ',': '6', '*': '16', '/': '34', '-': '36', '^': '45',
    '.': '46', ';': '56', '<': '126', '%': '146', ':': '156', '[': '246',
    '>': '345', '+': '346', '_': '456', '$': '1246', '\\': '1256',
    '?': '1456', '!': '2346', '#': '3456', '&': '12346', '(': '12356',
    ']': '12456', ')': '23456', '=': '123456',
}


def test_complete_north_american_ascii_alphabet_is_a_bijective_six_dot_encoding():
    ascii_line = ''.join(chr(value) for value in range(32, 96))
    cells = ''.join(chr(0x2800 + sum(1 << (int(dot) - 1) for dot in DOTS[char] if dot != '0'))
                    for char in ascii_line)
    assert len(set(cells)) == 64
    assert set(cells) == {chr(0x2800 + value) for value in range(64)}
    assert module.format_brf(cells, cells_per_line=64) == ascii_line + '\r\n'


@pytest.mark.parametrize('cells, expected', [
    ('⠁', 'A\r\n'),
    ('⠁\n', 'A\r\n'),
    ('\n', '\r\n'),
    ('⠁\n\n⠃', 'A\r\n\r\n\fB\r\n'),
    ('⠀⠁⠀\n⠃', ' A \r\nB\r\n'),
    ('⠁\n⠃\n', 'A\r\nB\r\n'),
    ('⠁\n⠃\n\n', 'A\r\nB\r\n\f\r\n'),
])
def test_explicit_lines_blank_cells_and_page_breaks_are_retained(cells, expected):
    assert module.format_brf(cells, cells_per_line=3, lines_per_page=2) == expected


@pytest.mark.parametrize('width, height', [(1, 1), (255, 100)])
def test_both_supported_page_dimension_boundaries(width, height):
    result = module.format_brf(('⠁' * width + '\n') * (height + 1),
                               cells_per_line=width, lines_per_page=height)
    pages = result.split('\f')
    assert len(pages) == 2
    assert pages[0] == ('A' * width + '\r\n') * height
    assert pages[1] == 'A' * width + '\r\n'


@pytest.mark.parametrize('field, values', [
    ('cells_per_line', (False, True, 0, -1, 256, 1.0, '40', None)),
    ('lines_per_page', (False, True, 0, -1, 101, 1.0, '25', None)),
])
def test_invalid_layout_values_are_never_clamped_or_coerced(field, values):
    for value in values:
        with pytest.raises(module.BrailleFormatError):
            module.format_brf('⠁', **{field: value})


@pytest.mark.parametrize('cell', ['⡀', '⢀', '⣿'])
def test_seven_or_eight_dot_cells_cannot_be_substituted_in_brf(cell):
    with pytest.raises(module.BrailleFormatError, match='line 2.*outside six-dot') as caught:
        module.format_brf('⠁\n' + cell)
    assert caught.value.values == {'line': 2}


@pytest.mark.parametrize('control', ['\r', '\r\n', '\f', '\t', '\v', '\x1c', '\x85', '\u2028', '\u2029', '\x00'])
def test_raw_layout_controls_cannot_be_hidden_by_logical_line_parsing(control):
    with pytest.raises(module.BrailleFormatError, match='only translated Braille cells'):
        module.format_brf('⠁' + control + '⠃')


@pytest.mark.parametrize('value', ['', None, b'\x01', ['⠁'], 'ordinary text'])
def test_only_nonempty_translated_braille_can_be_formatted(value):
    with pytest.raises(module.BrailleFormatError):
        module.format_brf(value)


def test_line_overflow_retains_the_exact_line_count_and_never_wraps():
    with pytest.raises(module.BrailleFormatError, match='line 3 has 4 cells.*width is 3') as caught:
        module.format_brf('⠁\n\n⠁⠃⠉⠙', cells_per_line=3)
    assert caught.value.values == {'line': 3, 'cells': 4, 'width': 3}


def test_brf_output_bound_includes_crlf_and_form_feed(monkeypatch):
    monkeypatch.setattr(module, 'MAX_OUTPUT_CHARACTERS', 9)
    assert module.format_brf('⠁\n⠃\n⠉', lines_per_page=3) == 'A\r\nB\r\nC\r\n'
    with pytest.raises(module.BrailleFormatError, match='output size limit'):
        module.format_brf('⠁\n⠃\n⠉', lines_per_page=2)


def test_formatter_observes_stop_between_lines():
    calls = []
    def cancelled():
        calls.append(None)
        return len(calls) == 3
    with pytest.raises(InterruptedError, match='cancelled'):
        module.format_brf('⠁\n⠃', cancelled=cancelled)
    assert len(calls) == 3


@pytest.fixture
def files(tmp_path):
    private = tmp_path / 'library'
    private.mkdir()
    source = tmp_path / 'Original {source} Україна.txt'
    source.write_bytes(b'\xef\xbb\xbfhello world\r\n\r\nhello world\n')
    target = tmp_path / 'Independent result.brf'
    return private, source, target


@pytest.mark.parametrize('output_format, expected', [
    ('unicode', '⠓⠑⠇⠇⠕⠀⠺⠕⠗⠇⠙\n\n⠓⠑⠇⠇⠕⠀⠺⠕⠗⠇⠙\n'.encode('utf-8')),
    ('brf', b'HELLO WORLD\r\n\r\nHELLO WORLD\r\n'),
])
def test_format_selection_publishes_exact_bytes_without_changing_original(files, monkeypatch, output_format, expected):
    private, source, target = files
    before = sha256(source.read_bytes()).hexdigest()
    observed = []
    def translate(text, table, *, cancelled):
        observed.append((text, table, cancelled()))
        return '⠓⠑⠇⠇⠕⠀⠺⠕⠗⠇⠙\n\n⠓⠑⠇⠇⠕⠀⠺⠕⠗⠇⠙\n'
    monkeypatch.setattr(module, 'translate_text', translate)
    receipt = module.export_reading_file(source, target, private_root=private,
        table='en-ueb-g1.ctb', output_format=output_format)
    assert receipt.path == target and receipt.cleanup_warning is None
    assert target.read_bytes() == expected
    assert observed == [('hello world\r\n\r\nhello world\n', 'en-ueb-g1.ctb', False)]
    assert sha256(source.read_bytes()).hexdigest() == before


@pytest.mark.parametrize('translated', ['⠁' * 41, '⠁\n⣿'])
@pytest.mark.parametrize('existing', [False, True])
def test_failed_brf_layout_preserves_source_and_approved_destination(files, monkeypatch, translated, existing):
    private, source, target = files
    original = source.read_bytes()
    if existing:
        target.write_bytes(b'Prior approved work')
    approval = capture_export_destination(target, private_root=private)
    monkeypatch.setattr(module, 'translate_text', lambda *args, **kwargs: translated)
    with pytest.raises(module.BrailleFormatError):
        module.export_reading_file(source, target, private_root=private, table='uk.utb',
            output_format='brf', approval=approval)
    assert source.read_bytes() == original
    if existing:
        assert target.read_bytes() == b'Prior approved work'
        assert set(target.parent.iterdir()) == {private, source, target}
    else:
        assert not target.exists()
        assert set(target.parent.iterdir()) == {private, source}


def test_brf_cannot_overwrite_an_unapproved_target(files, monkeypatch):
    private, source, target = files
    target.write_bytes(b'Untouched existing work')
    monkeypatch.setattr(module, 'translate_text', lambda *args, **kwargs: '⠁')
    with pytest.raises(FileExistsError):
        module.export_reading_file(source, target, private_root=private, table='uk.utb', output_format='brf')
    assert target.read_bytes() == b'Untouched existing work'


def test_brf_cannot_replace_the_source(files, monkeypatch):
    private, source, target = files
    original = source.read_bytes()
    monkeypatch.setattr(module, 'translate_text', lambda *args, **kwargs: pytest.fail('must refuse before translation'))
    with pytest.raises(ValueError, match='original source file'):
        module.export_reading_file(source, source, private_root=private, table='uk.utb', output_format='brf')
    assert source.read_bytes() == original and not target.exists()


def test_cancellation_after_translation_preserves_both_files(files, monkeypatch):
    private, source, target = files
    original = source.read_bytes()
    target.write_bytes(b'Prior approved work')
    approval = capture_export_destination(target, private_root=private)
    stopped = False
    def translate(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return '⠁'
    monkeypatch.setattr(module, 'translate_text', translate)
    with pytest.raises(InterruptedError, match='cancelled'):
        module.export_reading_file(source, target, private_root=private, table='uk.utb',
            output_format='brf', approval=approval, cancelled=lambda: stopped)
    assert source.read_bytes() == original and target.read_bytes() == b'Prior approved work'


@pytest.mark.parametrize('options', [
    {'output_format': 'BRF'}, {'output_format': None}, {'output_format': True},
    {'output_format': 'brf', 'cells_per_line': False},
    {'output_format': 'brf', 'lines_per_page': 101},
    {'output_format': 'unicode', 'cells_per_line': 50},
])
def test_invalid_export_options_are_rejected_before_source_or_destination_io(files, monkeypatch, options):
    private, source, target = files
    monkeypatch.setattr(module, 'capture_export_destination', lambda *args, **kwargs: pytest.fail('unexpected destination I/O'))
    monkeypatch.setattr(module, 'verified_reader', lambda *args, **kwargs: pytest.fail('unexpected source I/O'))
    with pytest.raises(module.BrailleFormatError):
        module.export_reading_file(source, target, private_root=private, table='uk.utb', **options)
    assert not target.exists()
