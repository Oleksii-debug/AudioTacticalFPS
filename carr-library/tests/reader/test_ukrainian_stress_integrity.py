"""Protect explicit author stress in the offline lexical preview contract."""
import json
import subprocess
import sys

import pytest

from carr_library.reader import ukrainian_stress as mod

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


@pytest.mark.parametrize('original,proposed',[
    ('і\u0308жак','і\u0308́жак'), ('І\u0308жак','І\u0308́жак'),
    ('краи\u0306на','кра́и\u0306на'), ('заи\u0306чик','заи\u0306чи́к'),
    ('пів-і\u0308жака','пі́в-і\u0308жака'), ('Hello 42: і\u0308жак','Hello 42: і\u0308́жак'),
    ('за́мок','за́мок'), ('пів-яблука','пі́в-я́блука'),
])
def test_valid(original,proposed):
    assert mod.validate_stress_result(original,proposed)==proposed

@pytest.mark.parametrize('original,proposed',[
    ('і\u0308жак','і́\u0308жак'), ('и\u0306од','и́\u0306од'),
    ('и\u0306од','и\u0306́од'), ('і\u0308жа́к','і\u0308́жа́к'),
    ('за́и\u0306чик','за́и\u0306чи́к'), ('і\u0308́жак','і\u0308́жа́к'),
    ('а\u0308бов','а\u0308бо́в'), ('а\u0300бов','а\u0300бо́в'),
    ('і\u0308жак','ї́жак'), ('замо́к','за́мо́к'),
])
def test_invalid(original,proposed):
    with pytest.raises(ValueError): mod.validate_stress_result(original,proposed)

@pytest.fixture
def dictionary(tmp_path):
    # The stub deliberately marks fragments to expose splitting and distinguishes
    # full canonical words. This tests routing, not dictionary accuracy.
    (tmp_path/'ukrainian_word_stress.py').write_text('''class Disambiguation: Dictionary=0
class OnAmbiguity: Skip=0
class StressSymbol: CombiningAcuteAccent=0
class Stressifier:
    def __init__(self, **kw): pass
    def __call__(self, word):
        exact={'їжак':'ї́жак','Їжак':'Ї́жак','заїзд':'заї́зд','зайчик':'за́йчик','пів-їжака':'пів-їжа́ка','слово':'сло́во','заїхав':'заї́хав','пії':'пії́','їжа':'їжа́','їж':'їжX'}
        if word in exact: return exact[word]
        if word == 'замок': return word
        for i,c in enumerate(word):
            if c in 'аеєиіїоуюяАЕЄИІЇОУЮЯ': return word[:i+1]+'́'+word[i+1:]
        return word
''',encoding='utf-8')
    return tmp_path

@pytest.mark.parametrize('text,expected',[
    ('і\u0308жак','і\u0308́жак'), ('І\u0308жак','І\u0308́жак'),
    ('заі\u0308зд','заі\u0308́зд'), ('заи\u0306чик','за́и\u0306чик'),
    ('пів-і\u0308жака','пів-і\u0308жа́ка'), ('заі\u0308хав, слово','заі\u0308́хав, сло́во'),
    ('пі́в-і\u0308жака','пі́в-і\u0308жака'), ('і\u0308жа́к','і\u0308жа́к'),
    ('а\u0308бов','а\u0308бов'), ('а\u0300бов','а\u0300бов'),
    ('Hello 42: і\u0308жак, замок 😀','Hello 42: і\u0308́жак, замок 😀'),
    ('їжак слово замок','ї́жак сло́во замок'),
])
def test_real_worker(dictionary,text,expected):
    p=subprocess.run([sys.executable,'-I','-S','-B','-X','utf8','-c',mod._WORKER,str(dictionary),mod.WORD.pattern],input=json.dumps(text,ensure_ascii=False).encode(),capture_output=True,timeout=5)
    assert p.returncode==0,p.stderr
    actual=json.loads(p.stdout)
    assert actual==expected
    assert mod.validate_stress_result(text,actual)==expected

def test_worker_rejects_nonstress_change_in_decomposed_word(dictionary):
    p=subprocess.run([sys.executable,'-I','-S','-B','-X','utf8','-c',mod._WORKER,str(dictionary),mod.WORD.pattern],input=json.dumps('і\u0308ж',ensure_ascii=False).encode(),capture_output=True,timeout=5)
    assert p.returncode != 0


def test_orphan_combining_marks_are_not_ukrainian_words():
    assert mod.WORD.search("cafe\u0300\u0308") is None
    assert mod.WORD.search("\u0308" * 24000) is None


