"""Protect explicit author stress in the offline lexical preview contract."""
import pytest

from carr_library.reader.ukrainian_stress import validate_stress_result


@pytest.mark.parametrize('original,proposed', [
    ('за́мок', 'за́мо́к'),
    ('замо́к', 'за́мо́к'),
    ('сло́во', 'сло́во́'),
    ('пі́в-яблука', 'пі́в-я́блука'),
    ('пів-яблу́ка', 'пі́в-яблу́ка'),
    ('п’яті́рка', 'п’я́ті́рка'),
    ("п'яті́рка", "п'я́ті́рка"),
    ('пʼяті́рка', 'пʼя́ті́рка'),
    ('Hello 42: за́мок! замок', 'Hello 42: за́мо́к! замо́к'),
    ('слово\r\nзамо́к', 'сло́во\r\nза́мо́к'),
], ids=['second-mark', 'earlier-mark', 'last-vowel', 'hyphen-later',
        'hyphen-earlier', 'curly-apostrophe', 'ascii-apostrophe',
        'modifier-apostrophe', 'mixed-language', 'crlf'])
def test_existing_author_stress_cannot_be_modified(original, proposed):
    with pytest.raises(ValueError, match='already stressed word'):
        validate_stress_result(original, proposed)


@pytest.mark.parametrize('original,proposed', [
    ('за́мок', 'за́мок'),
    ('за́мок замок', 'за́мок замо́к'),
    ('замок, замо́к', 'за́мок, замо́к'),
    ('за́мок\r\nслово\tзамо́к', 'за́мок\r\nсло́во\tзамо́к'),
    ('Hello 42. Ірина 😀', 'Hello 42. Іри́на 😀'),
    ('пів-яблука', 'пі́в-я́блука'),
    ('e\u0301 і за́мок', 'e\u0301 і́ за́мок'),
    ('', ''),
], ids=['unchanged', 'next-token', 'previous-token', 'many-tokens',
        'mixed-script', 'compound-without-stress', 'non-ukrainian-accent', 'empty'])
def test_unmarked_words_remain_eligible_and_source_is_unchanged(original, proposed):
    assert validate_stress_result(original, proposed) == proposed
