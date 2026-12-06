"""Native inventory line protocol, not recognition quality or model execution."""
import pytest

from carr_library.extract.ocr_languages import parse_language_report, OcrLanguageError

HEADER = 'List of available languages in "installed models" (2):'


@pytest.mark.parametrize('separator', ['\r', '\v', '\f', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029'])
def test_non_native_delimiters_are_not_interpreted_as_rows(separator):
    with pytest.raises(OcrLanguageError):
        parse_language_report(HEADER + '\neng' + separator + 'ukr\n')


@pytest.mark.parametrize('report', [
    '\n' + HEADER + '\neng\nukr\n',
    HEADER + '\n\neng\nukr\n',
    HEADER + '\neng\n\nukr\n',
    HEADER + '\neng\nukr\n\n',
    '\ufeff\ufeff' + HEADER + '\neng\nukr\n',
])
def test_empty_rows_and_repeated_bom_do_not_disappear(report):
    with pytest.raises(OcrLanguageError):
        parse_language_report(report)


@pytest.mark.parametrize('newline', ['\n', '\r\n'])
@pytest.mark.parametrize('bom', ['', '\ufeff'])
@pytest.mark.parametrize('final_newline', [False, True])
def test_normal_output_preserves_order(newline, bom, final_newline):
    report = bom + newline.join([HEADER, 'ukr', 'eng'])
    if final_newline:
        report += newline
    assert parse_language_report(report) == ('ukr', 'eng')


@pytest.mark.parametrize('separator', ['\u0085', '\u2028', '\u2029'])
def test_unicode_model_directory_is_not_split_into_rows(tmp_path, separator):
    directory = tmp_path / ('Моделі' + separator + 'Knižnica')
    directory.mkdir()
    report = f'List of available languages in "{directory}" (2):\nukr\neng\n'
    assert parse_language_report(report, expected_directory=directory) == ('ukr', 'eng')
    with pytest.raises(OcrLanguageError, match='different model directory'):
        parse_language_report(report, expected_directory=tmp_path)


@pytest.mark.parametrize('newline', ['\n', '\r\n'])
def test_zero_model_inventory(newline):
    assert parse_language_report('List of available languages in "installed models" (0):' + newline) == ()