@pytest.mark.parametrize('original,proposed', [
    ('abcслово', 'abcсло́во'), ('словоXYZ', 'сло́воXYZ'),
    ('42слово', '42сло́во'), ('слово42', 'сло́во42'),
    ('x_слово', 'x_сло́во'), ('слово_2', 'сло́во_2'),
    ('foo-слово', 'foo-сло́во'), ('слово-bar', 'сло́во-bar'),
    ('ыслово', 'ысло́во'), ('словоы', 'сло́воы'),
    ('xʼслово', 'xʼсло́во'), ('слово’x', 'сло́во’x'),
    ('x-слово-їжак', 'x-сло́во-їжак'),
])
def test_mixed_lexical_token_is_not_stressed(dictionary, original, proposed):
    assert mod.WORD.search(original) is None
    with pytest.raises(ValueError, match='outside a complete Ukrainian word'):
        mod.validate_stress_result(original, proposed)
    p = subprocess.run([sys.executable, '-I', '-S', '-B', '-X', 'utf8',
                        '-c', mod._WORKER, str(dictionary), mod.WORD.pattern],
                       input=json.dumps(original, ensure_ascii=False).encode(),
                       capture_output=True, timeout=5)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == original


@pytest.mark.parametrize('text,expected', [
    ('abcслово, слово!', 'abcслово, сло́во!'),
    ('«слово»', '«сло́во»'),
    ("'слово'", "'сло́во'"),
    ('слово / слово', 'сло́во / сло́во'),
    ('Hello 42: слово!', 'Hello 42: сло́во!'),
])
def test_independent_ukrainian_words_remain_eligible(dictionary, text, expected):
    p = subprocess.run([sys.executable, '-I', '-S', '-B', '-X', 'utf8',
                        '-c', mod._WORKER, str(dictionary), mod.WORD.pattern],
                       input=json.dumps(text, ensure_ascii=False).encode(),
                       capture_output=True, timeout=5)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == expected
    assert mod.validate_stress_result(text, expected) == expected


@pytest.mark.parametrize('mark', [
    '\u0483', '\u0903', '\u1ab0', '\u1dc0', '\u20dd', '\ufe0f', '\U000e0100',
])
@pytest.mark.parametrize('template', [
    'сло{mark}во', 'слово{mark}', '{mark}слово', 'слово{mark}-слово',
    'слово-{mark}слово', 'a{mark}слово', 'слово{mark}a',
])
def test_extended_unicode_mark_preserves_complete_token(dictionary, mark, template):
    original = template.format(mark=mark)
    text = original + ', слово'
    expected = original + ', сло́во'
    # Any Ukrainian fragment of the unsupported token must remain unchanged.
    for index, char in enumerate(original):
        if char in mod.VOWELS:
            proposed = original[:index+1] + mod.ACUTE + original[index+1:]
            with pytest.raises(ValueError):
                mod.validate_stress_result(original, proposed)
    assert mod.validate_stress_result(text, expected) == expected
    p = subprocess.run([sys.executable, '-I', '-S', '-B', '-X', 'utf8',
                        '-c', mod._WORKER, str(dictionary), mod.WORD.pattern],
                       input=json.dumps(text, ensure_ascii=False).encode(),
                       capture_output=True, timeout=5)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == expected


@pytest.mark.parametrize('opaque', ['\u0897', '\u0cf3', '\u0ece', '\U0001fae9', '😀'])
@pytest.mark.parametrize('template', [
    'сло{opaque}во', 'слово{opaque}', '{opaque}слово',
    'слово{opaque}-слово', 'слово-{opaque}слово',
])
def test_host_unknown_codepoint_remains_opaque_to_newer_worker(
        dictionary, monkeypatch, opaque, template):
    # Simulate the older host UCD only; the isolated subprocess uses the
    # actual runtime UCD. This also covers a newly assigned non-mark symbol.
    category = mod.unicodedata.category
    monkeypatch.setattr(mod.unicodedata, 'category',
                        lambda char: 'Cn' if char == opaque else category(char))
    original = template.format(opaque=opaque)
    for index, char in enumerate(original):
        if char in mod.VOWELS:
            proposed = original[:index+1] + mod.ACUTE + original[index+1:]
            with pytest.raises(ValueError):
                mod.validate_stress_result(original, proposed)
    text = original + ', слово'
    expected = original + ', сло́во'
    payload = mod._worker_input(text)
    assert json.loads(payload) == {'text': text, 'opaque': [original.index(opaque)]}
    p = subprocess.run([sys.executable, '-I', '-S', '-B', '-X', 'utf8',
                        '-c', mod._WORKER, str(dictionary), mod.WORD.pattern],
                       input=payload, capture_output=True, timeout=5)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == expected
    assert mod.validate_stress_result(text, expected) == expected


def test_known_text_keeps_existing_worker_wire():
    text = 'і\u0308жак, слово 😀'
    assert json.loads(mod._worker_input(text)) == text
