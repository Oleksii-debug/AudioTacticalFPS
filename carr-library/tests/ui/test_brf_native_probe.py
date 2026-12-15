"""Pure retained-evidence contracts; these do not claim a native DLL or desktop run."""
import importlib.util
from pathlib import Path

import pytest

from tests.reader.test_brf_export import DOTS


PATH = Path(__file__).resolve().parents[2] / 'scripts/windows_brf_export_smoke.py'
SPEC = importlib.util.spec_from_file_location('brf_native_contract', PATH)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def display_bytes():
    def spelling(character):
        return {' ': '\\s', '\\': '\\\\'}.get(character, character)
    return ('# Independent dot-notation fixture, not an installed runtime.\n'
            + '\n'.join('display ' + spelling(character) + ' ' + dots for character, dots in DOTS.items())
            + '\n').encode('ascii')


def test_original_display_syntax_retains_space_hash_backslash_and_all_cells():
    mapping = probe.parse_display_table(display_bytes())
    assert len(mapping) == 64 and set(mapping.values()) == set(range(64))
    assert mapping[' '] == 0 and mapping['#'] == 60 and mapping['\\'] == 51
    assert mapping['A'] == 1 and mapping['!'] == 46 and mapping['&'] == 47


@pytest.mark.parametrize('replacement', [
    b'display A 7', b'display A 18', b'display A 11', b'display A 01',
    b'display a 1', b'display AA 1', b'include synthetic.dis', b'display A 1 ignored',
])
def test_invalid_or_extended_display_instruction_cannot_be_admitted(replacement):
    with pytest.raises(AssertionError):
        probe.parse_display_table(display_bytes().replace(b'display A 1\n', replacement + b'\n'))


@pytest.mark.parametrize('raw', [b'', b'x' * 65536, 'display A 1'],
                         ids=['empty', 'at_byte_bound', 'text_instead_of_bytes'])
def test_display_requires_bounded_raw_bytes(raw):
    with pytest.raises(AssertionError):
        probe.parse_display_table(raw)


def test_incomplete_or_duplicate_display_mapping_is_refused():
    original = display_bytes()
    for changed in (original.replace(b'display A 1\n', b''),
                    original + b'display A 1\n',
                    original.replace(b'display A 1\n', b'display A 12\n')):
        with pytest.raises(AssertionError):
            probe.parse_display_table(changed)


@pytest.mark.parametrize('raw', [b'', b'A\n', b'A\r\n\f', b'\fA\r\n', b'A\rB\r\n',
                                 b'A\t\r\n', b'a\r\n', b'\x80\r\n', b'A\r\n\fB\r\n'])
def test_retained_brf_requires_exact_ascii_crlf_and_complete_page_boundaries(raw):
    with pytest.raises((AssertionError, UnicodeError)):
        probe.decode_brf(raw, probe.parse_display_table(display_bytes()))


def test_retained_brf_does_not_trim_blank_lines_cells_or_ignore_page_geometry():
    mapping = probe.parse_display_table(display_bytes())
    decoded = probe.decode_brf(b' A \r\n\r\n\fB\r\n', mapping, cells=3, lines=2)
    assert decoded['unicode_lines'] == ['⠀⠁⠀', '', '⠃']
    assert decoded['pages'] == [dict(page=1, line_cells=[3, 0]), dict(page=2, line_cells=[1])]
    with pytest.raises(AssertionError, match='width'):
        probe.decode_brf(b'AAAA\r\n', mapping, cells=3)
    with pytest.raises(AssertionError, match='line count'):
        probe.decode_brf(b'A\r\nB\r\nC\r\n', mapping, lines=2)


@pytest.mark.parametrize('index', range(4))
def test_each_fixed_language_and_grade_binds_exact_retained_bytes(tmp_path, index):
    _, text, braille, ascii_line, table_hash = probe.FIXTURES[index]
    original = probe.fixture_bytes(index)
    assert original == b'\xef\xbb\xbf' + (text + '\r\n\r\n' + text + '\n').encode('utf-8')
    target = tmp_path / 'fixture.brf'
    raw = (ascii_line + '\r\n\r\n\f' + ascii_line + '\r\n').encode('ascii')
    target.write_bytes(raw)
    receipt = probe.output_evidence(target, index, probe.parse_display_table(display_bytes()))
    assert receipt['table_sha256'] == table_hash
    assert receipt['independent_decode']['unicode_lines'] == [braille, '', braille]
    assert receipt['cells_per_line'] == 40 and receipt['lines_per_page'] == 2
    assert target.read_bytes() == raw
    target.write_bytes(raw.replace(b'\f', b''))
    with pytest.raises(AssertionError, match='independent fixed table fixture'):
        probe.output_evidence(target, index, probe.parse_display_table(display_bytes()))


def test_unicode_evidence_keeps_utf8_and_does_not_claim_brf_layout(tmp_path):
    target = tmp_path / 'fixture.braille.txt'
    braille = probe.FIXTURES[1][2]
    target.write_bytes((braille + '\n\n' + braille + '\n').encode('utf-8'))
    receipt = probe.output_evidence(target, 1, {}, unicode=True)
    assert receipt['output_format'] == 'unicode' and receipt['independent_decode'] is None
    assert receipt['cells_per_line'] is receipt['lines_per_page'] is None


def native_no_row(**changes):
    return dict(dict(hwnd=42, control_id=0, class_name='Button', visible=True, enabled=True, text='&No'), **changes)


def test_native_taskdialog_zero_hwnd_control_id_is_retained_and_not_a_semantic_answer():
    row = native_no_row()
    assert probe.native_no_button([row], 42, 'No') is row
    assert row['control_id'] == 0
    translated = native_no_row(text='Залишити наявний файл')
    assert probe.native_no_button([translated], 42, 'Залишити наявний файл') is translated


@pytest.mark.parametrize('change', [dict(hwnd=43), dict(text='&Yes'), dict(class_name='Static'),
                                  dict(visible=False), dict(enabled=False)],
                         ids=['not-focused','wrong-answer','wrong-role','hidden','disabled'])
def test_native_no_refuses_wrong_focus_role_caption_or_availability(change):
    assert probe.native_no_button([native_no_row(**change)], 42, 'No') is None


def test_duplicate_native_no_captions_cannot_be_chosen_by_focus_or_assumed_id():
    assert probe.native_no_button([native_no_row(), native_no_row(hwnd=43, control_id=7)], 42, 'No') is None
