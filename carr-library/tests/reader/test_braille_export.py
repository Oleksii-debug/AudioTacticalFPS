import pytest

from carr_library.reader import braille_export


def require_installed_liblouis():
    try:
        braille_export._installed_runtime()
    except ValueError as exc:
        pytest.skip(str(exc))


@pytest.mark.parametrize(('table', 'source', 'expected'), [
    ('en-ueb-g1.ctb', 'hello world', '⠓⠑⠇⠇⠕⠀⠺⠕⠗⠇⠙'),
    ('en-ueb-g2.ctb', 'the and', '⠮⠀⠯'),
    ('uk.utb', 'Привіт світе!', '⠏⠗⠊⠺⠽⠞⠀⠎⠺⠽⠞⠑⠖'),
    ('sk-g1.ctb', 'Dobrý deň!', '⠠⠙⠕⠃⠗⠯⠀⠙⠑⠫⠖'),
])
def test_installed_windows_braille_table_preserves_lines(table, source, expected):
    require_installed_liblouis()
    assert braille_export.translate_text(source + '\r\n\r\n' + source, table) == expected + '\n\n' + expected


def test_export_protects_the_retained_source_and_cancels_before_publication(tmp_path):
    source = tmp_path / 'source.txt'
    source.write_text('Original reading text.', encoding='utf-8')
    private = tmp_path / 'private'
    private.mkdir()
    with pytest.raises(ValueError, match='original source file'):
        braille_export.export_reading_file(source, source, table='uk.utb', private_root=private)
    target = tmp_path / 'new.txt'
    with pytest.raises((InterruptedError, TimeoutError), match='cancelled'):
        braille_export.export_reading_file(source, target, table='uk.utb', private_root=private, cancelled=lambda: True)
    assert not target.exists()
    assert source.read_text(encoding='utf-8') == 'Original reading text.'


def test_direct_export_cannot_overwrite_an_unapproved_target(tmp_path):
    require_installed_liblouis()
    source, target = (tmp_path / name for name in ('source.txt', 'target.txt'))
    source.write_text('hello world', encoding='utf-8')
    target.write_bytes(b'untouched')
    private = tmp_path / 'private'
    private.mkdir()
    with pytest.raises(FileExistsError):
        braille_export.export_reading_file(source, target, table='en-ueb-g1.ctb', private_root=private)
    assert target.read_bytes() == b'untouched'
